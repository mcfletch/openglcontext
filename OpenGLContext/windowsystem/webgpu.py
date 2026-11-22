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

import logging
from collections.abc import Hashable
from typing import Any, ClassVar, Optional

import numpy as np

from OpenGLContext.renderapi import rhi
from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
from OpenGLContext.windowsystem.base import WindowSystem

log = logging.getLogger(__name__)

__all__ = ['COLOR_FORMAT', 'DEPTH_FORMAT', 'WebGPUTargets', 'WebGPUWindowSystem']

#: The formats of the targets every frame is drawn into.  The colour target is
#: not sRGB: the shaders write display-referred values, as the GL passes do.
COLOR_FORMAT = 'rgba8unorm'
DEPTH_FORMAT = 'depth24plus'


class WebGPUTargets:
    """A device and a colour and a depth target the frames are drawn into, with the colour target readable.

    What the offscreen window system and the one that presents into a window share: both draw each frame
    into :attr:`color` and :attr:`depth`, and a capture reads :attr:`color` back.
    """

    device: Optional[WebGPUDevice] = None
    color: Optional[rhi.Texture] = None
    depth: Optional[rhi.Texture] = None
    size: tuple[int, int] = (0, 0)
    window: Any = None

    def makeTargets(self, width: int, height: int) -> None:
        """The colour and depth targets for a frame this size."""
        device = self.device
        assert device is not None, 'the targets are made on an open device'
        self.color = device.create_texture(
            width, height, COLOR_FORMAT, rhi.TextureUsage.RENDER | rhi.TextureUsage.SAMPLED | rhi.TextureUsage.COPY_SRC)
        self.depth = device.create_texture(
            width, height, DEPTH_FORMAT, rhi.TextureUsage.RENDER | rhi.TextureUsage.SAMPLED)
        self.size = (width, height)

    def readFrame(self) -> np.ndarray:
        """The colour target as ``(height, width, 3)`` uint8, top row first."""
        device, color = self.device, self.color
        assert device is not None and color is not None, 'a frame is read from an open window system'
        return np.ascontiguousarray(device.read_texture(color)[..., :3])

    def closeDevice(self) -> None:
        """Give back the device and drop the targets, wherever construction or use had got to."""
        device, self.device = self.device, None
        self.color = self.depth = None
        if device is not None:
            device.close()


class WebGPUWindowSystem(WebGPUTargets, WindowSystem):
    """A device and a pair of render targets, with the frame read back on request."""

    name = 'webgpu'
    offscreen = True
    pollsEvents = False
    drawsWithGL: ClassVar[bool] = False

    def open(self, definition: Any, parent: Any = None) -> bool:
        width, height = [max(1, int(value)) for value in definition.size]
        self.device = WebGPUDevice.create(prefer=definition.webgpuAdapter)
        try:
            self.makeTargets(width, height)
        except BaseException:
            self.abandon()
            raise
        self.window = self.color
        return True

    def makeCurrent(self) -> Optional[Hashable]:
        """Nothing to bind: there is no GL context, and so no handle to give."""
        return None

    def swap(self) -> None:
        """Nothing to present to; the frame is read back by :meth:`readFrame`."""

    def drawableSize(self) -> tuple[int, int]:
        return self.size

    def resize(self, width: int, height: int) -> tuple[int, int]:
        """Draw at a new size: new targets on the same device."""
        if width <= 0 or height <= 0:
            raise ValueError('cannot render at %dx%d' % (width, height))
        if (width, height) != self.size:
            self.makeTargets(int(width), int(height))
            self.window = self.color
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
            # The thread that drew is no longer one that draws with WebGPU.
            activation = getattr(context, 'activation', None)
            if activation is not None:
                activation.close()

    def release(self) -> None:
        """Close the device and drop the targets; safe to call twice."""
        self.abandon()

    def abandon(self) -> None:
        """Give back the device, wherever construction or use had got to."""
        self.window = None
        self.closeDevice()
