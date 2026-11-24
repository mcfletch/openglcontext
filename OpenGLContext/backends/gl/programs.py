"""Shader programs on desktop OpenGL; see :mod:`OpenGLContext.render.programs`."""
from __future__ import annotations

from OpenGL import GL
from OpenGL.error import GLError

from OpenGLContext.backends.common.programs import ProgramKit
from OpenGLContext.backends.gl import dialect, uniforms

__all__ = ['KIT']

#: The program calls over ``OpenGL.GL``; a desktop compiler takes the engine's text as written.
KIT = ProgramKit(GL, dialect.translate, uniforms.bind_blocks, api_error=GLError)
