"""Acceleration structures of a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`.

:class:`VulkanRayScene` is the device's :class:`~OpenGLContext.render.device.RayScene`: a bottom
level structure for each :class:`~OpenGLContext.render.device.RayGeometry`, built once and kept while
the geometry is, and a top level one of the placements, built again when they change.  The ray tracing
pipeline (:mod:`~OpenGLContext.backends.vulkan.raytracing`) builds its structures with the same calls.
"""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import Any

import numpy as np
from OpenGL import vk

from OpenGLContext.render.device import BufferUsage, DeviceUnavailable, RayGeometry, RayPlacement, RayScene

__all__ = ['BUILD_INPUT', 'Structure', 'VulkanRayScene', 'bottom_level', 'scratch_alignment', 'top_level']

#: The usage of a buffer a structure is built from.
BUILD_INPUT = vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR


def scratch_alignment(device: Any) -> int:
    """The alignment of a build's scratch memory on ``device``."""
    found = vk.VkPhysicalDeviceAccelerationStructurePropertiesKHR()
    vk.vkGetPhysicalDeviceProperties2(device.physical, vk.VkPhysicalDeviceProperties2(pNext=found))
    return max(1, int(found.minAccelerationStructureScratchOffsetAlignment))


def _aligned(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


class Structure:
    """An acceleration structure, built when it is made, and the buffers it is built from and lives in."""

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
            extra_usage=vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_STORAGE_BIT_KHR)
        structure = vk.vkCreateAccelerationStructureKHR(handle, vk.VkAccelerationStructureCreateInfoKHR(
            buffer=self.storage.handle, size=sizes.accelerationStructureSize, type=kind))
        device.own(self, lambda: vk.vkDestroyAccelerationStructureKHR(handle, structure))
        self.handle = structure
        scratch = device.create_buffer(
            BufferUsage.STORAGE, sizes.buildScratchSize + alignment, device_address=True)
        info.dstAccelerationStructure = structure
        info.scratchData = vk.VkDeviceOrHostAddressKHR(deviceAddress=_aligned(scratch.address, alignment))
        ranges = vk.VkAccelerationStructureBuildRangeInfoKHR(primitiveCount=count)
        with device.immediate() as commands:
            device.barrier(commands)
            vk.vkCmdBuildAccelerationStructuresKHR(commands, 1, [info], [ranges])
            device.barrier(commands)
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


def top_level(device: Any, placed: Sequence[tuple[Structure, np.ndarray, int]]) -> Structure:
    """The structure of ``(bottom level, row-vector 4x4 transform, 24-bit data)`` placements; it may be empty."""
    records = (vk.VkAccelerationStructureInstanceKHR * max(len(placed), 1))()
    for number, (below, transform, data) in enumerate(placed):
        if not 0 <= data < 1 << 24:
            raise ValueError('the data of a placement is 24 bits, not %d' % (data,))
        records[number] = vk.VkAccelerationStructureInstanceKHR(
            transform=vk.VkTransformMatrixKHR(matrix=np.asarray(transform, dtype=np.float32).T[:3]),
            instanceCustomIndex=data, mask=0xFF,
            flags=vk.VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR,
            accelerationStructureReference=below.address)
    inputs = device.create_buffer(
        BufferUsage.STORAGE, data=memoryview(records).cast('B'), device_address=True, extra_usage=BUILD_INPUT)
    geometry = vk.VkAccelerationStructureGeometryKHR(
        geometryType=vk.VK_GEOMETRY_TYPE_INSTANCES_KHR,
        geometry=vk.VkAccelerationStructureGeometryDataKHR(
            instances=vk.VkAccelerationStructureGeometryInstancesDataKHR(
                data=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=inputs.address))))
    # The structures below are held as long as the one that names them.
    return Structure(device, vk.VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR, geometry, len(placed),
                     [inputs, *(below for below, _transform, _data in placed)])


class VulkanRayScene(RayScene):
    """Geometry placed in the world, for rays to meet."""

    def __init__(self, device: Any) -> None:
        if not device.ray_queries:
            raise DeviceUnavailable('%s traces no rays' % (device.description,))
        self.device = device
        self._below: weakref.WeakKeyDictionary[RayGeometry, Structure] = weakref.WeakKeyDictionary()
        self._signature: tuple[Any, ...] = ()
        #: The top level structure, None before the scene is first set.
        self.structure: Structure | None = None

    def set(self, placements: Sequence[RayPlacement]) -> bool:
        """Place the scene's geometry; True where the top level structure was built again."""
        self.device.alive()
        signature = tuple(
            (each.geometry, np.asarray(each.transform, dtype=np.float32).tobytes(), each.data) for each in placements)
        if self.structure is not None and signature == self._signature:
            return False
        placed = []
        for each in placements:
            below = self._below.get(each.geometry)
            if below is None:
                below = self._below[each.geometry] = bottom_level(
                    self.device, each.geometry.positions, each.geometry.indices)[0]
            placed.append((below, np.asarray(each.transform, dtype=np.float32), each.data))
        self.structure = top_level(self.device, placed)
        self._signature = signature
        return True
