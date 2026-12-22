"""Which lights of a scene with many take the shader's slots, with no GL."""
import math

import numpy as np
import pytest

from OpenGLContext.passes import lightchoice, lightclusters
from OpenGLContext.passes.lightchoice import LightValues


class TestKept:
    def test_all_are_kept_under_the_limit(self):
        assert lightchoice.kept([False] * 4, [False] * 4, 10) == [0, 1, 2, 3]

    def test_the_directional_and_the_shadowed_are_kept_first(self):
        directional = [False, False, False, True, False]
        shadowed = [False, False, False, False, True]
        assert lightchoice.kept(directional, shadowed, 3) == [0, 3, 4]

    def test_the_rest_are_kept_in_scene_order(self):
        assert lightchoice.kept([False] * 6, [False] * 6, 3) == [0, 1, 2]

    def test_none_are_kept_of_a_limit_of_none(self):
        assert lightchoice.kept([True, False], [False, False], 0) == []

    def test_the_most_important_are_kept_where_the_scene_gives_an_importance(self):
        importance = np.array([1.0, 9.0, 3.0, 7.0, 2.0, 8.0])
        assert lightchoice.kept([False] * 6, [False] * 6, 3, importance) == [1, 3, 5]

    def test_the_directional_and_the_shadowed_are_kept_before_the_most_important(self):
        importance = np.array([0.0, 9.0, 3.0, 7.0, 0.0, 8.0])
        directional = [True, False, False, False, False, False]
        shadowed = [False, False, False, False, True, False]
        assert lightchoice.kept(directional, shadowed, 4, importance) == [0, 1, 4, 5]

    def test_the_limit_is_the_most_kept_however_many_are_fixed(self):
        assert lightchoice.kept([True] * 4, [False] * 4, 2, np.ones(4)) == [0, 1]
        assert lightchoice.kept([True, False, False], [False] * 3, 1, np.ones(3)) == [0]

    def test_the_lights_are_all_kept_where_the_limit_leaves_room(self):
        assert lightchoice.kept([False] * 3, [False] * 3, 3, np.array([3.0, 1.0, 2.0])) == [0, 1, 2]

    def test_how_much_a_light_matters_is_its_strength_over_the_squared_distance(self):
        places = np.array([[3.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 6.0, 0.0]])
        found = lightchoice.importance(places, np.array([9.0, 2.0, 36.0]), np.array([0.0, 0.0, 0.0]))
        assert found[0] == pytest.approx(1.0)
        assert found[2] == pytest.approx(1.0)
        assert found[1] > 1e5, 'a light at the camera is the most important, and finite'


class TestSlots:
    def test_the_directional_take_slots_and_the_rest_are_listed(self):
        directional = [False, True, False, False, True]
        plan = lightchoice.plan_slots(directional, [False] * 5, 8)
        assert plan.fixed == (1, 4)
        assert plan.listed == (0, 2, 3)
        assert plan.room == 6

    def test_a_shadowed_light_takes_a_slot(self):
        plan = lightchoice.plan_slots([False, True, False], [False, False, True], 8)
        assert plan.fixed == (1, 2)
        assert plan.listed == (0,)

    def test_a_shadowed_light_with_no_slot_is_listed(self):
        plan = lightchoice.plan_slots([False] * 4, [False, True, True, True], 2)
        assert plan.fixed == (1, 2)
        assert plan.listed == (0, 3)
        assert plan.room == 0

    def test_there_are_only_so_many_slots_for_directional_lights(self):
        plan = lightchoice.plan_slots([True] * 10, [False] * 10, 7)
        assert plan.fixed == tuple(range(7))
        assert plan.listed == ()
        assert plan.room == 0

    def test_the_slots_left_hold_the_lights_nearest_the_camera(self):
        """For the programs that read only the slots."""
        distances = np.array([90, 5, 70, 1, 30, 60, 2, 80, 40, 3, 50, 20])
        assert lightchoice.nearest(distances, 4).tolist() == [3, 6, 9, 1]

    def test_lights_equally_near_are_taken_in_scene_order(self):
        assert lightchoice.nearest(np.array([2.0, 1.0, 1.0, 1.0]), 2).tolist() == [1, 2]

    def test_there_may_be_fewer_lights_than_slots_or_no_slots(self):
        assert lightchoice.nearest(np.array([3.0, 1.0]), 8).tolist() == [1, 0]
        assert lightchoice.nearest(np.array([3.0, 1.0]), 0).tolist() == []
        assert lightchoice.nearest(np.array([]), 4).tolist() == []


