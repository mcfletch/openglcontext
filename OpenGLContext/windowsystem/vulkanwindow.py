"""Vulkan in a GLFW window: the frames of an ``api='vulkan'`` context presented to a window's swapchain.

The window, its callbacks, resizing and presentation are those of
:class:`~OpenGLContext.windowsystem.webgpuwindow.WebGPUGLFWWindowSystem`, over a
:class:`~OpenGLContext.backends.vulkan.surface.VulkanSurface` and a device made
for one.  A definition asks for it with ``Context(api='vulkan',
windowsystem='glfw')``.  GLFW windows on Windows, X11 and Wayland are
presented to; the colour target keeps being readable
(``windowsystem.readFrame()``).

See ``docs/vulkan.rst``.
"""
from __future__ import annotations

from typing import Any, ClassVar

from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.backends.vulkan.surface import VulkanSurface
from OpenGLContext.windowsystem.vulkan import VulkanWindowSystem
from OpenGLContext.windowsystem.webgpuwindow import WebGPUGLFWWindowSystem

__all__ = ['VulkanGLFWWindowSystem']


def _surface(device: VulkanDevice, info: dict[str, Any], canvas: Any) -> VulkanSurface:
    return VulkanSurface(device, info)


class VulkanGLFWWindowSystem(WebGPUGLFWWindowSystem):
    """A GLFW window that Vulkan frames are presented into."""

    name = 'vulkan-glfw'
    apis = frozenset(['vulkan'])
    title = 'Vulkan'
    colorUsage = VulkanWindowSystem.colorUsage

    #: A Vulkan surface is made from the window's handles alone.
    canvasFactory: ClassVar[Any] = staticmethod(lambda info: None)
    surfaceFactory: ClassVar[Any] = staticmethod(_surface)

    def makeDevice(self, adapterChoice: str) -> None:
        # The definition's adapter field is WebGPU's; OPENGLCONTEXT_VULKAN_ADAPTER names a Vulkan device.
        self.adapterChoice = adapterChoice
        self.device = VulkanDevice.create(surface=True)
