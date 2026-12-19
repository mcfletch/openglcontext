"""How much a frame of the device pass's reflections weighs against the frames before it (``ReflectionSettling``), counted without a device."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.passes.screenspacereflections import NEW_FRAME
from OpenGLContext.passes.webgpurayreflections import lit_by
from OpenGLContext.passes.webgpureflections import SETTLED_FRAME, ReflectionSettling

CAMERA = np.identity(4)


def moved(by):
    camera = np.identity(4)
    camera[3, 0] = by
    return camera


def test_a_view_that_moves_weighs_a_new_frame_enough_to_follow_it():
    settling = ReflectionSettling()
    weights = [settling.frame(moved(0.1 * number), 0) for number in range(10)]
    assert weights == [NEW_FRAME] * 10


def test_a_still_view_averages_its_frames_evenly_down_to_the_least_weight():
    settling = ReflectionSettling()
    weights = [settling.frame(CAMERA, 0) for _ in range(100)]
    assert weights[0] == NEW_FRAME
    assert weights[9] == pytest.approx(0.1)
    assert weights[-1] == SETTLED_FRAME
    assert all(later <= earlier for earlier, later in zip(weights, weights[1:]))


def test_the_first_frames_of_a_still_view_weigh_no_more_than_a_moving_ones():
    settling = ReflectionSettling()
    assert max(settling.frame(CAMERA, 0) for _ in range(5)) == NEW_FRAME


def test_a_change_of_the_ray_scene_starts_the_average_again():
    settling = ReflectionSettling()
    for _ in range(50):
        settling.frame(CAMERA, 0)
    assert settling.frame(CAMERA, 1) == NEW_FRAME
    assert settling.frame(CAMERA, 1) == NEW_FRAME


def test_a_move_starts_the_average_again():
    settling = ReflectionSettling()
    for _ in range(50):
        settling.frame(CAMERA, 0)
    assert settling.frame(moved(1.0), 0) == NEW_FRAME


def test_a_still_view_wants_frames_until_a_new_one_weighs_the_least():
    settling = ReflectionSettling()
    assert settling.wanted == 0
    settling.frame(CAMERA, 0)
    assert settling.wanted > 0
    count = 1
    while settling.wanted:
        weight = settling.frame(CAMERA, 0)
        count += 1
        assert count < 1000
    assert weight == SETTLED_FRAME
    assert settling.frame(CAMERA, 0) == SETTLED_FRAME


def test_a_move_wants_the_frames_again():
    settling = ReflectionSettling()
    while settling.wanted:
        settling.frame(CAMERA, 0)
    settling.frame(moved(1.0), 0)
    assert settling.wanted > 0


def test_reset_forgets_the_view():
    settling = ReflectionSettling()
    for _ in range(50):
        settling.frame(CAMERA, 0)
    settling.reset()
    assert settling.frame(CAMERA, 0) == NEW_FRAME


def test_a_frame_with_no_ray_scene_to_tell_a_change_by_is_never_still():
    """The screen-space trace's frames: what moves on screen is not counted, so each weighs as a moving view's and wants nothing more."""
    settling = ReflectionSettling()
    weights = [settling.frame(CAMERA, None) for _ in range(50)]
    assert weights == [NEW_FRAME] * 50
    assert not settling.still
    assert settling.wanted == 0


def test_a_view_is_still_from_its_second_frame_alike():
    settling = ReflectionSettling()
    settling.frame(CAMERA, 0)
    assert not settling.still
    settling.frame(CAMERA, 0)
    assert settling.still
    settling.frame(moved(1.0), 0)
    assert not settling.still


def test_a_change_of_the_lights_starts_a_still_view_again() -> None:
    lights = np.zeros((2, 16), dtype=np.float32)
    traced = SimpleNamespace(rays=SimpleNamespace(version=3), light_rows=lights)
    settling = ReflectionSettling()
    camera = np.identity(4)
    for _ in range(5):
        settling.frame(camera, lit_by(traced))
    assert settling.still
    dimmed = lights.copy()
    dimmed[1, 4] = 0.5
    assert settling.frame(camera, lit_by(SimpleNamespace(rays=SimpleNamespace(version=3), light_rows=dimmed))) == NEW_FRAME
    assert not settling.still
    assert lit_by(SimpleNamespace(rays=SimpleNamespace(version=3), light_rows=None)) == (3, None)
