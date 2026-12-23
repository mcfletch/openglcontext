"""A texture held as encoded bytes (:class:`~OpenGLContext.loaders.gltf.EncodedImage`), drawn without being written to a file."""
import io

import pytest
from PIL import Image

from OpenGLContext import renderoptions
from OpenGLContext.loaders.gltf import EncodedImage
from OpenGLContext.render import api as render_api
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Shape
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context


def green_png():
    stream = io.BytesIO()
    Image.new('RGB', (4, 4), (0, 255, 0)).save(stream, 'PNG')
    return stream.getvalue()


def test_the_image_is_read_from_the_bytes():
    assert EncodedImage(green_png()).image.size == (4, 4)


def test_one_with_no_bytes_has_no_image():
    assert EncodedImage().image is None


@pytest.mark.parametrize('api', ['gl', 'vulkan'])
def test_a_material_draws_with_it(api, monkeypatch):
    if api != 'gl' and render_api.for_api(api).unfit_as_default():
        pytest.skip(render_api.for_api(api).unfit_as_default())
    monkeypatch.setenv('OPENGLCONTEXT_API', api)
    renderoptions.reset_env_cache()
    material = PhysicalMaterial(baseColor=(1, 1, 1), baseTexture=EncodedImage(green_png()),
                                emissiveColor=(1, 1, 1), emissiveTexture=EncodedImage(green_png()))
    with scene_context([Shape(geometry=Box(size=(3, 3, 1)), appearance=Appearance(material=material))]) as context:
        context.OnDraw(force=1)
        red, green, blue = drawn_image(context)[40:56, 40:56].reshape(-1, 3).mean(axis=0)
    renderoptions.reset_env_cache()
    assert green > 150 > red + blue
