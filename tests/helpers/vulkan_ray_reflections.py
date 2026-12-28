"""What more than one test module takes from ``tests/unit/backends/vulkan/test_vulkan_ray_reflections.py``."""

import math

from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, UnlitMaterial, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image


PANEL_AT = (0.0, 6.0, -4.0)


def mirror(roughness=0.04):
    return Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=roughness))


def red():
    return Appearance(material=UnlitMaterial(emissiveColor=(1.0, 0.0, 0.0)))


def panel(appearance=None, at=PANEL_AT, size=(4.0, 1.5, 0.2), **placement):
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=appearance or red())], **placement)


def scene(*things, floor=None):
    return [
        Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(20.0, 0.2, 20.0)), appearance=floor or mirror())]),
        *things,
    ]


def settled(context, frames=3):
    for _ in range(frames):
        picture = drawn_image(context)
    device = context.windowsystem.device
    assert not list(getattr(device, 'messages', []))
    return picture.astype(float)
