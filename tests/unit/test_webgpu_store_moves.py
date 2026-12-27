"""Shapes the static store holds are moved by writing their columns, and what watches them counts a move apart from a change."""
import gc

import numpy as np
import pytest

from OpenGLContext.passes import webgpuscene, webgpustore, webgpuwatch
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.nodepath import NodePath
from OpenGLContext.scenegraph.skinstate import SKIN_STATE

NO_PLANES = np.empty((0, 4))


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


class Skin:
    """A mesh as the figure table reads it: a slot in SKIN_STATE."""

    skin_version = 0
    skin_is_computed = False

    def __init__(self):
        self.skin_slot = SKIN_STATE.claim(self)


class Static:
    volume = None
    stored_tail = None
    through = False
    glass = False

    def __init__(self, tail, mesh):
        self.tail, self.mesh = tail, mesh
        self.skin = Skin()


def place(x, flip=False):
    matrix = np.eye(4)
    matrix[3, :3] = (x, 0.5, -2.0)
    if flip:
        matrix[0, 0] = -1.0
    return matrix


def view():
    matrix = np.eye(4)
    matrix[3, :3] = (0.5, -1.0, -6.0)
    return matrix


def held(count=12):
    rng = np.random.default_rng(3)
    store = webgpustore.StaticStore()
    found = []
    for number in range(count):
        tail = rng.random(webgpustore.TAIL_FLOATS).astype(np.float32).tobytes()
        shape = Shape()
        found.append((shape, store.hold(shape, Static(tail, Mesh(3 * number + 3, 10 * number, number)), place(number * 0.5),
                                        ('page', number % 3))))
    return store, found


def drawn(store, entries):
    return [(run.key, run.blocks, run.parts.tobytes(), run.dynamic) for run, _turned in store.runs(entries, view(), False)]


def records(store, entries):
    """Every instance record the view's runs hold, one bytes object each."""
    size = webgpuscene.OBJECT_BYTES
    return sorted(blocks[at:at + size] for _key, blocks, _parts, _dynamic in drawn(store, entries) for at in range(0, len(blocks), size))


def test_a_moved_entry_is_drawn_where_it_went_with_no_new_hold():
    store, found = held()
    entries = [entry for _shape, entry in found]
    moved = [entries[2], entries[5], entries[6]]
    store.move(moved, [place(1.0), place(1.0), place(1.0)])
    generation = store.generation
    matrices = [place(7.0), place(-3.0, flip=True), place(1.25)]
    store.move(moved, matrices)
    assert store.generation == generation
    assert all(entry.matrix is matrix for entry, matrix in zip(moved, matrices, strict=True))
    fresh, again = held()
    for index, matrix in zip((2, 5, 6), matrices, strict=True):
        slot = again[index][1].slot
        fresh._worlds[slot] = matrix
        fresh._turned[slot] = np.linalg.det(matrix[:3, :3]) < 0.0
    assert records(store, entries) == records(fresh, [entry for _s, entry in again])


def test_an_entry_that_moved_is_drawn_in_a_run_of_its_own_and_is_static_again_after_it_rests():
    store, found = held()
    entries = [entry for _shape, entry in found]
    before = len(drawn(store, entries))
    store.move([entries[0]], [place(9.0)], frame=10)
    assert entries[0].dynamic and not entries[1].dynamic
    runs = drawn(store, entries)
    assert len(runs) == before + 1
    assert sum(dynamic for *_rest, dynamic in runs) == 1
    assert store.dynamic_entries() == [entries[0]]
    generation = store.generation
    assert store.rest(10 + webgpustore.REST_FRAMES - 1) == 0 and entries[0].dynamic
    assert store.rest(10 + webgpustore.REST_FRAMES + 1) == 1
    assert not entries[0].dynamic and store.dynamic_entries() == []
    assert store.generation > generation
    assert len(drawn(store, entries)) == before


