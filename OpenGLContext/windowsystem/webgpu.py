"""WebGPU: a wgpu device and offscreen targets, and no GL context.

``api='webgpu'`` contexts open here.  The window system makes the device
(:class:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice`), a colour target
and a depth target of the definition's size, and draws the frames the main loop
asks for into them.  There is no window and no swap: :meth:`readFrame` reads
the colour target back, top row first, which is what a capture or a test
compares.  The adapter follows ``OPENGLCONTEXT_WEBGPU_ADAPTER``, the definition's
``webgpuAdapter`` and ``LIBGL_ALWAYS_SOFTWARE``; see :func:`OpenGLContext.renderapi.webgpu.device.choose_adapter`.
"""
from __future__ import annotations

from typing import Any, Optional, cast

from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
from OpenGLContext.renderapi.webgpu.presentable import NotPresentable
from OpenGLContext.windowsystem.devicewindow import (
    COLOR_FORMAT, DEPTH_FORMAT, DeviceTargets, OffscreenDeviceWindowSystem,
)

__all__ = ['COLOR_FORMAT', 'DEPTH_FORMAT', 'WebGPUTargets', 'WebGPUWindowSystem']


class WebGPUTargets(DeviceTargets):
    """:class:`~OpenGLContext.windowsystem.devicewindow.DeviceTargets` on a wgpu device."""

    title = 'WebGPU'
    device: Any = None

    def replaceDevice(self) -> Optional[WebGPUDevice]:
        return cast('Optional[WebGPUDevice]', super().replaceDevice())

    def liveDevice(self) -> Optional[WebGPUDevice]:
        return cast('Optional[WebGPUDevice]', super().liveDevice())
    #: The canvas context of the window the frames are presented to, which the device's adapter must be able to present to; None with no window.
    canvas: Any = None

    def makeDevice(self, adapterChoice: str) -> None:
        """Make the device on the adapter ``adapterChoice`` names, which the definition's ``webgpuAdapter`` gives.

        Where there is a window's :attr:`canvas`, the adapter must be able to present to it, or this raises
        :class:`~OpenGLContext.renderapi.webgpu.presentable.NotPresentable` naming the adapter, the window system and the adapters that can.
        """
        self.adapterChoice = adapterChoice
        try:
            self.device = WebGPUDevice.create(prefer=adapterChoice, canvas=self.canvas)
        except NotPresentable as err:
            err.window = getattr(self, 'name', err.window)
            raise


class WebGPUWindowSystem(WebGPUTargets, OffscreenDeviceWindowSystem):
    """A wgpu device and a pair of render targets, with no window."""

    name = 'webgpu'
    apis = frozenset(['webgpu'])

    def adapterNamed(self, definition: Any) -> str:
        return str(definition.webgpuAdapter)
