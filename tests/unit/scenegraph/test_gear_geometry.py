"""The Gear's triangles for the shader path make a closed solid.

Every triangle edge is shared with one triangle that runs it the other way,
the winding puts the faces outward, and each face's stated normal is the way
its winding faces.
"""
from collections import Counter

import numpy as np
import pytest

from OpenGLContext.scenegraph.gear import Gear

SHAPES = [
    dict(inner_radius=0.1, outer_radius=0.5, width=0.1, teeth=20, tooth_depth=0.1),
    dict(inner_radius=0.2, outer_radius=1.5, width=0.3, teeth=60, tooth_depth=0.05),
    dict(inner_radius=0.1, outer_radius=0.5, width=0.1, teeth=3, tooth_depth=0.2),
]


def triangles(**shape):
    vertices, normals = Gear._generate_gear_triangles(**shape)
    return (np.asarray(vertices, np.float64).reshape(-1, 3, 3),
            np.asarray(normals, np.float64).reshape(-1, 3, 3))


def key(point):
    return tuple(np.round(point, 6))


@pytest.mark.parametrize('shape', SHAPES)
def test_every_edge_has_its_reverse_once(shape):
    corners, _ = triangles(**shape)
    edges = Counter()
    for triangle in corners:
        for first, second in ((0, 1), (1, 2), (2, 0)):
            edges[key(triangle[first]), key(triangle[second])] += 1
    open_edges = [edge for edge, count in edges.items()
                  if count != 1 or edges.get((edge[1], edge[0])) != 1]
    assert not open_edges, '%d of %d edges are open' % (len(open_edges), len(edges))


@pytest.mark.parametrize('shape', SHAPES)
def test_the_faces_are_outward(shape):
    corners, _ = triangles(**shape)
    volume = sum(np.dot(a, np.cross(b, c)) for a, b, c in corners) / 6.0
    assert volume > 0


@pytest.mark.parametrize('shape', SHAPES)
def test_each_normal_is_the_way_its_face_looks(shape):
    corners, normals = triangles(**shape)
    for (a, b, c), stated in zip(corners, normals[:, 0]):
        assert np.dot(np.cross(b - a, c - a), stated) > 0
