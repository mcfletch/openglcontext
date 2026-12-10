"""Which figures of a crowd are posed this frame, and how often: distance, the view and a per-frame budget, with no GL."""
import math

import numpy as np
import pytest

from OpenGLContext.character.animationlod import FROZEN, AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.move.viewplatform import ViewPlatform

EYE = np.array([0.0, 1.7, 0.0])


def line(distances, height=0.0):
    """Figures along -z at the given distances from the origin."""
    return np.array([(0.0, height, -d) for d in distances], 'd')


def cone(fov=None, aspect=16 / 9, near=0.1, far=500.0):
    fov = math.radians(60.0) if fov is None else fov
    return ViewCone.from_camera(EYE, forward=(0.0, 0.0, -1.0), up=(0.0, 1.0, 0.0), fov_y=fov, aspect=aspect, near=near, far=far)


class TestTheView:

    def test_a_sphere_ahead_is_reached_and_one_behind_is_not(self):
        view = cone()
        found = view.reaches(np.array([(0.0, 1.0, -20.0), (0.0, 1.0, 20.0)]), 1.0)
        assert found.tolist() == [True, False]

    def test_a_sphere_beside_the_view_is_reached_only_by_its_radius_over_the_edge(self):
        view = cone(fov=math.radians(60.0), aspect=1.0)
        edge = 20.0 * math.tan(math.radians(30.0))
        inside = view.reaches(np.array([(edge + 0.5, 1.7, -20.0), (edge + 3.0, 1.7, -20.0)]), 1.0)
        assert inside.tolist() == [True, False]

    def test_beyond_the_far_plane_is_not_reached(self):
        assert not cone(far=100.0).reaches(np.array([(0.0, 1.7, -200.0)]), 1.0)[0]

    def test_planes_can_be_given_directly(self):
        view = ViewCone.from_planes(np.array([(0.0, 0.0, -1.0, 10.0)]))
        assert view.reaches(np.array([(0.0, 0.0, 5.0), (0.0, 0.0, 20.0)]), 1.0).tolist() == [True, False]


    def test_the_planes_of_a_camera_are_those_its_axes_give(self):
        rng = np.random.default_rng(5)
        for _ in range(50):
            eye, forward, up = rng.uniform(-40, 40, 3), rng.uniform(-1, 1, 3), rng.uniform(-1, 1, 3)
            fov, aspect = rng.uniform(0.3, 2.0), rng.uniform(0.5, 2.5)
            view = ViewCone.from_camera(eye, forward=forward * 3.0, up=up, fov_y=fov, aspect=aspect, near=0.5, far=90.0)
            f = forward / np.linalg.norm(forward)
            right = np.cross(f, up) / np.linalg.norm(np.cross(f, up))
            above = np.cross(right, f)
            tan_y = np.tan(fov / 2.0)
            expected = [(*f, -np.dot(f, eye + f * 0.5)), (*-f, np.dot(f, eye + f * 90.0))]
            for side in (right + f * tan_y * aspect, -right + f * tan_y * aspect, above + f * tan_y, -above + f * tan_y):
                unit = side / np.linalg.norm(side)
                expected.append((*unit, -np.dot(unit, eye)))
            np.testing.assert_allclose(view.planes, np.array(expected), rtol=0, atol=1e-9)

    def test_a_platform_gives_the_view_of_its_position_orientation_and_frustum(self):
        platform = ViewPlatform(position=(3.0, 2.0, 5.0), orientation=(0.3, 0.9, 0.1, 0.8), fieldOfView=math.radians(50.0), aspect=1.6, near=0.2, far=300.0)
        turned = platform.quaternion
        expected = ViewCone.from_camera(platform.position[:3], forward=(turned * [0.0, 0.0, -1.0, 0.0])[:3],
                                        up=(turned * [0.0, 1.0, 0.0, 0.0])[:3], fov_y=math.radians(50.0), aspect=1.6, near=0.2, far=300.0)
        np.testing.assert_allclose(ViewCone.from_platform(platform).planes, expected.planes, rtol=0, atol=1e-6)

    @pytest.mark.parametrize('degrees', [20.0, 57.3, 60.0, 90.0])
    def test_a_platform_reaches_what_is_ahead_of_it_and_not_what_is_behind(self, degrees):
        platform = ViewPlatform(position=(0.0, 1.7, 0.0), fieldOfView=math.radians(degrees), aspect=1.0)
        half = 20.0 * math.tan(math.radians(degrees) / 2.0)
        found = ViewCone.from_platform(platform).reaches(np.array([(0.0, 1.7, -20.0), (half - 0.5, 1.7, -20.0), (half + 3.0, 1.7, -20.0), (0.0, 1.7, 20.0)]), 1.0)
        assert found.tolist() == [True, True, False, False]


