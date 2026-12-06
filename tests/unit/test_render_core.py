"""The native loop (``native/render_core``) makes what ``StaticStore``'s NumPy loop makes for a view."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpustore

core = pytest.importorskip('opengl_render_core')


class Shape:
    """A key the store holds weakly."""


class Mesh:
    def __init__(self, count, first, base):
        self.index_count, self.first_index, self.base_vertex = count, first, base


class Static:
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
    store = webgpustore.StaticStore()
    entries = []
    for number in range(count):
        tail = rng.random(webgpustore.TAIL_FLOATS).astype(np.float32)
        world = turn(rng.random() * 6.0, number * 0.3)
        if number % 7 == 0:
            world[0, 0] *= -1.0
        if number == 11:
            world[:3, :3] = 0.0
        shape = Shape()
        entries.append((shape, store.hold(shape, Static(tail.tobytes(), Mesh(3 * number + 3, 100 * number, 7 * number)),
                                          world, ('page', number % 4, 'maps'))))
    return store, entries


def view():
    matrix = np.eye(4)
    matrix[3, :3] = (0.5, -1.0, -6.0)
    matrix[2, 2] = 1.1
    return matrix


@pytest.mark.parametrize('flipped', [False, True])
def test_the_native_loop_makes_the_runs_the_numpy_loop_makes(flipped):
    store, entries = held()
    slots = np.array([entry.slot for _shape, entry in entries][::-1], np.int64)
    wanted = store.runs_numpy(slots, view(), flipped)
    found = store.runs_native(slots, view(), flipped)
    assert [kind for kind, *_rest in found] == [kind for kind, *_rest in wanted]
    for (_k, members, blocks, parts), (_w, want_members, want_blocks, want_parts) in zip(found, wanted, strict=True):
        assert np.array_equal(members, want_members)
        assert np.array_equal(parts, want_parts)
        a, b = np.frombuffer(blocks, np.float32), np.frombuffer(want_blocks, np.float32)
        assert a.shape == b.shape and np.allclose(a, b, rtol=1e-6, atol=1e-6)


def test_a_view_of_no_shapes_has_no_runs():
    store, _entries = held(3)
    assert store.runs_native(np.zeros(0, np.int64), view(), False) == []


def test_the_loop_runs_without_the_interpreter_lock():
    import threading
    import time

    store, entries = held(200)
    slots = np.array([entry.slot for _shape, entry in entries] * 200, np.int64)
    ticks = []
    done = threading.Event()

    def count():
        while not done.is_set():
            ticks.append(time.perf_counter())
            time.sleep(0.0005)

    thread = threading.Thread(target=count)
    thread.start()
    began = time.perf_counter()
    store.runs_native(slots, view(), False)
    took = time.perf_counter() - began
    done.set()
    thread.join()
    assert took > 0.005 and sum(1 for each in ticks if began <= each <= began + took) > took / 0.003
