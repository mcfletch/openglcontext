"""Reading bodies from code that runs in a tick: the world is asked for a body once, until something is written to it."""
import math

import numpy as np
import pytest

from OpenGLContext.physics import joltengine, service
from OpenGLContext.physics.poses import quat_to_vrml_rotation
from OpenGLContext.physics.proxy import Proxy
from OpenGLContext.physics.service import Physics
from OpenGLContext.physics.settings import PhysicsDefinition
from OpenGLContext.scenegraph.basenodes import Transform

FRAME = 1.0 / 60.0


@pytest.fixture
def falling():
    """An inline world of two falling boxes, the boxes, and the list of what each read asks the world for."""
    physics = Physics(PhysicsDefinition(mode='inline', tickHz=60.0))
    bodies = [physics.add_dynamic(Transform(translation=(3.0 * i, 50.0, 0.0)), Proxy.box((1, 1, 1)), mass=1.0) for i in range(2)]
    physics.frame(FRAME)
    world = physics._engine.world  # noqa: SLF001 the world the reads reach
    asked = []
    read = world.bodies_state

    def counted(uids):
        asked.append(len(uids))
        return read(uids)

    world.bodies_state = counted
    yield physics, bodies, asked
    physics.close()


def _in_a_tick(physics, function):
    """What ``function()`` answers from a step hook, one answer a tick, for two ticks."""
    found = []
    hook = physics.on_step(lambda _view: found.append(function()))
    for _ in range(2):
        physics.frame(FRAME)
    hook.cancel()
    assert len(found) == 2
    return found


def test_a_body_read_many_ways_is_asked_for_once_a_tick(falling):
    physics, (body, other), asked = falling

    def read():
        asked.clear()
        for _ in range(5):
            _ = body.position, body.velocity, body.matrix, body.asleep, other.position
        return list(asked)

    assert _in_a_tick(physics, read) == [[1, 1], [1, 1]]


def test_a_bodys_turn_is_worked_out_once_a_tick(falling, monkeypatch):
    physics, (body, _other), _asked = falling
    made = []
    for module in (service, joltengine):
        turn = getattr(module, 'quat_to_vrml_rotation', None)
        if turn is not None:
            monkeypatch.setattr(module, 'quat_to_vrml_rotation', lambda quat, turn=turn: made.append(1) or turn(quat))

    def read():
        made.clear()
        for _ in range(5):
            _ = body.position, body.velocity, body.matrix
        return len(made)

    assert _in_a_tick(physics, read) == [1, 1]


def test_each_tick_reads_the_world_as_it_then_is(falling):
    physics, (body, _other), _asked = falling
    first, second = _in_a_tick(physics, lambda: (float(body.position[1]), float(body.velocity[1])))
    assert second[0] < first[0] and second[1] < first[1]


def test_a_body_put_somewhere_in_a_tick_is_read_there_in_that_tick(falling):
    physics, (body, _other), _asked = falling

    def placed():
        _ = body.position
        body.set_transform((0.0, 80.0, 0.0))
        return float(body.position[1])

    assert _in_a_tick(physics, placed) == [80.0, 80.0]


def test_a_push_in_one_tick_is_read_in_the_next(falling):
    physics, (body, _other), _asked = falling

    def pushed():
        before = float(body.velocity[0])
        body.apply_impulse((4.0, 0.0, 0.0))
        return before, float(body.velocity[0])

    first, second = _in_a_tick(physics, pushed)
    assert first[0] == 0.0
    # A tick of the body's damping has passed.
    assert second[0] == pytest.approx(4.0, rel=0.01)


def test_an_answer_that_is_edited_is_the_readers_own(falling):
    physics, (body, _other), _asked = falling

    def edited():
        body.position[:] = 1000.0
        body.rotation[:] = 9.0
        return float(body.position[1]), float(body.rotation[3])

    for height, angle in _in_a_tick(physics, edited):
        assert height < 51.0 and angle != 9.0


@pytest.mark.parametrize('quat', [
    (0, 0, 0, 1), (0, 0, 0, -1), (0, 1, 0, 0), (0.5, 0.5, 0.5, 0.5), (0.1, -0.7, 0.3, 0.2), (3.0, 0, 0, 4.0), (1e-12, 0, 0, 1)])
def test_a_quaternion_as_an_axis_and_an_angle(quat):
    x, y, z, angle = quat_to_vrml_rotation(quat)
    assert math.hypot(x, y, z) == pytest.approx(1.0)
    turned = np.array([x * math.sin(angle / 2), y * math.sin(angle / 2), z * math.sin(angle / 2), math.cos(angle / 2)])
    assert abs(float(turned @ np.array(quat, 'd')) / math.hypot(*quat)) == pytest.approx(1.0)


def test_a_quaternion_that_is_not_a_number_is_a_rotation_that_is_not():
    assert np.isnan(quat_to_vrml_rotation((math.nan, 0, 0, 1))).any()
