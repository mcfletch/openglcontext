#! /usr/bin/env python
'''=Vulkan: Drawing a Triangle=

This tutorial draws one triangle into an image and writes the image to a PNG
file. It uses the device from :doc:`vulkan_instance_and_device` and the buffers
from :doc:`vulkan_compute`, and adds what drawing needs: an image to draw into,
a graphics pipeline, and *dynamic rendering*.

A draw goes through a fixed sequence of stages. The program supplies vertices in a
buffer, and the GPU:

1. runs the *vertex shader* once for each vertex, which decides where on the screen
   the vertex lands;
2. gathers the vertices into triangles, and the *rasteriser* works out which pixels
   each triangle covers;
3. runs the *fragment shader* once for each covered pixel, which decides its colour;
4. writes the colour into the image, blending it with what is there if the
   pipeline says to.

The program supplies the two shaders and says how each stage is set up. Compute
needed only a shader. A draw needs the rest as well, and a *graphics pipeline* is
the object that holds all of it.

Dynamic rendering (core since Vulkan 1.3) is how a program says which image the draw
writes. A draw names its colour and depth attachments when it begins and ends with the
commands ``vkCmdBeginRendering`` and ``vkCmdEndRendering``. Vulkan 1.0 made the program
build a render pass object that described the attachments and a framebuffer object
that bound images to it before any draw, and those two objects are not needed:
a pipeline states the formats of the attachments it draws to, and the draw states the
images.

The program draws into an image it owns, so it does not need a window. A window
adds a swapchain (images the display owns) and presentation; the tutorial
:doc:`vulkan_window` adds those to this one.
'''
from __future__ import annotations

import contextlib
import sys
import tempfile
from pathlib import Path

import numpy as np
from OpenGL import vk
from PIL import Image

from OpenGLContext.backends.vulkan.shaders import compile_glsl
from vulkan_compute import Buffer, barrier, memory_type, submit_and_wait
from vulkan_instance_and_device import open_gpu

'''
Where the names come from. ``Buffer``, ``barrier``, ``memory_type`` and
``submit_and_wait`` are the functions written in the compute tutorial, and ``open_gpu`` is
from the first one, imported from the files beside this one. ``compile_glsl`` is the
engine's wrapper for ``glslangValidator``. Pillow (``PIL``) writes the PNG, and
NumPy describes the vertex layout and holds the pixels.
'''

'''==The shaders==

Both shaders are GLSL, in the same form as the compute shader. The lines that are new
declare how data moves between the stages:

* ``layout(location = N) in vec2 position;`` declares an input to the stage. In the
  vertex shader the inputs come from the vertex buffer, one set for each vertex.
  The ``location`` number is how the pipeline says below which part of each vertex
  goes to which input. ``vec2`` and ``vec3`` are vectors of two and three floats.
* ``layout(location = N) out ...`` declares an output. The vertex shader's
  ``fragment_colour`` output is the fragment shader's input of the same location. The
  rasteriser *interpolates* it: a pixel halfway between two vertices receives
  halfway between their colours, which is what blends the three corner colours across
  the triangle.
* ``gl_Position`` is the vertex shader's required output, the vertex's position in
  *clip space*. The x and y of clip space run from -1 to 1 across the image, and the
  GPU divides each position by its fourth component, ``w``, to map it there (here
  ``w`` is 1, so the division does nothing). Vulkan's clip space has +Y pointing down
  the image, where OpenGL's points up, and its depth runs from 0 to 1.
* The fragment shader's one output, location 0, is the colour written to colour
  attachment 0.

A *push constant* block gives the vertex stage two numbers for each draw: an
angle to turn the triangle by and the image's aspect ratio, which divides the
width back out so that the turned triangle keeps its shape. Push constants are
bytes written into the command buffer, the quickest way to hand a shader a few
values that change for every draw. ``main`` is the function that runs for each
vertex or each pixel, and its first lines rotate ``position`` by ``angle``.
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
'''==The vertices==

