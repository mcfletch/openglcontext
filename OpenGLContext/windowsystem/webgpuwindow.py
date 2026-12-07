"""WebGPU in a GLFW window: the frames of a ``api='webgpu'`` context presented to a window.

The window is GLFW's, made with no client API, so there is no GL context in it, and its keyboard,
pointer, wheel, focus, resize and close callbacks are those of :class:`~OpenGLContext.windowsystem.glfw.GLFWWindowSystem`
unchanged.  What it draws into is the colour and depth target of :class:`~OpenGLContext.windowsystem.webgpu.WebGPUTargets`, at
the size of the window's framebuffer; the swap copies the colour target into the window's surface
(:class:`~OpenGLContext.windowsystem.webgpupresent.Presenter`) and presents it.  The device is chosen
as for the offscreen window system (``OPENGLCONTEXT_WEBGPU_ADAPTER``), and the adapter must be able to
present to the window: where it cannot, ``open`` raises ``DeviceUnavailable`` naming the adapters that can,
because wgpu aborts the process when a surface is configured for one that cannot.

A definition asks for it with ``Context(api='webgpu', windowsystem='glfw')``.  The surface and the
presenter are made on the window system's first :meth:`open`, so a program with no display cannot open
one; the presenter's decisions and the window system's own are tested without a window
(``tests/unit/test_webgpu_present.py``).
"""
from __future__ import annotations

try:
    import glfw
except ImportError:
    raise ImportError(
        "The glfw package is required for the WebGPU window system. "
        "Install with: pip install glfw") from None

import logging
from collections.abc import Hashable
from typing import Any, ClassVar, Optional

from OpenGLContext import renderoptions
from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
from OpenGLContext.renderapi.webgpu.surface import WgpuSurface, canvas_context, release_canvas
from OpenGLContext.windowsystem import pixelsize, webgpupresent
from OpenGLContext.windowsystem.base import SharedContext, wantsVSync
from OpenGLContext.windowsystem.glfw import GLFWWindowSystem
from OpenGLContext.windowsystem.webgpu import COLOR_FORMAT, WebGPUTargets

log = logging.getLogger(__name__)

__all__ = ['WebGPUGLFWWindowSystem', 'window_hints']


def window_hints() -> list[tuple[int, int]]:
    """The ``(hint, value)`` pairs of a window with no GL context: no client API, resizable, and hidden where asked for.

    ``OPENGLCONTEXT_HIDDEN`` makes the window undecorated and never mapped, as it does for a GL window.
    """
    hints = [(glfw.CLIENT_API, glfw.NO_API), (glfw.RESIZABLE, glfw.TRUE)]
    if renderoptions.hidden_window():
        hints += [(glfw.VISIBLE, glfw.FALSE), (glfw.DECORATED, glfw.FALSE)]
    return hints


