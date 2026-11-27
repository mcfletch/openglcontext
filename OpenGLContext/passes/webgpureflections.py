"""Screen-space reflections on WebGPU: the pyramid, the trace, the filter and the correction of one view's frames.

The draws of :class:`~OpenGLContext.passes.screenspacereflections.ScreenSpaceReflections`, in WGSL, on the G-buffer of
:mod:`OpenGLContext.passes.webgpugbuffer`:

1. ``shaders/hiz.wgsl`` makes the nearest-depth pyramid of the frame's depth (:class:`WebGPUHiZ`), a level a draw.
2. ``shaders/ssr_trace.wgsl`` sends one ray a pixel at half resolution through it, and shades the hit with the previous frame's colour.
3. ``shaders/ssr_resolve.wgsl`` filters the rays, radiance and coverage together, and blends them with the frame before.
4. ``shaders/ssr_apply.wgsl`` replaces the covered share of the image-based specular light by what the rays found.

A frame with no frame before it traces nothing. :meth:`WebGPUReflections.remember` keeps a finished frame's colour and depth for the next.
The pyramid's rows are counted from the bottom, as the trace's arithmetic counts them; every other texture's run from the top.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.hiz import level_count
from OpenGLContext.passes.screenspacereflections import DEFAULT_REACH, DEFAULT_THICKNESS, ITERATIONS, NEW_FRAME
from OpenGLContext.passes.shadersource import wgsl_label, wgsl_source
from OpenGLContext.passes.webgpugbuffer import GBufferTextures
from OpenGLContext.passes.webgpuscreenpass import COLOUR, DEPTH, SAMPLED, ScreenPass
from OpenGLContext.render.device import (
    BindGroup, BindingLayout, Device, Frame, Pipeline, ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render.state import PipelineState

__all__ = ['BLOCK_BYTES', 'FORMATS', 'WebGPUHiZ', 'WebGPUReflections', 'block', 'unsupported_reason']

#: The bytes of the uniform block the draws read: three matrices and three vectors.
BLOCK_BYTES = 3 * 64 + 3 * 16

#: The formats the pass renders to besides the G-buffer's: the pyramid and the kept depth are 32-bit float, the rest 16-bit.
FORMATS = (TextureFormat.R32_FLOAT, TextureFormat.RGBA16_FLOAT)

_PREFIX = ('fullscreen.wgsl', 'octahedral.wgsl', 'gbuffer_view.wgsl')
_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot trace reflections, or None where it can: a format the passes write is not one it renders to."""
    for format in FORMATS:
        if not device.can_render_to(format):
            return 'the device cannot render to %s' % (format.value,)
    return None


def block(projection: np.ndarray, eye_to_previous: np.ndarray, size: tuple[int, int], traced: tuple[int, int], max_roughness: float,
          thickness: float, number: int, reach: float, usable: bool, top_level: int, new_frame: float) -> bytes:
    """The uniform block of a frame ``size`` pixels across and high whose rays are ``traced`` of it.

    ``projection`` is the row-vector matrix the frame was drawn with, ``eye_to_previous`` takes the eye of this frame to the clip of
    the frame before, and ``usable`` says that there is one.
    """
    matrix = np.asarray(projection, dtype=np.float64)
    return (webgpuscene.matrix_bytes(np.linalg.inv(matrix)) + webgpuscene.matrix_bytes(matrix)
            + webgpuscene.matrix_bytes(eye_to_previous) + np.array([
                (max_roughness, thickness, float(number % 64), reach),
                (1.0 / size[0], 1.0 / size[1], 1.0 / traced[0], 1.0 / traced[1]),
                (1.0 if usable else 0.0, float(ITERATIONS), float(top_level), new_frame)], dtype=np.float32).tobytes())


