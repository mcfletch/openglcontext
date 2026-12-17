#! /usr/bin/env python
'''=Vulkan: Memory, Buffers and a Compute Shader=

The device from :doc:`vulkan_instance_and_device` can run a compute shader, which
is the smallest complete piece of Vulkan work: make memory, put data in it, record
commands, submit them, wait, read the answer. This tutorial multiplies a million
floats by a constant on the GPU and checks the result.

Four habits of modern Vulkan show here:

* A shader reaches its data through a *buffer device address*. The program
  passes the address in a push constant, so the pipeline has no descriptor set
  and no descriptor pool to manage.
* Data goes to the GPU through a *staging buffer*: host-visible memory that the
  program writes, copied by the GPU into device-local memory that only the GPU
  reads quickly.
* Commands are submitted with ``vkQueueSubmit2`` and synchronised with
  *synchronization2* barriers, which name the stages and accesses on each side of
  the barrier exactly.
* Completion is a *timeline semaphore*: a counter the GPU raises and the program
  waits on, in place of a fence and a set of binary semaphores.
'''
from __future__ import annotations

import contextlib
import ctypes
import sys

import numpy as np
from OpenGL import vk

from OpenGLContext.backends.vulkan.shaders import compile_glsl
from vulkan_instance_and_device import open_gpu

'''==The shader==

The shader is GLSL, compiled to SPIR-V (the form a Vulkan driver loads) with
``glslangValidator`` before the pipeline is made. ``buffer_reference`` declares
``Floats`` as a type that a 64-bit address points to, and the push constant block
carries that address, the element count and the factor.

One invocation handles one element. The workgroup is 64 wide, and the
program dispatches enough of them to cover the count; ``index >= count`` stops
the last workgroup's spare invocations.
'''
SHADER = """
#version 450
#extension GL_EXT_buffer_reference : require

layout(local_size_x = 64) in;
layout(buffer_reference, std430) buffer Floats { float values[]; };
layout(push_constant) uniform Push { Floats data; uint count; float factor; } push;

void main() {
    uint index = gl_GlobalInvocationID.x;
    if (index < push.count) {
        push.data.values[index] *= push.factor;
    }
}
"""
GROUP_SIZE = 64
#: How long the program waits for the GPU before it gives up: ten seconds.
WAIT_NANOSECONDS = 10 * 10**9
COUNT = 1_000_000
FACTOR = 2.5

'''==Memory==

A buffer is made first and given memory second. ``vkGetBufferMemoryRequirements``
says how large the memory must be and which of the device's *memory types* it can
live in; the program chooses, among those, a type with the properties it wants:

* ``DEVICE_LOCAL`` is the GPU's fast memory.
* ``HOST_VISIBLE`` can be mapped into the program's address space, and with
  ``HOST_COHERENT`` the program does not flush its writes or invalidate its reads.

Where the program asks for a device address, the allocation has to say so as well
(``VK_MEMORY_ALLOCATE_DEVICE_ADDRESS_BIT``).

This tutorial makes one allocation for each buffer, which keeps it readable. A
driver limits how many allocations a device can have (often 4096), so a program
with many buffers allocates large blocks and gives each buffer an offset in one.
Libraries such as the Vulkan Memory Allocator do that.
'''


class Buffer:
    """A buffer, its memory and, where it is host visible, a writable view of it"""

    def __init__(self, gpu, stack, size, usage, properties):
        self.size = size
        self.buffer = vk.vkCreateBuffer(gpu.device, vk.VkBufferCreateInfo(
            size=size, usage=usage | vk.VK_BUFFER_USAGE_SHADER_DEVICE_ADDRESS_BIT,
            sharingMode=vk.VK_SHARING_MODE_EXCLUSIVE))
        stack.callback(vk.vkDestroyBuffer, gpu.device, self.buffer)
        requirements = vk.vkGetBufferMemoryRequirements(gpu.device, self.buffer)
        self.memory = vk.vkAllocateMemory(gpu.device, vk.VkMemoryAllocateInfo(
            pNext=vk.VkMemoryAllocateFlagsInfo(flags=vk.VK_MEMORY_ALLOCATE_DEVICE_ADDRESS_BIT),
            allocationSize=requirements.size,
            memoryTypeIndex=memory_type(gpu, requirements.memoryTypeBits, properties)))
        stack.callback(vk.vkFreeMemory, gpu.device, self.memory)
        vk.vkBindBufferMemory(gpu.device, self.buffer, self.memory, 0)
        self.address = vk.vkGetBufferDeviceAddress(
            gpu.device, vk.VkBufferDeviceAddressInfo(buffer=self.buffer))
        self.view = None
        if properties & vk.VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT:
            self.view = vk.map_memory(gpu.device, self.memory, 0, size)
            stack.callback(vk.vkUnmapMemory, gpu.device, self.memory)