A vertex here is a position (x, y) and a colour (r, g, b). NumPy's structured type
``VERTEX_DTYPE`` lays them out as the GPU will read them: float32 values one after
another, 8 bytes of position and then 12 of colour, 20 bytes for each vertex. The
three corners are in clip space (see above), so the first is at the top, 0.8 of the way
up from the middle, and the other two are at the bottom corners. The colours are red,
green and blue.
'''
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
bind. Its fields say what it is:

* ``imageType`` is 2D, ``extent`` is its size in pixels (a depth of 1 for a flat
  image), ``mipLevels`` is 1 because there is no chain of smaller copies, and
  ``arrayLayers`` is 1 because it is one picture and not an array of them.
* ``format`` is how each pixel is stored. ``R8G8B8A8_UNORM`` is four channels of 8
  bits, as numbers from 0 to 1 (UNORM). The names ``R``, ``G``, ``B`` and ``A`` mean
  red, green, blue and alpha.
* ``samples`` is the number of samples for each pixel: 1 means no multisampling.
* ``usage`` says what it will be used for: here a colour attachment to draw
  into and a transfer source to copy out of.
* ``tiling`` is ``OPTIMAL``, which lets the GPU lay the pixels out as it likes. The
  layout differs between GPUs and is why a program cannot read an image's bytes
  directly. It copies them into a buffer instead, and this program does that at the
  end.
* ``initialLayout`` is ``UNDEFINED``, because the image has no contents yet. Layouts
  are the next section.

A shader or a draw uses an image through a *view*, which says how to interpret it:
the type (2D), the format, and the *subresource range*, the part of the image the view
covers (the colour aspect, mip level 0 and array layer 0, one of each). The same image
can have several views, such as one that reads it as a different format.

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
    '''The memory is asked for, allocated and bound exactly as a buffer's was. The image
    is ``DEVICE_LOCAL`` because only the GPU draws to it.'''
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


'''The range is kept in a constant because the view, the layout changes and the
window tutorial all name the same part of an image.
'''
COLOUR_RANGE = vk.VkImageSubresourceRange(
    aspectMask=vk.VK_IMAGE_ASPECT_COLOR_BIT, baseMipLevel=0, levelCount=1,
    baseArrayLayer=0, layerCount=1)

'''==The pipeline==

A graphics pipeline holds all the fixed state of a draw, which the driver
compiles together with the shaders. It is expensive to make, so a program makes
its pipelines once and binds them while it draws. Each part below is a structure
that the pipeline's create info points to.

