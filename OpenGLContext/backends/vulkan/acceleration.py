"""Acceleration structures of a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`.

:class:`VulkanRayScene` is the device's :class:`~OpenGLContext.render.device.RayScene`: a bottom
level structure for each :class:`~OpenGLContext.render.device.RayGeometry` and
:class:`~OpenGLContext.render.device.JoinedRayGeometry`, built once and kept while the geometry is,
and a top level one of the placements, built again when they change.  The ray tracing pipeline
(:mod:`~OpenGLContext.backends.vulkan.raytracing`) builds its structures with the same calls.

A build is recorded with the device's uploads, which run ahead of the next submission, so making a
structure waits for nothing.
"""
from __future__ import annotations

import time
import weakref
from collections.abc import Sequence
from typing import Any, Optional, cast

import numpy as np
from OpenGL import vk

from OpenGLContext.render.device import (
    Buffer, BufferUsage, DeviceUnavailable, JoinedRayGeometry, PosedRayGeometry, RayBlock, RayColumns, RayGeometry, RayPlacement, RayScene,
)

__all__ = ['BUILD_INPUT', 'INSTANCE', 'Structure', 'TopLevel', 'VulkanRayScene', 'bottom_level', 'instance_records', 'joined_level', 'posed_level', 'refit_levels',
           'scratch_alignment', 'top_level']

#: The instances a top level structure has room for when the scene first has fewer.
MINIMUM_INSTANCES = 64
#: The usage of a buffer a structure is built from.
BUILD_INPUT = vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR
#: ``VkAccelerationStructureInstanceKHR``: the transform's three rows; the custom index in the low 24 bits of a word
#: and the mask above it; the shader binding table offset and the flags the same way; the bottom level's address.
INSTANCE = np.dtype([('transform', '<f4', (3, 4)), ('index_mask', '<u4'), ('binding_flags', '<u4'), ('below', '<u8')])


_IDENTITY = np.eye(4, dtype=np.float32)


def scratch_alignment(device: Any) -> int:
    """The alignment of a build's scratch memory on ``device``."""
    found = vk.VkPhysicalDeviceAccelerationStructurePropertiesKHR()
    vk.vkGetPhysicalDeviceProperties2(device.physical, vk.VkPhysicalDeviceProperties2(pNext=found))
    return max(1, int(found.minAccelerationStructureScratchOffsetAlignment))


