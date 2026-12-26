"""The native step of the walkers (``native/render_core``, ``walkers.rs``) walks the walk the NumPy step of ``routes.Walkers`` walks."""
import math

import numpy as np
import pytest

from OpenGLContext.character import routes
from tests.unit.requirednative import native_core

core = native_core()
if not hasattr(core, 'walkers_step'):
    pytest.skip('the installed opengl_render_core has no walkers_step', allow_module_level=True)
if routes.NATIVE is None:
    pytest.skip('the native step is switched off', allow_module_level=True)

#: What a caller reads of the walkers after a step.
READ = ('position', 'heading', 'station', 'direction', 'side', 'goal', 'moving', 'speed', 'timer', 'state', 'walked', 'turned')


def a_town(seed, count):
    """``count`` walkers on routes of every kind: open ones that are walked back, closed ones, wrapping ones, and one with a segment of no length."""
    rng = np.random.default_rng(seed)
    lines = [
        routes.Route(rng.uniform(-8, 8, (5, 2)), name='there and back'),
        routes.Route(rng.uniform(-8, 8, (6, 2)), closed=True, name='round'),
        routes.Route(rng.uniform(-8, 8, (4, 2)), ends='wrap', name='road'),
        routes.Route([(0.0, 0.0), (0.0, 2.0), (0.0, 2.0), (3.0, 2.0)], name='doubled point'),
        routes.Route([(0.0, 0.0), (0.0, 6.0)], name='straight'),
    ]
    walkers = routes.Walkers(lines, pause=(0.1, 0.5))
    # A stream of the walk's own, so that the two walks compared draw the same waits; a named stream is one for all who name it.
    walkers._rng = np.random.default_rng(seed)
    for number in range(count):
        route = number % len(lines)
        walkers.add(route, float(rng.uniform(0, lines[route].length)), 1 if rng.random() < 0.5 else -1, lane=float(rng.uniform(-0.5, 0.5)),
                    pace=float(rng.uniform(0.8, 4.0)))
    return walkers


def walk(walkers, steps):
    """What the walkers hold after each of ``steps`` steps."""
    found = []
    for dt in steps:
        walkers.step(dt)
        found.append({name: getattr(walkers, name).copy() for name in READ})
    return found


@pytest.mark.parametrize('seed', range(4))
@pytest.mark.parametrize('count', [1, 40])
def test_it_walks_the_walk_numpy_walks(seed, count, monkeypatch):
    rng = np.random.default_rng(100 + seed)
    steps = [0.0, *rng.uniform(0.0, 0.1, 600).tolist(), -1.0, 0.5]
    native = walk(a_town(seed, count), steps)
    monkeypatch.setattr(routes, 'NATIVE', None)
    wanted = walk(a_town(seed, count), steps)
    for step, (made, held) in enumerate(zip(native, wanted, strict=True)):
        for name in READ:
            if made[name].dtype.kind == 'f':
                assert np.allclose(made[name], held[name], rtol=0, atol=1e-9), (step, name)
            else:
                assert np.array_equal(made[name], held[name]), (step, name)


def test_the_walk_reaches_every_state(monkeypatch):
    """What the comparison above covers: walkers walk, wait at an end, turn round and are held back by the one ahead."""
    found = walk(a_town(0, 40), [0.05] * 600)
    states = set(np.concatenate([each['state'] for each in found]).tolist())
    assert states == {routes.WALKING, routes.WAITING, routes.TURNING}
    assert any(((each['moving'] > 0.0) & (each['moving'] < 0.9) & (each['state'] == routes.WALKING)).any() for each in found[60:])


def test_a_caller_s_arrays_of_the_step_before_are_left_as_they_were():
    walkers = a_town(1, 10)
    walkers.step(0.05)
    held = walkers.station, walkers.side, walkers.speed, walkers.walked
    copies = [each.copy() for each in held]
    walkers.step(0.05)
    assert all(np.array_equal(a, b) for a, b in zip(held, copies, strict=True))


def test_a_walker_on_a_route_that_is_not_there_is_refused():
    walkers = a_town(2, 3)
    walkers.step(0.05)
    walkers.route[1] = 99
    with pytest.raises(ValueError, match='route'):
        walkers.step(0.05)


def test_a_pace_of_not_a_number_does_not_stop_the_step():
    walkers = a_town(3, 3)
    walkers.step(0.05)
    walkers.pace[0] = math.nan
    walkers.step(0.05)
    assert math.isnan(walkers.speed[0]) or walkers.speed[0] == 0.0
