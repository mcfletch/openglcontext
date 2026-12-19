"""The native step of a particle pool (``native/render_core``) makes what the NumPy step in ``particlesim`` makes, bit for bit."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import particlesim

pytest.importorskip('opengl_render_core')

_ARRAYS = ('position', 'velocity', 'age', 'lifetime', 'size', 'scale', 'rotation', 'spin', 'random')


@pytest.fixture
def native():
    if particlesim.NATIVE is None:
        pytest.skip('the native loop in use has no particle step')
    return particlesim.NATIVE


def filled(seed, count=300, capacity=512):
    pool = particlesim.ParticlePool(capacity, seed=seed)
    rng = np.random.default_rng(seed)
    pool.spawn(rng.normal(size=(count, 3)) * 4.0, rng.normal(size=(count, 3)) * 2.0, lifetime=0.5, lifetime_variation=0.9, size=1.0,
               size_variation=0.5, spin=1.0, spin_variation=0.8)
    return pool


def stepped(pool, steps, dt, monkeypatch=None, **named):
    """The pool after ``steps`` steps; with a ``monkeypatch`` the steps are NumPy's."""
    if monkeypatch is not None:
        monkeypatch.setattr(particlesim, 'NATIVE', None)
    try:
        for _ in range(steps):
            pool.step(dt, **named)
    finally:
        if monkeypatch is not None:
            monkeypatch.undo()
    return pool


def assert_same(native_pool, numpy_pool):
    assert native_pool.live == numpy_pool.live
    for name in _ARRAYS:
        assert np.array_equal(getattr(native_pool, name)[:native_pool.live], getattr(numpy_pool, name)[:numpy_pool.live]), name


@pytest.mark.parametrize('seed', range(5))
def test_a_step_with_drag_and_gravity_is_the_numpy_step(native, monkeypatch, seed):
    named = {'gravity': (0.0, -9.8, 0.3), 'drag': 0.7}
    assert_same(stepped(filled(seed), 12, 1 / 60, **named), stepped(filled(seed), 12, 1 / 60, monkeypatch, **named))


def test_a_step_with_neither_is_the_numpy_step(native, monkeypatch):
    assert_same(stepped(filled(1), 9, 0.02), stepped(filled(1), 9, 0.02, monkeypatch))


@pytest.mark.parametrize('dt', [1e-4, 0.016, 0.1])
def test_steps_of_any_length_are_the_numpy_step(native, monkeypatch, dt):
    named = {'gravity': (1.0, 0.0, 0.0), 'drag': 2.0}
    assert_same(stepped(filled(2), 6, dt, **named), stepped(filled(2), 6, dt, monkeypatch, **named))


def test_particles_that_die_leave_the_survivors_in_order(native, monkeypatch):
    far, near = filled(3), filled(3)
    stepped(far, 7, 0.05)
    stepped(near, 7, 0.05, monkeypatch)
    assert 0 < far.live < 300
    assert_same(far, near)


def test_a_pool_whose_particles_all_die_is_empty(native):
    pool = filled(4)
    pool.step(10.0)
    assert pool.live == 0 and pool.extent() is None


def test_models_act_between_the_native_calls(native, monkeypatch):
    def models():
        box = np.array([[[-1, -1, -1], [1, -1, -1], [-1, 1, -1]], [[1, 1, 1], [1, -1, 1], [-1, 1, 1]]], dtype=np.float32)
        return [particlesim.ConstantForce((0.0, 3.0, 0.0), mass=2.0), particlesim.Wind((1.0, 0.0, 0.0), 4.0, gustiness=0.5),
                particlesim.Bounds(box)]
    made, wanted = filled(5), filled(5)
    stepped(made, 8, 0.02, models=models(), drag=0.3)
    stepped(wanted, 8, 0.02, monkeypatch, models=models(), drag=0.3)
    assert_same(made, wanted)


