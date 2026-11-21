"""Compiling shaders for the device that is current.

:func:`compileShader` and :func:`compileProgram` take what
``OpenGL.GL.shaders`` takes.  The source goes through the current context's
:class:`~OpenGLContext.renderapi.dialect.ShaderDialect` first, so a shader
written as GLSL 330 core reaches an OpenGL ES driver as ES source and reaches a
desktop driver unchanged.  Every compile in the engine goes through here.
"""
from __future__ import annotations

from typing import Any

from OpenGL import GL
from OpenGL.GL import shaders as _pyopengl_shaders

from OpenGLContext.renderapi.dialect import ShaderDialect

__all__ = ['compileProgram', 'compileShader']

#: The stage a ``glCreateShader`` type names, as the dialect spells it.
_STAGES = {
    int(GL.GL_VERTEX_SHADER): 'vertex',
    int(GL.GL_FRAGMENT_SHADER): 'fragment',
    int(GL.GL_GEOMETRY_SHADER): 'geometry',
    int(GL.GL_COMPUTE_SHADER): 'compute',
}

_compile = _pyopengl_shaders.compileShader

#: PyOpenGL's linker, re-exported so the engine names one module for both.
compileProgram = _pyopengl_shaders.compileProgram


def compileShader(source: Any, shaderType: int) -> Any:
    """Compile ``source`` as a shader of ``shaderType`` for the current context.

    ``source`` is text, bytes, or a sequence of either that the driver would
    concatenate into one shader.  Raises
    :class:`~OpenGLContext.renderapi.dialect.ShaderDialectError` where the
    source names something the device lacks, and PyOpenGL's
    ``ShaderCompilationError`` where the driver refuses it.
    """
    if isinstance(source, (list, tuple)):
        source = ''.join(_text(part) for part in source)
    text = _text(source) if isinstance(source, bytes) else source
    if isinstance(text, str):
        text = ShaderDialect.current().translate(text, _STAGES.get(int(shaderType)))
    return _compile(text, shaderType)


def _text(part: str | bytes) -> str:
    return part.decode('utf-8') if isinstance(part, bytes) else part
