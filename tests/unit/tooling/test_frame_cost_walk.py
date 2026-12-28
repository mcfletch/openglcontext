"""What the walk of a scene asks of each shape in a frame nothing has touched.

Each test counts the calls a frame makes into work that scales with the number of
shapes, so a per-shape query shows as a count that grows with the scene.
"""
import numpy as np
from vrml import node
from vrml.vrml97 import nodetypes

from OpenGLContext import frustum
from OpenGLContext.passes import shapestate
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.scenewalk import WalkedPath
from OpenGLContext.scenegraph import basenodes, boundingvolume
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling
from tests.helpers.frame_costs import counting as _counting


def _walking_pass(count):
    """A pass over ``count`` boxes, each in a transform of its own, with no frustum to cull against"""
    moves = [basenodes.Transform(translation=(index * 4.0, 0, 0), children=[
        basenodes.Shape(geometry=basenodes.Box(size=(2, 2, 2)))]) for index in range(count)]
    passing = FlatPass(basenodes.sceneGraph(children=moves), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    return passing, moves


# --- the walk ------------------------------------------------------------------------

def test_a_still_walk_asks_no_entry_and_no_volume_at_any_size(monkeypatch):
    unchanged = _counting(monkeypatch, WalkedPath, 'unchanged')
    corners = _counting(monkeypatch, boundingvolume.AABoundingBox, 'getPoints')
    states = _counting(monkeypatch, shapestate, 'state_of')

    def prepare(n):
        passing, _moves = _walking_pass(n)
        passing._walkPaths()  # noqa: SLF001 the walk is the work counted

        def frame():
            for calls in (unchanged, corners, states):
                calls.clear()
            passing._walkPaths()  # noqa: SLF001 as above
            return len(unchanged) + len(corners) + len(states)
        frame()
        return frame
    check_scaling(prepare, n=20, most=1.0, measure='count')


def test_a_walk_asks_each_entry_again_once_a_state_has_changed(monkeypatch):
    passing, moves = _walking_pass(10)
    first = passing._walkPaths()  # noqa: SLF001 the walk is what is held
    moves[3].children[0].geometry.size = (3, 3, 3)
    again = passing._walkPaths()  # noqa: SLF001 as above
    assert again is not first
    assert again.points[3][:, 0].max() - again.points[3][:, 0].min() == 3


def test_a_volume_edited_in_place_is_walked_again():
    passing, moves = _walking_pass(4)
    shape = moves[2].children[0]
    volume = shape.boundingVolume(passing)
    walked = lambda: tuple(np.round(passing._walkPaths().points[2].ravel(), 6))  # noqa: E731, SLF001 the walk is held to the volume
    check_memo_inputs(walked, [
        ('volume.size', lambda: setattr(volume, 'size', (6, 6, 6))),
        ('volume.center', lambda: setattr(volume, 'center', (1, 1, 1))),
    ], fresh=lambda: tuple(np.round(passing._walkPaths(fresh=True).points[2].ravel(), 6)))  # noqa: SLF001 as above


# --- the projection's depth ----------------------------------------------------------

class _Unbounded(nodetypes.Geometry, node.Node):
    """A geometry that offers no extent, so a view cannot be trimmed to the shapes"""

    PROTO = 'FrameCostUnbounded'

    def boundingVolume(self, mode=None):
        return boundingvolume.UnboundedVolume()


def _depth_of(passing):
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    return passing.greatestDepth(records), passing.greatestDepth(list(records))


def test_the_depth_is_trimmed_while_every_record_has_an_extent():
    passing, _moves = _walking_pass(5)
    trimmed, scanned = _depth_of(passing)
    assert trimmed == scanned == FlatPass.TRIMMED_DEPTH


def test_the_depth_is_not_trimmed_once_a_record_has_no_extent():
    passing, moves = _walking_pass(5)
    moves[2].children[0].geometry = _Unbounded()
    assert _depth_of(passing) == (0, 0)
    moves[2].children[0].geometry = basenodes.Box()
    assert _depth_of(passing) == (FlatPass.TRIMMED_DEPTH,) * 2
