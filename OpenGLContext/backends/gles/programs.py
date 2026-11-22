"""Shader programs on OpenGL ES; see :mod:`OpenGLContext.render.programs`."""
from __future__ import annotations

from typing import Optional

from OpenGL import GLES3
from OpenGL.error import GLError

from OpenGLContext.backends.common.programs import ProgramKit
from OpenGLContext.backends.gles import uniforms
from OpenGLContext.backends.gles.dialect import ShaderDialect
from OpenGLContext.render.capabilities import RenderCapabilities

__all__ = ['KIT']


def translate(source: str, stage: Optional[str] = None) -> str:
    """``source`` as an ES compiler takes it, for the current context's version and extensions."""
    return ShaderDialect.for_device(RenderCapabilities.detect()).translate(source, stage)


#: The program calls over ``OpenGL.GLES3``.
KIT = ProgramKit(GLES3, translate, uniforms.bind_blocks, api_error=GLError)
