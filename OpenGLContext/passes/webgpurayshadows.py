"""Shadows traced by ray query for the raster pass, on a device with ray queries.

:class:`RayShadows` holds the ray scene of a frame's shadow casters and the
block the lit surface reads (``shaders/slang/_lit_rays.slang``): which lights
cast, and how far a ray starts off a surface.  It names no graphics API; the
device builds what rays traverse.
"""
from __future__ import annotations

import weakref
from collections.abc import Iterable
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import (
    AccelerationBinding, BindingKind, BindingLayout, BufferBinding, BufferUsage, Device, RayGeometry, RayPlacement,
    ShaderStages,
)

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
    """The ray scene of one device's frames, and the block that says which lights trace."""

    def __init__(self, device: Device) -> None:
        self.scene = device.create_ray_scene()
        self.block = device.create_buffer(BufferUsage.UNIFORM, _BLOCK_BYTES)
        #: Counts the scenes built, so that a bind group naming one is made again with the next.
        self.serial = 0
        self._geometry: weakref.WeakKeyDictionary[Any, RayGeometry] = weakref.WeakKeyDictionary()

    def geometry(self, mesh: Any) -> Optional[RayGeometry]:
        """The triangles rays meet of the pass's mesh ``mesh``, the same object while the mesh is; None where it has none."""
        found = self._geometry.get(mesh)
        if found is None:
            arrays = mesh.arrays
            if arrays is None:
                return None
            positions = np.asarray(arrays.attributes['POSITION'], dtype=np.float32)
            indices = arrays.indices
            if indices is None:
                indices = np.arange(len(positions) - len(positions) % 3, dtype=np.uint32)
            if len(indices) < 3:
                return None
            found = self._geometry[mesh] = RayGeometry(positions, np.asarray(indices, dtype=np.uint32))
        return found

    def update(self, casters: Iterable[tuple[Any, np.ndarray]], mask: int) -> None:
        """The frame's ``(mesh, world)`` casters, and the ``mask`` of the lights that trace toward them."""
        placed = []
        for mesh, world in casters:
            geometry = self.geometry(mesh)
            if geometry is not None:
                placed.append(RayPlacement(geometry, world))
        if self.scene.set(placed):
            self.serial += 1
        block = np.zeros(8, np.float32)
        block[:1] = np.array([mask], np.uint32).view(np.float32)
        block[4:6] = (BIAS, REACH)
        self.block.write(block)

    def bindings(self) -> list[Any]:
        """The bindings of :data:`GROUP`."""
        return [AccelerationBinding(0, self.scene), BufferBinding(1, self.block, size=_BLOCK_BYTES)]
