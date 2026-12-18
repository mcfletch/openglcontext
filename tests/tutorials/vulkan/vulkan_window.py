#! /usr/bin/env python
'''=Vulkan: Drawing into a Window=

The triangle of :doc:`vulkan_triangle` drew into an image the program owned. A
window is different: the display owns the images it shows, and the program has to
borrow them. A *swapchain* is the queue of images that the program and the display
pass between them. The program *acquires* an image, draws it and *presents* it, and
the display shows it when it next refreshes. While one image is on the screen the
program is drawing another, which is what stops the picture from showing a half-drawn
frame.

This tutorial opens a GLFW window and spins the triangle in it. The pieces that
are new are:

* a *surface*, Vulkan's name for a window it can present to, made by GLFW from the
  window and the instance;
* the swapchain, its images and a view of each, made again whenever the window
  changes size;
* two *frames in flight*, so the CPU records the next frame while the GPU draws
  the last one;
* synchronisation between the display, the queue and the program: binary
  semaphores where the display is involved and one timeline semaphore where only
  the program and the queue are.

Run it with ``OPENGLCONTEXT_AUTO_EXIT_FRAMES=300`` to close the window after 300
frames, and with ``OPENGLCONTEXT_HIDDEN=1`` and ``OPENGLCONTEXT_NO_VSYNC=1`` to
run without showing it, the way the test suite does.
'''
from __future__ import annotations

import contextlib
import ctypes
import os
import sys
import time

import glfw
from OpenGL import vk

from vulkan_compute import Buffer
from vulkan_instance_and_device import open_gpu
from vulkan_triangle import (
    ACCESS, STAGE, TRIANGLE, create_pipeline, draw_triangle, transition,
)

'''
Where the names come from. ``glfw`` is the Python binding of GLFW, a small library that
opens a window, reads its events and, for Vulkan, makes a surface for it. Qt, wx, Tk
and SDL do the same job, and the Vulkan code below does not depend on which. ``Buffer``
is from the compute tutorial, ``open_gpu`` from the first, and ``create_pipeline``,
``draw_triangle`` and ``transition`` from the triangle tutorial, so everything about the
draw itself is as it was and only the target changes. ``STAGE`` and ``ACCESS`` are the
stage and access of a colour attachment's writes.
'''
FRAMES_IN_FLIGHT = 2
WAIT_NANOSECONDS = 10 * 10**9
SPIN_RADIANS_PER_SECOND = 1.0

'''==The window and its surface==

GLFW is told not to make an OpenGL context (``CLIENT_API`` is ``NO_API``), since
Vulkan will draw to the window. ``VISIBLE`` is a window hint that the tutorial
turns off when ``OPENGLCONTEXT_HIDDEN`` is set, so a test can run without a window
appearing. ``glfw.create_window`` takes the size, the title, a monitor (``None``
for a window and not full screen) and a window to share with (``None``).

A surface is how Vulkan names a window it can present to. Each platform makes it
differently (Wayland, X11 and Windows have extensions of their own), and GLFW knows
which: ``glfw.get_required_instance_extensions()`` lists the instance extensions the
platform's surface needs, which the program passes to ``open_gpu``, and
``glfw.create_window_surface`` makes the surface from the instance and the window.
It writes the surface handle into a ``ctypes.c_uint64`` the program supplies, and
returns a ``VkResult`` that is checked here because GLFW is not the Vulkan binding.

The device needs one extension to use a swapchain, ``VK_KHR_swapchain``. The
queue family the program draws with has to be one that can present to this
surface, which :py:func:`~vulkan_instance_and_device.open_gpu` checks when it
chooses the family.
'''


def open_window(width=800, height=600, title='Vulkan'):
    if not glfw.init():
        raise RuntimeError('GLFW did not start')
    if not glfw.vulkan_supported():
        raise RuntimeError('GLFW found no Vulkan loader')
    glfw.window_hint(glfw.CLIENT_API, glfw.NO_API)
    glfw.window_hint(glfw.VISIBLE, os.environ.get('OPENGLCONTEXT_HIDDEN', '') in ('', '0'))
    window = glfw.create_window(width, height, title, None, None)
    if not window:
        raise RuntimeError('GLFW could not open a window')
    return window


