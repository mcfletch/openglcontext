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
from typing import TYPE_CHECKING, Any, ClassVar, Optional

import numpy as np

from OpenGLContext.render.device import Texture, TextureFormat, TextureUsage
from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
from OpenGLContext.renderapi.webgpu.presentable import NotPresentable
from OpenGLContext.windowsystem.base import WindowSystem

log = logging.getLogger(__name__)

__all__ = ['COLOR_FORMAT', 'DEPTH_FORMAT', 'WebGPUTargets', 'WebGPUWindowSystem']

#: The formats of the targets every frame is drawn into.  The colour target is
#: not sRGB: the shaders write display-referred values, as the GL passes do.
COLOR_FORMAT = TextureFormat.RGBA8_UNORM
DEPTH_FORMAT = TextureFormat.DEPTH24


class WebGPUTargets:
    """A device and a colour and a depth target the frames are drawn into, with the colour target readable.

    What the offscreen window system and the one that presents into a window share: both draw each frame
    into :attr:`color` and :attr:`depth`, and a capture reads :attr:`color` back.
    """

    device: Optional[WebGPUDevice] = None
    color: Optional[Texture] = None
    depth: Optional[Texture] = None
    size: tuple[int, int] = (0, 0)
    window: Any = None
    #: The adapter choice the device was made with, which a device made after a loss is made with too.
    adapterChoice: str = ''
    #: The canvas context of the window the frames are presented to, which the device's adapter must be able to present to; None with no window.
    canvas: Any = None

    if TYPE_CHECKING:
        def abandon(self) -> None:
            """Give back everything the window system holds; the window systems that use these targets define it."""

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

    def liveDevice(self) -> Optional[WebGPUDevice]:
        """The device frames are drawn on: the open one, or the one made in place of it where the driver took it away.

        None where there is no device, or where none could be made after a loss, which leaves the window system closed.
        """
        device = self.device
        if device is None or device.lost is None:
            return device
        return self.replaceDevice()

    def replaceDevice(self) -> Optional[WebGPUDevice]:
        """Make a new device and new targets of the same size in place of a lost device; None, and the window system closed, where that fails.

        The pass finds a device other than the one its resources were made on and starts them again.
        """
        lost, size = self.device, self.size
        self.color = self.depth = None
        self.device = None
        if lost is not None:
            log.warning('making a new WebGPU device after %s was lost: %s', lost.description, lost.lost)
            lost.close()
        try:
            self.makeDevice(self.adapterChoice)
            self.makeTargets(*size)
            self.bindDevice()
        except Exception:  # noqa: BLE001 whatever stops the new device leaves no way to draw, and the loop ends as it does for a closed window
            log.exception('no WebGPU device could be made after the loss; the window system is closed')
            self.abandon()
            return None
        return self.device

    def bindDevice(self) -> None:
        """What a window system holds beside the device and the targets, made again for a new device."""

    def makeTargets(self, width: int, height: int) -> None:
        """The colour and depth targets for a frame this size."""
        device = self.device
        assert device is not None, 'the targets are made on an open device'
        self.color = device.create_texture(
            width, height, COLOR_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
        self.depth = device.create_texture(
            width, height, DEPTH_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED)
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
    apis = frozenset(['webgpu'])
    offscreen = True
    pollsEvents = False
    drawsWithGL: ClassVar[bool] = False

    def open(self, definition: Any, parent: Any = None) -> bool:
        width, height = [max(1, int(value)) for value in definition.size]
        self.makeDevice(definition.webgpuAdapter)
        try:
            self.makeTargets(width, height)
            self.bindDevice()
        except BaseException:
            self.abandon()
            raise
        return True

    def bindDevice(self) -> None:
        self.window = self.color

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
