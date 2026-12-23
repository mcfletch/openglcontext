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

import collections
import time
import weakref
from collections.abc import Sequence
from typing import Any, Optional, cast

import numpy as np
from OpenGL import vk

from OpenGLContext.render.device import (
    Buffer, BufferUsage, DeviceUnavailable, JoinedRayGeometry, PosedRayGeometry, RayBlock, RayColumns, RayGeometry, RayPlacement, RayScene,
)

__all__ = ['BUILD_INPUT', 'INSTANCE', 'Compaction', 'Structure', 'TopLevel', 'VulkanRayScene', 'bottom_level', 'compact_levels', 'instance_records', 'joined_level',
           'posed_level', 'refit_levels', 'scratch_alignment', 'top_level']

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
        flags: int = vk.VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR
        if updatable:
            flags |= vk.VK_BUILD_ACCELERATION_STRUCTURE_ALLOW_UPDATE_BIT_KHR
        elif kind == vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR:
            # A bottom level that is built once can be copied into the room it needs (:func:`compact_levels`).
            flags |= vk.VK_BUILD_ACCELERATION_STRUCTURE_ALLOW_COMPACTION_BIT_KHR
        info = vk.VkAccelerationStructureBuildGeometryInfoKHR(
            type=kind, flags=flags, mode=vk.VK_BUILD_ACCELERATION_STRUCTURE_MODE_BUILD_KHR, pGeometries=[geometry] * max(len(self.parts), 1))
        sizes = vk.vkGetAccelerationStructureBuildSizesKHR(
            handle, vk.VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, info, list(self.parts) or [count])
        self.device = device
        #: What the build reads, which the structure keeps while it can be built again: its instances and the bottom levels they name.
        self.inputs: tuple[Any, ...] = tuple(inputs)
        structure = self._create(kind, sizes.accelerationStructureSize)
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
        if device.audit is not None:
            device.audit.alias(structure, self)
            self.hold()
        if build:
            self.rebuild(count)
            if kind == vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR and not updatable:
                # A bottom level is built once.  The device holds its scratch and vertices until that build has run, and nothing reads them after.
                self.scratch, self.inputs = None, ()
                self.hold()

    def _create(self, kind: int, size: int) -> Any:
        """Make the structure of ``kind`` in ``size`` bytes of a buffer of its own, and its address; the structure's handle."""
        device = self.device
        handle = device.handle
        #: The buffer the structure lives in.
        self.storage = device.create_buffer(
            BufferUsage.STORAGE, size, device_address=True, extra_usage=vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR, clear=False)
        structure = vk.vkCreateAccelerationStructureKHR(handle, vk.VkAccelerationStructureCreateInfoKHR(buffer=self.storage.handle, size=size, type=kind))
        device.own(self, lambda: vk.vkDestroyAccelerationStructureKHR(handle, structure))
        self.handle = structure
        #: The address instances name the structure by.
        self.address = vk.vkGetAccelerationStructureDeviceAddressKHR(
            handle, vk.VkAccelerationStructureDeviceAddressInfoKHR(accelerationStructure=structure))
        return structure

    def compacted(self, size: int) -> Structure:
        """A bottom level structure of the same triangles in ``size`` bytes, the size :class:`Compaction` found; it holds nothing until :func:`compact_levels` copies this one into it."""
        made = Structure.__new__(Structure)
        made.device, made.parts, made.count, made.inputs, made.scratch = self.device, self.parts, self.count, (), None
        structure = made._create(vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR, size)
        if self.device.audit is not None:
            self.device.audit.alias(structure, made)
            made.hold()
        return made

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


