"""Ray tracing on a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`.

:class:`RayTracer` draws a set of :class:`RayInstance` -- a :class:`RayMesh`
placed in the world with a :class:`RayMaterial` -- lit by :class:`RayLight`,
into a storage texture.  Each distinct mesh is built into a bottom level
acceleration structure once, kept while the mesh is, and the top level one is
rebuilt when an instance, its place or its material changes.  The shaders are
``OpenGLContext/shaders/vulkan/trace.*``: a primary ray per pixel, a shadow ray
to each light, and mirror bounces off smooth metals.

Matrices are the engine's row-vector 4x4 ones.
"""
from __future__ import annotations

import dataclasses
import weakref
from collections.abc import Sequence
from typing import Any

import numpy as np
from OpenGL import vk

from OpenGLContext.backends.vulkan import shaders
from OpenGLContext.backends.vulkan.device import VulkanBuffer, VulkanDevice, VulkanTexture
from OpenGLContext.render.device import BufferUsage, DeviceUnavailable, TextureUsage

__all__ = ['RayInstance', 'RayLight', 'RayMaterial', 'RayMesh', 'RayTracer']

_LIGHT_KINDS = {'directional': 0.0, 'point': 1.0, 'spot': 2.0}

_INSTANCE_RECORD = np.dtype([
    ('normals', '<u8'), ('indices', '<u8'), ('base_metallic', '<f4', 4),
    ('emissive_roughness', '<f4', 4), ('flags', '<f4', 4),
])


@dataclasses.dataclass(eq=False)
class RayMesh:
    """Triangles in their own frame: ``(N, 3)`` positions and normals, ``(T, 3)`` indices."""

    positions: np.ndarray
    normals: np.ndarray
    indices: np.ndarray

    def __post_init__(self) -> None:
        self.positions = np.ascontiguousarray(self.positions, dtype=np.float32).reshape(-1, 3)
        self.normals = np.ascontiguousarray(self.normals, dtype=np.float32).reshape(-1, 3)
        self.indices = np.ascontiguousarray(self.indices, dtype=np.uint32).reshape(-1, 3)
        if len(self.normals) != len(self.positions):
            raise ValueError('a mesh has a normal for each of its %d positions, not %d'
                             % (len(self.positions), len(self.normals)))
        if not len(self.indices):
            raise ValueError('a mesh has at least one triangle')
        if int(self.indices.max()) >= len(self.positions):
            raise ValueError('an index of the mesh names no position')


@dataclasses.dataclass(frozen=True)
class RayMaterial:
    """A surface: linear colours, metalness and roughness; ``unlit`` shows ``base`` as it is."""

    base: tuple[float, float, float] = (0.8, 0.8, 0.8)
    metallic: float = 0.0
    roughness: float = 0.8
    emissive: tuple[float, float, float] = (0.0, 0.0, 0.0)
    unlit: bool = False


@dataclasses.dataclass(frozen=True, eq=False)
class RayInstance:
    """A mesh placed in the world by the row-vector 4x4 ``transform``."""

    mesh: RayMesh
    transform: np.ndarray
    material: RayMaterial = RayMaterial()


@dataclasses.dataclass(frozen=True)
class RayLight:
    """A punctual light in the world, as :class:`~OpenGLContext.passes.lightmapbake.BakeLight` states one."""

    kind: str = 'directional'
    color: tuple[float, float, float] = (1.0, 1.0, 1.0)
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    direction: tuple[float, float, float] = (0.0, 0.0, -1.0)
    attenuation: tuple[float, float, float] = (1.0, 0.0, 0.0)
    floor: float = 1.0
    radius: float = 0.0
    range: float = 0.0
    beam_width: float = 1.570796
    cutoff: float = 0.785398

    def __post_init__(self) -> None:
        if self.kind not in _LIGHT_KINDS:
            raise ValueError('a light is directional, point or spot, not %r' % (self.kind,))

    def record(self) -> np.ndarray:
        """The 20 floats of the shader's ``Light``."""
        beam = min(self.beam_width, self.cutoff)
        return np.array([
            *self.position, _LIGHT_KINDS[self.kind], *self.direction, self.range, *self.color, self.floor,
            *self.attenuation, self.radius, np.cos(beam), np.cos(self.cutoff), 0.0, 0.0,
        ], dtype=np.float32)