def _aligned(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


class Structure:
    """An acceleration structure and the buffers it is built from and lives in, its build recorded as it is made.

    A bottom level of several geometries is given ``parts``, the triangles of each: ``geometry`` describes every one of them, their triangles
    one after another in its index buffer, and ``count`` is their sum.
    """

    def __init__(self, device: Any, kind: int, geometry: Any, count: int, inputs: Sequence[Any], build: bool = True, updatable: bool = False,
                 parts: Sequence[int] = ()) -> None:
        handle = device.handle
        #: The triangles of each geometry of a structure of several, () of a structure of one.
        self.parts = tuple(parts)
        alignment = device.scratch_alignment
        flags = vk.VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR
        if updatable:
            flags |= vk.VK_BUILD_ACCELERATION_STRUCTURE_ALLOW_UPDATE_BIT_KHR
        info = vk.VkAccelerationStructureBuildGeometryInfoKHR(
            type=kind, flags=flags, mode=vk.VK_BUILD_ACCELERATION_STRUCTURE_MODE_BUILD_KHR, pGeometries=[geometry] * max(len(self.parts), 1))
        sizes = vk.vkGetAccelerationStructureBuildSizesKHR(
            handle, vk.VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, info, list(self.parts) or [count])
        self.device = device
        #: What the build reads, which the structure keeps while it can be built again: its instances and the bottom levels they name.
        self.inputs: tuple[Any, ...] = tuple(inputs)
        self.storage = device.create_buffer(
            BufferUsage.STORAGE, sizes.accelerationStructureSize, device_address=True,
            extra_usage=vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR, clear=False)
        structure = vk.vkCreateAccelerationStructureKHR(handle, vk.VkAccelerationStructureCreateInfoKHR(
            buffer=self.storage.handle, size=sizes.accelerationStructureSize, type=kind))
        device.own(self, lambda: vk.vkDestroyAccelerationStructureKHR(handle, structure))
        self.handle = structure
        #: The structure's own scratch memory, which each build or refit of it uses in turn; None once a structure built once has been built.
        self.scratch: Any = device.create_buffer(
            BufferUsage.STORAGE, max(sizes.buildScratchSize, sizes.updateScratchSize if updatable else 0) + alignment, device_address=True, clear=False)
        #: The primitives the structure is built over, which a refit names again.
        self.count = count
        #: The range of primitives a refit names, made once: the build records it as it is when it is recorded.
        self.range = vk.VkAccelerationStructureBuildRangeInfoKHR(primitiveCount=count)
        info.dstAccelerationStructure = structure
        info.scratchData = vk.VkDeviceOrHostAddressKHR(deviceAddress=_aligned(self.scratch.address, alignment))
        self._info = info
        self.address = vk.vkGetAccelerationStructureDeviceAddressKHR(
            handle, vk.VkAccelerationStructureDeviceAddressInfoKHR(accelerationStructure=structure))
        if device.audit is not None:
            device.audit.alias(structure, self)
            self.hold()
        if build:
            self.rebuild(count)
            if kind == vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR and not updatable:
                # A bottom level is built once.  The device holds its scratch and vertices until that build has run, and nothing reads them after.
                self.scratch, self.inputs = None, ()
                self.hold()

    def hold(self, below: Sequence[Any] = ()) -> None:
        """Tell the device's audit that the structure is made of its buffers and the bottom levels ``below`` that its instances name."""
        audit = self.device.audit
        if audit is not None:
            audit.hold(self, [self.storage], [*([] if self.scratch is None else [self.scratch]), *self.inputs, *below])

    def rebuild(self, count: int) -> None:
        """Record the build of the structure from its inputs, ``count`` primitives of them, with the device's uploads, which run ahead of the next submission."""
        device = self.device
        ranges: Any = vk.VkAccelerationStructureBuildRangeInfoKHR(primitiveCount=count)
        if self.parts:
            # Each geometry reads its own stretch of the one index buffer, 12 bytes a triangle.
            first = np.concatenate([[0], np.cumsum(self.parts[:-1])])
            ranges = [vk.VkAccelerationStructureBuildRangeInfoKHR(primitiveCount=triangles, primitiveOffset=12 * int(at))
                      for triangles, at in zip(self.parts, first, strict=True)]
        commands = device.timeline.uploads()
        device.barrier(commands)
        vk.vkCmdBuildAccelerationStructuresKHR(commands, 1, [self._info], [ranges])
        device.barrier(commands)
        device.timeline.keep(self)
        device.timeline.keep(self.scratch)
        # The build reads its inputs when the uploads run, which is after the host has written the next ones unless they are in use.
        for each in self.inputs:
            device.timeline.keep(each)
        if device.audit is not None:
            device.audit.uses_resources(commands, [self, self.scratch, *self.inputs])


def bottom_level(device: Any, positions: np.ndarray, indices: np.ndarray) -> tuple[Structure, Any, Any]:
    """``(structure, positions buffer, index buffer)`` of triangles: ``(N, 3)`` float32 and ``(T, 3)`` uint32."""
    vertices = device.create_buffer(BufferUsage.STORAGE, data=positions, device_address=True, extra_usage=BUILD_INPUT)
    corners = device.create_buffer(BufferUsage.STORAGE, data=indices, device_address=True, extra_usage=BUILD_INPUT)
    made = Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR, _triangles(vertices.address, len(positions), corners), len(indices),
                     (vertices, corners))
    return made, vertices, corners


def joined_level(device: Any, geometry: JoinedRayGeometry) -> Structure:
    """The structure of the parts of ``geometry``, one geometry of it each, in their order, so that a hit's geometry index is its part's."""
    positions = np.concatenate([part.positions for part in geometry.parts])
    first = np.cumsum([0] + [len(part.positions) for part in geometry.parts[:-1]])
    indices = np.concatenate([part.indices + np.uint32(at) for part, at in zip(geometry.parts, first, strict=True)])
    vertices = device.create_buffer(BufferUsage.STORAGE, data=positions, device_address=True, extra_usage=BUILD_INPUT)
    corners = device.create_buffer(BufferUsage.STORAGE, data=indices, device_address=True, extra_usage=BUILD_INPUT)
    return Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR, _triangles(vertices.address, len(positions), corners), len(indices),
                     (vertices, corners), parts=[len(part.indices) for part in geometry.parts])


def posed_level(device: Any, geometry: PosedRayGeometry) -> Structure:
    """The structure of the triangles of ``geometry`` over the positions its buffer holds, built so that :func:`refit_levels` can make it again.

    The structure holds its index buffer, the buffer of positions and its scratch memory for as long as it lives.
    """
    corners = device.create_buffer(BufferUsage.STORAGE, data=geometry.indices, device_address=True, extra_usage=BUILD_INPUT)
    # The scene's posed buffers are this device's buffers, made with a device address (VulkanRayScene.posed_buffer).
    vertices: Any = geometry.vertices
    made = Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR, _triangles(vertices.address + 12 * geometry.first, len(geometry.positions), corners),
                     len(geometry.indices), (vertices, corners), updatable=True)
    return made