class Compaction:
    """The sizes the bottom level structures built together can be copied into, asked of the device with the uploads that build them."""

    def __init__(self, device: Any, built: Sequence[tuple[weakref.ref[Any], Structure]]) -> None:
        self.device = device
        #: The structures, each with the geometry it is the structure of.
        self.built = list(built)
        count = len(self.built)
        handle = device.handle
        queries = vk.vkCreateQueryPool(handle, vk.VkQueryPoolCreateInfo(queryType=vk.VK_QUERY_TYPE_ACCELERATION_STRUCTURE_COMPACTED_SIZE_KHR, queryCount=count))
        device.own(self, lambda: vk.vkDestroyQueryPool(handle, queries))
        self.queries = queries
        commands = device.timeline.uploads()
        # After the builds, which are in these uploads or in ones that ran before them.
        device.barrier(commands)
        vk.vkCmdResetQueryPool(commands, queries, 0, count)
        vk.vkCmdWriteAccelerationStructuresPropertiesKHR(
            commands, count, [each.handle for _geometry, each in self.built], vk.VK_QUERY_TYPE_ACCELERATION_STRUCTURE_COMPACTED_SIZE_KHR, queries, 0)
        device.timeline.keep(self)
        for _geometry, each in self.built:
            device.timeline.keep(each)
        if device.audit is not None:
            device.audit.uses_resources(commands, [each for _geometry, each in self.built])
        #: The submission whose uploads hold the query.
        self.number = device.timeline.next_number

    def sizes(self) -> Optional[np.ndarray]:
        """The bytes each structure can be copied into, in the order of :attr:`built`; None until the submission that asks has run."""
        if not self.device.timeline.finished(self.number):
            return None
        sizes = np.zeros(len(self.built), np.uint64)
        found = vk.vkGetQueryPoolResults(self.device.handle, self.queries, 0, len(sizes), sizes.nbytes, sizes, 8, vk.VK_QUERY_RESULT_64_BIT)
        return sizes if found == vk.VK_SUCCESS else None


def compact_levels(device: Any, wanted: Sequence[tuple[Structure, int]]) -> list[Structure]:
    """The structure each of ``wanted`` is copied into, which is its size in bytes after it, recorded with the device's uploads, which run ahead of the next submission."""
    copies = [each.compacted(size) for each, size in wanted]
    commands = device.timeline.uploads()
    device.barrier(commands)
    for (source, _size), made in zip(wanted, copies, strict=True):
        vk.vkCmdCopyAccelerationStructureKHR(commands, vk.VkCopyAccelerationStructureInfoKHR(
            src=source.handle, dst=made.handle, mode=vk.VK_COPY_ACCELERATION_STRUCTURE_MODE_COMPACT_KHR))
    device.barrier(commands)
    for source, made in zip((each for each, _size in wanted), copies, strict=True):
        device.timeline.keep(source)
        device.timeline.keep(made)
    if device.audit is not None:
        device.audit.uses_resources(commands, [*(each for each, _size in wanted), *copies])
    return copies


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


def renamed(records: np.ndarray, moved: dict[Structure, Structure]) -> np.ndarray:
    """``records`` (:func:`instance_records`) with the instances of the structures ``moved`` naming the structures they moved to."""
    old = np.array([each.address for each in moved], np.uint64)
    new = np.array([each.address for each in moved.values()], np.uint64)
    order = np.argsort(old)
    old, new = old[order], new[order]
    found = np.minimum(np.searchsorted(old, records['below']), len(old) - 1)
    made = records.copy()
    made['below'] = np.where(old[found] == records['below'], new[found], records['below'])
    return made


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


