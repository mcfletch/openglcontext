"""The grain of a lamp's soft shadow falls on the same pixels under GL, WebGPU and Vulkan."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image

SIZE = (128, 128)


def surface(size, translation, **material):
    shape = basenodes.Shape(geometry=basenodes.Box(size=size),
                            appearance=basenodes.Appearance(material=PhysicalMaterial(metallic=0.0, roughness=1.0, **material)))
    return basenodes.Transform(translation=translation, children=[shape])


def room():
    """A wide lamp over a comb of thin bars over a floor, whose penumbra is read with a turn at each pixel."""
    bars = [surface((0.08, 0.05, 3.0), (x * 0.4, 0.2, 0.0), baseColor=(0.5, 0.5, 0.5)) for x in range(-3, 4)]
    return [
        basenodes.NavigationInfo(headlight=False),
        surface((1.6, 0.1, 1.6), (0.0, 1.8, 0.0), baseColor=(0.0, 0.0, 0.0), emissiveColor=(1.0, 1.0, 1.0),
                emissiveStrength=6.0),
        *bars,
        surface((8.0, 0.1, 8.0), (0.0, -0.8, 0.0), baseColor=(0.8, 0.8, 0.8)),
        basenodes.Viewpoint(position=(0.0, 1.2, 5.0), orientation=(1.0, 0.0, 0.0, -0.33)),
    ]


@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_a_lamps_shadow_is_grained_as_desktop_gl_grains_it(api, scene_context):
    def picture(name):
        with scene_context(room(), size=SIZE, api=name, emissiveLights=True,
                           environment={'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_IBL': 'off'}) as context:
            for _ in range(3):
                drawn = drawn_image(context)
        return np.asarray(drawn, dtype=int)[..., :3]

    expected, drawn = picture('gl'), picture(api)
    assert expected[64:, :].std() > 10, 'no shadow to compare'
    differing = (np.abs(expected - drawn).max(axis=2) > 8).mean()
    assert differing < 0.01, '%.1f%% of the pixels differ from desktop GL' % (100 * differing)
