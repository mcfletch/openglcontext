"""Compiling shaders on OpenGL ES.

The source goes through :class:`~OpenGLContext.backends.gles.dialect.ShaderDialect`
first, so a shader written as GLSL 330 core reaches an ES driver as ES source.  The
compile and link calls are ``OpenGL.GLES3``'s, so no desktop binding is loaded.
"""
from __future__ import annotations

from typing import Any

from OpenGL import GLES3

from OpenGLContext.backends.common.shadertext import source_text
from OpenGLContext.backends.gles import uniforms
from OpenGLContext.backends.gles.dialect import ShaderDialect
from OpenGLContext.render.capabilities import RenderCapabilities

__all__ = ['ShaderCompilationError', 'ShaderLinkError', 'ShaderProgram', 'ShaderValidationError',
           'compile_program', 'compile_shader']

#: The stage a ``glCreateShader`` type names, as the text step spells it.
_STAGES = {
    int(GLES3.GL_VERTEX_SHADER): 'vertex',
    int(GLES3.GL_FRAGMENT_SHADER): 'fragment',
    int(GLES3.GL_GEOMETRY_SHADER): 'geometry',
    int(GLES3.GL_COMPUTE_SHADER): 'compute',
}


class ShaderCompilationError(RuntimeError):
    """The driver refused a shader; the message carries its log."""


class ShaderLinkError(RuntimeError):
    """The driver could not link a program; the message carries its log."""


class ShaderValidationError(RuntimeError):
    """The driver rejected a linked program against the current state; the message carries its log."""


class ShaderProgram(int):
    """A program name, usable as a ``with`` block that has it in use."""

    def __enter__(self) -> ShaderProgram:
        GLES3.glUseProgram(self)
        return self

    def __exit__(self, typ: Any, val: Any, tb: Any) -> None:
        GLES3.glUseProgram(0)

    def check_linked(self) -> ShaderProgram:
        """Raise :class:`ShaderLinkError` unless the program linked."""
        if not int(GLES3.glGetProgramiv(self, GLES3.GL_LINK_STATUS)):
            raise ShaderLinkError('Link failure: %s' % (GLES3.glGetProgramInfoLog(self),))
        return self

    def check_validate(self) -> ShaderProgram:
        """Raise :class:`ShaderValidationError` unless the program validates against the current state."""
        GLES3.glValidateProgram(self)
        if not int(GLES3.glGetProgramiv(self, GLES3.GL_VALIDATE_STATUS)):
            raise ShaderValidationError('Validation failure: %s' % (GLES3.glGetProgramInfoLog(self),))
        return self


def compile_shader(source: Any, shader_type: int) -> int:
    """Compile ``source`` as a shader of ``shader_type``; see :func:`OpenGLContext.render.shading.compileShader`."""
    text = source_text(source)
    if isinstance(text, str):
        text = ShaderDialect.for_device(RenderCapabilities.detect()).translate(
            text, _STAGES.get(int(shader_type)))
    parts = [text] if isinstance(text, (str, bytes)) else list(text)
    shader = GLES3.glCreateShader(shader_type)
    GLES3.glShaderSource(shader, [part.encode('utf-8') if isinstance(part, str) else part for part in parts])
    GLES3.glCompileShader(shader)
    if not int(GLES3.glGetShaderiv(shader, GLES3.GL_COMPILE_STATUS)):
        log = GLES3.glGetShaderInfoLog(shader)
        GLES3.glDeleteShader(shader)
        raise ShaderCompilationError('Shader compile failure: %s' % (log,), parts, shader_type)
    return int(shader)


def compile_program(*shaders: int, **named: Any) -> ShaderProgram:
    """Link compiled shaders into a program and delete the shaders.

    ``validate=False`` skips the validation against the current state; the default
    validates, as ``OpenGL.GL.shaders.compileProgram`` does.  Raises
    :class:`ShaderLinkError` where the program does not link, and ``RuntimeError`` where
    a uniform block's size is not its layout's.  The program's blocks are pointed at their
    binding points.  A program that does not link or validate is deleted with the shaders.
    """
    program = ShaderProgram(GLES3.glCreateProgram())
    try:
        for shader in shaders:
            GLES3.glAttachShader(program, shader)
        GLES3.glLinkProgram(program)
        program.check_linked()
        if named.get('validate', True):
            program.check_validate()
    except BaseException:
        GLES3.glDeleteProgram(program)
        for shader in shaders:
            GLES3.glDeleteShader(shader)
        raise
    for shader in shaders:
        GLES3.glDeleteShader(shader)
    uniforms.bind_blocks(program)
    return program
