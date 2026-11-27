"""The history that finds the shapes that moved (:mod:`OpenGLContext.passes.webgpumotion`), with no device."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpumotion


def place(x, y=0.0, z=0.0):
    matrix = np.eye(4)
    matrix[3, :3] = (x, y, z)
    return matrix


CAMERA = place(0.0, 0.0, -10.0)
PROJECTION = np.diag([2.0, 2.0, -1.0, 0.0])


class Path(list):
    """What ``token_of`` is given: a list, which cannot key a table."""


def test_the_first_frame_has_nothing_that_moved():
    history = webgpumotion.ShapeHistory()
    found = history.step([object()], [place(1.0)], CAMERA, PROJECTION)
    assert found.rows == []


def test_a_shape_whose_transform_changed_has_moved_and_one_that_did_not_has_not():
    history = webgpumotion.ShapeHistory()
    still, mover = object(), object()
    history.step([still, mover], [place(0.0), place(1.0)], CAMERA, PROJECTION)
    found = history.step([still, mover], [place(0.0), place(1.5)], CAMERA, PROJECTION)
    assert found.rows == [1]


def test_the_previous_model_view_is_the_old_transform_through_the_old_camera():
    history = webgpumotion.ShapeHistory()
    mover = object()
    history.step([mover], [place(1.0)], CAMERA, PROJECTION)
    found = history.step([mover], [place(1.5)], place(0.0, 0.0, -12.0), 3.0 * PROJECTION)
    assert np.allclose(found.model_views[0], place(1.0) @ CAMERA)
    assert np.allclose(found.projection, PROJECTION)


def test_a_shape_that_was_not_drawn_in_the_frame_before_has_not_moved():
    history = webgpumotion.ShapeHistory()
    old, new = object(), object()
    history.step([old], [place(0.0)], CAMERA, PROJECTION)
    found = history.step([new, old], [place(5.0), place(2.0)], CAMERA, PROJECTION)
    assert found.rows == [1]


def test_shapes_found_by_their_tokens_when_the_order_changes():
    history = webgpumotion.ShapeHistory()
    first, second = object(), object()
    history.step([first, second], [place(0.0), place(1.0)], CAMERA, PROJECTION)
    found = history.step([second, first], [place(1.0), place(0.0)], CAMERA, PROJECTION)
    assert found.rows == []


def test_forgetting_leaves_nothing_to_compare_with():
    history = webgpumotion.ShapeHistory()
    mover = object()
    history.step([mover], [place(0.0)], CAMERA, PROJECTION)
    history.forget()
    assert history.step([mover], [place(1.0)], CAMERA, PROJECTION).rows == []


def test_a_path_is_given_one_token_for_as_long_as_it_lives():
    path = Path()
    assert webgpumotion.token_of(path) is webgpumotion.token_of(path)
    assert webgpumotion.token_of(Path()) is not webgpumotion.token_of(path)


def test_the_table_holds_the_two_projections_then_a_model_view_each():
    packed = webgpumotion.table(np.eye(4), 2.0 * np.eye(4), np.stack([place(1.0), place(2.0)]))
    held = np.frombuffer(packed, np.float32).reshape(-1, 4, 4)
    assert held.shape[0] == 4
    assert np.allclose(held[1], 2.0 * np.eye(4))
    assert held[3][3, 0] == pytest.approx(2.0)
