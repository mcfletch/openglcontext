"""The shader's zone distances are the Python ones, for every kind of shape (GL).

``zoneDistance`` in ``_zone_inc.glsl`` is drawn for points spread in and
around each shape -- one point per pixel of a float framebuffer -- and read
back against :func:`OpenGLContext.scenegraph.zones._distance`. The shapes
include the ones whose arithmetic has branches: a capsule with uneven ends,
one whose larger end swallows the other and one of no height, and a tapered
cylinder.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph import zones
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from tests.helpers.glsl_eval import evaluate

#: Sample points per shape.
COUNT = 512

_FRAGMENT = '''#version 330 core
#include "_zone_inc.glsl"
flat in vec3 vValue;
out vec4 colour;
void main() {
    colour = vec4(zoneDistance(0, vValue), 0.0, 0.0, 1.0);
}
'''

#: (kind, params) as a placed shape measures them, and how far round it to sample.
SHAPES = [
    (zones.BOX, (1.5, 0.5, 2.0), 3.0),
    (zones.SPHERE, (1.25,), 2.5),
    (zones.ELLIPSOID, (2.0, 0.5, 1.0), 3.0),
    (zones.CAPSULE, (0.5, 0.5, 2.0), 3.0),
    (zones.CAPSULE, (0.8, 0.3, 1.5), 3.0),        # uneven ends
    (zones.CAPSULE, (2.0, 0.2, 1.0), 3.5),        # the lower sphere swallows the upper
    (zones.CAPSULE, (0.6, 0.6, 0.0), 2.0),        # no height: a sphere
    (zones.CYLINDER, (0.7, 0.7, 2.0), 3.0),
    (zones.CYLINDER, (1.2, 0.4, 2.5), 3.0),       # tapered
]


@pytest.fixture(scope='module')
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('zone distances', size=(COUNT, 1)):
        yield


def _drawn(kind, params, points):
    """``zoneDistance`` for each of ``points``, as the shader works it out."""
    shape = (tuple(params) + (0.0, 0.0, 0.0, 0.0))[:4]
    return evaluate(_FRAGMENT, points, **{'zoneKind[0]': zones.shader_kind(kind), 'zoneShape[0]': shape})[:, 0]


@pytest.mark.parametrize('kind, params, spread', SHAPES,
                         ids=['%s-%s' % (kind, '-'.join('%g' % v for v in params))
                              for kind, params, _spread in SHAPES])
def test_the_shader_measures_as_the_arithmetic_does(window, kind, params, spread):
    rng = np.random.default_rng(abs(hash((kind, params))) % 2 ** 32)
    points = rng.uniform(-spread, spread, (COUNT, 3))
    points[:8] = 0.0                                  # the centre, several times
    wanted = zones._distance(kind, params, points)  # noqa: SLF001 the arithmetic the shader is compared with
    found = _drawn(kind, params, points)
    assert (wanted < 0).any() and (wanted > 0).any()  # both sides of the surface
    assert found == pytest.approx(wanted, abs=2e-4)
