"""The native fit of a directional light's cascades (``native/render_core``) makes what ``shadowmath``'s NumPy fit makes."""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath
from tests.unit.requirednative import native_core

native_core()


@pytest.fixture
def numpy_fit(monkeypatch):
    """The fit with NumPy, for what the native one is compared with."""
    def fit(call):
        monkeypatch.setattr(shadowmath, 'NATIVE', None)
        try:
            return call()
        finally:
            monkeypatch.undo()
    return fit


def camera(seed):
    rng = np.random.default_rng(seed)
    eye = rng.uniform(-50, 50, 3)
    direction = rng.normal(size=3)
    view = shadowmath.look_at_matrix(eye, direction)
    projection = shadowmath.perspective_matrix(float(rng.uniform(0.6, 1.4)), float(rng.uniform(1.0, 2.0)), 0.1, float(rng.uniform(200, 2000)))
    return view, projection, rng


@pytest.mark.parametrize('seed', range(8))
def test_the_corners_of_a_slice_are_those_numpy_finds(seed, numpy_fit):
    view, projection, _rng = camera(seed)
    near, far = shadowmath.depth01(projection, 3.0), shadowmath.depth01(projection, 120.0)
    found = shadowmath.frustum_corners_world(view, projection, near, far)
    wanted = numpy_fit(lambda: shadowmath.frustum_corners_world(view, projection, near, far))
    assert found.shape == (8, 3)
    assert np.allclose(found, wanted, rtol=1e-9, atol=1e-7)


@pytest.mark.parametrize('seed', range(12))
@pytest.mark.parametrize('snap', [0, 2048])
@pytest.mark.parametrize('boxes', [False, True])
def test_a_cascade_is_the_one_numpy_fits(seed, snap, boxes, numpy_fit):
    view, projection, rng = camera(seed)
    corners = shadowmath.frustum_corners_world(view, projection, shadowmath.depth01(projection, 2.0), shadowmath.depth01(projection, 60.0))
    light = rng.normal(size=3)
    casters = None
    if boxes:
        low = rng.uniform(-80, 80, (30, 1, 3))
        casters = np.where(shadowmath._CORNER_ENDS, low + rng.uniform(0.5, 10, (30, 1, 3)), low)
    found = shadowmath.directional_cascade(light, corners, texel_snap=snap, caster_bounds=casters)
    wanted = numpy_fit(lambda: shadowmath.directional_cascade(light, corners, texel_snap=snap, caster_bounds=casters))
    for made, held in zip(found, wanted, strict=True):
        assert made.dtype == np.float32 and made.shape == (4, 4)
        assert np.allclose(made, held, rtol=2e-5, atol=2e-5), (made, held)


def test_a_light_straight_down_is_fitted_as_numpy_fits_it(numpy_fit):
    view, projection, _rng = camera(3)
    corners = shadowmath.frustum_corners_world(view, projection, 0.0, 0.5)
    light = (0.0, -1.0, 0.0)
    found = shadowmath.directional_cascade(light, corners, texel_snap=1024)
    wanted = numpy_fit(lambda: shadowmath.directional_cascade(light, corners, texel_snap=1024))
    for made, held in zip(found, wanted, strict=True):
        assert np.allclose(made, held, rtol=2e-5, atol=2e-5)


def test_a_singular_camera_has_no_corners_and_numpy_answers(numpy_fit):
    view, projection = np.zeros((4, 4)), np.zeros((4, 4))
    with pytest.raises(np.linalg.LinAlgError):
        shadowmath.frustum_corners_world(view, projection, 0.0, 1.0)
