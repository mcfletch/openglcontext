"""Putting a drawn WebGPU frame into a window's surface, with the decisions apart from the surface.

A WebGPU window system draws every frame into a colour target of its own and then, as the swap, copies
that target into the texture its :class:`~OpenGLContext.render.device.Surface` hands out and presents it.
:class:`Presenter` holds that step: which of the surface's formats and present modes to use
(:func:`choose_format`, :func:`choose_present_mode`), when to configure the surface again (a new size, a new
vsync choice, a surface the platform has lost), and the copy itself.  It reaches the surface only through
the :class:`~OpenGLContext.render.device.Surface` interface, so a test gives it a surface made of an
offscreen texture.  :func:`present_info` reads the native handles of a GLFW window.
"""
from __future__ import annotations

import logging
import sys
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Device, Pipeline, PipelineDescription, ShaderStages,
    Surface, SurfaceLost, SurfaceOccluded, Texture, TextureBinding, TextureFormat,
)

log = logging.getLogger(__name__)

__all__ = ['Presenter', 'choose_format', 'choose_present_mode', 'present_info']

#: The present modes a surface may offer: ``fifo`` waits for the display's refresh, ``mailbox`` presents the
#: newest frame at the refresh without queueing, ``immediate`` presents at once and may tear.
_WAITING = ('fifo', 'mailbox')
_FREE = ('immediate', 'mailbox', 'fifo')


def choose_format(supported: Sequence[TextureFormat], rendered: TextureFormat = TextureFormat.RGBA8_UNORM) -> TextureFormat:
    """The surface format a frame drawn in ``rendered`` is presented in, of the ``supported`` ones.

    The frame holds display values, so a format that does not encode what is written to it comes first:
    ``rendered`` itself, then ``bgra8unorm``, then any other that is not sRGB.  A surface that offers
    only sRGB formats is given the first of them, and the copy decodes to linear light for it
    (:attr:`Presenter.decodes`).  ``ValueError`` where nothing is supported.
    """
    if not supported:
        raise ValueError('the surface supports no format')
    for wanted in (rendered, TextureFormat.BGRA8_UNORM):
        if wanted in supported:
            return wanted
    plain = [name for name in supported if not name.is_srgb]
    return plain[0] if plain else supported[0]


def choose_present_mode(vsync: bool, supported: Sequence[str]) -> str:
    """The present mode of ``supported`` for a window that waits for the refresh (``vsync``) or does not.

    Waiting selects ``fifo`` and then ``mailbox``; not waiting selects ``immediate``, then ``mailbox``,
    then ``fifo``.  ``fifo`` is the one mode every surface has, and is the answer where none of the
    preferred ones is supported.
    """
    for mode in (_WAITING if vsync else _FREE):
        if mode in supported:
            return mode
    return supported[0] if supported else 'fifo'


def present_info(glfw: Any, window: Any, platform: Optional[str] = None) -> dict[str, Any]:
    """What wgpu needs to make a surface for ``window``: the platform and the native window and display.

    ``glfw`` is the GLFW module (a test passes a fake); ``platform`` is ``sys.platform`` unless given.
    On Linux GLFW 3.4 says whether the window is Wayland or X11.  ``RuntimeError`` where the platform
    is not one wgpu makes surfaces for.
    """
    platform = sys.platform if platform is None else platform
    if platform.startswith('win'):
        return {'platform': 'windows', 'window': int(glfw.get_win32_window(window))}
    if platform.startswith('darwin'):
        return {'platform': 'cocoa', 'window': int(glfw.get_cocoa_window(window))}
    if platform.startswith('linux'):
        wayland = getattr(glfw, 'PLATFORM_WAYLAND', None)
        asked = getattr(glfw, 'get_platform', None)
        if wayland is not None and asked is not None and asked() == wayland:
            return {'platform': 'wayland', 'window': int(glfw.get_wayland_window(window)),
                    'display': int(glfw.get_wayland_display())}
        return {'platform': 'x11', 'window': int(glfw.get_x11_window(window)),
                'display': int(glfw.get_x11_display())}
    raise RuntimeError('there is no WebGPU surface for the platform %r' % (platform,))


