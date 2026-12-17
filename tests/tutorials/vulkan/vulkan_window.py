#! /usr/bin/env python
'''=Vulkan: Drawing into a Window=

The triangle of :doc:`vulkan_triangle` drew into an image the program owned. A
window shows the images of a *swapchain*, a queue of images that the program and
the display pass between them: the program *acquires* an image, draws it and
*presents* it, and the display shows it when it next refreshes.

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

FRAMES_IN_FLIGHT = 2
WAIT_NANOSECONDS = 10 * 10**9
SPIN_RADIANS_PER_SECOND = 1.0

'''==The window and its surface==

GLFW is told not to make an OpenGL context (``CLIENT_API`` is ``NO_API``), since
Vulkan will draw to the window. It knows which instance extensions its platform's
surfaces need (``VK_KHR_wayland_surface``, ``VK_KHR_xcb_surface``, the Win32 one),
and ``create_window_surface`` makes the surface from the window and the instance.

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
        surface = ctypes.c_uint64()
        result = glfw.create_window_surface(instance, window, None, ctypes.byref(surface))
        if result != vk.VK_SUCCESS:
            raise RuntimeError('GLFW could not make a surface (VkResult %d)' % result)
        return vk.VkSurfaceKHR(surface.value)
    return make_surface


'''==The swapchain==

What a swapchain can be depends on the surface, and the program asks:

* The *capabilities* give the least and most images, the size, and the transform
  the display applies. A size of ``0xFFFFFFFF`` means the surface takes whatever
  the program chooses, which is then the window's framebuffer size in pixels (on a
  display that scales, that is more than the window's size in screen units).
* The *format* is how the pixels are stored. ``B8G8R8A8_SRGB`` stores colours in
  the sRGB encoding, so the shader writes linear values and the hardware encodes
  them, which is what makes blending and lighting come out right.
* The *present mode* decides when an image is shown. ``FIFO`` waits for the
  display's refresh and every driver has it. ``MAILBOX`` replaces the waiting
  image with the newest, so the program can draw as fast as it likes without
  tearing. ``IMMEDIATE`` shows an image at once and may tear.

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
        if capabilities.currentExtent.width != 0xFFFFFFFF:
            self.extent = capabilities.currentExtent
        else:
            width, height = glfw.get_framebuffer_size(window)
            limits = (capabilities.minImageExtent, capabilities.maxImageExtent)
            self.extent = vk.VkExtent2D(
                width=min(max(width, limits[0].width), limits[1].width),
                height=min(max(height, limits[0].height), limits[1].height))
        count = capabilities.minImageCount + 1
        if capabilities.maxImageCount:
            count = min(count, capabilities.maxImageCount)
        self.gpu = gpu
        self.handle = vk.vkCreateSwapchainKHR(gpu.device, vk.VkSwapchainCreateInfoKHR(
            surface=gpu.surface, minImageCount=count, imageFormat=self.format.format,
            imageColorSpace=self.format.colorSpace, imageExtent=self.extent, imageArrayLayers=1,
            imageUsage=vk.VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,
            imageSharingMode=vk.VK_SHARING_MODE_EXCLUSIVE,
            preTransform=capabilities.currentTransform,
            compositeAlpha=vk.VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR,
            presentMode=mode, clipped=True, oldSwapchain=old.handle if old else 0))
        self.images = vk.vkGetSwapchainImagesKHR(gpu.device, self.handle)
        self.views = [vk.vkCreateImageView(gpu.device, vk.VkImageViewCreateInfo(
            image=image, viewType=vk.VK_IMAGE_VIEW_TYPE_2D, format=self.format.format,
            subresourceRange=vk.VkImageSubresourceRange(
                aspectMask=vk.VK_IMAGE_ASPECT_COLOR_BIT, levelCount=1, layerCount=1)))
            for image in self.images]
        '''Presenting waits on a semaphore the submission signals. There is one for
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
next, the CPU and the GPU would take turns. Instead the program keeps two frames
in flight: each has its own command buffer, which the CPU can record while the GPU
works through the other's.

A frame's command buffer may be recorded again only when the GPU has finished with
it. The program tracks that with one timeline semaphore: every submission signals
the next number, and the frame remembers the number its last submission signalled.
Before the frame is recorded again the program waits for the semaphore to reach
that number. One timeline semaphore does the work of a fence for each frame.

