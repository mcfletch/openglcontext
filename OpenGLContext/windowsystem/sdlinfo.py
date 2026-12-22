"""The native handles of an SDL 2 window, read through SDL's own ``SDL_GetWindowWMInfo`` with ctypes.

A Vulkan surface is made from the window's platform handles (``HWND``, the X window and ``Display*``,
the ``wl_surface`` and ``wl_display``).  :func:`window_info` asks SDL for them and answers the same
dictionary :func:`~OpenGLContext.windowsystem.webgpupresent.present_info` does for a GLFW window:
``platform``, ``window`` and, where the platform has one, ``display``.

SDL is reached through ctypes rather than through ``pygame.display.get_wm_info``.  The pygame wrapper
reads a structure of its own build's layout and answers a dictionary whose keys differ between pygame
and pygame-ce and between platforms; ctypes reads the structure of the SDL library the process has
loaded.  :func:`sdl_library` finds that library: the copy a pygame wheel bundles next to the package,
or the system's.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import re
import sys
from pathlib import Path
from typing import Any, Optional

__all__ = ['SDL_SYSWM', 'sdl_library', 'window_id', 'window_info']

#: ``SDL_SYSWM_TYPE`` values of the platforms a surface is made on, and the engine's name for each.
SDL_SYSWM = {1: 'windows', 2: 'x11', 6: 'wayland'}

#: The name of SDL 2's own library among a wheel's bundled ones: ``libSDL2-2-<hash>.0.so.0.3200.10``,
#: ``SDL2.dll``, ``libSDL2-2.0.0.dylib``, and not SDL2_image, SDL2_mixer or SDL2_ttf.
_SDL2_FILE = re.compile(r'^(lib)?SDL2(?![_a-zA-Z])')


class _Version(ctypes.Structure):
    _fields_ = [('major', ctypes.c_uint8), ('minor', ctypes.c_uint8), ('patch', ctypes.c_uint8)]


class _Windows(ctypes.Structure):
    _fields_ = [('window', ctypes.c_void_p), ('hdc', ctypes.c_void_p), ('hinstance', ctypes.c_void_p)]


class _X11(ctypes.Structure):
    _fields_ = [('display', ctypes.c_void_p), ('window', ctypes.c_ulong)]


class _Wayland(ctypes.Structure):
    _fields_ = [
        ('display', ctypes.c_void_p), ('surface', ctypes.c_void_p), ('shell_surface', ctypes.c_void_p),
        ('egl_window', ctypes.c_void_p), ('xdg_surface', ctypes.c_void_p), ('xdg_toplevel', ctypes.c_void_p),
        ('xdg_popup', ctypes.c_void_p), ('xdg_positioner', ctypes.c_void_p),
    ]


class _Union(ctypes.Union):
    #: SDL declares ``Uint8 dummy[64]`` as the union's size, which holds every platform's members.
    _fields_ = [('win', _Windows), ('x11', _X11), ('wl', _Wayland), ('dummy', ctypes.c_uint8 * 64)]


class SysWMInfo(ctypes.Structure):
    """``SDL_SysWMinfo``: the SDL version the caller was built against, the subsystem and its handles."""

    _fields_ = [('version', _Version), ('subsystem', ctypes.c_int), ('info', _Union)]


def _candidates() -> list[Path]:
    """The SDL 2 libraries beside the pygame package: a wheel's bundled copy."""
    try:
        import pygame  # noqa: PLC0415 only a window system that is made on pygame needs it
    except ImportError:
        return []
    package = Path(pygame.__file__).resolve().parent
    found = []
    for folder in [package, *package.parent.glob('*.libs'), *package.parent.glob('*.dylibs')]:
        found += [path for path in sorted(folder.iterdir())
                  if _SDL2_FILE.match(path.name) and ('.so' in path.name or path.suffix in ('.dll', '.dylib'))]
    return found


def sdl_library() -> Any:
    """The SDL 2 library the process has loaded, opened through ctypes.

    Opening a path the dynamic loader has already loaded answers the same library, so the one a pygame wheel
    bundles is the one its window was made with; the system's is the answer where the wheel bundles none.
    Raises ``OSError`` where no SDL 2 can be opened.
    """
    for path in _candidates():
        try:
            return ctypes.CDLL(str(path))
        except OSError:
            continue
    name = ctypes.util.find_library('SDL2')
    if name is None:
        raise OSError('no SDL 2 library to read the window handles from')
    return ctypes.CDLL(name)


def window_id() -> int:
    """The SDL id of the window ``pygame.display.set_mode`` made."""
    from pygame._sdl2 import video  # noqa: PLC0415 pygame's own SDL 2 window API, present with the display module

    return int(video.Window.from_display_module().id)


def window_info(library: Any, identifier: int) -> dict[str, Any]:
    """The native handles of the SDL window ``identifier`` names: ``platform``, ``window`` and ``display``.

    library - SDL 2, as :func:`sdl_library` answers it
    identifier - the window's SDL id, as :func:`window_id` answers it

    ``display`` is the ``Display*`` or ``wl_display``, and is absent on Windows.  ``RuntimeError`` for a
    subsystem that makes no Vulkan surface here (macOS, KMS/DRM), naming it.
    """
    library.SDL_GetWindowFromID.argtypes = [ctypes.c_uint32]
    library.SDL_GetWindowFromID.restype = ctypes.c_void_p
    library.SDL_GetVersion.argtypes = [ctypes.POINTER(_Version)]
    library.SDL_GetWindowWMInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(SysWMInfo)]
    library.SDL_GetWindowWMInfo.restype = ctypes.c_int
    window = library.SDL_GetWindowFromID(identifier)
    if not window:
        raise RuntimeError('SDL has no window with the id %d' % (identifier,))
    info = SysWMInfo()
    library.SDL_GetVersion(ctypes.byref(info.version))
    if not library.SDL_GetWindowWMInfo(window, ctypes.byref(info)):
        raise RuntimeError('SDL_GetWindowWMInfo failed for window %d' % (identifier,))
    platform: Optional[str] = SDL_SYSWM.get(info.subsystem)
    if platform == 'windows':
        return {'platform': 'windows', 'window': int(info.info.win.window or 0)}
    if platform == 'x11':
        return {'platform': 'x11', 'window': int(info.info.x11.window), 'display': int(info.info.x11.display or 0)}
    if platform == 'wayland':
        return {'platform': 'wayland', 'window': int(info.info.wl.surface or 0), 'display': int(info.info.wl.display or 0)}
    raise RuntimeError('SDL subsystem %d (platform %r) makes no Vulkan surface here; it is made on %s'
                       % (info.subsystem, sys.platform, ', '.join(sorted(SDL_SYSWM.values()))))
