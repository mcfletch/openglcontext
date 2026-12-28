"""A GLSL fragment evaluated once for each of a set of values, to compare a shader with the Python that says the same.

Each value is a pixel of a one-row float framebuffer, drawn as a point of its own in the current GL context::

    FRAGMENT = '''#version 330 core
    #include "_tonemap_inc.glsl"
    flat in vec3 vValue;
    out vec4 colour;
    void main() { colour = vec4(toneCurve(vValue), 1.0); }
    '''
    found = evaluate(FRAGMENT, colours)[:, :3]
"""
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import numpy as np
from OpenGL import GL

from OpenGLContext.passes.shadersource import _resolve_includes
from OpenGLContext.render import shading

#: What a pixel no point covered reads as.
UNDRAWN = 1e6

_SETTERS = {1: GL.glUniform1f, 2: GL.glUniform2f, 3: GL.glUniform3f, 4: GL.glUniform4f}


def _vertex(inputs: Mapping[str, int]) -> str:
    """A vertex shader placing point ``n`` on pixel ``n`` and handing on each input ``aName`` as ``vName``."""
    lines = ['#version 330 core', 'uniform int pixels;']
    for location, (name, width) in enumerate(inputs.items()):
        kind = 'float' if width == 1 else 'vec%d' % width
        lines.append('layout(location = %d) in %s a%s;' % (location, kind, name))
        lines.append('flat out %s v%s;' % (kind, name))
    lines.append('void main() {')
    lines.extend('    v%s = a%s;' % (name, name) for name in inputs)
    lines.append('    gl_Position = vec4((float(gl_VertexID) + 0.5) / float(pixels) * 2.0 - 1.0, 0.0, 0.0, 1.0);')
    lines.append('}')
    return '\n'.join(lines) + '\n'


def _set_uniform(program: int, name: str, value: Any) -> None:
    where = GL.glGetUniformLocation(program, name)
    if isinstance(value, (bool, int, np.integer)):
        GL.glUniform1i(where, int(value))
    else:
        parts = np.ravel(np.asarray(value, dtype='d'))
        _SETTERS[len(parts)](where, *parts)


def evaluate(fragment: str, values: Any, *, setup: Callable[[int], Iterable[int]] | None = None,
             **uniforms: Any) -> np.ndarray:
    """``fragment``'s first output for each row of ``values``, as an ``(N, 4)`` double array.

    ``values`` is an ``(N, k)`` array, which the fragment reads as ``flat in vecK vValue``, or a mapping of
    names to such arrays of one length, read as ``v<name>``.  ``fragment`` may ``#include`` the engine's shader
    files.  Each keyword is a uniform: a bool or an int is set as an int, a number or a sequence of 2 to 4 as
    floats.  ``setup`` is called with the program in use, for the uniforms and textures a keyword cannot say,
    and returns the textures to delete afterwards.
    """
    named = values if isinstance(values, Mapping) else {'Value': values}
    arrays = {name: np.ascontiguousarray(value, 'f4') for name, value in named.items()}
    arrays = {name: array.reshape(len(array), -1) for name, array in arrays.items()}
    count = len(next(iter(arrays.values())))
    program = shading.compileProgram(
        shading.compileShader(_vertex({name: array.shape[1] for name, array in arrays.items()}), GL.GL_VERTEX_SHADER),
        shading.compileShader(_resolve_includes(fragment, set()), GL.GL_FRAGMENT_SHADER),
        validate=False)
    target = GL.glGenTextures(1)
    framebuffer = GL.glGenFramebuffers(1)
    vao = GL.glGenVertexArrays(1)
    buffers = GL.glGenBuffers(len(arrays))
    buffers = np.atleast_1d(buffers)
    textures: list[int] = []
    try:
        GL.glBindTexture(GL.GL_TEXTURE_2D, target)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F, count, 1, 0, GL.GL_RGBA, GL.GL_FLOAT, None)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
        GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, target, 0)
        assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        GL.glViewport(0, 0, count, 1)
        GL.glClearColor(UNDRAWN, UNDRAWN, UNDRAWN, UNDRAWN)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glUseProgram(program)
        _set_uniform(program, 'pixels', count)
        for name, value in uniforms.items():
            _set_uniform(program, name, value)
        if setup is not None:
            textures = list(setup(program))
        GL.glBindVertexArray(vao)
        for location, (buffer, array) in enumerate(zip(buffers, arrays.values(), strict=True)):
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
            GL.glBufferData(GL.GL_ARRAY_BUFFER, array, GL.GL_STATIC_DRAW)
            GL.glEnableVertexAttribArray(location)
            GL.glVertexAttribPointer(location, array.shape[1], GL.GL_FLOAT, GL.GL_FALSE, 0, None)
        GL.glDrawArrays(GL.GL_POINTS, 0, count)
        raw = GL.glReadPixels(0, 0, count, 1, GL.GL_RGBA, GL.GL_FLOAT)
        return np.frombuffer(raw, dtype='f4').reshape(-1, 4)[:count].astype('d')
    finally:
        GL.glBindVertexArray(0)
        GL.glUseProgram(0)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        GL.glDeleteBuffers(len(buffers), buffers)
        GL.glDeleteVertexArrays(1, [vao])
        GL.glDeleteFramebuffers(1, [framebuffer])
        GL.glDeleteTextures([target, *textures])
        GL.glDeleteProgram(program)
