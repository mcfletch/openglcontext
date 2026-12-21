"""What a shape is drawn with is kept on the shape until a field it was made from is set.

The state (:mod:`OpenGLContext.passes.shapestate`), the instance grouping that is
kept while the states it was made from are, and the walk of the scene that is
kept while its paths are, each answer as a computation with no memo would. Each
test here edits one input in turn and holds the answer to the one worked out
afresh (:func:`OpenGLContext.testing.memo.check_memo_inputs`), or counts what a
frame made. None of it needs GL.
"""
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from vrml import cache, protofunctions

from OpenGLContext import frustum, lighting
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import quality, shapestate
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.instancing import GroupMemo, build_instance_groups
from OpenGLContext.passes.pbrpass import PBRPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling


@pytest.fixture(autouse=True)
def engine_choices():
    """Every test starts from the engine's own quality and lighting, and leaves them so"""
    quality.use('auto', 'auto')
    lighting.use('auto')
    yield
    quality.use('auto', 'auto')
    lighting.use('auto')


def _texture():
    return ImageDataTexture(image=Image.new('RGBA', (2, 2)))


def _sphere(radius=0.5, colour=(1, 0, 0)):
    return basenodes.Shape(
        geometry=basenodes.Sphere(radius=radius),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=colour)))


def _summary(state):
    return (state.drawing, state.transmissive, state.scatters, state.sort_fixed is None,
            None if state.origin is None else tuple(state.origin))


# --- the state ----------------------------------------------------------------

def test_a_state_is_held_until_a_field_it_was_made_from_is_set():
    shape = _sphere()
    first = shapestate.state_of(shape)
    assert shapestate.state_of(shape) is first
    shape.appearance.material.baseColor = (0, 1, 0)
    assert shapestate.state_of(shape) is not first


def test_the_state_follows_every_input_it_is_made_from():
    material = PhysicalMaterial()
    shape = basenodes.Shape(geometry=basenodes.Box(),
                            appearance=basenodes.Appearance(material=material))
    blended = basenodes.Appearance(material=PhysicalMaterial(transmission=0.5))
    texture = _texture()
    check_memo_inputs(lambda: _summary(shapestate.state_of(shape)), [
        ('material.transmission', lambda: setattr(material, 'transmission', 0.5)),
        ('appearance.alphaMode', lambda: setattr(shape.appearance, 'alphaMode', 'BLEND')),
        ('appearance.alphaMode, cleared', lambda: setattr(shape.appearance, 'alphaMode', 'OPAQUE')),
        ('appearance.texture', lambda: setattr(shape.appearance, 'texture', texture)),
        ('shape.appearance', lambda: setattr(shape, 'appearance', blended)),
        ('shape.geometry, removed', lambda: setattr(shape, 'geometry', None)),
    ], fresh=lambda: _summary(shapestate.ShapeState(shape)))


def test_the_state_of_a_shape_with_a_prototype_appearance_follows_its_body():
    """A prototype instance stands for the first node of its body, whose fields the state is made from"""
    scene = Loader.loads(b'''#X3D V4.0 utf8
PROFILE Full
PROTO Paint [ inputOutput SFColor tint 1 0 0 ] {
  Appearance { material PhysicalMaterial { baseColor IS tint } } }
Shape { appearance Paint { tint 0 0 1 } geometry Box { } }
''', 'paint.x3dv')
    shape = scene.children[0]
    body = protofunctions.stands_for(shape.appearance)
    assert body is not shape.appearance
    assert shapestate.state_of(shape).sort_fixed is not None
    texture = _texture()
    check_memo_inputs(lambda: _summary(shapestate.state_of(shape)), [
        ('body.alphaMode', lambda: setattr(body, 'alphaMode', 'BLEND')),
        ('body.alphaMode, cleared', lambda: setattr(body, 'alphaMode', 'OPAQUE')),
        ('body.texture', lambda: setattr(body, 'texture', texture)),
    ], fresh=lambda: _summary(shapestate.ShapeState(shape)))


def test_a_node_the_shapes_fields_hold_is_watched():
    """The material is two nodes below the shape, and setting one of its fields reaches the shape's state"""
    shape = _sphere()
    first = shapestate.state_of(shape)
    shape.appearance.material.transmission = 0.25
    assert shapestate.state_of(shape) is not first
    assert shapestate.state_of(shape).transmissive


