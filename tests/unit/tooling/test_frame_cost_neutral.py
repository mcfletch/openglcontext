"""A node that is not a shape and has no material keeps the frame's memos for the shapes beside it.

A grid, a splat cloud or a volume is drawn by the pass but is no shape: it has no appearance and no
geometry, so nothing the pass orders, batches, shadows or blends by is in it. A scene holding one is
walked, ordered and grouped from the same columns a scene of shapes alone is, and what it asks of the
node itself is asked of the node.
"""
import functools

import numpy as np
from vrml import node
from vrml.vrml97 import nodetypes

from OpenGLContext import frustum
from OpenGLContext.multiview.grid import Grid
from OpenGLContext.passes import instancing, shapestate
from OpenGLContext.passes._flat import FlatPass, opaqueDrawOrder
from OpenGLContext.passes.scenewalk import SceneWalk
from OpenGLContext.passes.walklooks import WalkLooks
from OpenGLContext.passes.shadowmixin import ShadowMapMixin
from OpenGLContext.scenegraph import basenodes, boundingvolume
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from tests.helpers.frame_costs import counting as _counting
from OpenGLContext.passes.shadowplan import ShadowPlanner


class Marker(nodetypes.Rendering, nodetypes.Children, node.Node):
    """A renderable that is no shape: it says whether it casts a shadow, and keeps one volume"""

    PROTO = 'Marker'
    castShadow = True
    fixedSortKey = (False, [], 0.0, [], None)

    def sortKey(self, mode, matrix):
        return (False, [], 0.0, [], None)

    def boundingVolume(self, mode):
        current = boundingvolume.getCachedVolume(self)
        if current is not None:
            return current
        return boundingvolume.cacheVolume(self, boundingvolume.BoundingVolume(), [(self, None)])

    def Render(self, mode=None):
        return 1


def _box(x, **look):
    appearance = basenodes.Appearance(material=PhysicalMaterial(**look))
    return basenodes.Transform(translation=(x, 0, 0), children=[
        basenodes.Shape(geometry=basenodes.Box(), appearance=appearance)])


