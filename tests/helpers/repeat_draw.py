"""What more than one test module takes from ``tests/unit/scenegraph/test_repeat_draw.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.helpers.depth_prepass import quad


def _shape(look, mesh=None):
    return basenodes.Shape(geometry=mesh if mesh is not None else quad(), appearance=look)


def _scene():
    """Shapes of two appearances and two mesh kinds, in an order that mixes them"""
    stone = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.6, 0.5)))
    grass = Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.7, 0.2)))
    children = []
    for index in range(16):
        mesh = quad(x=-3.3 + 0.95 * (index % 8), y=-1.1 + 2.2 * (index // 8),
                     z=-0.4 * (index % 2), half=0.45)
        if index % 4 == 3:
            mesh.colors = np.tile(np.array([1.0, 0.2, 0.2, 1.0], 'f'), (4, 1))
        children.append(_shape(stone if index % 2 else grass, mesh))
    return children