class WebGPUHiZ:
    """The nearest-depth pyramid of one view's depth, rebuilt each frame (:class:`~OpenGLContext.passes.hiz.HiZ`)."""

    def __init__(self, device: Device) -> None:
        self._device = device
        source = wgsl_source('fullscreen.wgsl', 'hiz.wgsl')
        label = wgsl_label('fullscreen.wgsl', 'hiz.wgsl')
        self._copy = self._pipeline(source, 'hiz_copy', BindingLayout(0, DEPTH, ShaderStages.FRAGMENT), label)
        self._reduce = self._pipeline(source, 'hiz_reduce', BindingLayout(1, COLOUR, ShaderStages.FRAGMENT), label)
        self._texture: Optional[Texture] = None
        self._groups: dict[tuple[object, ...], BindGroup] = {}

    def _pipeline(self, source: str, entry: str, binding: BindingLayout, label: str) -> Pipeline:
        return self._device.create_pipeline(pipelines.description(
            PipelineState(), shader=source, vertex_entry='screen_vertex', fragment_entry=entry, bind_groups=((binding,),),
            color_format=TextureFormat.R32_FLOAT, label=label))

    @property
    def levels(self) -> int:
        """The levels the pyramid has, or 0 before it is built."""
        return self._texture.mip_levels if self._texture is not None else 0

    def build(self, frame: Frame, depth: Texture) -> Texture:
        """Record the pyramid of ``depth``; the texture, valid until the next call."""
        size = (depth.width, depth.height)
        texture = self._texture
        if texture is None or (texture.width, texture.height) != size:
            texture = self._texture = self._device.create_texture(
                *size, TextureFormat.R32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
                mip_levels=level_count(*size))
            self._groups.clear()
        for level in range(texture.mip_levels):
            pipeline = self._copy if level == 0 else self._reduce
            key: tuple[object, ...] = (level, depth if level == 0 else None)
            group = self._groups.get(key)
            if group is None:
                binding = TextureBinding(0, depth) if level == 0 else TextureBinding(1, texture, levels=(level - 1, 1))
                group = self._groups[key] = self._device.create_bind_group(pipeline, 0, [binding])
            with begin_pass(frame, texture, None, clear=(1.0, 0.0, 0.0, 1.0), color_level=level) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, group)
                encoder.draw(3)
        return texture

    def release(self) -> None:
        """Give back the pyramid; the next :meth:`build` makes it again."""
        self._texture = None
        self._groups.clear()


