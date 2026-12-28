"""What more than one test module takes from ``tests/unit/backends/vulkan/test_vulkan_ray_shadows.py``."""

import math

from OpenGLContext.scenegraph.basenodes import Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


SIZE = (64, 64)


#: The columns of the middle row that see the floor in the occluder's shadow, and out of it.
SHADED, LIT = 9, 55


def white():
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))


def scene(light):
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        light,
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=white())]),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())]),
    ]


def sun():
    return DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0)
