#! /usr/bin/env python
'''=Vulkan: Drawing a Triangle=

This tutorial draws one triangle into an image and writes the image to a PNG
file. It uses the device from :doc:`vulkan_instance_and_device` and the buffers
from :doc:`vulkan_compute`, and adds what drawing needs: an image to draw into,
a graphics pipeline, and *dynamic rendering*.

Dynamic rendering (core since Vulkan 1.3) is how a program draws today. A draw
names its colour and depth attachments when it begins and ends with the commands
``vkCmdBeginRendering`` and ``vkCmdEndRendering``. The render pass and framebuffer
objects of Vulkan 1.0 are not made, and a pipeline states the formats of the
attachments it draws to instead of pointing at a render pass.

The program draws into an image it owns, so it does not need a window. A window
adds a swapchain (images the display owns) and presentation; the tutorial
:doc:`vulkan_window` adds those to this one.
'''
from __future__ import annotations

import contextlib
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from OpenGL import vk
from PIL import Image

from OpenGLContext.backends.vulkan.shaders import compile_glsl
from vulkan_compute import Buffer, barrier, memory_type, submit_and_wait
from vulkan_instance_and_device import open_gpu

'''==The shaders==

A vertex shader runs once for each vertex and writes ``gl_Position``, in *clip
space*. Vulkan's clip space has +Y pointing down the image, where OpenGL's
points up, and its depth runs from 0 to 1. A fragment shader runs once for each
pixel the triangle covers and writes that pixel's colour.

The vertex has a position and a colour, each read from the vertex buffer by the
location the pipeline assigns. The colour passes from the vertex stage to the
fragment stage, and the rasteriser interpolates it across the triangle.

A *push constant* block gives the vertex stage two numbers for each draw: an
angle to turn the triangle by and the image's aspect ratio, which divides the
width back out so that the turned triangle keeps its shape. Push constants are
bytes written into the command buffer, the quickest way to hand a shader a few
values that change for every draw.
'''
VERTEX = """
#version 450
layout(location = 0) in vec2 position;
layout(location = 1) in vec3 colour;
layout(location = 0) out vec3 fragment_colour;
layout(push_constant) uniform Push { float angle; float aspect; } push;

void main() {
    float c = cos(push.angle);
    float s = sin(push.angle);
    vec2 turned = vec2(c * position.x - s * position.y, s * position.x + c * position.y);
    gl_Position = vec4(turned.x / push.aspect, turned.y, 0.0, 1.0);
    fragment_colour = colour;
}
"""
FRAGMENT = """
#version 450
layout(location = 0) in vec3 fragment_colour;
layout(location = 0) out vec4 colour;

void main() {
    colour = vec4(fragment_colour, 1.0);
}
"""
#: Position (x, y) and colour (r, g, b) of each corner: float32, 20 bytes a vertex.
VERTEX_DTYPE = np.dtype([('position', '<f4', 2), ('colour', '<f4', 3)])
TRIANGLE = np.array([
    ((0.0, -0.8), (1.0, 0.1, 0.1)),
    ((0.8, 0.8), (0.1, 1.0, 0.1)),
    ((-0.8, 0.8), (0.1, 0.2, 1.0)),
], dtype=VERTEX_DTYPE)

WIDTH, HEIGHT = 640, 480
COLOUR_FORMAT = vk.VK_FORMAT_R8G8B8A8_UNORM
PUSH = np.dtype([('angle', '<f4'), ('aspect', '<f4')])
BACKGROUND = (0.05, 0.05, 0.08, 1.0)

'''==The image to draw into==

An image is made like a buffer: create it, ask what memory it needs, allocate,
bind. Its usage says what it will be used for: here a colour attachment to draw
into and a transfer source to copy out of. ``OPTIMAL`` tiling lets the GPU lay the
pixels out as it likes, which is why a program cannot read them directly and
copies them into a buffer instead.

A shader or a draw uses an image through a *view*, which says how to interpret it
(2D, this format, the colour aspect).

The format ``R8G8B8A8_UNORM`` stores the numbers the fragment shader writes as
they are, so the picture shows the colours the vertices were given. A format ending
in ``_SRGB`` encodes what the shader writes from linear light to the sRGB curve,
which is what a renderer that lights and blends in linear light wants for a
display; the window tutorial draws into one.
'''


