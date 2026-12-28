"""The native loop (``native/render_core``) makes what ``StaticStore``'s NumPy loop makes for a view."""
import numpy as np
import pytest

from OpenGLContext.passes.device import staticstore
from tests.helpers.requirednative import native_core
from OpenGLContext import nativecore

core = native_core()
pytestmark = pytest.mark.skipif(nativecore.load() is None, reason="no native core for this engine's interface is in use (native/render_core)")


class Shape:
    """A key the store holds weakly."""


class Mesh:
    def __init__(self, count, first, base):
        self.index_count, self.first_index, self.base_vertex = count, first, base

    def sphere(self, volume=None):
        return (0.0, 0.5, 0.0, 1.5)

    def box(self, volume=None):
        return (0.0, 0.5, 0.0, 1.0, 1.0, 1.0)

    def surface(self):
        # No surface to measure: the shape lights as the body of its box.
        return (0.0, 0.0, 0.0, 0.0)


class Static:
    volume = None
    stored_tail = None

    def __init__(self, tail, mesh):
        self.tail, self.mesh = tail, mesh


def turn(angle, x):
    c, s = np.cos(angle), np.sin(angle)
    matrix = np.eye(4)
    matrix[:3, :3] = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    matrix[3, :3] = (x, 0.5, -2.0)
    return matrix


def held(count=40):
    rng = np.random.default_rng(7)
    store = staticstore.StaticStore()
    entries = []
    for number in range(count):
        tail = rng.random(staticstore.TAIL_FLOATS).astype(np.float32)
        world = turn(rng.random() * 6.0, number * 0.3)
        if number % 7 == 0:
            world[0, 0] *= -1.0
        if number == 11:
            world[:3, :3] = 0.0
        shape = Shape()
        entries.append((shape, store.hold(shape, Static(tail.tobytes(), Mesh(3 * number + 3, 100 * number, 7 * number)),
                                          world, ('page', number % 4, 'maps'))))
    return store, entries


NO_PLANES = np.empty((0, 4))


def view():
    matrix = np.eye(4)
    matrix[3, :3] = (0.5, -1.0, -6.0)
    matrix[2, 2] = 1.1
    return matrix


@pytest.mark.parametrize('flipped', [False, True])
def test_the_native_loop_makes_the_runs_the_numpy_loop_makes(flipped):
    store, entries = held()
    slots = np.array([entry.slot for _shape, entry in entries][::-1], np.int64)
    wanted = store.runs_numpy(slots, view(), flipped, NO_PLANES)
    found = store.runs_native(slots, view(), flipped, NO_PLANES)
    assert [kind for kind, *_rest in found] == [kind for kind, *_rest in wanted]
    for (_k, members, blocks, parts), (_w, want_members, want_blocks, want_parts) in zip(found, wanted, strict=True):
        assert np.array_equal(members, want_members)
        assert np.array_equal(parts, want_parts)
        a, b = np.frombuffer(blocks, np.float32), np.frombuffer(want_blocks, np.float32)
        assert a.shape == b.shape and np.allclose(a, b, rtol=1e-6, atol=1e-6)


def test_shapes_at_one_distance_keep_their_order_and_a_shape_with_no_distance_is_last():
    store, entries = held(12)
    placed = [entry for _shape, entry in entries]
    behind = np.eye(4)
    behind[3, :3] = (0.0, -0.5, 0.0)         # the sphere's centre at the eye: a distance of zero, of either sign
    nowhere = np.eye(4)
    nowhere[3, 2] = np.nan
    store.move(placed[:2] + placed[2:3], [behind, behind, nowhere], 1)
    slots = np.array([entry.slot for entry in placed[::-1] + placed], np.int64)
    flat = np.eye(4)
    flat[:, 2] = (0.0, 0.0, 1.0, -0.0)
    with np.errstate(invalid='ignore'):
        wanted = store.runs_numpy(slots, flat, False, NO_PLANES)
        found = store.runs_native(slots, flat, False, NO_PLANES)
    assert [(k, m.tolist(), p.tolist()) for k, m, _b, p in found] == [(k, m.tolist(), p.tolist()) for k, m, _b, p in wanted]


def test_a_view_of_no_shapes_has_no_runs():
    store, _entries = held(3)
    assert store.runs_native(np.zeros(0, np.int64), view(), False, NO_PLANES) == []


@pytest.mark.serial
def test_the_loop_runs_without_the_interpreter_lock():
    import threading
    import time

    store, entries = held(200)
    slots = np.array([entry.slot for _shape, entry in entries] * 1000, np.int64)
    ticks = []
    done = threading.Event()

    def count():
        while not done.is_set():
            ticks.append(time.perf_counter())
            time.sleep(0.0005)

    thread = threading.Thread(target=count)
    thread.start()
    began = time.perf_counter()
    store.runs_native(slots, view(), False, NO_PLANES)
    took = time.perf_counter() - began
    done.set()
    thread.join()
    assert took > 0.005 and sum(1 for each in ticks if began <= each <= began + took) > took / 0.003


def sees(x):
    """The planes of a view looking down -z that holds what is between x of -5 and 5 and in front of the eye, beyond what ``held`` places."""
    return np.array([(1, 0, 0, 5 - x), (-1, 0, 0, 5 + x), (0, 0, -1, 0.0)], np.float64)