def make_surface_for(window):
    """A function that makes the window's surface on an instance"""
    def make_surface(instance):
        '''``open_gpu`` calls this with the instance once it exists, because a surface is
        made from an instance and the choice of GPU needs the surface.'''
        surface = ctypes.c_uint64()
        result = glfw.create_window_surface(instance, window, None, ctypes.byref(surface))
        if result != vk.VK_SUCCESS:
            raise RuntimeError('GLFW could not make a surface (VkResult %d)' % result)
        return vk.VkSurfaceKHR(surface.value)
    return make_surface


'''==The swapchain==

What a swapchain can be depends on the surface, and the program asks:

* The *capabilities* (``VkSurfaceCapabilitiesKHR``) give the least and most images
  (``minImageCount``, and ``maxImageCount`` where 0 means no limit), the size
  (``currentExtent``, and the smallest and largest the surface accepts) and the
  transform the display applies (``currentTransform``, which is a rotation on a phone
  or a rotated monitor). A size of ``0xFFFFFFFF`` means the surface takes whatever
  the program chooses, which is then the window's framebuffer size in pixels (on a
  display that scales, that is more than the window's size in screen units).
* The *format* is how the pixels are stored, and the *colour space* is how the
  display reads them. ``B8G8R8A8_SRGB`` stores colours in the sRGB encoding, so the
  shader writes linear values and the hardware encodes them, which is what makes
  blending and lighting come out right. A surface lists the formats it supports, and
  the program takes this one where it is offered and the first otherwise.
* The *present mode* decides when an image is shown. ``FIFO`` waits for the
  display's refresh and every driver has it. ``MAILBOX`` replaces the waiting
  image with the newest, so the program can draw as fast as it likes without
  tearing. ``IMMEDIATE`` shows an image at once and may tear. The program takes
  ``FIFO`` unless vsync is off.

One more image than the minimum keeps the program from waiting on the driver.
When a swapchain is replaced (the window was resized), the old one goes in
``oldSwapchain`` so the driver can reuse what it can, and is destroyed afterwards.
'''


def choose_format(formats):
    for candidate in formats:
        if (candidate.format == vk.VK_FORMAT_B8G8R8A8_SRGB
                and candidate.colorSpace == vk.VK_COLOR_SPACE_SRGB_NONLINEAR_KHR):
            return candidate
    return formats[0]


def choose_present_mode(modes, vsync):
    if not vsync:
        for mode in (vk.VK_PRESENT_MODE_MAILBOX_KHR, vk.VK_PRESENT_MODE_IMMEDIATE_KHR):
            if mode in modes:
                return mode
    return vk.VK_PRESENT_MODE_FIFO_KHR