The shader stages come first: one ``VkPipelineShaderStageCreateInfo`` for each shader
module, with the stage it runs in and the name of its entry function.
'''


def create_pipeline(gpu, stack, colour_format=COLOUR_FORMAT):
    """The pipeline for drawing the triangle to images of ``colour_format``, and its layout"""
    stages = []
    for stage, code in ((vk.VK_SHADER_STAGE_VERTEX_BIT, compile_glsl(VERTEX, 'vert')),
                        (vk.VK_SHADER_STAGE_FRAGMENT_BIT, compile_glsl(FRAGMENT, 'frag'))):
        module = vk.vkCreateShaderModule(gpu.device, vk.VkShaderModuleCreateInfo(pCode=code))
        stack.callback(vk.vkDestroyShaderModule, gpu.device, module)
        stages.append(vk.VkPipelineShaderStageCreateInfo(stage=stage, module=module, pName='main'))
    '''The two shaders are compiled to SPIR-V and made into modules, as in the compute
    tutorial, and the modules are destroyed with the rest when the stack unwinds.

    The *layout* names the push constant range the vertex stage reads, and no
    descriptor sets, because the shaders use none.'''
    layout = vk.vkCreatePipelineLayout(gpu.device, vk.VkPipelineLayoutCreateInfo(
        pPushConstantRanges=[vk.VkPushConstantRange(
            stageFlags=vk.VK_SHADER_STAGE_VERTEX_BIT, offset=0, size=PUSH.itemsize)]))
    stack.callback(vk.vkDestroyPipelineLayout, gpu.device, layout)

    '''The *vertex input state* says how the bytes of the vertex buffer become the
    vertex shader's inputs. A *binding* is one buffer the vertices come from: this one
    is binding 0, ``stride`` is 20 bytes from one vertex to the next, and the input
    rate is ``VERTEX`` so it advances for each vertex (``INSTANCE`` would advance
    for each instance in an instanced draw). An *attribute* is one input of the shader:
    ``location`` matches the number in the shader, ``binding`` is where its bytes come
    from, ``format`` is how to read them and ``offset`` is where in the vertex they
    start. The position is two 32-bit signed floats (``R32G32_SFLOAT``, named for the
    channels of an image format, though here they are x and y) at offset 0, and the
    colour is three of them at offset 8.'''
    vertex_input = vk.VkPipelineVertexInputStateCreateInfo(
        pVertexBindingDescriptions=[vk.VkVertexInputBindingDescription(
            binding=0, stride=VERTEX_DTYPE.itemsize, inputRate=vk.VK_VERTEX_INPUT_RATE_VERTEX)],
        pVertexAttributeDescriptions=[
            vk.VkVertexInputAttributeDescription(
                location=0, binding=0, format=vk.VK_FORMAT_R32G32_SFLOAT,
                offset=VERTEX_DTYPE.fields['position'][1]),
            vk.VkVertexInputAttributeDescription(
                location=1, binding=0, format=vk.VK_FORMAT_R32G32B32_SFLOAT,
                offset=VERTEX_DTYPE.fields['colour'][1])])
    '''*Input assembly* says how vertices form shapes. ``TRIANGLE_LIST`` takes every
    three vertices as one triangle. Other topologies draw points, lines and strips.'''
    input_assembly = vk.VkPipelineInputAssemblyStateCreateInfo(
        topology=vk.VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST)
    '''The *viewport* maps clip space to pixels, and the *scissor* is a rectangle outside
    which nothing is written. The pipeline here says only how many of each there are.
    Both are *dynamic state* (below): the command buffer sets them when it draws, so the
    pipeline is not tied to one image size and the same one draws at any size.'''
    viewport = vk.VkPipelineViewportStateCreateInfo(viewportCount=1, scissorCount=1)
    '''*Rasterization* decides what the rasteriser does with each triangle.
    ``polygonMode`` ``FILL`` colours the covered pixels (the alternatives draw only
    edges or points). ``cullMode`` ``NONE`` draws triangles whichever way they face,
    where a solid object would cull the back faces, and ``frontFace`` says which winding
    counts as the front for that. ``lineWidth`` is 1, which is the only value a
    device is required to support.'''
    rasterization = vk.VkPipelineRasterizationStateCreateInfo(
        polygonMode=vk.VK_POLYGON_MODE_FILL, cullMode=vk.VK_CULL_MODE_NONE,
        frontFace=vk.VK_FRONT_FACE_COUNTER_CLOCKWISE, lineWidth=1.0)
    '''*Multisample* is one sample for each pixel, which matches the image above.'''
    multisample = vk.VkPipelineMultisampleStateCreateInfo(
        rasterizationSamples=vk.VK_SAMPLE_COUNT_1_BIT)
    '''*Colour blend* has one entry for each colour attachment. ``colorWriteMask`` 0xF
    writes all four channels (red, green, blue and alpha are one bit each), and blending
    is off because ``blendEnable`` is left false, so the fragment's colour replaces
    what the image holds.'''
    blend = vk.VkPipelineColorBlendStateCreateInfo(pAttachments=[
        vk.VkPipelineColorBlendAttachmentState(colorWriteMask=0xF)])
    '''*Dynamic state* lists what is left out of the pipeline and set from the
    command buffer instead: here the viewport and the scissor. There is no depth test in
    this pipeline, which draws one triangle. The next tutorials turn it on.'''
    dynamic = vk.VkPipelineDynamicStateCreateInfo(pDynamicStates=[
        vk.VK_DYNAMIC_STATE_VIEWPORT, vk.VK_DYNAMIC_STATE_SCISSOR])
    '''The graphics pipeline joins the parts. ``VkPipelineRenderingCreateInfo`` in the
    ``pNext`` chain is what replaces the render pass: it states the format of each colour
    attachment the pipeline will draw to (and would state the depth and stencil formats,
    which this draw does not have). A draw whose attachments have other formats than
    these is invalid, which is why the window tutorial makes its pipeline with the
    swapchain's format.'''
    pipeline = vk.vkCreateGraphicsPipelines(gpu.device, None, 1, [vk.VkGraphicsPipelineCreateInfo(
        pNext=vk.VkPipelineRenderingCreateInfo(pColorAttachmentFormats=[colour_format]),
        pStages=stages,
        pVertexInputState=vertex_input,
        pInputAssemblyState=input_assembly,
        pViewportState=viewport,
        pRasterizationState=rasterization,
        pMultisampleState=multisample,
        pColorBlendState=blend,
        pDynamicState=dynamic,
        layout=layout,
    )])[0]
    stack.callback(vk.vkDestroyPipeline, gpu.device, pipeline)
    return pipeline, layout


