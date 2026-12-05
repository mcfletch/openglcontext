"""Ambient occlusion traced by ray query for the raster pass, on a device with ray queries.

:class:`RayOcclusion` is the search of
:class:`~OpenGLContext.passes.webgpuambientocclusion.WebGPUAmbientOcclusion` where
occlusion is traced (``rayTracedOcclusion``): ``shaders/slang/rtao.slang`` traces
a few rays a pixel at half resolution against the frame's
:class:`~OpenGLContext.passes.webgpurays.FrameRays`, and
``shaders/slang/ao_resolve.slang`` filters them and accumulates them over frames,
for the correction to read.  It names no graphics API.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpugbuffer import GBufferTextures
from OpenGLContext.passes.webgpurays import FrameRays
from OpenGLContext.passes.webgpurayshadows import BIAS
from OpenGLContext.passes.webgpuscreenpass import COLOUR, DEPTH, SAMPLED, ScreenPass
from OpenGLContext.render.device import (
    AccelerationBinding, BindGroup, BindingKind, BindingLayout, BufferBinding, BufferUsage, Device, Frame, ShaderStages,
    Texture, TextureFormat, TextureUsage,
)

__all__ = ['NEW_FRAME', 'RESOLVE_BYTES', 'SETTLE', 'RayOcclusion', 'TracedOcclusion', 'resolve_block']

#: The bytes of the filter's uniform block: two matrices and two vectors.
RESOLVE_BYTES = 2 * 64 + 2 * 16
#: The least a new frame weighs against the frames before it.
NEW_FRAME = 0.08
#: The frames drawn with the camera and the scene where they are before the grain is gone, which a still view asks for.
SETTLE = 24
_VIEW_BYTES = 64 + 16
_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
_LAYOUT = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
)


class TracedOcclusion(NamedTuple):
    """What a view's occlusion is traced with: the frame's rays, and its camera's row-vector ``model_view`` and unjittered ``projection``."""

    rays: FrameRays
    model_view: np.ndarray
    projection: np.ndarray


def resolve_block(drawn: np.ndarray, eye_to_previous: Optional[np.ndarray], size: tuple[int, int], weight: float) -> bytes:
    """The filter's uniform block for a frame ``size`` pixels, drawn with the row-vector projection ``drawn``.

    ``eye_to_previous`` takes the eye of this frame to the clip of the frame before, None where there is none, and
    ``weight`` is what this frame weighs against it.
    """
    previous = np.identity(4) if eye_to_previous is None else eye_to_previous
    return (webgpuscene.matrix_bytes(np.linalg.inv(np.asarray(drawn, dtype=np.float64))) + webgpuscene.matrix_bytes(previous)
            + np.array([(1.0 / size[0], 1.0 / size[1], 0.0, 0.0),
                        (0.0 if eye_to_previous is None else 1.0, weight, 0.0, 0.0)], dtype=np.float32).tobytes())


class RayOcclusion:
    """The traced rays of one view's frames, and what has accumulated of them."""

    def __init__(self, device: Device, block_bytes: int) -> None:
        self._device = device
        self._trace = ScreenPass(device, 'rtao', 'trace_fragment', (TextureFormat.RGBA8_UNORM,), (DEPTH, COLOUR, COLOUR),
                                 block_bytes, further=_LAYOUT)
        self._resolve = ScreenPass(device, 'ao_resolve', 'resolve_fragment', (TextureFormat.RGBA16_FLOAT,),
                                   (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED), RESOLVE_BYTES, filter='linear')
        self._view = device.create_buffer(BufferUsage.UNIFORM, _VIEW_BYTES)
        self._group: Optional[tuple[int, BindGroup]] = None
        self._textures: Optional[tuple[Texture, Texture, Texture]] = None
        self._write = 0
        #: The model-view and projection of the frame before, and how many frames have accumulated.
        self._camera: Optional[np.ndarray] = None
        self._age = 0
        self._serial = 0
        self._still = 0

    @property
    def converging(self) -> int:
        """The frames still wanted of a view that stays as it is before its grain is gone."""
        return max(0, SETTLE - self._still)

    def _fit(self, size: tuple[int, int]) -> tuple[Texture, Texture, Texture]:
        half = (max(1, (size[0] + 1) // 2), max(1, (size[1] + 1) // 2))
        if self._textures is None or (self._textures[0].width, self._textures[0].height) != half:
            device = self._device
            self._textures = (device.create_texture(*half, TextureFormat.RGBA8_UNORM, _USAGE),
                              device.create_texture(*half, TextureFormat.RGBA16_FLOAT, _USAGE),
                              device.create_texture(*half, TextureFormat.RGBA16_FLOAT, _USAGE))
            self._trace.release()
            self._resolve.release()
            self._camera, self._age, self._write = None, 0, 0
        return self._textures

    def search(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, block: bytes, drawn: np.ndarray,
               traced: TracedOcclusion) -> Texture:
        """Record the rays and their filter; the visibility (alpha) and bent normal (rgb) at half the size, valid until the next call.

        ``block`` is the occlusion passes' uniform block and ``drawn`` the row-vector projection the frame was drawn with.
        """
        rays_found, first, second = self._fit(gbuffer.size)
        model_view = np.asarray(traced.model_view, dtype=np.float64)
        eye_to_world = np.linalg.inv(model_view)
        camera = model_view @ np.asarray(traced.projection, dtype=np.float64)
        self._view.write(webgpuscene.matrix_bytes(eye_to_world) + np.array([BIAS, 0, 0, 0], np.float32).tobytes())
        if self._group is None or self._group[0] != traced.rays.serial:
            self._group = (traced.rays.serial, self._trace.group([
                AccelerationBinding(0, traced.rays.scene), BufferBinding(1, self._view, size=_VIEW_BYTES)]))
        self._trace.run(frame, (rays_found,), block, (depth, gbuffer.normal, gbuffer.surface), further=self._group[1])
        targets = (first, second)
        written, previous = targets[self._write], targets[1 - self._write]
        moved = self._camera is None or not np.allclose(camera, self._camera, rtol=0.0, atol=1e-7)
        changed = self._serial != traced.rays.serial
        self._still = 0 if moved or changed else self._still + 1
        eye_to_previous = None if self._camera is None else eye_to_world @ self._camera
        # The first frames are averaged evenly, and later ones weigh enough to follow what changes.
        weight = max(NEW_FRAME, 1.0 / (self._age + 1))
        self._resolve.run(frame, (written,), resolve_block(drawn, eye_to_previous, gbuffer.size, weight),
                          (depth, gbuffer.normal, gbuffer.surface, rays_found, previous))
        self._camera, self._serial = camera, traced.rays.serial
        self._age += 1
        self._write = 1 - self._write
        return written

    def release(self) -> None:
        """Give back the targets; the next call makes them again, with no frame before."""
        self._trace.release()
        self._resolve.release()
        self._textures = self._group = self._camera = None
        self._age = self._still = self._write = 0
