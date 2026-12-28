"""How much a frame of the device pass's reflections weighs against the frames before it (``ReflectionSettling``), counted without a device."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.passes.device.rayreflections import lit_by
from OpenGLContext.passes.reflectionsettling import CHANGING_FRAME, NEW_FRAME, SETTLED_FRAME, TRACED_MOVING_FRAME, ReflectionSettling

CAMERA = np.identity(4)


def moved(by):
    camera = np.identity(4)
    camera[3, 0] = by
    return camera


def test_a_view_that_moves_weighs_a_new_frame_enough_to_follow_it():
    settling = ReflectionSettling()
    weights = [settling.frame(moved(0.1 * number), 0) for number in range(40)]
    assert weights[-20:] == [TRACED_MOVING_FRAME] * 20


def test_traced_rays_are_averaged_over_more_frames_than_the_screen_space_trace_is():
    """A traced reflection is a sample of an estimate, which the screen-space march of a frame is not."""
    assert TRACED_MOVING_FRAME < NEW_FRAME


def test_a_still_view_averages_its_frames_evenly_down_to_the_least_weight():
    settling = ReflectionSettling()
    weights = [settling.frame(CAMERA, 0) for _ in range(100)]
    assert weights[0] == 1.0
    assert weights[19] == pytest.approx(0.05)
    assert weights[-1] == SETTLED_FRAME
    assert all(later <= earlier for earlier, later in zip(weights, weights[1:]))


def test_the_first_frames_of_a_view_are_averaged_evenly_whatever_it_does():
    """A view with no frames before it has no history to hold against: a moving camera and a changing world average as a still view does."""
    for frame_of in (lambda number: (CAMERA, 0), lambda number: (moved(0.1 * number), 0), lambda number: (CAMERA, number)):
        settling = ReflectionSettling()
        weights = [settling.frame(*frame_of(number)) for number in range(8)]
        assert weights == pytest.approx([1.0 / (number + 1) for number in range(8)])


def test_a_change_of_the_ray_scene_ends_a_still_view_and_holds_the_history_to_the_rays():
    settling = ReflectionSettling()
    for _ in range(50):
        settling.frame(CAMERA, 0)
    assert settling.still
    assert settling.frame(CAMERA, 1) == CHANGING_FRAME
    assert not settling.still


def test_a_move_starts_the_average_again():
    settling = ReflectionSettling()
    for _ in range(50):
        settling.frame(CAMERA, 0)
    assert settling.frame(moved(1.0), 0) == TRACED_MOVING_FRAME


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
    assert settling.frame(CAMERA, 0) == 1.0


def test_a_frame_with_no_ray_scene_to_tell_a_change_by_is_never_still():
    """The screen-space trace's frames: what moves on screen is not counted, so the history is always held to the rays."""
    settling = ReflectionSettling()
    for _ in range(50):
        settling.frame(CAMERA, None)
        assert not settling.still


def test_a_rough_surfaces_walked_rays_weigh_what_a_traced_ones_do():
    """Each is one sample of the lobe, so a moving view averages as many of them."""
    settling = ReflectionSettling()
    for number in range(40):
        settling.frame(moved(0.1 * number), None)
    assert settling.lobe_weight == TRACED_MOVING_FRAME
    for _ in range(40):
        settling.frame(moved(3.9), None)
    assert settling.lobe_weight == CHANGING_FRAME


def test_a_rough_surfaces_first_walked_rays_are_averaged_evenly():
    settling = ReflectionSettling()
    weights = []
    for number in range(8):
        settling.frame(moved(0.1 * number), None)
        weights.append(settling.lobe_weight)
    assert weights == pytest.approx([1.0 / (number + 1) for number in range(8)])
    settling.reset()
    assert settling.lobe_weight == 1.0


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
    for _ in range(50):
        settling.frame(camera, lit_by(traced))
    assert settling.still
    dimmed = lights.copy()
    dimmed[1, 4] = 0.5
    assert settling.frame(camera, lit_by(SimpleNamespace(rays=SimpleNamespace(version=3), light_rows=dimmed))) == CHANGING_FRAME
    assert not settling.still
    assert lit_by(SimpleNamespace(rays=SimpleNamespace(version=3), light_rows=None)) == (3, None)


def test_a_still_camera_over_a_world_that_changes_every_frame_averages_down_to_the_changing_weight():
    """Cars driving through the ray scene change its version each frame, so a view of the road never counts as still."""
    settling = ReflectionSettling()
    weights = [settling.frame(CAMERA, number) for number in range(100)]
    assert weights[-1] == CHANGING_FRAME
    assert all(later <= earlier for earlier, later in zip(weights, weights[1:]))
    assert not settling.still


def test_the_changing_weight_is_between_a_moving_views_and_a_still_ones():
    assert SETTLED_FRAME < CHANGING_FRAME < TRACED_MOVING_FRAME


def test_a_camera_that_moves_weighs_the_moving_weight_in_a_world_that_changes_too():
    settling = ReflectionSettling()
    for number in range(50):
        settling.frame(CAMERA, number)
    assert settling.frame(moved(1.0), 50) == TRACED_MOVING_FRAME
    assert settling.frame(moved(2.0), 51) == TRACED_MOVING_FRAME


def test_a_camera_that_stops_in_a_changing_world_starts_its_average_again():
    settling = ReflectionSettling()
    for number in range(50):
        settling.frame(CAMERA, number)
    settling.frame(moved(1.0), 50)
    weights = [settling.frame(moved(1.0), 51 + number) for number in range(40)]
    assert weights[0] == TRACED_MOVING_FRAME
    assert weights[-1] == CHANGING_FRAME


