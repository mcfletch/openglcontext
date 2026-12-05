"""Vulkan, offscreen: a device and a colour target, and no GL context.

``api='vulkan'`` contexts open here.  The window system makes a
:class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` and a colour target
of the definition's size, which the frames are ray traced into;
:meth:`VulkanWindowSystem.readFrame` reads it back, top row first.  The device
follows ``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``LIBGL_ALWAYS_SOFTWARE``; see
:func:`OpenGLContext.backends.vulkan.device.choose_adapter`.
"""
from __future__ import annotations

from collections.abc import Hashable
from typing import Any, ClassVar, Optional

import numpy as np

from OpenGLContext.backends.vulkan.device import VulkanDevice, VulkanTexture
from OpenGLContext.render.device import TextureFormat, TextureUsage
from OpenGLContext.windowsystem.base import WindowSystem

__all__ = ['COLOR_FORMAT', 'VulkanWindowSystem']

#: The format of the target a frame is traced into, written in sRGB by the shaders.
COLOR_FORMAT = TextureFormat.RGBA8_UNORM


class VulkanWindowSystem(WindowSystem):
    """A Vulkan device and a render target, with the frame read back on request."""

    name = 'vulkan'
    apis = frozenset(['vulkan'])
    offscreen = True
    pollsEvents = False
    drawsWithGL: ClassVar[bool] = False

    device: Optional[VulkanDevice] = None
    color: Optional[VulkanTexture] = None
    size: tuple[int, int] = (0, 0)
    window: Any = None

    def open(self, definition: Any, parent: Any = None) -> bool:
        width, height = [max(1, int(value)) for value in definition.size]
        self.device = VulkanDevice.create()
        try:
            self.makeTargets(width, height)
        except BaseException:
            self.abandon()
            raise
        return True

    def makeTargets(self, width: int, height: int) -> None:
        """The colour target for a frame this size."""
        device = self.device
        assert device is not None, 'the target is made on an open device'
        self.color = device.create_texture(
            width, height, COLOR_FORMAT,
            TextureUsage.STORAGE | TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
        self.window = self.color
        self.size = (width, height)

    def liveDevice(self) -> Optional[VulkanDevice]:
        """The device frames are drawn on, or None where there is none or the driver took it away."""
        device = self.device
        return None if device is None or device.lost is not None else device

    def readFrame(self) -> np.ndarray:
        """The colour target as ``(height, width, 3)`` uint8, top row first."""
        device, color = self.device, self.color
        assert device is not None and color is not None, 'a frame is read from an open window system'
        return np.ascontiguousarray(device.read_texture(color)[..., :3])

    def makeCurrent(self) -> Optional[Hashable]:
        """Nothing to bind: there is no GL context, and so no handle to give."""
        return None

    def swap(self) -> None:
        """Nothing to present to; the frame is read back by :meth:`readFrame`."""

    def drawableSize(self) -> tuple[int, int]:
        return self.size

    def resize(self, width: int, height: int) -> tuple[int, int]:
        """Draw at a new size: a new target on the same device."""
        if width <= 0 or height <= 0:
            raise ValueError('cannot render at %dx%d' % (width, height))
        if (width, height) != self.size:
            self.makeTargets(int(width), int(height))
        return self.size

    def isOpen(self) -> bool:
        return self.device is not None

    def running(self) -> bool:
        return self.device is not None and not self.finished

    def mainLoop(self) -> Any:
        """Draw the context's requested frames, then let the device go."""
        context = self.context
        try:
            self.drawRequestedFrames()
        finally:
            context.closeJournals('mainloop-ended')
            self.release()
            activation = getattr(context, 'activation', None)
            if activation is not None:
                activation.close()

    def release(self) -> None:
        """Close the device and drop the target; safe to call twice."""
        self.abandon()

    def abandon(self) -> None:
        """Give back the device, wherever construction or use had got to."""
        device, self.device = self.device, None
        self.color = self.window = None
        if device is not None:
            device.close()
