"""Meshes in shared buffers: where their ranges are, and how queued draws are made together."""
import sys
import threading

import numpy as np
import pytest

from OpenGLContext.scenegraph import meshpool
from OpenGLContext.scenegraph.meshpool import (
    DrawQueue, MeshPool, PoolSlot, RangeAllocator, multi_draw_arguments,
)
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_repeat_draw import _scene


# --- the allocator -------------------------------------------------------------

def test_a_range_is_taken_from_the_start_first():
    ranges = RangeAllocator(100)
    assert ranges.allocate(10) == 0
    assert ranges.allocate(20) == 10
    assert ranges.free == 70


def test_a_range_longer_than_any_free_is_refused():
    ranges = RangeAllocator(10)
    ranges.allocate(6)
    assert ranges.allocate(6) is None
    assert ranges.free == 4


def test_a_freed_range_is_taken_again_where_it_fits():
    ranges = RangeAllocator(100)
    a, b, _c = ranges.allocate(10), ranges.allocate(10), ranges.allocate(10)
    ranges.release(a, 10)
    assert ranges.allocate(5) == a
    assert ranges.allocate(10) == 30
    assert b == 10


def test_ranges_that_touch_are_joined_when_freed():
    ranges = RangeAllocator(30)
    a, b, c = ranges.allocate(10), ranges.allocate(10), ranges.allocate(10)
    ranges.release(c, 10)
    ranges.release(a, 10)
    ranges.release(b, 10)
    assert ranges.allocate(30) == 0


def test_a_range_freed_twice_is_refused():
    ranges = RangeAllocator(30)
    a = ranges.allocate(10)
    ranges.release(a, 10)
    with pytest.raises(ValueError, match='overlaps'):
        ranges.release(a, 10)


def test_an_empty_range_is_refused():
    with pytest.raises(ValueError, match='at least one'):
        RangeAllocator(10).allocate(0)


def test_ranges_never_overlap_under_churn():
    rng = np.random.default_rng(3)
    ranges = RangeAllocator(1000)
    held: list[tuple[int, int]] = []
    for _ in range(2000):
        if held and rng.random() < 0.5:
            start, size = held.pop(int(rng.integers(len(held))))
            ranges.release(start, size)
        else:
            size = int(rng.integers(1, 60))
            start = ranges.allocate(size)
            if start is not None:
                held.append((start, size))
        used = np.zeros(1000, int)
        for start, size in held:
            used[start:start + size] += 1
        assert used.max() <= 1
        assert ranges.free == 1000 - used.sum()


# --- the queue -----------------------------------------------------------------

def _slot(pool, base=0, first=0, count=6):
    return PoolSlot(pool, base_vertex=base, vertex_count=4, first_index=first, index_count=count)


def test_queued_draws_are_made_together_on_a_flush():
    made = []
    queue = DrawQueue(lambda pool, slots, primitive: made.append((pool, list(slots), primitive)))
    pool = object.__new__(MeshPool)
    first, second = _slot(pool), _slot(pool, base=4, first=6)
    queue.add(first, 4)
    queue.add(second, 4)
    assert made == []
    assert queue.flush() == 2
    assert made == [(pool, [first, second], 4)]


def test_a_draw_in_another_pool_flushes_what_is_held():
    made = []
    queue = DrawQueue(lambda pool, slots, primitive: made.append((pool, len(slots))))
    one, other = object.__new__(MeshPool), object.__new__(MeshPool)
    queue.add(_slot(one), 4)
    queue.add(_slot(other), 4)
    assert made == [(one, 1)]
    queue.flush()
    assert made == [(one, 1), (other, 1)]


def test_a_draw_of_another_primitive_flushes_what_is_held():
    made = []
    queue = DrawQueue(lambda pool, slots, primitive: made.append((primitive, len(slots))))
    pool = object.__new__(MeshPool)
    queue.add(_slot(pool), 4)
    queue.add(_slot(pool), 1)
    queue.flush()
    assert made == [(4, 1), (1, 1)]


def test_a_flush_of_nothing_makes_no_call():
    made = []
    queue = DrawQueue(lambda *a: made.append(a))
    assert queue.flush() == 0
    assert made == []


def test_the_arguments_of_a_multi_draw_are_each_slots_counts_first_indices_and_bases():
    pool = object.__new__(MeshPool)
    counts, firsts, bases = multi_draw_arguments([_slot(pool, base=0, first=0, count=6), _slot(pool, base=4, first=6, count=12)])
    assert counts == [6, 12]
    assert bases == [0, 4]
    assert firsts == [0, 6]


