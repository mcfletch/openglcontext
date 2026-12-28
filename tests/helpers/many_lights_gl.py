"""What more than one test module takes from ``tests/unit/passes/test_many_lights_gl.py``."""

import math
import numpy as np

from OpenGLContext.scenegraph.basenodes import Appearance, Background, Box, NavigationInfo, PhysicalMaterial, PointLight, Shape, Transform, Viewpoint


SIZE = 160
FOV = 0.785


#: Camera height over the floor, whose half-width in view is HEIGHT * tan(FOV / 2).
HEIGHT = 32.0


#: Lamp positions along x and along z: 36 lamps, 4 units apart.
ROW = (-10.0, -6.0, -2.0, 2.0, 6.0, 10.0)
LAMPS = [(x, z) for z in ROW for x in ROW]


def floor(material):
    return Transform(translation=(0, -0.5, 0), children=[
        Shape(appearance=Appearance(material=material), geometry=Box(size=(40, 1, 40)))])


def physical():
    return PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)


def camera(x=0.0, z=0.0):
    return Viewpoint(position=(x, HEIGHT, z), orientation=(1, 0, 0, -math.pi / 2), fieldOfView=FOV)


def lamp(x, z, **named):
    named.setdefault('radius', 1.9)
    named.setdefault('intensity', 1.0)
    return PointLight(location=(x, 0.6, z), shadows=False, **named)


def surroundings(x=0.0, z=0.0):
    return [camera(x, z), NavigationInfo(headlight=False), Background(skyColor=[(0, 0, 0)])]


def drawn(children, **definition):
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    definition.setdefault('ibl', 'off')
    definition.setdefault('renderer', 'pbr')
    with scene_context(children, size=(SIZE, SIZE), **definition) as context:
        context.gltf_scene_ambient = 0.0
        drawn_image(context)
        return np.asarray(drawn_image(context), dtype=float)
