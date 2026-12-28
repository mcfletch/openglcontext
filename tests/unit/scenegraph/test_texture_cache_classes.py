"""The texture cache answers a request with a texture of the class asked for."""
from PIL import Image

from OpenGLContext.texturecache import TextureCache


class _First:
    def __init__(self, pil, topFirst=False):
        self.pil = pil


class _Second(_First):
    pass


def _picture(url='picture.png'):
    image = Image.new('RGB', (4, 4))
    image.info['url'] = url
    return image


def test_a_texture_of_its_own_is_made_for_each_class_asked_for():
    cache = TextureCache()
    picture = _picture()
    first = cache.getTexture(picture, _First, repeating=True)
    second = cache.getTexture(picture, _Second, repeating=True)
    assert type(first) is _First
    assert type(second) is _Second


def test_a_texture_stored_top_row_first_is_made_for_each_class_asked_for():
    cache = TextureCache()
    picture = _picture()
    first = cache.getTexture(picture, _First, topFirst=True)
    second = cache.getTexture(picture, _Second, topFirst=True)
    assert type(first) is _First
    assert type(second) is _Second


def test_a_class_asked_for_again_is_answered_from_the_cache():
    cache = TextureCache()
    picture = _picture()
    first = cache.getTexture(picture, _First, repeating=True)
    assert cache.getTexture(picture, _First, repeating=True) is first


def test_an_atlas_page_is_shared_by_the_classes_since_none_is_made():
    cache = TextureCache()
    picture = _picture()
    first = cache.getTexture(picture, _First)
    assert cache.getTexture(picture, _Second) is first