def test_an_alpha_channel_that_arrives_with_an_image_changes_the_sort_key():
    """An appearance blends where its base texture has an alpha channel, which an image that loads
    without setting a field of the texture does not announce"""
    texture = ImageDataTexture()
    shape = basenodes.Shape(geometry=basenodes.Box(), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseTexture=texture)))
    held = shapestate.state_of(shape)
    assert held.sort_fixed is not None
    type(texture).image.fset(texture, Image.new('RGBA', (2, 2)), notify=False)
    found = shapestate.state_of(shape)
    assert found is not held
    assert found.sort_fixed is None


def test_a_shape_that_has_gone_leaves_nothing_behind():
    import gc

    from vrml import cache
    shape = _sphere()
    shapestate.state_of(shape)
    held = id(shape)
    assert held in cache.CACHE
    del shape
    gc.collect()
    assert held not in cache.CACHE


def test_a_state_does_not_keep_the_scene_its_shape_is_in():
    import gc
    import weakref

    from vrml import cache
    scene = basenodes.sceneGraph(children=[_sphere()])
    shape = scene.children[0]
    shapestate.state_of(shape)
    held = id(shape)
    gone = weakref.ref(scene)
    del scene, shape
    gc.collect()
    assert gone() is None
    assert held not in cache.CACHE


def test_a_shapes_dependencies_leave_out_the_storage_a_node_keeps_for_itself():
    """Setting a field of the scene a node's ``root`` field names does not make the shape's state again"""
    scene = basenodes.sceneGraph(children=[_sphere()])
    shape = scene.children[0]
    first = shapestate.state_of(shape)
    scene.children = [shape, _sphere()]
    assert shapestate.state_of(shape) is first


def _tile(shapes=60, looks=6):
    """``shapes`` shapes, each with a geometry of its own, sharing ``looks`` appearances that each hold a material and a texture"""
    appearances = [basenodes.Appearance(material=PhysicalMaterial(baseTexture=ImageDataTexture(
        image=Image.new('RGB', (2, 2))))) for _ in range(looks)]
    return [basenodes.Shape(geometry=_mesh(), appearance=appearances[at % looks]) for at in range(shapes)]


def _mesh():
    """A mesh of the kind a glTF tile holds: one triangle, with arrays of its own"""
    return PBRMesh(positions=np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], 'f'),
                   normals=np.array([[0, 0, 1]] * 3, 'f'), indices=np.array([0, 1, 2], 'I'))


def _counting(monkeypatch, owner, name):
    calls: list = []
    real = getattr(owner, name)

    def counted(*args, **named):
        calls.append(name)
        return real(*args, **named)
    monkeypatch.setattr(owner, name, counted)
    return calls


def _marginal(monkeypatch, owner, name, looks=6, few=40, many=160):
    """How many calls to ``owner.name`` each shape added to a tile of ``looks`` shared looks costs the states of a tile"""
    counts = []
    for size in (few, many):
        shapes = _tile(shapes=size, looks=looks)
        with monkeypatch.context() as patched:
            calls = _counting(patched, owner, name)
            for shape in shapes:
                shapestate.state_of(shape)
        counts.append(len(calls))
    return (counts[1] - counts[0]) / (many - few)


def test_a_shape_added_to_a_tile_connects_its_own_nodes_and_none_of_the_look_it_shares(monkeypatch):
    """The shape and its geometry are the two nodes the shape alone reaches"""
    from pydispatch import dispatcher
    assert _marginal(monkeypatch, dispatcher, 'connect') <= 2.5


def test_a_shape_added_to_a_tile_scans_the_fields_of_its_own_nodes_and_none_of_the_look_it_shares(monkeypatch):
    assert _marginal(monkeypatch, protofunctions, 'getFields') <= 2.5


def test_a_look_shared_by_many_shapes_makes_each_of_their_states_again_when_a_field_is_set():
    shapes = _tile(shapes=12, looks=3)
    first = [shapestate.state_of(shape) for shape in shapes]
    shapes[0].appearance.material.transmission = 0.5
    again = [shapestate.state_of(shape) for shape in shapes]
    for at, (before, now) in enumerate(zip(first, again, strict=True)):
        assert (now is not before) == (at % 3 == 0), at
    assert all(state.transmissive for state in again[::3])


