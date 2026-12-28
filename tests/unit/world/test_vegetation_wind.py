"""The wind on plants (``scenegraph/vegetation/wind.py``): the sway of a plant at a time, and the groups it turns."""
import math

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.vegetation import wind
from OpenGLContext.scenegraph.weather import Weather

GROUND = np.array([(3.0, 4.0), (-12.5, 7.25), (40.0, -9.0)])


def test_air_that_is_still_turns_nothing():
    assert not sway_at(GROUND, 5.0, (0.0, 0.0)).any()


def sway_at(ground, time, velocity, stiffness=1.0):
    return wind.sway(ground, time, velocity, stiffness)


def lean_of(rotation, height=1.0):
    """The horizontal displacement of a point ``height`` above the pivot: its x and z."""
    point = np.array([0.0, height, 0.0])
    turned = point + np.cross(rotation, point)
    return turned[[0, 2]]


def test_a_plant_leans_away_from_the_wind_on_average():
    times = np.linspace(0.0, 120.0, 800)
    leans = np.array([lean_of(sway_at(GROUND[:1], t, (6.0, 0.0))[0]) for t in times])
    assert leans[:, 0].mean() > 0.04
    assert abs(leans[:, 1].mean()) < 0.02
    leans = np.array([lean_of(sway_at(GROUND[:1], t, (0.0, -6.0))[0]) for t in times])
    assert leans[:, 1].mean() < -0.04


def test_a_stiffer_plant_leans_less_in_proportion():
    soft = sway_at(GROUND, 9.0, (5.0, 2.0), 1.0)
    stiff = sway_at(GROUND, 9.0, (5.0, 2.0), 2.0)
    assert stiff == pytest.approx(soft / 2.0)
    mixed = sway_at(GROUND[:2], 9.0, (5.0, 2.0), np.array([1.0, 4.0]))
    assert mixed[1] == pytest.approx(soft[1] / 4.0)


def test_a_harder_wind_leans_a_plant_further():
    times = np.linspace(0.0, 60.0, 400)
    mean = [np.mean([np.linalg.norm(sway_at(GROUND[:1], t, (speed, 0.0))[0]) for t in times]) for speed in (2.0, 4.0, 8.0)]
    assert mean[0] < mean[1] < mean[2]


def test_plants_in_different_places_sway_in_different_phases():
    rotations = sway_at(GROUND, 3.0, (5.0, 0.0))
    assert not np.allclose(rotations[0], rotations[1]) and not np.allclose(rotations[1], rotations[2])


def test_the_sway_is_the_same_where_the_clock_wraps():
    before = sway_at(GROUND, wind.PERIOD - 1e-3, (5.0, 2.0))
    after = sway_at(GROUND, 1e-3 - 0.0, (5.0, 2.0))
    step = np.abs(sway_at(GROUND, 1e-3 + 0.05, (5.0, 2.0)) - after).max()
    assert np.abs(before - after).max() < 2.0 * step + 1e-6


def test_a_gust_travels_and_stays_between_a_lull_and_a_blow():
    times = np.linspace(0.0, 40.0, 300)
    values = np.array([wind.gust(GROUND, t, (4.0, 1.0)) for t in times])
    assert values.min() >= 0.0 and values.max() <= 1.0 and values.std() > 0.1
    assert wind.gust(GROUND, 3.0, (0.0, 0.0)) == pytest.approx(0.5)


def test_a_turn_about_a_pivot_leaves_the_pivot_where_it_is_and_turns_a_point_about_it():
    pivot = np.array([[2.0, 1.0, -3.0]])
    matrix = wind.rotations_about(np.array([[0.0, math.pi / 2, 0.0]]), pivot)[0]
    assert np.append(pivot[0], 1.0) @ matrix == pytest.approx(np.append(pivot[0], 1.0))
    # a quarter turn about +Y carries +X to -Z
    assert np.array([3.0, 1.0, -3.0, 1.0]) @ matrix == pytest.approx((2.0, 1.0, -4.0, 1.0), abs=1e-9)


def test_a_small_turn_is_the_lean_the_sway_asks_for():
    rotation = sway_at(GROUND[:1], 8.0, (6.0, 0.0))
    matrix = wind.rotations_about(rotation, np.zeros((1, 3)))[0]
    top = np.array([0.0, 6.0, 0.0, 1.0]) @ matrix
    assert top[[0, 2]] == pytest.approx(6.0 * lean_of(rotation[0]), abs=0.01)
    assert top[1] == pytest.approx(6.0, abs=0.05)


def test_a_rotation_vector_is_the_axis_times_the_angle():
    assert wind.rotation_vector((0.0, 3.0, 0.0), 0.5) == pytest.approx((0.0, 0.5, 0.0))
    assert not wind.rotation_vector((0.0, 0.0, 0.0), 0.5).any()


def sway_of(weather, **named):
    return wind.WindSway(weather, **named)