def test_a_move_keeps_the_world_the_shadows_and_rays_read():
    store, found = held()
    entry = found[3][1]
    entry.caster = type('Drawn', (), {'world': entry.world})()
    drawn_before = entry.caster
    matrix = place(4.0)
    store.move([entry], [matrix])
    assert entry.world is matrix or np.array_equal(entry.world, matrix)
    assert drawn_before.world is entry.world or entry.caster is None


def test_an_entry_counts_the_holds_and_the_times_it_starts_or_stops_moving():
    store, found = held()
    (shape, entry), (_other_shape, other) = found[0], found[1]
    serials = (entry.serial, other.serial)
    store.move([entry], [place(4.0)])
    assert entry.serial != serials[0] and other.serial == serials[1]
    moved = entry.serial
    store.hold(shape, Static(entry.tail, entry.static.mesh), place(5.0), ('page', 0))
    assert entry.serial != moved and other.serial == serials[1]
    store.rest(10 * webgpustore.REST_FRAMES)
    assert other.serial == serials[1]


def members(store, node):
    """The entries at the places under ``node``."""
    return {entry for place in store.under([node]) for entry in place.entries()}


def test_the_entries_under_a_transform_are_found_by_its_node_and_not_after_they_are_collected():
    store = webgpustore.StaticStore()
    outer = basenodes.Transform(translation=(1, 0, 0))
    inner = basenodes.Transform(translation=(0, 1, 0))
    group = basenodes.Group()
    first, second = Shape(), Shape()
    path = NodePath([outer, inner, group])
    a = store.hold(first, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), place(0.0), ('page', 0), path)
    b = store.hold(second, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), place(1.0), ('page', 0), NodePath([outer]))
    assert members(store, outer) == {a, b}
    assert members(store, inner) == {a}
    assert members(store, group) == set()
    assert a.path() is path
    del first, a
    gc.collect()
    assert members(store, inner) == set()
    assert members(store, outer) == {b}


def test_a_signal_from_a_transform_moves_and_any_other_changes():
    outer = basenodes.Transform(translation=(1, 0, 0))
    shape = basenodes.Shape(geometry=basenodes.Box())
    outer.children = [shape]
    changes = webgpuwatch.Changes()
    changes.watch_path(NodePath([outer, shape]))
    count = changes.generation
    outer.translation = (2, 0, 0)
    assert changes.generation == count
    assert changes.take_moved() == [outer]
    assert changes.take_moved() == []
    path = basenodes.PositionInterpolator(key=[0.0, 1.0], keyValue=[(0, 0, 0), (4, 0, 0)])
    scene = basenodes.sceneGraph(children=[outer, path])
    scene.addRoute(path, 'value_changed', outer, 'set_translation')
    path.set_fraction = 0.5
    assert changes.generation == count
    assert changes.take_moved() == [outer]
    shape.appearance = basenodes.Appearance()
    assert changes.generation == count + 1
    outer.children.append(basenodes.Shape())
    assert changes.generation > count + 1
    assert changes.take_moved() == []


def test_a_move_writes_the_columns_of_the_entries_it_names_and_no_others():
    store, found = held(20)
    entries = [entry for _shape, entry in found]
    others = store._worlds[[entry.slot for entry in entries[8:]]].copy()
    matrices = [place(float(n)) for n in range(8)]
    store.move(entries[:8], matrices)
    assert np.array_equal(store._worlds[[entry.slot for entry in entries[:8]]], np.array(matrices))
    assert np.array_equal(store._worlds[[entry.slot for entry in entries[8:]]], others)


def glowing(count=6, glowers=(1, 4)):
    store = webgpustore.StaticStore()
    found = []
    for number in range(count):
        tail = np.zeros(webgpustore.TAIL_FLOATS, np.float32)
        if number in glowers:
            tail[4:7] = (5.0, 4.0, 3.0)
        shape = Shape()
        found.append((shape, store.hold(shape, Static(tail.tobytes(), Mesh(3, 0, 0)), place(float(number)), ('page', 0))))
    return store, found