class TestTheRates:

    def test_a_figure_inside_the_first_band_is_posed_every_frame(self):
        lod = AnimationLOD(bands=((10.0, 0.0), (40.0, 15.0)))
        assert lod.rates(EYE, line([3.0]))[0] == 0.0

    def test_each_band_has_its_rate_and_a_figure_beyond_the_last_is_frozen(self):
        lod = AnimationLOD(bands=((10.0, 0.0), (40.0, 15.0), (80.0, 5.0)))
        rates = lod.rates(EYE, line([5.0, 20.0, 60.0, 200.0]))
        assert rates.tolist() == [0.0, 15.0, 5.0, FROZEN]

    def test_the_distance_is_to_the_eye_in_three_dimensions(self):
        lod = AnimationLOD(bands=((10.0, 0.0), (40.0, 15.0)))
        assert lod.rates(np.array([0.0, 30.0, 0.0]), line([5.0]))[0] == 15.0

    def test_places_may_be_given_as_x_and_z_on_the_ground(self):
        lod = AnimationLOD(bands=((10.0, 0.0), (40.0, 15.0)))
        assert lod.rates(EYE, np.array([(0.0, -5.0), (0.0, -30.0)])).tolist() == [0.0, 15.0]

    def test_a_figure_out_of_the_view_is_frozen_however_near_it_is(self):
        lod = AnimationLOD(bands=((10.0, 0.0), (40.0, 15.0)), margin=0.0)
        places = np.array([(0.0, 0.0, -5.0), (0.0, 0.0, 5.0)])
        assert lod.rates(EYE, places, cone()).tolist() == [0.0, FROZEN]

    def test_the_margin_keeps_the_figures_just_outside_the_view_posed(self):
        view = cone(aspect=1.0)
        edge = 10.0 * math.tan(math.radians(30.0))
        places = np.array([(edge + 2.0, 0.0, -10.0)])
        assert AnimationLOD(bands=((40.0, 0.0),), margin=0.0, radius=0.5).rates(EYE, places, view)[0] == FROZEN
        assert AnimationLOD(bands=((40.0, 0.0),), margin=4.0, radius=0.5).rates(EYE, places, view)[0] == 0.0

    def test_a_view_of_none_is_every_direction(self):
        lod = AnimationLOD(bands=((40.0, 0.0),))
        assert lod.rates(EYE, np.array([(0.0, 0.0, 5.0)]), None)[0] == 0.0

    def test_bands_must_rise_in_distance(self):
        with pytest.raises(ValueError):
            AnimationLOD(bands=((40.0, 0.0), (10.0, 15.0)))

    def test_no_figures_is_no_rates(self):
        assert AnimationLOD().rates(EYE, np.zeros((0, 3))).shape == (0,)