'''==Image layouts==

An image is always in a *layout*, which tells the driver how its memory is
arranged for the next use. A GPU can keep an image in a form that is quick to draw
to and a different form that is quick to sample or copy from, and the layout says which
form it is in now. A new image is ``UNDEFINED``. It has to be in
``COLOR_ATTACHMENT_OPTIMAL`` to be drawn to and ``TRANSFER_SRC_OPTIMAL`` to be
copied from, and an *image memory barrier* moves it from one to the next. The barrier
also orders the work on either side, like the memory barriers of the compute
tutorial, so the same four stage and access arguments are there: the work that
must finish first, and the work that must wait.

The two queue family fields are ``IGNORED`` because the image stays with one family.
Setting them is how an image is handed from one family to another.

Moving from ``UNDEFINED`` says the old contents do not matter, which is what a
frame that is about to clear the image wants, and lets the driver skip preserving them.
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
colour attachment says which view to draw to, which layout it is in
while rendering (``imageLayout``, which has to be the layout the barrier before put it
in), what to do with its old contents when rendering begins (``loadOp`` ``CLEAR`` to the
background colour) and what to do with the result when it ends (``storeOp`` ``STORE``
it, since the program wants the picture). Clearing as part of beginning is cheaper than
a separate clear command, and on GPUs that draw in tiles the old contents are never
read at all.

Because the viewport and scissor are dynamic they are set when the pipeline is
bound, to the whole of the area being drawn. ``draw_triangle`` is one function
because the window tutorial draws the same triangle into the images of a
swapchain.
'''


def draw_triangle(commands, view, extent, pipeline, layout, vertices, angle=0.0):
    """Clear the image ``view`` looks at and draw the triangle, turned by ``angle`` radians"""
    area = vk.VkRect2D(extent=extent)
    '''A ``VkRect2D`` is an offset and an extent. The offset is left at (0, 0), so this is
    the whole image.'''
    vk.vkCmdBeginRendering(commands, vk.VkRenderingInfo(
        renderArea=area, layerCount=1,
        pColorAttachments=[vk.VkRenderingAttachmentInfo(
            imageView=view, imageLayout=vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
            loadOp=vk.VK_ATTACHMENT_LOAD_OP_CLEAR, storeOp=vk.VK_ATTACHMENT_STORE_OP_STORE,
            clearValue=vk.VkClearValue(color=vk.VkClearColorValue(float32=list(BACKGROUND))))]))
    '''``renderArea`` is the part of the attachments the draw may change, and
    ``layerCount`` the number of layers (1). ``pColorAttachments`` lists the colour
    attachments, here one, whose ``clearValue`` is the background as four floats.'''
    vk.vkCmdBindPipeline(commands, vk.VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline)
    vk.vkCmdSetViewport(commands, 0, 1, [vk.VkViewport(
        x=0.0, y=0.0, width=float(extent.width), height=float(extent.height),
        minDepth=0.0, maxDepth=1.0)])
    '''``vkCmdSetViewport`` sets the viewports from number 0, 1 of them. A ``VkViewport``
    is the rectangle in pixels that clip space maps onto, and the range of depth values
    it maps to.'''
    vk.vkCmdSetScissor(commands, 0, 1, [area])
    push = np.array([(angle, extent.width / extent.height)], dtype=PUSH)
    vk.vkCmdPushConstants(commands, layout, vk.VK_SHADER_STAGE_VERTEX_BIT, 0, push.nbytes, push)
    '''The push constants are the angle and the aspect ratio that the vertex shader
    reads.'''
    vk.vkCmdBindVertexBuffers(commands, 0, 1, [vertices.buffer], [0])
    '''``vkCmdBindVertexBuffers`` binds buffers to the pipeline's bindings from number 0:
    1 buffer, with the byte offset 0 in it.'''
    vk.vkCmdDraw(commands, len(TRIANGLE), 1, 0, 0)
    '''``vkCmdDraw`` starts the draw. Its arguments are the number of vertices (3), the
    number of instances (1, so no instancing), and the first vertex and first instance
    (both 0).'''
    vk.vkCmdEndRendering(commands)


