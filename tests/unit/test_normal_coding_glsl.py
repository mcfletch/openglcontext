"""The shaders' octahedral coding is the NumPy one (GL).

``encodeNormalOctahedral`` and ``decodeNormalOctahedral`` in ``_octahedral_inc.glsl`` are drawn for
vectors spread over the sphere, one per pixel of a float framebuffer, and read back against
:mod:`OpenGLContext.passes.normalcoding`.
"""
import numpy as np
import pytest
from OpenGL import GL
from OpenGLContext.render import shading as shaders

from OpenGLContext.passes import normalcoding
from OpenGLContext.passes.shadersource import _resolve_includes
from OpenGLContext.testing.glcontext import gl_available, hidden_window

COUNT = 512

_VERTEX = '''#version 330 core
layout(location = 0) in vec3 aValue;
flat out vec3 vValue;
uniform int count;
void main() {
    vValue = aValue;
    float x = (float(gl_VertexID) + 0.5) / float(count) * 2.0 - 1.0;
    gl_Position = vec4(x, 0.0, 0.0, 1.0);
}
'''

_FRAGMENT = '''#version 330 core
#include "_octahedral_inc.glsl"
flat in vec3 vValue;
uniform bool decode;
out vec4 colour;
void main() {
    colour = decode ? vec4(decodeNormalOctahedral(vValue.xy), 1.0) : vec4(encodeNormalOctahedral(vValue), 0.0, 1.0);
}
'''


@pytest.fixture(scope='module')
def program():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('octahedral', size=(COUNT, 1)):
        linked = shaders.compileProgram(
            shaders.compileShader(_VERTEX, GL.GL_VERTEX_SHADER),
            shaders.compileShader(_resolve_includes(_FRAGMENT, set()), GL.GL_FRAGMENT_SHADER),
            validate=False)
        yield linked
        GL.glDeleteProgram(linked)


def _drawn(program, values, decode):
    """Each of ``values`` through the shader's encode or decode, as RGB."""
    count = len(values)
    texture = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F, count, 1, 0, GL.GL_RGBA, GL.GL_FLOAT, None)
    framebuffer = GL.glGenFramebuffers(1)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
    GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, texture, 0)
    vao = GL.glGenVertexArrays(1)
    buffer = GL.glGenBuffers(1)
    try:
        assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        GL.glViewport(0, 0, count, 1)
        GL.glUseProgram(program)
        GL.glUniform1i(GL.glGetUniformLocation(program, 'count'), count)
        GL.glUniform1i(GL.glGetUniformLocation(program, 'decode'), int(decode))
        GL.glBindVertexArray(vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, np.ascontiguousarray(values, 'f4'), GL.GL_STATIC_DRAW)
        GL.glEnableVertexAttribArray(0)
        GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, GL.GL_FALSE, 0, None)
        GL.glDrawArrays(GL.GL_POINTS, 0, count)
        raw = GL.glReadPixels(0, 0, count, 1, GL.GL_RGB, GL.GL_FLOAT)
        return np.frombuffer(raw, dtype='f4').reshape(-1, 3)[:count].astype('d')
    finally:
        GL.glBindVertexArray(0)
        GL.glUseProgram(0)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        GL.glDeleteBuffers(1, [buffer])
        GL.glDeleteVertexArrays(1, [vao])
        GL.glDeleteFramebuffers(1, [framebuffer])
        GL.glDeleteTextures(1, [texture])


def _sphere():
    rng = np.random.default_rng(5)
    points = rng.normal(size=(COUNT - 6, 3))
    points /= np.linalg.norm(points, axis=1, keepdims=True)
    axes = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], 'd')
    return np.concatenate([points, axes])


def test_the_shader_encodes_as_numpy_does(program):
    normals = _sphere()
    drawn = _drawn(program, normals, decode=False)
    assert drawn[:, :2] == pytest.approx(normalcoding.encode(normals), abs=2e-6)


def test_the_shader_decodes_what_numpy_encoded(program):
    normals = _sphere()
    codes = normalcoding.encode(normals)
    drawn = _drawn(program, np.concatenate([codes, np.zeros((len(codes), 1))], axis=1), decode=True)
    assert normalcoding.angular_error_degrees(normals, drawn).max() < 1e-3
