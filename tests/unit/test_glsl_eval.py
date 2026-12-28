"""``tests.helpers.glsl_eval.evaluate`` draws one pixel for each value, with the uniforms given."""
import numpy as np
import pytest

from tests.helpers.glsl_eval import evaluate

FRAGMENT = '''#version 330 core
flat in vec3 vValue;
uniform float scale;
uniform int shift;
uniform vec3 added;
out vec4 colour;
void main() { colour = vec4(vValue * scale + added, float(shift)); }
'''

NAMED = '''#version 330 core
flat in float vWidth;
flat in vec2 vSize;
out vec4 colour;
void main() { colour = vec4(vSize, vWidth, 1.0); }
'''


@pytest.mark.needs_api('gl')
def test_each_value_is_its_own_pixel(gl_context):
    values = np.random.default_rng(1).uniform(-2.0, 2.0, (300, 3))
    found = evaluate(FRAGMENT, values, scale=2.0, shift=3, added=(1.0, 0.0, -1.0))
    assert found.shape == (300, 4)
    assert found[:, :3] == pytest.approx(values * 2.0 + (1.0, 0.0, -1.0), abs=1e-6)
    assert (found[:, 3] == 3).all()


@pytest.mark.needs_api('gl')
def test_several_inputs_are_read_by_name(gl_context):
    size = np.arange(10.0).reshape(5, 2)
    width = np.arange(5.0) + 100.0
    found = evaluate(NAMED, {'Size': size, 'Width': width})
    assert found[:, :2] == pytest.approx(size)
    assert found[:, 2] == pytest.approx(width)
