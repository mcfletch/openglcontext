"""Emitters that make and move particles alike are drawn as one swarm (OpenGLContext.scenegraph.particleswarm)."""
from __future__ import annotations

import numpy as np
import pytest

from OpenGLContext.passes import webgpuwatch
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.nodepath import NodePath
from OpenGLContext.scenegraph.particles import ParticleEmitter
from OpenGLContext.scenegraph.particleswarm import ADDITIVE_SWARM_MINIMUM, SWARM_MINIMUM, Swarm, Swarms, swarms_of


class Path:
    """What a node path offers an emitter: the world matrix, one object while it does not change."""

    def __init__(self, x: float, depth: float = -10.0) -> None:
        self.matrix = np.eye(4)
        self.matrix[3, :3] = (x, 0.0, depth)

    def transformMatrix(self) -> np.ndarray:
        return self.matrix


def flame(**named) -> ParticleEmitter:
    fields = dict(rate=20.0, lifetime=10.0, speed=1.0, worldSpace=True, maxParticles=300, seed=3)
    fields.update(named)
    return ParticleEmitter(**fields)


def record(emitter: ParticleEmitter, path: Path, index: int = 0):
    modelview = np.eye(4)
    modelview[3, 2] = path.matrix[3, 2]
    return index, ((True, [], 0.0, None), modelview, np.eye(4), None, path, emitter)


def records(emitters: list[ParticleEmitter], depth: float = -10.0):
    return [record(each, Path(float(i), depth - i), i) for i, each in enumerate(emitters)]


def swarm_of(emitters: list[ParticleEmitter]) -> tuple[Swarm, list]:
    found = Swarms().gather(records(emitters))
    assert len(found) == 1, 'one swarm in the place of the emitters'
    return found[0][1][5], found


