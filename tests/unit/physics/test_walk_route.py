"""A route file walks the camera along streets: where it is, which way it faces and how long it takes."""
import json
import math

import pytest

from OpenGLContext.bin.view import parse_args
from OpenGLContext.viewer.walkroute import DEFAULT_SPEED, LOOK_AHEAD, WalkRoute


def _l_route():
    """Ten metres east along x, then ten metres south along z, at a height of 1.7"""
    return WalkRoute([(0, 1.7, 0), (10, 1.7, 0), (10, 1.7, 10)], speed=2.0)


def test_the_route_is_as_long_as_its_legs():
    assert _l_route().length == pytest.approx(20.0)


def test_the_route_takes_its_length_over_its_speed():
    assert _l_route().duration() == pytest.approx(10.0)


def test_the_camera_is_where_the_distance_says():
    route = _l_route()
    assert route.position_at(5.0) == pytest.approx([5.0, 1.7, 0.0])
    assert route.position_at(15.0) == pytest.approx([10.0, 1.7, 5.0])


def test_the_camera_stays_at_the_ends_beyond_them():
    route = _l_route()
    assert route.position_at(-3.0) == pytest.approx([0.0, 1.7, 0.0])
    assert route.position_at(99.0) == pytest.approx([10.0, 1.7, 10.0])


def test_the_camera_faces_the_way_it_goes():
    # VRML97's rotation about +y that turns -z to +x is -90 degrees
    assert _l_route().heading_at(1.0) == pytest.approx(-math.pi / 2)


def test_the_head_turns_before_a_corner_is_reached():
    route = _l_route()
    before = route.heading_at(10.0 - LOOK_AHEAD / 2)
    assert -math.pi < before < -math.pi / 2


def test_the_end_of_the_route_faces_the_last_way_of_travel():
    # south, +z: the rotation about +y that turns -z to +z is a half turn
    assert abs(_l_route().heading_at(20.0)) == pytest.approx(math.pi)


def test_a_route_with_one_point_is_refused():
    with pytest.raises(ValueError, match='two points'):
        WalkRoute([(0, 0, 0)])


@pytest.mark.parametrize('speed', [0.0, -1.0])
def test_a_route_with_no_speed_is_refused(speed):
    with pytest.raises(ValueError, match='positive speed'):
        WalkRoute([(0, 0, 0), (1, 0, 0)], speed=speed)


def test_a_route_file_names_its_points_and_speed(tmp_path):
    (tmp_path / 'walk.json').write_text(json.dumps({'speed': 4.0, 'points': [[0, 1, 0], [3, 1, 4]]}))
    route = WalkRoute.read(tmp_path / 'walk.json')
    assert route.speed == 4.0
    assert route.length == pytest.approx(5.0)


def test_a_route_file_with_no_speed_walks_at_the_default(tmp_path):
    (tmp_path / 'walk.json').write_text(json.dumps({'points': [[0, 1, 0], [3, 1, 4]]}))
    assert WalkRoute.read(tmp_path / 'walk.json').speed == DEFAULT_SPEED
    assert WalkRoute.read(tmp_path / 'walk.json', speed=9.0).speed == 9.0


def test_the_command_line_names_the_route_and_speed():
    options = parse_args(['model.glb', '--walk-route', 'walk.json', '--walk-speed', '5'])
    assert options.walk_route == 'walk.json'
    assert options.walk_speed == 5.0


def test_no_route_is_walked_unless_one_is_named():
    assert parse_args(['model.glb']).walk_route is None


def test_a_residency_counts_the_tiles_still_loading():
    from OpenGLContext.loaders.tiles3d.residency import Residency
    residency = Residency(memory_budget=1e9)
    first, second = object(), object()
    residency.begin_load(first)
    residency.begin_load(second)
    assert residency.loading() == 2
    residency.set_ready(first)
    assert residency.loading() == 1


def _viewer(route):
    """A viewer holding only what deciding whether to draw another frame reads"""
    from types import SimpleNamespace

    from OpenGLContext.viewer.sceneviewer import SceneViewerMixin
    viewer = SceneViewerMixin.__new__(SceneViewerMixin)
    viewer.options = SimpleNamespace(walk_route=route)
    return viewer


def test_an_offscreen_loop_keeps_drawing_while_a_route_is_being_walked():
    assert _viewer('walk.json').wantsMoreFrames() is True


def test_an_offscreen_loop_stops_once_the_route_is_finished_or_none_was_named():
    assert _viewer(None).wantsMoreFrames() is False
