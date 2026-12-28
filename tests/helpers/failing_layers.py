"""What more than one test module takes from ``tests/unit/passes/test_failing_layers.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.reflector import PlanarReflector


FLOOR = np.array([(-5, 0, -5), (5, 0, -5), (5, 0, 5), (-5, 0, 5)], 'f')


def _mirror_room():
    floor = basenodes.Shape(
        geometry=PBRMesh(positions=FLOOR, normals=np.array([(0, 1, 0)] * 4, 'f'),
                         indices=np.array([0, 2, 1, 0, 3, 2], np.uint32)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(
            metallic=1.0, roughness=0.0, reflector=PlanarReflector())))
    box = basenodes.Transform(translation=(0, 1, 0), children=[basenodes.Shape(
        geometry=basenodes.Box(),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(1, 0, 0))))])
    return [basenodes.Transform(translation=(0, -1, -6), children=[floor, box])]
