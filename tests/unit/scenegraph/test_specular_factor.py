"""KHR_materials_specular's ``specularFactor`` weighs the whole dielectric reflection.

The extension scales both ends of the Fresnel curve by the factor: the reflectance at normal incidence is
``min(F0(ior) * specularColor, 1) * specularFactor`` and the grazing reflectance is ``specularFactor``. A dielectric of factor 0
reflects nothing, which is how a converter writes a purely diffuse surface, so a black one lit head-on draws black.
The case is drawn by desktop GL and by WebGPU, whose shaders each carry the rule.
"""
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 48


def black_sphere(specular: float) -> list:
    """A black, smooth dielectric sphere of the given specular factor, lit head-on by a point light at the eye."""
    return [
        basenodes.NavigationInfo(headlight=False),
        basenodes.Viewpoint(position=(0, 0, 3)),
        basenodes.PointLight(location=(0, 0, 3), intensity=0.5),
        basenodes.Shape(geometry=basenodes.Sphere(), appearance=basenodes.Appearance(material=PhysicalMaterial(
            baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=0.5, specular=specular))),
    ]


def highlight(api: str, specular: float) -> int:
    """The brightest channel at the centre of the sphere, where the light is reflected back at normal incidence."""
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    with scene_context(black_sphere(specular), size=(SIZE, SIZE), api=api, toneMapping='aces_narkowicz',
                       environment={'OPENGLCONTEXT_IBL': 'off'}) as context:
        return int(drawn_image(context)[SIZE // 2, SIZE // 2, :3].max())


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_a_dielectric_of_specular_factor_one_reflects_the_light_head_on(api):
    assert highlight(api, 1.0) > 20


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_a_dielectric_of_specular_factor_zero_reflects_nothing(api):
    assert highlight(api, 0.0) <= 1


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_half_the_factor_is_half_the_reflection(api):
    full, half = highlight(api, 1.0), highlight(api, 0.5)
    assert 0.4 * full <= half <= 0.6 * full