class WebGPUReflections:
    """The trace, the filter and the correction of one view's frames, and the colour of the frame before."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._hiz = WebGPUHiZ(device)
        rgba = TextureFormat.RGBA16_FLOAT
        trace = (*_PREFIX, 'ssr_trace.wgsl')
        resolve = (*_PREFIX, 'ssr_resolve.wgsl')
        apply = ('fullscreen.wgsl', 'ssr_apply.wgsl')
        history = ('fullscreen.wgsl', 'ssr_history.wgsl')
        self._trace = ScreenPass(device, wgsl_source(*trace), 'trace_fragment', (rgba,),
                                 (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), BLOCK_BYTES, label=wgsl_label(*trace), filter='linear')
        self._resolve = ScreenPass(device, wgsl_source(*resolve), 'resolve_fragment', (rgba,),
                                   (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED), BLOCK_BYTES, label=wgsl_label(*resolve), filter='linear')
        self._apply = ScreenPass(device, wgsl_source(*apply), 'apply_fragment', (rgba, rgba),
                                 (COLOUR, COLOUR, COLOUR, COLOUR, COLOUR), BLOCK_BYTES, label=wgsl_label(*apply))
        self._keep_depth = ScreenPass(device, wgsl_source(*history), 'depth_copy_fragment', (TextureFormat.R32_FLOAT,),
                                      (DEPTH,), 16, label=wgsl_label(*history))
        self._size: Optional[tuple[int, int]] = None
        self._textures: dict[str, Texture] = {}
        #: Which of the two filtered textures the next resolve writes, the other being the one before.
        self._write = 0
        self._has_history = False
        self._previous_projection: Optional[np.ndarray] = None
        self._history: Optional[Texture] = None
        self._history_depth: Optional[Texture] = None

    def _fit(self, size: tuple[int, int]) -> None:
        if self._size == size:
            return
        if self._size is not None:
            # a resize: what was kept is of another size's frame
            self._has_history = False
            self._previous_projection = None
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        sizes = {'traced': half, 'filtered0': size, 'filtered1': size, 'corrected': size, 'specular': size}
        self._textures = {name: self._device.create_texture(*extent, TextureFormat.RGBA16_FLOAT, _USAGE) for name, extent in sizes.items()}
        for each in (self._trace, self._resolve, self._apply, self._keep_depth):
            each.release()
        self._size = size
        self._write = 0

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, max_roughness: float, thickness: float = DEFAULT_THICKNESS, reach: float = DEFAULT_REACH,
              number: int = 0, ambient_specular: Optional[Texture] = None) -> tuple[Texture, Texture]:
        """Record the reflections: ``scene`` with them traced, and the image-based specular light they leave uncovered.

        ``projection`` is what the frame was drawn with and ``model_view`` the camera's world-to-eye matrix, in the row-vector
        convention, without jitter. Both textures answered are valid until the next call.
        """
        size = gbuffer.size
        self._fit(size)
        pyramid = self._hiz.build(frame, depth)
        usable = self._has_history and self._previous_projection is not None and self._history is not None
        eye_to_previous = np.identity(4)
        if usable:
            assert self._previous_projection is not None
            eye_to_previous = np.linalg.inv(np.asarray(model_view, dtype=np.float64)) @ self._previous_projection
        traced = self._textures['traced']
        previous = self._textures['filtered%d' % (1 - self._write)]
        written = self._textures['filtered%d' % self._write]
        packed = block(projection, eye_to_previous, size, (traced.width, traced.height), max_roughness, thickness, number, reach, usable,
                       self._hiz.levels - 1, NEW_FRAME)
        # With no frame before, the trace stops at its first test and reads neither history texture.
        history = self._history if usable and self._history is not None else scene
        history_depth = self._history_depth if usable and self._history_depth is not None else pyramid
        self._trace.run(frame, (traced,), packed, (depth, gbuffer.normal, gbuffer.surface, pyramid, history, history_depth), clear=(0.0,) * 4)
        self._resolve.run(frame, (written,), packed, (depth, gbuffer.normal, gbuffer.surface, traced, previous), clear=(0.0,) * 4)
        probe = ambient_specular if ambient_specular is not None else gbuffer.ambient_specular
        corrected, specular = self._textures['corrected'], self._textures['specular']
        self._apply.run(frame, (corrected, specular), packed, (scene, gbuffer.surface, probe, gbuffer.specular_weight, written),
                        clear=(0.0,) * 4)
        self._write = 1 - self._write
        return corrected, specular

    def remember(self, frame: Frame, shown: Texture, model_projection: np.ndarray, depth: Texture) -> None:
        """Record the copy of ``shown``, the finished colour of the frame, and of its ``depth`` for the next frame's rays to read."""
        size = (shown.width, shown.height)
        if self._history is None or (self._history.width, self._history.height) != size:
            self._history = self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE)
        if self._history_depth is None or (self._history_depth.width, self._history_depth.height) != (depth.width, depth.height):
            self._history_depth = self._device.create_texture(depth.width, depth.height, TextureFormat.R32_FLOAT, _USAGE)
        frame.copy_texture(shown, self._history, shown.width, shown.height)
        self._keep_depth.run(frame, (self._history_depth,), bytes(16), (depth,))
        self._previous_projection = np.asarray(model_projection, dtype=np.float64)
        self._has_history = True

    def release(self) -> None:
        """Give back the targets and the history; the next call makes them again."""
        self._hiz.release()
        for each in (self._trace, self._resolve, self._apply, self._keep_depth):
            each.release()
        self._textures = {}
        self._history = self._history_depth = None
        self._size = None
        self._has_history = False
        self._previous_projection = None