def _triangles(address: int, count: int, corners: Any) -> Any:
    """The geometry of opaque triangles over ``count`` positions of three floats at the device ``address``, by the indices of ``corners``."""
    return vk.VkAccelerationStructureGeometryKHR(
        geometryType=vk.VK_GEOMETRY_TYPE_TRIANGLES_KHR,
        geometry=vk.VkAccelerationStructureGeometryDataKHR(
            triangles=vk.VkAccelerationStructureGeometryTrianglesDataKHR(
                vertexFormat=vk.VK_FORMAT_R32G32B32_SFLOAT,
                vertexData=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=address),
                vertexStride=12, maxVertex=count - 1, indexType=vk.VK_INDEX_TYPE_UINT32,
                indexData=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=corners.address))),
        flags=vk.VK_GEOMETRY_OPAQUE_BIT_KHR | vk.VK_GEOMETRY_NO_DUPLICATE_ANY_HIT_INVOCATION_BIT_KHR)


def refit_levels(device: Any, refitted: Sequence[Structure], rebuilt: Sequence[Structure] = ()) -> None:
    """Record, with the device's uploads, the refit of each of the ``refitted`` structures (:func:`posed_level`) over what its inputs hold now and the build of
    each of ``rebuilt``, in one call."""
    structures = [*refitted, *rebuilt]
    if not structures:
        return
    infos = []
    for structure in refitted:
        info = structure._info
        info.mode = vk.VK_BUILD_ACCELERATION_STRUCTURE_MODE_UPDATE_KHR
        info.srcAccelerationStructure = structure.handle
        infos.append(info)
    for structure in rebuilt:
        info = structure._info
        # A build reads no source structure, whatever the last refit named.
        info.mode = vk.VK_BUILD_ACCELERATION_STRUCTURE_MODE_BUILD_KHR
        infos.append(info)
    ranges = [structure.range for structure in structures]
    timeline = device.timeline
    commands = timeline.uploads()
    device.barrier(commands)
    vk.vkCmdBuildAccelerationStructuresKHR(commands, len(infos), infos, ranges)
    device.barrier(commands)
    used: list[Any] = []
    for structure in structures:
        used += (structure, structure.scratch, *structure.inputs)
    for each in used:
        timeline.keep(each)
    if device.audit is not None:
        device.audit.uses_resources(commands, used)


def instance_records(placed: Sequence[tuple[int, np.ndarray, int, int] | tuple[int, np.ndarray, int, int, bool]]) -> np.ndarray:
    """``(bottom level address, row-vector 4x4 transform, 24-bit data, 8-bit mask[, masked])`` placements as :data:`INSTANCE` records.

    A ``masked`` placement is flagged not opaque, so that a ray query offers its triangles as candidates.  ``ValueError`` where the data or
    the mask does not fit its bits, which would overflow into the field above.
    """
    records = np.zeros(len(placed), INSTANCE)
    if placed:
        addresses, transforms, data, masks, *masked = zip(*placed, strict=False)
        indices, bits = np.asarray(data, np.int64), np.asarray(masks, np.int64)
        if ((indices >> 24) != 0).any() or ((bits >> 8) != 0).any():
            raise ValueError('an instance has a custom index of 24 bits and a mask of 8, not %d and %d' % (indices.max(), bits.max()))
        records['transform'] = np.asarray(transforms, np.float32).reshape(-1, 4, 4).transpose(0, 2, 1)[:, :3]
        records['index_mask'] = indices.astype(np.uint32) | (bits.astype(np.uint32) << 24)
        flags = np.full(len(placed), int(vk.VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR), np.uint32)
        if masked:
            flags |= np.where(np.asarray(masked[0], bool), int(vk.VK_GEOMETRY_INSTANCE_FORCE_NO_OPAQUE_BIT_KHR), 0).astype(np.uint32)
        records['binding_flags'] = flags << 24
        records['below'] = np.asarray(addresses, np.uint64)
    return records


def top_level(device: Any, records: np.ndarray, below: Sequence[Structure]) -> Structure:
    """The structure of the instances ``records`` (:func:`instance_records`) of the bottom levels ``below``; it may be empty."""
    inputs = device.create_buffer(
        BufferUsage.STORAGE, data=records.tobytes() or bytes(INSTANCE.itemsize), device_address=True, extra_usage=BUILD_INPUT)
    geometry = vk.VkAccelerationStructureGeometryKHR(
        geometryType=vk.VK_GEOMETRY_TYPE_INSTANCES_KHR,
        geometry=vk.VkAccelerationStructureGeometryDataKHR(
            instances=vk.VkAccelerationStructureGeometryInstancesDataKHR(
                data=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=inputs.address))))
    # The structures below are held as long as the one that names them.
    return Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR, geometry, len(records), [inputs, *below])


