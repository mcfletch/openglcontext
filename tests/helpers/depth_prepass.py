"""What more than one test module takes from ``tests/unit/passes/test_depth_prepass.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def quad(x=0.0, y=0.0, z=0.0, half=1.0):
    """A quad facing +z, centred at ``(x, y, z)``; the vertices carry the place, so no two are alike"""
    corners = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f') * half
    return PBRMesh(
        positions=corners + np.array([x, y, z], 'f'),
        normals=np.array([(0, 0, 1)] * 4, 'f'),
        texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
        indices=np.array([0, 1, 2, 0, 2, 3], np.uint32))


def _shape(mesh, colour=(0.8, 0.8, 0.8), **appearance):
    shape = basenodes.Shape(geometry=mesh, appearance=Appearance(
        material=PhysicalMaterial(baseColor=colour), **appearance))
    shape.objectsReady = True    # drawn before, as the pre-pass draws only such shapes
    return shape
