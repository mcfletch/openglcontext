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
    assert [record[5] for record in found._shadowCasterRecords()] == [kept]


def test_every_node_casts_where_a_zone_hides_none():
    kept, hidden, gathered = two_shapes()
    found = Pass(gathered)
    assert [record[5] for record in found._shadowCasterRecords()] == [kept, hidden]


def test_the_casters_are_kept_while_the_zones_hide_the_same_nodes():
    kept, hidden, gathered = two_shapes()
    found = Pass(gathered)
    found._zoneHidden = frozenset([hidden])
    first = found._shadowCasterRecords()
    assert found._shadowCasterRecords() is first
    found._zoneHidden = frozenset([kept])
    assert [record[5] for record in found._shadowCasterRecords()] == [hidden]
    found._zoneHidden = frozenset()
    assert [record[5] for record in found._shadowCasterRecords()] == [kept, hidden]
