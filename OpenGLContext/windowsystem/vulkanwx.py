"""Vulkan in a wxPython window: the frames of an ``api='vulkan'`` context presented to a window's swapchain.

The view is a plain :class:`wx.Window`, which an application places in its own layout like the GL canvas of the
``wx`` window system::

    view = Context(api='vulkan', windowsystem='wx', parent=panel)
    sizer.Add(view.window, 1, wx.EXPAND)

Given no parent the view opens in a frame of its own.  Its keyboard, pointer, wheel, focus and idle events are those
of :class:`~OpenGLContext.windowsystem.wx.WxWindowSystem`.  What is drawn goes into the colour and depth targets of a
Vulkan device, and the swap copies the colour target into a swapchain on the window
(:class:`~OpenGLContext.windowsystem.presented.PresentedTargets`).  ``windowsystem.readFrame()`` reads the colour
target back.

The surface is made from ``Window.GetHandle()`` and GDK's display (:mod:`OpenGLContext.windowsystem.gdkinfo`).
Under X11 every wx window has an X window of its own, so the view can share a layout with other controls.  Under
Wayland GTK 3 draws every window of a frame into the frame's one ``wl_surface``, so the swapchain covers the whole
frame and the view has to be the frame's only content.  Under Windows the surface is made from the ``HWND``.

wx makes a native window only for a window that is shown, so ``OPENGLCONTEXT_HIDDEN`` cannot hide this view.
"""
from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any, ClassVar

import wx

from OpenGLContext import renderoptions
from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.backends.vulkan.surface import VulkanSurface
from OpenGLContext.windowsystem import gdkinfo
from OpenGLContext.windowsystem.presented import PresentedTargets
from OpenGLContext.windowsystem.vulkan import VulkanWindowSystem
from OpenGLContext.windowsystem.wx import WxWindowSystem

if TYPE_CHECKING:
    from OpenGLContext.contextdefinition import ContextDefinition

log = logging.getLogger(__name__)

__all__ = ['VulkanWxWindowSystem']

#: How long a window that was just shown is given to get its native window, in seconds.
NATIVE_WINDOW_WAIT = 5.0


def make_surface(device: Any, info: dict[str, Any], canvas: Any) -> VulkanSurface:  # noqa: ARG001 the signature every surface factory has; only WebGPU uses a canvas
    """The swapchain surface of a window."""
    return VulkanSurface(device, info)


class VulkanWxWindowSystem(PresentedTargets, WxWindowSystem):
    """A wx window that Vulkan frames are presented into."""

    name = 'vulkan-wx'
    apis = frozenset(['vulkan'])
    title = 'Vulkan'
    drawsWithGL: ClassVar[bool] = False
    colorUsage = VulkanWindowSystem.colorUsage

    surfaceFactory: ClassVar[Any] = staticmethod(make_surface)

    # -- lifetime ----------------------------------------------------------

    def open(self, definition: ContextDefinition, parent: Any = None) -> bool:
        if wx.GetApp() is None:
            raise RuntimeError(
                'A wx.App must exist before a wx view can be made; use ContextMainLoop, or create the application first')
        self.definition = definition
        if renderoptions.hidden_window():
            log.warning(
                'OPENGLCONTEXT_HIDDEN is not supported by the wx Vulkan window system, which needs a shown window '
                'to present to; use the vulkan window system for headless capture. A window will open.')
        if parent is None:
            self.frame = parent = wx.Frame(None, -1, definition.title or self.context.getApplicationName())
        size = tuple(int(value) for value in definition.size)
        self.window = wx.Window(parent, id=-1, size=size, style=wx.WANTS_CHARS, name='VulkanContext')
        try:
            if self.frame is not None:
                self.frame.SetClientSize(size)
                self.frame.Show()
            self.waitForNativeWindow()
            self.makeDevice('')
            self.makeTargets(*self.drawableSize())
            self.bindDevice()
        except BaseException:
            self.abandon()
            raise
        return True

    def waitForNativeWindow(self) -> None:
        """Run wx's events until the window has a native window, which it is given when its frame is shown and laid out."""
        deadline = time.monotonic() + NATIVE_WINDOW_WAIT
        while time.monotonic() < deadline:
            wx.GetApp().Yield(True)
            if self.window.GetHandle() and min(self.window.GetClientSize()) > 0:
                return
            time.sleep(0.01)
        raise RuntimeError('the wx window has no native window %.0f seconds after it was shown' % NATIVE_WINDOW_WAIT)

    def makeDevice(self, adapterChoice: str) -> None:
        # OPENGLCONTEXT_VULKAN_ADAPTER names the device; the definition's adapter field is WebGPU's.
        self.adapterChoice = adapterChoice
        self.device = VulkanDevice.create(surface=True)

    def presentInfo(self) -> dict[str, Any]:
        assert self.window is not None, 'the window has been released'
        return gdkinfo.window_info(int(self.window.GetHandle()))

    def windowSize(self) -> tuple[int, int]:
        """The window's size in the physical pixels the swapchain is measured in: its client size times the display's scale."""
        size, scale = self.window.GetClientSize(), self.window.GetContentScaleFactor()
        return max(int(size.width * scale), 1), max(int(size.height * scale), 1)

    def drawableSize(self) -> tuple[int, int]:
        """The extent the surface was granted where the platform fixes one, else the window's size in physical pixels."""
        return self.presentedSize() or self.windowSize()

    def release(self) -> None:
        """Let the swapchain, the device and the targets go with the window whole, then the frame this made."""
        self.abandon()

    def abandon(self) -> None:
        """Give back the presenter, the device and the frame, wherever construction or use had got to."""
        presenter, self.presenter = self.presenter, None
        if presenter is not None:
            presenter.close()
        self.closeDevice()
        WxWindowSystem.abandon(self)

    def isOpen(self) -> bool:
        return self.window is not None and self.device is not None

    # -- the window's events -----------------------------------------------

    def onCreate(self, event: Any) -> None:
        """The view completes its initialisation in :meth:`open`'s caller, once there is a device; nothing waits for the toolkit."""

    def onPaint(self, event: Any) -> None:
        """Draw: a paint event is a request for a frame."""
        window = self.window
        if window is None:
            return
        wx.PaintDC(window)
        context = self.context
        if self.device is not None and min(window.GetClientSize()) > 0:
            context.completeInit()
            context.triggerRedraw(1)

    def onSize(self, event: Any) -> None:
        """Follow the window's new size with the swapchain."""
        event.Skip()
        window, context = self.window, self.context
        if window is None or self.device is None or not context.initialised or min(window.GetClientSize()) < 1:
            return
        context.OnResize(*self.windowSize())
