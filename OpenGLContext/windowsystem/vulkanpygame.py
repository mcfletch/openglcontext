"""Vulkan in a Pygame (SDL 2) window: the frames of an ``api='vulkan'`` context presented to a window's swapchain.

The window is the one :class:`~OpenGLContext.windowsystem.pygame.PygameWindowSystem` opens, made without the
``OPENGL`` flag so SDL attaches nothing to it and the swapchain has the surface to itself.  Its keyboard,
pointer, wheel, focus, resize and close events are those of that window system unchanged.  What is drawn goes into
the colour and depth targets of a Vulkan device, and the swap copies the colour target into a swapchain on the
window (:class:`~OpenGLContext.windowsystem.presented.PresentedTargets`).  ``windowsystem.readFrame()`` reads the
colour target back.

The surface is made from the handles SDL reports for the window (:mod:`OpenGLContext.windowsystem.sdlinfo`, which
calls ``SDL_GetWindowWMInfo`` through ctypes): the X window and display under X11, the ``wl_surface`` and
``wl_display`` under Wayland, the ``HWND`` under Windows.

A definition asks for it with ``Context(api='vulkan', windowsystem='pygame')``.
"""
from __future__ import annotations

try:
    import pygame
    import pygame.display
    import pygame.key
except ImportError:
    raise ImportError(
        'The pygame package is required for the Pygame window system') from None

import logging
from typing import TYPE_CHECKING, Any, ClassVar

from OpenGLContext import renderoptions
from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.backends.vulkan.surface import VulkanSurface
from OpenGLContext.windowsystem import sdlinfo
from OpenGLContext.windowsystem.presented import PresentedTargets
from OpenGLContext.windowsystem.pygame import PygameWindowSystem
from OpenGLContext.windowsystem.vulkan import VulkanWindowSystem

if TYPE_CHECKING:
    from OpenGLContext.contextdefinition import ContextDefinition

log = logging.getLogger(__name__)

__all__ = ['VulkanPygameWindowSystem']


def make_surface(device: Any, info: dict[str, Any], canvas: Any) -> VulkanSurface:  # noqa: ARG001 the signature every surface factory has; only WebGPU uses a canvas
    """The swapchain surface of a window."""
    return VulkanSurface(device, info)


class VulkanPygameWindowSystem(PresentedTargets, PygameWindowSystem):
    """An SDL window that Vulkan frames are presented into."""

    name = 'vulkan-pygame'
    apis = frozenset(['vulkan'])
    title = 'Vulkan'
    drawsWithGL: ClassVar[bool] = False
    colorUsage = VulkanWindowSystem.colorUsage

    surfaceFactory: ClassVar[Any] = staticmethod(make_surface)

    # -- lifetime ----------------------------------------------------------

    def open(self, definition: ContextDefinition, parent: Any = None) -> bool:
        self.definition = definition
        pygame.display.init()
        try:
            self.displayMode(definition)
            pygame.display.set_caption(definition.title or self.context.getApplicationName())
            pygame.key.set_repeat(500, 30)
            self.makeDevice('')
            self.makeTargets(*self.windowSize())
            self.bindDevice()
        except BaseException:
            self.abandon()
            raise
        return True

    def displayMode(self, definition: Any) -> Any:
        """Open the SDL window with no GL context: a window nothing is attached to but the swapchain."""
        size = ((0, 0) if renderoptions.fullscreen_window(definition)
                else tuple(int(value) for value in definition.size))
        flags = pygame.RESIZABLE | (pygame.HIDDEN if renderoptions.hidden_window() else 0)
        if renderoptions.fullscreen_window(definition):
            flags |= pygame.FULLSCREEN | pygame.NOFRAME
        self.window = pygame.display.set_mode(size, flags)
        return self.window

    def makeDevice(self, adapterChoice: str) -> None:
        # OPENGLCONTEXT_VULKAN_ADAPTER names the device; the definition's adapter field is WebGPU's.
        self.adapterChoice = adapterChoice
        self.device = VulkanDevice.create(surface=True)

    def presentInfo(self) -> dict[str, Any]:
        return sdlinfo.window_info(sdlinfo.sdl_library(), sdlinfo.window_id())

    def windowSize(self) -> tuple[int, int]:
        """The window's size in pixels."""
        width, height = pygame.display.get_window_size()
        return int(width), int(height)

    def drawableSize(self) -> tuple[int, int]:
        """The extent the surface was granted where the platform fixes one, else the window's size."""
        return self.presentedSize() or self.windowSize()

    def release(self) -> None:
        """Let the swapchain, the device, the targets and the display go; there is no GL context to tell the caches about."""
        self.abandon()

    def abandon(self) -> None:
        """Give back the presenter and the device, then the display, wherever construction or use had got to."""
        presenter, self.presenter = self.presenter, None
        if presenter is not None:
            presenter.close()
        self.closeDevice()
        self.window = None
        pygame.display.quit()

    def isOpen(self) -> bool:
        return self.window is not None and self.device is not None

    def onWindowResized(self, event: Any) -> bool:
        """Follow the window's new size with the swapchain."""
        self.context.OnResize(*self.windowSize())
        return True
