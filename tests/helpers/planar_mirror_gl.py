"""What more than one test module takes from ``tests/unit/passes/test_planar_mirror_gl.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.reflector import PlanarReflector


SIZE = (160, 120)


def _mirror(x=0.0, z=-4.0, size=6.0, reflector=None, y=0.0, **material):
    half = size / 2.0
    mesh = PBRMesh(
        positions=np.array([(-half, -half, 0), (half, -half, 0),
                            (half, half, 0), (-half, half, 0)], 'f'),
        normals=np.array([(0, 0, 1)] * 4, 'f'),
        texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
        indices=np.array([0, 1, 2, 0, 2, 3], np.uint32))
    settings = dict(baseColor=(1.0, 1.0, 1.0), metallic=1.0, roughness=0.0)
    settings.update(material)
    return basenodes.Transform(translation=(x, y, z), children=[basenodes.Shape(
        geometry=mesh, appearance=basenodes.Appearance(material=PhysicalMaterial(
            reflector=PlanarReflector() if reflector is None else reflector,
            **settings)))])


def _box(x, z, colour, size=3.0, y=0.0):
    return basenodes.Transform(translation=(x, y, z), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(size, size, size)),
        appearance=basenodes.Appearance(material=basenodes.Material(
            diffuseColor=colour, emissiveColor=colour)))])


def room(*mirrors):
    """A camera at z = 6 facing a mirror at z = -4, a red box behind the camera.

    Lit from overhead, so the mirror carries no highlight of a light at the
    eye over the middle of it.
    """
    return [basenodes.Viewpoint(position=(0.0, 0.0, 6.0)),
            basenodes.NavigationInfo(headlight=False),
            basenodes.DirectionalLight(direction=(0.0, -1.0, 0.0)),
            _box(0.0, 9.0, (1.0, 0.0, 0.0))] + list(mirrors or [_mirror()])


def _red(frame, box=12):
    """How many pixels of the middle of the frame are red."""
    height, width = frame.shape[:2]
    middle = frame[height // 2 - box:height // 2 + box,
                   width // 2 - box:width // 2 + box].astype(int)
    return int(((middle[..., 0] > 120) & (middle[..., 0] > middle[..., 1] + 60)).sum())
