"""The shaders' tone curves are the Python ones (GL).

``toneCurve`` and ``untoneCurve`` in ``_tonemap_inc.glsl`` are drawn for
colours spread over [0, 2], one per pixel of a float framebuffer, and read
back against :func:`OpenGLContext.passes.tonemapping.tone_map` and
:func:`~OpenGLContext.passes.tonemapping.untone`.
"""
import numpy as np
import pytest

from OpenGLContext.passes import tonemapping
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from tests.helpers.glsl_eval import evaluate

#: Colours per curve.
COUNT = 256

_FRAGMENT = '''#version 330 core
#include "_tonemap_inc.glsl"
flat in vec3 vValue;
uniform bool inverse;
out vec4 colour;
void main() {
    colour = vec4(inverse ? untoneCurve(vValue) : toneCurve(vValue), 1.0);
}
'''


@pytest.fixture(scope='module')
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('tone curves', size=(COUNT, 1)):
        yield


def _drawn(operator, colours, inverse=False):
    """Each of ``colours`` through the shader's curve, or its inverse."""
    tonemapping.commit_display(tonemapping.Display(operator=operator))
    return evaluate(_FRAGMENT, colours, inverse=inverse)[:, :3]


@pytest.mark.parametrize('operator', tonemapping.OPERATORS)
def test_the_shader_curves_as_the_arithmetic_does(window, operator):
    colours = np.random.default_rng(3).uniform(0.0, 2.0, (COUNT, 3))
    colours[0] = (0.04, 0.5, 0.9)           # a dark minimum, for the Neutral offset
    found = _drawn(operator, colours)
    assert found == pytest.approx(tonemapping.tone_map(colours, operator), abs=2e-5)


@pytest.mark.parametrize('operator', tonemapping.OPERATORS)
def test_the_shader_inverts_as_the_arithmetic_does(window, operator):
    shown = np.random.default_rng(5).uniform(0.02, 0.95, (COUNT, 3))
    found = _drawn(operator, shown, inverse=True)
    assert found == pytest.approx(tonemapping.untone(shown, operator), rel=1e-3, abs=1e-4)
