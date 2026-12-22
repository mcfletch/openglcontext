#! /usr/bin/env python
'''=Vulkan: Memory, Buffers and a Compute Shader=

The device from :doc:`vulkan_instance_and_device` can run a compute shader, which
is the smallest complete piece of Vulkan work. It shows every step a program takes
to use the GPU, and none of the graphics state a draw adds: make memory, put data
in it, record commands, submit them, wait, read the answer. This tutorial
multiplies a million floats by a constant on the GPU and checks the result.

Each step is something OpenGL did inside the driver, and each is a decision the
program now makes:

* Memory is allocated by the program, from the memory types the GPU lists, so the
  program says whether a buffer lives in memory the CPU can write or memory only the
  GPU reads fast.
* The GPU does not see a CPU write until the program says the write is finished, and
  does not run two commands in order unless the program says one depends on the other.
  Those statements are *barriers*.
* Commands are recorded into a command buffer and submitted afterwards. Recording is
  CPU work that can be done ahead, on any thread, and the submission that starts the
  GPU is one cheap call.
* Nothing says when the GPU is finished except a synchronisation object that the
  program waits on.

Four habits of modern Vulkan show here:

* A shader reaches its data through a *buffer device address*, a 64-bit pointer. The
  program passes the address in a push constant, so the pipeline has no descriptor set
  and no descriptor pool to make and manage.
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

'''
Where the names come from. ``vk`` is the Vulkan binding described in the previous
tutorial, and ``open_gpu`` is the function that tutorial wrote, imported from the file
beside this one (run the scripts from their directory). NumPy builds the arrays that
cross to the GPU and the structured type of the push constants.
``compile_glsl(source, stage)`` is a function of the engine,
:py:mod:`OpenGLContext.backends.vulkan.shaders`: it runs ``glslangValidator`` on the
text and returns the SPIR-V. The tutorials import it so that they do not
repeat the call to the compiler.
'''

'''==The shader==

A GPU runs machine code that differs between vendors and between generations of
one vendor, so Vulkan does not take source text. It takes SPIR-V, a binary
intermediate form that the driver turns into the GPU's own code when the pipeline is
made. A program makes SPIR-V by compiling a shading language ahead of time, and here
the language is GLSL and the compiler is ``glslangValidator``. The driver then needs
no GLSL compiler of its own, and every vendor reads the same bytes.

``buffer_reference`` declares ``Floats`` as a type that a 64-bit address points to,
which is what lets the shader read memory through an address. The push constant
block carries that address, the element count and the factor.

One invocation handles one element. A GPU runs invocations in *workgroups* that
share a piece of hardware, and a width of 64 fills one or two of the hardware's
lock-step groups of 32 or 64 threads on the common GPUs. The program dispatches
enough workgroups to cover the count, and the count is rounded up to a whole
workgroup, so the last workgroup has invocations past the end of the data.
``index < push.count`` stops them from writing there.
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

A buffer is made first and given memory second. The two are separate objects
because the program, and not the driver, decides where the bytes live: several
buffers can share one block of memory, and one allocation can be placed in whichever
memory suits it.

``vkGetBufferMemoryRequirements`` says how large the memory must be and which of
the device's *memory types* it can live in. The program then chooses, among those, a
type with the properties it wants:

* ``DEVICE_LOCAL`` is the GPU's fast memory. On a discrete GPU it is the card's own
  RAM, which the CPU cannot write directly.
* ``HOST_VISIBLE`` can be mapped into the program's address space, so the CPU
  writes it with ordinary stores. With ``HOST_COHERENT`` as well, the program does
  not flush its writes to the GPU or invalidate its reads from it.

A buffer's *usage* flags say what it will be used for: a copy source, a copy
destination, a storage buffer a shader writes. The driver can lay a buffer out
differently for each use, and the validation layer reports a buffer used in a way
it was not made for. Where the program asks for a device address, the buffer is made
with ``SHADER_DEVICE_ADDRESS`` and the allocation has to say so as well
(``VK_MEMORY_ALLOCATE_DEVICE_ADDRESS_BIT``).

