"""Vulkan in a Tkinter window: the frames of an ``api='vulkan'`` context presented to a widget's swapchain.

The view is a plain ``tkinter.Frame``, which an application places in its own layout like the GL frame of the
``tk`` window system::

    view = Context(api='vulkan', windowsystem='tk', parent=someFrame)
    view.window.pack(fill='both', expand=True)

Given no parent the view opens in a toplevel of its own.  Its keyboard, pointer, wheel and focus events and its
loop are those of :class:`~OpenGLContext.windowsystem.tk.TkWindowSystem`.  What is drawn goes into the colour and
depth targets of a Vulkan device, and the swap copies the colour target into a swapchain on the widget
(:class:`~OpenGLContext.windowsystem.presented.PresentedTargets`).  ``windowsystem.readFrame()`` reads the colour
target back.

The surface is made from the widget's native window, which Tk makes when the widget is mapped.  The handles are
PyOpenGL's ``OpenGL.Tk.vulkan.NativeWindow``: the X window under X11, with an X connection of its own, and the
``HWND`` under Windows.  Tk on Wayland runs through XWayland, so its windows are X windows.  macOS has no Vulkan
surface here.
"""
from __future__ import annotations

import logging
import time
import tkinter
from typing import TYPE_CHECKING, Any, ClassVar, Optional

from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.backends.vulkan.surface import VulkanSurface
from OpenGLContext.backends.windowing.tkvulkan import NativeWindow
from OpenGLContext.windowsystem.presented import PresentedTargets
from OpenGLContext.windowsystem.tk import TkWindowSystem
from OpenGLContext.windowsystem.vulkan import VulkanWindowSystem

if TYPE_CHECKING:
    from OpenGLContext.contextdefinition import ContextDefinition

log = logging.getLogger(__name__)

__all__ = ['VulkanTkWindowSystem']

#: How long a widget that was just placed is given to be mapped, in seconds.
MAP_TIMEOUT = 5.0


def make_surface(device: Any, info: dict[str, Any], canvas: Any) -> VulkanSurface:  # noqa: ARG001 the signature every surface factory has; only WebGPU uses a canvas
    """The swapchain surface of a window."""
    return VulkanSurface(device, info)


class VulkanTkWindowSystem(PresentedTargets, TkWindowSystem):
    """A Tk frame that Vulkan frames are presented into."""

    name = 'vulkan-tk'
    apis = frozenset(['vulkan'])
    title = 'Vulkan'
    drawsWithGL: ClassVar[bool] = False
    colorUsage = VulkanWindowSystem.colorUsage

    surfaceFactory: ClassVar[Any] = staticmethod(make_surface)

    #: The widget's native window and, under X11, the connection its surface is made through.
    native: Optional[NativeWindow] = None

    # -- lifetime ----------------------------------------------------------

    def open(self, definition: ContextDefinition, parent: Any = None) -> bool:
        self.definition = definition
        width, height = (int(value) for value in definition.size)
        if parent is None:
            self.root = parent = tkinter.Tk()
            self.root.title(definition.title or self.context.getApplicationName())
            self.root.geometry('%dx%d' % (width, height))
            self.root.protocol('WM_DELETE_WINDOW', self.context.OnQuit)
        frame = self.window = tkinter.Frame(parent, width=width, height=height, takefocus=True)  # type: ignore[assignment]  # a plain frame: nothing of the GL widget is used
        frame.pack(fill=tkinter.BOTH, expand=tkinter.YES)
        frame.focus_set()
        try:
            self.waitForMap(frame)
            self.native = NativeWindow(frame)
            self.makeDevice('')
            self.makeTargets(*self.windowSize())
            self.bindDevice()
        except BaseException:
            self.abandon()
            raise
        self.applyHidden()
        return True

    def waitForMap(self, frame: Any) -> None:
        """Run Tk's events until the widget is mapped and has a size, which is when it has a native window to draw on."""
        deadline = time.monotonic() + MAP_TIMEOUT
        while time.monotonic() < deadline:
            frame.update()
            if frame.winfo_ismapped() and min(frame.winfo_width(), frame.winfo_height()) > 1:
                return
            time.sleep(0.01)
        raise RuntimeError('the window system did not map the Tk widget within %.0f seconds' % MAP_TIMEOUT)

    def makeDevice(self, adapterChoice: str) -> None:
        # OPENGLCONTEXT_VULKAN_ADAPTER names the device; the definition's adapter field is WebGPU's.
        self.adapterChoice = adapterChoice
        self.device = VulkanDevice.create(surface=True)

    def presentInfo(self) -> dict[str, Any]:
        native = self.native
        assert native is not None, 'the window has been released'
        info: dict[str, Any] = {'platform': {'x11': 'x11', 'win32': 'windows'}[native.platform], 'window': native.window}
        if native.display:
            info['display'] = native.display
        return info

    def windowSize(self) -> tuple[int, int]:
        """The widget's size in pixels."""
        assert self.window is not None, 'the window has been released'
        return max(int(self.window.winfo_width()), 1), max(int(self.window.winfo_height()), 1)

    def drawableSize(self) -> tuple[int, int]:
        """The extent the surface was granted where the platform fixes one, else the widget's size."""
        return self.presentedSize() or self.windowSize()

    def release(self) -> None:
        """Let the swapchain, the device and the targets go with the widget whole, then the toplevel this made."""
        self.abandon()

    def abandon(self) -> None:
        """Give back the presenter, the device, the X connection and the widgets, wherever construction or use had got to."""
        presenter, self.presenter = self.presenter, None
        if presenter is not None:
            presenter.close()
        self.closeDevice()
        native, self.native = self.native, None
        if native is not None:
            native.close()
        frame, self.window = self.window, None
        if frame is not None:
            self.stopFrameTimer(frame)
        root, self.root = self.root, None
        if root is not None:
            try:
                root.destroy()
            except tkinter.TclError:
                pass                    # the interpreter is already going

    def isOpen(self) -> bool:
        return self.window is not None and self.device is not None

    def running(self) -> bool:
        return self.window is not None and not self.finished and self.device is not None

    # -- the widget's events -----------------------------------------------

    def bindCallbacks(self) -> None:
        """Bind the input events; the widget draws nothing of its own."""
        if self.window is not None:
            self.bindInput(self.window)

    def onConfigure(self, event: Any) -> None:
        """Follow the widget's new size with the swapchain."""
        context = self.context
        if self.window is None or self.device is None or not context.initialised:
            return
        context.OnResize(*self.windowSize())
