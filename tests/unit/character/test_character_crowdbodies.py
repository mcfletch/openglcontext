"""Figures as bodies in a physics world: they meet, are held apart, and turn away.

No GL and no window: a :class:`Wander` field is run against a real
:class:`Physics` world frame by frame, which is the sequence
:class:`WanderingCrowd` makes with ``physics=``.
"""
import time

import numpy as np
import pytest

from OpenGLContext import entropy
from OpenGLContext.character.crowdbodies import CrowdBodies
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.character.wander import STAND, TURN, WALK, Wander, WanderingCrowd
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.physics.service import Physics
from OpenGLContext.physics.settings import PhysicsDefinition
from tests.helpers._character_assets import character_glb

DT = 1 / 60.0
RADIUS = 0.4
FIELD = (-6.0, 6.0, -6.0, 6.0)
#: Figures placed at random can start overlapped; the world pushes them clear
#: within this many seconds, and "keeping apart" is measured after it.
SPAWN_SETTLE = 0.5


@pytest.fixture(autouse=True)
def seeded():
    entropy.reseed(4242)
    yield
    entropy.forget()


@pytest.fixture
def world():
    service = Physics(PhysicsDefinition(mode='inline', tickHz=120.0, colliders='explicit'))
    yield service
    service.close()


def _field(**named):
    """A field whose figures walk and never stand, at the speed they are given."""
    named.setdefault('walk', (500.0, 500.0))
    named.setdefault('speed', (1.0, 1.0))
    named.setdefault('fade', 0.0)
    named.setdefault('margin', -10.0)
    return Wander(FIELD, **named)


def _frame(world, wander, bodies, dt=DT):
    wander.step(dt, advance=False)
    bodies.collect(wander)
    bodies.drive(wander, dt)
    world.frame(dt)


def _run(world, wander, bodies, seconds):
    for _ in range(int(seconds / DT)):
        _frame(world, wander, bodies)


def _closest(wander):
    gap = wander.position[:, None, :] - wander.position[None, :, :]
    distance = np.hypot(gap[..., 0], gap[..., 1])
    return float(distance[np.triu_indices(len(distance), 1)].min())


class TestTheFigureIsABody:
    def test_every_figure_of_the_field_gets_a_body_where_it_stands(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS, elevation=0.25)
        for x in (-3.0, 0.0, 3.0):
            wander.add(position=(x, 1.0), heading=0.0)

        _frame(world, wander, bodies)

        assert len(bodies) == 3
        start = world.poses(bodies.bodies, interpolated=False).position
        assert start[:, 0] == pytest.approx([-3.0, 0.0, 3.0], abs=0.05)
        assert start[:, 1] == pytest.approx([0.25 + RADIUS] * 3, abs=1e-3)

    def test_figures_added_later_get_bodies_as_they_are_found(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(-2.0, 0.0), heading=0.0)
        _frame(world, wander, bodies)

        wander.add(position=(2.0, 0.0), heading=0.0)
        _frame(world, wander, bodies)

        assert len(bodies) == 2

    def test_a_figure_walks_at_the_speed_its_walk_asks_for(self, world):
        wander = _field(speed=(1.5, 1.5))
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(-4.0, 0.0), heading=np.pi / 2)

        _run(world, wander, bodies, 2.0)

        assert wander.position[0][0] == pytest.approx(-4.0 + 1.5 * 2.0, abs=0.3)
        assert wander.position[0][1] == pytest.approx(0.0, abs=0.01)

    def test_a_body_gathers_speed_at_the_acceleration_it_is_given(self, world):
        wander = _field(speed=(1.5, 1.5))
        bodies = CrowdBodies(world, FIELD, radius=RADIUS, acceleration=3.0)
        wander.add(position=(-5.0, 0.0), heading=np.pi / 2)

        speeds = []
        for _ in range(60):
            _frame(world, wander, bodies)
            speeds.append(float(world.poses(bodies.bodies, interpolated=False).velocity[0][0]))

        assert max(speeds[:15]) < 3.0 * 15 * DT + 0.2, 'faster than 3 m/s each second'
        assert speeds[-1] == pytest.approx(1.5, abs=0.05)

    def test_gravity_does_not_pull_a_body_off_the_ground_it_walks(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS, elevation=0.0)
        wander.add(position=(0.0, 0.0), heading=0.0)

        _run(world, wander, bodies, 2.0)

        assert world.poses(bodies.bodies).position[0][1] == pytest.approx(RADIUS, abs=1e-3)

    def test_a_figure_walking_straight_on_is_not_written_again_each_frame(self, world, monkeypatch):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(0.0, -5.0), heading=0.0)
        writes = []
        original = world.set_velocities
        monkeypatch.setattr(world, 'set_velocities',
                            lambda *args: (writes.append(1), original(*args))[1])

        _run(world, wander, bodies, 1.0)
        gathering = len(writes)
        _run(world, wander, bodies, 1.0)

        assert gathering >= 1
        assert len(writes) == gathering, 'it was written again at the speed it was asked for'

    @pytest.mark.parametrize('named', [{'radius': 0.0}, {'radius': -1.0},
                                       {'mass': 0.0}, {'mass': float('nan')},
                                       {'acceleration': 0.0}])
    def test_a_body_that_could_not_exist_is_refused(self, world, named):
        with pytest.raises(ValueError, match='above 0'):
            CrowdBodies(world, FIELD, **named)


