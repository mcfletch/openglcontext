"""The particle pool and the emitter node: everything except the drawing.

A particle system is a simulation with a renderer bolted on, and the simulation
is numpy arrays.  So all of the interesting behaviour -- birth, motion, ageing,
death, compaction, budget -- is asserted about here with no GL context at all.
"""

import math
import types
import tracemalloc

import numpy as np
import pytest

from OpenGLContext.events import systemtime
from OpenGLContext.scenegraph import particles
from OpenGLContext.video.clock import FixedStepClock


def pool(capacity=16, **named):
    return particles.ParticlePool(capacity=capacity, **named)


class TestEmission:
    def test_a_new_pool_is_empty(self):
        assert pool().live == 0

    def test_emitting_makes_particles(self):
        p = pool()
        assert p.emit(5) == 5
        assert p.live == 5

    def test_emission_is_capped_by_the_capacity(self):
        p = pool(capacity=4)
        assert p.emit(10) == 4
        assert p.live == 4

    def test_a_full_pool_emits_nothing_more(self):
        p = pool(capacity=4)
        p.emit(4)
        assert p.emit(3) == 0

    def test_particles_start_where_they_were_emitted(self):
        p = pool()
        p.emit(3, position=(1.0, 2.0, 3.0))
        assert np.allclose(p.position[:3], (1.0, 2.0, 3.0))

    def test_particles_start_with_the_given_velocity(self):
        p = pool()
        p.emit(2, velocity=(0.0, 5.0, 0.0), spread=0.0, speed_variation=0.0)
        assert np.allclose(p.velocity[:2], (0.0, 5.0, 0.0))

    def test_spread_scatters_the_direction_without_changing_the_speed(self):
        p = pool(capacity=64, seed=1)
        p.emit(64, velocity=(0.0, 4.0, 0.0), spread=math.pi / 4,
               speed_variation=0.0)
        speeds = np.linalg.norm(p.velocity[:64], axis=1)
        assert np.allclose(speeds, 4.0, atol=1e-4)
        assert p.velocity[:64, 0].std() > 0.1

    def test_zero_spread_gives_a_perfectly_straight_jet(self):
        p = pool(capacity=32, seed=1)
        p.emit(32, velocity=(0.0, 4.0, 0.0), spread=0.0, speed_variation=0.0)
        assert p.velocity[:32, 0].std() == pytest.approx(0.0, abs=1e-6)

    def test_speed_variation_scatters_the_speed(self):
        p = pool(capacity=64, seed=2)
        p.emit(64, velocity=(0.0, 4.0, 0.0), spread=0.0, speed_variation=0.5)
        speeds = np.linalg.norm(p.velocity[:64], axis=1)
        assert speeds.std() > 0.1
        assert speeds.min() > 0.0

    def test_lifetime_variation_scatters_the_lifetime(self):
        p = pool(capacity=64, seed=3)
        p.emit(64, lifetime=2.0, lifetime_variation=0.5)
        assert p.lifetime[:64].std() > 0.1
        assert p.lifetime[:64].min() > 0.0

    def test_every_particle_gets_its_own_random_number(self):
        """One number per particle is what lets a shader vary them for free."""
        p = pool(capacity=32, seed=4)
        p.emit(32)
        assert len(set(p.random[:32].tolist())) > 20

    def test_particles_start_unaged(self):
        p = pool()
        p.emit(4)
        assert not p.age[:4].any()

    def test_a_lifetime_of_zero_is_refused_rather_than_dividing_by_zero(self):
        p = pool()
        p.emit(2, lifetime=0.0)
        assert (p.lifetime[:2] > 0.0).all()


