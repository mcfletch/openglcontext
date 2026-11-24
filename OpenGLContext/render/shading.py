"""Shader source and compiling, for the API of the current context.

The engine writes each shader once, as GLSL 330 core with ``#include`` and define
injection (:mod:`OpenGLContext.passes.shadersource`).  The backend whose context is
current makes the text its compiler takes: desktop OpenGL compiles it as written and
OpenGL ES gets its own version line, precision defaults and extension requests.

:func:`compileShader` and :func:`compileProgram` take what ``OpenGL.GL.shaders``
takes, and every compile in the engine goes through them.
:func:`translate` is the text step alone, for a shader that something other than
the engine compiles.
"""
from __future__ import annotations

from typing import Any, Optional

from OpenGLContext.render import backend as _backend

__all__ = ['ShaderDialectError', 'compileProgram', 'compileShader', 'translate']


class ShaderDialectError(ValueError):
    """A shader uses a feature the device it is compiled for does not have."""


def translate(source: str, stage: Optional[str] = None) -> str:
    """``source`` as the current context's compiler takes it.

    ``stage`` is ``'vertex'``, ``'fragment'``, ``'geometry'`` or ``'compute'``.
    Raises :class:`ShaderDialectError` where the source names something the device lacks.
    """
    return _backend.current_gl().translate_shader(source, stage)


def compileShader(source: Any, shaderType: int) -> int:
    """Compile ``source`` as a shader of ``shaderType`` for the current context.

    ``source`` is text, bytes, or a sequence of either that the driver would
    concatenate into one shader.  ``shaderType`` is the value the binding's
    ``GL_VERTEX_SHADER``, ``GL_FRAGMENT_SHADER``, ``GL_GEOMETRY_SHADER`` or
    ``GL_COMPUTE_SHADER`` has, which is the same number on every API.  Raises
    :class:`ShaderDialectError` where the source names something the device lacks, and
    ``RuntimeError`` where the driver refuses it.
    """
    return _backend.current_gl().compile_shader(source, shaderType)


def compileProgram(*shaders: int, **named: Any) -> int:
    """Link compiled shaders into a program, as ``OpenGL.GL.shaders.compileProgram`` does.

    ``validate=False`` skips the validation against the current state.  Raises
    ``RuntimeError`` where the program does not link.
    """
    return _backend.current_gl().compile_program(*shaders, **named)
