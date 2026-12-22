"""Vulkan, offscreen: a device and render targets, and no GL context.

``api='vulkan'`` contexts open here.  The window system makes a
:class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` and the colour and
depth targets of the definition's size; :meth:`VulkanWindowSystem.readFrame`
reads the colour target back, top row first.  The device follows
``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``LIBGL_ALWAYS_SOFTWARE``; see
:func:`OpenGLContext.backends.vulkan.device.choose_adapter`.
"""
from __future__ import annotations

from typing import Any

from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.render.device import TextureUsage
from OpenGLContext.windowsystem.devicewindow import DeviceTargets, OffscreenDeviceWindowSystem

__all__ = ['VulkanWindowSystem']


class VulkanWindowSystem(OffscreenDeviceWindowSystem):
    """A Vulkan device and a pair of render targets, with no window."""

    name = 'vulkan'
    apis = frozenset(['vulkan'])
    title = 'Vulkan'
    #: A ray traced frame is written into the colour target as a storage image.
    colorUsage = DeviceTargets.colorUsage | TextureUsage.STORAGE
    device: Any = None

    def makeDevice(self, adapterChoice: str) -> None:
        self.adapterChoice = adapterChoice
        self.device = VulkanDevice.create(prefer=adapterChoice)
