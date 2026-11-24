"""A window's surface through wgpu: the :class:`~OpenGLContext.render.device.Surface` of a native window.

wgpu makes a surface from the platform's window and display handles (:func:`OpenGLContext.windowsystem.webgpupresent.present_info`
reads them from GLFW).  The surface is configured with a format, a size and a present mode, hands out the
texture of the next frame, and presents it.

The calls are those of wgpu-py's ``GPUCanvasContext`` (``set_physical_size``, ``configure``, ``get_current_texture``, ``present``,
``unconfigure``, and ``_get_capabilities`` for the formats and present modes, which wgpu-py gives no public call for).  A ``context`` that
answers them stands in for the native window's, which ``tests/unit/test_webgpu_surface.py`` does with ``rendercanvas``'s offscreen canvas.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Optional

from OpenGLContext.render.device import (
    Surface, SurfaceCapabilities, SurfaceLost, SurfaceOccluded, Texture, TextureFormat,
)
from OpenGLContext.renderapi.webgpu.device import WebGPUDevice, _wgpu, require_attributes

log = logging.getLogger(__name__)

__all__ = ['WgpuSurface', 'canvas_context', 'release_canvas']

#: A surface every platform offers: the formats wgpu guarantees, and the one present mode that waits for the refresh.
_GUARANTEED = SurfaceCapabilities((TextureFormat.BGRA8_UNORM, TextureFormat.BGRA8_SRGB), ('fifo',))


def vsync_for(present_mode: str, supported: Sequence[str]) -> bool:
    """The ``vsync`` flag with which wgpu-py picks ``present_mode`` among the ``supported`` modes.

    wgpu-py has no present mode argument.  With the flag set it takes the first of ``fifo``, ``mailbox`` that the surface
    supports, and with it clear the first of ``immediate``, ``mailbox``, ``fifo``.  A mode neither picks gets the flag
    that matches how the mode behaves: ``immediate`` does not wait for the refresh and the others do.
    """
    for flag, preferred in ((True, ('fifo', 'mailbox')), (False, ('immediate', 'mailbox', 'fifo'))):
        chosen = next((mode for mode in preferred if mode in supported), supported[0] if supported else 'fifo')
        if chosen == present_mode:
            return flag
    return present_mode != 'immediate'


def canvas_context(present_info: Mapping[str, Any]) -> Any:
    """wgpu's canvas context for the window ``present_info`` names, which holds the window's native surface.

    A window has one: the adapter is requested against it
    (:func:`~OpenGLContext.renderapi.webgpu.presentable.presentable_adapters`) and each :class:`WgpuSurface` of the window
    is made over it.
    """
    return _wgpu().gpu.get_canvas_context(dict(present_info))


def release_canvas(context: Any) -> None:
    """Release the native surface of a canvas context now, where it would otherwise go with the Python object.

    The surface holds the window-system layer's objects on the window's display (Mesa's Vulkan layer keeps a
    ``wl_surface`` wrapper and an event queue there).  They must be given back before the display closes, and a
    reference that outlives the window system (a cycle, a caller's variable) would put that after.  wgpu-py has
    no public call for it; the context's ``_release`` is what its ``__del__`` runs, and runs once.  A context
    without one (a test's stand-in) has nothing to release.
    """
    release = getattr(context, '_release', None)
    if release is not None:
        release()


class WgpuSurface(Surface):
    """The surface of the window ``present_info`` names, drawn to by ``device``, or of the canvas ``context`` answers for."""

    def __init__(self, device: WebGPUDevice, present_info: Mapping[str, Any], context: Optional[Any] = None) -> None:
        self.device = device
        self._info = dict(present_info)
        self._context = context if context is not None else canvas_context(self._info)
        require_attributes(self._context, ('_get_capabilities', '_present_info'), 'the canvas context')
        self._size = (0, 0)

    def capabilities(self) -> SurfaceCapabilities:
        """The formats and present modes the adapter supports for this surface; wgpu's guaranteed ones where it will not say."""
        try:
            found = self._context._get_capabilities(self.device.adapter)  # noqa: SLF001 wgpu-py offers no public way to list them
            known = {each.value: each for each in TextureFormat}
            return SurfaceCapabilities(
                tuple(known[name] for name in found['formats'] if name in known), tuple(found['present_modes']))
        except Exception:  # noqa: BLE001 whatever stops the query leaves the guaranteed set
            log.debug('the surface capabilities could not be read', exc_info=True)
            return _GUARANTEED

    def configure(self, format: TextureFormat, size: tuple[int, int], present_mode: str) -> None:
        # wgpu-py chooses a mode from this flag and the surface's capabilities at configure time.
        self._info['vsync'] = vsync_for(present_mode, self.capabilities().present_modes)
        self._context._present_info['vsync'] = self._info['vsync']  # noqa: SLF001 the flag is read from the context's own copy
        self._size = (int(size[0]), int(size[1]))
        self._context.set_physical_size(*self._size)
        self._context.configure(device=self.device.wgpu, format=format.value)

    def acquire(self) -> Texture:
        try:
            texture = self._context.get_current_texture()
        except _wgpu().DrawCancelled as err:
            raise SurfaceOccluded(str(err)) from err
        except Exception as err:  # noqa: BLE001 whatever stops the texture is a lost surface to the presenter, which says so and gives up on a fault that stays
            raise SurfaceLost('%s: %s' % (type(err).__name__, err)) from err
        return self.device.wrap_texture(texture, self._size[0], self._size[1], TextureFormat(str(texture.format)))

    def present(self) -> None:
        self._context.present()

    def close(self) -> None:
        try:
            self._context.unconfigure()
        except Exception:  # noqa: BLE001 a surface that is gone has nothing to unconfigure
            log.debug('unconfiguring the surface failed', exc_info=True)
