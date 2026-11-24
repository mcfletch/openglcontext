"""What a shape is drawn with is kept on the shape until a field it was made from is set.

The state (:mod:`OpenGLContext.passes.shapestate`), the instance grouping that is
kept while the states it was made from are, and the walk of the scene that is
kept while its paths are, each answer as a computation with no memo would. Each
test here edits one input in turn and holds the answer to the one worked out
afresh (:func:`OpenGLContext.testing.memo.check_memo_inputs`), or counts what a
frame made. None of it needs GL.
"""
import numpy as np
import pytest
from PIL import Image
from vrml import protofunctions

from OpenGLContext import frustum, lighting
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import quality, shapestate
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.instancing import GroupMemo, build_instance_groups
from OpenGLContext.passes.pbrpass import PBRPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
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
    """A holder watches each node the shape reaches once, and not the scene a node's ``root`` field names"""
    scene = basenodes.sceneGraph(children=[_sphere()])
    shape = scene.children[0]
    watched = []

    class Holder:
        def depend_signal(self, signal, sender):
            watched.append(sender)

    shapestate.watch(Holder(), shape)
    assert watched
    assert not any(node is scene for node in watched)
    for node in (shape, shape.geometry, shape.appearance, shape.appearance.material):
        assert sum(1 for each in watched if each is node) == 1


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
