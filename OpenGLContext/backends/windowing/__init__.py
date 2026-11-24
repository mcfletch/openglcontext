"""The windowing libraries PyOpenGL binds: EGL, GLX, WGL, CGL, GLUT and Tk.

A window system makes a context, makes it current and swaps its buffers through one of these
libraries.  Each is a module here that imports its binding, so the modules of
:mod:`OpenGLContext.windowsystem` and the swap control name no ``OpenGL`` package of their own.
GLFW, pygame, wxPython and Qt are windowing libraries with bindings of their own and are imported
by their window systems directly.

A module here loads only when something imports it, and raises ``ImportError`` where the platform
lacks the library.
"""
from __future__ import annotations

from typing import Any

from OpenGL.extensions import available as _available

__all__ = ['available']


def available(entry_point: Any) -> bool:
    """Whether the library the binding ``entry_point`` belongs to exports it on this machine."""
    return bool(_available(entry_point))
