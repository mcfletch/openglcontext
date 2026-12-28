"""What more than one test module takes from ``tests/unit/passes/test_shadow_back_faces.py``."""

import math

from OpenGLContext.scenegraph.basenodes import Appearance, Box, Coordinate, DirectionalLight, IndexedFaceSet, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def white():
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))


def seen_from_behind():
    floor = IndexedFaceSet(coord=Coordinate(point=[(-6, 0, -6), (6, 0, -6), (6, 0, 6), (-6, 0, 6)]),
                           coordIndex=[0, 1, 2, 3, -1], solid=False)
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0),
        Shape(geometry=floor, appearance=white()),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())]),
    ]
