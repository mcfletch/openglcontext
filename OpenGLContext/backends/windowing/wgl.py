"""WGL: contexts on Windows, and PyOpenGL's windowless context made through it."""
from __future__ import annotations

from OpenGL import WGL
from OpenGL.WGL import offscreen

__all__ = ['WGL', 'offscreen']