class TestWhichEmittersGather:
    def test_a_look_drawn_by_enough_emitters_is_one_record(self):
        emitters = [flame() for _ in range(SWARM_MINIMUM)]
        swarm, found = swarm_of(emitters)
        assert isinstance(swarm, Swarm)
        assert [each for each, _path in swarm._members] == emitters

    def test_fewer_than_the_minimum_are_drawn_each_by_itself(self):
        given = records([flame(blending='alpha') for _ in range(SWARM_MINIMUM - 1)])
        assert Swarms().gather(given) == given

    def test_looks_that_differ_are_swarms_of_their_own(self):
        emitters = [flame() for _ in range(SWARM_MINIMUM)] + [flame(size=2.0) for _ in range(SWARM_MINIMUM)]
        assert len(Swarms().gather(records(emitters))) == 2

    def test_rate_position_and_budget_do_not_make_a_look(self):
        emitters = [flame(rate=5.0 + i, maxParticles=100 + i, direction=(0.0, 1.0, float(i))) for i in range(SWARM_MINIMUM)]
        assert len(Swarms().gather(records(emitters))) == 1

    @pytest.mark.parametrize('own', [
        dict(worldSpace=False), dict(enabled=False), dict(colorRamp=ParticleEmitter(), colorKey=[0.0]),
    ])
    def test_an_emitter_that_keeps_its_own_pool_is_not_gathered(self, own):
        emitters = [flame() for _ in range(SWARM_MINIMUM)] + [flame(**own)]
        found = Swarms().gather(records(emitters))
        assert len(found) == 2
        assert any(pair[1][5] is emitters[-1] for pair in found)

    def test_a_look_that_has_a_swarm_keeps_it_below_the_minimum(self):
        swarms = Swarms()
        swarms.gather(records([flame() for _ in range(SWARM_MINIMUM)]))
        assert len(swarms.gather(records([flame()]))) == 1
        assert isinstance(swarms.gather(records([flame()]))[0][1][5], Swarm)

    def test_the_record_is_at_the_mean_depth_of_the_emitters(self):
        _swarm, found = swarm_of([flame() for _ in range(4)])
        assert found[0][1][1][3][2] == pytest.approx(-11.5)

    def test_other_nodes_pass_through(self):
        other = (0, ((True, [], 0.0, None), np.eye(4), np.eye(4), None, Path(0.0), object()))
        found = Swarms().gather([other] + records([flame() for _ in range(SWARM_MINIMUM)]))
        assert found[0] is other
        assert len(found) == 2

    def test_a_pass_may_name_a_lower_minimum_for_additive_looks(self):
        pair = [flame(blending='additive'), flame(blending='additive')]
        assert ADDITIVE_SWARM_MINIMUM == len(pair)
        assert isinstance(Swarms(additive_minimum=ADDITIVE_SWARM_MINIMUM).gather(records(pair))[0][1][5], Swarm)
        assert len(Swarms().gather(records(pair))) == 2

    def test_a_blended_look_needs_the_full_minimum_whatever_the_additive_one_is(self):
        pair = [flame(blending='alpha'), flame(blending='alpha')]
        given = records(pair)
        assert Swarms(additive_minimum=ADDITIVE_SWARM_MINIMUM).gather(given) == given

    def test_emitters_in_different_scopes_are_swarms_of_their_own(self):
        emitters = [flame() for _ in range(2 * SWARM_MINIMUM)]
        given = records(emitters)
        scope = {id(pair[1][4]): index % 2 for index, pair in enumerate(given)}
        found = Swarms().gather(given, scope=lambda path: scope[id(path)])
        assert len(found) == 2
        assert sorted(len(pair[1][5]._members) for pair in found) == [SWARM_MINIMUM, SWARM_MINIMUM]

    def test_an_emitter_alone_in_its_scope_is_drawn_by_itself(self):
        emitters = [flame() for _ in range(SWARM_MINIMUM + 1)]
        given = records(emitters)
        scope = {id(pair[1][4]): int(index == 0) for index, pair in enumerate(given)}
        found = Swarms().gather(given, scope=lambda path: scope[id(path)])
        drawn = [pair[1][5] for pair in found]
        assert emitters[0] in drawn
        swarms = [each for each in drawn if isinstance(each, Swarm)]
        assert len(swarms) == 1 and len(swarms[0]._members) == SWARM_MINIMUM

    def test_layer_entries_in_different_scopes_are_swarms_of_their_own(self):
        emitters = [flame() for _ in range(2 * SWARM_MINIMUM)]
        paths = [Path(float(index)) for index in range(len(emitters))]
        entries = [(None, path, each) for path, each in zip(paths, emitters, strict=True)]
        scope = {id(path): index % 2 for index, path in enumerate(paths)}
        found = Swarms().gather_nodes(entries, scope=lambda path: scope[id(path)])
        assert len(found) == 2 and all(isinstance(entry[2], Swarm) for entry in found)

    def test_emitters_in_one_scope_gather_as_they_do_without_one(self):
        given = records([flame() for _ in range(SWARM_MINIMUM)])
        found = Swarms().gather(given, scope=lambda path: ())
        assert isinstance(found[0][1][5], Swarm)

    def test_a_pass_names_the_minimum_of_the_swarms_it_makes(self):
        holder = type('Pass', (), {})()
        assert swarms_of(holder, ADDITIVE_SWARM_MINIMUM).additive_minimum == ADDITIVE_SWARM_MINIMUM
        assert swarms_of(type('Pass', (), {})()).additive_minimum == SWARM_MINIMUM

    def test_a_pass_has_the_swarms_it_made(self):
        holder = type('Pass', (), {})()
        assert swarms_of(holder) is swarms_of(holder)


