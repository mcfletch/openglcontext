"""Figures that walk along lines: where they are, which way they face, how fast their feet go, how they pass.

Pure numpy, no GL: :class:`Route` is a line on the ground and :class:`Walkers` the state of every figure on one, so a test
steps them frame by frame and reads the arrays.
"""
import math

import numpy as np
import pytest

from OpenGLContext import entropy
from OpenGLContext.character.routes import TURNING, WAITING, WALKING, Route, Walkers
from OpenGLContext.scenegraph.roadcourse import RoadCourse

DT = 1 / 60.0


@pytest.fixture(autouse=True)
def seeded():
    entropy.reseed(7)
    yield
    entropy.forget()


def straight(length=20.0, ends='return'):
    return Route([(0.0, 0.0), (0.0, length)], ends=ends)


def run(walkers, seconds, dt=DT):
    for _ in range(int(round(seconds / dt))):
        walkers.step(dt)


class TestARoute:

    def test_its_length_is_the_sum_of_its_segments(self):
        route = Route([(0, 0), (3, 0), (3, 4)])
        assert route.length == pytest.approx(7.0)

    def test_a_closed_route_counts_the_segment_back_to_the_start(self):
        route = Route([(0, 0), (3, 0), (3, 4)], closed=True)
        assert route.length == pytest.approx(12.0)

    def test_it_reads_the_ground_from_the_x_and_z_of_three_columns(self):
        route = Route([(1, 9, 2), (4, 9, 2)])
        assert np.allclose(route.points, [(1, 2), (4, 2)]) and route.length == pytest.approx(3.0)

    def test_a_road_course_makes_a_route(self):
        course = RoadCourse(np.array([(0, 0, 0), (0, 0, 10), (5, 0, 10)], 'f8'), closed=True)
        route = Route.from_course(course)
        assert route.closed and route.length == pytest.approx(course.length)

    def test_a_route_of_one_point_is_refused(self):
        with pytest.raises(ValueError):
            Route([(0, 0)])

    def test_sampling_gives_the_place_and_the_heading_measured_from_plus_z(self):
        route = Route([(0, 0), (0, 10), (10, 10)])
        place, heading = route.sample(np.array([5.0, 15.0]))
        assert np.allclose(place, [(0, 5), (5, 10)])
        assert heading == pytest.approx([0.0, math.pi / 2])

    def test_a_station_past_the_end_stays_on_an_open_route_and_wraps_on_a_closed_one(self):
        open_route = Route([(0, 0), (0, 10)])
        closed = Route([(0, 0), (10, 0), (10, 10), (0, 10)], closed=True)
        assert np.allclose(open_route.sample(np.array([14.0, -3.0]))[0], [(0, 10), (0, 0)])
        assert np.allclose(closed.sample(np.array([45.0]))[0], [(5, 0)])

    def test_rounding_cuts_each_corner_with_an_arc_inside_the_corner(self):
        sharp = Route([(0, 0), (0, 10), (10, 10)])
        round_ = Route.rounded([(0, 0), (0, 10), (10, 10)], radius=2.0)
        assert round_.length < sharp.length
        place, _heading = round_.sample(np.linspace(0, round_.length, 200))
        corner = np.hypot(place[:, 0], place[:, 1] - 10.0).min()
        assert corner == pytest.approx(2.0 * (math.sqrt(2.0) - 1.0), abs=0.02), 'the arc passes the corner at the fillet\'s distance'

    def test_the_heading_turns_through_a_rounded_corner_without_a_jump(self):
        route = Route.rounded([(0, 0), (0, 10), (10, 10)], radius=2.0)
        _place, heading = route.sample(np.linspace(0, route.length, 400))
        assert np.abs(np.diff(heading)).max() < 0.1

    def test_the_nearest_station_and_how_far_off_the_line(self):
        route = Route([(0, 0), (0, 10)])
        station, off = route.nearest((2.0, 4.0))
        assert station == pytest.approx(4.0) and off == pytest.approx(-2.0), 'left of a route going toward +z is +x'

    def test_the_clearance_is_the_least_distance_to_any_disc(self):
        route = Route([(0, 0), (0, 10)])
        assert route.clearance([(3.0, 5.0, 0.5), (-4.0, 1.0, 1.0)]) == pytest.approx(2.5)
        assert route.clearance([]) == np.inf