def create_image(gpu, stack):
    image = vk.vkCreateImage(gpu.device, vk.VkImageCreateInfo(
        imageType=vk.VK_IMAGE_TYPE_2D, format=COLOUR_FORMAT,
        extent=vk.VkExtent3D(width=WIDTH, height=HEIGHT, depth=1),
        mipLevels=1, arrayLayers=1, samples=vk.VK_SAMPLE_COUNT_1_BIT,
        tiling=vk.VK_IMAGE_TILING_OPTIMAL,
        usage=vk.VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | vk.VK_IMAGE_USAGE_TRANSFER_SRC_BIT,
        sharingMode=vk.VK_SHARING_MODE_EXCLUSIVE, initialLayout=vk.VK_IMAGE_LAYOUT_UNDEFINED))
    stack.callback(vk.vkDestroyImage, gpu.device, image)
    requirements = vk.vkGetImageMemoryRequirements(gpu.device, image)
    memory = vk.vkAllocateMemory(gpu.device, vk.VkMemoryAllocateInfo(
        allocationSize=requirements.size,
        memoryTypeIndex=memory_type(gpu, requirements.memoryTypeBits,
                                    vk.VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)))
    stack.callback(vk.vkFreeMemory, gpu.device, memory)
    vk.vkBindImageMemory(gpu.device, image, memory, 0)
    view = vk.vkCreateImageView(gpu.device, vk.VkImageViewCreateInfo(
        image=image, viewType=vk.VK_IMAGE_VIEW_TYPE_2D, format=COLOUR_FORMAT,
        subresourceRange=COLOUR_RANGE))
    stack.callback(vk.vkDestroyImageView, gpu.device, view)
    return image, view


COLOUR_RANGE = vk.VkImageSubresourceRange(
    aspectMask=vk.VK_IMAGE_ASPECT_COLOR_BIT, baseMipLevel=0, levelCount=1,
    baseArrayLayer=0, layerCount=1)

'''==The pipeline==

A graphics pipeline holds all the fixed state of a draw, which the driver
compiles together with the shaders. It is expensive to make, so a program makes
its pipelines once and binds them while it draws.

* ``VkPipelineRenderingCreateInfo`` in the ``pNext`` chain is what replaces the
  render pass: it states the format of each colour attachment (and of the depth
  and stencil attachments, which this draw does not have).
* The vertex input state says how the bytes of the vertex buffer become the
  shader's inputs: one binding, 20 bytes per vertex, with a position at offset 0
  and a colour at offset 8.
* The layout names the push constant range the vertex stage reads.
* The viewport and the scissor are *dynamic state*: the pipeline does not fix
  them, and the command buffer sets them. One pipeline then draws at any size.
* No blending, no culling and no depth test. The next tutorials turn them on.
'''


def create_pipeline(gpu, stack, colour_format=COLOUR_FORMAT):
    """The pipeline for drawing the triangle to images of ``colour_format``, and its layout"""
    stages = []
    for stage, code in ((vk.VK_SHADER_STAGE_VERTEX_BIT, compile_glsl(VERTEX, 'vert')),
                        (vk.VK_SHADER_STAGE_FRAGMENT_BIT, compile_glsl(FRAGMENT, 'frag'))):
        module = vk.vkCreateShaderModule(gpu.device, vk.VkShaderModuleCreateInfo(pCode=code))
        stack.callback(vk.vkDestroyShaderModule, gpu.device, module)
        stages.append(vk.VkPipelineShaderStageCreateInfo(stage=stage, module=module, pName='main'))
    layout = vk.vkCreatePipelineLayout(gpu.device, vk.VkPipelineLayoutCreateInfo(
        pPushConstantRanges=[vk.VkPushConstantRange(
            stageFlags=vk.VK_SHADER_STAGE_VERTEX_BIT, offset=0, size=PUSH.itemsize)]))
    stack.callback(vk.vkDestroyPipelineLayout, gpu.device, layout)
    pipeline = vk.vkCreateGraphicsPipelines(gpu.device, None, 1, [vk.VkGraphicsPipelineCreateInfo(
        pNext=vk.VkPipelineRenderingCreateInfo(pColorAttachmentFormats=[colour_format]),
        pStages=stages,
        pVertexInputState=vk.VkPipelineVertexInputStateCreateInfo(
            pVertexBindingDescriptions=[vk.VkVertexInputBindingDescription(
                binding=0, stride=VERTEX_DTYPE.itemsize, inputRate=vk.VK_VERTEX_INPUT_RATE_VERTEX)],
            pVertexAttributeDescriptions=[
                vk.VkVertexInputAttributeDescription(
                    location=0, binding=0, format=vk.VK_FORMAT_R32G32_SFLOAT,
                    offset=VERTEX_DTYPE.fields['position'][1]),
                vk.VkVertexInputAttributeDescription(
                    location=1, binding=0, format=vk.VK_FORMAT_R32G32B32_SFLOAT,
                    offset=VERTEX_DTYPE.fields['colour'][1])]),
        pInputAssemblyState=vk.VkPipelineInputAssemblyStateCreateInfo(
            topology=vk.VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST),
        pViewportState=vk.VkPipelineViewportStateCreateInfo(viewportCount=1, scissorCount=1),
        pRasterizationState=vk.VkPipelineRasterizationStateCreateInfo(
            polygonMode=vk.VK_POLYGON_MODE_FILL, cullMode=vk.VK_CULL_MODE_NONE,
            frontFace=vk.VK_FRONT_FACE_COUNTER_CLOCKWISE, lineWidth=1.0),
        pMultisampleState=vk.VkPipelineMultisampleStateCreateInfo(
            rasterizationSamples=vk.VK_SAMPLE_COUNT_1_BIT),
        pColorBlendState=vk.VkPipelineColorBlendStateCreateInfo(pAttachments=[
            vk.VkPipelineColorBlendAttachmentState(colorWriteMask=0xF)]),
        pDynamicState=vk.VkPipelineDynamicStateCreateInfo(pDynamicStates=[
            vk.VK_DYNAMIC_STATE_VIEWPORT, vk.VK_DYNAMIC_STATE_SCISSOR]),
        layout=layout,
    )])[0]
    stack.callback(vk.vkDestroyPipeline, gpu.device, pipeline)
    return pipeline, layout


