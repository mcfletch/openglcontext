"""What more than one test module takes from ``tests/unit/passes/test_gbuffer.py``."""

import numpy as np
from OpenGL import GL


def sphere():
    """A copper-coloured metal sphere 6 m in front of the camera, lit by the environment."""
    from OpenGLContext.scenegraph import basenodes  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: PLC0415 kept with its use
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=1.5), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.8, 0.5, 0.3), metallic=0.8, roughness=0.3)))
    return [basenodes.Transform(translation=(0, 0, -6), children=[ball])]


SIZE = 96


def _read(texture, channels, width=SIZE, height=SIZE):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    form = {2: GL.GL_RG, 4: GL.GL_RGBA}[channels]
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, form, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(height, width, channels).astype('d')[::-1]