'''After the draw, the image moves to the transfer layout and is copied into a
buffer the program can read. The two constants name the stage and access of a colour
attachment's writes: the work the second layout change waits for.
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
    '''The pool and the command buffer are made as in the compute tutorial. The recording
    is, in order:

    1. A layout change from ``UNDEFINED`` to ``COLOR_ATTACHMENT_OPTIMAL``. Nothing
       came before it that it has to wait for, so its source stage is ``NONE``.'''
    transition(commands, image, vk.VK_IMAGE_LAYOUT_UNDEFINED, vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
               vk.VK_PIPELINE_STAGE_2_NONE, 0, STAGE, ACCESS)
    '''2. The draw.'''
    draw_triangle(commands, view, vk.VkExtent2D(width=WIDTH, height=HEIGHT), pipeline, layout, vertices)
    '''3. A layout change to ``TRANSFER_SRC_OPTIMAL``, which waits for the draw's writes to
    finish and makes them visible to the copy.'''
    transition(commands, image, vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
               vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, STAGE, ACCESS,
               vk.VK_PIPELINE_STAGE_2_COPY_BIT, vk.VK_ACCESS_2_TRANSFER_READ_BIT)
    '''4. The copy from the image to the readback buffer. ``VkBufferImageCopy2`` says which
    part of the image to copy (``imageSubresource`` and ``imageExtent``) and where in the
    buffer it goes. The buffer's offset is 0, and its row length is left at 0, which means the rows
    are packed one after another with no padding.'''
    vk.vkCmdCopyImageToBuffer2(commands, vk.VkCopyImageToBufferInfo2(
        srcImage=image, srcImageLayout=vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
        dstBuffer=readback.buffer, pRegions=[vk.VkBufferImageCopy2(
            imageSubresource=vk.VkImageSubresourceLayers(
                aspectMask=vk.VK_IMAGE_ASPECT_COLOR_BIT, mipLevel=0, baseArrayLayer=0, layerCount=1),
            imageExtent=vk.VkExtent3D(width=WIDTH, height=HEIGHT, depth=1))]))
    '''5. A barrier that makes the copy's writes visible to the host, which reads the buffer
    after the submission is done.'''
    barrier(commands, vk.VK_PIPELINE_STAGE_2_COPY_BIT, vk.VK_ACCESS_2_TRANSFER_WRITE_BIT,
            vk.VK_PIPELINE_STAGE_2_HOST_BIT, vk.VK_ACCESS_2_HOST_READ_BIT)
    vk.vkEndCommandBuffer(commands)
    return commands


'''==Running it==

The vertices go to the GPU in a host-visible buffer, written through its mapped view
(a memoryview, which a slice assignment of bytes fills). For three vertices that is
the right choice. A mesh of any size goes through a staging buffer into device-local
memory, as the compute tutorial's data did.

``readback`` holds the pixels afterwards, row after row, four bytes each, with no
padding because the image is tightly packed. NumPy reads them as an array of
height by width by four channels, and the ``.copy()`` takes the pixels out of the
mapped memory before the buffers are freed.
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


'''The picture is written with Pillow. The program checks that something was drawn by
comparing a corner pixel, which is the background, with the middle pixel, which is
inside the triangle and has been shaded. It also checks that the validation layer
said nothing.
'''
if __name__ == '__main__':
    with open_gpu(prefer=' '.join(sys.argv[1:])) as gpu:
        pixels = draw(gpu)
        assert not gpu.messages, gpu.messages[0].text
        assert tuple(pixels[0, 0]) != tuple(pixels[HEIGHT // 2, WIDTH // 2]), 'nothing was drawn'
        path = Path(tempfile.gettempdir()) / 'vulkan_triangle.png'
        Image.fromarray(pixels).save(path)
        print('%s drew %dx%d pixels to %s' % (gpu.name, WIDTH, HEIGHT, path))
