"""Buffers, textures, samplers and vertex arrays on OpenGL ES; see :mod:`OpenGLContext.render.resources`."""
from __future__ import annotations

from OpenGL import GLES3

from OpenGLContext.backends.common.resources import ResourceKit
from OpenGLContext.backends.gles import immediate

__all__ = ['KIT']

#: The resource objects over ``OpenGL.GLES3``.
KIT = ResourceKit(GLES3, immediate.read_texture_rgba, immediate.read_buffer)