'''==Image layouts==

An image is always in a *layout*, which tells the driver how its memory is
arranged for the next use. A new image is ``UNDEFINED``. It has to be in
``COLOR_ATTACHMENT_OPTIMAL`` to be drawn to and ``TRANSFER_SRC_OPTIMAL`` to be
copied from, and an *image memory barrier* moves it from one to the next while it
also orders the work on either side, like the memory barriers of the compute
tutorial.

Moving from ``UNDEFINED`` says the old contents do not matter, which is what a
frame that is about to clear the image wants.
'''


def transition(commands, image, old, new, source, source_access, destination, destination_access):
    vk.vkCmdPipelineBarrier2(commands, vk.VkDependencyInfo(pImageMemoryBarriers=[
        vk.VkImageMemoryBarrier2(
            srcStageMask=source, srcAccessMask=source_access,
            dstStageMask=destination, dstAccessMask=destination_access,
            oldLayout=old, newLayout=new,
            srcQueueFamilyIndex=vk.VK_QUEUE_FAMILY_IGNORED, dstQueueFamilyIndex=vk.VK_QUEUE_FAMILY_IGNORED,
            image=image, subresourceRange=COLOUR_RANGE)]))


'''==Recording the draw==

The draw goes between ``vkCmdBeginRendering`` and ``vkCmdEndRendering``. The
colour attachment says which view to draw to, what to do with its old contents
when rendering begins (``CLEAR`` to the background colour) and what to do with the
result when it ends (``STORE`` it, since the program wants the picture).

Because the viewport and scissor are dynamic they are set when the pipeline is
bound, to the whole of the area being drawn. ``draw_triangle`` is one function
because the window tutorial draws the same triangle into the images of a
swapchain.
'''


def draw_triangle(commands, view, extent, pipeline, layout, vertices, angle=0.0):
    """Clear the image ``view`` looks at and draw the triangle, turned by ``angle`` radians"""
    area = vk.VkRect2D(extent=extent)
    vk.vkCmdBeginRendering(commands, vk.VkRenderingInfo(
        renderArea=area, layerCount=1,
        pColorAttachments=[vk.VkRenderingAttachmentInfo(
            imageView=view, imageLayout=vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
            loadOp=vk.VK_ATTACHMENT_LOAD_OP_CLEAR, storeOp=vk.VK_ATTACHMENT_STORE_OP_STORE,
            clearValue=vk.VkClearValue(color=vk.VkClearColorValue(float32=list(BACKGROUND))))]))
    vk.vkCmdBindPipeline(commands, vk.VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline)
    vk.vkCmdSetViewport(commands, 0, 1, [vk.VkViewport(
        x=0.0, y=0.0, width=float(extent.width), height=float(extent.height),
        minDepth=0.0, maxDepth=1.0)])
    vk.vkCmdSetScissor(commands, 0, 1, [area])
    push = np.array([(angle, extent.width / extent.height)], dtype=PUSH)
    vk.vkCmdPushConstants(commands, layout, vk.VK_SHADER_STAGE_VERTEX_BIT, 0, push.nbytes, push)
    vk.vkCmdBindVertexBuffers(commands, 0, 1, [vertices.buffer], [0])
    vk.vkCmdDraw(commands, len(TRIANGLE), 1, 0, 0)
    vk.vkCmdEndRendering(commands)


