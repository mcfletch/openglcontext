"""The shaders' octahedral coding is the NumPy one (GL).

``encodeNormalOctahedral`` and ``decodeNormalOctahedral`` in ``_octahedral_inc.glsl`` are drawn for
vectors spread over the sphere, one per pixel of a float framebuffer, and read back against
:mod:`OpenGLContext.passes.normalcoding`.
"""
import numpy as np
import pytest

from OpenGLContext.passes import normalcoding
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from tests.helpers.glsl_eval import evaluate

COUNT = 512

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
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('octahedral', size=(COUNT, 1)):
        yield


def _drawn(values, decode):
    """Each of ``values`` through the shader's encode or decode, as RGB."""
    return evaluate(_FRAGMENT, values, decode=decode)[:, :3]


def _sphere():
    rng = np.random.default_rng(5)
    points = rng.normal(size=(COUNT - 6, 3))
    points /= np.linalg.norm(points, axis=1, keepdims=True)
    axes = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], 'd')
    return np.concatenate([points, axes])


def test_the_shader_encodes_as_numpy_does(window):
    normals = _sphere()
    drawn = _drawn(normals, decode=False)
    assert drawn[:, :2] == pytest.approx(normalcoding.encode(normals), abs=2e-6)


def test_the_shader_decodes_what_numpy_encoded(window):
    normals = _sphere()
    codes = normalcoding.encode(normals)
    drawn = _drawn(np.concatenate([codes, np.zeros((len(codes), 1))], axis=1), decode=True)
    assert normalcoding.angular_error_degrees(normals, drawn).max() < 1e-3