class TestEmissionFromManyPlaces:
    """``emit_many`` is ``emit`` for several places at once."""

    STYLE = dict(spread=0.4, speed_variation=0.3, lifetime=2.0, lifetime_variation=0.2,
                 size=1.0, size_variation=0.3, spin=1.0, spin_variation=0.5, turned=True)

    def test_one_place_draws_what_emit_draws(self):
        once, many = pool(capacity=64, seed=3), pool(capacity=64, seed=3)
        once.emit(9, position=(1.0, 2.0, 3.0), velocity=(0.0, 2.0, 0.0), **self.STYLE)
        many.emit_many([9], np.array([[1.0, 2.0, 3.0]]), np.array([[0.0, 2.0, 0.0]]), **self.STYLE)
        assert many.live == 9
        for name in ('position', 'velocity', 'age', 'lifetime', 'size', 'rotation', 'spin', 'random'):
            assert np.allclose(getattr(many, name)[:9], getattr(once, name)[:9], atol=1e-5), name

    def test_each_place_gets_its_own_count_position_and_direction(self):
        p = pool(capacity=64, seed=1)
        made = p.emit_many([2, 0, 3], np.array([[1.0, 0, 0], [5.0, 0, 0], [9.0, 0, 0]]),
                           np.array([[0, 3.0, 0], [0, 0, 1.0], [4.0, 0, 0]]), spread=0.0)
        assert made == 5
        assert np.allclose(p.position[:5, 0], [1, 1, 9, 9, 9])
        assert np.allclose(p.velocity[:2], (0, 3, 0))
        assert np.allclose(p.velocity[2:5], (4, 0, 0))

    def test_a_spread_keeps_each_speed_and_stays_in_the_cone_about_its_own_axis(self):
        p = pool(capacity=400, seed=2)
        p.emit_many([200, 200], np.zeros((2, 3)), np.array([[0, 5.0, 0], [5.0, 0, 0]]), spread=0.3)
        speeds = np.linalg.norm(p.velocity[:400], axis=1)
        assert np.allclose(speeds, 5.0, atol=1e-3)
        up, along = p.velocity[:200] / 5.0, p.velocity[200:400] / 5.0
        assert (up[:, 1] >= math.cos(0.3) - 1e-4).all()
        assert (along[:, 0] >= math.cos(0.3) - 1e-4).all()

    def test_a_pool_that_is_full_drops_the_last_rows(self):
        p = pool(capacity=5)
        assert p.emit_many([3, 3], np.array([[1.0, 0, 0], [2.0, 0, 0]]), np.zeros((2, 3))) == 5
        assert np.allclose(p.position[:5, 0], [1, 1, 1, 2, 2])

    def test_a_place_with_no_speed_throws_nothing(self):
        p = pool()
        p.emit_many([2], np.zeros((1, 3)), np.zeros((1, 3)), spread=1.0, speed_variation=0.5)
        assert not p.velocity[:2].any()

    def test_a_row_of_zeros_throws_every_way(self):
        rows = particles.cone_directions_rows(np.random.default_rng(1), np.zeros((4, 3)), 0.5)
        assert np.allclose(np.linalg.norm(rows, axis=1), 1.0)

    def test_nothing_asked_for_makes_nothing(self):
        assert pool().emit_many([0, 0], np.zeros((2, 3)), np.zeros((2, 3))) == 0


class TestStepping:
    def test_particles_move_along_their_velocity(self):
        p = pool()
        p.emit(1, position=(0.0, 0.0, 0.0), velocity=(1.0, 0.0, 0.0),
               spread=0.0, speed_variation=0.0)
        p.step(0.5)
        assert np.allclose(p.position[0], (0.5, 0.0, 0.0))

    def test_gravity_bends_the_path(self):
        p = pool()
        p.emit(1, velocity=(0.0, 0.0, 0.0))
        p.step(1.0, gravity=(0.0, -10.0, 0.0))
        assert p.velocity[0][1] == pytest.approx(-10.0)
        assert p.position[0][1] < 0.0

    def test_drag_slows_particles_down(self):
        p = pool()
        p.emit(1, velocity=(10.0, 0.0, 0.0), spread=0.0, speed_variation=0.0)
        p.step(0.1, drag=5.0)
        assert 0.0 < p.velocity[0][0] < 10.0

    def test_drag_never_reverses_a_particle(self):
        """A large step with heavy drag must not push the particle backwards."""
        p = pool()
        p.emit(1, velocity=(10.0, 0.0, 0.0), spread=0.0, speed_variation=0.0)
        p.step(10.0, drag=50.0)
        assert p.velocity[0][0] >= 0.0

    def test_particles_age(self):
        p = pool()
        p.emit(1, lifetime=2.0, lifetime_variation=0.0)
        p.step(0.5)
        assert p.age[0] == pytest.approx(0.5)

    def test_particles_spin(self):
        """Starting angles are random, so it is the change that is asserted.

        Emitting every particle at rotation zero makes a cloud of sprites all
        pointing the same way, which reads as a grid rather than as smoke.
        """
        p = pool(seed=5)
        p.emit(1, spin=2.0, spin_variation=0.0)
        before = float(p.rotation[0])
        p.step(0.5)
        assert float(p.rotation[0]) - before == pytest.approx(1.0)

    def test_stepping_an_empty_pool_changes_nothing(self):
        p = pool()
        before = (p.position.copy(), p.velocity.copy(), p.age.copy())
        p.step(0.1, gravity=(0.0, -9.8, 0.0))
        assert p.live == 0
        assert np.array_equal(p.position, before[0])
        assert np.array_equal(p.velocity, before[1])
        assert np.array_equal(p.age, before[2])

    def test_a_zero_step_changes_nothing(self):
        p = pool()
        p.emit(1, velocity=(1.0, 0.0, 0.0), spread=0.0, speed_variation=0.0)
        before = p.position[0].copy()
        p.step(0.0)
        assert np.allclose(p.position[0], before)