class TestGroups:
    def test_lights_under_one_rule_share_a_group(self):
        groups = lightchoice.group_lights(['a', None, 'a', 'b', None])
        assert groups.of == (0, 1, 0, 2, 1)
        assert groups.first == (0, 1, 3)
        assert not groups.overflowed

    def test_past_the_last_group_lights_share_it_and_that_is_said(self):
        groups = lightchoice.group_lights(range(lightchoice.MAX_GROUPS + 5))
        assert max(groups.of) == lightchoice.MAX_GROUPS - 1
        assert len(groups.first) == lightchoice.MAX_GROUPS
        assert groups.overflowed


def values(**named):
    return LightValues(**{**dict(
        kind=lightchoice.POINT, position=(1.0, 2.0, 3.0), direction=(0.0, -1.0, 0.0),
        color=(0.1, 0.2, 0.3), intensity=4.0, attenuation=(1.0, 0.5, 0.25),
        attenuation_floor=1.0, light_range=0.0, radius=0.0, beam_width=0.5,
        cutoff_angle=0.7, ambient_intensity=0.125), **named})


class TestReach:
    def test_a_light_with_neither_reaches_everything(self):
        assert values().reach(1.0) == math.inf

    def test_a_radius_is_the_reach(self):
        assert values(radius=3.0).reach(1.0) == 3.0

    def test_a_range_is_measured_by_the_view(self):
        """The shader compares a range with a distance in eye space."""
        assert values(light_range=6.0).reach(2.0) == 3.0

    def test_the_nearer_of_the_two_ends_the_light(self):
        assert values(radius=3.0, light_range=8.0).reach(1.0) == 3.0
        assert values(radius=9.0, light_range=8.0).reach(1.0) == 8.0

    @pytest.mark.parametrize('scale', [0.0, -1.0, math.nan, math.inf])
    def test_a_view_with_no_scale_bounds_nothing(self, scale):
        assert values(light_range=6.0).reach(scale) == math.inf


class TestRecords:
    def test_a_record_is_laid_out_as_the_shader_reads_it(self):
        light = values(kind=lightchoice.SPOT, light_range=6.0, radius=3.0)
        record = lightchoice.records([light], [5])
        assert record.shape == (1, lightclusters.RECORD_TEXELS, 4)
        np.testing.assert_allclose(record[0, 1:], [
            (0.1, 0.2, 0.3, 4.0),                        # colour, intensity
            (1.0, 0.5, 0.25, 1.0),                       # attenuation, floor
            (0.0, -1.0, 0.0, lightchoice.SPOT + 4 * 5),  # direction, kind and group
            (6.0, 3.0, 0.5, 0.7),                        # range, radius, cone
            (0.125, 0.0, 0.0, 0.0),                      # ambient
        ], rtol=1e-6)

    def test_no_lights_make_no_records(self):
        assert lightchoice.records([], []).shape == (0, lightclusters.RECORD_TEXELS, 4)


class TestNearestLamps:
    def reference(self, locations, matrices, view):
        found = []
        for location, matrix in zip(locations, matrices, strict=True):
            if location is None:
                found.append(-1.0)
                continue
            eye = np.append(np.asarray(location, dtype='d')[:3], 1.0) @ (matrix @ view)
            found.append(float(np.linalg.norm(eye[:3] / (eye[3] or 1.0))))
        return found

    def scene(self, count, seed=3):
        generator = np.random.default_rng(seed)
        locations = [None if n % 97 == 0 else tuple(generator.uniform(-5, 5, 3)) for n in range(count)]
        matrices = np.tile(np.eye(4), (count, 1, 1))
        matrices[:, 3, :3] = generator.uniform(-80, 80, (count, 3))
        view = np.eye(4)
        view[3, :3] = generator.uniform(-20, 20, 3)
        return locations, matrices, view

    def test_the_nearest_come_first_as_one_by_one_distances_order_them(self):
        locations, matrices, view = self.scene(1000)
        expected = np.argsort(self.reference(locations, matrices, view), kind='stable')[:12]
        assert lightchoice.nearest_lamps(locations, matrices, view, 12).tolist() == expected.tolist()

    def test_a_light_with_no_place_comes_before_every_other(self):
        locations, matrices, view = self.scene(200)
        assert lightchoice.nearest_lamps(locations, matrices, view, 3).tolist()[:3] == [0, 97, 194]

    def test_a_room_of_none_or_a_negative_one_chooses_none(self):
        locations, matrices, view = self.scene(10)
        assert len(lightchoice.nearest_lamps(locations, matrices, view, 0)) == 0
        assert len(lightchoice.nearest_lamps(locations, matrices, view, -2)) == 0