class Swapchain:
    """A swapchain, a view of each of its images and a semaphore for each to present with"""

    def __init__(self, gpu, window, vsync, old=None):
        capabilities = vk.vkGetPhysicalDeviceSurfaceCapabilitiesKHR(gpu.physical, gpu.surface)
        self.format = choose_format(vk.vkGetPhysicalDeviceSurfaceFormatsKHR(gpu.physical, gpu.surface))
        mode = choose_present_mode(
            vk.vkGetPhysicalDeviceSurfacePresentModesKHR(gpu.physical, gpu.surface), vsync)
        '''Three questions put to the surface, each answered for this GPU. They return the
        capabilities structure, a list of formats and a list of present modes.'''
        if capabilities.currentExtent.width != 0xFFFFFFFF:
            self.extent = capabilities.currentExtent
        else:
            width, height = glfw.get_framebuffer_size(window)
            limits = (capabilities.minImageExtent, capabilities.maxImageExtent)
            self.extent = vk.VkExtent2D(
                width=min(max(width, limits[0].width), limits[1].width),
                height=min(max(height, limits[0].height), limits[1].height))
        '''The size is the surface's own where it has one. Otherwise it is the window's
        framebuffer size, held between the smallest and largest the surface accepts.'''
        count = capabilities.minImageCount + 1
        if capabilities.maxImageCount:
            count = min(count, capabilities.maxImageCount)
        self.gpu = gpu
        '''``VkSwapchainCreateInfoKHR`` says what to make:

        * ``surface``: the window to present to.
        * ``minImageCount``: how many images to ask for. The driver may make more.
        * ``imageFormat`` and ``imageColorSpace``: the chosen format and colour space.
        * ``imageExtent``: the size in pixels.
        * ``imageArrayLayers``: 1, since each image is one picture (more is for stereo
          displays).
        * ``imageUsage``: what the program does with the images, here draws to them as
          colour attachments.
        * ``imageSharingMode``: ``EXCLUSIVE``, since one queue family uses them.
        * ``preTransform``: the display's own transform, passed back so the driver
          does not rotate the picture itself.
        * ``compositeAlpha``: ``OPAQUE``, so the window's transparency is ignored and
          the alpha channel is not used to blend it with the desktop.
        * ``presentMode``: when an image is shown, from above.
        * ``clipped``: lets the driver skip the pixels of the window that another
          window covers.
        * ``oldSwapchain``: the swapchain this one replaces, or 0 for none.'''
        self.handle = vk.vkCreateSwapchainKHR(gpu.device, vk.VkSwapchainCreateInfoKHR(
            surface=gpu.surface, minImageCount=count, imageFormat=self.format.format,
            imageColorSpace=self.format.colorSpace, imageExtent=self.extent, imageArrayLayers=1,
            imageUsage=vk.VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,
            imageSharingMode=vk.VK_SHARING_MODE_EXCLUSIVE,
            preTransform=capabilities.currentTransform,
            compositeAlpha=vk.VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR,
            presentMode=mode, clipped=True, oldSwapchain=old.handle if old else 0))
        self.images = vk.vkGetSwapchainImagesKHR(gpu.device, self.handle)
        '''The swapchain creates its own images, and the program asks for them with
        ``vkGetSwapchainImagesKHR``. They belong to the swapchain, so there is
        no allocation to make and no memory to free, and they are destroyed
        with it.'''
        self.views = [vk.vkCreateImageView(gpu.device, vk.VkImageViewCreateInfo(
            image=image, viewType=vk.VK_IMAGE_VIEW_TYPE_2D, format=self.format.format,
            subresourceRange=vk.VkImageSubresourceRange(
                aspectMask=vk.VK_IMAGE_ASPECT_COLOR_BIT, levelCount=1, layerCount=1)))
            for image in self.images]
        '''Each image gets a view, as the triangle tutorial's image did, because a draw
        names its attachment by view.

        Presenting waits on a semaphore the submission signals. There is one for
        each swapchain *image*, not each frame in flight: the display may still be
        waiting on an image's semaphore when the next frame in flight would reuse it.'''
        self.render_finished = [vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo())
                                for _ in self.images]

    def destroy(self):
        for semaphore in self.render_finished:
            vk.vkDestroySemaphore(self.gpu.device, semaphore)
        for view in self.views:
            vk.vkDestroyImageView(self.gpu.device, view)
        vk.vkDestroySwapchainKHR(self.gpu.device, self.handle)


