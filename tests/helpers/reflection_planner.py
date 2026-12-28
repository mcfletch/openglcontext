"""What more than one test module takes from ``tests/unit/passes/test_reflection_planner.py``."""

import numpy as np

from OpenGLContext.multiview.strategy import ViewFrame
from OpenGLContext.multiview.views import View
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.reflector import PlanarReflector
from OpenGLContext.scenegraph.shape import Shape


QUAD = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f')
QUAD_INDICES = np.array([0, 1, 2, 0, 2, 3], np.uint32)
RECT = (0, 0, 400, 300)
ATLAS = (512, 512)


#: The view the frames are drawn through: a context's views persist from one
#: frame to the next, and a mirror's tile belongs to one of them.
VIEW = View()


class Path(tuple):
    """A stand-in node path: an object with an identity of its own."""


def perspective(near=0.1, far=100.0, fov=1.0, aspect=4 / 3):
    f = 1.0 / np.tan(fov / 2.0)
    return np.array([
        [f / aspect, 0, 0, 0],
        [0, f, 0, 0],
        [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)],
        [0, 0, -1, 0],
    ], 'd').T


def look_at(eye, target=(0.0, 1.5, -5.0)):
    eye = np.asarray(eye, 'd')
    forward = np.asarray(target, 'd') - eye
    forward /= np.linalg.norm(forward)
    side = np.cross(forward, (0.0, 1.0, 0.0))
    side /= np.linalg.norm(side)
    up = np.cross(side, forward)
    rotation = np.identity(4)
    rotation[:3, 0], rotation[:3, 1], rotation[:3, 2] = side, up, -forward
    translation = np.identity(4)
    translation[3, :3] = -eye
    return translation @ rotation


def _mirror(x=0.0, reflector=None, roughness=0.0, transparent=False):
    mesh = PBRMesh(positions=QUAD, indices=QUAD_INDICES)
    material = PhysicalMaterial(metallic=1.0, roughness=roughness,
                           reflector=reflector or PlanarReflector(interval=3))
    tmatrix = np.identity(4, 'f')
    tmatrix[3, :3] = (x, 1.5, -5.0)
    shape = Shape(geometry=mesh, appearance=Appearance(material=material))
    return ((transparent,), None, tmatrix, None, Path(('mirror', x)), shape)


def _frame(records, eye=(0.0, 1.6, 3.0), view=None):
    modelview = look_at(eye)
    projection = perspective()
    frame = ViewFrame(view or VIEW, None, RECT, modelview, projection,
                      modelview @ projection, None)
    frame.toRender = list(records)
    return frame


def behind(z=6.0):
    """A mirror behind the camera, facing the one in front of it: only that
    mirror's reflection sees it."""
    mesh = PBRMesh(positions=QUAD, indices=QUAD_INDICES)
    material = PhysicalMaterial(metallic=1.0, roughness=0.0,
                           reflector=PlanarReflector(interval=3))
    tmatrix = np.diag([-2.0, 2.0, -2.0, 1.0]).astype('f')
    tmatrix[3, :3] = (0.0, 1.5, z)
    shape = Shape(geometry=mesh, appearance=Appearance(material=material))
    return ((False,), None, tmatrix, None, Path(('behind', z)), shape)
