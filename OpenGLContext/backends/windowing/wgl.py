"""WGL: contexts on Windows, and PyOpenGL's windowless context made through it."""
from __future__ import annotations

from OpenGL import WGL
from OpenGL.raw.WGL._types import HDC, HGLRC
from OpenGL.WGL import offscreen

__all__ = ['HDC', 'HGLRC', 'WGL', 'offscreen']