'''==Frames in flight==

If the program drew one frame, waited for the GPU to finish it and then began the
next, the CPU and the GPU would take turns and each would be idle half the time.
Instead the program keeps two frames in flight: each has its own command buffer,
which the CPU can record while the GPU works through the other's.

A frame's command buffer may be recorded again only when the GPU has finished with
it. The program tracks that with one timeline semaphore: every submission signals
the next number, and the frame remembers the number its last submission signalled.
Before the frame is recorded again the program waits for the semaphore to reach
that number. One timeline semaphore does the work of a fence for each frame.

The binary semaphore ``image_available`` is the one place the display is involved,
and a presentation engine only works with binary semaphores (a signal and a wait,
with no counter). ``vkAcquireNextImageKHR`` signals it when the acquired image is ready
to be drawn on, and the submission waits on it at the colour-attachment-output stage,
so that the work before that stage (reading the vertices, running the vertex shader)
can start before the image is available.

Each frame has its own command pool, because a pool is used by one thread at a time
and a frame is recorded on its own. The pool is made with
``RESET_COMMAND_BUFFER`` so that the one buffer in it can be recorded again each time the frame is used.
'''


class Frame:
    def __init__(self, gpu, stack):
        pool = vk.vkCreateCommandPool(gpu.device, vk.VkCommandPoolCreateInfo(
            flags=vk.VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, queueFamilyIndex=gpu.family))
        stack.callback(vk.vkDestroyCommandPool, gpu.device, pool)
        self.commands = vk.vkAllocateCommandBuffers(gpu.device, vk.VkCommandBufferAllocateInfo(
            commandPool=pool, level=vk.VK_COMMAND_BUFFER_LEVEL_PRIMARY, commandBufferCount=1))[0]
        self.image_available = vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo())
        '''A ``VkSemaphoreCreateInfo`` with no ``pNext`` makes a binary semaphore.'''
        stack.callback(vk.vkDestroySemaphore, gpu.device, self.image_available)
        self.submitted = 0
        '''``submitted`` is the timeline value this frame's last submission will have
        signalled. It starts at 0, which the semaphore already holds, so the first wait
        returns at once.'''


def wait_for(gpu, timeline, value):
    vk.vkWaitSemaphores(gpu.device, vk.VkSemaphoreWaitInfo(
        pSemaphores=[timeline], pValues=[value]), WAIT_NANOSECONDS)


'''==One frame==

* Wait until the GPU has finished this frame slot's previous use.
* Acquire an image. If the surface no longer matches the swapchain
  (``OUT_OF_DATE``) nothing can be drawn and the swapchain is made again.
* Record: the image goes from ``UNDEFINED`` to a colour attachment, the triangle is
  drawn, and the image goes to ``PRESENT_SRC_KHR``, the layout the display reads.
* Submit, waiting for the image and signalling both the present semaphore and the
  timeline.
* Present, waiting for the present semaphore. ``SUBOPTIMAL`` and ``OUT_OF_DATE``
  mean the swapchain should be made again before the next frame.

The function returns the timeline value it signalled, or ``None`` if it drew nothing,
and whether the swapchain has to be recreated.
'''