def test_a_group_is_turned_about_its_pivot_by_the_winds_rotation():
    group = basenodes.Transform()
    sway = sway_of(Weather(windDirection=(1.0, 0.0, 0.0), windSpeed=6.0, clock=11.0))
    sway.add(group, (3.0, 4.0), 1.0, pivot=(0.0, 2.0, 0.0))
    assert sway.update(0.0) == 1
    expected = wind.sway(np.array([[3.0, 4.0]]), 11.0, (6.0, 0.0))[0]
    angle = np.linalg.norm(expected)
    assert tuple(group.center) == (0.0, 2.0, 0.0)
    assert np.array(group.rotation[:3]) * group.rotation[3] == pytest.approx(expected / angle * angle)
    assert group.rotation[3] == pytest.approx(angle)


def test_the_world_turn_is_brought_into_the_frame_of_a_turned_plant():
    """A plant turned a quarter about +Y: the group inside it is turned about the axis the yaw carries the world's axis to."""
    group = basenodes.Transform()
    sway = sway_of(Weather(windDirection=(0.0, 0.0, 1.0), windSpeed=6.0, clock=2.0))
    sway.add(group, (0.0, 0.0), 1.0, yaw=math.pi / 2)
    sway.update(0.0)
    world = wind.sway(np.array([[0.0, 0.0]]), 2.0, (0.0, 6.0))[0]
    yaw = np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]])
    local = np.array(group.rotation[:3]) * group.rotation[3]
    assert yaw @ local == pytest.approx(world, abs=1e-9)


def test_air_that_is_still_leaves_a_group_unturned():
    group = basenodes.Transform()
    sway = sway_of(Weather(windSpeed=0.0))
    sway.add(group, (1.0, 1.0))
    assert sway.update(0.0) == 0
    assert group.rotation[3] == 0.0


def test_a_scene_with_no_weather_has_still_air():
    sway = sway_of(None)
    sway.add(basenodes.Transform(), (1.0, 1.0))
    assert sway.wind() == (0.0, 0.0) and sway.update(0.0) == 0


def test_the_groups_are_set_a_rate_a_second_and_when_they_have_moved():
    group = basenodes.Transform()
    sway = sway_of(Weather(windDirection=(1.0, 0.0, 0.0), windSpeed=6.0), rate=10.0)
    sway.add(group, (3.0, 4.0))
    assert sway.update(1.0) == 1
    assert sway.update(1.05) == 0
    assert sway.update(1.11) == 1
    again = sway_of(Weather(windDirection=(1.0, 0.0, 0.0), windSpeed=6.0, clock=5.0), rate=10.0, threshold=10.0)
    again.add(basenodes.Transform(), (3.0, 4.0))
    assert again.update(0.0) == 0


def swaying_groups(count, **named):
    sway = sway_of(Weather(windDirection=(1.0, 0.0, 0.0), windSpeed=6.0), threshold=0.0, **named)
    groups = [basenodes.Transform() for _ in range(count)]
    for number, group in enumerate(groups):
        sway.add(group, (3.0 * number, 4.0))
    return sway, groups


def test_the_groups_are_set_in_turn_over_the_frames_and_not_all_in_one():
    sway, _groups = swaying_groups(60, rate=20.0)
    assert sway.update(0.0) == 60
    sets = [sway.update(frame / 60.0) for frame in range(1, 61)]
    assert max(sets) <= 30
    assert sum(sets) == pytest.approx(60 * 20.0, abs=60)


def test_a_group_is_set_about_a_rate_a_second_whichever_frame_it_falls_in():
    sway, groups = swaying_groups(24, rate=10.0)
    counts = [0] * len(groups)
    seen = [tuple(group.rotation) for group in groups]
    sway.update(0.0)
    for frame in range(1, 121):
        sway.update(frame / 60.0)
        for number, group in enumerate(groups):
            if tuple(group.rotation) != seen[number]:
                seen[number] = tuple(group.rotation)
                counts[number] += 1
    assert all(18 <= count <= 22 for count in counts)


def test_every_group_is_set_where_every_is_asked_for():
    sway, _groups = swaying_groups(20, rate=10.0)
    assert sway.update(0.0) == 20
    assert sway.update(0.11, every=True) == 20
    assert sway.update(0.12) == 0


def test_only_the_groups_within_reach_of_the_eye_sway():
    near, far = basenodes.Transform(), basenodes.Transform()
    sway = sway_of(Weather(windDirection=(1.0, 0.0, 0.0), windSpeed=6.0, clock=3.0), reach=20.0)
    sway.add(near, (2.0, 2.0))
    sway.add(far, (100.0, 0.0))
    assert sway.update(0.0, eye=(0.0, 1.7, 0.0)) == 1
    assert near.rotation[3] != 0.0 and far.rotation[3] == 0.0
    assert len(sway) == 2


def test_the_clock_is_the_weathers_wrapped_to_the_period():
    sway = sway_of(Weather(clock=-1.0))
    assert sway.clock(wind.PERIOD + 5.0) == pytest.approx(5.0)
    assert sway_of(Weather(clock=7.0)).clock(500.0) == 7.0
