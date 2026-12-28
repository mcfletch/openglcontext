"""What more than one test module takes from ``tests/unit/backends/vulkan/test_vulkan_settled_with_crowds.py``."""

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.helpers import scenes
from tests.helpers.webgpu_mesh_pool import triangle


def statics(count, columns=8):
    """``count`` static triangles in two materials, each under a transform of its own."""
    shared = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.3 + 0.4 * n, 0.2), roughness=0.9, metallic=0.0)) for n in range(2)]
    return [basenodes.Transform(translation=(-3.0 + 0.4 * (n % columns), -2.5 + 0.4 * (n // columns), 0.0),
                                children=[basenodes.Shape(geometry=triangle(0.0, 0.0, 0.3), appearance=shared[n % 2])])
            for n in range(count)]


def crowd(count=12):
    """``count`` spheres of one radius, each in a place and a colour of its own: drawn as one instanced group."""
    shapes = [scenes.lit(basenodes.Sphere(radius=0.2), scenes.tint(index, count)) for index in range(count)]
    return [basenodes.Transform(translation=(index * 0.5 - 3.0, 2.0, 0.0), children=[shape]) for index, shape in enumerate(shapes)]