class _PlacedBlock:
    """What a scene made of a :class:`RayBlock`: the bottom level and the instance record of each placement it placed, in rows that a placement
    leaving gives to the last row, and the placements left out for want of time to make their structures."""

    def __init__(self, block: RayBlock) -> None:
        self.block = block
        self.below: list[Structure] = []
        self.owners: list[RayPlacement] = []
        self._records = np.zeros(0, INSTANCE)
        self.rows: dict[RayPlacement, int] = {}
        self.left: list[RayPlacement] = []

    @property
    def records(self) -> np.ndarray:
        """The instance records of the rows."""
        return self._records[:len(self.owners)]

    def add(self, placements: Sequence[RayPlacement], below: Sequence[Structure], records: np.ndarray) -> None:
        """Hold ``placements``, placed as ``below`` with ``records``, in rows after those held."""
        count, more = len(self.owners), len(placements)
        if count + more > len(self._records):
            grown = np.zeros(max(2 * len(self._records), count + more), INSTANCE)
            grown[:count] = self._records[:count]
            self._records = grown
        self._records[count:count + more] = records
        for row, each in enumerate(placements, count):
            self.rows[each] = row
        self.owners.extend(placements)
        self.below.extend(below)

    def remove(self, placement: RayPlacement) -> None:
        """Let go of ``placement``, held in a row or left out."""
        row = self.rows.pop(placement, None)
        if row is None:
            self.left.remove(placement)
            return
        last = len(self.owners) - 1
        if row != last:
            moved = self.owners[row] = self.owners[last]
            self.below[row] = self.below[last]
            self._records[row] = self._records[last]
            self.rows[moved] = row
        self.owners.pop()
        self.below.pop()

    def rename(self, moved: dict[Structure, Structure]) -> None:
        """Name the structures ``moved`` to in place of those they moved from."""
        count = len(self.owners)
        self.below = [moved.get(each, each) for each in self.below]
        self._records[:count] = renamed(self._records[:count], moved)