class TestTheSchedule:

    def test_a_rate_of_zero_is_posed_in_every_frame(self):
        schedule = PoseSchedule(seed=1)
        schedule.grow(3)
        rates = np.zeros(3)
        for frame in range(10):
            assert schedule.due(frame / 60.0, rates).all()

    def test_a_frozen_figure_is_never_due(self):
        schedule = PoseSchedule(seed=1)
        schedule.grow(2)
        rates = np.array([FROZEN, 0.0])
        for frame in range(30):
            assert schedule.due(frame / 60.0, rates).tolist() == [False, True]

    def test_a_figure_at_a_rate_is_posed_that_often_over_a_second(self):
        schedule = PoseSchedule(seed=2)
        schedule.grow(1)
        rates = np.array([15.0])
        posed = sum(int(schedule.due(frame / 60.0, rates)[0]) for frame in range(600))
        assert posed == pytest.approx(150, abs=3)

    def test_figures_at_one_rate_do_not_all_pose_in_the_same_frame(self):
        schedule = PoseSchedule(seed=3)
        schedule.grow(60)
        rates = np.full(60, 10.0)
        per_frame = [int(schedule.due(frame / 60.0, rates).sum()) for frame in range(120)]
        assert max(per_frame) < 30 and min(per_frame) >= 0
        assert sum(per_frame) == pytest.approx(60 * 20, rel=0.05)

    def test_figures_that_a_long_frame_left_behind_do_not_stay_posed_together(self):
        schedule = PoseSchedule(seed=3)
        schedule.grow(60)
        rates = np.full(60, 7.5)
        clock = 0.0
        for _frame in range(120):
            schedule.due(clock, rates)
            clock += 1.0 / 60.0
        clock += 0.3
        per_frame = []
        for _frame in range(60):
            per_frame.append(int(schedule.due(clock, rates).sum()))
            clock += 1.0 / 20.0
        assert float(np.std(per_frame[1:])) < 22.0, 'the figures that were late are posed together, a frame in every few: %r' % (per_frame,)

    def test_a_budget_poses_the_nearest_first_and_every_figure_in_turn(self):
        schedule = PoseSchedule(seed=4, budget=2)
        schedule.grow(6)
        rates = np.zeros(6)
        distance = np.array([5.0, 1.0, 4.0, 2.0, 6.0, 3.0])
        first = schedule.due(0.0, rates, distance)
        assert first.sum() == 2 and set(np.flatnonzero(first)) == {1, 3}
        seen = first.copy()
        for frame in range(1, 8):
            due = schedule.due(frame / 60.0, rates, distance)
            assert due.sum() == 2
            seen |= due
        assert seen.all()

    def test_a_figure_left_out_by_the_budget_is_not_forgotten(self):
        schedule = PoseSchedule(seed=5, budget=1)
        schedule.grow(3)
        rates = np.full(3, 30.0)
        distance = np.array([1.0, 2.0, 3.0])
        seen = np.zeros(3, int)
        for frame in range(240):
            seen += schedule.due(frame / 60.0, rates, distance)
        assert (seen > 0).all()

    def test_a_figure_that_was_frozen_is_posed_in_the_first_frame_it_is_not(self):
        schedule = PoseSchedule(seed=6)
        schedule.grow(1)
        for frame in range(60):
            assert not schedule.due(frame / 60.0, np.array([FROZEN]))[0]
        assert schedule.due(1.0, np.array([5.0]))[0]

    def test_the_same_seed_gives_the_same_phases(self):
        def run(seed):
            schedule = PoseSchedule(seed=seed)
            schedule.grow(20)
            return [schedule.due(f / 60.0, np.full(20, 10.0)).tolist() for f in range(30)]
        assert run(9) == run(9) and run(9) != run(10)


class TestFiguresThatBeginTogether:
    def test_figures_that_come_into_view_in_one_frame_are_not_posed_together_from_then_on(self):
        schedule = PoseSchedule(seed=11)
        schedule.grow(60)
        rates = np.full(60, FROZEN)
        schedule.due(0.0, rates)
        rates[:] = 15.0
        per_frame = []
        for frame in range(1, 180):
            per_frame.append(int(schedule.due(frame / 60.0, rates).sum()))
        assert per_frame[0] == 60, 'a figure that was frozen is posed in the first frame it is not'
        assert max(per_frame[8:]) <= 30, 'they stay in step: %r' % (per_frame,)
        assert sum(per_frame[8:]) == pytest.approx(60 * 15 * 172 / 60.0, rel=0.12)
