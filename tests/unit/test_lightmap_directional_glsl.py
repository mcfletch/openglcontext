"""The shader's directional lightmap decode is the NumPy one (GL).

``lightmapDirectionalIrradiance`` in ``_lightmap_directional_inc.glsl`` reads a packed atlas
(:func:`OpenGLContext.passes.lightmapcoding.pack`) at the centre of every texel of an image,
for several normals, and the result is read back against
:func:`~OpenGLContext.passes.lightmapcoding.decode` and ``irradiance``.
"""
import numpy as np
import pytest
from OpenGL import GL
from OpenGLContext.render import shading as shaders

from OpenGLContext.passes import lightmapcoding
from OpenGLContext.passes.shadersource import _resolve_includes
from OpenGLContext.testing.glcontext import gl_available, hidden_window

#: Texels on a side of each image.
SIDE = 16

_VERTEX = '''#version 330 core
out vec2 vUv;
void main() {
    vec2 corner = vec2(float(gl_VertexID & 1), float((gl_VertexID >> 1) & 1));
    vUv = corner;
    gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0);
}
'''

_FRAGMENT = '''#version 330 core
#include "_lightmap_directional_inc.glsl"
in vec2 vUv;
uniform sampler2D atlas;
uniform vec3 normal;
out vec4 colour;
void main() {
    colour = vec4(lightmapDirectionalIrradiance(atlas, vUv, normalize(normal)), 1.0);
}
'''


@pytest.fixture(scope='module')
def program():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('directional lightmap', size=(SIDE, SIDE)):
        linked = shaders.compileProgram(
            shaders.compileShader(_VERTEX, GL.GL_VERTEX_SHADER),
            shaders.compileShader(_resolve_includes(_FRAGMENT, set()), GL.GL_FRAGMENT_SHADER),
            validate=False)
        yield linked
        GL.glDeleteProgram(linked)


def _texels(seed=11):
    rng = np.random.default_rng(seed)
    count = SIDE * SIDE
    ambient = rng.uniform(0.0, 4.0, (count, 3))
    direction = rng.normal(size=(count, 3))
    directional = rng.uniform(0.0, 6.0, (count, 3)) * rng.uniform(0.0, 1.0, (count, 1))
    first, second = lightmapcoding.encode(ambient, direction, directional)
    return first.reshape(SIDE, SIDE, 4), second.reshape(SIDE, SIDE, 4)


def _drawn(program, atlas, normal):
    """The shader's irradiance at the middle of each texel of one image, ``(SIDE, SIDE, 3)``."""
    height, width = atlas.shape[:2]
    texture = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA8, width, height, 0, GL.GL_RGBA,
                    GL.GL_UNSIGNED_BYTE, np.ascontiguousarray(atlas))
    for name, value in ((GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR), (GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR),
                        (GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE), (GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)):
        GL.glTexParameteri(GL.GL_TEXTURE_2D, name, value)
    target = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, target)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F, SIDE, SIDE, 0, GL.GL_RGBA, GL.GL_FLOAT, None)
    framebuffer = GL.glGenFramebuffers(1)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
    GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, target, 0)
    vao = GL.glGenVertexArrays(1)
    try:
        assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        GL.glViewport(0, 0, SIDE, SIDE)
        GL.glUseProgram(program)
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
        GL.glUniform1i(GL.glGetUniformLocation(program, 'atlas'), 0)
        GL.glUniform3f(GL.glGetUniformLocation(program, 'normal'), *normal)
        GL.glBindVertexArray(vao)
        GL.glDrawArrays(GL.GL_TRIANGLE_STRIP, 0, 4)
        raw = GL.glReadPixels(0, 0, SIDE, SIDE, GL.GL_RGB, GL.GL_FLOAT)
        return np.frombuffer(raw, dtype='f4').reshape(SIDE, SIDE, 3).astype('d')
    finally:
        GL.glBindVertexArray(0)
        GL.glUseProgram(0)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        GL.glDeleteVertexArrays(1, [vao])
        GL.glDeleteFramebuffers(1, [framebuffer])
        GL.glDeleteTextures([texture, target])


@pytest.mark.parametrize('normal', [(0.0, 1.0, 0.0), (0.0, -1.0, 0.0), (0.6, 0.0, 0.8), (-0.3, 0.5, -0.81)])
def test_the_shader_reads_the_light_as_numpy_does(program, normal):
    first, second = _texels()
    normal = np.asarray(normal) / np.linalg.norm(normal)
    found = _drawn(program, lightmapcoding.pack(first, second), normal)
    ambient, direction, directional = lightmapcoding.decode(first, second)
    expected = lightmapcoding.irradiance(ambient, direction, directional, normal)
    assert found == pytest.approx(expected, abs=2e-4, rel=1e-4)