class TestDeath:
    def test_a_particle_past_its_lifetime_is_gone(self):
        p = pool()
        p.emit(1, lifetime=1.0, lifetime_variation=0.0)
        p.step(1.5)
        assert p.live == 0

    def test_survivors_are_kept(self):
        p = pool()
        p.emit(1, lifetime=0.5, lifetime_variation=0.0)
        p.emit(1, lifetime=5.0, lifetime_variation=0.0)
        p.step(1.0)
        assert p.live == 1
        assert p.lifetime[0] == pytest.approx(5.0)

    def test_the_living_stay_packed_at_the_front(self):
        """A contiguous live prefix is what makes the GPU upload one slice."""
        p = pool(capacity=8)
        for index in range(6):
            p.emit(1, lifetime=1.0 + index, lifetime_variation=0.0,
                   position=(float(index), 0.0, 0.0))
        p.step(3.5)                                  # kills lifetimes 1, 2, 3
        assert p.live == 3
        assert sorted(p.position[:3, 0].tolist()) == [3.0, 4.0, 5.0]

    def test_dying_frees_room_for_new_particles(self):
        p = pool(capacity=2)
        p.emit(2, lifetime=1.0, lifetime_variation=0.0)
        p.step(2.0)
        assert p.emit(2) == 2

    def test_compaction_does_not_disturb_the_survivors_state(self):
        p = pool(capacity=4)
        p.emit(1, lifetime=0.1, lifetime_variation=0.0)
        p.emit(1, lifetime=9.0, lifetime_variation=0.0,
               velocity=(3.0, 0.0, 0.0), spread=0.0, speed_variation=0.0)
        p.step(0.5)
        assert p.live == 1
        assert p.velocity[0][0] == pytest.approx(3.0)


class TestLifeFraction:
    def test_a_new_particle_is_at_the_start_of_its_life(self):
        p = pool()
        p.emit(1, lifetime=2.0, lifetime_variation=0.0)
        assert p.life_fraction()[0] == pytest.approx(0.0)

    def test_half_way_through_reads_one_half(self):
        p = pool()
        p.emit(1, lifetime=2.0, lifetime_variation=0.0)
        p.step(1.0)
        assert p.life_fraction()[0] == pytest.approx(0.5)

    def test_the_fraction_covers_only_the_living(self):
        p = pool(capacity=8)
        p.emit(3)
        assert p.life_fraction().shape == (3,)


class TestInstanceData:
    """What the GPU is handed: one row per living particle."""

    def test_one_row_per_living_particle(self):
        p = pool(capacity=8)
        p.emit(5)
        assert p.instances().shape == (5, particles.INSTANCE_FLOATS)

    def test_an_empty_pool_yields_an_empty_array_rather_than_none(self):
        assert pool().instances().shape == (0, particles.INSTANCE_FLOATS)

    def test_the_rows_are_float32_and_contiguous(self):
        p = pool()
        p.emit(3)
        rows = p.instances()
        assert rows.dtype == np.float32
        assert rows.flags['C_CONTIGUOUS']

    def test_the_first_three_columns_are_the_position(self):
        p = pool()
        p.emit(1, position=(1.0, 2.0, 3.0))
        assert np.allclose(p.instances()[0, :3], (1.0, 2.0, 3.0))

    def test_the_life_fraction_travels_with_each_particle(self):
        p = pool()
        p.emit(1, lifetime=4.0, lifetime_variation=0.0)
        p.step(1.0)
        assert p.instances()[0, particles.INSTANCE_LIFE] == pytest.approx(0.25)

    def test_the_instance_buffer_is_reused_between_frames(self):
        """A pool that reallocated every frame would churn for no reason."""
        p = pool()
        p.emit(4)
        assert p.instances().base is p.instances().base


class TestBudget:
    def test_the_pool_reports_how_full_it_is(self):
        p = pool(capacity=10)
        p.emit(4)
        assert p.capacity == 10
        assert p.live == 4

    def test_clearing_kills_everything_at_once(self):
        p = pool()
        p.emit(8)
        p.clear()
        assert p.live == 0

    def test_a_pool_sizes_its_arrays_once(self):
        p = pool(capacity=100)
        assert p.position.shape == (100, 3)
        assert p.age.shape == (100,)

    def test_stepping_a_full_pool_allocates_little(self):
        p = pool(capacity=2000, seed=9)
        p.emit(2000, lifetime=1000.0)
        p.step(0.016)
        tracemalloc.start()
        before = tracemalloc.take_snapshot()
        for _ in range(30):
            p.step(0.016, gravity=(0.0, -9.8, 0.0), drag=0.1)
        after = tracemalloc.take_snapshot()
        tracemalloc.stop()
        grew = sum(entry.size_diff for entry in after.compare_to(before, 'filename'))
        assert grew < 65536, 'stepping allocated %d bytes' % (grew,)


class TestReproducibility:
    def test_a_seeded_pool_repeats_itself(self):
        first, second = pool(capacity=32, seed=11), pool(capacity=32, seed=11)
        for each in (first, second):
            each.emit(32, velocity=(0, 3, 0), spread=0.5)
            each.step(0.1)
        assert np.allclose(first.position[:32], second.position[:32])

    def test_two_different_seeds_differ(self):
        first, second = pool(capacity=32, seed=1), pool(capacity=32, seed=2)
        for each in (first, second):
            each.emit(32, velocity=(0, 3, 0), spread=0.5)
        assert not np.allclose(first.velocity[:32], second.velocity[:32])


