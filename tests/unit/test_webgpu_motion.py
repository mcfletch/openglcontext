"""The history that finds the shapes that moved (:mod:`OpenGLContext.passes.device.motionbuffers`), with no device."""
import numpy as np
import pytest

from OpenGLContext.passes.device import motionbuffers


def place(x, y=0.0, z=0.0):
    matrix = np.eye(4)
    matrix[3, :3] = (x, y, z)
    return matrix


CAMERA = place(0.0, 0.0, -10.0)
PROJECTION = np.diag([2.0, 2.0, -1.0, 0.0])


class Path(list):
    """What ``token_of`` is given: a list, which cannot key a table."""


def test_the_first_frame_has_nothing_that_moved():
    history = motionbuffers.ShapeHistory()
    found = history.step([object()], [place(1.0)], CAMERA, PROJECTION)
    assert found.rows == []


def test_a_shape_whose_transform_changed_has_moved_and_one_that_did_not_has_not():
    history = motionbuffers.ShapeHistory()
    still, mover = object(), object()
    history.step([still, mover], [place(0.0), place(1.0)], CAMERA, PROJECTION)
    found = history.step([still, mover], [place(0.0), place(1.5)], CAMERA, PROJECTION)
    assert found.rows == [1]


def test_a_shape_put_far_from_where_it_was_has_no_motion_and_one_that_walked_has():
    history = motionbuffers.ShapeHistory()
    placed, walker = object(), object()
    history.step([placed, walker], [place(0.0), place(0.0)], CAMERA, PROJECTION)
    found = history.step([placed, walker], [place(100.0), place(1.5)], CAMERA, PROJECTION)
    assert found.rows == [1]
    assert np.allclose(found.then[0], place(100.0))


def test_the_previous_model_view_is_the_old_transform_through_the_old_camera():
    history = motionbuffers.ShapeHistory()
    mover = object()
    history.step([mover], [place(1.0)], CAMERA, PROJECTION)
    found = history.step([mover], [place(1.5)], place(0.0, 0.0, -12.0), 3.0 * PROJECTION)
    assert np.allclose(found.model_views[0], place(1.0) @ CAMERA)
    assert np.allclose(found.projection, PROJECTION)


def test_a_shape_that_was_not_drawn_in_the_frame_before_has_not_moved():
    history = motionbuffers.ShapeHistory()
    old, new = object(), object()
    history.step([old], [place(0.0)], CAMERA, PROJECTION)
    found = history.step([new, old], [place(5.0), place(2.0)], CAMERA, PROJECTION)
    assert found.rows == [1]


def test_shapes_found_by_their_tokens_when_the_order_changes():
    history = motionbuffers.ShapeHistory()
    first, second = object(), object()
    history.step([first, second], [place(0.0), place(1.0)], CAMERA, PROJECTION)
    found = history.step([second, first], [place(1.0), place(0.0)], CAMERA, PROJECTION)
    assert found.rows == []


def test_forgetting_leaves_nothing_to_compare_with():
    history = motionbuffers.ShapeHistory()
    mover = object()
    history.step([mover], [place(0.0)], CAMERA, PROJECTION)
    history.forget()
    assert history.step([mover], [place(1.0)], CAMERA, PROJECTION).rows == []


def test_a_path_is_given_one_token_for_as_long_as_it_lives():
    path = Path()
    assert motionbuffers.token_of(path) is motionbuffers.token_of(path)
    assert motionbuffers.token_of(Path()) is not motionbuffers.token_of(path)


def test_the_table_holds_the_two_projections_then_a_model_view_each():
    packed = motionbuffers.table(np.eye(4), 2.0 * np.eye(4), np.stack([place(1.0), place(2.0)]))
    held = np.frombuffer(packed, np.float32).reshape(-1, 4, 4)
    assert held.shape[0] == 4
    assert np.allclose(held[1], 2.0 * np.eye(4))
    assert held[3][3, 0] == pytest.approx(2.0)


