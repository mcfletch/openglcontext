"""The images of glTF textures are decoded when the texture is made."""
import io

from PIL import Image

from OpenGLContext.loaders.gltf.textures import _shared_texture


def _png(mode: str) -> bytes:
    held = io.BytesIO()
    Image.new(mode, (4, 4)).save(held, 'PNG')
    return held.getvalue()


def test_a_shared_texture_holds_a_decoded_image():
    """Tiles that load on several threads share the image, so none of them is left to decode it."""
    for mode in ('RGBA', 'RGB'):
        texture = _shared_texture(_png(mode), ())
        assert not getattr(texture.image, 'tile', None), mode