@pytest.mark.parametrize('seed', range(3))
def test_the_extent_after_a_step_is_the_numpy_extent(native, monkeypatch, seed):
    made, wanted = filled(seed), filled(seed)
    stepped(made, 5, 0.03, gravity=(0.0, -1.0, 0.0))
    stepped(wanted, 5, 0.03, monkeypatch, gravity=(0.0, -1.0, 0.0))
    for found, expected in zip(made.extent(), wanted.extent(), strict=True):
        assert np.array_equal(found, expected) and found.dtype == expected.dtype


def test_the_extent_follows_what_is_spawned_after_a_step(native):
    pool = filled(6)
    pool.step(0.01)
    low, high = pool.extent()
    pool.spawn([(1000.0, 2000.0, 3000.0)], [(0.0, 0.0, 0.0)], lifetime=5.0)
    assert np.array_equal(pool.extent()[1], np.array([1000.0, 2000.0, 3000.0], np.float32))
    assert pool.extent()[0][0] <= low[0]
    pool.clear()
    assert pool.extent() is None
    assert high is not None


def test_the_extent_follows_what_is_adopted_after_a_step(native):
    pool, other = filled(7, count=40), filled(8, count=40)
    pool.step(0.01)
    other.position[:40] += 500.0
    pool.adopt(other)
    expected = pool.position[:pool.live]
    assert np.array_equal(pool.extent()[1], expected.max(axis=0))


def test_the_extent_returned_is_not_the_one_the_pool_keeps(native):
    pool = filled(9)
    pool.step(0.01)
    low, _high = pool.extent()
    low[:] = 12345.0
    assert not np.array_equal(pool.extent()[0], low)


def test_a_position_that_is_not_a_number_makes_the_extent_one(native):
    pool = filled(10, count=20)
    pool.position[3, 1] = np.nan
    pool.step(0.0001)
    assert np.isnan(pool.extent()[0][1]) and np.isnan(pool.extent()[1][1])


def test_the_native_calls_refuse_arrays_shorter_than_the_live_count(native):
    pool = filled(11, count=20)
    with pytest.raises(ValueError, match='living particles'):
        native.pool_move(pool.position, pool._previous, pool.velocity[:5], 20, 0.01)
    with pytest.raises(ValueError, match='2 rows of 3'):
        native.pool_age(pool.position, pool.velocity, pool.age, pool.lifetime, pool.size, pool.scale, pool.rotation, pool.spin, pool.random,
                        np.zeros((3, 3), np.float32), 20, 0.01)


def instance_rows(pool, monkeypatch=None, **named):
    """The rows of the pool's instances; with a ``monkeypatch`` they are NumPy's."""
    if monkeypatch is not None:
        monkeypatch.setattr(particlesim, 'NATIVE_ROWS', None)
    try:
        return np.array(pool.instances(**named))
    finally:
        if monkeypatch is not None:
            monkeypatch.undo()


@pytest.fixture
def native_rows(native):
    if particlesim.NATIVE_ROWS is None:
        pytest.skip('the native loop in use has no pool_instances')


@pytest.mark.parametrize('seed', range(3))
def test_the_instance_rows_are_the_numpy_rows(native_rows, monkeypatch, seed):
    pool = stepped(filled(seed), 3, 0.02)
    assert pool.live > 0
    assert np.array_equal(instance_rows(pool), instance_rows(pool, monkeypatch))


def test_the_rows_with_a_colour_and_a_frame_each_are_the_numpy_rows(native_rows, monkeypatch):
    pool = stepped(filled(4), 2, 0.02)
    colors = np.random.default_rng(1).random((pool.live, 4))
    frames = np.arange(pool.live, dtype=np.int32) % 7
    assert np.array_equal(instance_rows(pool, colors=colors, frames=frames), instance_rows(pool, monkeypatch, colors=colors, frames=frames))


def test_rows_left_over_from_more_particles_are_left_alone(native_rows):
    pool = filled(5)
    pool.instances()
    pool.live = 10
    rows = pool.instances()
    assert len(rows) == 10 and np.array_equal(pool._instances[10:20, 0:3], pool.position[10:20]), 'the rows past the living are not written'
