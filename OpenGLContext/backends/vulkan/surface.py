"""A window's surface on a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`: a swapchain.

:class:`VulkanSurface` is the engine's :class:`~OpenGLContext.render.device.Surface`
over ``VK_KHR_swapchain``.  It is made from the native handles of a window, as
:func:`~OpenGLContext.windowsystem.webgpupresent.present_info` reads them
(``windows``, ``x11`` or ``wayland``), or ``{'platform': 'headless'}`` for a
surface with no window (``VK_EXT_headless_surface``).  The device is made with
``surface=True``.
"""
from __future__ import annotations

import contextlib
import ctypes
from collections.abc import Callable, Mapping
from typing import Any, Optional

from OpenGL import vk

from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.backends.vulkan.resources import VulkanSwapImage
from OpenGLContext.backends.vulkan.submission import noting_loss
from OpenGLContext.render.device import (
    DeviceUnavailable, Surface, SurfaceCapabilities, SurfaceLost, SurfaceOccluded, Texture, TextureFormat,
)

__all__ = ['VulkanSurface']

_FORMATS: dict[int, TextureFormat] = {
    vk.VK_FORMAT_B8G8R8A8_UNORM: TextureFormat.BGRA8_UNORM,
    vk.VK_FORMAT_B8G8R8A8_SRGB: TextureFormat.BGRA8_SRGB,
    vk.VK_FORMAT_R8G8B8A8_UNORM: TextureFormat.RGBA8_UNORM,
    vk.VK_FORMAT_R8G8B8A8_SRGB: TextureFormat.RGBA8_SRGB,
}
_MODES = {
    'fifo': vk.VK_PRESENT_MODE_FIFO_KHR,
    'mailbox': vk.VK_PRESENT_MODE_MAILBOX_KHR,
    'immediate': vk.VK_PRESENT_MODE_IMMEDIATE_KHR,
}
#: A surface whose size is the swapchain's to choose says this width.
_ANY_EXTENT = 0xFFFFFFFF
_TIMEOUT = 10 ** 9


def _module_handle() -> int:
    """The Windows instance handle of this process."""
    windll: Any = getattr(ctypes, 'windll')  # noqa: B009 there is none off Windows
    windll.kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    return int(windll.kernel32.GetModuleHandleW(None))


def _headless(instance: Any, info: Mapping[str, Any]) -> Any:
    return vk.vkCreateHeadlessSurfaceEXT(instance, vk.VkHeadlessSurfaceCreateInfoEXT())


def _windows(instance: Any, info: Mapping[str, Any]) -> Any:
    return vk.vkCreateWin32SurfaceKHR(
        instance, vk.VkWin32SurfaceCreateInfoKHR(hinstance=_module_handle(), hwnd=info['window']))


def _x11(instance: Any, info: Mapping[str, Any]) -> Any:
    return vk.vkCreateXlibSurfaceKHR(
        instance, vk.VkXlibSurfaceCreateInfoKHR(dpy=info['display'], window=info['window']))


def _wayland(instance: Any, info: Mapping[str, Any]) -> Any:
    return vk.vkCreateWaylandSurfaceKHR(
        instance, vk.VkWaylandSurfaceCreateInfoKHR(display=info['display'], surface=info['window']))


_MAKERS: dict[str, Callable[[Any, Mapping[str, Any]], Any]] = {
    'headless': _headless, 'windows': _windows, 'x11': _x11, 'wayland': _wayland,
}


