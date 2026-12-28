"""The modelview each shape had a frame ago (no GL)."""
import numpy as np
import pytest

from OpenGLContext.passes.motionhistory import MotionHistory


def moved(x):
    matrix = np.identity(4, np.float32)
    matrix[3, 0] = x
    return matrix


def test_a_shape_seen_for_the_first_time_has_not_moved():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    assert np.array_equal(history.previous_of('a', moved(2.0)), moved(2.0))


def test_the_next_frame_is_given_the_matrix_of_the_one_before():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous_of('a', moved(1.0))
    history.begin_frame(np.identity(4))
    assert history.previous_of('a', moved(3.0))[3, 0] == pytest.approx(1.0)


def test_a_shape_the_frame_before_did_not_draw_has_not_moved():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous_of('a', moved(1.0))
    history.begin_frame(np.identity(4))
    history.begin_frame(np.identity(4))
    assert history.previous_of('a', moved(5.0))[3, 0] == pytest.approx(5.0)


def test_several_shapes_are_looked_up_together_by_their_keys():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous(['a', 'b'], np.stack([moved(1.0), moved(10.0)]))
    history.begin_frame(np.identity(4))
    result = history.previous(['b', 'a', 'c'], np.stack([moved(11.0), moved(2.0), moved(7.0)]))
    assert result[:, 3, 0] == pytest.approx([10.0, 1.0, 7.0])


def test_the_projection_of_the_frame_before_is_kept_and_the_first_frame_has_its_own():
    history = MotionHistory()
    first, second = np.identity(4), np.diag([2.0, 2.0, 1.0, 1.0])
    history.begin_frame(first)
    assert np.array_equal(history.previous_projection, first)
    history.begin_frame(second)
    assert np.array_equal(history.previous_projection, first)
    assert np.array_equal(history.projection, second)


def test_the_matrices_given_are_not_changed():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous_of('a', moved(1.0))
    history.begin_frame(np.identity(4))
    given = moved(4.0)
    history.previous_of('a', given)
    assert given[3, 0] == 4.0


class TestWhetherAnythingMovedOnItsOwn:
    def history_with_camera(self, views):
        history = MotionHistory()
        return history, views

    def drawn(self, history, view, model):
        """One frame with the camera ``view`` and a shape at ``model`` (row-vector matrices), after ``begin_frame``."""
        history.begin_frame(np.identity(4), view)
        history.previous(['shape'], (model @ view)[None])

    def test_a_still_shape_under_a_still_camera_has_not_moved(self):
        history = MotionHistory()
        view = np.identity(4)
        for _ in range(3):
            self.drawn(history, view, np.identity(4))
        assert not history.moved
        assert not history.moved_before

    def test_a_moving_camera_over_a_still_shape_is_not_the_shape_moving(self):
        history = MotionHistory()
        for step in range(4):
            view = np.identity(4)
            view[3, 0] = -0.5 * step
            self.drawn(history, view, np.identity(4))
        assert not history.moved
        assert not history.moved_before

    def test_a_shape_that_moves_has_moved_and_the_next_frame_knows_it(self):
        history = MotionHistory()
        view = np.identity(4)
        for step in range(3):
            model = np.identity(4)
            model[3, 0] = 0.5 * step
            self.drawn(history, view, model)
        assert history.moved
        model = np.identity(4)
        model[3, 0] = 1.5
        self.drawn(history, view, model)
        assert history.moved_before

    def test_a_shape_seen_for_the_first_time_has_not_moved(self):
        history = MotionHistory()
        self.drawn(history, np.identity(4), np.identity(4))
        assert not history.moved


def sets(*xs):
    return np.stack([moved(x) for x in xs])


def test_a_placement_set_is_given_the_placements_of_the_frame_before():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous_placements('a', sets(1.0, 2.0))
    history.begin_frame(np.identity(4))
    before = history.previous_placements('a', sets(1.5, 2.5))
    assert before[:, 3, 0].tolist() == [1.0, 2.0]


def test_a_placement_set_seen_for_the_first_time_has_not_moved():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    assert np.array_equal(history.previous_placements('a', sets(1.0, 2.0)), sets(1.0, 2.0))
    assert not history.moved


def test_a_placement_set_of_another_count_starts_its_history_again():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous_placements('a', sets(1.0, 2.0))
    history.begin_frame(np.identity(4))
    assert np.array_equal(history.previous_placements('a', sets(1.0, 2.0, 3.0)), sets(1.0, 2.0, 3.0))
    assert not history.moved
    history.begin_frame(np.identity(4))
    assert history.previous_placements('a', sets(1.5, 2.5, 3.5))[:, 3, 0].tolist() == [1.0, 2.0, 3.0]


def test_a_placement_that_moved_within_its_set_is_a_shape_that_moved_on_its_own():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous_placements('a', sets(1.0, 2.0))
    history.begin_frame(np.identity(4))
    history.previous_placements('a', sets(1.0, 2.0))
    assert not history.moved
    history.begin_frame(np.identity(4))
    history.previous_placements('a', sets(1.0, 2.5))
    assert history.moved


def test_the_placements_kept_are_a_copy_that_a_change_in_place_does_not_reach():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    held = sets(1.0, 2.0)
    history.previous_placements('a', held)
    held[:, 3, 0] += 1.0
    history.begin_frame(np.identity(4))
    assert history.previous_placements('a', held)[:, 3, 0].tolist() == [1.0, 2.0]


def test_asked_in_several_calls_a_frame_is_found_by_key_in_the_next():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous(['a', 'b'], np.stack([moved(1.0), moved(2.0)]))
    history.previous(['c'], moved(3.0)[None])
    history.begin_frame(np.identity(4))
    result = history.previous(['c', 'a', 'b'], np.stack([moved(30.0), moved(10.0), moved(20.0)]))
    assert result[:, 3, 0] == pytest.approx([3.0, 1.0, 2.0])


def test_a_key_asked_twice_in_a_frame_is_remembered_by_its_last_matrix():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    history.previous(['a'], moved(1.0)[None])
    history.previous(['a'], moved(4.0)[None])
    history.begin_frame(np.identity(4))
    assert history.previous_of('a', moved(9.0))[3, 0] == pytest.approx(4.0)


def test_a_matrix_the_caller_changes_after_asking_is_remembered_as_it_was():
    history = MotionHistory()
    history.begin_frame(np.identity(4))
    now = np.stack([moved(1.0)])
    answered = history.previous(['a'], now)
    now[:] = moved(99.0)
    answered[:] = moved(77.0)
    history.begin_frame(np.identity(4))
    assert history.previous_of('a', moved(5.0))[3, 0] == pytest.approx(1.0)