def test_the_lights_of_a_moved_shape_are_where_it_went_and_those_of_the_others_are_made_once(monkeypatch):
    store, found = glowing()
    entries = [entry for _shape, entry in found]
    assert len(store.emitters(1.0)) == 2
    made = []
    original = webgpustore.StaticStore._emitters_of
    monkeypatch.setattr(webgpustore.StaticStore, '_emitters_of', lambda self, chosen, *given: made.append(len(chosen)) or original(self, chosen, *given))
    store.move([entries[1]], [place(20.0)])
    lights = store.emitters(1.0)
    assert len(lights) == 2 and sorted(float(each) for each in lights.position[:, 0]) == pytest.approx([4.0, 20.0])
    assert made == [5, 1]
    store.move([entries[1]], [place(30.0)])
    lights = store.emitters(1.0)
    assert sorted(float(each) for each in lights.position[:, 0]) == pytest.approx([4.0, 30.0])
    assert made == [5, 1, 1]
    store.emitters(1.0)
    assert made == [5, 1, 1]


def test_a_held_shape_the_frame_does_not_draw_gives_no_light():
    store, found = glowing()
    entries = [entry for _shape, entry in found]
    assert len(store.emitters(1.0)) == 2
    assert len(store.emitters(1.0, live=entries[:3], token=1)) == 1, 'the glowing shape of a level that is not drawn is held and lights nothing'
    assert len(store.emitters(1.0, live=entries[:5], token=2)) == 2
    assert store.emitters(1.0, live=entries[2:4], token=3) is None
    assert len(store.emitters(1.0)) == 2, 'with no live set every held shape counts'
    store.move([entries[4]], [place(20.0)])
    assert len(store.emitters(1.0, live=entries[:3], token=4)) == 1
    assert len(store.emitters(1.0, live=entries[3:], token=5)) == 1


def test_a_level_a_node_chooses_is_not_a_change_to_what_the_shapes_are_drawn_from():
    from OpenGLContext.scenegraph import lod  # noqa: PLC0415 only this test chooses a level

    chain = lod.LOD(level=[basenodes.Group(), basenodes.Group()], range=[10.0])
    changes = webgpuwatch.Changes()
    changes.watch_path(NodePath([chain]))
    count = changes.generation
    assert chain.show(1) is True
    assert changes.generation == count, 'the shapes of the level that stays are drawn from what they were'
    chain.range = [20.0]
    assert changes.generation == count + 1


class Watched:
    """An entry whose column is counted as it is read."""

    placements = None

    def __init__(self, entry, reads):
        self._entry, self._reads = entry, reads

    @property
    def slot(self):
        self._reads.append(1)
        return self._entry.slot


def test_runs_are_given_the_columns_of_the_entries_where_the_caller_holds_them():
    store, found = held()
    entries = [entry for _shape, entry in found]
    reads = []
    watched = [Watched(entry, reads) for entry in entries]
    columns = np.array([entry.slot for entry in entries], dtype=np.int64)
    made = store.runs(watched, view(), False, None, columns)
    assert reads == [] and made
    assert [run.blocks for run, _turned in made] == [run.blocks for run, _turned in store.runs(entries, view(), False)]
    store.runs(watched, view(), False)
    assert len(reads) == len(entries)


def test_a_posed_entry_is_drawn_with_the_moving_runs_and_is_not_an_entry_that_comes_to_rest():
    store = webgpustore.StaticStore()
    shape, other = Shape(), Shape()
    figure = store.hold(shape, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), place(0.0), ('page', 0), posed=True)
    plain = store.hold(other, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 3, 3)), place(1.0), ('page', 0))
    assert figure.dynamic and figure.posed and store.posed_entries() == [figure]
    assert store.dynamic_entries() == []
    assert store._spheres[figure.slot][3] == pytest.approx(1.5 * webgpustore.POSED_REACH)
    runs = store.runs([figure, plain], view(), False)
    assert sorted(run.dynamic for run, _turned in runs) == [False, True]
    store.move([figure], [place(2.0)], frame=1)
    store.begin_frame()
    assert np.allclose(store.before(np.array([figure.slot]))[0], place(2.0)), 'a posed entry is where it was a frame ago'
    assert store.rest(10_000) == 0 and figure.dynamic
    again = store.hold(shape, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), place(0.0), ('page', 0))
    assert again is figure and not figure.dynamic and not figure.posed and store.posed_entries() == []


