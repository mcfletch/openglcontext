"""GLX: contexts on X11, and its swap control extension; the binding PyOpenGL ships."""
from __future__ import annotations

from OpenGL import GLX
from OpenGL.GLX.EXT import swap_control

__all__ = ['GLX', 'swap_control']