def test_a_texture_below_a_shared_look_is_watched():
    shapes = _tile(shapes=6, looks=2)
    first = [shapestate.state_of(shape) for shape in shapes]
    shapes[1].appearance.material.baseTexture.image = Image.new('RGBA', (4, 4))
    again = [shapestate.state_of(shape) for shape in shapes]
    assert [now is not before for before, now in zip(first, again, strict=True)] == [False, True] * 3


def test_a_node_that_takes_the_place_of_another_is_watched_and_the_old_one_is_not():
    shape = _sphere()
    old = shape.appearance.material
    new = PhysicalMaterial(baseColor=(0, 0, 1))
    shapestate.state_of(shape)
    shape.appearance.material = new
    held = shapestate.state_of(shape)
    old.transmission = 0.5
    assert shapestate.state_of(shape) is held
    new.transmission = 0.5
    assert shapestate.state_of(shape) is not held


def test_a_node_reached_through_itself_is_watched_once_and_the_watch_ends():
    from vrml import cache
    outer = basenodes.Group(children=[])
    inner = basenodes.Group(children=[outer])
    outer.children = [inner]
    holder = cache.CacheHolder(outer, 'held', 'watch-cycle')
    shapestate.watch(holder, outer)
    assert holder.data == 'held'
    inner.children = []
    assert holder.data is None


def test_the_watches_of_a_look_do_not_outlast_its_shapes():
    import gc

    from vrml import cache
    shapes = _tile(shapes=8, looks=1)
    appearance = shapes[0].appearance
    for shape in shapes:
        shapestate.state_of(shape)
    watch = cache.CACHE.getHolder(appearance, shapestate.WATCH_KEY)
    assert watch is not None
    del shapes, shape
    gc.collect()
    assert len(list(watch.parents)) == 0


def test_a_state_made_for_the_first_time_does_not_move_the_generation_and_one_made_again_does():
    """A shape that had no state has nothing held from it, so a tile of new shapes leaves the walks and tables of the rest of the scene as they are"""
    shapes = [_sphere() for _ in range(3)]
    before = shapestate.generation()
    for shape in shapes:
        shapestate.state_of(shape)
    assert shapestate.generation() == before
    shapes[0].appearance.material.transmission = 0.5
    shapestate.state_of(shapes[0])
    assert shapestate.generation() > before


#: What a node's bounding volume is asked through: the cache its local matrices are held in.
MODE = SimpleNamespace(cache=cache.CACHE)


def _scene_with_a_moving_transform():
    """A Transform that holds a shape and one that holds none, each with the bounding volume read from it"""
    shape = _sphere()
    moving = basenodes.Transform(children=[shape])
    camera = basenodes.Transform()
    root = basenodes.Group(children=[moving, camera])
    shapestate.state_of(shape)
    shape.boundingVolume(MODE).getPoints()
    root.boundingVolume(MODE)
    return shape, moving, camera, root


@pytest.mark.parametrize('which', ['moving', 'camera'])
def test_a_transform_that_moves_leaves_the_generation_where_it_was(which):
    """What a frame holds is made from shapes and their volumes, which a parent's matrix is not part of: the walks and
    tables of a scene with an animated node in it are kept while it animates"""
    shape, moving, camera, root = _scene_with_a_moving_transform()
    before = shapestate.generation()
    {'moving': moving, 'camera': camera}[which].translation = (1.0, 2.0, 3.0)
    root.boundingVolume(MODE)
    assert shapestate.generation() == before
    assert shapestate.changed_since(before) == set()


def test_a_shape_whose_geometry_changes_moves_the_generation():
    shape, moving, camera, root = _scene_with_a_moving_transform()
    before = shapestate.generation()
    shape.geometry.radius = 2.0
    shape.boundingVolume(MODE)
    assert shapestate.generation() > before


