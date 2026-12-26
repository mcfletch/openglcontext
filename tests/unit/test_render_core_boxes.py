"""The native placing and culling of boxes (``native/render_core``) makes what the NumPy forms in ``webgpuscene`` and ``webgpushadow`` make."""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath, webgpuscene, webgpushadow
from tests.unit.requirednative import native_core

native_core()


@pytest.fixture
def numpy_only(monkeypatch):
    """Run a call with NumPy, for what the native form is compared with."""
    def run(call):
        monkeypatch.setattr(webgpuscene, 'NATIVE', None)
        try:
            return call()
        finally:
            monkeypatch.undo()
    return run


def places(seed, count):
    rng = np.random.default_rng(seed)
    return rng.normal(size=(count, 8, 3)) * 3.0, rng.normal(size=(count, 4, 4)) * 2.0


@pytest.mark.parametrize('count', [0, 1, 7, 500])
def test_boxes_one_each_are_placed_as_numpy_places_them(count, numpy_only):
    local, worlds = places(count, count)
    found = webgpuscene.world_corners(local, worlds)
    assert found.shape == (count, 8, 3)
    assert np.array_equal(found, numpy_only(lambda: webgpuscene.world_corners(local, worlds)))


def test_one_box_placed_at_many_worlds_is_placed_as_numpy_places_it(numpy_only):
    local, worlds = places(3, 40)
    found = webgpuscene.world_corners(local[0], worlds)
    assert np.array_equal(found, numpy_only(lambda: webgpuscene.world_corners(local[0], worlds)))


def test_boxes_that_are_not_numbers_are_placed_as_not_numbers():
    local, worlds = places(4, 5)
    local[2, 3, 1] = np.nan
    worlds[4, 0, 0] = np.inf
    found = webgpuscene.world_corners(local, worlds)
    assert np.isnan(found[2, 3]).any() and not np.isnan(found[0]).any()


def maps(seed, count):
    rng = np.random.default_rng(seed)
    views, projections = [], []
    for _ in range(count):
        eye = rng.uniform(-30, 30, 3)
        views.append(shadowmath.look_at_matrix(eye, rng.normal(size=3)))
        projections.append(shadowmath.perspective_matrix(float(rng.uniform(0.6, 1.4)), float(rng.uniform(1.0, 2.0)), 0.1, float(rng.uniform(100, 500))))
    return views, projections


@pytest.mark.parametrize('seed', range(6))
@pytest.mark.parametrize('count', [1, 3, 14])
def test_the_boxes_a_set_of_frusta_see_are_those_numpy_finds(seed, count, numpy_only):
    rng = np.random.default_rng(seed)
    centres = rng.uniform(-80, 80, (2000, 1, 3))
    boxes = centres + rng.uniform(-2, 2, (2000, 8, 3))
    views, projections = maps(seed, count)
    found = webgpushadow.inside_frusta(boxes, views, projections)
    wanted = numpy_only(lambda: webgpushadow.inside_frusta(boxes, views, projections))
    assert found.shape == (count, 2000) and found.dtype == bool
    assert found.any() and not found.all()
    assert np.array_equal(found, wanted)


def test_a_box_with_a_corner_that_is_not_a_number_is_kept_as_numpy_keeps_it(numpy_only):
    rng = np.random.default_rng(9)
    boxes = rng.uniform(-5, 5, (20, 8, 3))
    boxes[3, 2, 0] = np.nan
    views, projections = maps(9, 2)
    found = webgpushadow.inside_frusta(boxes, views, projections)
    assert np.array_equal(found, numpy_only(lambda: webgpushadow.inside_frusta(boxes, views, projections)))


class Spy:
    """The native module with its calls counted."""

    def __init__(self, native):
        self.native, self.calls = native, []

    def __getattr__(self, name):
        found = getattr(self.native, name)

        def call(*given):
            self.calls.append(name)
            return found(*given)
        return call


def test_the_native_loop_places_the_boxes_and_culls_them(monkeypatch):
    spy = Spy(webgpuscene.NATIVE)
    monkeypatch.setattr(webgpuscene, 'NATIVE', spy)
    local, worlds = places(1, 10)
    webgpuscene.world_corners(local, worlds)
    views, projections = maps(1, 2)
    webgpushadow.inside_frusta(local, views, projections)
    assert spy.calls == ['world_corners', 'boxes_inside']
