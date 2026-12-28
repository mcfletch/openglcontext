"""``ibl`` set on a running context takes effect on the next frame (GL)."""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context


def ball():
    """A ball in a scene with no light on, which the environment alone lights."""
    material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']),
            basenodes.Viewpoint(position=(0.0, 0.0, 4.0)),
            basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=basenodes.Appearance(material=material))]


def settled(context):
    for _ in range(4):
        image = drawn_image(context)
    return float(np.asarray(image).mean())


def test_turning_the_environment_off_and_on_changes_the_next_frames():
    with scene_context(ball(), size=(64, 64), environment={'OPENGLCONTEXT_IBL': 'analytic'}) as context:
        lit = settled(context)
        context.contextDefinition.ibl = 'off'
        dark = settled(context)
        context.contextDefinition.ibl = 'auto'
        back = settled(context)
    assert lit > 20.0
    assert dark < 1.0
    assert abs(back - lit) < 1.0
