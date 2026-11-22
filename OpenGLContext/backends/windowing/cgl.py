"""CGL: contexts on macOS; the binding PyOpenGL ships.

``RGB8`` and ``RGBA8`` are the colour formats an offscreen CGL target is made in, as GL enums."""
from __future__ import annotations

from OpenGL import CGL
from OpenGL.GL import GL_RGB8 as RGB8
from OpenGL.GL import GL_RGBA8 as RGBA8

__all__ = ['CGL', 'RGB8', 'RGBA8']
