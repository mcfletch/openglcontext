"""A device's frames presented into a window's surface, for the window systems of a toolkit.

:class:`PresentedTargets` is what a window system that draws through a
:class:`~OpenGLContext.render.device.Device` (WebGPU, Vulkan) and shows each frame in a toolkit's
window has in common, whichever toolkit made the window.  The frames are drawn into the colour and
depth targets of :class:`~OpenGLContext.windowsystem.devicewindow.DeviceTargets`; the swap copies
the colour target into the texture the window's :class:`~OpenGLContext.render.device.Surface` hands
out and presents it (:class:`~OpenGLContext.windowsystem.webgpupresent.Presenter`).

The window system supplies the window's native handles, as :meth:`PresentedTargets.presentInfo`, and
calls :meth:`~PresentedTargets.resize` with the framebuffer's size when the window changes size.
"""
from __future__ import annotations

from collections.abc import Hashable
from typing import Any, ClassVar, Optional

from OpenGLContext.render.device import Device
from OpenGLContext.windowsystem import webgpupresent
from OpenGLContext.windowsystem.base import SharedContext, wantsVSync
from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DeviceTargets

__all__ = ['PresentedTargets']


class PresentedTargets(DeviceTargets):
    """The targets of a device, and the presenting of each frame into a window's surface."""

    #: Makes the surface of a window on a device, from ``(device, present_info, canvas)``; a test gives it one made of an offscreen texture.
    surfaceFactory: ClassVar[Any]
    #: What the device's adapter must be able to present to, where the API asks for one (WebGPU's canvas context); None otherwise.
    canvas: Any = None
    presenter: Optional[webgpupresent.Presenter] = None
    #: The context this window system draws for; the window system's own, declared for the resize a frame is skipped for.
    context: Any
    definition: Any = None

    def presentInfo(self) -> dict[str, Any]:
        """The window's native handles: ``platform``, ``window`` and, where the platform has one, ``display``."""
        raise NotImplementedError

    def bindDevice(self) -> None:
        """The surface of the window on the device, a presenter for it, and the surface configured at the size of the targets."""
        assert self.device is not None
        surface = self.surfaceFactory(self.device, self.presentInfo(), self.canvas)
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

    def replaceDevice(self) -> Optional[Device]:
        """A new device, with a surface made again for it."""
        presenter, self.presenter = self.presenter, None
        if presenter is not None:
            presenter.close()
        return super().replaceDevice()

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
        if presenter is None or color is None:
            return
        if min(presenter.size) > 0 and presenter.size != (color.width, color.height):
            # A platform resizes a window's swapchain when the window is resized, before the toolkit says so.
            # This frame is skipped, and the next is drawn at the extent the surface has.
            self.context.OnResize(*presenter.size)
            return
        presenter.present(color)

    def applyVSync(self, definition: Any) -> bool:
        """Wait for the refresh or not, as ``definition`` says; True where the present mode changed."""
        presenter = self.presenter
        return presenter.set_vsync(wantsVSync(definition)) if presenter is not None else False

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

    def presentedSize(self) -> Optional[tuple[int, int]]:
        """The extent the surface was granted, or None where there is no surface or it has no size."""
        presenter = self.presenter
        if presenter is not None and min(presenter.size) > 0:
            return presenter.size
        return None