class TestEmitterNode:
    """The scenegraph node: a pool, a rate, and the shape of what comes out."""

    def test_it_starts_with_no_particles(self):
        assert particles.ParticleEmitter().pool.live == 0

    def test_a_continuous_emitter_fills_up_over_time(self):
        emitter = particles.ParticleEmitter(rate=100.0, maxParticles=64,
                                            lifetime=10.0)
        emitter.simulate(0.1)
        assert emitter.pool.live == 10

    def test_fractional_emission_accumulates_rather_than_being_lost(self):
        """At 10/s and 1/60 s a frame, a naive int() emits nothing, ever."""
        emitter = particles.ParticleEmitter(rate=10.0, maxParticles=64,
                                            lifetime=10.0)
        for _ in range(60):
            emitter.simulate(1.0 / 60.0)
        assert emitter.pool.live == pytest.approx(10, abs=1)

    def test_a_burst_emits_once_and_then_stops(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=20, maxParticles=64,
                                            lifetime=10.0)
        emitter.simulate(0.1)
        assert emitter.pool.live == 20
        emitter.simulate(0.1)
        assert emitter.pool.live == 20

    def test_a_burst_can_be_fired_again(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=5, maxParticles=64,
                                            lifetime=10.0)
        emitter.simulate(0.1)
        emitter.fire()
        emitter.simulate(0.1)
        assert emitter.pool.live == 10

    def test_a_disabled_emitter_emits_nothing(self):
        emitter = particles.ParticleEmitter(rate=100.0, enabled=False,
                                            maxParticles=64, lifetime=10.0)
        emitter.simulate(0.1)
        assert emitter.pool.live == 0

    def test_a_disabled_emitter_still_ages_what_is_already_out(self):
        """Switching an emitter off should let its smoke clear, not freeze it."""
        emitter = particles.ParticleEmitter(rate=100.0, maxParticles=64,
                                            lifetime=1.0, lifetimeVariation=0.0)
        emitter.simulate(0.1)
        emitter.enabled = False
        for _ in range(20):
            emitter.simulate(0.1)
        assert emitter.pool.live == 0

    def test_gravity_and_drag_reach_the_pool(self):
        emitter = particles.ParticleEmitter(
            rate=0.0, burst=1, maxParticles=4, lifetime=10.0,
            gravity=(0.0, -10.0, 0.0), speed=0.0, spread=0.0)
        for _ in range(10):
            emitter.simulate(0.1)
        assert emitter.pool.velocity[0][1] < -5.0

    def test_the_pool_is_sized_by_max_particles(self):
        assert particles.ParticleEmitter(maxParticles=250).pool.capacity == 250

    def test_changing_max_particles_resizes_the_pool(self):
        emitter = particles.ParticleEmitter(maxParticles=8)
        emitter.maxParticles = 32
        emitter.simulate(0.0)
        assert emitter.pool.capacity == 32

    def test_a_long_frame_is_clamped_so_a_hitch_does_not_teleport_everything(self):
        """A window drag or a stalled upload gives a frame of seconds.

        Integrating it honestly throws every particle out of sight; losing the
        time is the lesser artefact, and it is the same clamp a fixed-timestep
        physics loop applies for the same reason.
        """
        emitter = particles.ParticleEmitter(
            rate=0.0, burst=1, maxParticles=4, lifetime=1000.0,
            speed=10.0, speedVariation=0.0, spread=0.0,
            direction=(1.0, 0.0, 0.0), gravity=(0.0, 0.0, 0.0))
        emitter.simulate(60.0)
        assert emitter.pool.position[0][0] == pytest.approx(
            10.0 * particles.MAX_STEP)

    def test_a_negative_step_is_ignored(self):
        emitter = particles.ParticleEmitter(rate=10.0, maxParticles=64)
        emitter.simulate(-1.0)
        assert emitter.pool.live == 0

    def test_the_emitter_reports_its_load_for_a_debug_overlay(self):
        emitter = particles.ParticleEmitter(rate=100.0, maxParticles=64,
                                            lifetime=10.0)
        emitter.simulate(0.2)
        assert emitter.particleCount == emitter.pool.live


class TestGoingOffWhenTheSceneLoads:
    """A burst emitter fires once on start, and sometimes must not.

    An explosion put in a scene to be *fired later* would otherwise go off at
    the emitter's own origin the moment the scene is first drawn — one stray
    detonation at the middle of the world, every time a level loads.
    """

    def test_a_burst_emitter_goes_off_on_its_own_by_default(self):
        """What a firework or a one-shot puff in an authored scene wants."""
        emitter = particles.ParticleEmitter(rate=0.0, burst=8, maxParticles=64,
                                            lifetime=10.0)
        emitter.simulate(0.1)
        assert emitter.pool.live == 8

    def test_it_can_be_told_to_wait_to_be_asked(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=8, maxParticles=64,
                                            lifetime=10.0, burstOnStart=False)
        emitter.simulate(0.1)
        assert emitter.pool.live == 0

    def test_one_that_waits_still_fires_when_it_is_asked(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=8, maxParticles=64,
                                            lifetime=10.0, burstOnStart=False)
        emitter.simulate(0.1)
        emitter.fire()
        emitter.simulate(0.1)
        assert emitter.pool.live == 8

    def test_one_that_waits_still_bursts_where_it_is_told(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=3, maxParticles=64,
                                            lifetime=10.0, burstOnStart=False,
                                            worldSpace=True)
        assert emitter.burst_at((4.0, 0.0, 0.0)) == 3


