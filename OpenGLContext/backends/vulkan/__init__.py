"""Vulkan 1.3: the backend object of ``api='vulkan'``.

A Vulkan context owns a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice`,
which its window system makes through ``OpenGL.vk``, and no GL-family context.
Its frames are drawn by the raster pass of the device interface
(:class:`~OpenGLContext.passes.device.devicepass.DevicePass`), from SPIR-V.
"""
from __future__ import annotations

from collections.abc import Hashable
from typing import Any, Optional

from OpenGLContext import renderoptions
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

    def end_queries(self) -> None:
        """Nothing: a Vulkan context's queries belong to its device."""

    def forget_context(self, handle: Hashable) -> None:
        """Nothing: a Vulkan context's device is closed by its window system."""

    def unfit_as_default(self) -> Optional[str]:
        """Why Vulkan is not to draw a context that asked for no API, or None.

        It is not where there is no loader or no Vulkan 1.3 device, where the
        only devices are CPU rasterisers, and where ``LIBGL_ALWAYS_SOFTWARE``
        asks desktop GL for its rasteriser.  Desktop GL is then on the GPU where
        there is one, and is the faster rasteriser where there is none.
        ``OPENGLCONTEXT_VULKAN_ADAPTER`` names a Vulkan device, the rasteriser
        among them (``software``), and is taken as the choice of Vulkan.
        """
        from OpenGLContext.backends.vulkan import adapters

        if renderoptions.env_text(adapters.ADAPTER_VARIABLE).strip():
            return None
        if renderoptions.env_flag('LIBGL_ALWAYS_SOFTWARE', False):
            return 'LIBGL_ALWAYS_SOFTWARE asks for a CPU rasteriser'
        try:
            found = adapters.available_adapters()
        except DeviceUnavailable as error:
            return str(error)
        if all(software for _name, software in found):
            return 'the only Vulkan devices are CPU rasterisers (%s)' % ', '.join(name for name, _ in found)
        return None

    def create_device(self) -> Any:
        """A device with no window, for the conformance suite and a program that draws with the device alone."""
        from OpenGLContext.backends.vulkan.device import VulkanDevice

        return VulkanDevice.create()

    def drawing_pass(self, context: Any, create: bool = True) -> Any:
        """The pass that draws ``context``, kept on the context and made at the first ask unless ``create`` is False."""
        if create:
            from OpenGLContext.passes.renderpass import device_pass

            return device_pass(context)
        return getattr(context, '_devicePass', None)

    def gpu_skeleton(self, mode: Any, parents: Any, joints_per_figure: int) -> Any:
        """``(skeleton, palette)`` of compute passes for the context ``mode`` is or belongs to; None where it could not be built."""
        from OpenGLContext.character.deviceskeleton import DeviceSkeleton

        return DeviceSkeleton.for_context(mode, parents, joints_per_figure)

    def read_driver(self) -> DriverReport:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: Vulkan reports no GL driver strings."""
        raise DeviceUnavailable('a Vulkan context has no GL-family driver report; ask its device')

    def draws(self, encoder: Any) -> Any:
        """The draw verbs and meshes, recording into ``encoder``, a render pass; see :mod:`OpenGLContext.backends.common.passdraws`."""
        from OpenGLContext.backends.common.passdraws import PassDraws

        return PassDraws(encoder)