This tutorial makes one allocation for each buffer, which keeps it readable. A
driver limits how many allocations a device can have (often 4096), so a program
with many buffers allocates large blocks and gives each buffer an offset in one.
Libraries such as the Vulkan Memory Allocator do that.
'''


class Buffer:
    """A buffer, its memory and, where it is host visible, a writable view of it"""

    def __init__(self, gpu, stack, size, usage, properties):
        '''``gpu`` is the object from the previous tutorial that holds the device. ``stack``
        is the ``ExitStack`` that will destroy what is made here. ``size`` is in bytes,
        ``usage`` the ``VK_BUFFER_USAGE_`` bits and ``properties`` the
        ``VK_MEMORY_PROPERTY_`` bits the memory has to have.

        ``VkBufferCreateInfo`` has ``size`` (bytes), ``usage`` (what the buffer is for,
        and every buffer here is also ``SHADER_DEVICE_ADDRESS`` so that it has an address)
        and ``sharingMode`` (explained below). ``vkCreateBuffer`` makes a buffer with no memory
        behind it yet.'''
        self.size = size
        self.buffer = vk.vkCreateBuffer(gpu.device, vk.VkBufferCreateInfo(
            size=size, usage=usage | vk.VK_BUFFER_USAGE_SHADER_DEVICE_ADDRESS_BIT,
            sharingMode=vk.VK_SHARING_MODE_EXCLUSIVE))
        '''``EXCLUSIVE`` sharing says one queue family uses the buffer at a time, which
        is true of these programs and lets the driver skip the bookkeeping that
        sharing between families needs.'''
        stack.callback(vk.vkDestroyBuffer, gpu.device, self.buffer)
        '''Each ``stack.callback`` is registered as soon as its object exists, so that
        if a later step fails the objects made so far are still destroyed, in the
        reverse of the order they were made.'''
        requirements = vk.vkGetBufferMemoryRequirements(gpu.device, self.buffer)
        '''The requirements have ``size`` (bytes the memory must provide, which can be more
        than the buffer's size because of alignment), ``alignment`` and ``memoryTypeBits``,
        a bit mask with a bit set for each memory type the buffer can use.

        ``VkMemoryAllocateInfo`` has ``allocationSize`` (the bytes to allocate) and
        ``memoryTypeIndex`` (which of the device's memory types to take them from, found
        by ``memory_type`` below). Its ``pNext`` chain carries the flag that makes the
        allocation usable through an address.'''
        self.memory = vk.vkAllocateMemory(gpu.device, vk.VkMemoryAllocateInfo(
            pNext=vk.VkMemoryAllocateFlagsInfo(flags=vk.VK_MEMORY_ALLOCATE_DEVICE_ADDRESS_BIT),
            allocationSize=requirements.size,
            memoryTypeIndex=memory_type(gpu, requirements.memoryTypeBits, properties)))
        stack.callback(vk.vkFreeMemory, gpu.device, self.memory)
        vk.vkBindBufferMemory(gpu.device, self.buffer, self.memory, 0)
        '''Binding joins the two objects. The buffer cannot be used before this call,
        and the offset (0 here) is where in the allocation the buffer starts.'''
        self.address = vk.vkGetBufferDeviceAddress(
            gpu.device, vk.VkBufferDeviceAddressInfo(buffer=self.buffer))
        '''The address is what the shader will be given. It stays the same for the
        life of the buffer, so it is read once.'''
        self.view = None
        if properties & vk.VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT:
            self.view = vk.map_memory(gpu.device, self.memory, 0, size)
            stack.callback(vk.vkUnmapMemory, gpu.device, self.memory)
            '''Mapping gives the program a Python ``memoryview`` of the memory (PyOpenGL's
            ``vk.map_memory`` wraps ``vkMapMemory``; the arguments after the device are
            the memory, the offset and the size). Writing to the view writes the GPU's
            buffer, and NumPy can wrap it with ``np.frombuffer``. The mapping is made once
            and kept, since a mapping that stays costs nothing and mapping again each time
            would cost a driver call. ``vkUnmapMemory`` is registered to end it.'''


def memory_type(gpu, allowed, wanted):
    """The index of a memory type in the bitmask ``allowed`` that has the ``wanted`` properties"""
    memory = vk.vkGetPhysicalDeviceMemoryProperties(gpu.physical)
    '''The device lists its memory types: each has ``propertyFlags`` (device local, host
    visible, coherent) and the heap it takes memory from. A buffer's ``allowed`` mask has
    bit *n* set when memory type *n* will do for it.'''
    for index in range(memory.memoryTypeCount):
        if allowed & (1 << index) and memory.memoryTypes[index].propertyFlags & wanted == wanted:
            return index
    '''The first type that is allowed and has every wanted property is returned. The
    list is ordered by the driver, which puts the types most programs want first.'''
    raise RuntimeError('no memory type has the properties %#x' % wanted)


'''==The pipeline==

A pipeline bundles the shader with the state around it. The driver compiles it to
the GPU's own code when it is made, so the cost of compiling is paid once, when the
program makes the pipeline, and a later command only binds it. OpenGL compiled the
state it needed when a draw first used it, which is a stall in the middle of a
frame that Vulkan moves to a place the program chooses.

A compute pipeline has the least state: one shader stage and a *layout*. The layout
says what resources the shader can reach. Here that is only a push constant range,
the bytes of push constants the compute stage reads, and there are no descriptor set
layouts because the shader finds its data through the address.

*Push constants* are a few bytes (at least 128 on every device) written into the
command buffer itself with ``vkCmdPushConstants``. They are the quickest way to give
a shader values that change for each dispatch, because there is no buffer to update,
no memory to keep coherent and no descriptor to bind.

The shader module can be destroyed as soon as the pipeline exists, since the
pipeline keeps what it needs.
'''
# The push constant block of the shader: an address, a count and a factor.
PUSH = np.dtype([('address', '<u8'), ('count', '<u4'), ('factor', '<f4')])


def create_pipeline(gpu, stack):
    code = compile_glsl(SHADER, 'comp')
    '''``'comp'`` names the shader stage, so the compiler knows the text is a compute
    shader. ``code`` is the SPIR-V.'''
    module = vk.vkCreateShaderModule(gpu.device, vk.VkShaderModuleCreateInfo(pCode=code))
    '''A *shader module* is the SPIR-V handed to the driver. It is not usable alone. A
    pipeline is made from it.'''
    layout = vk.vkCreatePipelineLayout(gpu.device, vk.VkPipelineLayoutCreateInfo(
        pPushConstantRanges=[vk.VkPushConstantRange(
            stageFlags=vk.VK_SHADER_STAGE_COMPUTE_BIT, offset=0, size=PUSH.itemsize)]))
    '''``VkPushConstantRange`` says which shader stages read the push constants
    (``stageFlags``), where in the block they start (``offset``) and how many bytes
    there are (``size``, taken from the NumPy type that describes the block).'''
    stack.callback(vk.vkDestroyPipelineLayout, gpu.device, layout)
    '''``vkCreateComputePipelines`` makes pipelines in a batch. Its arguments after the
    device are a pipeline cache (``None``, a place to keep compiled results between
    runs), the number of pipelines and a list of create infos, and it returns a list,
    of which this program takes the one. The create info names the shader ``stage``
    (the module and the ``pName`` of the function in it, ``main``) and the ``layout``.'''
    pipeline = vk.vkCreateComputePipelines(gpu.device, None, 1, [vk.VkComputePipelineCreateInfo(
        stage=vk.VkPipelineShaderStageCreateInfo(
            stage=vk.VK_SHADER_STAGE_COMPUTE_BIT, module=module, pName='main'),
        layout=layout)])[0]
    stack.callback(vk.vkDestroyPipeline, gpu.device, pipeline)
    vk.vkDestroyShaderModule(gpu.device, module)
    return pipeline, layout


'''==Barriers==

The GPU starts commands in the order they were recorded, and then lets them overlap:
a copy and the dispatch after it can be running at once, and a command that reads
what an earlier one wrote may read it before the write has finished. Writes also sit
in caches that another part of the GPU does not read. A program that does nothing
about this reads stale data or data half written, and the result differs between
GPUs, which is why the problem is easy to miss on one machine.

A synchronization2 barrier is a statement of the form *the writes of this stage
must be finished and visible to the reads of that one*, and it names both sides:

* ``srcStageMask`` and ``srcAccessMask`` are the work that must finish and the
  memory access it made.
* ``dstStageMask`` and ``dstAccessMask`` are the work that waits and the access it
  will make.

Naming the stages exactly, instead of waiting for everything, lets the GPU keep
other work running. Three barriers separate the four steps of this program:

* After the upload: the copy that fills the data buffer must finish before the
  shader reads it.
* After the shader: the shader's writes must finish before the copy that reads them
  back.
* After the copy back: the copy's writes must be visible to the host before the
  program reads them, which is a separate case from the two above because the
  reader is the CPU and not the GPU.
'''


def barrier(commands, source_stage, source_access, destination_stage, destination_access):
    '''``vkCmdPipelineBarrier2`` records a barrier into ``commands``. A ``VkDependencyInfo``
    holds the barriers to record, and a ``VkMemoryBarrier2`` is the kind that covers all
    memory, which suits the buffers here. The ``VK_PIPELINE_STAGE_2_`` constants
    name the stages and the ``VK_ACCESS_2_`` constants the kind of access (a read or a
    write, by a shader, a copy or the host).'''
    vk.vkCmdPipelineBarrier2(commands, vk.VkDependencyInfo(pMemoryBarriers=[vk.VkMemoryBarrier2(
        srcStageMask=source_stage, srcAccessMask=source_access,
        dstStageMask=destination_stage, dstAccessMask=destination_access)]))


'''==Recording==

Commands are recorded into a command buffer, which does nothing until it is
submitted. Recording is the CPU work of a frame, and keeping it apart from
submission is what lets a program record on several threads, or record a buffer once
and submit it again.

Command buffers come from a *pool*, which owns their memory. A pool may be used by one
thread at a time, so a program with several threads gives each its own. The pool is
created ``TRANSIENT`` because this buffer is recorded once and submitted once, and
the buffer begins with ``ONE_TIME_SUBMIT`` for the same reason: both tell the driver
it can use its cheapest allocation.

The order is upload, barrier, dispatch, barrier, download, barrier. The upload and
the download are ``vkCmdCopyBuffer2`` between the staging buffer, the data buffer and
the readback buffer. The shader works on device-local memory, which is fast for the GPU
and which the CPU cannot write, so the data takes the extra copies in and out.
The push constants set the address and the factor, and the dispatch rounds the element
count up to a whole number of workgroups.
'''


def record(gpu, stack, pipeline, layout, staging, data, readback):
    pool = vk.vkCreateCommandPool(gpu.device, vk.VkCommandPoolCreateInfo(
        flags=vk.VK_COMMAND_POOL_CREATE_TRANSIENT_BIT, queueFamilyIndex=gpu.family))
    stack.callback(vk.vkDestroyCommandPool, gpu.device, pool)
    '''The pool's ``queueFamilyIndex`` is the family whose queues will run what is
    recorded, because the commands a buffer can hold depend on what the family can do.'''
    commands = vk.vkAllocateCommandBuffers(gpu.device, vk.VkCommandBufferAllocateInfo(
        commandPool=pool, level=vk.VK_COMMAND_BUFFER_LEVEL_PRIMARY, commandBufferCount=1))[0]
    '''``vkAllocateCommandBuffers`` returns a list of ``commandBufferCount`` buffers, and
    ``[0]`` takes the one. They are freed with the pool, so there is nothing to
    destroy separately. A *primary* command buffer is one a queue accepts. A secondary one is recorded
    separately and called from a primary, which is for splitting one frame's recording
    across threads.'''
    vk.vkBeginCommandBuffer(commands, vk.VkCommandBufferBeginInfo(
        flags=vk.VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT))
    '''From here to ``vkEndCommandBuffer`` each ``vkCmd...`` call adds a command to the
    buffer and returns at once. Nothing runs on the GPU yet.'''

    transfer, compute, host = (vk.VK_PIPELINE_STAGE_2_COPY_BIT, vk.VK_PIPELINE_STAGE_2_COMPUTE_SHADER_BIT,
                               vk.VK_PIPELINE_STAGE_2_HOST_BIT)
    '''The three names above are *pipeline stages*, the parts of the GPU that do a kind of
    work: copies, compute shaders and the host (the CPU). A barrier names them.'''
    vk.vkCmdCopyBuffer2(commands, vk.VkCopyBufferInfo2(
        srcBuffer=staging.buffer, dstBuffer=data.buffer,
        pRegions=[vk.VkBufferCopy2(size=data.size)]))
    '''``vkCmdCopyBuffer2`` copies bytes from ``srcBuffer`` to ``dstBuffer``. ``pRegions``
    lists the ranges to copy as ``VkBufferCopy2`` records, with ``size`` and, where they
    are not 0, ``srcOffset`` and ``dstOffset``. The copy writes the data buffer, and the shader will read and write it, so the
    barrier waits for the copy's write and holds the shader back until the data is
    visible to it.'''
    barrier(commands, transfer, vk.VK_ACCESS_2_TRANSFER_WRITE_BIT,
            compute, vk.VK_ACCESS_2_SHADER_STORAGE_READ_BIT | vk.VK_ACCESS_2_SHADER_STORAGE_WRITE_BIT)

    push = np.array([(data.address, COUNT, FACTOR)], dtype=PUSH)
    '''The push constant block is one record of the NumPy type declared above, with the
    data buffer's address, the count and the factor, laid out as the shader expects.'''
    vk.vkCmdBindPipeline(commands, vk.VK_PIPELINE_BIND_POINT_COMPUTE, pipeline)
    '''Binding makes this the pipeline that the commands after it use. The bind point says
    that it is a compute pipeline, because graphics and compute pipelines are bound
    separately.'''
    vk.vkCmdPushConstants(commands, layout, vk.VK_SHADER_STAGE_COMPUTE_BIT, 0, push.nbytes, push)
    '''The arguments are the layout (which says where in the block each stage reads), the
    stages that can see the bytes, the offset, the size in bytes and the bytes.'''
    vk.vkCmdDispatch(commands, -(-COUNT // GROUP_SIZE), 1, 1)
    '''``vkCmdDispatch`` starts the shader on a grid of workgroups with the three
    dimensions given. The data is one-dimensional, so the other two are 1. The count of
    workgroups is the element count divided by the workgroup size, rounded up
    (``-(-a // b)`` is a ceiling division in integers).'''
    barrier(commands, compute, vk.VK_ACCESS_2_SHADER_STORAGE_WRITE_BIT,
            transfer, vk.VK_ACCESS_2_TRANSFER_READ_BIT)

    vk.vkCmdCopyBuffer2(commands, vk.VkCopyBufferInfo2(
        srcBuffer=data.buffer, dstBuffer=readback.buffer,
        pRegions=[vk.VkBufferCopy2(size=data.size)]))
    barrier(commands, transfer, vk.VK_ACCESS_2_TRANSFER_WRITE_BIT,
            host, vk.VK_ACCESS_2_HOST_READ_BIT)
    vk.vkEndCommandBuffer(commands)
    '''``vkEndCommandBuffer`` closes the recording. The buffer is now ready to submit.'''
    return commands


'''==Submitting and waiting==

``vkQueueSubmit2`` takes the command buffers and the semaphores to signal, each
with the pipeline stage after which the signal happens. Here the signal is after
all commands, which is when the host barrier above has made the results readable.

The program has to be told when the GPU is finished, because the submission returns
at once and the GPU runs behind it. A *timeline* semaphore holds a 64-bit counter:
the submission raises it to 1 when its commands have finished, and
``vkWaitSemaphores`` returns when the counter reaches 1. The wait names a timeout
in nanoseconds, so a hung GPU makes the program fail with an error and not wait
forever.

The same semaphore serves every later submission, by raising the value again. A
program that submits many frames needs one object where Vulkan 1.0 needed a fence
for each frame in flight, and the window tutorial does that.
'''


def submit_and_wait(gpu, stack, commands):
    semaphore = vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo(
        pNext=vk.VkSemaphoreTypeCreateInfo(
            semaphoreType=vk.VK_SEMAPHORE_TYPE_TIMELINE, initialValue=0)))
    '''A semaphore is binary unless its create info is extended with a
    ``VkSemaphoreTypeCreateInfo`` that says ``TIMELINE``. The counter starts at 0.'''
    stack.callback(vk.vkDestroySemaphore, gpu.device, semaphore)
    '''``vkQueueSubmit2`` sends work to a queue. Its arguments are the queue, the number of
    submissions, a list of ``VkSubmitInfo2`` and a fence (``None``, since the
    semaphore does that job). A ``VkSubmitInfo2`` lists the command buffers to run
    (``pCommandBufferInfos``), the semaphores to wait for before starting
    (``pWaitSemaphoreInfos``, none here) and the semaphores to signal when the commands
    finish (``pSignalSemaphoreInfos``). Each signal gives the ``value`` the counter is
    raised to and the ``stageMask`` after which it happens.'''
    vk.vkQueueSubmit2(gpu.queue, 1, [vk.VkSubmitInfo2(
        pCommandBufferInfos=[vk.VkCommandBufferSubmitInfo(commandBuffer=commands)],
        pSignalSemaphoreInfos=[vk.VkSemaphoreSubmitInfo(
            semaphore=semaphore, value=1, stageMask=vk.VK_PIPELINE_STAGE_2_ALL_COMMANDS_BIT)],
    )], None)
    '''``vkWaitSemaphores`` blocks the program until the semaphores in ``pSemaphores``
    have reached the matching numbers in ``pValues``, or the timeout passes.'''
    vk.vkWaitSemaphores(gpu.device, vk.VkSemaphoreWaitInfo(
        pSemaphores=[semaphore], pValues=[1]), WAIT_NANOSECONDS)


'''==Putting it together==

Three buffers, each with a job that fixes where its memory is:

* The staging buffer is host visible. The program writes the floats into it, and it
  is only ever the source of a copy.
* The data buffer is device local. The shader works on it, and the program never
  touches it, so it can sit in the memory the GPU reads fastest.
* The readback buffer is host visible and is the destination of the last copy, so
  the program can read the answer.

The ``ExitStack`` runs the destroy calls in reverse order when the block ends,
whether the program finished or failed. The result is copied out of the mapping
before the buffers are freed, since the view points into memory that is
unmapped and freed when the block ends.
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
        '''``staging.view`` is the mapped memory. ``np.frombuffer`` wraps it as a NumPy
        array without copying, and the assignment writes the floats into it.'''

        pipeline, layout = create_pipeline(gpu, stack)
        commands = record(gpu, stack, pipeline, layout, staging, data, readback)
        submit_and_wait(gpu, stack, commands)
        result = np.frombuffer(readback.view, dtype=np.float32).copy()
    return values, result


'''The result is compared with NumPy's own multiplication. Only the factor is a
float32 constant, so the products agree to the last bit. The same comparison is how a
GPU program is tested: a CPU version of the same arithmetic gives the expected values.
The program also asserts that the validation layer said nothing, because a barrier
that is missing can still give the right answer on the machine it was written on.
'''
if __name__ == '__main__':
    with open_gpu(prefer=' '.join(sys.argv[1:])) as gpu:
        values, result = run(gpu)
        expected = values * np.float32(FACTOR)
        assert np.array_equal(result, expected), 'the GPU result differs from the CPU result'
        assert not gpu.messages, gpu.messages[0].text
        print('%s multiplied %d floats by %s: %s ... %s'
              % (gpu.name, COUNT, FACTOR, result[:4], result[-2:]))
