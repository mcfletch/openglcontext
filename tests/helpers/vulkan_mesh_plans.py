"""What more than one test module takes from ``tests/unit/backends/vulkan/test_vulkan_mesh_plans.py``."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers import scenes


SIZE = (96, 96)


def scene():
    """Two skinned bars in two poses, a mirrored one, and spheres and a box of materials of their own."""
    figures = scenes.two_skinned_bars_in_two_poses()
    mirrored = basenodes.Transform(translation=(0.0, 0.0, -1.0), scale=(-0.5, 0.5, 0.5), children=[scenes.skinned_bar([np.eye(4), scenes.bend(0.4)])])
    plain = [basenodes.Transform(translation=(-2.0 + 2.0 * n, -1.6, 0.0), children=[
        scenes.lit(basenodes.Sphere(radius=0.4) if n % 2 else basenodes.Box(size=(0.6, 0.6, 0.6)), scenes.tint(n, 3))]) for n in range(3)]
    texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    painted = basenodes.Shape(appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(1, 1, 1), baseTexture=texture)),
                              geometry=basenodes.Box(size=(0.5, 0.5, 0.5)))
    return [*figures, mirrored, *plain, basenodes.Transform(translation=(2.0, 1.6, 0.0), children=[painted])]


def picture(**definition):
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(3):
            drawn_image(context)
        image = drawn_image(context).astype(int)
        assert not context.windowsystem.device.messages
    return image
