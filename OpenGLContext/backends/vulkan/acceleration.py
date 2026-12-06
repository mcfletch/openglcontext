"""Acceleration structures of a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`.

:class:`VulkanRayScene` is the device's :class:`~OpenGLContext.render.device.RayScene`: a bottom
level structure for each :class:`~OpenGLContext.render.device.RayGeometry`, built once and kept while
the geometry is, and a top level one of the placements, built again when they change.  The ray tracing
pipeline (:mod:`~OpenGLContext.backends.vulkan.raytracing`) builds its structures with the same calls.

A build is recorded with the device's uploads, which run ahead of the next submission, so making a
structure waits for nothing.
"""
from __future__ import annotations

import time
import weakref
from collections.abc import Sequence
from typing import Any

import numpy as np
from OpenGL import vk

from OpenGLContext.render.device import BufferUsage, DeviceUnavailable, RayGeometry, RayPlacement, RayScene

__all__ = ['BUILD_INPUT', 'INSTANCE', 'Structure', 'VulkanRayScene', 'bottom_level', 'instance_records', 'scratch_alignment', 'top_level']

#: The usage of a buffer a structure is built from.
BUILD_INPUT = vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR
#: ``VkAccelerationStructureInstanceKHR``: the transform's three rows; the custom index in the low 24 bits of a word
#: and the mask above it; the shader binding table offset and the flags the same way; the bottom level's address.
INSTANCE = np.dtype([('transform', '<f4', (3, 4)), ('index_mask', '<u4'), ('binding_flags', '<u4'), ('below', '<u8')])


def scratch_alignment(device: Any) -> int:
    """The alignment of a build's scratch memory on ``device``."""
    found = vk.VkPhysicalDeviceAccelerationStructurePropertiesKHR()
    vk.vkGetPhysicalDeviceProperties2(device.physical, vk.VkPhysicalDeviceProperties2(pNext=found))
    return max(1, int(found.minAccelerationStructureScratchOffsetAlignment))


def _aligned(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


class Structure:
    """An acceleration structure and the buffers it is built from and lives in, its build recorded as it is made."""

    def __init__(self, device: Any, kind: int, geometry: Any, count: int, inputs: Sequence[Any]) -> None:
        handle = device.handle
        alignment = device.scratch_alignment
        info = vk.VkAccelerationStructureBuildGeometryInfoKHR(
            type=kind, flags=vk.VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR,
            mode=vk.VK_BUILD_ACCELERATION_STRUCTURE_MODE_BUILD_KHR, pGeometries=[geometry])
        sizes = vk.vkGetAccelerationStructureBuildSizesKHR(
            handle, vk.VK_ACCELERATION_STRUCTURE_BUILD_TYPE_DEVICE_KHR, info, [count])
        self.inputs = tuple(inputs)
        self.storage = device.create_buffer(
            BufferUsage.STORAGE, sizes.accelerationStructureSize, device_address=True,
            extra_usage=vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR, clear=False)
        structure = vk.vkCreateAccelerationStructureKHR(handle, vk.VkAccelerationStructureCreateInfoKHR(
            buffer=self.storage.handle, size=sizes.accelerationStructureSize, type=kind))
        device.own(self, lambda: vk.vkDestroyAccelerationStructureKHR(handle, structure))
        self.handle = structure
        scratch = device.create_buffer(
            BufferUsage.STORAGE, sizes.buildScratchSize + alignment, device_address=True, clear=False)
        info.dstAccelerationStructure = structure
        info.scratchData = vk.VkDeviceOrHostAddressKHR(deviceAddress=_aligned(scratch.address, alignment))
        ranges = vk.VkAccelerationStructureBuildRangeInfoKHR(primitiveCount=count)
        commands = device.timeline.uploads()
        device.barrier(commands)
        vk.vkCmdBuildAccelerationStructuresKHR(commands, 1, [info], [ranges])
        device.barrier(commands)
        device.timeline.keep(self)
        device.timeline.keep(scratch)
        self.address = vk.vkGetAccelerationStructureDeviceAddressKHR(
            handle, vk.VkAccelerationStructureDeviceAddressInfoKHR(accelerationStructure=structure))


def bottom_level(device: Any, positions: np.ndarray, indices: np.ndarray) -> tuple[Structure, Any, Any]:
    """``(structure, positions buffer, index buffer)`` of triangles: ``(N, 3)`` float32 and ``(T, 3)`` uint32."""
    vertices = device.create_buffer(BufferUsage.STORAGE, data=positions, device_address=True, extra_usage=BUILD_INPUT)
    corners = device.create_buffer(BufferUsage.STORAGE, data=indices, device_address=True, extra_usage=BUILD_INPUT)
    geometry = vk.VkAccelerationStructureGeometryKHR(
        geometryType=vk.VK_GEOMETRY_TYPE_TRIANGLES_KHR,
        geometry=vk.VkAccelerationStructureGeometryDataKHR(
            triangles=vk.VkAccelerationStructureGeometryTrianglesDataKHR(
                vertexFormat=vk.VK_FORMAT_R32G32B32_SFLOAT,
                vertexData=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=vertices.address),
                vertexStride=12, maxVertex=len(positions) - 1, indexType=vk.VK_INDEX_TYPE_UINT32,
                indexData=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=corners.address))),
        flags=vk.VK_GEOMETRY_OPAQUE_BIT_KHR)
    made = Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR, geometry, len(indices),
                     (vertices, corners))
    return made, vertices, corners


def instance_records(placed: Sequence[tuple[int, np.ndarray, int, int]]) -> np.ndarray:
    """``(bottom level address, row-vector 4x4 transform, 24-bit data, 8-bit mask)`` placements as :data:`INSTANCE` records."""
    records = np.zeros(len(placed), INSTANCE)
    if placed:
        addresses, transforms, data, masks = zip(*placed, strict=True)
        records['transform'] = np.asarray(transforms, np.float32).reshape(-1, 4, 4).transpose(0, 2, 1)[:, :3]
        records['index_mask'] = np.asarray(data, np.uint32) | (np.asarray(masks, np.uint32) << 24)
        records['binding_flags'] = int(vk.VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR) << 24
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


class VulkanRayScene(RayScene):
    """Geometry placed in the world, for rays to meet."""

    def __init__(self, device: Any) -> None:
        if not device.ray_queries:
            raise DeviceUnavailable('%s traces no rays' % (device.description,))
        self.device = device
        self._below: weakref.WeakKeyDictionary[RayGeometry, Structure] = weakref.WeakKeyDictionary()
        #: The instance records the structure was built from, which name its bottom levels by their addresses.
        self._signature = b''
        #: The top level structure, None before the scene is first set.
        self.structure: Structure | None = None

    def set(self, placements: Sequence[RayPlacement]) -> bool:
        """Place the scene's geometry; True where the top level structure was built again."""
        self.device.alive()
        below = []
        placed = []
        began = time.perf_counter()
        built = 0
        self.pending = 0
        for each in placements:
            made = self._below.get(each.geometry)
            if made is None:
                if self.build_seconds is not None and built and time.perf_counter() - began > self.build_seconds:
                    self.pending += 1
                    continue
                made = self._below[each.geometry] = bottom_level(
                    self.device, each.geometry.positions, each.geometry.indices)[0]
                built += 1
            below.append(made)
            placed.append(each)
        records = instance_records([(made.address, each.transform, each.data, each.mask)
                                    for made, each in zip(below, placed, strict=True)])
        signature = records.tobytes()
        if self.structure is not None and signature == self._signature:
            return False
        self.structure = top_level(self.device, records, below)
        self._signature = signature
        return True
