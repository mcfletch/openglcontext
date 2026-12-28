"""A node a zone hides from the camera casts no shadow: the casters of the shadow maps are the draws of the view."""
from types import SimpleNamespace

import numpy as np

from OpenGLContext.passes.shadowmixin import ShadowMapMixin
from OpenGLContext.passes.zonepass import ZonesMixin
from OpenGLContext.scenegraph import basenodes, nodepath


class Pass(ShadowMapMixin, ZonesMixin):
    """The two mixins over a gather made of two shapes, with no GL and no walk."""

    def __init__(self, gathered):
        self._gathered = gathered

    def frameGather(self):
        return self._gathered

    def layerMask(self, gathered, frame=None):
        return None


def two_shapes():
    kept, hidden = (basenodes.Shape(geometry=basenodes.Box()) for _ in range(2))
    paths = [nodepath.NodePath([node]) for node in (kept, hidden)]
    matrices = [np.identity(4)] * 2
    return kept, hidden, SimpleNamespace(paths=paths, nodes=[kept, hidden], own=matrices, volumes=[None, None])


def test_a_hidden_node_is_left_out_of_the_casters():
    kept, hidden, gathered = two_shapes()
    found = Pass(gathered)
    found._zoneHidden = frozenset([hidden])
    assert [record[5] for record in found.shadows.planner.casterRecords()] == [kept]


def test_every_node_casts_where_a_zone_hides_none():
    kept, hidden, gathered = two_shapes()
    found = Pass(gathered)
    assert [record[5] for record in found.shadows.planner.casterRecords()] == [kept, hidden]


def test_the_casters_are_kept_while_the_zones_hide_the_same_nodes():
    kept, hidden, gathered = two_shapes()
    found = Pass(gathered)
    found._zoneHidden = frozenset([hidden])
    first = found.shadows.planner.casterRecords()
    assert found.shadows.planner.casterRecords() is first
    found._zoneHidden = frozenset([kept])
    assert [record[5] for record in found.shadows.planner.casterRecords()] == [hidden]
    found._zoneHidden = frozenset()
    assert [record[5] for record in found.shadows.planner.casterRecords()] == [kept, hidden]


class Walk(SimpleNamespace):
    """What the pool reads of a walk of shapes: the columns of answers it holds for its nodes"""

    def derive(self, key, make):
        return self.__dict__.setdefault('_held', {}).setdefault(key, make())

    def column(self, key, answer):
        held = self.__dict__.setdefault('_columns', {})
        if key not in held:
            held[key] = np.array([answer(node) for node in self.nodes], dtype=bool)
        return held[key]


def test_a_walk_that_holds_its_answers_has_the_casters_found_from_them():
    kept, hidden, plain = two_shapes()
    plain.nodes[1].castShadow = False
    walk = Walk(**vars(plain))
    found = Pass(walk)
    assert [record[5] for record in found.shadows.planner.casterRecords()] == [kept]
    found._zoneHidden = frozenset([kept])
    assert found.shadows.planner.casterRecords() == []


def test_the_casters_of_a_walk_are_those_of_the_nodes_asked_one_at_a_time(check_memo_inputs):
    kept, hidden, plain = two_shapes()
    found = Pass(Walk(**vars(plain)))
    asked = Pass(plain)
    asked._zoneHidden = found._zoneHidden = frozenset()

    def both(hiding):
        found._zoneHidden = asked._zoneHidden = frozenset(hiding)
    check_memo_inputs(lambda: [r[5] is kept for r in found.shadows.planner.casterRecords()], {
        'a shape zones hide': lambda: both([hidden]),
        'every shape zones hide': lambda: both([kept, hidden]),
        'no shape zones hide': lambda: both([]),
    }, fresh=lambda: [r[5] is kept for r in asked.shadows.planner.casterRecords()])