class VulkanRayScene(RayScene):
    """Geometry placed in the world, for rays to meet."""

    def __init__(self, device: Any) -> None:
        if not device.ray_queries:
            raise DeviceUnavailable('%s traces no rays' % (device.description,))
        self.device = device
        self._below: weakref.WeakKeyDictionary[RayGeometry | JoinedRayGeometry, Structure] = weakref.WeakKeyDictionary()
        #: The instance records the structure was built from, which name its bottom levels by their addresses, and their bytes; empty while a refit has the
        #: next :meth:`set` build it again.
        self._records = np.zeros(0, INSTANCE)
        self._signature = b''
        #: The top level structure, None before the scene is first set, and what it is built in; counts of the changes of what it holds.
        self.structure: Structure | None = None
        self._top: TopLevel | None = None
        self.version = 0
        #: What was made of the ``fixed`` block of the last call that had one.
        self._block: _PlacedBlock | None = None
        #: How many bottom levels the call being made has made, and the time its first was begun.
        self._built = 0
        self._building = 0.0
        #: The columns of the last call that had every structure of them made, with the rows that have one, the bottom levels of those, and their instance records
        #: but for the places.
        self._columns: tuple[RayColumns, np.ndarray | None, list[Structure], np.ndarray] | None = None
        #: The bottom levels made since their sizes were asked for, with the geometry of each, and the questions asked that have not been answered.
        self._fresh: list[tuple[weakref.ref[Any], Structure]] = []
        self._asked: collections.deque[Compaction] = collections.deque()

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
        if isinstance(geometry, PosedRayGeometry):
            return posed_level(self.device, geometry)
        made = joined_level(self.device, geometry) if isinstance(geometry, JoinedRayGeometry) else bottom_level(self.device, geometry.positions, geometry.indices)[0]
        self._fresh.append((weakref.ref(geometry), made))
        return made

    def compact(self) -> int:
        self.device.alive()
        moved = 0
        if self._asked:
            sizes = self._asked[0].sizes()
            if sizes is not None:
                moved = self._move(self._asked.popleft(), sizes)
        if self._fresh:
            self._asked.append(Compaction(self.device, self._fresh))
            self._fresh = []
        return moved

    def _move(self, asked: Compaction, sizes: np.ndarray) -> int:
        """Copy the structures of ``asked`` that the scene still has into the room ``sizes`` says; how many were.

        A driver that has nothing to give up answers the size a structure has, and the structure is copied the same, so that every driver is on one path.
        """
        wanted = []
        for (geometry, structure), size in zip(asked.built, sizes, strict=True):
            found = geometry()
            if found is not None and self._below.get(found) is structure:
                wanted.append((found, structure, int(size)))
        if not wanted:
            return 0
        copies = compact_levels(self.device, [(structure, size) for _geometry, structure, size in wanted])
        moved = {structure: made for (_geometry, structure, _size), made in zip(wanted, copies, strict=True)}
        for (geometry, _structure, _size), made in zip(wanted, copies, strict=True):
            self._below[geometry] = made
        self._follow(moved)
        return len(moved)

    def _follow(self, moved: dict[Structure, Structure]) -> None:
        """Name the structures ``moved`` to in what the scene keeps of what it placed, and build the top level structure again over them where it names one."""
        def below_of(held: list[Structure]) -> list[Structure]:
            return [moved.get(each, each) for each in held]

        if self._block is not None:
            self._block.rename(moved)
        if self._columns is not None:
            columns, rows, below, template = self._columns
            self._columns = (columns, rows, below_of(below), renamed(template, moved))
        top = self._top
        if top is None:
            return
        records = renamed(self._records, moved)
        if (records['below'] != self._records['below']).any():
            self._records = records
            if self._signature:
                self._signature = records.tobytes()
            top.build(records, below_of(top.below))

    def _place(self, placements: Sequence[RayPlacement]) -> tuple[list[Structure], np.ndarray, list[RayPlacement], list[RayPlacement]]:
        """The bottom levels and the instance records of ``placements``, the placements they are of, and those left out for want of time to make their structures."""
        below = []
        placed = []
        left = []
        for each in placements:
            made = self._below.get(each.geometry)
            if made is None:
                if self._out_of_time():
                    left.append(each)
                    continue
                made = self._below[each.geometry] = self._bottom_level(each.geometry)
            below.append(made)
            placed.append(each)
        records = instance_records([(made.address, each.transform, each.data, each.mask, each.masked)
                                    for made, each in zip(below, placed, strict=True)])
        return below, records, placed, left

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
        placements that move, and a block :meth:`~OpenGLContext.render.device.RayBlock.extended` from it is placed by making what it adds
        and letting go of what it takes away.  The ``moving`` columns keep their geometry, masks and data while the same columns are given, and each call writes
        their places from the array.
        """
        self.device.alive()
        self._built = 0
        self.pending = 0
        below: list[Structure] = []
        records = np.zeros(0, INSTANCE)
        if fixed is not None:
            held = self._placed_block(fixed)
            self.pending += len(held.left)
            below, records = list(held.below), held.records
        if moving is not None and len(moving):
            more_below, more_records, left = self._place_columns(moving)
            self.pending += left
            below.extend(more_below)
            records = np.concatenate([records, more_records]) if len(records) else more_records
        own_below, own_records, _own, own_left = self._place(placements)
        self.pending += len(own_left)
        if len(records):
            records = np.concatenate([records, own_records]) if len(own_records) else records
            below.extend(own_below)
        else:
            records, below = own_records, own_below
        signature = records.tobytes()
        if self.structure is not None and signature == self._signature:
            return False
        self._signature, self._records = signature, records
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

    def _placed_block(self, block: RayBlock) -> _PlacedBlock:
        """What the scene made of ``block``: kept while the block is given again, made from what was made of the block it was extended from
        where the scene holds that one, and made whole otherwise.  The placements left out for want of time are placed by the calls after."""
        held = self._block
        parent = None if block.parent is None else block.parent()
        if held is not None and held.block is block:
            fresh: Sequence[RayPlacement] = ()
        elif held is not None and parent is not None and held.block is parent:
            for each in block.removed:
                held.remove(each)
            held.block, fresh = block, block.added
        else:
            held = self._block = _PlacedBlock(block)
            fresh = block.placements
        if held.left or fresh:
            wanted, held.left = [*held.left, *fresh], []
            below, records, placed, held.left = self._place(wanted)
            held.add(placed, below, records)
        return held