class TestFiguresThatMeet:
    def test_two_that_walk_at_each_other_are_held_apart_and_both_turn_away(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(-3.0, 0.0), heading=np.pi / 2)
        wander.add(position=(3.0, 0.0), heading=-np.pi / 2)

        closest = 10.0
        turned_by = None
        for index in range(int(8.0 / DT)):
            _frame(world, wander, bodies)
            closest = min(closest, _closest(wander))
            if turned_by is None and bodies.turned:
                turned_by = index * DT

        assert closest > 2 * RADIUS - 0.03, 'they walked through each other'
        assert turned_by is not None and 2.0 < turned_by < 3.5, turned_by
        assert bodies.turned == 2
        assert wander.position[0][0] < 0.5 and wander.position[1][0] > -0.5, \
            'they should have walked off the way they came, not through'

    def test_two_walking_at_each_other_turn_away_to_opposite_sides(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(-1.5, 0.0), heading=np.pi / 2)
        wander.add(position=(1.5, 0.0), heading=-np.pi / 2)

        while not bodies.turned:
            _frame(world, wander, bodies)

        goals = np.stack([np.sin(wander.goal), np.cos(wander.goal)], axis=1)
        assert wander.state[0] == TURN and wander.state[1] == TURN
        assert goals[0][0] < -0.3 and goals[1][0] > 0.3, 'each leaves the way it was pushed'
        assert goals[0][1] * goals[1][1] < 0, 'they go round each other, not the same way'

    def test_a_graze_turns_a_figure_less_than_a_collision_head_on(self, world):
        """The way round is the shortest turn that stops it walking into the other."""
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(-2.0, 0.0), heading=np.pi / 2)
        wander.add(position=(2.0, 0.55), heading=-np.pi / 2)

        while not bodies.turned:
            _frame(world, wander, bodies)

        turn = abs(float((wander.goal[0] - np.pi / 2 + np.pi) % (2 * np.pi) - np.pi))
        assert turn < 2.0, turn

    def test_the_one_that_ran_into_the_other_turns_and_the_one_it_pushed_does_not(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(0.0, -3.0), heading=0.0)
        wander.add(position=(0.0, -1.0), heading=0.0)
        wander.step(0.0, advance=False)
        wander.speed[:] = [2.0, 0.5]

        while not bodies.turned:
            _frame(world, wander, bodies)

        assert wander.state[0] == TURN, 'the faster one walked into the slower'
        assert wander.state[1] == WALK, 'it was pushed from behind, which is no reason to turn'
        assert wander.heading[1] == pytest.approx(0.0)
        assert bodies.turned == 1

    def test_a_figure_that_is_standing_is_pushed_and_keeps_standing(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(0.0, 0.0), heading=0.0)
        wander.add(position=(-3.0, 0.0), heading=np.pi / 2)
        _frame(world, wander, bodies)
        wander.state[0] = STAND
        wander.timer[0] = 1e6
        wander.moving[0] = 0.0

        _run(world, wander, bodies, 5.0)

        assert wander.state[0] == STAND
        assert wander.heading[0] == 0.0
        assert bodies.turned >= 1, 'the walker did not turn away from it'
        assert _closest(wander) > 2 * RADIUS - 0.03

    @pytest.mark.parametrize('seed', [1, 2, 3, 4])
    def test_a_crowd_in_a_small_field_never_occupies_the_same_place(self, world, seed):
        """Forty figures on 64 square metres is twice the density of the demo's
        field, enough to ring a figure with others it is driven into."""
        entropy.reseed(seed)
        wander = Wander((-4.0, 4.0, -4.0, 4.0), speed=(0.8, 1.6), walk=(2.0, 6.0),
                        stand=(0.5, 1.5))
        bodies = CrowdBodies(world, (-4.0, 4.0, -4.0, 4.0), radius=RADIUS)
        for _ in range(40):
            wander.add()

        closest = 10.0
        for index in range(int(20.0 / DT)):
            _frame(world, wander, bodies)
            if index * DT > SPAWN_SETTLE:
                closest = min(closest, _closest(wander))

        assert closest > 2 * RADIUS - 0.05
        assert bodies.turned > 10, 'forty figures on 64 square metres must meet'

    def test_the_same_field_without_a_world_does_overlap(self):
        """What the world changes: the same figures walk through each other."""
        wander = Wander((-4.0, 4.0, -4.0, 4.0), speed=(0.8, 1.6), walk=(2.0, 6.0),
                        stand=(0.5, 1.5))
        for _ in range(40):
            wander.add()

        closest = 10.0
        for _ in range(int(20.0 / DT)):
            wander.step(DT)
            closest = min(closest, _closest(wander))

        assert closest < 2 * RADIUS - 0.2