def draw_frame(gpu, frame, swapchain, timeline, value, pipeline, layout, vertices, angle):
    wait_for(gpu, timeline, frame.submitted)
    '''The frame's last submission signalled ``frame.submitted``. Once the semaphore
    reaches it the GPU has finished with this frame's command buffer, and the buffer
    is safe to record again.'''
    try:
        result, index = vk.vkAcquireNextImageKHR(
            gpu.device, swapchain.handle, WAIT_NANOSECONDS, frame.image_available, None)
    except vk.VkErrorOutOfDateKHR:
        return None, True
    '''``vkAcquireNextImageKHR`` asks the display for an image to draw. Its arguments are
    the swapchain, a timeout, the semaphore to signal when the image is ready and a fence
    (``None``). It returns the result code and the *index* of the image in the
    swapchain's list. An error code raises, and ``OUT_OF_DATE`` (the window changed size, so
    the swapchain no longer fits it) is caught, because it is not a failure and the loop
    makes a new swapchain. A ``SUBOPTIMAL`` result is not an error and is
    returned, and it is dealt with at the end.'''
    vk.vkResetCommandBuffer(frame.commands, 0)
    vk.vkBeginCommandBuffer(frame.commands, vk.VkCommandBufferBeginInfo(
        flags=vk.VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT))
    '''Resetting empties the buffer so that it is recorded afresh for this frame.
    It is recorded every frame because the swapchain image it draws to changes.'''
    image = swapchain.images[index]
    transition(frame.commands, image, vk.VK_IMAGE_LAYOUT_UNDEFINED,
               vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, STAGE, 0, STAGE, ACCESS)
    '''The image comes from the display with contents the program does not want, so it
    moves from ``UNDEFINED``, which discards them. Both stages are colour attachment
    output because the semaphore wait in the submission already holds the work back to
    that stage.'''
    draw_triangle(frame.commands, swapchain.views[index], swapchain.extent, pipeline, layout, vertices, angle)
    transition(frame.commands, image, vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
               vk.VK_IMAGE_LAYOUT_PRESENT_SRC_KHR, STAGE, ACCESS, vk.VK_PIPELINE_STAGE_2_NONE, 0)
    '''The display reads an image in ``PRESENT_SRC_KHR`` layout. Nothing in the queue
    runs after this, because the present waits on a semaphore instead, so the
    destination stage is ``NONE``.'''
    vk.vkEndCommandBuffer(frame.commands)

    '''The submission has one wait and two signals:

    * It waits for ``image_available`` at the colour-attachment-output stage.
    * It signals ``render_finished`` for this image, which the present waits on.
    * It signals the timeline to ``value``, which is how the frame learns that the GPU
      has finished with its command buffer.'''
    vk.vkQueueSubmit2(gpu.queue, 1, [vk.VkSubmitInfo2(
        pWaitSemaphoreInfos=[vk.VkSemaphoreSubmitInfo(
            semaphore=frame.image_available, stageMask=STAGE)],
        pCommandBufferInfos=[vk.VkCommandBufferSubmitInfo(commandBuffer=frame.commands)],
        pSignalSemaphoreInfos=[
            vk.VkSemaphoreSubmitInfo(semaphore=swapchain.render_finished[index], stageMask=STAGE),
            vk.VkSemaphoreSubmitInfo(
                semaphore=timeline, value=value, stageMask=vk.VK_PIPELINE_STAGE_2_ALL_COMMANDS_BIT)],
    )], None)
    frame.submitted = value
    '''A binary semaphore ignores the ``value`` field of its submit info, and a timeline
    one uses it.'''
    try:
        presented = vk.vkQueuePresentKHR(gpu.queue, vk.VkPresentInfoKHR(
            pWaitSemaphores=[swapchain.render_finished[index]],
            pSwapchains=[swapchain.handle], pImageIndices=[index]))
    except vk.VkErrorOutOfDateKHR:
        return value, True
    '''``vkQueuePresentKHR`` gives the image back to the display, which shows it at the
    next refresh. ``pWaitSemaphores`` is what it waits for before showing the image, and
    ``pSwapchains`` and ``pImageIndices`` are parallel lists that name the images to
    present. The submission above has already been made, so an ``OUT_OF_DATE`` here still
    returns its value.'''
    return value, presented == vk.VK_SUBOPTIMAL_KHR or result == vk.VK_SUBOPTIMAL_KHR


'''==The loop==

The window's size is in screen units, and the swapchain's in pixels; GLFW's
framebuffer size is the one to compare. A resize is noticed in two ways: the
framebuffer size differs from the swapchain's, or the display reports the
swapchain out of date or suboptimal. Either way the queue is idle, the old
swapchain is replaced and the loop goes on. A minimised window has a framebuffer
of 0 by 0 pixels, which no swapchain can have, so the loop waits for an event.

* ``glfw.poll_events()`` takes the window's pending events (close, resize, input),
  and ``glfw.window_should_close`` is true once the user closes the window.
* ``value`` is the last timeline value the program used. Every frame signals the next
  number, so the frames are numbered in order.
* ``drawn % FRAMES_IN_FLIGHT`` alternates between the two frames.
* The angle is the seconds since the start, so the triangle turns at the same
  rate whatever the frame rate is.
* ``stale`` is true when the display has said the swapchain needs replacing.
'''


