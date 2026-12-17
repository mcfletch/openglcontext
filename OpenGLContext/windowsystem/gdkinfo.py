"""The display a wxPython (GTK 3) window is on, as the handle a Vulkan surface is made from.

wxPython answers ``Window.GetHandle()`` with the X window under X11, the ``wl_surface`` pointer under Wayland and
the ``HWND`` under Windows.  The connection the window belongs to is GDK's default display, read here through
ctypes: the ``Display*`` of an X11 display or the ``wl_display`` of a Wayland one.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import sys
from typing import Any

__all__ = ['display_info', 'window_info']

#: GDK's own type names for the displays that make a Vulkan surface, by the platform they are.
DISPLAY_TYPES = {b'GdkX11Display': 'x11', b'GdkWaylandDisplay': 'wayland'}


def _library(name: str, fallback: str) -> Any:
    """The shared library ``name`` (as ``find_library`` spells it), or ``fallback`` where it cannot be found by name."""
    return ctypes.CDLL(ctypes.util.find_library(name) or fallback)


def display_info(gdk: Any = None, gobject: Any = None) -> tuple[str, int]:
    """The platform of GDK's default display and its connection: ``('x11', Display*)`` or ``('wayland', wl_display*)``.

    gdk, gobject - the loaded libgdk-3 and libgobject-2.0, which a test replaces

    ``RuntimeError`` for a display that makes no Vulkan surface here, naming its type.
    """
    gdk = gdk if gdk is not None else _library('gdk-3', 'libgdk-3.so.0')
    gobject = gobject if gobject is not None else _library('gobject-2.0', 'libgobject-2.0.so.0')
    gdk.gdk_display_get_default.restype = ctypes.c_void_p
    gobject.g_type_name_from_instance.argtypes = [ctypes.c_void_p]
    gobject.g_type_name_from_instance.restype = ctypes.c_char_p
    display = gdk.gdk_display_get_default()
    if not display:
        raise RuntimeError('GDK has no default display')
    type_name = gobject.g_type_name_from_instance(display)
    platform = DISPLAY_TYPES.get(type_name)
    if platform == 'x11':
        gdk.gdk_x11_display_get_xdisplay.argtypes = [ctypes.c_void_p]
        gdk.gdk_x11_display_get_xdisplay.restype = ctypes.c_void_p
        return platform, int(gdk.gdk_x11_display_get_xdisplay(display) or 0)
    if platform == 'wayland':
        gdk.gdk_wayland_display_get_wl_display.argtypes = [ctypes.c_void_p]
        gdk.gdk_wayland_display_get_wl_display.restype = ctypes.c_void_p
        return platform, int(gdk.gdk_wayland_display_get_wl_display(display) or 0)
    raise RuntimeError('the GDK display %s makes no Vulkan surface here; it is made on %s'
                       % ((type_name or b'?').decode(), ', '.join(sorted(DISPLAY_TYPES.values()))))


def window_info(handle: int, gdk: Any = None, gobject: Any = None) -> dict[str, Any]:
    """The native handles of the wx window whose ``GetHandle()`` answered ``handle``: ``platform``, ``window`` and ``display``.

    ``display`` is absent on Windows.  ``RuntimeError`` where the handle is 0, which is a window with no native
    window yet (wx makes one when the window is shown), or where the platform makes no Vulkan surface (macOS).
    """
    if not handle:
        raise RuntimeError('the window has no native window yet; wx makes one when the window is shown')
    if sys.platform == 'win32':
        return {'platform': 'windows', 'window': int(handle)}
    if sys.platform == 'darwin':
        raise RuntimeError('macOS makes no Vulkan surface here; it is made on x11, wayland, windows')
    platform, display = display_info(gdk, gobject)
    return {'platform': platform, 'window': int(handle), 'display': display}