class TopLevel:
    """A top level structure whose instances are written again and which is built again in place, so that what names it stays good.

    It has room for ``capacity`` instances; one built over fewer reads that many of its inputs.
    """

    def __init__(self, device: Any, capacity: int) -> None:
        self.capacity = capacity
        self.inputs = device.create_buffer(
            BufferUsage.STORAGE, size=capacity * INSTANCE.itemsize, device_address=True, extra_usage=BUILD_INPUT)
        geometry = vk.VkAccelerationStructureGeometryKHR(
            geometryType=vk.VK_GEOMETRY_TYPE_INSTANCES_KHR,
            geometry=vk.VkAccelerationStructureGeometryDataKHR(
                instances=vk.VkAccelerationStructureGeometryInstancesDataKHR(
                    data=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=self.inputs.address))))
        self.structure = Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR, geometry, capacity, [self.inputs], build=False)
        #: The bottom levels the instances name, which the structure holds as long as they are what it was built from.
        self.below: list[Structure] = []

    def build(self, records: np.ndarray, below: list[Structure]) -> None:
        """Write the instances ``records`` of the bottom levels ``below`` and record the build of the structure over them."""
        if len(records):
            self.inputs.write(records.tobytes())
        self.structure.device.timeline.keep(self.below)
        self.below = below
        self.structure.hold(below)
        self.structure.rebuild(len(records))