class VulkanSurface(Surface):
    """The swapchain of one window's surface."""

    def __init__(self, device: VulkanDevice, info: Mapping[str, Any]) -> None:
        device.alive()
        platform = str(info.get('platform'))
        if not device.surface_platforms:
            raise DeviceUnavailable('%s was not made for a surface: create it with surface=True' % (device.description,))
        if platform not in _MAKERS or platform not in device.surface_platforms:
            raise DeviceUnavailable('%s makes no surface for %r; it makes them for %s'
                                    % (device.description, platform, ', '.join(sorted(device.surface_platforms))))
        self.device = device
        self.handle = _MAKERS[platform](device.instance, info)
        if not vk.vkGetPhysicalDeviceSurfaceSupportKHR(device.physical, device.family, self.handle):
            vk.vkDestroySurfaceKHR(device.instance, self.handle)
            raise DeviceUnavailable('%s cannot present to this surface' % (device.description,))
        self._chain: Any = 0
        #: The extent of the swapchain once configured: the platform's where it fixes the window's, else the size asked for.
        self.extent: Optional[tuple[int, int]] = None
        self._images: list[VulkanSwapImage] = []
        self._present_semaphores: list[Any] = []
        self._free: list[Any] = []
        self._acquired: Optional[int] = None
        self._stale = False
        #: The surface's width, height and turn as the swapchain was made.
        self._made_for = (0, 0, 0)
        self._closed = False

    def capabilities(self) -> SurfaceCapabilities:
        device = self.device
        offered = vk.vkGetPhysicalDeviceSurfaceFormatsKHR(device.physical, self.handle)
        formats = tuple(_FORMATS[each.format] for each in offered
                        if each.format in _FORMATS and each.colorSpace == vk.VK_COLOR_SPACE_SRGB_NONLINEAR_KHR)
        modes = set(vk.vkGetPhysicalDeviceSurfacePresentModesKHR(device.physical, self.handle))
        return SurfaceCapabilities(formats, tuple(name for name, mode in _MODES.items() if mode in modes))

    def configure(self, format: TextureFormat, size: tuple[int, int], present_mode: str) -> None:
        device = self.device
        device.alive()
        wanted = next(code for code, name in _FORMATS.items() if name is format)
        if present_mode not in _MODES:
            raise ValueError('a surface presents in %s, not %r' % (', '.join(_MODES), present_mode))
        with noting_loss(device):
            device.wait_idle()
            # A present waits on a semaphore the fences do not report: the queue is idle once it has consumed them.
            vk.vkQueueWaitIdle(device.queue)
            limits = vk.vkGetPhysicalDeviceSurfaceCapabilitiesKHR(device.physical, self.handle)
            extent = limits.currentExtent
            if extent.width == _ANY_EXTENT:
                width = min(max(size[0], limits.minImageExtent.width), limits.maxImageExtent.width)
                height = min(max(size[1], limits.minImageExtent.height), limits.maxImageExtent.height)
            else:
                width, height = extent.width, extent.height
            count = limits.minImageCount + 1
            if limits.maxImageCount:
                count = min(count, limits.maxImageCount)
            copies = limits.supportedUsageFlags & vk.VK_IMAGE_USAGE_TRANSFER_SRC_BIT
            old = self._chain
            self._chain = vk.vkCreateSwapchainKHR(device.handle, vk.VkSwapchainCreateInfoKHR(
                surface=self.handle, minImageCount=count, imageFormat=wanted,
                imageColorSpace=vk.VK_COLOR_SPACE_SRGB_NONLINEAR_KHR, imageExtent=vk.VkExtent2D(width, height),
                imageArrayLayers=1, imageUsage=vk.VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | copies,
                imageSharingMode=vk.VK_SHARING_MODE_EXCLUSIVE, preTransform=limits.currentTransform,
                compositeAlpha=_alpha(limits.supportedCompositeAlpha), presentMode=_MODES[present_mode],
                clipped=True, oldSwapchain=old))
            self._release_images()
            if old:
                vk.vkDestroySwapchainKHR(device.handle, old)
            self._images = [VulkanSwapImage(device, image, width, height, format, wanted)
                            for image in vk.vkGetSwapchainImagesKHR(device.handle, self._chain)]
            self._present_semaphores = [self._semaphore() for _ in self._images]
            self._acquired, self._stale = None, False
            self.extent = (width, height)
            self._made_for = _shape(limits)

    def _semaphore(self) -> Any:
        return vk.vkCreateSemaphore(self.device.handle, vk.VkSemaphoreCreateInfo())

    def acquire(self) -> Texture:
        device = self.device
        device.alive()
        if not self._chain:
            raise SurfaceLost('the surface is not configured')
        if self._stale:
            raise SurfaceLost('the surface changed since it was configured')
        ready = self._free.pop() if self._free else self._semaphore()
        try:
            with noting_loss(device):
                result, index = vk.vkAcquireNextImageKHR(device.handle, self._chain, _TIMEOUT, ready, 0)
        except vk.VkError as err:
            self._free.append(ready)
            if isinstance(err, vk.VkErrorOutOfDateKHR):
                raise SurfaceLost(str(err)) from err
            raise
        if result in (vk.VK_NOT_READY, vk.VK_TIMEOUT):
            self._free.append(ready)
            raise SurfaceOccluded('the surface had no image free')
        self._acquired = int(index)
        image = self._images[self._acquired]
        # The next submission waits for the image, and the semaphore is used again once it has run.
        device.timeline.wait_on(ready, lambda: self._free.append(ready))
        image.prepare()
        return image

    def present(self) -> None:
        device = self.device
        device.alive()
        if self._acquired is None:
            raise ValueError('a surface presents the image it was asked to acquire')
        index, self._acquired = self._acquired, None
        drawn = self._present_semaphores[index]
        device.timeline.submit([], signal=[drawn])
        try:
            with noting_loss(device):
                result = vk.vkQueuePresentKHR(device.queue, vk.VkPresentInfoKHR(
                    pWaitSemaphores=[drawn], pSwapchains=[self._chain], pImageIndices=[index]))
        except vk.VkErrorOutOfDateKHR:
            self._stale = True
            return
        self._stale = result == vk.VK_SUBOPTIMAL_KHR and self._changed()

    def _changed(self) -> bool:
        """Whether the surface's size or turn differs from what the swapchain was made for.

        A platform may report a swapchain suboptimal for as long as it presents, and one made again for the same surface
        would be reported so again.
        """
        device = self.device
        return _shape(vk.vkGetPhysicalDeviceSurfaceCapabilitiesKHR(device.physical, self.handle)) != self._made_for

    def _release_images(self) -> None:
        """Destroy the views and semaphores of the swapchain's images; the device is idle."""
        for image in self._images:
            image.release()
        for semaphore in self._present_semaphores:
            vk.vkDestroySemaphore(self.device.handle, semaphore)
        self._images, self._present_semaphores = [], []

    def close(self) -> None:
        """Wait for the device and destroy the swapchain and the surface; calling it again does nothing.

        A device noted lost may only be slow (:meth:`~OpenGLContext.backends.vulkan.submission.Timeline.settle`).  Where a
        submission is still running after that wait, nothing is destroyed here, and the device destroys the swapchain and the
        surface if its own wait at :meth:`~OpenGLContext.backends.vulkan.device.VulkanDevice.close` succeeds.
        """
        if self._closed:
            return
        self._closed = True
        device = self.device
        try:
            if device.lost is None:
                device.wait_idle()
                with noting_loss(device):
                    vk.vkQueueWaitIdle(device.queue)
        except vk.VkError:
            if device.lost is None:
                raise
        if device.lost is not None and not device.timeline.settle():
            device.after_settling(self._destroy)
            return
        self._destroy()

    def _destroy(self) -> None:
        """Destroy what the surface made; no submission is running."""
        device = self.device
        if device.lost is not None:
            # A present waits on a semaphore the fences do not report.
            with contextlib.suppress(vk.VkErrorDeviceLost):
                vk.vkQueueWaitIdle(device.queue)
        self._release_images()
        for semaphore in self._free:
            vk.vkDestroySemaphore(device.handle, semaphore)
        self._free = []
        if self._chain:
            vk.vkDestroySwapchainKHR(device.handle, self._chain)
            self._chain = 0
        vk.vkDestroySurfaceKHR(device.instance, self.handle)


def _shape(limits: Any) -> tuple[int, int, int]:
    """The width, height and turn a surface's capabilities report."""
    return int(limits.currentExtent.width), int(limits.currentExtent.height), int(limits.currentTransform)


def _alpha(supported: int) -> int:
    """The composite alpha of a window drawn opaque, of those ``supported``."""
    for each in (vk.VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR, vk.VK_COMPOSITE_ALPHA_INHERIT_BIT_KHR,
                 vk.VK_COMPOSITE_ALPHA_PRE_MULTIPLIED_BIT_KHR, vk.VK_COMPOSITE_ALPHA_POST_MULTIPLIED_BIT_KHR):
        if supported & each:
            return int(each)
    return int(vk.VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR)
