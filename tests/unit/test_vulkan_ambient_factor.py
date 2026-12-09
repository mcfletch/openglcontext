"""The G-buffer's diffuse colour of a surface lit by the environment, on an ``api='vulkan'`` context.

Bounce light replaces the environment's diffuse light at a pixel by the light the rays gather, multiplied by the pixel's diffuse colour
(``ssgi_apply.slang``).  The diffuse colour the lit pass writes is the factor that multiplies the environment's irradiance in the pixel's
ambient light, so the ambient light of every surface is the same multiple of its diffuse colour: that of a plain surface.
"""
import numpy as np
import pytest
from PIL import Image

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, NavigationInfo, Shape, Sphere, Viewpoint,
)
from OpenGLContext.scenegraph.imagedata import ImageDataTexture  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

ALBEDO = (0.8, 0.4, 0.2)


def grey(level):
    return ImageDataTexture(image=Image.fromarray(np.full((4, 4, 3), level, np.uint8), 'RGB'))


def attachments(**material):
    """The diffuse colour and the ambient light the lit pass wrote at the middle of a sphere, as 0 to 1 colours."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    children = [Viewpoint(position=(0.0, 0.0, 3.0)), NavigationInfo(headlight=False),
                Shape(geometry=Sphere(radius=1.0), appearance=Appearance(material=PhysicalMaterial(
                    baseColor=ALBEDO, metallic=0.0, roughness=0.5, **material)))]
    with scene_context(children, size=(64, 64), api='vulkan', software=True, toneMapping='none', ibl='analytic',
                       rayTracedGI=True, rayTracedShadows=True) as context:
        for _ in range(4):
            drawn_image(context)
        gbuffer = webgpu_pass(context)._gbuffer    # noqa: SLF001 the pass's own G-buffer
        device = context.windowsystem.device
        colour = device.read_texture(gbuffer.diffuse_colour)[32, 32, :3].astype(float) / 255.0
        ambient = device.read_texture(gbuffer.ambient_diffuse)[32, 32, :3].astype(float)
    return colour, ambient



def test_a_plain_surface_has_its_albedo_for_a_diffuse_colour():
    colour, _ = attachments()
    assert colour == pytest.approx(ALBEDO, abs=0.01)


@pytest.mark.parametrize(('material', 'share'), [
    pytest.param({'clearcoat': 1.0}, 0.96, id='clear coat'),
    pytest.param({'diffuseTransmission': 0.5}, 0.5, id='translucency'),
    pytest.param({'occlusionTexture': grey(128)}, 128.0 / 255.0, id='occlusion map'),
])
def test_the_diffuse_colour_carries_what_the_surface_takes_from_the_irradiance(material, share):
    plain_colour, plain_ambient = attachments()
    colour, ambient = attachments(**material)
    assert colour / plain_colour == pytest.approx(share, abs=0.02)
    assert (ambient / colour) == pytest.approx(plain_ambient / plain_colour, rel=0.02)
