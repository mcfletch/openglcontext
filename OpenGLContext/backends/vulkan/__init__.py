"""Vulkan 1.3: the backend object of ``api='vulkan'``.

A Vulkan context owns a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`,
which its window system makes, and no GL-family context.  Its frames are drawn
by ray tracing (:mod:`OpenGLContext.passes.vulkanraytracepass`), through
``OpenGL.vk``, which PyOpenGL ships.
"""
from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from OpenGLContext.render.capabilities import DriverReport
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['VulkanBackend']


class VulkanBackend:
    """Vulkan through ``OpenGL.vk``."""

    api = 'vulkan'

    #: A Vulkan context draws through a device it owns, not through calls on a current context.
    drives_current_context = False

    def context_key(self) -> Any:
        """None: a Vulkan context has no GL-family context to name."""
        return None

    def bind_context(self, handle: Hashable) -> None:
        """Nothing: a Vulkan context has no handle to bind."""

    def release_current_context(self) -> bool:
        """False: a Vulkan context is never current on a thread."""
        return False

    def forget_context(self, handle: Hashable) -> None:
        """Nothing: a Vulkan context's device is closed by its window system."""

    def create_device(self) -> Any:
        """A device with no window, for the conformance suite and a program that draws with the device alone."""
        from OpenGLContext.backends.vulkan.device import VulkanDevice

        return VulkanDevice.create()

    def drawing_pass(self, context: Any, create: bool = True) -> Any:
        """The :class:`~OpenGLContext.passes.vulkanraytracepass.VulkanRayTracePass` that draws ``context``."""
        existing = getattr(context, '_vulkanPass', None)
        if existing is None and create:
            from OpenGLContext.passes.vulkanraytracepass import VulkanRayTracePass

            existing = context._vulkanPass = VulkanRayTracePass(context)
        return existing

    def gpu_skeleton(self, mode: Any, parents: Any, joints_per_figure: int) -> Any:
        """None: crowds are posed on the CPU."""
        return None

    def read_driver(self) -> DriverReport:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: Vulkan reports no GL driver strings."""
        raise DeviceUnavailable('a Vulkan context has no GL-family driver report; ask its device')

    def draws(self, encoder: Any) -> Any:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: the scenegraph's raster draws are not made on Vulkan."""
        raise DeviceUnavailable('a Vulkan context draws by ray tracing; it has no raster draw verbs')
