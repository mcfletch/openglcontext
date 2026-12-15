"""The pace a walker keeps inside a zone (:mod:`OpenGLContext.move.walkpace`)."""
import numpy as np
import pytest

from OpenGLContext.loaders.gltf import loader
from OpenGLContext.loaders.gltf.writer import GLTFWriter, SceneNode, ZoneNode, zone_box
from OpenGLContext.move.walkpace import PaceGovernor, walk_pace_at
from OpenGLContext.scenegraph.zone import WALK_PACE, Zone, ZoneWalkPace, placed_zones


def _room(factor, size=(4.0, 3.0, 4.0), at=(0.0, 0.0, 0.0), priority=0, blend=0.0):
    zone = Zone(shapeType='box', size=size, priority=priority, blend=blend)
    zone.settings = [ZoneWalkPace(factor=factor)]
    matrix = np.identity(4)
    matrix[3, :3] = at
    return zone, matrix


def _placed(*rooms):
    return placed_zones(list(rooms))


def test_the_pace_is_one_outside_every_zone():
    assert walk_pace_at(_placed(_room(0.5)), (10.0, 0.0, 0.0)) == pytest.approx(1.0)


def test_the_pace_is_the_zones_inside_it():
    assert walk_pace_at(_placed(_room(0.5)), (0.5, 0.0, 0.5)) == pytest.approx(0.5)


def test_the_higher_priority_zone_sets_the_pace_where_two_overlap():
    zones = _placed(_room(0.5), _room(0.8, size=(2.0, 3.0, 2.0), priority=1))
    assert walk_pace_at(zones, (0.0, 0.0, 0.0)) == pytest.approx(0.8)
    assert walk_pace_at(zones, (1.5, 0.0, 0.0)) == pytest.approx(0.5)


def test_a_blend_eases_the_pace_in_over_its_distance():
    zones = _placed(_room(0.5, blend=2.0))
    outside = walk_pace_at(zones, (3.0, 0.0, 0.0))
    assert 0.5 < outside < 1.0


class _Mode:
    walkSpeed = 4.0
    runSpeed = 8.0
    flySpeed = 20.0


def test_the_governor_eases_the_walk_and_run_speeds_and_leaves_flight():
    mode, governor = _Mode(), PaceGovernor(seconds=0.5)
    governor.apply([mode], 0.5, 0.1)
    assert 2.0 < mode.walkSpeed < 4.0
    for _ in range(100):
        governor.apply([mode], 0.5, 0.1)
    assert mode.walkSpeed == pytest.approx(2.0) and mode.runSpeed == pytest.approx(4.0) and mode.flySpeed == 20.0
    for _ in range(100):
        governor.apply([mode], 1.0, 0.1)
    assert mode.walkSpeed == pytest.approx(4.0)


def test_a_speed_changed_by_someone_else_is_the_new_outdoor_speed():
    mode, governor = _Mode(), PaceGovernor(seconds=0.0)
    governor.apply([mode], 0.5, 0.1)
    mode.walkSpeed = 6.0
    governor.apply([mode], 0.5, 0.1)
    assert mode.walkSpeed == pytest.approx(3.0)


def test_the_pace_of_a_zone_is_written_and_read_in_a_glb():
    writer = GLTFWriter()
    writer.add_node(SceneNode(name='room', zone=ZoneNode('room', zone_box((4, 3, 4)), walk_pace=0.55)))
    zone, = loader.load_gltf(writer.to_glb(), base_url='http://example/pace.glb').zones
    setting = zone.setting(WALK_PACE)
    assert isinstance(setting, ZoneWalkPace) and setting.factor == pytest.approx(0.55)