The binary semaphore ``image_available`` is the one place the display is involved:
``vkAcquireNextImageKHR`` signals it when the acquired image is ready to be drawn
on, and the submission waits on it, at the colour-attachment-output stage, so that
the vertex work can start before the image is available.
'''


class Frame:
    def __init__(self, gpu, stack):
        pool = vk.vkCreateCommandPool(gpu.device, vk.VkCommandPoolCreateInfo(
            flags=vk.VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, queueFamilyIndex=gpu.family))
        stack.callback(vk.vkDestroyCommandPool, gpu.device, pool)
        self.commands = vk.vkAllocateCommandBuffers(gpu.device, vk.VkCommandBufferAllocateInfo(
            commandPool=pool, level=vk.VK_COMMAND_BUFFER_LEVEL_PRIMARY, commandBufferCount=1))[0]
        self.image_available = vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo())
        stack.callback(vk.vkDestroySemaphore, gpu.device, self.image_available)
        self.submitted = 0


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

The function returns whether the swapchain has to be recreated.
'''


def draw_frame(gpu, frame, swapchain, timeline, value, pipeline, layout, vertices, angle):
    wait_for(gpu, timeline, frame.submitted)
    try:
        result, index = vk.vkAcquireNextImageKHR(
            gpu.device, swapchain.handle, WAIT_NANOSECONDS, frame.image_available, None)
    except vk.VkErrorOutOfDateKHR:
        return None, True
    vk.vkResetCommandBuffer(frame.commands, 0)
    vk.vkBeginCommandBuffer(frame.commands, vk.VkCommandBufferBeginInfo(
        flags=vk.VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT))
    image = swapchain.images[index]
    transition(frame.commands, image, vk.VK_IMAGE_LAYOUT_UNDEFINED,
               vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, STAGE, 0, STAGE, ACCESS)
    draw_triangle(frame.commands, swapchain.views[index], swapchain.extent, pipeline, layout, vertices, angle)
    transition(frame.commands, image, vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
               vk.VK_IMAGE_LAYOUT_PRESENT_SRC_KHR, STAGE, ACCESS, vk.VK_PIPELINE_STAGE_2_NONE, 0)
    vk.vkEndCommandBuffer(frame.commands)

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
    try:
        presented = vk.vkQueuePresentKHR(gpu.queue, vk.VkPresentInfoKHR(
            pWaitSemaphores=[swapchain.render_finished[index]],
            pSwapchains=[swapchain.handle], pImageIndices=[index]))
    except vk.VkErrorOutOfDateKHR:
        return value, True
    return value, presented == vk.VK_SUBOPTIMAL_KHR or result == vk.VK_SUBOPTIMAL_KHR


'''==The loop==

The window's size is in screen units, and the swapchain's in pixels; GLFW's
framebuffer size is the one to compare. A resize is noticed in two ways: the
framebuffer size differs from the swapchain's, or the display reports the
swapchain out of date or suboptimal. Either way the queue is idle, the old
swapchain is replaced and the loop goes on. A minimised window has a framebuffer
of 0 by 0 pixels, which no swapchain can have, so the loop waits for an event.
'''


def run(gpu, window, vsync, frame_limit):
    started = time.monotonic()
    with contextlib.ExitStack() as stack:
        vertices = Buffer(gpu, stack, TRIANGLE.nbytes, vk.VK_BUFFER_USAGE_VERTEX_BUFFER_BIT,
                          vk.VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | vk.VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)
        vertices.view[:TRIANGLE.nbytes] = TRIANGLE.tobytes()
        swapchain = Swapchain(gpu, window, vsync)
        stack.callback(lambda: swapchain.destroy())
        pipeline, layout = create_pipeline(gpu, stack, swapchain.format.format)
        timeline = vk.vkCreateSemaphore(gpu.device, vk.VkSemaphoreCreateInfo(
            pNext=vk.VkSemaphoreTypeCreateInfo(semaphoreType=vk.VK_SEMAPHORE_TYPE_TIMELINE, initialValue=0)))
        stack.callback(vk.vkDestroySemaphore, gpu.device, timeline)
        frames = [Frame(gpu, stack) for _ in range(FRAMES_IN_FLIGHT)]
        stack.callback(vk.vkDeviceWaitIdle, gpu.device)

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