class VulkanRayScene(RayScene):
    """Geometry placed in the world, for rays to meet."""

    def __init__(self, device: Any) -> None:
        if not device.ray_queries:
            raise DeviceUnavailable('%s traces no rays' % (device.description,))
        self.device = device
        self._below: weakref.WeakKeyDictionary[RayGeometry | JoinedRayGeometry, Structure] = weakref.WeakKeyDictionary()
        #: The instance records the structure was built from, which name its bottom levels by their addresses.
        self._signature = b''
        #: The top level structure, None before the scene is first set, and what it is built in; counts of the changes of what it holds.
        self.structure: Structure | None = None
        self._top: TopLevel | None = None
        self.version = 0
        #: The ``fixed`` block of the last call that had every structure of it made, with its bottom levels and instance records.
        self._block: tuple[RayBlock, list[Structure], np.ndarray] | None = None
        #: How many bottom levels the call being made has made, and the time its first was begun.
        self._built = 0
        self._building = 0.0
        #: The columns of the last call that had every structure of them made, with the rows that have one, the bottom levels of those, and their instance records
        #: but for the places.
        self._columns: tuple[RayColumns, np.ndarray | None, list[Structure], np.ndarray] | None = None

    def posed_buffer(self, count: int) -> Buffer:
        return cast(Buffer, self.device.create_buffer(BufferUsage.STORAGE, size=12 * max(int(count), 1), device_address=True, extra_usage=BUILD_INPUT))

    def refit(self, geometries: Sequence[PosedRayGeometry], rebuild: Sequence[PosedRayGeometry] = ()) -> None:
        self.device.alive()
        below = self._below
        refitted = [made for each in geometries if (made := below.get(each)) is not None]
        rebuilt = [made for each in rebuild if (made := below.get(each)) is not None]
        if refitted or rebuilt:
            refit_levels(self.device, refitted, rebuilt)
            # The top level is built again over the structures as they are now, whatever the next set places.
            self._signature = b''

    def _out_of_time(self) -> bool:
        """Whether the time allowed for making structures, counted from the first the call made, has gone; the call makes one at least."""
        return self.build_seconds is not None and self._built > 0 and time.perf_counter() - self._building > self.build_seconds

    def built(self, geometry: JoinedRayGeometry) -> bool:
        return geometry in self._below

    def prepare(self, geometries: Sequence[JoinedRayGeometry]) -> int:
        self.device.alive()
        self._built = 0
        left = 0
        for geometry in geometries:
            if geometry in self._below:
                continue
            if self._out_of_time():
                left += 1
                continue
            self._below[geometry] = self._bottom_level(geometry)
        return left

    def _bottom_level(self, geometry: RayGeometry | JoinedRayGeometry) -> Structure:
        """The bottom level structure of ``geometry``, counted against the time the call has to make them.

        A posed geometry's is built from the buffer that holds its positions, any other's from its own.
        """
        if not self._built:
            self._building = time.perf_counter()
        self._built += 1
        if isinstance(geometry, JoinedRayGeometry):
            return joined_level(self.device, geometry)
        if isinstance(geometry, PosedRayGeometry):
            return posed_level(self.device, geometry)
        return bottom_level(self.device, geometry.positions, geometry.indices)[0]

    def _place(self, placements: Sequence[RayPlacement]) -> tuple[list[Structure], np.ndarray, int]:
        """The bottom levels and the instance records of ``placements``, and how many were left out for want of time to make their structures."""
        below = []
        placed = []
        left = 0
        for each in placements:
            made = self._below.get(each.geometry)
            if made is None:
                if self._out_of_time():
                    left += 1
                    continue
                made = self._below[each.geometry] = self._bottom_level(each.geometry)
            below.append(made)
            placed.append(each)
        records = instance_records([(made.address, each.transform, each.data, each.mask, each.masked)
                                    for made, each in zip(below, placed, strict=True)])
        return below, records, left

    def _place_columns(self, columns: RayColumns) -> tuple[list[Structure], np.ndarray, int]:
        """The bottom levels and the instance records of ``columns``, and how many rows were left out for want of time to make their structures.

        What does not depend on the places is made once while the same columns are given and every structure of them has been made; the places are written from the array.
        """
        held = self._columns
        if held is None or held[0] is not columns:
            below: list[Structure] = []
            keep = np.ones(len(columns), dtype=bool)
            left = 0
            for row, geometry in enumerate(columns.geometries):
                made = self._below.get(geometry)
                if made is None:
                    if self._out_of_time():
                        left += 1
                        keep[row] = False
                        continue
                    made = self._below[geometry] = self._bottom_level(geometry)
                below.append(made)
            rows = None if keep.all() else keep
            chosen = np.flatnonzero(keep)
            template = instance_records([(made.address, _IDENTITY, int(columns.data[row]), int(columns.masks[row]), bool(columns.masked[row]))
                                         for made, row in zip(below, chosen, strict=True)])
            held = (columns, rows, below, template)
            self._columns = held if not left else None
            if left:
                return below, self._with_places(held), left
        return held[2], self._with_places(held), 0

    @staticmethod
    def _with_places(held: tuple[RayColumns, np.ndarray | None, list[Structure], np.ndarray]) -> np.ndarray:
        """The instance records of the columns ``held``, their places written."""
        columns, rows, _below, template = held
        records = template.copy()
        transforms = columns.transforms if rows is None else columns.transforms[rows]
        records['transform'] = transforms.transpose(0, 2, 1)[:, :3]
        return records

    def set(self, placements: Sequence[RayPlacement], fixed: Optional[RayBlock] = None, moving: Optional[RayColumns] = None) -> bool:
        """Place the scene's geometry: ``fixed``, ``moving`` and then ``placements``; True where the top level structure is another one, after which bind groups naming the scene are made again.

        A change that fits the room the structure has is built in place and answers False; :attr:`version` counts every change.

        What is made of a ``fixed`` block is kept while the block is given again, which leaves the work of a call that is the few
        placements that move.  The ``moving`` columns keep their geometry, masks and data while the same columns are given, and each call writes
        their places from the array.
        """
        self.device.alive()
        self._built = 0
        self.pending = 0
        below: list[Structure] = []
        records = np.zeros(0, INSTANCE)
        if fixed is not None:
            held = self._block
            if held is None or held[0] is not fixed:
                found = self._place(fixed.placements)
                self.pending += found[2]
                held = (fixed, found[0], found[1]) if not found[2] else None
                if held is not None:
                    self._block = held
                else:
                    self._block = None
                    held = (fixed, found[0], found[1])
            below, records = list(held[1]), held[2]
        if moving is not None and len(moving):
            more_below, more_records, left = self._place_columns(moving)
            self.pending += left
            below.extend(more_below)
            records = np.concatenate([records, more_records]) if len(records) else more_records
        own_below, own_records, left = self._place(placements)
        self.pending += left
        if len(records):
            records = np.concatenate([records, own_records]) if len(own_records) else records
            below.extend(own_below)
        else:
            records, below = own_records, own_below
        signature = records.tobytes()
        if self.structure is not None and signature == self._signature:
            return False
        self._signature = signature
        self.version += 1
        top = self._top
        if top is not None and len(records) <= top.capacity:
            # The instances are written again and the structure built over them again: what names it is still good.
            top.build(records, below)
            return False
        self._top = top = TopLevel(self.device, max(len(records) + len(records) // 2, MINIMUM_INSTANCES))
        top.build(records, below)
        self.structure = top.structure
        return True
