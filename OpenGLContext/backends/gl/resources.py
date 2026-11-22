"""Buffers, textures, samplers and vertex arrays on desktop OpenGL; see :mod:`OpenGLContext.render.resources`."""
from __future__ import annotations

from OpenGL import GL

from OpenGLContext.backends.common.resources import ResourceKit
from OpenGLContext.backends.gl import immediate

__all__ = ['KIT']

#: The resource objects over ``OpenGL.GL``.
KIT = ResourceKit(GL, immediate.read_texture_rgba, immediate.read_buffer)