class TestWalkers:

    def test_a_walker_starts_where_it_is_put_facing_along_the_route(self):
        walkers = Walkers([straight()])
        walkers.add(0, 3.0)
        walkers.step(0.0)
        assert np.allclose(walkers.position, [(0.0, 3.0)]) and walkers.heading[0] == pytest.approx(0.0)

    def test_the_walker_is_given_its_row_and_the_row_does_not_move(self):
        walkers = Walkers([straight()])
        rows = [walkers.add(0, float(s)) for s in (1, 2, 3)]
        assert rows == [0, 1, 2] and len(walkers) == 3

    def test_a_walker_travels_at_its_pace_once_its_stride_has_come_in(self):
        walkers = Walkers([straight(100.0)])
        walkers.add(0, 0.0, pace=1.4)
        run(walkers, 2.0)
        before = walkers.position[0, 1]
        run(walkers, 4.0)
        assert (walkers.position[0, 1] - before) / 4.0 == pytest.approx(1.4, rel=0.01)

    def test_a_walker_whose_pace_is_zero_stays_put_with_no_walk_weight(self):
        walkers = Walkers([straight(100.0)])
        walkers.add(0, 5.0, pace=1.4)
        run(walkers, 2.0)
        walkers.pace[:] = 0.0
        stopped = walkers.position[0].copy()
        run(walkers, 3.0)
        assert walkers.moving[0] == pytest.approx(0.0, abs=1e-6)
        assert walkers.speed[0] == 0.0 and np.allclose(walkers.position[0], stopped, atol=0.5)

    def test_the_ground_speed_is_pace_times_the_walk_weight_at_every_step(self):
        """The feet carry ``pace * moving`` under the body, so the body must move at exactly that."""
        walkers = Walkers([straight(100.0)])
        walkers.add(0, 0.0, pace=1.3)
        walkers.step(0.0)
        for _ in range(240):
            last = walkers.position[0].copy()
            walkers.step(DT)
            moved = float(np.hypot(*(walkers.position[0] - last))) / DT
            assert moved == pytest.approx(float(walkers.speed[0]), abs=1e-6)
            assert walkers.speed[0] == pytest.approx(1.3 * walkers.moving[0], abs=1e-9)

    def test_a_walker_going_the_other_way_faces_the_other_way(self):
        walkers = Walkers([straight()])
        walkers.add(0, 10.0, direction=-1)
        walkers.step(0.0)
        assert abs(walkers.heading[0]) == pytest.approx(math.pi)

    def test_a_walker_on_a_closed_route_goes_round_for_ever(self):
        loop = Route([(0, 0), (10, 0), (10, 10), (0, 10)], closed=True)
        walkers = Walkers([loop])
        walkers.add(0, 0.0, pace=2.0)
        run(walkers, 60.0)
        assert walkers.state[0] == WALKING
        assert 0.0 <= walkers.station[0] < loop.length

    def test_at_the_end_of_an_open_route_it_waits_turns_and_walks_back(self):
        walkers = Walkers([straight(10.0)], pause=(1.0, 1.0))
        walkers.add(0, 8.0, pace=2.0)
        seen = set()
        for _ in range(60 * 7):
            walkers.step(DT)
            seen.add(int(walkers.state[0]))
        assert seen == {WALKING, WAITING, TURNING}
        assert walkers.direction[0] == -1
        assert walkers.position[0, 1] < 10.0

    def test_it_stands_at_the_end_for_its_pause_and_does_not_leave_the_route(self):
        walkers = Walkers([straight(10.0)], pause=(2.0, 2.0))
        walkers.add(0, 9.0, pace=2.0)
        top = 0.0
        for _ in range(60 * 20):
            walkers.step(DT)
            top = max(top, float(walkers.position[0, 1]))
        assert top == pytest.approx(10.0, abs=1e-6)

    def test_the_turn_at_the_end_is_at_the_turn_rate_and_ends_facing_back(self):
        walkers = Walkers([straight(10.0)], pause=(0.0, 0.0), turn_rate=2.0)
        walkers.add(0, 9.5, pace=2.0)
        headings = []
        for _ in range(60 * 8):
            walkers.step(DT)
            headings.append(float(walkers.heading[0]))
        steps = np.abs(np.diff(np.unwrap(headings)))
        assert steps.max() <= 2.0 * DT + 1e-9
        assert abs(headings[-1]) == pytest.approx(math.pi, abs=1e-6)

    def test_while_it_turns_in_place_the_body_does_not_travel(self):
        walkers = Walkers([straight(10.0)], pause=(0.0, 0.0))
        walkers.add(0, 9.9, pace=2.0)
        at = None
        for _ in range(60 * 6):
            walkers.step(DT)
            if walkers.state[0] == TURNING:
                if at is None:
                    at = walkers.position[0].copy()
                assert np.allclose(walkers.position[0], at)
                assert walkers.speed[0] == 0.0
        assert at is not None

    def test_a_walker_that_is_taken_to_the_end_of_a_wrapping_route_starts_again(self):
        walkers = Walkers([straight(10.0, ends='wrap')])
        walkers.add(0, 8.0, pace=2.0)
        run(walkers, 3.0)
        assert walkers.state[0] == WALKING and 0.0 <= walkers.position[0, 1] <= 10.0 and walkers.station[0] < 8.0

    def test_walkers_in_the_same_direction_keep_a_gap_and_the_faster_does_not_go_through_the_slower(self):
        walkers = Walkers([Route([(0, 0), (0, 200)])])
        walkers.add(0, 10.0, pace=0.8)
        walkers.add(0, 0.0, pace=1.6)
        least = np.inf
        for _ in range(60 * 60):
            walkers.step(DT)
            least = min(least, float(walkers.station[0] - walkers.station[1]))
        assert least > 0.5, 'the fast walker closed to %.2f m of the slow one' % least

    def test_a_walker_held_back_walks_at_the_pace_of_the_one_ahead(self):
        walkers = Walkers([Route([(0, 0), (0, 400)])])
        walkers.add(0, 10.0, pace=0.8)
        walkers.add(0, 8.0, pace=1.6)
        run(walkers, 20.0)
        assert walkers.speed[1] == pytest.approx(walkers.speed[0], abs=0.15)

    def test_walkers_in_opposite_directions_pass_on_their_own_sides(self):
        walkers = Walkers([Route([(0, 0), (0, 100)])])
        walkers.add(0, 10.0, direction=1, pace=1.3, lane=0.7)
        walkers.add(0, 60.0, direction=-1, pace=1.3, lane=0.7)
        least = np.inf
        for _ in range(60 * 30):
            walkers.step(DT)
            least = min(least, float(np.hypot(*(walkers.position[0] - walkers.position[1]))))
        assert least > 1.0

    def test_a_walker_keeps_to_the_right_of_its_way(self):
        walkers = Walkers([straight(100.0)])
        walkers.add(0, 10.0, direction=1, lane=0.6)
        walkers.add(0, 50.0, direction=-1, lane=0.6)
        run(walkers, 4.0)
        assert walkers.position[0, 0] == pytest.approx(-0.6, abs=0.01), 'right of +z is -x'
        assert walkers.position[1, 0] == pytest.approx(0.6, abs=0.01)

    def test_a_walker_that_turns_round_crosses_to_its_new_side_a_little_at_a_time(self):
        walkers = Walkers([straight(10.0)], pause=(0.0, 0.0))
        walkers.add(0, 9.0, direction=1, pace=2.0, lane=0.6)
        xs = []
        for _ in range(60 * 6):
            walkers.step(DT)
            xs.append(float(walkers.position[0, 0]))
        assert np.abs(np.diff(xs)).max() < 0.05
        assert xs[-1] == pytest.approx(0.6, abs=0.02)

    def test_only_the_walkers_that_moved_are_reported_as_having_moved(self):
        walkers = Walkers([straight(10.0)], pause=(30.0, 30.0))
        walkers.add(0, 9.9, pace=2.0)
        walkers.add(0, 2.0, pace=1.0)
        run(walkers, 4.0)
        assert walkers.state[0] == WAITING
        walkers.step(DT)
        assert not walkers.walked[0] and walkers.walked[1]

    def test_the_same_seed_walks_the_same_walk(self):
        def trace():
            entropy.reseed(99)
            walkers = Walkers([straight(10.0)], pause=(0.5, 2.0))
            walkers.add(0, 5.0, pace=1.5)
            run(walkers, 30.0)
            return walkers.position.copy(), walkers.state.copy()
        a, b = trace(), trace()
        assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])

    def test_a_dt_of_zero_changes_nothing_and_a_negative_dt_is_taken_as_zero(self):
        walkers = Walkers([straight()])
        walkers.add(0, 5.0)
        walkers.step(0.0)
        before = walkers.position.copy()
        walkers.step(-1.0)
        assert np.array_equal(walkers.position, before)

    def test_a_place_on_a_route_can_be_found_for_a_figure_that_was_put_beside_it(self):
        walkers = Walkers([straight(30.0)])
        row = walkers.add_near(0, (1.0, 12.0), heading=math.pi)
        walkers.step(0.0)
        assert walkers.direction[row] == -1 and walkers.station[row] == pytest.approx(12.0)