def test_the_place_of_an_entry_is_the_path_to_the_last_transform_of_its_path_and_answers_the_same_matrix():
    shape = basenodes.Shape()
    inner = basenodes.Group(children=[shape])
    turned = basenodes.Transform(rotation=(0.0, 1.0, 0.0, 0.5), children=[inner])
    outer = basenodes.Transform(translation=(1.0, 2.0, 3.0), children=[turned])
    root = basenodes.Group(children=[outer])
    path = NodePath([root]) + outer + turned + inner + shape     # each path made from its parent, as a walk makes them
    store = webgpustore.StaticStore()
    entry = store.hold(Shape(), Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), path.transformMatrix(), ('page', 0), path)
    place = entry.placing
    assert list(place.path()) == [root, outer, turned]
    assert place.path().transformMatrix() is path.transformMatrix() is place.matrix is entry.matrix
    other = NodePath([root]) + outer + turned + inner + shape
    store.attach(entry, other)
    assert entry.placing is not place and list(entry.placing.path()) == [root, outer, turned]


def test_a_shape_that_comes_to_rest_or_starts_to_move_between_two_askings_gives_one_light():
    store, found = glowing()
    entries = [entry for _shape, entry in found]
    assert len(store.emitters(1.0, live=entries, token=1)) == 2
    store.move([entries[1]], [place(20.0)], frame=1)
    lights = store.emitters(1.0, live=entries, token=1)
    assert sorted(float(each) for each in lights.position[:, 0]) == pytest.approx([4.0, 20.0])
    store.move([entries[4]], [place(40.0)], frame=2)
    lights = store.emitters(1.0, live=entries, token=1)
    assert sorted(float(each) for each in lights.position[:, 0]) == pytest.approx([20.0, 40.0])
    assert store.rest(2 + webgpustore.REST_FRAMES + 1) == 2
    lights = store.emitters(1.0, live=entries, token=1)
    assert sorted(float(each) for each in lights.position[:, 0]) == pytest.approx([20.0, 40.0])


def test_the_ray_parts_of_a_frame_are_the_entries_that_stand_still_by_their_count_and_the_proxies_together():
    from types import SimpleNamespace

    from OpenGLContext.passes import devicerayscene

    store, found = held(4)
    entries = [entry for _shape, entry in found]
    for number, entry in enumerate(entries):
        entry.static.rays, entry.static.casts, entry.static.cutout = number != 3, number != 1, False
        entry.static.mapping = entry.static.resources = None
    store.move([entries[2]], [place(9.0)])
    stand_in = SimpleNamespace(mesh=Mesh(3, 0, 0), casts=True, tail=b'', mapping=None, resources=None)
    others = devicerayscene._OthersKey()
    parts = devicerayscene._ray_parts(entries, [], [(stand_in, place(2.0))], True, others)
    assert parts.keys == [(entries[0], entries[0].serial, 0.0), (entries[1], entries[1].serial, 0.0), others]
    # Which casters glow is read at the frame's lamp threshold, so another threshold is another part.
    brighter = devicerayscene._ray_parts(entries, [], [(stand_in, place(2.0))], True, others, threshold=0.5)
    assert brighter.keys[:2] == [(entries[0], entries[0].serial, 0.5), (entries[1], entries[1].serial, 0.5)]
    assert [mesh for mesh, _world, *_rest in parts.casters(parts.keys[0])] == [entries[0].static.mesh]
    assert list(parts.casters(parts.keys[1])) == []
    [(mesh, world, seen)] = parts.seen(parts.keys[1])
    assert mesh is entries[1].static.mesh and world is entries[1].world and seen is entries[1].seen
    assert [mesh for mesh, _world, *_rest in parts.casters(others)] == [stand_in.mesh]
    assert [material.tail for _mesh, _world, material in parts.seen(others)] == [b'']


