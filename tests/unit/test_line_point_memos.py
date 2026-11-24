"""IndexedLineSet's and PointSet's cached buffers follow every field their contents are made from."""
from types import SimpleNamespace

import numpy as np
import pytest
from vrml import cache

from OpenGLContext.scenegraph.basenodes import Color, Coordinate, IndexedLineSet, PointSet

POINTS = [(0, 0, 0), (1, 0, 0), (1, 1, 0)]
COLORS = [(1, 0, 0), (0, 1, 0), (0, 0, 1)]


def _mode():
    return SimpleNamespace(cache=cache.CACHE)


def _lines():
    return IndexedLineSet(coord=Coordinate(point=POINTS), coordIndex=[0, 1, 2, -1],
                          color=Color(color=COLORS), colorPerVertex=False)


def _edits(node, other_points):
    """One edit for each field a colour or a position is made from, each changing what is drawn"""
    return [
        ('colorPerVertex', lambda: setattr(node, 'colorPerVertex', True)),
        ('color node', lambda: setattr(node, 'color', Color(color=[(0, 1, 1), (1, 1, 0), (1, 0, 1)]))),
        ('color values', lambda: setattr(node.color, 'color', [(0.5, 0.5, 0.5), (0.2, 0.2, 0.2), (0.1, 0.9, 0.1)])),
        ('coord node', lambda: setattr(node, 'coord', Coordinate(point=other_points))),
        ('coord values', lambda: setattr(node.coord, 'point', POINTS)),
    ]


def test_the_instanced_lines_follow_their_inputs(gl_context, check_memo_inputs):
    node = _lines()
    mode = _mode()
    check_memo_inputs(lambda: node.instanceGPU(mode), _edits(node, [(2, 0, 0), (3, 0, 0), (3, 1, 0)])
                      + [('coordIndex', lambda: setattr(node, 'coordIndex', [0, 2, 1, -1])),
                         ('colorIndex', lambda: setattr(node, 'colorIndex', [1]))],
                      same=lambda a, b: a is b)


def test_the_line_buffer_follows_its_inputs(gl_context, check_memo_inputs):
    node = _lines()
    mode = _mode()

    def ask():
        gpu = node._line_buffer(mode, bool(node.color and len(node.color.color)))
        return np.array(gpu.vbo.data)

    check_memo_inputs(ask, _edits(node, [(2, 0, 0), (3, 0, 0), (3, 1, 0)])
                      + [('coordIndex', lambda: setattr(node, 'coordIndex', [0, 2, 1, -1])),
                         ('colorIndex', lambda: setattr(node, 'colorIndex', [1]))])


def test_the_point_buffer_follows_its_inputs(gl_context, check_memo_inputs):
    node = PointSet(coord=Coordinate(point=POINTS), color=Color(color=COLORS))
    mode = _mode()

    def ask():
        points = np.asarray(node.coord.point, dtype='f')
        return np.array(node._point_buffer(mode, points, node.hasPointColours()).vbo.data)

    check_memo_inputs(ask, [
        ('color node', lambda: setattr(node, 'color', Color(color=[(0, 1, 1), (1, 1, 0), (1, 0, 1)]))),
        ('color values', lambda: setattr(node.color, 'color', [(0.5, 0.5, 0.5), (0.2, 0.2, 0.2), (0.1, 0.9, 0.1)])),
        ('coord node', lambda: setattr(node, 'coord', Coordinate(point=[(2, 0, 0), (3, 0, 0), (3, 1, 0)]))),
        ('coord values', lambda: setattr(node.coord, 'point', POINTS)),
    ])