class TestBurstingSomewhereElse:
    """One emitter, many places: what a shotgun's eight impacts need.

    Each burst is styled by this emitter, so a kind of effect is one node
    however many of it are on screen; the alternative is a node per impact,
    and a firefight asks for a dozen a second.
    """

    def emitter(self, **named):
        fields = dict(rate=0.0, burst=6, maxParticles=64, lifetime=10.0,
                      speed=0.0, spread=0.0, worldSpace=True)
        fields.update(named)
        return particles.ParticleEmitter(**fields)

    def test_a_burst_appears_where_it_was_asked_for(self):
        emitter = self.emitter()
        emitter.burst_at((5.0, 1.0, -2.0))
        assert np.allclose(emitter.pool.position[0], (5.0, 1.0, -2.0))

    def test_two_bursts_in_one_frame_land_in_two_places(self):
        """Eight pellets from one point would throw the shot's spread away."""
        emitter = self.emitter(burst=2)
        emitter.burst_at((1.0, 0.0, 0.0))
        emitter.burst_at((9.0, 0.0, 0.0))
        assert emitter.pool.live == 4
        assert np.allclose(emitter.pool.position[0], (1.0, 0.0, 0.0))
        assert np.allclose(emitter.pool.position[2], (9.0, 0.0, 0.0))

    def test_it_throws_particles_the_way_it_is_told(self):
        """An impact is oriented by the surface normal it happened on."""
        emitter = self.emitter(speed=3.0, speedVariation=0.0)
        emitter.burst_at((0.0, 0.0, 0.0), direction=(1.0, 0.0, 0.0))
        assert emitter.pool.velocity[0][0] == pytest.approx(3.0)

    def test_without_a_direction_it_uses_its_own(self):
        emitter = self.emitter(speed=2.0, speedVariation=0.0,
                               direction=(0.0, 0.0, 1.0))
        emitter.burst_at((0.0, 0.0, 0.0))
        assert emitter.pool.velocity[0][2] == pytest.approx(2.0)

    def test_the_count_can_be_overridden(self):
        emitter = self.emitter(burst=6)
        emitter.burst_at((0.0, 0.0, 0.0), count=2)
        assert emitter.pool.live == 2

    def test_a_burst_of_nothing_emits_nothing(self):
        emitter = self.emitter()
        emitter.burst_at((0.0, 0.0, 0.0), count=0)
        assert emitter.pool.live == 0

    def test_a_disabled_emitter_bursts_nothing(self):
        """The intensity setting switches an effect off; it must stay off."""
        emitter = self.emitter(enabled=False)
        emitter.burst_at((0.0, 0.0, 0.0))
        assert emitter.pool.live == 0

    def test_it_does_not_disturb_the_continuous_emission(self):
        """An impact burst must not eat the fractional rate a flame is keeping."""
        emitter = self.emitter(rate=10.0, burst=0)
        emitter.simulate(0.05)                  # half a particle owed
        assert emitter.pool.live == 0
        emitter.burst_at((0.0, 0.0, 0.0), count=1)
        emitter.simulate(0.05)
        assert emitter.pool.live == 2           # the burst, and the owed one

    def test_a_full_pool_refuses_rather_than_growing(self):
        emitter = self.emitter(burst=10, maxParticles=12)
        emitter.burst_at((0.0, 0.0, 0.0))
        emitter.burst_at((0.0, 0.0, 0.0))
        assert emitter.pool.live == 12

    def test_a_local_space_emitter_bursts_where_it_is_told_anyway(self):
        """The point is a point in the frame the particles live in."""
        emitter = self.emitter(worldSpace=False)
        emitter.burst_at((5.0, 0.0, 0.0))
        assert np.allclose(emitter.pool.position[0], (5.0, 0.0, 0.0))


