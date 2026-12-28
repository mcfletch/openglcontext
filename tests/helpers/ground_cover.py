"""What more than one test module takes from ``tests/unit/world/test_ground_cover.py``."""

import numpy as np

from OpenGLContext.scenegraph.terrain import HeightField
from OpenGLContext.scenegraph.vegetation.cover import CoverSpecies, GroundCover


EXTENT = 1024.0


def _field(res=65):
    grid = np.zeros((res, res))
    return HeightField(grid, EXTENT, 10.0)


def _species(**named):
    named.setdefault('name', 'grass')
    named.setdefault('card', 'grass.png')
    return CoverSpecies(**named)


def _cover(**named):
    named.setdefault('field', _field())
    named.setdefault('species', _species())
    return GroundCover(**named)