def _pass(children):
    passing = FlatPass(basenodes.sceneGraph(children=children), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    passing.projection = np.eye(4, dtype='f')
    passing.viewport = (0, 0, 64, 64)
    return passing


def _scene(count, extra):
    return [*extra, *[_box(index * 3.0, baseColor=(0.1 * (index % 5), 0.5, 0.5)) for index in range(count)]]


NEUTRAL = (Grid, Marker)


# --- what is neutral -----------------------------------------------------------------

def test_a_renderable_with_no_appearance_and_no_geometry_is_neutral():
    assert shapestate.neutral(Grid()) and shapestate.neutral(Marker())


def test_a_shape_is_not_neutral_and_has_a_state():
    shape = basenodes.Shape(geometry=basenodes.Box())
    assert not shapestate.neutral(shape) and shapestate.has_state(shape)


def test_a_node_that_has_an_appearance_is_not_neutral():
    class Drawn(Marker):
        appearance = None
    assert not shapestate.neutral(Drawn()) and not shapestate.has_state(Drawn())


def test_a_set_of_records_that_has_only_shapes_and_neutral_nodes_is_columnar():
    passing = _pass(_scene(3, [Grid()]))
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    assert len(records) == 4 and shapestate.all_columnar(records) and not shapestate.all_shapes(records)


# --- the walk -----------------------------------------------------------------------

def test_the_walk_of_a_still_scene_with_a_neutral_node_is_the_one_it_made():
    for kind in NEUTRAL:
        passing = _pass(_scene(6, [kind()]))
        first = passing._walkPaths()  # noqa: SLF001 the walk is the work
        assert passing._walkPaths() is first, kind  # noqa: SLF001 as above


def test_a_walk_with_a_neutral_node_makes_no_entry_again(monkeypatch):
    made = _counting(monkeypatch, SceneWalk, 'walk_path')
    passing = _pass(_scene(20, [Grid(), Marker()]))
    passing._walkPaths()  # noqa: SLF001 the walk is the work counted
    made.clear()
    passing._walkPaths()  # noqa: SLF001 as above
    assert not made


def test_a_neutral_node_that_moves_is_walked_again():
    marker = Marker()
    moving = basenodes.Transform(translation=(0, 0, 0), children=[marker])
    passing = _pass([moving, *_scene(4, [])])
    first = passing._walkPaths()  # noqa: SLF001 the walk is the work
    moving.translation = (5, 0, 0)
    second = passing._walkPaths()  # noqa: SLF001 as above
    assert second is not first
    row = [path[-1] for path in second.paths].index(marker)
    assert second.matrices[row][3][0] == 5.0


# --- the order ----------------------------------------------------------------------

def test_the_opaque_order_of_a_scene_with_a_neutral_node_is_made_from_the_columns():
    passing = _pass(_scene(8, [Grid(), Marker()]))
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    assert passing._orderedByColumns(records, None) is not None  # noqa: SLF001 the order is the work


def test_the_order_by_columns_is_the_order_the_records_are_sorted_into():
    boxes = [_box(index * 3.0, baseColor=(0.2 * (index % 3), 0.5, 0.5)) for index in range(9)]
    passing = _pass([Grid(), *boxes[:4], Marker(), *boxes[4:]])
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    opaque = [(index, record) for index, record in enumerate(records) if not record[0][0]]
    expected = [index for index, _record in opaqueDrawOrder(opaque)]
    ordered = passing._orderedByColumns(records, None)  # noqa: SLF001 the order is the work
    assert [index for index, _record in ordered] == expected


# --- shadows ------------------------------------------------------------------------

def test_a_neutral_node_that_says_it_casts_no_shadow_is_left_out_of_the_casters():
    marker = Marker()
    passing = _pass(_scene(4, [marker, Grid()]))
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    records = passing.renderSet(np.eye(4), walk)
    nodes = [record[5] for record in ShadowPlanner.castingRecords(records)]  # noqa: SLF001 the casters are the work
    assert marker in nodes and not any(isinstance(each, Grid) for each in nodes)
    marker.castShadow = False
    assert marker not in [record[5] for record in ShadowPlanner.castingRecords(records)]  # noqa: SLF001 as above


def test_the_casters_of_a_held_walk_ask_the_shapes_nothing_again(monkeypatch):
    passing = _pass(_scene(12, [Grid(), Marker()]))
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    records = passing.renderSet(np.eye(4), walk)
    ShadowPlanner.castingRecords(records)  # noqa: SLF001 as above
    asked = _counting(monkeypatch, shapestate, 'state_of')
    ShadowPlanner.castingRecords(records)  # noqa: SLF001 as above
    assert not asked


# --- transmission and scattering ----------------------------------------------------

def test_a_scene_of_shapes_that_transmit_nothing_and_a_neutral_node_scans_no_record(monkeypatch):
    scans = _counting(monkeypatch, FlatPass, '_transmissiveRecords')
    passing = _pass(_scene(6, [Grid()]))
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    assert passing.transmissiveRecords(records) == set() and not scans


def test_glass_among_shapes_and_a_neutral_node_is_found():
    passing = _pass([Grid(), _box(0.0), _box(3.0, transmission=1.0), _box(6.0)])
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    found = passing.transmissiveRecords(records)
    assert [records[index][5].appearance.material.transmission for index in found] == [1.0]


# --- the grouping -------------------------------------------------------------------

def test_a_grouping_of_records_with_a_neutral_node_is_held_for_the_frames_that_follow():
    passing = _pass(_scene(10, [Grid()]))
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    records = passing.renderSet(np.eye(4), walk)
    memo = instancing.GroupMemo()
    instancing.build_instance_groups(list(records), min_instances=2, classify=passing.classifier(), memo=memo)
    assert memo.shapes is not None and len(memo.shapes) == len(records)
    before = memo.generation
    assert memo.matches(memo.shapes, memo.minimum, memo.signs, memo.apart) and memo.generation == before


# --- the volume of a grid -----------------------------------------------------------

def test_a_grid_is_sorted_under_the_key_a_shape_with_no_texture_has():
    assert Grid.fixedSortKey is shapestate.PLAIN_SORT_KEY
    passing = _pass(_scene(6, [Grid()]))
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    assert all(record[0] is shapestate.PLAIN_SORT_KEY for record in records)


def test_a_grid_answers_the_one_volume_until_it_is_asked_to_change():
    grid = Grid()
    first = grid.boundingVolume(None)
    assert grid.boundingVolume(None) is first
    assert type(first) is boundingvolume.BoundingVolume


# --- what the held walk is made from --------------------------------------------------

def _described(walk):
    """What a walk answers: each path's node, matrix, whether it has corners and whether it draws"""
    return tuple((type(path[-1]).__name__, tuple(np.round(np.asarray(matrix).ravel(), 4)), bool(bounded), bool(drawing))
                 for path, matrix, bounded, drawing in zip(walk.paths, walk.matrices, walk.bounded, walk.drawing))


def test_the_walk_with_neutral_nodes_follows_every_input_it_is_made_from():
    marker, grid = Marker(), Grid()
    moving = basenodes.Transform(translation=(0, 0, 0), children=[marker])
    boxes = [_box(index * 3.0) for index in range(4)]
    scene = basenodes.sceneGraph(children=[moving, grid, *boxes])
    passing = FlatPass(scene, [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))

    def asked():
        return _described(passing._walkPaths())  # noqa: SLF001 the walk is the memo

    def fresh():
        passing.sceneWalk.memo = None  # noqa: SLF001 the answer with no memo to read
        return _described(passing._walkPaths())  # noqa: SLF001 as above
    check_memo_inputs(asked, [
        ('a neutral node moved', lambda: setattr(moving, 'translation', (5, 0, 0))),
        ('a shape moved', lambda: setattr(boxes[1], 'translation', (40, 0, 0))),
        ('a shape given no geometry', lambda: setattr(boxes[2].children[0], 'geometry', None)),
        ('a neutral node taken out', lambda: setattr(moving, 'children', [])),
        ('a neutral node put back', lambda: setattr(moving, 'children', [Marker()])),
    ], fresh=fresh)


# --- a node that is walked again each frame ---------------------------------------------

class Emitter(Marker):
    """A renderable whose volume is a new object each time it is asked, as a particle emitter's is"""

    PROTO = 'Emitter'

    def boundingVolume(self, mode):
        return boundingvolume.BoundingVolume()


def test_the_node_answers_of_a_walk_last_while_a_node_that_is_walked_again_each_frame_is_in_the_scene():
    passing = _pass(_scene(8, [Emitter()]))
    passing._walkPaths()  # noqa: SLF001 the walk is the work; its first makes the states
    first = passing._walkPaths()  # noqa: SLF001 as above
    held = first.derive('looks', object)
    second = passing._walkPaths()  # noqa: SLF001 as above
    assert second is not first
    assert second.derive('looks', object) is held


def test_the_looks_of_a_walk_are_asked_again_for_the_shape_that_changes_and_no_other():
    boxes = [_box(index * 3.0) for index in range(4)]
    passing = _pass([Emitter(), *boxes])
    passing._walkPaths()  # noqa: SLF001 the walk is the work; its first makes the states
    shapes = [box.children[0] for box in boxes]
    scrolling = basenodes.TextureTransformMatrix3D()
    shapes[1].appearance.textureTransform = scrolling
    rows = np.array([passing._walkPaths().nodes.index(shape) for shape in shapes])  # noqa: SLF001 as above
    for _settling in range(3):
        # The first asking makes what the shapes' needs are held in, which counts as a change that names no shape.
        walked = passing._walkPaths()  # noqa: SLF001 as above
        walked.derive('looks', functools.partial(WalkLooks, len(walked.nodes))).of(rows, walked.nodes)
    first = passing._walkPaths()  # noqa: SLF001 as above
    held = first.derive('looks', object)
    scrolling.matrix = (1, 0, 0, 0.5, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
    second = passing._walkPaths()  # noqa: SLF001 as above
    again = second.derive('looks', object)
    assert again is not held
    assert [again.known(row) for row in rows] == [True, False, True, True]
