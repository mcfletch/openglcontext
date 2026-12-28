"""What more than one test module takes from ``tests/unit/passes/test_volume_render_gl.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes, texture3d


def voxels(values):
    """A PixelTexture3D of ``values``, a ``(depth, height, width[, channels])`` uint8 array"""
    values = np.asarray(values, np.uint8)
    if values.ndim == 3:
        values = values[..., None]
    depth, height, width, channels = values.shape
    shifts = np.arange(channels - 1, -1, -1) * 8
    packed = (values.reshape(-1, channels).astype(np.int64) << shifts).sum(-1)
    return texture3d.PixelTexture3D(image=[channels, width, height, depth] + packed.tolist())


def uniform(value, size=8):
    return voxels(np.full((size, size, size), value, np.uint8))


def at_box(node, z):
    return basenodes.Transform(translation=(0, 0, z), children=[node])


def opaque_box(colour, z, size=(2, 2, 0.2)):
    return at_box(basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(
            diffuseColor=colour, emissiveColor=colour)),
        geometry=basenodes.Box(size=size)), z)