class Presenter:
    """Copies the frames of a colour target into a surface and presents them.

    ``size`` is what the surface was configured at, which is the extent it was granted where the platform fixes one (a
    surface's ``extent``), ``mode`` the present mode in use and ``format`` the surface's format.  A size with a side of 0 (a minimised window) configures nothing and presents
    nothing.  :attr:`configured` counts the configurations made and :attr:`presented` the frames
    put on the surface.
    """

    #: The Slang module of the copy.
    SHADER = 'present'
    #: Frames in a row that get no texture before the error is raised: a resize or a lost surface is over in one or two.
    GIVE_UP = 10

    def __init__(self, device: Device, surface: Surface, rendered: TextureFormat = TextureFormat.RGBA8_UNORM,
                 vsync: bool = True) -> None:
        self.device = device
        self.surface = surface
        capabilities = surface.capabilities()
        self.format = choose_format(capabilities.formats, rendered)
        self.present_modes = tuple(capabilities.present_modes)
        self.vsync = bool(vsync)
        self.mode = choose_present_mode(self.vsync, self.present_modes)
        self.size = (0, 0)
        #: The size the surface was last configured for, which a granted extent does not change.
        self._asked = (0, 0)
        #: The pair of sizes (asked, granted) last logged as differing, so a window resized to the same ones logs it once.
        self._reported: Optional[tuple[tuple[int, int], tuple[int, int]]] = None
        self.configured = 0
        self.presented = 0
        self._pipeline: Optional[Pipeline] = None
        self._groups: dict[Any, BindGroup] = {}
        self._failures = 0

    @property
    def decodes(self) -> bool:
        """Whether the copy takes display values to linear light, because the surface's format encodes them."""
        return self.format.is_srgb

    def configure(self, size: tuple[int, int]) -> bool:
        """Configure the surface at ``size``; False, and nothing done, where a side is 0."""
        width, height = int(size[0]), int(size[1])
        self._asked = self.size = (width, height)
        if width < 1 or height < 1:
            return False
        self.surface.configure(self.format, (width, height), self.mode)
        self.configured += 1
        granted = getattr(self.surface, 'extent', None)
        if granted:
            self.size = (int(granted[0]), int(granted[1]))
            if self.size != self._asked and self._reported != (self._asked, self.size):
                self._reported = (self._asked, self.size)
                log.warning('the surface was configured for %dx%d and the platform gave it %dx%d; frames are drawn at %dx%d',
                            *self._asked, *self.size, *self.size)
        return True

    def resize(self, size: tuple[int, int]) -> bool:
        """Configure again where ``size`` is not the one in use; True where the surface is usable at it."""
        size = (int(size[0]), int(size[1]))
        if size == self._asked and self.configured:
            return min(self.size) > 0
        return self.configure(size)

    def set_vsync(self, vsync: bool) -> bool:
        """Wait for the refresh or not; configure again only where that changes the present mode."""
        self.vsync = bool(vsync)
        mode = choose_present_mode(self.vsync, self.present_modes)
        if mode == self.mode:
            return False
        self.mode = mode
        if min(self._asked) > 0:
            self.configure(self._asked)
        return True

    def present(self, frame: Texture) -> bool:
        """Copy ``frame``, a colour target of the surface's size, into the surface and present it.

        False where there was nothing to present to: a surface of no size, a device the driver has taken away (the window
        system replaces it), a window with nothing to show (the frame is skipped), or a surface the platform has lost,
        which is configured again for the next frame.
        """
        if min(self.size) < 1 or self.device.lost is not None:
            return False
        if (frame.width, frame.height) != self.size:
            raise ValueError('a frame of %dx%d cannot be presented to a surface of %dx%d'
                             % (frame.width, frame.height, *self.size))
        try:
            return self._put(frame)
        except Exception as err:
            if self.device.lost is None:
                raise
            log.debug('the device was lost while a frame was presented: %s', err)
            return False

    def _put(self, frame: Texture) -> bool:
        """:meth:`present` for a frame of the surface's size on a device that was there as it was called."""
        try:
            target = self.surface.acquire()
        except SurfaceOccluded:
            return False
        except SurfaceLost as err:
            self._failures += 1
            if self._failures >= self.GIVE_UP:
                raise RuntimeError('the surface gave no texture for %d frames in a row: %s' % (self._failures, err)) from err
            (log.warning if self._failures == 1 else log.debug)(
                'the surface gave no texture (%s); configuring it again', err)
            self.configure(self._asked)
            return False
        self._failures = 0
        pipeline = self.pipeline()
        group = self._groups.get(frame)
        if group is None:
            self._groups.clear()
            group = self._groups[frame] = self.device.create_bind_group(pipeline, 0, [TextureBinding(0, frame)])
        render = self.device.begin_frame()
        with render.render_pass(target, None, clear=None) as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, group)
            encoder.draw(3)
        # The picture is the scene's submission; counting the copy too would make the host wait for the previous picture.
        self.device.submit(render, counted=False)
        self.surface.present()
        self.presented += 1
        return True

    def pipeline(self) -> Pipeline:
        """The pipeline of the copy into this surface's format, made on first use."""
        if self._pipeline is None:
            program = slang.module_program(self.device, self.SHADER, vertex='present_vertex',
                                           fragment='present_srgb_fragment' if self.decodes else 'present_fragment')
            self._pipeline = self.device.create_pipeline(PipelineDescription(
                program=program, bind_groups=((BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),),),
                color_formats=(self.format,)))
        return self._pipeline

    def close(self) -> None:
        """Let the surface go; the presenter is not used again."""
        self._groups.clear()
        self._pipeline = None
        self.surface.close()
