"""Shadows traced by ray query for the raster pass, on a device with ray queries.

:class:`RayShadows` holds the block the lit surface reads
(``shaders/slang/_lit_rays.slang``) beside the frame's ray scene
(:mod:`~OpenGLContext.passes.webgpurays`): which lights cast, and how far a ray
starts off a surface.  :class:`ShadowMask` traces the shadows of the surfaces a
view's prepass drew (``shaders/slang/rt_shadow_mask.slang``), one ray a pixel
however often it is drawn over, for the colour passes to read.  It names no
graphics API.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpugbuffer import GBufferTextures
from OpenGLContext.passes.webgpurays import FrameRays
from OpenGLContext.passes.webgpuscreenpass import COLOUR, DEPTH, ScreenPass
from OpenGLContext.render.device import (
    AccelerationBinding, BindGroup, BindingKind, BindingLayout, BufferBinding, BufferUsage, Device, Frame, ShaderStages,
    Texture, TextureBinding, TextureFormat, TextureUsage,
)

__all__ = ['BIAS', 'GROUP', 'REACH', 'RayShadows', 'ShadowMask', 'casting_mask']

#: The bind group of the lit pipelines that trace, group 4: the ray scene, the block and the mask the shadow pass traced.
GROUP = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),
)
#: The shadow pass's own group: the ray scene, the block and the view's ``Frame`` block.
_MASK_GROUP = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
)
#: The bytes of the shadow pass's ``MaskView`` block: a matrix and a vector.
_VIEW_BYTES = 64 + 16
#: How far a ray starts off its surface, in world units.
BIAS = 0.005
#: How far a ray toward a directional light goes.
REACH = 10000.0
_BLOCK_BYTES = 32


def casting_mask(lamps: list, slots: dict[int, int]) -> int:
    """A bit for each light slot whose lamp casts: ``slots`` maps a lamp's index in ``lamps`` to its slot."""
    mask = 0
    for lamp, slot in slots.items():
        if getattr(lamps[lamp][0], 'shadows', True):
            mask |= 1 << slot
    return mask


class RayShadows:
    """The block that says which lights of a frame trace, over the frame's :class:`~OpenGLContext.passes.webgpurays.FrameRays`."""

    def __init__(self, rays: FrameRays) -> None:
        self.rays = rays
        self.block = rays.device.create_buffer(BufferUsage.UNIFORM, _BLOCK_BYTES)

    @property
    def serial(self) -> int:
        """Counts the changes of the ray scene, so that a bind group naming it is made again with the next."""
        return self.rays.serial

    def update(self, mask: int) -> None:
        """The ``mask`` of the lights that trace toward the casters."""
        block = np.zeros(8, np.float32)
        block[:1] = np.array([mask], np.uint32).view(np.float32)
        block[4:6] = (BIAS, REACH)
        self.block.write(block)

    def bindings(self, mask: Texture) -> list[Any]:
        """The bindings of :data:`GROUP`, ``mask`` the shadow mask the surfaces that read one read."""
        return [AccelerationBinding(0, self.rays.scene), BufferBinding(1, self.block, size=_BLOCK_BYTES), TextureBinding(2, mask)]


class ShadowMask:
    """The shadow pass of a view: a texture of what the first four casting lights reach of each surface its prepass drew."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pass = ScreenPass(device, 'rt_shadow_mask', 'mask_fragment', (TextureFormat.RGBA8_UNORM,), (DEPTH, COLOUR, COLOUR),
                                _VIEW_BYTES, further=_MASK_GROUP)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, webgpuscene.FRAME_BYTES)
        self._texture: Optional[Texture] = None
        self._group: Optional[tuple[int, BindGroup]] = None

    @property
    def texture(self) -> Optional[Texture]:
        """The mask the last frame traced, None before one has."""
        return self._texture

    def run(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray, frame_block: bytes,
            shadows: RayShadows) -> Texture:
        """Record the pass over the prepass's ``depth`` and ``gbuffer``; the mask, the size of the view's targets.

        ``projection`` is the row-vector projection the frame is drawn with and ``frame_block`` the view's ``Frame`` block.
        """
        size = gbuffer.size
        if self._texture is None or (self._texture.width, self._texture.height) != size:
            self._texture = self._device.create_texture(
                *size, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
            self._pass.release()
        self._frame.write(frame_block)
        if self._group is None or self._group[0] != shadows.serial:
            self._group = (shadows.serial, self._pass.group([
                AccelerationBinding(0, shadows.rays.scene), BufferBinding(1, shadows.block, size=_BLOCK_BYTES),
                BufferBinding(2, self._frame, size=webgpuscene.FRAME_BYTES)]))
        block = (webgpuscene.matrix_bytes(np.linalg.inv(np.asarray(projection, dtype=np.float64)))
                 + np.array([1.0 / size[0], 1.0 / size[1], 0.0, 0.0], np.float32).tobytes())
        self._pass.run(frame, (self._texture,), block, (depth, gbuffer.normal, gbuffer.surface), further=self._group[1])
        return self._texture