def run(gpu, window, vsync, frame_limit):
    started = time.monotonic()
    with contextlib.ExitStack() as stack:
        vertices = Buffer(gpu, stack, TRIANGLE.nbytes, vk.VK_BUFFER_USAGE_VERTEX_BUFFER_BIT,
                          vk.VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | vk.VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)
        vertices.view[:TRIANGLE.nbytes] = TRIANGLE.tobytes()
        swapchain = Swapchain(gpu, window, vsync)
        stack.callback(lambda: swapchain.destroy())
        '''The swapchain is destroyed through a lambda, so the call finds the swapchain
        the loop holds at the end, which is not the one made here once a resize has
        replaced it.'''
        pipeline, layout = create_pipeline(gpu, stack, swapchain.format.format)
        '''The pipeline is made with the swapchain's format, which it has to match, and
        the triangle tutorial's ``create_pipeline`` takes it as an argument for this.'''
        timeline = vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo(
            pNext=vk.VkSemaphoreTypeCreateInfo(semaphoreType=vk.VK_SEMAPHORE_TYPE_TIMELINE, initialValue=0)))
        stack.callback(vk.vkDestroySemaphore, gpu.device, timeline)
        frames = [Frame(gpu, stack) for _ in range(FRAMES_IN_FLIGHT)]
        stack.callback(vk.vkDeviceWaitIdle, gpu.device)
        '''This callback is registered last, so it runs first when the stack unwinds: the
        GPU is idle before anything it was using is destroyed.'''

        value = drawn = 0
        stale = False
        while not glfw.window_should_close(window) and (not frame_limit or drawn < frame_limit):
            glfw.poll_events()
            width, height = glfw.get_framebuffer_size(window)
            if width == 0 or height == 0:
                glfw.wait_events()
                continue
            if stale or (width, height) != (swapchain.extent.width, swapchain.extent.height):
                vk.vkDeviceWaitIdle(gpu.device)
                old, swapchain = swapchain, Swapchain(gpu, window, vsync, swapchain)
                old.destroy()
                stale = False
            '''A replaced swapchain is made while the old one still exists, so the driver
            can take over what it can. The old one is destroyed after the GPU is idle,
            since a frame in flight may still be drawing to its images.'''
            angle = SPIN_RADIANS_PER_SECOND * (time.monotonic() - started)
            submitted, stale = draw_frame(
                gpu, frames[drawn % FRAMES_IN_FLIGHT], swapchain, timeline, value + 1,
                pipeline, layout, vertices, angle)
            if submitted:
                value = submitted
                drawn += 1
        return drawn


'''==Running it==

The ``ExitStack`` runs its callbacks in reverse, so the first thing it does is
wait for the device to be idle, and only then are the semaphores, the swapchain
and the buffers destroyed: an object may not be destroyed while the GPU is still
using it.

The program reads its settings from the environment: the frame limit and the vsync
choice, as above. The window is opened first, because the surface is made from it and the
GPU is chosen for it, and the window is destroyed last, after the device and the instance
are gone.
'''
if __name__ == '__main__':
    frame_limit = int(os.environ.get('OPENGLCONTEXT_AUTO_EXIT_FRAMES') or 0)
    vsync = os.environ.get('OPENGLCONTEXT_NO_VSYNC', '') in ('', '0')
    window = open_window()
    try:
        with open_gpu(
            prefer=' '.join(sys.argv[1:]),
            instance_extensions=glfw.get_required_instance_extensions(),
            device_extensions=[vk.VK_KHR_SWAPCHAIN_EXTENSION_NAME],
            make_surface=make_surface_for(window),
        ) as gpu:
            drawn = run(gpu, window, vsync, frame_limit)
            assert not gpu.messages, gpu.messages[0].text
            print('%s presented %d frames' % (gpu.name, drawn))
    finally:
        glfw.destroy_window(window)
        glfw.terminate()
