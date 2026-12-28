"""What a frame asks of the shapes it does not draw.

A level holds many more shapes than a view reaches, and a scene always has one
shape somewhere whose fields are set every frame (a scrolling texture, a pulsing
light). That moves the generation (:func:`~OpenGLContext.passes.shapestate.generation`),
so what a frame holds of the walk is made again, and each such step is held to
the shapes it draws and the shapes that changed rather than every shape the scene
holds.
"""
import collections
import gc
import itertools

import numpy as np

from OpenGLContext import frustum
from OpenGLContext.passes import shapestate
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.scenewalk import WalkedPath
from OpenGLContext.passes import shaderfeatures
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.passes.shadowmath import casts_shadow as shapestate_casts
from OpenGLContext.passes.shadowmath import casts_shadow_afresh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling
from tests.helpers.frame_costs import counting as _counting
from vrml import cache

DRAWN = 8


def _scene(culled):
    """``DRAWN`` boxes in view, ``culled`` beyond it, and one that is the scene's animated shape"""
    appearances = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.2 * kind, 0.5, 0.5))) for kind in range(3)]
    boxes = [basenodes.Transform(translation=(index * 3.0, 0, 0), children=[
        basenodes.Shape(geometry=basenodes.Box(), appearance=appearances[index % 3])]) for index in range(DRAWN + culled)]
    scroll = basenodes.TextureTransformMatrix3D()
    animated = basenodes.Shape(geometry=basenodes.Box(), appearance=basenodes.Appearance(
        material=PhysicalMaterial(), textureTransform=scroll))
    return boxes, animated


def scroll(shape, tick):
    """Move the texture of ``shape``, as an animated surface does each frame"""
    shape.appearance.textureTransform.matrix = (1, 0, 0, 0.01 * (tick % 50), 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)