class TestTheWalls:
    def test_a_figure_walking_at_the_edge_is_stopped_and_turned_back_inwards(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(4.0, 0.0), heading=np.pi / 2)

        _run(world, wander, bodies, 6.0)

        assert wander.position[0][0] <= FIELD[1] + 0.05
        assert bodies.turned >= 1
        assert wander.position[0][0] < 5.5, 'it kept walking out of the field'

    def test_the_walls_keep_a_pushed_figure_on_the_field(self, world):
        wander = _field(speed=(2.0, 2.0))
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        for z in np.linspace(-5.0, 5.0, 9):
            wander.add(position=(5.5, float(z)), heading=np.pi / 2)

        _run(world, wander, bodies, 6.0)

        assert np.all(wander.position[:, 0] <= FIELD[1] + 0.05)
        assert np.all(np.abs(wander.position[:, 1]) <= 6.05)


class TestLettingGo:
    def test_closing_removes_every_body_and_stops_listening(self, world):
        wander = _field()
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        wander.add(position=(0.0, 0.0), heading=0.0)
        _frame(world, wander, bodies)
        held = [*bodies.bodies, *bodies.walls]
        assert len(held) == 5

        bodies.close()
        world.frame(DT)

        assert not any(body.alive for body in held)
        assert len(bodies) == 0
        # The world reports no more contacts to it and nothing is left to drive.
        bodies.collect(wander)
        bodies.drive(wander, DT)
        assert len(bodies) == 1, 'a figure still in the field is given a body again'

    def test_closing_twice_is_harmless(self, world):
        bodies = CrowdBodies(world, FIELD, radius=RADIUS)
        bodies.close()
        bodies.close()

        assert len(bodies) == 0 and bodies.walls == []


class TestInAThreadedWorld:
    def test_two_figures_meeting_in_a_world_that_steps_on_its_own_thread_turn_away(self):
        world = Physics(PhysicsDefinition(mode='thread', tickHz=120.0, colliders='explicit'))
        try:
            wander = _field()
            bodies = CrowdBodies(world, FIELD, radius=RADIUS)
            wander.add(position=(-1.5, 0.0), heading=np.pi / 2)
            wander.add(position=(1.5, 0.0), heading=-np.pi / 2)

            closest = 10.0
            started = time.monotonic()
            while time.monotonic() - started < 5.0 and bodies.turned < 2:
                _frame(world, wander, bodies)
                closest = min(closest, _closest(wander))
                time.sleep(DT)
        finally:
            world.close()

        assert bodies.turned == 2
        assert closest > 2 * RADIUS - 0.1


@pytest.fixture(scope='module')
def document():
    return parse_gltf(character_glb())


class TestAWanderingCrowdInAWorld:
    def test_a_crowd_without_a_world_has_no_bodies(self):
        assert WanderingCrowd(FIELD).bodies is None

    def test_the_crowd_updates_through_the_world_and_its_figures_keep_apart(self, world, document):
        crowd = WanderingCrowd((-3.0, 3.0, -3.0, 3.0), physics=world, radius=RADIUS,
                               speed=(1.0, 1.5), walk=(2.0, 5.0), stand=(0.5, 1.0))
        for _ in range(12):
            crowd.add(CharacterModel(load_gltf(document=document)))

        closest = 10.0
        for index in range(int(15.0 / DT)):
            crowd.update(DT)
            world.frame(DT)
            if index * DT > SPAWN_SETTLE:
                closest = min(closest, _closest(crowd.wander))

        assert len(crowd.bodies) == 12
        assert closest > 2 * RADIUS - 0.05
        placed = np.asarray([[t.translation[0], t.translation[2]] for t in crowd.transforms])
        assert placed == pytest.approx(crowd.wander.position, abs=1e-6)
        assert crowd.bodies.turned > 0
