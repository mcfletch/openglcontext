"""What more than one test module takes from ``tests/unit/passes/test_taau_quality.py``."""

import numpy as np
from PIL import Image
from numpy.lib.stride_tricks import sliding_window_view

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context


SIZE = 96
SCALED = {'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}


#: Frames of a half-size resolve: its jitter cycle is 32 long.
CONVERGED = 32


def glow():
    return PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0)


def slanted_edge():
    """A white square turned 0.35 radians: every edge is slanted."""
    square = basenodes.Shape(geometry=basenodes.Box(size=(5, 5, 0.1)), appearance=basenodes.Appearance(material=glow()))
    return [basenodes.Viewpoint(position=(0, 0, 8)),
            basenodes.Transform(rotation=(0, 0, 1, 0.35), children=[square])]


def checkered_floor(cell=2, size=256):
    """A floor stretching away under a texture of ``cell`` texel squares, black and white."""
    columns = (np.arange(size) // cell) % 2
    levels = ((columns[:, None] + columns[None, :]) % 2 * 255).astype('u1')
    material = PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0,
                                emissiveTexture=ImageDataTexture(image=Image.fromarray(np.dstack([levels] * 3), 'RGB')))
    floor = basenodes.Shape(geometry=basenodes.Box(size=(8, 0.05, 40)), appearance=basenodes.Appearance(material=material))
    return [basenodes.Viewpoint(position=(0, 2.0, 6), orientation=(1, 0, 0, -0.2)), floor]


def to_linear(levels):
    unit = levels / 255.0
    return np.where(unit <= 0.04045, unit / 12.92, ((unit + 0.055) / 1.055) ** 2.4)


def to_display(linear):
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(np.maximum(linear, 0), 1 / 2.4) - 0.055) * 255


def drawn(children, size, frames, move=None, **definition):
    """The last of ``frames`` frames of ``children``, grey levels; ``move(platform, frame)`` places the camera each."""
    with scene_context(children, size=(size, size), **definition) as context:
        platform = context.getViewPlatform()
        for number in range(frames):
            if move is not None:
                move(platform, number)
            image = drawn_image(context)
    return image.astype(float).mean(axis=2)


def bilinear(image, size):
    inside = image.shape[0]
    positions = (np.arange(size) + 0.5) * inside / size - 0.5
    low = np.clip(np.floor(positions).astype(int), 0, inside - 1)
    high = np.clip(low + 1, 0, inside - 1)
    t = np.clip(positions - low, 0.0, 1.0)
    rows = image[low] * (1 - t)[:, None] + image[high] * t[:, None]
    return rows[:, low] * (1 - t)[None, :] + rows[:, high] * t[None, :]


def error(image, truth):
    return float(np.abs(image - truth).mean())


def psnr(image, truth):
    return float(10 * np.log10(255.0 ** 2 / ((image - truth) ** 2).mean()))


def far_from_edges(truth, radius):
    """Where no edge of ``truth`` is within ``radius`` pixels."""
    gradient = np.abs(np.gradient(truth, axis=0)) + np.abs(np.gradient(truth, axis=1))
    padded = np.pad(gradient > 20, radius)
    near = sliding_window_view(padded, (2 * radius + 1, 2 * radius + 1)).max(axis=(2, 3))
    return ~near