@pytest.mark.parametrize('native', [False, True])
def test_shapes_wholly_outside_a_plane_are_left_out(native):
    store, entries = held(40)
    slots = np.array([entry.slot for _shape, entry in entries], np.int64)
    planes = sees(0.0)
    make = store.runs_native if native else store.runs_numpy
    found = make(slots, np.eye(4), False, planes)
    kept = sorted(int(each) for _kind, members, _blocks, _parts in found for each in members)
    worlds = np.array([store._worlds[slot] for slot in slots])
    centres = worlds[:, 3, :3] + np.einsum('j,nji->ni', np.array([0.0, 0.5, 0.0]), worlds[:, :3, :3])
    reach = 1.5 * np.linalg.norm(worlds[:, :3, :3], axis=2).max(axis=1)
    inside = np.all(centres @ planes[:, :3].T + planes[:, 3] >= -reach[:, None], axis=1)
    assert kept == list(np.nonzero(inside)[0]) and 0 < len(kept) < len(slots)


def test_the_native_loop_culls_the_shapes_the_numpy_loop_does():
    store, entries = held(40)
    slots = np.array([entry.slot for _shape, entry in entries], np.int64)
    wanted = store.runs_numpy(slots, np.eye(4), False, sees(0.0))
    found = store.runs_native(slots, np.eye(4), False, sees(0.0))
    assert [(k, list(m), p.tolist()) for k, m, _b, p in found] == [(k, list(m), p.tolist()) for k, m, _b, p in wanted]


def test_the_planes_of_a_view_hold_what_it_shows():
    from OpenGLContext.passes.device.staticstore import frustum_planes

    projection = np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, -1.02, -1], [0, 0, -0.2, 0]], np.float64)
    planes = frustum_planes(np.eye(4), projection, pad=0.0)
    ahead, behind, aside = np.array([0, 0, -5, 1.0]), np.array([0, 0, 5, 1.0]), np.array([20, 0, -5, 1.0])
    assert np.all(planes @ ahead >= 0) and np.any(planes @ behind < 0) and np.any(planes @ aside < 0)
    assert np.allclose(np.linalg.norm(planes[:, :3], axis=1), 1.0)


@pytest.mark.parametrize('native', [False, True])
def test_a_runs_records_are_nearest_first(native):
    from OpenGLContext.passes.device.staticstore import TAIL_FLOATS

    store, entries = held(40)
    slots = np.array([entry.slot for _shape, entry in entries], np.int64)
    found = (store.runs_native if native else store.runs_numpy)(slots, view(), False, NO_PLANES)
    assert any(len(members) > 1 for _kind, members, _blocks, _parts in found)
    for _kind, members, blocks, _parts in found:
        records = np.frombuffer(blocks, np.float32).reshape(len(members), 32 + TAIL_FLOATS)
        assert np.all(np.diff(-records[:, 14]) >= -1e-5), -records[:, 14]


def native_runs(store, slots, planes=NO_PLANES):
    return store.runs_native(np.asarray(slots, np.int64), view(), False, planes)


@pytest.mark.parametrize('slot', [-1, 4000, 1 << 40])
def test_a_slot_that_is_not_a_shape_is_an_index_error_and_not_a_panic(slot):
    store, entries = held(8)
    with pytest.raises(IndexError, match='slot'):
        native_runs(store, [entries[0][1].slot, slot])


def test_columns_shorter_than_the_shapes_are_a_value_error_and_not_a_panic():
    store, entries = held(8)
    slots = np.array([entry.slot for _shape, entry in entries], np.int64)
    for column in ('_ranges', '_group', '_turned', '_spheres', '_tails'):
        kept = getattr(store, column)
        setattr(store, column, kept[:2])
        try:
            with pytest.raises(ValueError, match='rows'):
                native_runs(store, slots)
        finally:
            setattr(store, column, kept)


def test_a_view_that_is_not_a_matrix_is_a_value_error():
    store, entries = held(4)
    with pytest.raises(ValueError, match='view'):
        core.view_runs(store._worlds, store._tails, store._ranges, store._group, store._turned,
                       np.array([entries[0][1].slot], np.int64), np.zeros((2, 2)), False, store._spheres, NO_PLANES)


@pytest.mark.parametrize('native', [False, True])
def test_a_shape_with_no_number_for_its_place_is_left_out_by_a_view_with_planes_in_both_loops(native):
    store, entries = held(8)
    slots = np.array([entry.slot for _shape, entry in entries], np.int64)
    store._spheres[slots[3], 3] = np.nan
    make = store.runs_native if native else store.runs_numpy
    found = make(slots, np.eye(4), False, sees(0.0))
    kept = {int(each) for _kind, members, _blocks, _parts in found for each in members}
    assert 3 not in kept and kept


def test_distances_that_are_not_numbers_sort_after_the_rest_in_both_loops():
    store, entries = held(8)
    slots = np.array([entry.slot for _shape, entry in entries], np.int64)
    store._worlds[slots[2], 3, 0] = np.nan
    wanted = store.runs_numpy(slots, view(), False, NO_PLANES)
    found = store.runs_native(slots, view(), False, NO_PLANES)
    assert [(k, list(m)) for k, m, _b, _p in found] == [(k, list(m)) for k, m, _b, _p in wanted]

