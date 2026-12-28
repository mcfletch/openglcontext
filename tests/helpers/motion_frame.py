"""What more than one test module takes from ``tests/unit/passes/test_motion_frame.py``."""

import numpy as np
from OpenGL import GL

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


SIZE = 96


def motion_image(texture):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RG, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(SIZE, SIZE, 2).astype('d')[::-1]


ROWS = (-3.0, -2.1, -1.2, -0.3, 0.6, 1.5, 2.4, 3.3)
CROWD_RADIUS = 0.4
CROWD_STEP = 0.12


def crowd():
    """Eight identical spheres in a column, which the pass draws as one instanced group, and the transforms that move them."""
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1),
                                                           roughness=1.0, metallic=0.0))
    movers = [basenodes.Transform(translation=(-2.0, y, 0), children=[
        basenodes.Shape(geometry=basenodes.Sphere(radius=CROWD_RADIUS), appearance=white)]) for y in ROWS]
    return [basenodes.Viewpoint(position=(0, 0, 8))] + movers, movers


def place(movers, step):
    for mover, y in zip(movers, ROWS, strict=True):
        mover.translation = (-2.0 + CROWD_STEP * step, y, 0)


def differing(first, second):
    """The share of the pixels whose motion differs; the few on a silhouette that the two paths cover differently count."""
    return float((np.abs(first - second).max(axis=2) > 1e-3).mean())