def test_an_appearance_shared_by_a_tile_answers_for_every_shape_that_holds_it_from_one_look():
    shapes = _tile(shapes=30, looks=3)
    states = [shapestate.state_of(shape) for shape in shapes]
    assert len({id(state.look) for state in states}) == 3
    assert all(state.look is shapestate.look_of(shape.appearance) for state, shape in zip(states, shapes, strict=True))


def test_the_look_of_an_appearance_is_made_again_after_a_field_of_it_is_set():
    shapes = _tile(shapes=6, looks=2)
    first = shapestate.look_of(shapes[0].appearance)
    other = shapestate.look_of(shapes[1].appearance)
    shapes[0].appearance.alphaMode = 'BLEND'
    again = shapestate.look_of(shapes[0].appearance)
    assert again is not first
    assert again.fixed is None
    assert shapestate.look_of(shapes[1].appearance) is other
    assert shapestate.state_of(shapes[2]).sort_fixed is None
    assert shapestate.state_of(shapes[3]).sort_fixed is not None


def test_a_holder_that_depends_on_a_field_is_cleared_by_that_field_and_by_no_other():
    from vrml import cache
    shape = _sphere()
    holder = shapestate.holder(shape, 'volume', 'depend-test')
    holder.depend(shape, 'geometry')
    shape.castShadow = False
    assert holder.data == 'volume'
    shape.geometry = basenodes.Box()
    assert holder.data is None
    holder.set('again')
    shape.geometry = None
    assert holder.data is None
    assert cache.CACHE.getHolder(shape, 'depend-test') is holder


def test_a_holder_that_depends_on_a_field_by_name_or_object_is_the_same():
    shape = _sphere()
    by_name = shapestate.holder(shape, 1, 'by-name')
    by_object = shapestate.holder(shape, 2, 'by-object')
    by_name.depend(shape, 'appearance')
    by_object.depend(shape, protofunctions.getField(shape, 'appearance'))
    shape.appearance = basenodes.Appearance()
    assert (by_name.data, by_object.data) == (None, None)


def test_a_holder_that_depends_on_the_existence_of_a_node_is_not_cleared_by_its_fields():
    shape = _sphere()
    holder = shapestate.holder(shape, 'held', 'exists')
    holder.depend(shape.geometry, None)
    shape.geometry.radius = 3.0
    assert holder.data == 'held'


def test_a_chain_of_nodes_thousands_deep_is_watched():
    from vrml import cache
    chain = basenodes.Group(children=[])
    top = chain
    for _ in range(3000):
        below = basenodes.Group(children=[])
        chain.children = [below]
        chain = below
    holder = cache.CacheHolder(top, 'held', 'deep')
    shapestate.watch(holder, top)
    chain.children = [basenodes.Group()]
    assert holder.data is None


# --- the generation, read from another thread ---------------------------------------

def test_a_state_read_while_it_is_being_cleared_is_not_taken_for_current(monkeypatch):
    """A table tagged with the generation read in the middle of a clear is made again after it

    The writer may be a loader thread preempted anywhere in the clear. Whatever the render thread
    read of the state and of the generation at that moment, a later read of the generation that
    gives the same number has to mean the state is the one it read.
    """
    from vrml import cache

    shape = _sphere()
    shapestate.state_of(shape)
    seen: list = []
    clear = cache.CacheHolder.clear

    def interleaved(self, signal=None, sender=None):
        seen.append((shapestate.generation(), shapestate.state_of(shape)))
        clear(self, signal, sender)

    monkeypatch.setattr(cache.CacheHolder, 'clear', interleaved)
    cache.CACHE.getHolder(shape, shapestate.STATE_KEY).clear()
    monkeypatch.undo()
    assert seen
    read_generation, read_state = seen[0]
    assert shapestate.generation() != read_generation or shapestate.state_of(shape) is read_state


def test_a_generation_is_counted_under_a_lock(monkeypatch):
    """Two threads moving the generation at once each move it: the increment is not left to the interpreter"""
    import threading

    class Counting:
        def __init__(self):
            self.held = 0
            self.inner = threading.Lock()

        def __enter__(self):
            self.held += 1
            return self.inner.__enter__()

        def __exit__(self, *failure):
            return self.inner.__exit__(*failure)

    lock = Counting()
    monkeypatch.setattr(shapestate, '_lock', lock)
    before = shapestate.generation()
    shapestate.touched()
    shapestate.environment_changed()
    assert lock.held == 2
    assert shapestate.generation() == before + 2