def _aligned(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


class _Structure:
    """An acceleration structure and the buffers it is built from and lives in."""

    def __init__(self, tracer: RayTracer, kind: int, geometry: Any, count: int, inputs: Sequence[VulkanBuffer]) -> None:
        device = tracer.device
        handle = device.handle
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
            BufferUsage.STORAGE, sizes.buildScratchSize + tracer.scratch_alignment, device_address=True)
        info.dstAccelerationStructure = structure
        info.scratchData = vk.VkDeviceOrHostAddressKHR(
            deviceAddress=_aligned(scratch.address, tracer.scratch_alignment))
        ranges = vk.VkAccelerationStructureBuildRangeInfoKHR(primitiveCount=count)
        with device.immediate() as commands:
            device.barrier(commands)
            vk.vkCmdBuildAccelerationStructuresKHR(commands, 1, [info], [ranges])
            device.barrier(commands)
        self.address = vk.vkGetAccelerationStructureDeviceAddressKHR(
            handle, vk.VkAccelerationStructureDeviceAddressInfoKHR(accelerationStructure=structure))


class _Mesh:
    """A :class:`RayMesh` on the device: its buffers and bottom level structure."""

    def __init__(self, tracer: RayTracer, mesh: RayMesh) -> None:
        device = tracer.device
        inputs = vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR
        positions = device.create_buffer(
            BufferUsage.STORAGE, data=mesh.positions, device_address=True, extra_usage=inputs)
        self.indices = device.create_buffer(
            BufferUsage.STORAGE, data=mesh.indices, device_address=True, extra_usage=inputs)
        self.normals = device.create_buffer(BufferUsage.STORAGE, data=mesh.normals, device_address=True)
        geometry = vk.VkAccelerationStructureGeometryKHR(
            geometryType=vk.VK_GEOMETRY_TYPE_TRIANGLES_KHR,
            geometry=vk.VkAccelerationStructureGeometryDataKHR(
                triangles=vk.VkAccelerationStructureGeometryTrianglesDataKHR(
                    vertexFormat=vk.VK_FORMAT_R32G32B32_SFLOAT,
                    vertexData=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=positions.address),
                    vertexStride=12, maxVertex=len(mesh.positions) - 1, indexType=vk.VK_INDEX_TYPE_UINT32,
                    indexData=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=self.indices.address))),
            flags=vk.VK_GEOMETRY_OPAQUE_BIT_KHR)
        self.structure = _Structure(
            tracer, vk.VK_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL_KHR, geometry, len(mesh.indices),
            (positions, self.indices))


