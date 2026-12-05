"""Shadows traced by ray query for the raster pass, on a device with ray queries.

:class:`RayShadows` holds the block the lit surface reads
(``shaders/slang/_lit_rays.slang``) beside the frame's ray scene
(:mod:`~OpenGLContext.passes.webgpurays`): which lights cast, and how far a ray
starts off a surface.  It names no graphics API.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from OpenGLContext.passes.webgpurays import FrameRays
from OpenGLContext.render.device import AccelerationBinding, BindingKind, BindingLayout, BufferBinding, BufferUsage, ShaderStages

__all__ = ['BIAS', 'GROUP', 'REACH', 'RayShadows', 'casting_mask']

#: The bind group of the lit pipelines that trace, group 4: the ray scene and the block.
GROUP = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
)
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

    def bindings(self) -> list[Any]:
        """The bindings of :data:`GROUP`."""
        return [AccelerationBinding(0, self.rays.scene), BufferBinding(1, self.block, size=_BLOCK_BYTES)]
