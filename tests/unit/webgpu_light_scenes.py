"""Scenes of many lights over a floor, for the tests of the light buffer, its tiles and the emissive lights."""
import math

import numpy as np

from OpenGLContext.scenegraph.basenodes import (
    Appearance, Box, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def stone(colour=(0.8, 0.8, 0.8), roughness=0.7):
    return Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=roughness))


def lamps(count, side=10.0, height=1.2, radius=3.0, intensity=3.0, seed=7):
    """``count`` coloured point lights over a square of ``side``; the lights reach the ``radius`` from them, which 100 leaves to their attenuation."""
    rng = np.random.default_rng(seed)
    found = []
    for _ in range(count):
        x, z = (rng.random(2) - 0.5) * side
        colour = tuple(float(v) for v in 0.3 + 0.7 * rng.random(3))
        found.append(PointLight(location=(float(x), height, float(z)), color=colour, intensity=intensity,
                                attenuation=(0.0, 0.0, 1.0), radius=radius))
    return found


def floor():
    return Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(14.0, 0.2, 14.0)), appearance=stone())])


def boxes(count=12, seed=3):
    rng = np.random.default_rng(seed)
    found = []
    for _ in range(count):
        x, z = (rng.random(2) - 0.5) * 9.0
        found.append(Transform(translation=(float(x), 0.5, float(z)), children=[
            Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=stone((0.7, 0.4, 0.3), 0.4))]))
    return found


def overhead():
    return [Viewpoint(position=(0.0, 9.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False)]


def lit_floor(lights, boxes_count=12):
    """The floor and boxes seen from above, under ``lights``."""
    return [*overhead(), *lights, floor(), *boxes(boxes_count)]