class TestWorldSpace:
    """Whether particles follow the emitter once they have left it."""

    def test_world_space_particles_are_emitted_where_the_emitter_was(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=1, maxParticles=4,
                                            worldSpace=True, speed=0.0, spread=0.0)
        emitter.simulate(0.0, origin=(5.0, 0.0, 0.0))
        assert np.allclose(emitter.pool.position[0], (5.0, 0.0, 0.0))

    def test_local_space_particles_are_emitted_at_the_origin(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=1, maxParticles=4,
                                            worldSpace=False, speed=0.0, spread=0.0)
        emitter.simulate(0.0, origin=(5.0, 0.0, 0.0))
        assert np.allclose(emitter.pool.position[0], (0.0, 0.0, 0.0))

    def test_the_transform_turns_the_direction_without_stretching_it(self):
        """A scaled parent places and turns the emitter; ``speed`` stays the speed.

        Size and gravity are world units that no transform reaches, so a
        direction lengthened by the parent's scale would throw particles
        faster while leaving them the same size and falling the same way.
        """
        emitter = particles.ParticleEmitter(direction=(0.0, 1.0, 0.0))
        turned = np.diag([3.0, 3.0, 3.0, 1.0])
        turned[:3, :3] = turned[:3, :3] @ np.array(
            [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        turned[3, :3] = (1.0, 2.0, 3.0)
        mode = types.SimpleNamespace(renderPath=types.SimpleNamespace(
            transformMatrix=lambda: turned))
        origin, direction = emitter._pose(mode)
        assert np.allclose(origin, (1.0, 2.0, 3.0))
        assert np.allclose(direction, (-1.0, 0.0, 0.0))


class TestLifeCurves:
    """Size and colour over a particle's life belong to the emitter, not to it."""

    def test_size_is_interpolated_between_the_two_ends(self):
        emitter = particles.ParticleEmitter(size=2.0, endSize=0.0)
        assert emitter.sizeAt(0.0) == pytest.approx(2.0)
        assert emitter.sizeAt(1.0) == pytest.approx(0.0)
        assert emitter.sizeAt(0.5) == pytest.approx(1.0)

    def test_colour_is_interpolated_between_the_two_ends(self):
        emitter = particles.ParticleEmitter(color=(1.0, 0.0, 0.0),
                                            endColor=(0.0, 0.0, 1.0))
        assert np.allclose(emitter.colorAt(0.5), (0.5, 0.0, 0.5))

    def test_alpha_is_interpolated_between_the_two_ends(self):
        emitter = particles.ParticleEmitter(alpha=1.0, endAlpha=0.0)
        assert emitter.alphaAt(0.25) == pytest.approx(0.75)

    def test_the_curves_are_what_the_shader_is_told(self):
        """A uniform pair, not a texture: the curve is two ends and a lerp."""
        emitter = particles.ParticleEmitter(size=3.0, endSize=1.0,
                                            color=(1.0, 0.5, 0.0),
                                            endColor=(0.0, 0.0, 0.0),
                                            alpha=0.9, endAlpha=0.1)
        uniforms = emitter.lifeUniforms()
        assert uniforms['sizeRange'] == pytest.approx((3.0, 1.0))
        assert np.allclose(uniforms['startColor'], (1.0, 0.5, 0.0, 0.9))
        assert np.allclose(uniforms['endColor'], (0.0, 0.0, 0.0, 0.1))


class TestBlending:
    def test_additive_is_the_default_because_most_effects_glow(self):
        assert particles.ParticleEmitter().blending == 'additive'

    def test_alpha_blending_can_be_chosen_for_smoke(self):
        assert particles.ParticleEmitter(blending='alpha').blending == 'alpha'

    def test_an_unknown_blend_falls_back_rather_than_raising(self):
        emitter = particles.ParticleEmitter(blending='nonsense')
        assert emitter.blendMode() == particles.BLEND_MODES['additive']


class TestPresets:
    """Named starting points, so an effect is one line rather than twenty."""

    def test_every_preset_builds_an_emitter(self):
        for name in particles.PRESETS:
            assert isinstance(particles.preset(name), particles.ParticleEmitter)

    def test_a_preset_can_be_overridden(self):
        assert particles.preset('smoke', maxParticles=7).maxParticles == 7

    def test_an_unknown_preset_is_an_error_rather_than_a_silent_default(self):
        with pytest.raises(KeyError):
            particles.preset('nonexistent')

    def test_the_explosion_preset_is_a_burst_rather_than_continuous(self):
        explosion = particles.preset('explosion')
        assert explosion.burst > 0
        assert explosion.rate == 0.0

    def test_the_smoke_preset_rises_and_fades(self):
        smoke = particles.preset('smoke')
        assert smoke.gravity[1] > 0.0
        assert smoke.endAlpha < smoke.alpha


class TestSizeIsAMultiplier:
    """A particle stores how it differs from its emitter, not its own size."""

    def test_particles_are_born_with_a_unit_mean_size_factor(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=64, maxParticles=64,
                                            size=5.0, sizeVariation=0.0,
                                            lifetime=10.0)
        emitter.simulate(0.0)
        assert np.allclose(emitter.pool.size[:64], 1.0)

    def test_size_variation_scatters_the_factor(self):
        emitter = particles.ParticleEmitter(rate=0.0, burst=64, maxParticles=64,
                                            size=5.0, sizeVariation=0.5,
                                            lifetime=10.0, seed=3)
        emitter.simulate(0.0)
        factors = emitter.pool.size[:64]
        assert factors.std() > 0.05
        assert abs(float(factors.mean()) - 1.0) < 0.15

    def test_resizing_an_emitter_resizes_what_is_already_in_the_air(self):
        """The absolute size is a uniform, so it is not baked into a particle."""
        emitter = particles.ParticleEmitter(rate=0.0, burst=4, maxParticles=8,
                                            size=1.0, sizeVariation=0.0,
                                            lifetime=10.0)
        emitter.simulate(0.0)
        emitter.size = 4.0
        assert emitter.lifeUniforms()['sizeRange'][0] == pytest.approx(4.0)
        assert np.allclose(emitter.pool.size[:4], 1.0)


class TestWhereTheParticlesActuallyAre:
    """The bound has to cover the particles, not the node they came from.

    An emitter driven by ``burst_at`` never moves: the styling stays on one
    node and the *place* arrives per burst. A bound centred on that node is
    therefore a bound around the world origin, and the frustum filter culls
    the whole system whenever the origin is off screen — which in a level is
    almost always. The effect is then born, never stepped and never drawn.
    """

    def emitter(self, **named):
        fields = dict(rate=0.0, burst=4, maxParticles=64, lifetime=10.0,
                      speed=0.0, spread=0.0, worldSpace=True,
                      burstOnStart=False)
        fields.update(named)
        return particles.ParticleEmitter(**fields)

    def covers(self, volume, point):
        """Whether an axis-aligned bound contains a point."""
        centre = np.asarray(volume.center, dtype='d')[:3]
        half = np.asarray(volume.size, dtype='d')[:3] / 2.0
        return bool((np.abs(np.asarray(point, dtype='d') - centre)
                     <= half + 1e-6).all())

    def test_an_empty_emitter_is_bounded_around_itself(self):
        volume = self.emitter().boundingVolume(None)
        assert self.covers(volume, (0.0, 0.0, 0.0))

    def test_a_burst_far_away_is_inside_the_bound(self):
        emitter = self.emitter()
        emitter.burst_at((120.0, -8.0, -45.0))
        assert self.covers(emitter.boundingVolume(None), (120.0, -8.0, -45.0))

    def test_bursts_in_two_places_are_both_inside_it(self):
        emitter = self.emitter()
        emitter.burst_at((100.0, 0.0, 0.0))
        emitter.burst_at((-100.0, 0.0, 0.0))
        volume = emitter.boundingVolume(None)
        assert self.covers(volume, (100.0, 0.0, 0.0))
        assert self.covers(volume, (-100.0, 0.0, 0.0))

    def test_the_emitters_own_reach_is_still_covered(self):
        """A rate emitter must keep being visited even with an empty pool."""
        emitter = self.emitter(rate=50.0, speed=3.0, lifetime=2.0)
        assert self.covers(emitter.boundingVolume(None), (0.0, 0.0, 0.0))

    def test_the_box_is_the_reach_joined_with_the_particles_and_their_size(self):
        emitter = self.emitter(size=0.5, endSize=2.0)
        emitter.burst_at((120.0, -8.0, -45.0))
        emitter.burst_at((-30.0, 60.0, 5.0))
        reach = emitter._reach()
        low, high = emitter.pool.extent()
        low = np.minimum(-reach, low - 2.0)
        high = np.maximum(reach, high + 2.0)
        volume = emitter.boundingVolume(None)
        size = np.asarray(volume.size)[:3]
        centre = np.asarray(volume.center)[:3]
        assert np.all(centre - size / 2.0 <= low + 1e-4) and np.all(centre + size / 2.0 >= high - 1e-4)
        assert np.allclose(size, (high - low) * (1.0 + 2.0 * emitter.VOLUME_SLACK))
        assert np.allclose(centre, (low + high) / 2.0)

    def test_an_emitter_with_no_colours_answers_an_empty_ramp(self):
        ramp = self.emitter().colorRampAt()
        assert not ramp
        assert len(ramp) == 0

    def test_particles_that_have_died_stop_widening_it(self):
        emitter = self.emitter(lifetime=0.5, lifetimeVariation=0.0)
        emitter.burst_at((200.0, 0.0, 0.0))
        wide = emitter.boundingVolume(None)
        # A frame is clamped to MAX_STEP, so this is several of them.
        for _frame in range(10):
            emitter.simulate(0.1)
        assert emitter.pool.live == 0
        assert float(np.asarray(emitter.boundingVolume(None).size)[0]) \
            < float(np.asarray(wide.size)[0])


class TestTheClockItStepsBy:
    """An emitter steps by the engine's clock, not by the wall clock.

    A capture pins that clock to a frame's worth per frame drawn, and a
    recording steps it the same way, so a particle system reading the wall
    clock would be the one thing in the scene not following.
    """

    @pytest.fixture(autouse=True)
    def restore_the_wall_clock(self):
        original = systemtime.timeSource()
        yield
        systemtime.setTimeSource(original)

    def emitter(self):
        node = particles.ParticleEmitter(rate=10.0, lifetime=100.0, maxParticles=64)
        node._advance((0.0, 0.0, 0.0), None)     # the first call only sets the mark
        return node

    def test_a_frame_emits_what_that_frame_is_worth(self):
        """Ten a second and a sixtieth of a second on: a sixth of a particle."""
        clock = FixedStepClock(fps=60, start=0.0).install()
        node = self.emitter()

        for _ in range(60):
            clock.advance()
            node._advance((0.0, 0.0, 0.0), None)

        assert node.pool.live == 10

    def test_drawing_a_frame_twice_does_not_step_it_twice(self):
        """A shadow pass and a visible pass are one frame between them."""
        clock = FixedStepClock(fps=60, start=0.0).install()
        node = self.emitter()
        for _ in range(60):
            clock.advance()
            node._advance((0.0, 0.0, 0.0), None)
        once = node.pool.live

        node._advance((0.0, 0.0, 0.0), None)

        assert node.pool.live == once

    def test_two_runs_of_the_same_frames_agree(self):
        """Which is what makes a captured frame worth comparing."""
        counts = []
        for _ in range(2):
            clock = FixedStepClock(fps=60, start=0.0).install()
            node = self.emitter()
            for _ in range(12):
                clock.advance()
                node._advance((0.0, 0.0, 0.0), None)
            counts.append(node.pool.live)
            clock.restore()

        assert counts[0] == counts[1]


class TestAPictureWithAnUp:
    """``upright``, for a sprite such as a flame, whose picture has a top."""

    def test_particles_are_born_at_random_turns_by_default(self):
        e = particles.ParticleEmitter(rate=100.0, spin=0.0, seed=1)
        e.simulate(0.1)
        assert np.ptp(e.pool.rotation[:e.pool.live]) > 0.5

    def test_an_upright_emitters_particles_are_born_unturned(self):
        e = particles.ParticleEmitter(rate=100.0, spin=0.0, upright=True, seed=1)
        e.simulate(0.1)
        assert e.pool.live and not e.pool.rotation[:e.pool.live].any()

    def test_an_upright_sprite_reads_its_picture_the_right_way_up(self):
        # four corners: lower left, lower right, upper right, upper left; the
        # picture's first row is t = 0, so the bottom of the particle is t = 1
        frames = particles.ParticleEmitter(upright=True).look().frames
        assert np.allclose(frames, [[(0, 1), (1, 1), (1, 0), (0, 0)]])

    def test_an_emitter_that_asks_for_neither_has_no_frames(self):
        assert particles.ParticleEmitter().look().frames is None


class TestASpriteSheet:
    """``sheetColumns`` by ``sheetRows`` pictures in one texture; each particle keeps one."""

    def test_there_is_a_frame_for_each_cell_counted_along_the_rows_from_the_top(self):
        frames = particles.ParticleEmitter(sheetColumns=2, sheetRows=2).look().frames
        assert np.shape(frames) == (4, 4, 2)
        assert np.allclose(frames[0], [(0, .5), (.5, .5), (.5, 0), (0, 0)])
        assert np.allclose(frames[1], [(.5, .5), (1, .5), (1, 0), (.5, 0)])
        assert np.allclose(frames[2], [(0, 1), (.5, 1), (.5, .5), (0, .5)])

    def test_particles_take_different_cells_and_keep_them(self):
        e = particles.ParticleEmitter(rate=400.0, lifetime=10.0, sheetColumns=2, sheetRows=2, seed=3)
        e.simulate(0.1)
        first = e.frameOf()
        assert set(first.tolist()) == {0, 1, 2, 3}
        e.enabled = False
        e.simulate(0.1)
        assert np.array_equal(e.frameOf(), first)

    def test_a_sheet_is_held_to_the_frames_a_system_can_step_through(self):
        look = particles.ParticleEmitter(sheetColumns=8, sheetRows=8).look()
        assert len(look.frames) == particles.MAX_FRAMES


class TestAlreadyBurning:
    """``prewarm``: the seconds an emitter has been going when it is first drawn."""

    def drawn_once(self, **named):
        e = particles.ParticleEmitter(rate=100.0, lifetime=1.0, lifetimeVariation=0.0, seed=2, **named)
        e._advance((0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        return e

    def test_without_it_the_first_frame_is_empty(self):
        assert self.drawn_once().particleCount == 0

    def test_with_it_the_first_frame_has_a_steady_system(self):
        e = self.drawn_once(prewarm=2.0)
        assert e.particleCount == pytest.approx(100, abs=5)
        assert np.ptp(e.pool.position[:e.particleCount, 1]) > 0.5

    def test_it_is_applied_once(self):
        e = self.drawn_once(prewarm=2.0)
        ages = e.pool.age[:e.particleCount].copy()
        e._advance((0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        assert np.allclose(e.pool.age[:len(ages)], ages, atol=0.05)


class TestStartingOver:
    def test_restart_drops_what_is_in_the_air_and_owes_the_burst_again(self):
        e = particles.ParticleEmitter(rate=0.0, burst=8, lifetime=10.0)
        e.simulate(0.1)
        assert e.particleCount == 8
        e.burst = 3
        e.restart()
        assert e.particleCount == 0
        e.simulate(0.1)
        assert e.particleCount == 3


class TestAStepThrottle:
    """A system small on screen steps every FAR_INTERVAL-th draw; every other system steps at each draw."""

    def draws(self, pixels, count=9):
        throttle = particles.StepThrottle()
        return [throttle.due(pixels) for _ in range(count)]

    def test_a_system_large_on_screen_steps_at_every_draw(self):
        assert all(self.draws(particles.FAR_PIXELS))

    def test_a_system_with_no_known_size_steps_at_every_draw(self):
        assert all(self.draws(None))

    def test_a_small_system_steps_at_the_first_draw_and_then_every_third(self):
        assert self.draws(10.0) == [True, False, False] * 3

    def test_a_system_that_grows_steps_at_once(self):
        throttle = particles.StepThrottle()
        assert [throttle.due(10.0), throttle.due(10.0), throttle.due(500.0)] == [True, False, True]

    def test_the_radius_on_screen_follows_the_distance(self):
        view = np.eye(4)
        projection = np.diag([1.0, 2.0, 1.0, 1.0])
        near = particles.screen_radius(np.array([0.0, 0.0, -10.0]), 1.0, view, projection, 100.0)
        far = particles.screen_radius(np.array([0.0, 0.0, -20.0]), 1.0, view, projection, 100.0)
        assert near == pytest.approx(10.0)
        assert far == pytest.approx(5.0)

    def test_a_sphere_holding_the_eye_fills_the_view_it_is_in(self):
        radius = particles.screen_radius(np.zeros(3), 2.0, np.eye(4), np.diag([1.0, 1.0, 1.0, 1.0]), 100.0)
        assert radius == pytest.approx(50.0)
