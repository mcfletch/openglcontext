"""Compiling shaders on desktop OpenGL.

The source reaches the driver as written (:mod:`OpenGLContext.backends.gl.dialect`),
through ``OpenGL.GL.shaders``.
"""
from __future__ import annotations

from typing import Any

from OpenGL import GL
from OpenGL.GL import shaders as _pyopengl_shaders

from OpenGLContext.backends.common.shadertext import source_text
from OpenGLContext.backends.gl import dialect, uniforms

__all__ = ['compile_program', 'compile_shader']

_compile = _pyopengl_shaders.compileShader

_link = _pyopengl_shaders.compileProgram

#: The stage a ``glCreateShader`` type names, as the text step spells it.
_STAGES = {
    int(GL.GL_VERTEX_SHADER): 'vertex',
    int(GL.GL_FRAGMENT_SHADER): 'fragment',
    int(GL.GL_GEOMETRY_SHADER): 'geometry',
    int(GL.GL_COMPUTE_SHADER): 'compute',
}


def compile_shader(source: Any, shader_type: int) -> Any:
    """Compile ``source`` as a shader of ``shader_type``; see :func:`OpenGLContext.render.shading.compileShader`."""
    text = source_text(source)
    if isinstance(text, str):
        text = dialect.translate(text, _STAGES.get(int(shader_type)))
    return _compile(text, shader_type)


def compile_program(*shaders: int, **named: Any) -> Any:
    """Link compiled shaders and point the program's uniform blocks at their binding points.

    PyOpenGL's ``compileProgram`` links and validates; ``validate=False`` skips the
    validation.  ``RuntimeError`` where the program does not link or a block's size is not
    its layout's.
    """
    program = _link(*shaders, **named)
    uniforms.bind_blocks(program)
    return program