def siblings(count=3):
    """A store with ``count`` shapes under one transform, the transform, its path, and the shapes and their paths."""
    outer = basenodes.Transform(translation=(1.0, 2.0, 3.0))
    top = NodePath([basenodes.Group()]) + outer
    store, shapes, paths = webgpustore.StaticStore(), [], []
    for _number in range(count):
        shape = basenodes.Shape()
        path = top + shape
        store.hold(shape, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), path.transformMatrix(), ('page', 0), path)
        shapes.append(shape)
        paths.append(path)
    return store, outer, top, shapes, paths


def test_the_shapes_under_one_transform_are_at_one_place_and_move_together():
    store, outer, top, shapes, _paths = siblings()
    entries = [store.find(shape) for shape in shapes]
    assert len({entry.placing for entry in entries}) == 1 and len(store.under([outer])) == 1
    before = entries[0].world
    outer.translation = (5.0, 0.0, 0.0)
    store.begin_frame()
    store.place(store.under([outer]), 4)
    slots = np.array([entry.slot for entry in entries])
    assert all(entry.matrix is top.transformMatrix() and entry.dynamic for entry in entries)
    assert np.array_equal(store.worlds_at(slots), np.repeat(top.transformMatrix()[None], 3, axis=0))
    assert np.array_equal(store.before(slots), np.repeat(np.asarray(before)[None], 3, axis=0))
    assert store.rest(4 + webgpustore.REST_FRAMES + 1) == 3 and not any(entry.dynamic for entry in entries)


def test_a_place_whose_matrix_is_the_one_it_has_is_not_placed_again():
    store, outer, _top, _shapes, _paths = siblings()
    placed = store.placed
    store.place(store.under([outer]), 4)
    assert store.placed == placed


def test_a_shape_held_at_a_place_that_is_moving_moves_with_the_rest():
    store, outer, top, shapes, _paths = siblings()
    outer.translation = (5.0, 0.0, 0.0)
    store.place(store.under([outer]), 1)
    late = basenodes.Shape()
    path = top + late
    entry = store.hold(late, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), path.transformMatrix(), ('page', 0), path)
    assert not entry.dynamic
    outer.translation = (6.0, 0.0, 0.0)
    store.place(store.under([outer]), 2)
    assert entry.dynamic and np.array_equal(store.worlds_at(np.array([entry.slot]))[0], top.transformMatrix())
    assert store.rest(2 + webgpustore.REST_FRAMES + 1) == len(shapes) + 1


def test_a_shape_held_anew_where_its_place_has_gone_takes_the_others_there():
    store, outer, _top, shapes, paths = siblings()
    entries = [store.find(shape) for shape in shapes]
    outer.translation = (5.0, 0.0, 0.0)
    matrix = paths[0].transformMatrix()
    store.hold(shapes[0], entries[0].static, matrix, ('page', 0), paths[0])
    assert np.array_equal(store.worlds_at(np.array([entry.slot for entry in entries])), np.repeat(matrix[None], 3, axis=0))


def test_a_place_with_none_left_is_let_go_with_its_columns():
    store, outer, _top, shapes, paths = siblings()
    shapes.clear()
    paths.clear()
    gc.collect()
    assert not len(store) and not store.under([outer])
    store.begin_frame()
    assert store.rest(10_000) == 0


def test_an_entry_drawn_at_a_path_made_again_leaves_the_place_it_had():
    store, outer, _top, shapes, _paths = siblings()
    entries = [store.find(shape) for shape in shapes]
    held = entries[0].placing
    again = NodePath([basenodes.Group()]) + outer + shapes[0]
    store.attach(entries[0], again)
    assert entries[0].placing is not held and set(held.entries()) == set(entries[1:])
    assert entries[0].matrix is held.matrix, 'where the column is until the entry is moved'