class RayTracer:
    """The ray tracing pipeline of one device, and the scene it draws."""

    def __init__(self, device: VulkanDevice) -> None:
        device.alive()
        if not device.ray_tracing:
            raise DeviceUnavailable('%s offers no Vulkan ray tracing' % (device.description,))
        self.device = device
        structure_properties = vk.VkPhysicalDeviceAccelerationStructurePropertiesKHR()
        pipeline_properties = vk.VkPhysicalDeviceRayTracingPipelinePropertiesKHR(pNext=structure_properties)
        vk.vkGetPhysicalDeviceProperties2(device.physical, vk.VkPhysicalDeviceProperties2(pNext=pipeline_properties))
        self.scratch_alignment = max(1, structure_properties.minAccelerationStructureScratchOffsetAlignment)
        self._meshes: weakref.WeakKeyDictionary[RayMesh, _Mesh] = weakref.WeakKeyDictionary()
        self._signature: tuple[Any, ...] = ()
        self._top: _Structure | None = None
        self._built: list[_Mesh] = []
        self._records: VulkanBuffer | None = None
        self._create_pipeline()
        self._create_binding_table(pipeline_properties)
        self._view = device.create_buffer(BufferUsage.UNIFORM, 112)
        self._lights = device.create_buffer(BufferUsage.STORAGE, 80)

    def _create_pipeline(self) -> None:
        device = self.device
        handle = device.handle
        raygen = vk.VK_SHADER_STAGE_RAYGEN_BIT_KHR
        bindings = [
            (0, vk.VK_DESCRIPTOR_TYPE_ACCELERATION_STRUCTURE_KHR, raygen),
            (1, vk.VK_DESCRIPTOR_TYPE_STORAGE_IMAGE, raygen),
            (2, vk.VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, raygen),
            (3, vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, raygen),
            (4, vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, vk.VK_SHADER_STAGE_CLOSEST_HIT_BIT_KHR),
        ]
        set_layout = vk.vkCreateDescriptorSetLayout(handle, vk.VkDescriptorSetLayoutCreateInfo(pBindings=[
            vk.VkDescriptorSetLayoutBinding(binding=number, descriptorType=kind, descriptorCount=1, stageFlags=stage)
            for number, kind, stage in bindings]))
        device.own(self, lambda: vk.vkDestroyDescriptorSetLayout(handle, set_layout))
        self._set_layout = set_layout
        layout = vk.vkCreatePipelineLayout(handle, vk.VkPipelineLayoutCreateInfo(pSetLayouts=[set_layout]))
        device.own(self, lambda: vk.vkDestroyPipelineLayout(handle, layout))
        self._layout = layout
        stages = [
            vk.VkPipelineShaderStageCreateInfo(
                stage=stage, module=device.shader_module(shaders.engine_shader(name), self), pName='main')
            for name, stage in (
                ('trace.rgen', raygen),
                ('trace.rmiss', vk.VK_SHADER_STAGE_MISS_BIT_KHR),
                ('shadow.rmiss', vk.VK_SHADER_STAGE_MISS_BIT_KHR),
                ('trace.rchit', vk.VK_SHADER_STAGE_CLOSEST_HIT_BIT_KHR))
        ]
        unused = vk.VK_SHADER_UNUSED_KHR
        groups = [
            vk.VkRayTracingShaderGroupCreateInfoKHR(
                type=vk.VK_RAY_TRACING_SHADER_GROUP_TYPE_GENERAL_KHR, generalShader=index,
                closestHitShader=unused, anyHitShader=unused, intersectionShader=unused)
            for index in range(3)
        ]
        groups.append(vk.VkRayTracingShaderGroupCreateInfoKHR(
            type=vk.VK_RAY_TRACING_SHADER_GROUP_TYPE_TRIANGLES_HIT_GROUP_KHR, generalShader=unused,
            closestHitShader=3, anyHitShader=unused, intersectionShader=unused))
        [pipeline] = vk.vkCreateRayTracingPipelinesKHR(handle, 0, 0, 1, [vk.VkRayTracingPipelineCreateInfoKHR(
            pStages=stages, pGroups=groups, maxPipelineRayRecursionDepth=1, layout=layout)])
        device.own(self, lambda: vk.vkDestroyPipeline(handle, pipeline))
        self._pipeline = pipeline

    def _create_binding_table(self, properties: Any) -> None:
        """One ray generation group, two miss groups and one hit group, each region at a base alignment."""
        device = self.device
        size = properties.shaderGroupHandleSize
        base = properties.shaderGroupBaseAlignment
        stride = _aligned(size, properties.shaderGroupHandleAlignment)
        handles = vk.vkGetRayTracingShaderGroupHandlesKHR(device.handle, self._pipeline, 0, 4, 4 * size)
        starts = [0, _aligned(stride, base), _aligned(stride, base) + _aligned(2 * stride, base)]
        length = starts[2] + _aligned(stride, base)
        self._table = device.create_buffer(
            BufferUsage.STORAGE, length + base, device_address=True,
            extra_usage=vk.VK_BUFFER_USAGE_SHADER_BINDING_TABLE_BIT_KHR)
        first = _aligned(self._table.address, base)
        places = [starts[0], starts[1], starts[1] + stride, starts[2]]
        for group, place in enumerate(places):
            self._table.write(handles[group * size:(group + 1) * size], first - self._table.address + place)
        raygen = _aligned(stride, base)
        self._regions = [
            vk.VkStridedDeviceAddressRegionKHR(first + starts[0], raygen, raygen),
            vk.VkStridedDeviceAddressRegionKHR(first + starts[1], stride, 2 * stride),
            vk.VkStridedDeviceAddressRegionKHR(first + starts[2], stride, stride),
            vk.VkStridedDeviceAddressRegionKHR(),
        ]

    def mesh_count(self) -> int:
        """How many distinct meshes have a bottom level structure."""
        return len(self._meshes)

    def set_scene(self, instances: Sequence[RayInstance]) -> bool:
        """Draw ``instances`` from here; True where the top level structure was rebuilt."""
        self.device.alive()
        signature = tuple(
            (each.mesh, np.asarray(each.transform, dtype=np.float32).tobytes(), each.material)
            for each in instances)
        if self._top is not None and signature == self._signature:
            return False
        placements = (vk.VkAccelerationStructureInstanceKHR * max(len(instances), 1))()
        records = np.zeros(max(len(instances), 1), dtype=_INSTANCE_RECORD)
        built = []
        for number, each in enumerate(instances):
            made = self._meshes.get(each.mesh)
            if made is None:
                made = self._meshes[each.mesh] = _Mesh(self, each.mesh)
            built.append(made)
            matrix = np.asarray(each.transform, dtype=np.float32).T[:3]
            placements[number] = vk.VkAccelerationStructureInstanceKHR(
                transform=vk.VkTransformMatrixKHR(matrix=matrix), instanceCustomIndex=number, mask=0xFF,
                flags=vk.VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR,
                accelerationStructureReference=made.structure.address)
            material = each.material
            records[number] = (
                made.normals.address, made.indices.address, (*material.base, material.metallic),
                (*material.emissive, material.roughness), (1.0 if material.unlit else 0.0, 0.0, 0.0, 0.0))
        placed = self.device.create_buffer(
            BufferUsage.STORAGE, data=memoryview(placements).cast('B'), device_address=True,
            extra_usage=vk.VK_BUFFER_USAGE_ACCELERATION_STRUCTURE_BUILD_INPUT_READ_ONLY_BIT_KHR)
        geometry = vk.VkAccelerationStructureGeometryKHR(
            geometryType=vk.VK_GEOMETRY_TYPE_INSTANCES_KHR,
            geometry=vk.VkAccelerationStructureGeometryDataKHR(
                instances=vk.VkAccelerationStructureGeometryInstancesDataKHR(
                    data=vk.VkDeviceOrHostAddressConstKHR(deviceAddress=placed.address))))
        self._top = _Structure(
            self, vk.VK_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL_KHR, geometry, len(instances),
            [placed])
        # The bottom level structures live as long as the top level one names them.
        self._built = built
        self._records = self.device.create_buffer(BufferUsage.STORAGE, data=records.tobytes())
        self._signature = signature
        return True

    def render(self, target: VulkanTexture, world_from_clip: np.ndarray, lights: Sequence[RayLight] = (),
               sky: Sequence[float] = (0.0, 0.0, 0.0), ambient: Sequence[float] = (0.03, 0.03, 0.03),
               bounces: int = 2) -> None:
        """Trace the scene into ``target``, an ``rgba8`` storage texture, and wait for it.

        ``world_from_clip`` is the inverse of the row-vector view and projection
        product.  Colours are linear; the target is written in sRGB.  ``bounces``
        is how many mirror reflections a ray follows.
        """
        device = self.device
        device.alive()
        if self._top is None or self._records is None:
            raise ValueError('a tracer draws after set_scene')
        if not target.usage & TextureUsage.STORAGE:
            raise ValueError('the target of a trace is a storage texture')
        if bounces < 0:
            raise ValueError('bounces is 0 or more, not %d' % (bounces,))
        view = np.zeros(112, dtype=np.uint8)
        view[:64] = np.frombuffer(np.ascontiguousarray(world_from_clip, dtype=np.float32).tobytes(), np.uint8)
        view[64:96] = np.frombuffer(np.array([*sky, 1.0, *ambient, 0.0], np.float32).tobytes(), np.uint8)
        view[96:112] = np.frombuffer(np.array([len(lights), bounces, 0, 0], np.int32).tobytes(), np.uint8)
        self._view.write(view)
        needed = 80 * max(len(lights), 1)
        if self._lights.size < needed:
            self._lights = device.create_buffer(BufferUsage.STORAGE, needed * 2)
        if lights:
            self._lights.write(np.concatenate([light.record() for light in lights]))
        holder = _Binding()
        descriptors = device.descriptor_set(self._set_layout, holder)
        acceleration = vk.VkWriteDescriptorSetAccelerationStructureKHR(pAccelerationStructures=[self._top.handle])
        writes = [
            vk.VkWriteDescriptorSet(
                pNext=acceleration, dstSet=descriptors, dstBinding=0, descriptorCount=1,
                descriptorType=vk.VK_DESCRIPTOR_TYPE_ACCELERATION_STRUCTURE_KHR),
            vk.VkWriteDescriptorSet(
                dstSet=descriptors, dstBinding=1, descriptorType=vk.VK_DESCRIPTOR_TYPE_STORAGE_IMAGE,
                pImageInfo=[vk.VkDescriptorImageInfo(
                    imageView=target.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, 0, 1), imageLayout=target.resting)]),
        ]
        for number, kind, buffer in (
                (2, vk.VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, self._view),
                (3, vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, self._lights),
                (4, vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, self._records)):
            writes.append(vk.VkWriteDescriptorSet(
                dstSet=descriptors, dstBinding=number, descriptorType=kind,
                pBufferInfo=[vk.VkDescriptorBufferInfo(buffer=buffer.handle, range=vk.VK_WHOLE_SIZE)]))
        vk.vkUpdateDescriptorSets(device.handle, len(writes), writes, 0, None)
        with device.immediate() as commands:
            device.barrier(commands)
            vk.vkCmdBindPipeline(commands, vk.VK_PIPELINE_BIND_POINT_RAY_TRACING_KHR, self._pipeline)
            vk.vkCmdBindDescriptorSets(
                commands, vk.VK_PIPELINE_BIND_POINT_RAY_TRACING_KHR, self._layout, 0, 1, [descriptors], 0, None)
            vk.vkCmdTraceRaysKHR(commands, *self._regions, target.width, target.height, 1)
            device.barrier(commands)
        # The set goes with the holder, after the next submission has run.
        del holder


class _Binding:
    """What a frame's descriptor set lives as long as."""
