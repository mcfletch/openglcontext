"""Compiling shaders on desktop OpenGL.

The source reaches the driver as written (:mod:`OpenGLContext.backends.gl.dialect`),
through ``OpenGL.GL.shaders``.
"""
from __future__ import annotations

from typing import Any

from OpenGL import GL
from OpenGL.GL import shaders as _pyopengl_shaders

from OpenGLContext.backends.common.shadertext import source_text
from OpenGLContext.backends.gl import dialect

__all__ = ['compile_program', 'compile_shader']

_compile = _pyopengl_shaders.compileShader

#: PyOpenGL's linker.
compile_program = _pyopengl_shaders.compileProgram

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