'''After the draw, the image moves to the transfer layout and is copied into a
buffer the program can read.
'''
STAGE = vk.VK_PIPELINE_STAGE_2_COLOR_ATTACHMENT_OUTPUT_BIT
ACCESS = vk.VK_ACCESS_2_COLOR_ATTACHMENT_WRITE_BIT


def record(gpu, stack, pipeline, layout, image, view, vertices, readback):
    pool = vk.vkCreateCommandPool(gpu.device, vk.VkCommandPoolCreateInfo(
        flags=vk.VK_COMMAND_POOL_CREATE_TRANSIENT_BIT, queueFamilyIndex=gpu.family))
    stack.callback(vk.vkDestroyCommandPool, gpu.device, pool)
    commands = vk.vkAllocateCommandBuffers(gpu.device, vk.VkCommandBufferAllocateInfo(
        commandPool=pool, level=vk.VK_COMMAND_BUFFER_LEVEL_PRIMARY, commandBufferCount=1))[0]
    vk.vkBeginCommandBuffer(commands, vk.VkCommandBufferBeginInfo(
        flags=vk.VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT))

    transition(commands, image, vk.VK_IMAGE_LAYOUT_UNDEFINED, vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
               vk.VK_PIPELINE_STAGE_2_NONE, 0, STAGE, ACCESS)
    draw_triangle(commands, view, vk.VkExtent2D(width=WIDTH, height=HEIGHT), pipeline, layout, vertices)
    transition(commands, image, vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
               vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, STAGE, ACCESS,
               vk.VK_PIPELINE_STAGE_2_COPY_BIT, vk.VK_ACCESS_2_TRANSFER_READ_BIT)
    vk.vkCmdCopyImageToBuffer2(commands, vk.VkCopyImageToBufferInfo2(
        srcImage=image, srcImageLayout=vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
        dstBuffer=readback.buffer, pRegions=[vk.VkBufferImageCopy2(
            imageSubresource=vk.VkImageSubresourceLayers(
                aspectMask=vk.VK_IMAGE_ASPECT_COLOR_BIT, mipLevel=0, baseArrayLayer=0, layerCount=1),
            imageExtent=vk.VkExtent3D(width=WIDTH, height=HEIGHT, depth=1))]))
    barrier(commands, vk.VK_PIPELINE_STAGE_2_COPY_BIT, vk.VK_ACCESS_2_TRANSFER_WRITE_BIT,
            vk.VK_PIPELINE_STAGE_2_HOST_BIT, vk.VK_ACCESS_2_HOST_READ_BIT)
    vk.vkEndCommandBuffer(commands)
    return commands


'''==Running it==

The vertices go to the GPU in a host-visible buffer. For three vertices that is
the right choice; a mesh of any size goes through a staging buffer into device-local
memory, as the compute tutorial's data did.

``readback`` holds the pixels afterwards, row after row, four bytes each, with no
padding because the image is tightly packed.
'''


def draw(gpu):
    host = vk.VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | vk.VK_MEMORY_PROPERTY_HOST_COHERENT_BIT
    with contextlib.ExitStack() as stack:
        vertices = Buffer(gpu, stack, TRIANGLE.nbytes, vk.VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, host)
        vertices.view[:TRIANGLE.nbytes] = TRIANGLE.tobytes()
        readback = Buffer(gpu, stack, WIDTH * HEIGHT * 4, vk.VK_BUFFER_USAGE_TRANSFER_DST_BIT, host)
        image, view = create_image(gpu, stack)
        pipeline, layout = create_pipeline(gpu, stack)
        commands = record(gpu, stack, pipeline, layout, image, view, vertices, readback)
        submit_and_wait(gpu, stack, commands)
        return np.frombuffer(readback.view, dtype=np.uint8).reshape(HEIGHT, WIDTH, 4).copy()


'''The picture is written with Pillow. The pixel at the middle of the image is
inside the triangle and has been shaded; the corner is the background.
'''
if __name__ == '__main__':
    with open_gpu(prefer=' '.join(sys.argv[1:])) as gpu:
        pixels = draw(gpu)
        assert not gpu.messages, gpu.messages[0].text
        assert tuple(pixels[0, 0]) != tuple(pixels[HEIGHT // 2, WIDTH // 2]), 'nothing was drawn'
        path = Path(tempfile.gettempdir()) / 'vulkan_triangle.png'
        Image.fromarray(pixels).save(path)
        print('%s drew %dx%d pixels to %s' % (gpu.name, WIDTH, HEIGHT, path))
