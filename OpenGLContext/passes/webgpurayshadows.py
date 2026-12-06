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

import dataclasses
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpuscene import LightRecord
from OpenGLContext.scenegraph.light import DirectionalLight
from OpenGLContext.passes.webgpurays import FrameRays
from OpenGLContext.passes.webgpuscreenpass import DEPTH, ScreenPass
from OpenGLContext.render.device import (
    AccelerationBinding, BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, ShaderStages,
    Texture, TextureBinding, TextureFormat, TextureUsage,
)

__all__ = ['BIAS', 'GROUP', 'OWN_RAYS', 'REACH', 'RayShadows', 'ShadowMask', 'casting_mask', 'sampled_records']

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
    BindingLayout(3, BindingKind.STORAGE, ShaderStages.FRAGMENT),
)
#: The bytes of the shadow pass's ``MaskView`` block: a matrix and a vector.
_VIEW_BYTES = 64 + 16
#: How far a ray starts off its surface, in world units.
BIAS = 0.005
#: The lights that are given a ray of their own, in the order of the lamps: the shadow mask's four channels and the rays of the lit surface.
OWN_RAYS = 8
_DIRECTIONAL = 1
#: How far a ray toward a directional light goes.
REACH = 10000.0
_BLOCK_BYTES = 32


def _casts(node: Any) -> bool:
    return bool(getattr(node, 'shadows', True))


def casting_mask(lamps: list, slots: dict[int, int]) -> int:
    """A bit for each light slot whose lamp casts a shadow of its own: ``slots`` maps a lamp's index in ``lamps`` to its slot.

    The lights that cast are given a ray each up to :data:`OWN_RAYS` of them, the directional lights first and then in the order
    of the lamps; a frame with more gives the rest a sampled shadow (:func:`sampled_records`).  Only the first 32 slots have a bit.
    """
    mask = 0
    held = 0
    for lamp, slot in sorted(slots.items(), key=lambda each: (not isinstance(lamps[each[0]][0], DirectionalLight), each[1])):
        if held < OWN_RAYS and slot < 32 and _casts(lamps[lamp][0]):
            mask |= 1 << slot
            held += 1
    return mask


def sampled_records(lamps: list, slots: dict[int, int], records: list[LightRecord], own: int) -> list[LightRecord]:
    """``records``, each point or spot light that casts and has no ray of its own (``own`` is :func:`casting_mask`'s answer) marked as sampled."""
    marked = list(records)
    for lamp, slot in slots.items():
        has_ray = slot < 32 and bool(own >> slot & 1)
        if not has_ray and _casts(lamps[lamp][0]) and records[slot].kind != _DIRECTIONAL:
            marked[slot] = dataclasses.replace(records[slot], sampled=True)
    return marked


class RayShadows:
    """The block that says which lights of a frame trace, over the frame's :class:`~OpenGLContext.passes.webgpurays.FrameRays`."""

    def __init__(self, rays: FrameRays) -> None:
        self.rays = rays
        self.block = rays.device.create_buffer(BufferUsage.UNIFORM, _BLOCK_BYTES)

    @property
    def serial(self) -> int:
        """Counts the changes of the ray scene, so that a bind group naming it is made again with the next."""
        return self.rays.serial

    def update(self, mask: int, seed: int = 0) -> None:
        """The ``mask`` of the lights that trace toward the casters, and the frame's number ``seed`` the sampled shadows' choices are made with."""
        block = np.zeros(8, np.float32)
        block[:2] = np.array([mask, seed & 0xFFFFFFFF], np.uint32).view(np.float32)
        block[4:6] = (BIAS, REACH)
        self.block.write(block)

    def bindings(self, mask: Texture) -> list[Any]:
        """The bindings of :data:`GROUP`, ``mask`` the shadow mask the surfaces that read one read."""
        return [AccelerationBinding(0, self.rays.scene), BufferBinding(1, self.block, size=_BLOCK_BYTES), TextureBinding(2, mask)]


class ShadowMask:
    """The shadow pass of a view: a texture of what the first four casting lights reach of each surface its prepass drew, which is read from the depth alone."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pass = ScreenPass(device, 'rt_shadow_mask', 'mask_fragment', (TextureFormat.RGBA8_UNORM,), (DEPTH,),
                                _VIEW_BYTES, further=_MASK_GROUP)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, webgpuscene.FRAME_BYTES)
        self._texture: Optional[Texture] = None
        self._group: Optional[tuple[tuple[int, Buffer], BindGroup]] = None

    @property
    def texture(self) -> Optional[Texture]:
        """The mask the last frame traced, None before one has."""
        return self._texture

    def run(self, frame: Frame, depth: Texture, projection: np.ndarray, frame_block: bytes, shadows: RayShadows,
            lights: Buffer) -> Texture:
        """Record the pass over the prepass's ``depth``; the mask, the size of the view's targets.

        ``projection`` is the row-vector projection the frame is drawn with, ``frame_block`` the view's ``Frame`` block and
        ``lights`` the frame's light buffer.
        """
        size = (depth.width, depth.height)
        if self._texture is None or (self._texture.width, self._texture.height) != size:
            self._texture = self._device.create_texture(
                *size, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
            self._pass.release()
        self._frame.write(frame_block)
        if self._group is None or self._group[0] != (shadows.serial, lights):
            self._group = ((shadows.serial, lights), self._pass.group([
                AccelerationBinding(0, shadows.rays.scene), BufferBinding(1, shadows.block, size=_BLOCK_BYTES),
                BufferBinding(2, self._frame, size=webgpuscene.FRAME_BYTES), BufferBinding(3, lights)]))
        block = (webgpuscene.matrix_bytes(np.linalg.inv(np.asarray(projection, dtype=np.float64)))
                 + np.array([1.0 / size[0], 1.0 / size[1], 0.0, 0.0], np.float32).tobytes())
        self._pass.run(frame, (self._texture,), block, (depth,), further=self._group[1])
        return self._texture