class WebGPUGLFWWindowSystem(WebGPUTargets, GLFWWindowSystem):
    """A GLFW window that WebGPU frames are presented into."""

    name = 'webgpu-glfw'
    apis = frozenset(['webgpu'])
    offscreen = False
    drawsWithGL: ClassVar[bool] = False

    #: Makes the canvas context of a window from its ``present_info``; a test gives it one that answers None, which asks no adapter check.
    canvasFactory: ClassVar[Any] = staticmethod(canvas_context)
    #: Makes the surface of a window on a device, from ``(device, present_info, canvas)``; a test gives it one made of an offscreen texture.
    surfaceFactory: ClassVar[Any] = WgpuSurface
    presenter: Optional[webgpupresent.Presenter] = None

    # -- lifetime ----------------------------------------------------------

    def open(self, definition: Any, parent: Any = None) -> bool:
        if not glfw.init():
            raise RuntimeError('Failed to initialize GLFW')
        self.definition = definition
        width, height = [max(1, int(value)) for value in definition.size]
        self.windowedGeometry = (None, None, width, height)
        monitor = None
        if renderoptions.fullscreen_window(definition) and not renderoptions.hidden_window():
            monitor = glfw.get_primary_monitor() or None
            if monitor is not None:
                width, height = self.fillMonitor(monitor)
        if monitor is None and definition.sizeInPixels:
            width, height = pixelsize.toolkit_size((width, height), pixelsize.monitor_scale(glfw))
        glfw.default_window_hints()
        for hint, value in window_hints():
            glfw.window_hint(hint, value)
        title = definition.title or self.context.getApplicationName()
        window = glfw.create_window(width, height, title, monitor, None)
        if not window:
            glfw.terminate()
            raise RuntimeError('Failed to create a GLFW window')
        self.window = window
        if monitor is None and definition.sizeInPixels:
            pixelsize.fit(glfw, window, [max(1, int(value)) for value in definition.size])
        try:
            self.canvas = self.canvasFactory(webgpupresent.present_info(glfw, window))
            self.makeDevice(definition.webgpuAdapter)
            self.makeTargets(*self.drawableSize())
            self.bindDevice()
        except BaseException:
            self.abandon()
            raise
        return True

    def bindDevice(self) -> None:
        """The surface of the window on the device, a presenter for it, and the surface configured at the size of the targets."""
        assert self.device is not None
        surface = self.surfaceFactory(self.device, webgpupresent.present_info(glfw, self.window), self.canvas)
        self.presenter = webgpupresent.Presenter(self.device, surface, COLOR_FORMAT, wantsVSync(self.definition))
        self.presenter.configure(self.size)
        self.followSurface()

    def followSurface(self) -> None:
        """Draw at the extent the surface was granted where that is not the size asked for.

        A platform that fixes a window's extent gives a swapchain of it, and a frame of another size would be copied into
        it texel for texel, which shows its top left corner.
        """
        presenter = self.presenter
        if presenter is not None and min(presenter.size) > 0 and presenter.size != self.size:
            self.makeTargets(*presenter.size)

    def replaceDevice(self) -> Optional[WebGPUDevice]:
        """A new device on an adapter that can present to the window's canvas, with a surface made again for it."""
        presenter, self.presenter = self.presenter, None
        if presenter is not None:
            presenter.close()
        return super().replaceDevice()

    def release(self) -> None:
        """Let the surface, the device and the window go; there is no GL context to tell the caches about."""
        self.abandon()

    def abandon(self) -> None:
        """Give back the presenter, the device and the window, wherever construction or use had got to."""
        presenter, self.presenter = self.presenter, None
        if presenter is not None:
            presenter.close()
        self.closeDevice()
        canvas, self.canvas = self.canvas, None
        if canvas is not None:
            release_canvas(canvas)
        super().abandon()

    def sharedContext(self) -> Optional[SharedContext]:
        """None: there is no GL context to share."""
        return None

    # -- current and presenting --------------------------------------------

    def makeCurrent(self) -> Optional[Hashable]:
        """Nothing to bind: there is no GL context, and so no handle to give."""
        return None

    def swap(self) -> None:
        """Present the frame just drawn."""
        presenter, color = self.presenter, self.color
        if presenter is not None and color is not None:
            presenter.present(color)

    def isOpen(self) -> bool:
        return self.window is not None and self.device is not None

    def applyVSync(self, definition: Any) -> bool:
        """Wait for the refresh or not, as ``definition`` says; True where the present mode changed."""
        presenter = self.presenter
        return presenter.set_vsync(wantsVSync(definition)) if presenter is not None else False

    # -- the window itself ---------------------------------------------------

    def resize(self, width: int, height: int) -> tuple[int, int]:
        """Draw at the window's new framebuffer size: new targets, and the surface configured again.

        A size with a side of 0, which a minimised window reports, draws nothing and keeps the targets.
        """
        presenter = self.presenter
        if width < 1 or height < 1:
            if presenter is not None:
                presenter.resize((0, 0))
            return self.size
        if (width, height) != self.size:
            self.makeTargets(int(width), int(height))
        if presenter is not None:
            presenter.resize(self.size)
            self.followSurface()
        return self.size

    def onFramebufferSize(self, window: Any, width: int, height: int) -> None:
        """A minimised window has no size to draw at; the context hears of the others."""
        if width < 1 or height < 1:
            self.resize(width, height)
            return
        super().onFramebufferSize(window, width, height)

    def drawableSize(self) -> tuple[int, int]:
        """The extent the window is drawn at: the surface's, which is the window's framebuffer in pixels as GLFW counts it unless
        the platform fixed another; the targets' size where the window is gone."""
        if not self.window:
            return self.size
        presenter = self.presenter
        if presenter is not None and min(presenter.size) > 0:
            return presenter.size
        return super().drawableSize()