def world_lights():
    """A point light, a directional one and a spot, as rows of the light buffer in world space."""
    from OpenGLContext.passes.device import lighttiles
    rows = np.zeros((3, lighttiles.ROW_FLOATS), dtype=np.float64)
    rows[:, lighttiles.INTENSITY] = (1.0, 2.0, 3.0)
    rows[:, lighttiles.COLOUR] = 1.0
    rows[0, lighttiles.POSITION] = (1.0, 2.0, 3.0)
    rows[1, lighttiles.KIND] = 1
    rows[1, lighttiles.POSITION] = (0.0, 1.0, 0.0)
    rows[2, lighttiles.POSITION] = (-4.0, 1.0, 2.0)
    rows[2, lighttiles.DIRECTION] = (0.0, 0.0, -1.0)
    return rows


def seen_from(rows, model_view):
    """``rows`` with the positions and directions in the eye space of the row-vector world-to-eye ``model_view``, as float32 like the light buffer."""
    from OpenGLContext.passes.device import lighttiles
    eye = rows.copy()
    for at in range(len(rows)):
        homogeneous = 0.0 if rows[at, lighttiles.KIND] == 1 else 1.0
        eye[at, lighttiles.POSITION] = (np.append(rows[at, lighttiles.POSITION], homogeneous) @ model_view)[:3]
        eye[at, lighttiles.DIRECTION] = (np.append(rows[at, lighttiles.DIRECTION], 0.0) @ model_view)[:3]
    return eye.astype(np.float32)


def looking(yaw, at):
    """The row-vector world-to-eye matrix of a camera at ``at`` turned ``yaw`` radians about the vertical."""
    cosine, sine = np.cos(yaw), np.sin(yaw)
    turn = np.array([[cosine, 0.0, -sine, 0.0], [0.0, 1.0, 0.0, 0.0], [sine, 0.0, cosine, 0.0], [0.0, 0.0, 0.0, 1.0]])
    move = np.identity(4)
    move[3, :3] = -np.asarray(at, dtype=np.float64)
    return move @ turn


def traced_of(rows):
    return SimpleNamespace(rays=SimpleNamespace(version=3), light_rows=rows)


def test_the_lights_of_a_frame_are_equal_from_every_camera_that_sees_the_same_lights():
    """A light's row holds its place in the eye, so a camera that moves rewrites every row; the lights have not changed."""
    rows = world_lights()
    first, second = looking(0.0, (0.0, 1.0, 0.0)), looking(0.4, (0.3, 1.0, -0.2))
    one, other = seen_from(rows, first), seen_from(rows, second)
    assert not np.allclose(one, other)
    assert lit_by(traced_of(one), np.linalg.inv(first)) == lit_by(traced_of(other), np.linalg.inv(second))
    assert hash(lit_by(traced_of(one), np.linalg.inv(first))) == hash(lit_by(traced_of(other), np.linalg.inv(second)))


@pytest.mark.parametrize('change', ['moved', 'dimmed', 'turned', 'added'])
def test_the_lights_of_a_frame_differ_where_a_light_changes(change):
    from OpenGLContext.passes.device import lighttiles
    rows, camera = world_lights(), looking(0.2, (0.0, 1.0, 0.0))
    altered = rows.copy()
    if change == 'moved':
        altered[0, lighttiles.POSITION] += (0.5, 0.0, 0.0)
    elif change == 'dimmed':
        altered[1, lighttiles.INTENSITY] = 1.5
    elif change == 'turned':
        altered[2, lighttiles.DIRECTION] = (0.0, -1.0, 0.0)
    else:
        altered = np.concatenate([altered, altered[:1]])
    eye_to_world = np.linalg.inv(camera)
    assert lit_by(traced_of(seen_from(rows, camera)), eye_to_world) != lit_by(traced_of(seen_from(altered, camera)), eye_to_world)


def test_what_a_view_is_lit_by_is_the_same_while_its_camera_moves_over_lights_that_stay():
    rows = world_lights()
    first, second = looking(0.0, (0.0, 1.0, 0.0)), looking(0.4, (0.3, 1.0, -0.2))
    before = (b'window', lit_by(traced_of(seen_from(rows, first)), np.linalg.inv(first)))
    after = (b'window', lit_by(traced_of(seen_from(rows, second)), np.linalg.inv(second)))
    assert before == after


def test_a_move_over_an_unchanged_world_is_told_from_a_change_of_the_world():
    settling = ReflectionSettling()
    settling.frame(CAMERA, 0)
    settling.frame(moved(1.0), 0)
    assert settling.anchored
    settling.frame(moved(2.0), 1)
    assert not settling.anchored
    settling.frame(moved(2.0), 1)
    assert settling.still and not settling.anchored
    settling.frame(moved(3.0), None)
    assert not settling.anchored


def test_a_still_camera_averages_screen_space_rays_over_frames():
    """With no ray scene, a camera that stays weighs each frame less, down to the changing view's least."""
    settling = ReflectionSettling()
    weights = [settling.frame(CAMERA, None) for _ in range(40)]
    assert weights[1] == 0.5
    assert weights[9] == pytest.approx(0.1)
    assert weights[-1] == CHANGING_FRAME
    assert settling.wanted == 0
    assert settling.frame(moved(1.0), None) == NEW_FRAME
    assert settling.wanted > 0
