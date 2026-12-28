"""The programs, pipelines and bind groups of a Vulkan device."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Optional, cast

import numpy as np
from OpenGL import vk

from OpenGLContext.backends.vulkan import formats, shaders
from OpenGLContext.backends.vulkan.acceleration import VulkanRayScene
from OpenGLContext.backends.vulkan.resources import VulkanBuffer, VulkanTexture, _VulkanSampler, _destroyer
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BufferBinding, ComputePipelineDescription, Device, DeviceUnavailable,
    Pipeline, PipelineDescription, Program, ProgramDescription, SamplerBinding, ShaderStage, Texture, TextureBinding,
    TextureTableBinding, TextureUsage,
)
from OpenGLContext.render.rays import AccelerationBinding

if TYPE_CHECKING:
    from OpenGLContext.backends.vulkan import audit as auditing
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    from OpenGLContext.backends.vulkan.submission import Timeline

__all__ = ['VulkanPipelines']


class _VulkanProgram:
    """The ``VkShaderModule`` of each stage of a description, made as pipelines ask for them.

    A stage is SPIR-V bytes, whose constants a pipeline sets by specialization, or WGSL or GLSL
    text translated here, with WGSL's ``override`` constants set as it is translated.
    """

    def __init__(self, device: VulkanDevice, description: ProgramDescription) -> None:
        self._device = device
        self._description = description
        self._modules: dict[tuple[Any, tuple[tuple[str, float], ...]], Any] = {}

    @property
    def description(self) -> ProgramDescription:
        return self._description

    def stage(self, stage: ShaderStage, constants: Mapping[str, float]) -> Any:
        """The pipeline stage of ``stage``, with ``constants`` set."""
        source = self._description.stage(stage)
        if source is None:
            raise ValueError('the program has no %s stage' % (stage.value,))
        built = bool(source.spirv)
        specialized = _specialization(self._description, constants) if built else None
        translated = () if built else tuple(sorted(constants.items()))
        key = (source.spirv if built else source.text, translated)
        module = self._modules.get(key)
        if module is None:
            if built:
                code = source.spirv
            elif shaders.is_glsl(source.text):
                if constants:
                    raise DeviceUnavailable('a GLSL program takes no shader constants by name')
                code = shaders.compile_glsl(source.text, shaders.STAGE_SUFFIXES[stage])
            else:
                code = shaders.compile_wgsl(source.text, constants, self._description.label)
            module = self._modules[key] = self._device.shader_module(code, self)
        return vk.VkPipelineShaderStageCreateInfo(
            stage=formats.SHADER_STAGES[stage], module=module, pName=source.entry,
            pSpecializationInfo=specialized)

    def stages(self, constants: Mapping[str, float]) -> list[Any]:
        return [self.stage(each.stage, constants) for each in self._description.stages]


def _specialization(description: ProgramDescription, constants: Mapping[str, float]) -> Any:
    """The ``VkSpecializationInfo`` setting ``constants`` of a SPIR-V program, or None where there are none."""
    if not constants:
        return None
    numbered = description.numbered(constants)
    values = np.zeros(len(numbered), np.uint32)
    entries = []
    for index, (number, value, kind) in enumerate(numbered):
        values[index] = (np.array(value, np.float32).view(np.uint32) if kind == 'float'
                         else np.array(int(value), np.int64).astype(np.uint32))
        entries.append(vk.VkSpecializationMapEntry(constantID=number, offset=4 * index, size=4))
    return vk.VkSpecializationInfo(pMapEntries=entries, dataSize=values.nbytes, pData=values.tobytes())


class _VulkanPipeline(Pipeline):
    def __init__(self, bind_groups: Sequence[Sequence[BindingLayout]], point: int) -> None:
        self.bind_groups = tuple(tuple(group) for group in bind_groups)
        self.point = point
        self.set_layouts: list[Any] = []
        self.layout: Any = None
        self.handle: Any = None


class _VulkanBindGroup(BindGroup):
    def __init__(self, entries: list[Any]) -> None:
        #: Held so that what the set names lives as long as the group; the buffers among them are in :attr:`buffers`.
        self.buffers: tuple[Any, ...] = ()
        self.entries = entries
        self.structures: list[Any] = []
        self.set: Any = None
        #: The set layout it was made for, how many descriptors each of its bindings holds, and the number of the last submission that reads it.
        self.layout: Any = None
        self.counts: dict[int, int] = {}
        self.used = 0

    @property
    def entries(self) -> list[Any]:
        return self._entries

    @entries.setter
    def entries(self, entries: list[Any]) -> None:
        self._entries = entries
        self.buffers = tuple(entry.buffer for entry in entries if isinstance(entry, BufferBinding))

    def textures(self) -> tuple[Texture, ...]:
        return tuple(entry.texture for entry in self._entries if isinstance(entry, TextureBinding))


class VulkanPipelines(Device):
    """The calls of a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` that make programs, pipelines and bind groups."""

    if TYPE_CHECKING:
        handle: Any
        pipeline_cache: Any
        coarse_shading: bool
        audit: Optional[auditing.DeviceAudit]
        timeline: Timeline
        _programs: dict[ProgramDescription, _VulkanProgram]
        _descriptor_pools: list[Any]
        _full_pools: set[int]
        _set_layouts: dict[tuple[BindingLayout, ...], Any]

        def alive(self) -> None: ...

        def own(self, resource: object, destroy: Callable[[], None]) -> int: ...

        def pipeline_made(self) -> None: ...

    @property
    def _vulkan(self) -> VulkanDevice:
        """This device, typed as the class that what it makes is made on."""
        return cast('VulkanDevice', self)

    def set_layout(self, group: Sequence[BindingLayout]) -> Any:
        """The descriptor set layout of one bind group's slots, one for each list of slots."""
        key = tuple(group)
        found = self._set_layouts.get(key)
        if found is not None:
            return found
        bindings = []
        for slot in key:
            kind = formats.BINDINGS[slot.kind]
            if slot.dynamic:
                dynamic = formats.dynamic_binding(slot.kind)
                if dynamic is None:
                    raise ValueError('only a buffer binding takes a dynamic offset, not %s' % (slot.kind.value,))
                kind = dynamic
            bindings.append(vk.VkDescriptorSetLayoutBinding(
                binding=slot.index, descriptorType=kind, descriptorCount=slot.count,
                stageFlags=formats.stage_flags(slot.visibility)))
        found = self._set_layouts[key] = vk.vkCreateDescriptorSetLayout(
            self.handle, vk.VkDescriptorSetLayoutCreateInfo(pBindings=bindings))
        return found

    def _pipeline_layout(self, pipeline: _VulkanPipeline) -> Any:
        pipeline.set_layouts = [self.set_layout(group) for group in pipeline.bind_groups]
        layout = vk.vkCreatePipelineLayout(
            self.handle, vk.VkPipelineLayoutCreateInfo(pSetLayouts=pipeline.set_layouts))
        self.own(pipeline, _destroyer(vk.vkDestroyPipelineLayout, self.handle, layout))
        return layout

    def _program_of(self, program: Program) -> _VulkanProgram:
        made = self.create_program(program.description)
        assert isinstance(made, _VulkanProgram)
        return made

    def create_program(self, description: ProgramDescription) -> Program:
        """The program of ``description``, one for each; its shader modules are made as pipelines ask for them."""
        self.alive()
        found = self._programs.get(description)
        if found is None:
            found = self._programs[description] = _VulkanProgram(self._vulkan, description)
        return found

    def shader_module(self, code: bytes, owner: object) -> Any:
        """A ``VkShaderModule`` of the SPIR-V ``code``, destroyed with ``owner``."""
        module = vk.vkCreateShaderModule(self.handle, vk.VkShaderModuleCreateInfo(pCode=code))
        self.own(owner, _destroyer(vk.vkDestroyShaderModule, self.handle, module))
        return module

    def create_compute_pipeline(self, description: ComputePipelineDescription) -> Pipeline:
        self.alive()
        program = self._program_of(description.program)
        pipeline = _VulkanPipeline(description.bind_groups, vk.VK_PIPELINE_BIND_POINT_COMPUTE)
        pipeline.layout = self._pipeline_layout(pipeline)
        [handle] = vk.vkCreateComputePipelines(self.handle, self.pipeline_cache, 1, [vk.VkComputePipelineCreateInfo(
            stage=program.stage(ShaderStage.COMPUTE, description.constants), layout=pipeline.layout)])
        pipeline.handle = handle
        self.own(pipeline, _destroyer(vk.vkDestroyPipeline, self.handle, handle))
        self.pipeline_made()
        if self.audit is not None:
            self.audit.alias(handle, pipeline)
        return pipeline

    def create_pipeline(self, description: PipelineDescription) -> Pipeline:
        self.alive()
        topology = formats.TOPOLOGY.get(description.topology)
        if topology is None:
            raise DeviceUnavailable('a Vulkan device draws no %s' % (description.topology.value,))
        program = self._program_of(description.program)
        pipeline = _VulkanPipeline(description.bind_groups, vk.VK_PIPELINE_BIND_POINT_GRAPHICS)
        pipeline.layout = self._pipeline_layout(pipeline)
        bindings: list[Any] = []
        attributes: list[Any] = []
        for slot, layout in enumerate(description.vertex_layouts):
            bindings.append(vk.VkVertexInputBindingDescription(
                binding=slot, stride=layout.stride,
                inputRate=vk.VK_VERTEX_INPUT_RATE_INSTANCE if layout.step.value == 'instance'
                else vk.VK_VERTEX_INPUT_RATE_VERTEX))
            attributes.extend(vk.VkVertexInputAttributeDescription(
                location=attribute.location, binding=slot, format=formats.VERTEX[attribute.format],
                offset=attribute.offset) for attribute in layout.attributes)
        depth = description.depth
        depth_format = description.depth_format
        blend = vk.VkPipelineColorBlendAttachmentState(colorWriteMask=0xF)
        if description.blend is not None:
            state = description.blend
            blend = vk.VkPipelineColorBlendAttachmentState(
                colorWriteMask=0xF, blendEnable=True,
                srcColorBlendFactor=formats.BLEND_FACTORS[state.source],
                dstColorBlendFactor=formats.BLEND_FACTORS[state.destination],
                colorBlendOp=formats.BLEND_OPERATIONS[state.operation],
                srcAlphaBlendFactor=formats.BLEND_FACTORS[state.alpha_source],
                dstAlphaBlendFactor=formats.BLEND_FACTORS[state.alpha_destination],
                alphaBlendOp=formats.BLEND_OPERATIONS[state.alpha_operation])
        rendering = vk.VkPipelineRenderingCreateInfo(
            pColorAttachmentFormats=[formats.TEXTURES[each] for each in description.color_formats],
            depthAttachmentFormat=formats.TEXTURES[depth_format] if depth_format is not None else 0,
            stencilAttachmentFormat=formats.TEXTURES[depth_format]
            if depth_format is not None and depth_format.has_stencil else 0)
        info = vk.VkGraphicsPipelineCreateInfo(
            pNext=rendering,
            pStages=program.stages(description.constants),
            pVertexInputState=vk.VkPipelineVertexInputStateCreateInfo(
                pVertexBindingDescriptions=bindings, pVertexAttributeDescriptions=attributes),
            pInputAssemblyState=vk.VkPipelineInputAssemblyStateCreateInfo(topology=topology),
            pViewportState=vk.VkPipelineViewportStateCreateInfo(viewportCount=1, scissorCount=1),
            pRasterizationState=vk.VkPipelineRasterizationStateCreateInfo(
                cullMode=formats.CULL[description.cull], frontFace=formats.FRONT_FACE[description.front_face],
                lineWidth=1.0,
                depthBiasEnable=depth is not None and bool(depth.bias or depth.slope_bias),
                depthBiasConstantFactor=float(depth.bias) if depth is not None else 0.0,
                depthBiasSlopeFactor=float(depth.slope_bias) if depth is not None else 0.0),
            pMultisampleState=vk.VkPipelineMultisampleStateCreateInfo(rasterizationSamples=description.samples),
            pDepthStencilState=vk.VkPipelineDepthStencilStateCreateInfo(
                depthTestEnable=depth is not None, depthWriteEnable=depth is not None and depth.write,
                depthCompareOp=formats.COMPARE[depth.compare] if depth is not None else vk.VK_COMPARE_OP_ALWAYS),
            pColorBlendState=vk.VkPipelineColorBlendStateCreateInfo(
                pAttachments=[blend] * len(description.color_formats),
                blendConstants=list(description.blend.constant or (0.0,) * 4) if description.blend is not None else [0.0] * 4),
            # The shading rate is the pass's to set (set_shading_rate), so a change of it makes no pipeline.
            pDynamicState=vk.VkPipelineDynamicStateCreateInfo(
                pDynamicStates=[vk.VK_DYNAMIC_STATE_VIEWPORT, vk.VK_DYNAMIC_STATE_SCISSOR]
                + ([vk.VK_DYNAMIC_STATE_FRAGMENT_SHADING_RATE_KHR] if self.coarse_shading else [])),
            layout=pipeline.layout)
        [handle] = vk.vkCreateGraphicsPipelines(self.handle, self.pipeline_cache, 1, [info])
        pipeline.handle = handle
        self.own(pipeline, _destroyer(vk.vkDestroyPipeline, self.handle, handle))
        self.pipeline_made()
        if self.audit is not None:
            self.audit.alias(handle, pipeline)
        return pipeline

    def descriptor_set(self, layout: Any, owner: object) -> Any:
        """A descriptor set of ``layout``, freed with ``owner``."""
        for position in range(len(self._descriptor_pools) - 1, -1, -1):
            if position in self._full_pools:
                continue
            try:
                return self._descriptor_set(position, layout, owner)
            except (vk.VkErrorOutOfPoolMemory, vk.VkErrorFragmentedPool):
                self._full_pools.add(position)
        kinds = set(formats.BINDINGS.values()) | {
            vk.VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC, vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER_DYNAMIC,
            vk.VK_DESCRIPTOR_TYPE_STORAGE_IMAGE}
        if not self.ray_queries:
            kinds.discard(vk.VK_DESCRIPTOR_TYPE_ACCELERATION_STRUCTURE_KHR)
        types = sorted(kinds)
        pool = vk.vkCreateDescriptorPool(self.handle, vk.VkDescriptorPoolCreateInfo(
            flags=vk.VK_DESCRIPTOR_POOL_CREATE_FREE_DESCRIPTOR_SET_BIT, maxSets=256,
            pPoolSizes=[vk.VkDescriptorPoolSize(
                type=kind, descriptorCount=2048 + (8 * self.texture_table_size
                                                   if kind == vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE else 0))
                for kind in types]))
        self._descriptor_pools.append(pool)
        return self._descriptor_set(len(self._descriptor_pools) - 1, layout, owner)

    def _descriptor_set(self, position: int, layout: Any, owner: object) -> Any:
        pool = self._descriptor_pools[position]
        [made] = vk.vkAllocateDescriptorSets(self.handle, vk.VkDescriptorSetAllocateInfo(
            descriptorPool=pool, pSetLayouts=[layout]))
        handle, full = self.handle, self._full_pools

        def free() -> None:
            vk.vkFreeDescriptorSets(handle, pool, 1, [made])
            full.discard(position)

        self.own(owner, free)
        return made

    def create_bind_group(self, pipeline: Pipeline, index: int, entries: Sequence[Any]) -> BindGroup:
        self.alive()
        assert isinstance(pipeline, _VulkanPipeline)
        if not 0 <= index < len(pipeline.bind_groups):
            raise ValueError('the pipeline has %d bind groups, not a group %d' % (len(pipeline.bind_groups), index))
        slots = {slot.index: slot for slot in pipeline.bind_groups[index]}
        given = {entry.index: entry for entry in entries}
        if set(slots) != set(given):
            raise ValueError('group %d takes the slots %s and was given %s' % (index, sorted(slots), sorted(given)))
        group = _VulkanBindGroup(list(given.values()))
        group.layout = pipeline.set_layouts[index]
        group.counts = {number: slot.count for number, slot in slots.items()}
        group.set = self.descriptor_set(group.layout, group)
        writes = []
        for number, slot in sorted(slots.items()):
            entry = given[number]
            kind = formats.BINDINGS[slot.kind]
            if slot.dynamic:
                dynamic = formats.dynamic_binding(slot.kind)
                assert dynamic is not None
                kind = dynamic
            write = vk.VkWriteDescriptorSet(dstSet=group.set, dstBinding=number, descriptorCount=1,
                                            descriptorType=kind)
            if isinstance(entry, BufferBinding):
                assert isinstance(entry.buffer, VulkanBuffer)
                write.pBufferInfo = [vk.VkDescriptorBufferInfo(
                    buffer=entry.buffer.handle, range=entry.size or entry.buffer.size)]
            elif isinstance(entry, TextureBinding):
                texture = entry.texture
                assert isinstance(texture, VulkanTexture)
                if slot.kind is BindingKind.STORAGE_TEXTURE and not texture.usage & TextureUsage.STORAGE:
                    raise ValueError('slot %d is written by a shader, and its texture was not made with TextureUsage.STORAGE' % number)
                write.pImageInfo = [vk.VkDescriptorImageInfo(
                    imageView=texture.sampled_view(slot.kind, entry.levels), imageLayout=texture.resting)]
            elif isinstance(entry, TextureTableBinding):
                if slot.kind is not BindingKind.TEXTURE_TABLE or len(entry.textures) > slot.count:
                    raise ValueError('slot %d holds %d textures of a %s, and was given a table of %d'
                                     % (number, slot.count, slot.kind.value, len(entry.textures)))
                shown = []
                for texture in entry.textures:
                    assert isinstance(texture, VulkanTexture)
                    shown.append(texture.table_entry())
                write.descriptorCount = slot.count
                write.pImageInfo = shown + shown[:1] * (slot.count - len(shown))
            elif isinstance(entry, AccelerationBinding):
                scene = entry.scene
                assert isinstance(scene, VulkanRayScene)
                if scene.structure is None:
                    raise ValueError('a ray scene is bound after set has placed it')
                # The set names this structure: it lives as long as the group.
                group.structures.append(scene.structure)
                write.pNext = vk.VkWriteDescriptorSetAccelerationStructureKHR(
                    pAccelerationStructures=[scene.structure.handle])
            elif isinstance(entry, SamplerBinding):
                assert isinstance(entry.sampler, _VulkanSampler)
                write.pImageInfo = [vk.VkDescriptorImageInfo(sampler=entry.sampler.handle)]
            else:
                raise TypeError('a bind group takes buffer, texture and sampler bindings, not %r' % (entry,))
            writes.append(write)
        vk.vkUpdateDescriptorSets(self.handle, len(writes), writes, 0, None)
        self._audit_group(group)
        return group

    def _audit_group(self, group: _VulkanBindGroup) -> None:
        """Tell the audit that the descriptors of ``group`` name the resources of its entries."""
        audit = self.audit
        if audit is None:
            return
        parts: list[object] = list(group.buffers) + list(group.structures)
        for entry in group.entries:
            if isinstance(entry, TextureBinding):
                parts.append(entry.texture)
            elif isinstance(entry, TextureTableBinding):
                parts.extend(entry.textures)
            elif isinstance(entry, SamplerBinding):
                parts.append(entry.sampler)
        audit.alias(group.set, group)
        audit.hold(group, parts)

    def update_texture_table(self, group: BindGroup, index: int, places: Mapping[int, Texture]) -> BindGroup:
        assert isinstance(group, _VulkanBindGroup)
        size = group.counts.get(index)
        at = next((position for position, entry in enumerate(group.entries)
                   if isinstance(entry, TextureTableBinding) and entry.index == index), None)
        if size is None or size < 2 or at is None:
            raise ValueError('slot %d of the group is not a texture table' % index)
        if any(not 0 <= place < size for place in places):
            raise ValueError('a table of %d textures has no place %d' % (size, max(places)))
        held = group.entries[at]
        assert isinstance(held, TextureTableBinding)
        textures = list(held.textures)
        textures += textures[:1] * (size - len(textures))
        for place, texture in places.items():
            textures[place] = texture
        entries = list(group.entries)
        entries[at] = TextureTableBinding(index, tuple(textures))
        writes = []
        if self.timeline.finished(group.used):
            made = group
            made.entries = entries
            target = group.set
        else:
            made = _VulkanBindGroup(entries)
            made.layout, made.counts = group.layout, group.counts
            made.structures = list(group.structures)
            made.set = target = self.descriptor_set(group.layout, made)
            copies = [vk.VkCopyDescriptorSet(srcSet=group.set, srcBinding=number, dstSet=target, dstBinding=number,
                                             descriptorCount=count)
                      for number, count in sorted(group.counts.items()) if number != index]
            # The table's descriptors that stay are copied in one piece; the places written follow.
            copies.append(vk.VkCopyDescriptorSet(srcSet=group.set, srcBinding=index, dstSet=target, dstBinding=index,
                                                 descriptorCount=size))
            vk.vkUpdateDescriptorSets(self.handle, 0, None, len(copies), copies)
        for place, texture in sorted(places.items()):
            assert isinstance(texture, VulkanTexture)
            writes.append(vk.VkWriteDescriptorSet(
                dstSet=target, dstBinding=index, dstArrayElement=place, descriptorCount=1,
                descriptorType=formats.BINDINGS[BindingKind.TEXTURE_TABLE],
                pImageInfo=[texture.table_entry()]))
        if writes:
            vk.vkUpdateDescriptorSets(self.handle, len(writes), writes, 0, None)
        self._audit_group(made)
        return made