# --- what the environment determines -------------------------------------------------

@pytest.fixture
def batching(monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', raising=False)
    passing = PBRPass.__new__(PBRPass)

    def ask(shape):
        return passing.classifier()(shape)

    def fresh(shape):
        key = passing._instanceKey(shape)  # noqa: SLF001 the key the state holds, which this test holds to its inputs
        return key, key is not None and bool(passing._instanceable(shape))  # noqa: SLF001 as above
    return ask, fresh


def test_the_key_of_a_sphere_follows_the_primitive_quality_in_use(batching):
    ask, fresh = batching
    shape = _sphere()
    check_memo_inputs(lambda: ask(shape), [
        ('quality low', lambda: quality.use('low', 'auto')),
        ('quality high', lambda: quality.use('high', 'auto')),
        ('quality auto', lambda: quality.use('auto', 'auto')),
        ('sphere.radius', lambda: setattr(shape.geometry, 'radius', 0.75)),
    ], fresh=lambda: fresh(shape))


def test_a_lighting_choice_makes_every_state_again():
    shape = _sphere()
    first = shapestate.state_of(shape)
    lighting.use('x3d')
    assert shapestate.state_of(shape) is not first
    again = shapestate.state_of(shape)
    lighting.use('x3d')
    assert shapestate.state_of(shape) is again


# --- the instance grouping -----------------------------------------------------------

def _records(shapes, signs=None):
    matrices = [np.identity(4) for _ in shapes]
    for index, sign in (signs or {}).items():
        matrices[index] = np.diag([sign, 1.0, 1.0, 1.0])
    return [(None, matrix, matrix, None, ('path', index), shape)
            for index, (shape, matrix) in enumerate(zip(shapes, matrices, strict=True))]


def _layout(grouping, shapes):
    groups, singles = grouping
    index = {id(shape): at for at, shape in enumerate(shapes)}
    return ([[index[id(member[5])] for member in group.members] for group in groups],
            [index[id(record[5])] for record in singles])


@pytest.fixture
def grouped(monkeypatch):
    """``(ask, fresh)`` for a list of shapes' grouping, with and without a memo"""
    monkeypatch.delenv('OPENGLCONTEXT_INSTANCE_COLLAPSE', raising=False)
    passing = PBRPass.__new__(PBRPass)
    memo = GroupMemo()

    def ask(shapes, signs=None):
        return _layout(build_instance_groups(_records(shapes, signs), min_instances=2,
                                             classify=passing.classifier(), memo=memo), shapes)

    def fresh(shapes, signs=None):
        return _layout(build_instance_groups(_records(shapes, signs), min_instances=2,
                                             classify=passing.classifier()), shapes)
    return ask, fresh


def test_the_grouping_follows_every_input_it_is_made_from(grouped):
    ask, fresh = grouped
    shapes = [_sphere() for _ in range(12)]
    texture = _texture()
    swapped = _sphere(radius=0.9)
    blended = basenodes.Appearance(material=PhysicalMaterial(), alphaMode='BLEND')
    signs: dict[int, float] = {}
    check_memo_inputs(lambda: ask(shapes, signs), [
        ('a modelview that mirrors', lambda: signs.update({0: -1.0})),
        ('sphere.radius', lambda: setattr(shapes[1].geometry, 'radius', 0.8)),
        ('appearance.alphaMode', lambda: setattr(shapes[2].appearance, 'alphaMode', 'MASK')),
        ('material.transmission', lambda: setattr(shapes[3].appearance.material, 'transmission', 0.5)),
        ('appearance.texture', lambda: setattr(shapes[4].appearance, 'texture', texture)),
        ('shape.geometry', lambda: setattr(shapes[6], 'geometry', swapped.geometry)),
        ('shape.appearance', lambda: setattr(shapes[8], 'appearance', blended)),
        ('a shape swapped for another', lambda: shapes.__setitem__(7, swapped)),
    ], fresh=lambda: fresh(shapes, signs))


def test_a_grouping_over_unchanged_shapes_is_the_one_held(grouped):
    ask, _fresh = grouped
    shapes = [_sphere() for _ in range(4)]
    first = ask(shapes)
    assert first[0] == [[0, 1, 2, 3]]
    memo_state = shapestate.generation()
    assert ask(shapes) == first
    assert shapestate.generation() == memo_state


def test_a_group_found_again_keeps_its_object_and_what_it_holds():
    passing = PBRPass.__new__(PBRPass)
    shapes = [_sphere() for _ in range(4)]
    memo = GroupMemo()
    first, _ = build_instance_groups(_records(shapes), min_instances=2,
                                     classify=passing.classifier(), memo=memo)
    first[0].needs = (shapestate.generation(), frozenset({'clearcoat'}))
    again, _ = build_instance_groups(_records(shapes), min_instances=2,
                                     classify=passing.classifier(), memo=memo)
    assert again[0] is first[0]
    assert again[0].needs == first[0].needs


def test_a_state_made_for_another_shape_does_not_make_the_grouping_again():
    passing = PBRPass.__new__(PBRPass)
    shapes = [_sphere() for _ in range(4)]
    memo = GroupMemo()
    first, _ = build_instance_groups(_records(shapes), min_instances=2,
                                     classify=passing.classifier(), memo=memo)
    elsewhere = _sphere()
    shapestate.state_of(elsewhere)
    elsewhere.appearance.material.baseColor = (0, 0, 1)    # a state made and one cleared move the generation
    again, _ = build_instance_groups(_records(shapes), min_instances=2,
                                     classify=passing.classifier(), memo=memo)
    assert again[0] is first[0]


# --- the walk -----------------------------------------------------------------------

def _walked(gathered):
    return (tuple(gathered.drawing), tuple(gathered.bounded),
            tuple(np.round(gathered.matrices.ravel(), 6)),
            tuple(np.round(gathered.points[gathered.bounded].ravel(), 6)),
            tuple(id(node) for node in gathered.nodes))


def _pass(count=3):
    moves = [basenodes.Transform(translation=(index * 4.0, 0, 0), children=[
        basenodes.Shape(geometry=basenodes.Box(size=(2, 2, 2)))]) for index in range(count)]
    passing = FlatPass(basenodes.sceneGraph(children=moves), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    return passing, moves


def test_the_walk_follows_every_input_it_is_made_from():
    passing, moves = _pass()
    other = basenodes.Box(size=(5, 5, 5))
    spare = basenodes.Transform(children=[basenodes.Shape(geometry=basenodes.Box())])
    check_memo_inputs(lambda: _walked(passing._walkPaths()), [   # noqa: SLF001 the walk is what is held to its inputs
        ('transform.translation', lambda: setattr(moves[0], 'translation', (0, 7, 0))),
        ('box.size', lambda: setattr(moves[1].children[0].geometry, 'size', (4, 4, 4))),
        ('shape.geometry', lambda: setattr(moves[2].children[0], 'geometry', other)),
        ('shape.geometry, removed', lambda: setattr(moves[0].children[0], 'geometry', None)),
        ('a shape added', lambda: moves[1].children.append(spare)),
    ], fresh=lambda: _walked(passing._walkPaths(fresh=True)))  # noqa: SLF001 as above


def test_an_unchanged_scene_is_walked_to_the_same_table():
    passing, _moves = _pass()
    first = passing._walkPaths()  # noqa: SLF001 the walk is what is held
    assert passing._walkPaths() is first  # noqa: SLF001 as above


def test_a_moved_path_is_the_only_one_walked_again(monkeypatch):
    passing, moves = _pass(count=20)
    passing._walkPaths()  # noqa: SLF001 as above
    walked = []
    real = FlatPass._walkPath  # noqa: SLF001 counts calls to the private step whose work is measured
    monkeypatch.setattr(FlatPass, '_walkPath', lambda self, index, *rest: walked.append(index) or real(self, index, *rest))
    moves[7].translation = (0, 3, 0)
    passing._walkPaths()  # noqa: SLF001 as above
    assert len(walked) == 1


# --- what a frame costs as the scene grows -------------------------------------------

def test_a_still_scene_makes_no_state_and_groups_nothing_at_any_size(monkeypatch):
    built = []
    real = shapestate.ShapeState.__init__
    monkeypatch.setattr(shapestate.ShapeState, '__init__',
                        lambda self, shape: built.append(shape) or real(self, shape))

    def prepare(n):
        passing = PBRPass.__new__(PBRPass)
        shapes = [_sphere() for _ in range(n)]
        memo = GroupMemo()

        def frame():
            built.clear()
            build_instance_groups(_records(shapes), min_instances=2,
                                  classify=passing.classifier(), memo=memo)
            return len(built)
        frame()
        return frame
    check_scaling(prepare, n=50, most=1.0, measure='count')


def test_an_edited_shape_makes_one_state_at_any_size(monkeypatch):
    built = []
    real = shapestate.ShapeState.__init__
    monkeypatch.setattr(shapestate.ShapeState, '__init__',
                        lambda self, shape: built.append(shape) or real(self, shape))

    def prepare(n):
        passing = PBRPass.__new__(PBRPass)
        shapes = [_sphere() for _ in range(n)]
        memo = GroupMemo()
        steps = iter(range(1, 10000))

        def frame():
            built.clear()
            shapes[n // 2].appearance.material.baseColor = (0.001 * next(steps) % 1.0, 0, 0)
            build_instance_groups(_records(shapes), min_instances=2,
                                  classify=passing.classifier(), memo=memo)
            return len(built)
        frame()
        return frame
    check_scaling(prepare, n=50, most=1.0, measure='count')


# --- a drawn frame ------------------------------------------------------------------------

def _field():
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=0.3), appearance=basenodes.Appearance(
        material=basenodes.Material(diffuseColor=(0, 1, 0))))
    return [basenodes.Transform(translation=(x - 5, y - 5, -15), children=[ball])
            for x in range(10) for y in range(10)]


def test_a_still_frame_groups_nothing_walks_nothing_and_makes_no_state(scene_context, monkeypatch):
    """The second frame of a scene nothing has touched reads the grouping, the walk and every state as they were"""
    asked = {'states': 0, 'keys': 0, 'walked': 0, 'groups': 0}
    real_state, real_key = shapestate.ShapeState.__init__, PBRPass._instanceKey  # noqa: SLF001 counts the work a frame makes
    real_walk, real_groups = FlatPass._walkPath, GroupMemo.groups_of  # noqa: SLF001 as above

    def count(name, function):
        def counted(*args, **named):
            asked[name] += 1
            return function(*args, **named)
        return counted
    monkeypatch.setattr(shapestate.ShapeState, '__init__', count('states', real_state))
    monkeypatch.setattr(PBRPass, '_instanceKey', count('keys', real_key))
    monkeypatch.setattr(FlatPass, '_walkPath', count('walked', real_walk))
    monkeypatch.setattr(GroupMemo, 'groups_of', count('groups', real_groups))
    with scene_context(_field(), size=(64, 64), ibl='off', shadows=False) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        assert asked['keys'] >= 1 and asked['walked'] >= 100
        for name in asked:
            asked[name] = 0
        context.OnDraw(force=1)
        assert asked['states'] == asked['keys'] == asked['walked'] == 0
        assert asked['groups'] == 1


def test_a_shape_edited_between_frames_is_the_only_one_made_again(scene_context, monkeypatch):
    made = []
    walked = []
    real_state, real_walk = shapestate.ShapeState.__init__, FlatPass._walkPath  # noqa: SLF001 counts the work a frame makes
    monkeypatch.setattr(shapestate.ShapeState, '__init__',
                        lambda self, shape: made.append(shape) or real_state(self, shape))
    monkeypatch.setattr(FlatPass, '_walkPath', lambda self, *args: walked.append(args[0]) or real_walk(self, *args))
    scene = _field()
    with scene_context(scene, size=(64, 64), ibl='off', shadows=False) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        made.clear()
        walked.clear()
        scene[7].children[0].appearance.material.diffuseColor = (1, 0, 0)    # the one ball every shape shares
        context.OnDraw(force=1)
        assert len(made) == 1
        scene[7].translation = (0, 0, -12)
        walked.clear()
        context.OnDraw(force=1)
        assert len(walked) == 1