def assembly(parts=5):
    """A body of ``parts`` parts, each two transforms below it, and one part that hangs from the first."""
    top = basenodes.Transform(translation=(1.0, 0.0, 3.0), rotation=(0.0, 1.0, 0.0, 0.4))
    body = basenodes.Transform(translation=(0.0, 0.5, 0.0), scale=(1.5, 1.0, 0.7))
    root = NodePath([top]) + [body]
    store, entries, paths = webgpustore.StaticStore(), [], []
    shapes = [Shape() for _ in range(parts + 1)]
    for number in range(parts):
        hinge = basenodes.Transform(rotation=(1.0, 0.0, 0.0, 0.1 * number))
        paths.append(root + [hinge] + [basenodes.Transform(translation=(number, 0.2, -1.0), rotation=(0.0, 0.0, 1.0, 0.3))])
    paths.append(paths[0] + [basenodes.Transform(translation=(0.0, 2.0, 0.0))])
    for number, (shape, path) in enumerate(zip(shapes, paths, strict=True)):
        entries.append(store.hold(shape, Static(bytes(4 * webgpustore.TAIL_FLOATS), Mesh(3, 0, 0)), path.transformMatrix(), ('page', number), path))
    return store, entries, paths, top, body, shapes


def assert_placed(entries, paths):
    for entry, path in zip(entries, paths, strict=True):
        assert np.allclose(entry.world, path.transformMatrix(), rtol=0.0, atol=1e-9)


def test_the_parts_of_a_body_that_moves_ask_the_scene_for_one_matrix(monkeypatch):
    store, entries, paths, top, body, _shapes = assembly()
    store.place_under([body], 1)
    asked = []
    original = NodePath.transformMatrix
    monkeypatch.setattr(NodePath, 'transformMatrix', lambda self, *given, **named: asked.append(self) or original(self, *given, **named))
    body.translation = (4.0, 1.0, -2.0)
    body.rotation = (0.0, 1.0, 0.0, 1.1)
    store.place_under([body], 2)
    assert len(asked) == 1 and asked[0][-1] is body
    assert_placed(entries, paths)
    assert all(entry.placing.moved_at == 2 for entry in entries)
    assert np.array_equal(store.worlds_at(np.array([entry.slot for entry in entries])), np.array([entry.world for entry in entries]))


def test_a_body_whose_parts_move_as_well_is_where_the_scene_puts_it():
    store, entries, paths, top, body, _shapes = assembly()
    frame = 0

    def moved(*nodes):
        nonlocal frame
        frame += 1
        store.place_under(list(nodes), frame)
        assert_placed(entries, paths)

    def turn(node, by):
        node.rotation = (0.0, 1.0, 0.0, by)
        return node

    moved(turn(body, 0.2))
    moved(turn(body, 0.3))
    moved(turn(paths[2][-1], 0.9))
    moved(turn(body, 0.4))
    moved(turn(body, 0.5), turn(paths[1][-2], 0.7))
    moved(turn(body, 0.6))
    moved(turn(paths[0][-1], 0.6))
    moved(turn(top, 0.6))
    moved(turn(top, 0.7), turn(body, 0.8), turn(paths[0][-1], 0.1))
    moved(turn(top, 0.9))
    generation, placed = store.generation, store.placed
    store.place_under([top], frame + 1)
    assert store.generation == generation and store.placed == placed, 'a node that is where it was moves nothing'


def test_nothing_moves_under_a_node_the_store_has_no_path_through():
    store, entries, _paths, _top, _body, _shapes = assembly()
    before = store.placed
    store.place_under([basenodes.Transform()], 1)
    store.place_under([], 2)
    assert store.placed == before and not any(entry.dynamic for entry in entries)
