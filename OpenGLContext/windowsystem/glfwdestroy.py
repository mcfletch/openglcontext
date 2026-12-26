"""Destroying a GLFW window with nothing still on its way to it.

GLFW 3.4 asks a Wayland compositor for each window's fractional scale and
does not withdraw the request when the window is destroyed.  A scale that the
compositor sent before it heard of the destruction is then delivered to the
freed window, in the next GLFW call that reads messages, and the process dies
there: ``glfwCreateWindow`` where a program closes one window and opens another.

:func:`destroy_window` hides the window, which takes it off the screen, and
waits for the compositor to answer, so what was sent has been delivered while
the window exists.
"""
from __future__ import annotations

import ctypes
from functools import lru_cache
from typing import Any

#: The setters of the callbacks a window's messages reach a program by.
CALLBACKS = (
    'set_window_pos_callback', 'set_window_size_callback', 'set_window_close_callback',
    'set_window_refresh_callback', 'set_window_focus_callback', 'set_window_iconify_callback',
    'set_window_maximize_callback', 'set_window_content_scale_callback', 'set_framebuffer_size_callback',
    'set_key_callback', 'set_char_callback', 'set_mouse_button_callback', 'set_cursor_pos_callback',
    'set_cursor_enter_callback', 'set_scroll_callback', 'set_drop_callback',
)


@lru_cache(maxsize=1)
def _client() -> Any:
    """The Wayland client library GLFW has loaded."""
    library = ctypes.CDLL('libwayland-client.so.0')
    library.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
    library.wl_display_roundtrip.restype = ctypes.c_int
    return library


def roundtrip(display: int) -> int:
    """Deliver every message the compositor has sent on ``display``; how many there were, or -1 where the connection is gone."""
    return int(_client().wl_display_roundtrip(display))


def _unheard(*arguments: Any) -> None:
    """The callback of a window that is about to go.

    pyGLFW calls whatever ``set_window_content_scale_callback`` was given,
    None included, so a callback is replaced and not removed.
    """


def destroy_window(glfw: Any, window: Any) -> None:
    """Destroy ``window``; under Wayland, once the messages sent to it have been delivered.

    The window's callbacks are replaced first, so the program is not called
    about a window it has let go.
    """
    platform = getattr(glfw, 'get_platform', None)
    if platform is not None and platform() == glfw.PLATFORM_WAYLAND:
        for name in CALLBACKS:
            setter = getattr(glfw, name, None)
            if setter is not None:
                setter(window, _unheard)
        glfw.hide_window(window)
        roundtrip(glfw.get_wayland_display())
    glfw.destroy_window(window)