class TestASwarmEmits:
    def test_each_member_emits_at_its_own_rate_from_where_it_stands(self):
        emitters = [flame(rate=10.0 * (i + 1)) for i in range(4)]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        for now in np.arange(0.1, 1.01, 0.1):
            swarm.advance(float(now))
        assert swarm.pool.live == pytest.approx(10 + 20 + 30 + 40, abs=4)
        positions = swarm.pool.position[:swarm.pool.live, 0]
        for i in range(4):
            assert (np.abs(positions - i) < 1.5).sum() > 0
        assert swarm.pool.age[:swarm.pool.live].max() == pytest.approx(0.9, abs=0.15)

    def test_the_emitters_pools_are_left_empty(self):
        emitters = [flame() for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        swarm.advance(0.5)
        assert all(each.pool.live == 0 for each in emitters)

    def test_particles_made_by_a_member_by_hand_join_the_swarm(self):
        emitters = [flame(rate=0.0) for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        emitters[1].burst_at((3.0, 0.0, 0.0), count=7)
        swarm.advance(0.0)
        assert swarm.pool.live == 7
        assert emitters[1].pool.live == 0

    def test_a_member_already_running_has_its_prewarm_in_the_swarm(self):
        emitters = [flame(rate=10.0, prewarm=1.0, lifetime=10.0) for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        assert swarm.pool.live == pytest.approx(40, abs=4)
        before = swarm.pool.live
        swarm.advance(0.0)
        assert swarm.pool.live == before

    def test_a_swarm_that_gathers_more_emitters_holds_more_particles(self):
        emitters = [flame(maxParticles=10) for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        assert swarm.pool.capacity == 40
        swarm.gather([(each, Path(0.0)) for each in emitters + [flame(maxParticles=50)]])
        assert swarm.pool.capacity == 90

    def test_a_swarm_draws_its_look(self):
        emitters = [flame(size=0.7, endSize=0.2, blending='alpha') for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        look = swarm.look()
        assert look.size_range == (pytest.approx(1.0), pytest.approx(0.2 / 0.7))
        assert look.blending == 'alpha'

    def test_a_particle_is_drawn_at_its_look_times_its_scale(self):
        emitters = [flame(size=0.7, endSize=0.2, sizeVariation=0.0) for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        swarm.advance(0.5)
        live = swarm.pool.live
        assert live > 0
        assert swarm.pool.scale[:live] == pytest.approx([0.7] * live)
        assert swarm.pool.size[:live] == pytest.approx([0.7] * live)


class TestASwarmFollowsItsMembers:
    """The arrays a swarm emits from are made again where a member changes."""

    @staticmethod
    def running(**named):
        emitters = [flame(**{'rate': 10.0, **named}) for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        return swarm, emitters

    def test_a_member_that_is_moved_emits_from_where_it_is_now(self):
        swarm, emitters = self.running(speed=0.0)
        paths = [path for _emitter, path in swarm._members]
        paths[2].matrix = paths[2].matrix.copy()
        paths[2].matrix[3, :3] = (50.0, 0.0, 0.0)
        for now in np.arange(0.1, 1.01, 0.1):
            swarm.advance(float(now))
        assert (swarm.pool.position[:swarm.pool.live, 0] > 40.0).sum() > 5

    def test_a_rate_set_on_a_member_is_the_rate_it_emits_at(self):
        swarm, emitters = self.running()
        emitters[0].rate = 0.0
        emitters[1].rate = 0.0
        emitters[2].rate = 0.0
        emitters[3].rate = 0.0
        before = swarm.pool.live
        swarm.advance(1.0)
        assert swarm.pool.live == before

    def test_a_burst_released_on_a_member_comes_out_of_the_swarm(self):
        swarm, emitters = self.running(burst=25, rate=0.0, burstOnStart=False)
        swarm.advance(0.1)
        assert swarm.pool.live == 0
        emitters[3].fire()
        swarm.advance(0.2)
        assert swarm.pool.live == 25

    def test_a_member_added_to_the_swarm_emits(self):
        swarm, emitters = self.running()
        extra = flame(rate=100.0)
        swarm.gather(swarm._members + [(extra, Path(7.0))])
        for now in np.arange(0.1, 1.01, 0.1):
            swarm.advance(float(now))
        assert (np.abs(swarm.pool.position[:swarm.pool.live, 0] - 7.0) < 2.0).sum() >= 40

    def test_the_fraction_of_a_particle_owed_survives_a_change_of_members(self):
        swarm, emitters = self.running()
        swarm.advance(0.05)
        members = list(swarm._members)
        swarm.gather(members[:3])
        swarm.advance(0.1)
        swarm.gather(members)
        swarm.advance(0.15)
        swarm.advance(0.2)
        assert swarm.pool.live == pytest.approx(10 * 0.2 * 3.5, abs=3)


class TestTheNearestMember:
    def test_the_sphere_is_the_nearest_emitter_and_its_reach(self):
        emitters = [flame() for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        view = np.eye(4)
        view[3, 2] = -5.0
        centre, radius = swarm.nearestSphere(view)
        # The paths put the members at x = 0..3, z = -10..-13; seen from z = -5 the first is nearest.
        assert centre == pytest.approx((0.0, 0.0, -10.0))
        assert radius == pytest.approx(swarm._reach())


class TestTheKeyFollowsTheFields:
    CHANGED = {
        'lifetime': 3.0, 'lifetimeVariation': 0.9, 'speed': 7.0, 'speedVariation': 0.9, 'spread': 1.0, 'gravity': (0.0, 2.0, 0.0), 'drag': 3.0,
        'size': 4.0, 'endSize': 5.0, 'sizeVariation': 0.8, 'spin': 2.0, 'spinVariation': 0.7, 'color': (0.1, 0.2, 0.3), 'endColor': (0.4, 0.5, 0.6),
        'alpha': 0.2, 'endAlpha': 0.3, 'texture': 'other.png', 'upright': True, 'sheetColumns': 2, 'sheetRows': 2, 'shape': 'line', 'blending': 'alpha',
    }

    def test_every_field_of_the_look_is_in_the_key(self):
        from OpenGLContext.scenegraph.particles import SWARM_FIELDS

        assert set(self.CHANGED) == set(SWARM_FIELDS)
        for name, value in self.CHANGED.items():
            emitter = flame()
            held = emitter.swarmKey()
            setattr(emitter, name, value)
            assert emitter.swarmKey() != held, name

    @pytest.mark.parametrize('name, value', [('enabled', False), ('worldSpace', False)])
    def test_a_field_that_keeps_an_emitter_out_takes_it_out(self, name, value):
        emitter = flame()
        assert emitter.swarmKey() is not None
        setattr(emitter, name, value)
        assert emitter.swarmKey() is None

    def test_an_emitter_not_drawn_is_out(self):
        emitter = flame()
        emitter.drawn = False
        assert emitter.swarmKey() is None

    def test_what_is_not_the_look_is_not_in_the_key(self):
        emitter = flame()
        held = emitter.swarmKey()
        for name, value in dict(rate=3.0, maxParticles=7, seed=9, direction=(1.0, 0.0, 0.0), burst=4).items():
            setattr(emitter, name, value)
        assert emitter.swarmKey() == held


class TestEmittersOfOneLookAtDifferentScales:
    """Where particles keep a scale of their own, emitters whose speed, gravity and sizes differ by one factor are one swarm."""

    SCALES = (0.5, 0.8, 1.2, 2.0)

    @pytest.fixture(autouse=True)
    def scaled_pool(self, monkeypatch):
        """The pool's ``emit_many``, with what each call was given recorded."""
        from OpenGLContext.scenegraph import particlesim
        made = []
        real = particlesim.ParticlePool.emit_many

        def emit_many(pool, counts, positions, velocities, *args, scale=None, **named):
            made.append((np.array(counts), scale, named))
            return real(pool, counts, positions, velocities, *args, scale=scale, **named)

        monkeypatch.setattr(particlesim.ParticlePool, 'emit_many', emit_many)
        self.made = made

    @staticmethod
    def sized(scale: float, **named) -> ParticleEmitter:
        fields = dict(size=scale, endSize=0.2 * scale, speed=1.5 * scale, gravity=(0.0, -0.8 * scale, 0.0))
        fields.update(named)
        return flame(**fields)

    def test_they_are_one_swarm(self):
        emitters = [self.sized(scale) for scale in self.SCALES]
        assert len(Swarms().gather(records(emitters))) == 1

    def test_a_look_whose_fields_differ_by_other_than_one_factor_is_a_swarm_of_its_own(self):
        emitters = [self.sized(scale) for scale in self.SCALES] + [self.sized(scale, speed=3.0 * scale) for scale in self.SCALES]
        assert len(Swarms().gather(records(emitters))) == 2

    def test_the_swarm_is_the_look_at_a_scale_of_one(self):
        swarm, _found = swarm_of([self.sized(scale) for scale in self.SCALES])
        assert swarm.size == pytest.approx(1.0)
        assert swarm.endSize == pytest.approx(0.2)
        assert swarm.speed == pytest.approx(1.5)
        assert swarm.gravity == pytest.approx([0.0, -0.8, 0.0])

    def test_each_member_emits_at_its_own_scale(self):
        emitters = [self.sized(scale) for scale in self.SCALES]
        swarm, _found = swarm_of(emitters)
        swarm.advance(0.0)
        swarm.advance(0.5)
        counts, scale, named = self.made[-1]
        assert counts.any()
        assert scale == pytest.approx(self.SCALES)
        assert named['size'] == 1.0

    def test_a_member_throws_its_particles_at_its_own_speed(self):
        emitters = [self.sized(scale, direction=(0.0, 1.0, 0.0)) for scale in self.SCALES]
        swarm, _found = swarm_of(emitters)
        roster = swarm._rostered()
        assert roster.velocities[:, 1] == pytest.approx([1.5 * scale for scale in self.SCALES])

    def test_the_swarm_reaches_as_far_as_its_largest_member(self):
        emitters = [self.sized(scale) for scale in self.SCALES]
        swarm, _found = swarm_of(emitters)
        swarm._rostered()
        assert swarm._reach() == pytest.approx(max(each._reach() for each in emitters))

    def test_the_particles_an_emitter_made_alone_join_at_its_scale(self):
        emitters = [self.sized(scale) for scale in self.SCALES]
        emitters[3].pool.spawn(np.zeros((3, 3)), np.zeros((3, 3)), lifetime=5.0, size=2.0)
        swarm, _found = swarm_of(emitters)
        swarm._rostered()
        assert swarm.pool.live == 3
        assert swarm.pool.scale[:3] == pytest.approx([2.0] * 3)
        assert swarm.pool.size[:3] == pytest.approx([4.0] * 3)

    def test_without_a_scale_in_the_pool_each_look_is_a_swarm_of_its_own(self, monkeypatch):
        from OpenGLContext.scenegraph import particles
        monkeypatch.setattr(particles, 'POOL_SCALES', False)
        emitters = [self.sized(scale) for scale in self.SCALES for _ in range(SWARM_MINIMUM)]
        assert len(Swarms().gather(records(emitters))) == len(self.SCALES)


class CountingPath(NodePath):
    """A node path that counts how often its world matrix is asked for."""

    asked = 0

    def transformMatrix(self):
        self.asked += 1
        return super().transformMatrix()


class TestARosterHeldByAStamp:
    """Where the swarm is given the changes of the pass, a roster is kept while no signal came from its members and the nodes above them."""

    @staticmethod
    def formed(count=4, **named):
        changes = webgpuwatch.Changes()
        placed = []
        for index in range(count):
            emitter = flame(rate=10.0, **named)
            transform = basenodes.Transform(translation=(float(index), 0.0, -10.0), children=[emitter])
            placed.append((emitter, CountingPath([transform, emitter]), transform))
        swarms = Swarms(changes=changes)
        members = [(emitter, path) for emitter, path, _transform in placed]
        (swarm, _found), = swarms.form(members)
        return swarm, swarms, placed, changes

    def test_the_members_are_not_read_while_nothing_changed(self):
        swarm, swarms, placed, _changes = self.formed()
        first = swarm._rostered()
        for _emitter, path, _transform in placed:
            path.asked = 0
        swarms.form([(emitter, path) for emitter, path, _transform in placed])
        assert swarm._rostered() is first
        assert [path.asked for _emitter, path, _transform in placed] == [0, 0, 0, 0]

    def test_a_member_that_is_moved_is_read_again(self):
        swarm, _swarms, placed, _changes = self.formed()
        first = swarm._rostered()
        placed[2][2].translation = (50.0, 0.0, -10.0)
        second = swarm._rostered()
        assert second is not first
        assert second.origins[2][0] == pytest.approx(50.0)

    def test_a_field_set_on_a_member_is_read_again(self):
        swarm, _swarms, placed, _changes = self.formed()
        first = swarm._rostered()
        placed[1][0].rate = 99.0
        second = swarm._rostered()
        assert second is not first
        assert second.rates[1] == pytest.approx(99.0)

    def test_a_burst_released_on_a_member_is_taken(self):
        swarm, _swarms, placed, _changes = self.formed(burst=25, burstOnStart=False)
        first = swarm._rostered()
        placed[3][0].fire()
        second = swarm._rostered()
        assert second is not first
        assert second.owed[3] == pytest.approx(25.0)

    def test_other_members_are_a_roster_of_their_own(self):
        swarm, swarms, placed, _changes = self.formed()
        first = swarm._rostered()
        extra = flame(rate=10.0)
        swarm.gather(swarm._members + [(extra, CountingPath([extra]))])
        assert swarm._rostered() is not first

    def test_a_swarm_with_no_changes_reads_its_members_every_time(self):
        emitters = [flame() for _ in range(4)]
        swarm, _found = swarm_of(emitters)
        first = swarm._rostered()
        assert swarm._rostered() is first