def memory_type(gpu, allowed, wanted):
    """The index of a memory type in the bitmask ``allowed`` that has the ``wanted`` properties"""
    memory = vk.vkGetPhysicalDeviceMemoryProperties(gpu.physical)
    for index in range(memory.memoryTypeCount):
        if allowed & (1 << index) and memory.memoryTypes[index].propertyFlags & wanted == wanted:
            return index
    raise RuntimeError('no memory type has the properties %#x' % wanted)


'''==The pipeline==

A pipeline bundles the shader with the state around it. A compute pipeline has
the least: one shader stage and a *layout*. The layout here names only the push
constant range, which is how many bytes of push constants the compute stage reads.

The shader module can be destroyed as soon as the pipeline exists; the pipeline
keeps what it needs.
'''
# The push constant block of the shader: an address, a count and a factor.
PUSH = np.dtype([('address', '<u8'), ('count', '<u4'), ('factor', '<f4')])


def create_pipeline(gpu, stack):
    code = compile_glsl(SHADER, 'comp')
    module = vk.vkCreateShaderModule(gpu.device, vk.VkShaderModuleCreateInfo(pCode=code))
    layout = vk.vkCreatePipelineLayout(gpu.device, vk.VkPipelineLayoutCreateInfo(
        pPushConstantRanges=[vk.VkPushConstantRange(
            stageFlags=vk.VK_SHADER_STAGE_COMPUTE_BIT, offset=0, size=PUSH.itemsize)]))
    stack.callback(vk.vkDestroyPipelineLayout, gpu.device, layout)
    pipeline = vk.vkCreateComputePipelines(gpu.device, None, 1, [vk.VkComputePipelineCreateInfo(
        stage=vk.VkPipelineShaderStageCreateInfo(
            stage=vk.VK_SHADER_STAGE_COMPUTE_BIT, module=module, pName='main'),
        layout=layout)])[0]
    stack.callback(vk.vkDestroyPipeline, gpu.device, pipeline)
    vk.vkDestroyShaderModule(gpu.device, module)
    return pipeline, layout


'''==Barriers==

Commands on a queue may overlap and finish in any order unless a barrier says
otherwise. A synchronization2 barrier is a statement of the form *the writes of
this stage must be visible to the reads of that one*, and it names both sides:

* ``srcStageMask`` and ``srcAccessMask`` are the work that must finish and the
  memory access it made.
* ``dstStageMask`` and ``dstAccessMask`` are the work that waits and the access it
  will make.

Naming the stages exactly, rather than waiting for everything, lets the GPU keep
other work running. Three barriers separate the four steps of this program: after
the upload (a transfer write before a shader read), after the shader (a shader
write before a transfer read) and after the copy back (a transfer write before
the host reads).
'''


def barrier(commands, source_stage, source_access, destination_stage, destination_access):
    vk.vkCmdPipelineBarrier2(commands, vk.VkDependencyInfo(pMemoryBarriers=[vk.VkMemoryBarrier2(
        srcStageMask=source_stage, srcAccessMask=source_access,
        dstStageMask=destination_stage, dstAccessMask=destination_access)]))


'''==Recording==

Commands are recorded into a command buffer, which does nothing until it is
submitted. The pool is created ``TRANSIENT`` because this buffer is recorded once
and submitted once, and the buffer begins with ``ONE_TIME_SUBMIT`` for the same
reason: both tell the driver it can use its cheapest allocation.

The order is upload, barrier, dispatch, barrier, download, barrier. The push
constants set the address and the factor, and the dispatch rounds the element
count up to a whole number of workgroups.
'''