def test_a_shape_whose_pose_changed_on_a_transform_that_stood_still_has_moved():
    history = motionbuffers.ShapeHistory()
    posed, held = object(), object()
    history.step([posed, held], [place(0.0), place(1.0)], CAMERA, PROJECTION, poses=[3, 7])
    found = history.step([posed, held], [place(0.0), place(1.0)], CAMERA, PROJECTION, poses=[4, 7])
    assert found.rows == [0]
    assert np.allclose(found.model_views[0], place(0.0) @ CAMERA)


def test_a_pose_that_is_the_same_object_is_not_a_change_and_a_new_object_is():
    history = motionbuffers.ShapeHistory()
    figure = object()
    stamp = object()
    history.step([figure], [place(0.0)], CAMERA, PROJECTION, poses=[stamp])
    assert history.step([figure], [place(0.0)], CAMERA, PROJECTION, poses=[stamp]).rows == []
    assert history.step([figure], [place(0.0)], CAMERA, PROJECTION, poses=[object()]).rows == [0]


def test_each_row_is_flagged_and_has_the_transform_it_had_and_the_camera_of_the_frame_before():
    history = motionbuffers.ShapeHistory()
    still, mover = object(), object()
    history.step([still, mover], [place(0.0), place(1.0)], CAMERA, PROJECTION)
    found = history.step([still, mover], [place(0.0), place(1.5)], place(0.0, 0.0, -12.0), PROJECTION)
    assert list(found.changed) == [False, True]
    assert np.allclose(found.then, [place(0.0), place(1.0)])
    assert np.allclose(found.camera, CAMERA)


def test_a_row_not_drawn_in_the_frame_before_has_its_current_transform_as_the_one_it_had():
    history = motionbuffers.ShapeHistory()
    old, new = object(), object()
    history.step([old], [place(0.0)], CAMERA, PROJECTION)
    found = history.step([new, old], [place(5.0), place(2.0)], CAMERA, PROJECTION)
    assert list(found.changed) == [False, True]
    assert np.allclose(found.then, [place(5.0), place(0.0)])


def test_the_first_frame_has_no_rows_flagged():
    found = motionbuffers.ShapeHistory().step([object()], [place(1.0)], CAMERA, PROJECTION)
    assert len(found.changed) == 0


def test_the_matrices_of_an_instanced_draws_instances_are_each_shape_before_through_the_camera_before():
    first, second = place(1.0), place(2.0)
    movers = motionbuffers.Movers([object(), object()], np.stack([first, second]), [None, None])
    made = motionbuffers.instance_matrices(movers, np.stack([place(0.5), place(1.5)]), CAMERA)
    assert made.shape == (2, 4, 4)
    assert np.allclose(made[0], place(0.5) @ CAMERA)
    assert np.allclose(made[1], place(1.5) @ CAMERA)


def test_a_shape_of_placements_has_an_instance_for_each_placed_in_the_shapes_model_view_before():
    movers = motionbuffers.Movers([object(), object()], np.stack([place(0.0), place(0.0)]), [None, None],
                                  placements=[None, np.stack([place(0.0, 1.0), place(0.0, 2.0)])])
    made = motionbuffers.instance_matrices(movers, np.stack([place(0.5), place(1.5)]), CAMERA)
    assert made.shape == (3, 4, 4)
    assert np.allclose(made[0], place(0.5) @ CAMERA)
    assert np.allclose(made[2], place(0.0, 2.0) @ place(1.5) @ CAMERA)
    assert len(movers) == 3


def test_the_table_of_an_instanced_draws_matrices_is_float32_in_the_order_of_the_records():
    movers = motionbuffers.Movers([object()], np.stack([place(1.0)]), [None])
    packed = motionbuffers.instance_bytes(movers, np.stack([place(1.0)]), CAMERA)
    assert np.frombuffer(packed, np.float32).reshape(-1, 4, 4).shape == (1, 4, 4)


def test_a_draw_made_again_has_every_field_of_the_first_and_is_changed_on_its_own():
    from OpenGLContext.passes.device.framedraws import Draw

    draw = Draw(None, b'block', None, 'back', 'ccw', False, 2.0)
    draw.prepassed, draw.instances = True, 7
    made = draw.again()
    assert made is not draw and type(made) is Draw and vars(made) == vars(draw)
    made.prepassed = False
    assert draw.prepassed