# --- releases from another thread -----------------------------------------------

def test_slots_released_by_another_thread_never_overlap_those_reserved():
    pool = MeshPool((('position', 2, 3),), vertices=4096, indices=4096)
    handed: list[PoolSlot] = []
    stop = threading.Event()

    def finalizer_thread():
        while not stop.is_set() or handed:
            try:
                slot = handed.pop()
            except IndexError:
                continue
            slot.release()

    switch = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    thread = threading.Thread(target=finalizer_thread)
    thread.start()
    live: list[PoolSlot] = []
    try:
        for i in range(4000):
            slot = pool.reserve(1 + i % 7, 1 + i % 5)
            if slot is None:
                continue
            live.append(slot)
            if len(live) > 40:
                handed.append(live.pop(0))
    finally:
        stop.set()
        thread.join()
        sys.setswitchinterval(switch)
    ranges = sorted((s.base_vertex, s.base_vertex + s.vertex_count) for s in live)
    assert all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])), 'two meshes share vertex space'
    for slot in live:
        slot.release()
    assert pool.reserve(4096, 4096) is not None


def test_a_slot_released_while_the_pool_is_reserving_is_returned_by_the_next_call():
    pool = MeshPool((('position', 2, 3),), vertices=100, indices=100)
    held = pool.reserve(60, 60)
    assert held is not None
    reserving = pool.vertex_ranges.allocate
    seen = []

    def interrupted(size):
        # What a collector does when it runs inside the allocation.
        held.release()
        seen.append(pool.vertex_ranges.free)
        return reserving(size)

    pool.vertex_ranges.allocate = interrupted
    assert pool.reserve(10, 10) is not None
    pool.vertex_ranges.allocate = reserving
    assert seen == [40]
    assert pool.reserve(60, 60) is not None


def test_a_slot_released_twice_returns_its_ranges_once():
    pool = MeshPool((('position', 2, 3),), vertices=100, indices=100)
    slot = pool.reserve(10, 10)
    assert slot is not None
    pool.release(slot)
    pool.release(slot)
    assert pool.vertex_ranges.free == 100
    assert pool.index_ranges.free == 100


# --- in the pass ---------------------------------------------------------------

@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _frame(monkeypatch, static, prepass='1'):
    draws = []
    real = meshpool.MeshPool.draw

    def counting(self, slots, primitive, copies=0):
        draws.append(len(slots))
        return real(self, slots, primitive, copies)

    scene = _scene()
    for shape in scene:
        shape.geometry.static = static
    with monkeypatch.context() as patched:
        patched.setattr(meshpool.MeshPool, 'draw', counting)
        with scene_context(scene, size=(96, 96), drawing={'meshPool': static, 'drawRuns': False}, environment={
                'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': prepass,
                'OPENGLCONTEXT_INSTANCING': '0'}) as context:
            for _ in range(3):
                context.OnDraw(force=1)
            draws.clear()
            image = drawn_image(context)
    return image, list(draws)


def test_static_meshes_are_drawn_as_the_same_frame_in_fewer_calls(core, monkeypatch):
    own, own_draws = _frame(monkeypatch, static=False)
    pooled, pooled_draws = _frame(monkeypatch, static=True)
    assert own_draws == []
    assert np.array_equal(pooled, own)
    assert sum(pooled_draws) >= 16
    assert len(pooled_draws) < sum(pooled_draws)


def test_static_meshes_are_drawn_as_the_same_frame_with_no_pre_pass(core, monkeypatch):
    own, _ = _frame(monkeypatch, static=False, prepass='0')
    pooled, pooled_draws = _frame(monkeypatch, static=True, prepass='0')
    assert np.array_equal(pooled, own)
    assert len(pooled_draws) < sum(pooled_draws)


def test_a_mesh_in_a_pool_gives_its_range_back_when_released(core, monkeypatch):
    from OpenGLContext.scenegraph.pbrmesh import _MeshGPU
    scene = _scene()
    mesh = scene[0].geometry
    mesh.static = True
    with scene_context(scene, size=(64, 64), drawing={'meshPool': True}, environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        context.OnDraw(force=1)
        pools = context._pbr_mesh_pools
        before = [pool.vertex_ranges.free for ps in pools.pools.values() for pool in ps]
        gpu = mesh._gpu(context.renderPass if hasattr(context, 'renderPass') else context)
        assert isinstance(gpu, _MeshGPU)
        assert gpu.slot is not None
        gpu.release()
        after = [pool.vertex_ranges.free for ps in pools.pools.values() for pool in ps]
        assert after[0] == before[0] + len(mesh.positions)