def record(gpu, stack, pipeline, layout, staging, data, readback):
    pool = vk.vkCreateCommandPool(gpu.device, vk.VkCommandPoolCreateInfo(
        flags=vk.VK_COMMAND_POOL_CREATE_TRANSIENT_BIT, queueFamilyIndex=gpu.family))
    stack.callback(vk.vkDestroyCommandPool, gpu.device, pool)
    commands = vk.vkAllocateCommandBuffers(gpu.device, vk.VkCommandBufferAllocateInfo(
        commandPool=pool, level=vk.VK_COMMAND_BUFFER_LEVEL_PRIMARY, commandBufferCount=1))[0]
    vk.vkBeginCommandBuffer(commands, vk.VkCommandBufferBeginInfo(
        flags=vk.VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT))

    transfer, compute, host = (vk.VK_PIPELINE_STAGE_2_COPY_BIT, vk.VK_PIPELINE_STAGE_2_COMPUTE_SHADER_BIT,
                               vk.VK_PIPELINE_STAGE_2_HOST_BIT)
    vk.vkCmdCopyBuffer2(commands, vk.VkCopyBufferInfo2(
        srcBuffer=staging.buffer, dstBuffer=data.buffer,
        pRegions=[vk.VkBufferCopy2(size=data.size)]))
    barrier(commands, transfer, vk.VK_ACCESS_2_TRANSFER_WRITE_BIT,
            compute, vk.VK_ACCESS_2_SHADER_STORAGE_READ_BIT | vk.VK_ACCESS_2_SHADER_STORAGE_WRITE_BIT)

    push = np.array([(data.address, COUNT, FACTOR)], dtype=PUSH)
    vk.vkCmdBindPipeline(commands, vk.VK_PIPELINE_BIND_POINT_COMPUTE, pipeline)
    vk.vkCmdPushConstants(commands, layout, vk.VK_SHADER_STAGE_COMPUTE_BIT, 0, push.nbytes, push)
    vk.vkCmdDispatch(commands, -(-COUNT // GROUP_SIZE), 1, 1)
    barrier(commands, compute, vk.VK_ACCESS_2_SHADER_STORAGE_WRITE_BIT,
            transfer, vk.VK_ACCESS_2_TRANSFER_READ_BIT)

    vk.vkCmdCopyBuffer2(commands, vk.VkCopyBufferInfo2(
        srcBuffer=data.buffer, dstBuffer=readback.buffer,
        pRegions=[vk.VkBufferCopy2(size=data.size)]))
    barrier(commands, transfer, vk.VK_ACCESS_2_TRANSFER_WRITE_BIT,
            host, vk.VK_ACCESS_2_HOST_READ_BIT)
    vk.vkEndCommandBuffer(commands)
    return commands


'''==Submitting and waiting==

``vkQueueSubmit2`` takes the command buffers and the semaphores to signal, each
with the pipeline stage after which the signal happens. A *timeline* semaphore
holds a 64-bit counter: the submission raises it to 1 when its commands have
finished, and ``vkWaitSemaphores`` returns when the counter reaches 1. The same
semaphore serves every later submission by raising the value again, which is why
a program needs one where the older API needed a fence for each frame in flight.
'''


def submit_and_wait(gpu, stack, commands):
    semaphore = vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo(
        pNext=vk.VkSemaphoreTypeCreateInfo(
            semaphoreType=vk.VK_SEMAPHORE_TYPE_TIMELINE, initialValue=0)))
    stack.callback(vk.vkDestroySemaphore, gpu.device, semaphore)
    vk.vkQueueSubmit2(gpu.queue, 1, [vk.VkSubmitInfo2(
        pCommandBufferInfos=[vk.VkCommandBufferSubmitInfo(commandBuffer=commands)],
        pSignalSemaphoreInfos=[vk.VkSemaphoreSubmitInfo(
            semaphore=semaphore, value=1, stageMask=vk.VK_PIPELINE_STAGE_2_ALL_COMMANDS_BIT)],
    )], None)
    vk.vkWaitSemaphores(gpu.device, vk.VkSemaphoreWaitInfo(
        pSemaphores=[semaphore], pValues=[1]), WAIT_NANOSECONDS)


'''==Putting it together==

Three buffers: the staging buffer the program writes (host visible), the data
buffer the shader works on (device local) and a readback buffer the program reads
(host visible). The ``ExitStack`` runs the destroy calls in reverse order when
the block ends, whether the program finished or failed.
'''


def run(gpu):
    values = np.arange(COUNT, dtype=np.float32)
    size = values.nbytes
    host = vk.VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | vk.VK_MEMORY_PROPERTY_HOST_COHERENT_BIT
    with contextlib.ExitStack() as stack:
        staging = Buffer(gpu, stack, size, vk.VK_BUFFER_USAGE_TRANSFER_SRC_BIT, host)
        data = Buffer(gpu, stack, size, vk.VK_BUFFER_USAGE_STORAGE_BUFFER_BIT
                      | vk.VK_BUFFER_USAGE_TRANSFER_SRC_BIT | vk.VK_BUFFER_USAGE_TRANSFER_DST_BIT,
                      vk.VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)
        readback = Buffer(gpu, stack, size, vk.VK_BUFFER_USAGE_TRANSFER_DST_BIT, host)
        np.frombuffer(staging.view, dtype=np.float32)[:] = values

        pipeline, layout = create_pipeline(gpu, stack)
        commands = record(gpu, stack, pipeline, layout, staging, data, readback)
        submit_and_wait(gpu, stack, commands)
        result = np.frombuffer(readback.view, dtype=np.float32).copy()
    return values, result


'''The result is compared with NumPy's own multiplication. Only the factor is a
float32 constant, so the products agree to the last bit.
'''
if __name__ == '__main__':
    with open_gpu(prefer=' '.join(sys.argv[1:])) as gpu:
        values, result = run(gpu)
        expected = values * np.float32(FACTOR)
        assert np.array_equal(result, expected), 'the GPU result differs from the CPU result'
        assert not gpu.messages, gpu.messages[0].text
        print('%s multiplied %d floats by %s: %s ... %s'
              % (gpu.name, COUNT, FACTOR, result[:4], result[-2:]))
