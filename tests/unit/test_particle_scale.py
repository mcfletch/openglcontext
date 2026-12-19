"""A particle's scale: what it is born at, what pulls it and how it travels through the pool's own operations; no GL."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import particlesim
from OpenGLContext.scenegraph.particlesim import ParticlePool


@pytest.fixture(params=['numpy', 'native'])
def stepping(request, monkeypatch):
    """The step in NumPy, and in the native loop where one is installed."""
    if request.param == 'numpy':
        monkeypatch.setattr(particlesim, 'NATIVE', None)
    elif particlesim.NATIVE is None:
        pytest.skip('the native loop in use has no particle step')
    return request.param


def scaled(seed=1, count=40, scales=None, capacity=128, **named):
    pool = ParticlePool(capacity, seed=seed)
    rng = np.random.default_rng(seed)
    fields = dict(lifetime=5.0, lifetime_variation=0.9, size=1.0, size_variation=0.4, spin=1.0, spin_variation=0.5)
    fields.update(named)
    pool.spawn(rng.normal(size=(count, 3)), rng.normal(size=(count, 3)), scale=1.0 if scales is None else scales, **fields)
    return pool


class TestBornAtAScale:
    def test_a_particle_is_born_at_a_scale_of_one(self):
        pool = ParticlePool(8, seed=1)
        pool.spawn(np.zeros((3, 3)), np.zeros((3, 3)))
        assert pool.scale[:3].tolist() == [1.0, 1.0, 1.0]

    def test_the_scale_is_one_float32_for_each_particle_of_the_pool(self):
        pool = ParticlePool(8, seed=1)
        assert pool.scale.shape == (8,) and pool.scale.dtype == np.float32

    def test_a_scale_is_stored_and_multiplies_the_size(self):
        pool = ParticlePool(8, seed=1)
        pool.spawn(np.zeros((2, 3)), np.zeros((2, 3)), size=3.0, scale=2.0)
        assert pool.scale[:2].tolist() == [2.0, 2.0]
        assert pool.size[:2].tolist() == [6.0, 6.0]

    def test_a_scale_for_each_particle(self):
        pool = ParticlePool(8, seed=1)
        pool.spawn(np.zeros((3, 3)), np.zeros((3, 3)), size=2.0, scale=[0.5, 1.0, 4.0])
        assert pool.scale[:3].tolist() == [0.5, 1.0, 4.0]
        assert pool.size[:3].tolist() == [1.0, 2.0, 8.0]

    def test_the_variation_is_of_the_size_before_the_scale(self):
        flat, big = ParticlePool(64, seed=7), ParticlePool(64, seed=7)
        flat.spawn(np.zeros((40, 3)), np.zeros((40, 3)), size=2.0, size_variation=0.5)
        big.spawn(np.zeros((40, 3)), np.zeros((40, 3)), size=2.0, size_variation=0.5, scale=3.0)
        assert big.size[:40] == pytest.approx(flat.size[:40] * 3.0)

    def test_a_scale_of_one_leaves_the_random_stream_and_the_sizes_as_they_were(self):
        plain, scaled_by_one = ParticlePool(64, seed=7), ParticlePool(64, seed=7)
        plain.spawn(np.zeros((40, 3)), np.zeros((40, 3)), size=2.0, size_variation=0.5)
        scaled_by_one.spawn(np.zeros((40, 3)), np.zeros((40, 3)), size=2.0, size_variation=0.5, scale=1.0)
        assert np.array_equal(plain.size[:40], scaled_by_one.size[:40])
        assert plain.rng.random() == scaled_by_one.rng.random()

    def test_emit_takes_a_scale(self):
        pool = ParticlePool(8, seed=1)
        pool.emit(3, size=2.0, scale=1.5)
        assert pool.scale[:3].tolist() == [1.5] * 3 and pool.size[:3].tolist() == [3.0] * 3


class TestManyEmittersAtTheirScales:
    ORIGINS = np.zeros((3, 3))
    THROWN = np.array([(0.0, 1.0, 0.0)] * 3)

    def test_a_scale_for_each_row_of_counts(self):
        pool = ParticlePool(32, seed=1)
        pool.emit_many([1, 0, 3], self.ORIGINS, self.THROWN, size=1.0, scale=[0.5, 2.0, 4.0])
        assert pool.live == 4
        assert pool.scale[:4].tolist() == [0.5, 4.0, 4.0, 4.0]
        assert pool.size[:4].tolist() == [0.5, 4.0, 4.0, 4.0]

    def test_one_scale_for_every_row(self):
        pool = ParticlePool(32, seed=1)
        pool.emit_many([2, 2, 2], self.ORIGINS, self.THROWN, scale=2.5)
        assert pool.scale[:6].tolist() == [2.5] * 6

    def test_the_default_is_a_scale_of_one(self):
        pool = ParticlePool(32, seed=1)
        pool.emit_many([2, 2, 2], self.ORIGINS, self.THROWN)
        assert pool.scale[:6].tolist() == [1.0] * 6

    def test_rows_a_full_pool_drops_take_their_scales_with_them(self):
        pool = ParticlePool(3, seed=1)
        pool.emit_many([2, 2, 2], self.ORIGINS, self.THROWN, scale=[1.0, 2.0, 3.0])
        assert pool.scale[:3].tolist() == [1.0, 1.0, 2.0]

    def test_the_pool_reports_that_it_keeps_a_scale(self):
        from OpenGLContext.scenegraph import particles
        assert particles.POOL_SCALES is True


class TestCarriedWithTheParticle:
    def test_adopted_particles_bring_their_scales(self):
        taker, given = ParticlePool(16, seed=1), scaled(seed=2, count=5, scales=[1.0, 2.0, 3.0, 4.0, 5.0])
        taker.spawn(np.zeros((2, 3)), np.zeros((2, 3)))
        taker.adopt(given)
        assert taker.scale[:7].tolist() == [1.0, 1.0, 1.0, 2.0, 3.0, 4.0, 5.0]

    def test_a_resized_pool_keeps_the_scales(self):
        pool = scaled(count=6, scales=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        assert pool.resized(4).scale[:4].tolist() == [1.0, 2.0, 3.0, 4.0]
        assert pool.resized(256).scale[:6].tolist() == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]

    def test_the_dead_are_buried_with_their_scales(self, stepping):
        pool = ParticlePool(8, seed=1)
        pool.spawn(np.zeros((1, 3)), np.zeros((1, 3)), lifetime=0.05, scale=7.0)
        pool.spawn(np.ones((3, 3)), np.zeros((3, 3)), lifetime=5.0, scale=[1.0, 2.0, 3.0])
        pool.spawn(np.zeros((1, 3)), np.zeros((1, 3)), lifetime=0.05, scale=9.0)
        pool.step(0.1)
        assert pool.live == 3
        assert pool.scale[:3].tolist() == [1.0, 2.0, 3.0]

    def test_survivors_among_the_dead_keep_their_own_scale(self, stepping):
        pool = ParticlePool(8, seed=1)
        lives = [0.05, 5.0, 0.05, 5.0, 0.05, 5.0]
        for at, life in enumerate(lives):
            pool.spawn(np.zeros((1, 3)), np.zeros((1, 3)), lifetime=life, scale=float(at + 1))
        pool.step(0.1)
        assert pool.scale[:pool.live].tolist() == [2.0, 4.0, 6.0]


class TestPulledByGravityInProportion:
    def test_a_particle_is_pulled_in_proportion_to_its_scale(self, stepping):
        pool = ParticlePool(8, seed=1)
        pool.spawn(np.zeros((3, 3)), np.zeros((3, 3)), lifetime=5.0, scale=[1.0, 2.0, 0.5])
        pool.step(0.5, gravity=(0.0, -10.0, 0.0))
        assert pool.velocity[:3, 1] == pytest.approx([-5.0, -10.0, -2.5])
        assert pool.velocity[:3, 0].tolist() == [0.0, 0.0, 0.0]

    def test_a_pool_at_a_scale_of_one_steps_as_it_always_has(self, stepping):
        rng = np.random.default_rng(3)
        positions, thrown = rng.normal(size=(60, 3)), rng.normal(size=(60, 3))
        pool = ParticlePool(64, seed=1)
        pool.spawn(positions, thrown, lifetime=5.0, scale=1.0)
        pool.step(1 / 60, gravity=(0.3, -9.8, 0.1), drag=0.7)
        expected = np.asarray(thrown, np.float32) * np.float32(np.exp(-0.7 / 60))
        expected += np.asarray((0.3, -9.8, 0.1), np.float32) * (1 / 60)
        assert np.array_equal(pool.velocity[:60], expected)

    def test_without_gravity_the_scale_changes_no_velocity(self, stepping):
        pool = ParticlePool(8, seed=1)
        pool.spawn(np.zeros((2, 3)), np.ones((2, 3)), lifetime=5.0, scale=[1.0, 3.0])
        pool.step(0.1, drag=0.5)
        assert pool.velocity[0].tolist() == pool.velocity[1].tolist()


class TestTheNativeStepIsTheNumpyStep:
    @pytest.mark.parametrize('seed', range(4))
    def test_a_scaled_pool_steps_the_same_in_both(self, monkeypatch, seed):
        if particlesim.NATIVE is None:
            pytest.skip('the native loop in use has no particle step')
        scales = np.random.default_rng(seed).uniform(0.3, 3.0, 90)
        made, wanted = (scaled(seed=seed, count=90, scales=scales) for _ in range(2))
        for _ in range(10):
            made.step(1 / 60, gravity=(0.0, -9.8, 0.2), drag=0.4)
        monkeypatch.setattr(particlesim, 'NATIVE', None)
        for _ in range(10):
            wanted.step(1 / 60, gravity=(0.0, -9.8, 0.2), drag=0.4)
        assert made.live == wanted.live > 0
        for name in ('position', 'velocity', 'age', 'lifetime', 'size', 'rotation', 'spin', 'random', 'scale'):
            assert np.array_equal(getattr(made, name)[:made.live], getattr(wanted, name)[:wanted.live]), name

    def test_the_native_drift_with_no_scale_is_a_scale_of_one(self):
        native = particlesim.NATIVE
        if native is None:
            pytest.skip('the native loop in use has no particle step')
        velocity = np.zeros((5, 3), np.float32)
        again = velocity.copy()
        native.pool_drift(velocity, 5, 0.1, None, (0.0, -3.0, 0.0))
        native.pool_drift(again, 5, 0.1, None, (0.0, -3.0, 0.0), np.ones(5, np.float32))
        assert np.array_equal(velocity, again)

    def test_the_native_drift_refuses_fewer_scales_than_particles(self):
        native = particlesim.NATIVE
        if native is None:
            pytest.skip('the native loop in use has no particle step')
        with pytest.raises(ValueError, match='living particles'):
            native.pool_drift(np.zeros((5, 3), np.float32), 5, 0.1, None, (0.0, -3.0, 0.0), np.ones(2, np.float32))