def _passing(children):
    passing = FlatPass(basenodes.sceneGraph(children=children), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    passing.projection = np.eye(4, dtype='f')
    passing.viewport = (0, 0, 64, 64)
    return passing


def _frames(culled):
    """``(frame, passing)``: ``frame()`` sets a field of the animated shape, then walks, culls and orders, as a frame does"""
    boxes, animated = _scene(culled)
    passing = _passing([*boxes, animated])
    among = np.zeros(DRAWN + culled + 1, dtype=bool)
    among[:DRAWN] = True
    tick = [0]

    def frame():
        tick[0] += 1
        scroll(animated, tick[0])
        walk = passing._walkPaths()  # noqa: SLF001 the walk is the work counted
        records = passing.renderSet(np.eye(4), walk, among)
        assert len(records) == DRAWN
        assert passing._orderedByColumns(records, None) is not None  # noqa: SLF001 the order is the work counted
        return walk
    frame()
    frame()
    return frame, passing


def test_ordering_the_drawn_shapes_asks_nothing_of_the_culled_ones_at_any_size(monkeypatch):
    asked = [_counting(monkeypatch, shaderfeatures, 'shape_needs'), _counting(monkeypatch, shapestate, 'has_state'),
             _counting(monkeypatch, cache.CACHE, 'getHolder')]

    ticks = itertools.count()

    def prepare(culled):
        frame, passing = _frames(culled)
        walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
        among = np.zeros(len(walk.paths), dtype=bool)
        among[:DRAWN] = True
        animated = passing.scene.children[-1]

        def work():
            scroll(animated, next(ticks))
            for calls in asked:
                calls.clear()
            records = passing.renderSet(np.eye(4), passing._walkPaths(), among)  # noqa: SLF001 as above
            before = sum(len(calls) for calls in asked)
            assert passing._orderedByColumns(records, None) is not None  # noqa: SLF001 the order is the work counted
            return sum(len(calls) for calls in asked) - before
        work()
        return work
    check_scaling(prepare, n=40, most=1.0, measure='count')


def test_a_walk_after_a_change_asks_the_entries_of_the_shapes_that_changed_at_any_size(monkeypatch):
    asked = [_counting(monkeypatch, WalkedPath, 'unchanged'), _counting(monkeypatch, shapestate, 'state_of'),
             _counting(monkeypatch, shapestate, 'has_state')]

    def prepare(culled):
        frame, passing = _frames(culled)

        def work():
            for calls in asked:
                calls.clear()
            frame()
            return sum(len(calls) for calls in asked)
        work()
        return work
    check_scaling(prepare, n=40, most=1.0, measure='count')


# --- what a change of state names ------------------------------------------------------

def _boxes(count=4):
    shapes = [basenodes.Shape(geometry=basenodes.Box(), appearance=basenodes.Appearance(
        material=PhysicalMaterial(), textureTransform=basenodes.TextureTransformMatrix3D())) for _ in range(count)]
    return shapes


def test_a_shape_whose_texture_transform_is_set_is_the_shape_a_change_names():
    shapes = _boxes()
    for shape in shapes:
        shapestate.state_of(shape)
    mark = shapestate.generation()
    assert shapestate.changed_since(mark) == set()
    scroll(shapes[2], 1)
    assert shapestate.generation() > mark
    assert shapestate.changed_since(mark) == {shapes[2]}


def test_a_change_that_names_no_shape_is_answered_as_none():
    shapes = _boxes()
    for shape in shapes:
        shapestate.state_of(shape)
    for change in (shapestate.environment_changed, shapestate.touched):
        mark = shapestate.generation()
        scroll(shapes[0], mark)
        change()
        assert shapestate.changed_since(mark) is None


def test_changes_that_the_record_no_longer_reaches_are_answered_as_none(monkeypatch):
    shapes = _boxes()
    for shape in shapes:
        shapestate.state_of(shape)
    monkeypatch.setattr(shapestate, '_recent', collections.deque(maxlen=2))
    mark = shapestate.generation()
    for tick in range(3):
        scroll(shapes[tick], tick + 100)
    assert shapestate.changed_since(mark) is None
    assert shapestate.changed_since(shapestate.generation() - 2) == {shapes[1], shapes[2]}


def test_a_collected_shape_is_not_named():
    shapes = _boxes()
    for each in shapes:
        shapestate.state_of(each)
    del each
    gc.collect()  # what earlier tests left to collect moves the generation too
    mark = shapestate.generation()
    scroll(shapes[3], 7)
    shapes.pop()
    gc.collect()
    assert shapestate.changed_since(mark) == set()


# --- the columns of a walk --------------------------------------------------------------

def _column_scene():
    shapes = _boxes(6)
    return shapes, _passing([basenodes.Transform(translation=(index * 3.0, 0, 0), children=[shape]) for index, shape in enumerate(shapes)])


def test_the_casts_column_follows_every_shape_it_is_made_from():
    shapes, passing = _column_scene()

    def asked():
        return tuple(passing._walkPaths().column('casts', shapestate_casts).tolist())  # noqa: SLF001 the walk is what holds the column

    def worked_out():
        return tuple(casts_shadow_afresh(node) for node in passing._walkPaths(fresh=True).nodes)  # noqa: SLF001 as above
    asked()
    check_memo_inputs(asked, [
        ('a shape stops casting', lambda: setattr(shapes[1], 'castShadow', False)),
        ('another shape stops casting', lambda: setattr(shapes[4], 'castShadow', False)),
        ('the first casts again', lambda: setattr(shapes[1], 'castShadow', True)),
        ('after a texture moved', lambda: (scroll(shapes[3], 5), setattr(shapes[0], 'castShadow', False))),
    ], fresh=worked_out)


def test_the_transmissive_column_follows_every_shape_it_is_made_from():
    shapes, passing = _column_scene()

    def asked():
        walked = passing._walkPaths()  # noqa: SLF001 the walk is what holds the column
        return shapestate.walk_effects(walked)[1:]

    def worked_out():
        nodes = passing._walkPaths(fresh=True).nodes  # noqa: SLF001 as above
        return (any(shapestate.state_of(node).transmissive for node in nodes),
                any(shapestate.state_of(node).scatters for node in nodes))
    asked()
    check_memo_inputs(asked, [
        ('a shape transmits', lambda: setattr(shapes[2].appearance.material, 'transmission', 0.5)),
        ('it stops after a texture moved', lambda: (scroll(shapes[3], 9), setattr(shapes[2].appearance.material, 'transmission', 0.0))),
    ], fresh=worked_out)


def test_a_column_asks_only_the_shapes_a_change_names(monkeypatch):
    shapes, passing = _column_scene()
    asked = _counting(monkeypatch, shapestate, 'state_of')
    for _settling in range(2):
        passing._walkPaths()  # noqa: SLF001 the walk makes the states and volumes its first frames
    walked = passing._walkPaths()  # noqa: SLF001 the walk is what holds the column
    shapestate.walk_effects(walked)
    scroll(shapes[4], 3)
    walked = passing._walkPaths()  # noqa: SLF001 as above
    asked.clear()
    shapestate.walk_effects(walked)
    assert len(asked) <= 2
