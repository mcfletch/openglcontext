"""The colour under the transparent pixels of a cut-out picture."""
from unittest.mock import MagicMock

import numpy as np
from PIL import Image

from OpenGLContext.passes.device import nodedrawers, vegetationdrawer
from OpenGLContext.scenegraph.cutout import bled_png, bleed_colour


def _leaf(path=None):
    pixels = np.zeros((8, 6, 4), 'u1')
    pixels[2:4, 1:3] = (40, 120, 20, 255)
    image = Image.fromarray(pixels)
    if path is not None:
        image.save(path)
    return image


def test_transparent_pixels_take_the_colour_around_them():
    found = np.asarray(bleed_colour(_leaf()))
    assert (found[..., :3] == (40, 120, 20)).all()
    assert (found[..., 3] == np.asarray(_leaf())[..., 3]).all()


def test_a_mipmap_of_the_bled_picture_is_the_colour_of_the_leaf():
    found = np.asarray(bleed_colour(_leaf()).convert('RGB').resize((1, 1), Image.Resampling.BOX))
    assert np.abs(found.astype(int) - (40, 120, 20)).max() <= 1


def test_a_picture_with_nothing_to_fill_or_to_fill_from_is_unchanged():
    for alpha in (0, 255):
        image = Image.new('RGBA', (4, 4), (1, 2, 3, alpha))
        assert bleed_colour(image).tobytes() == image.tobytes()


def test_an_encoded_picture_is_bled_to_png(tmp_path):
    path = tmp_path / 'leaf.png'
    _leaf(path)
    held = tmp_path / 'bled.png'
    held.write_bytes(bled_png(path.read_bytes()))
    assert (np.asarray(Image.open(held))[0, 0] == (40, 120, 20, 0)).all()


def test_a_vegetation_picture_on_a_graphics_device_is_bled(tmp_path, monkeypatch):
    """Vulkan and WebGPU upload the texels OpenGL does, so their mipmaps keep the leaf's colour."""
    uploaded = []
    monkeypatch.setattr(nodedrawers, 'write_pictures', lambda device, texture, pictures, levels: uploaded.extend(pictures))
    path = tmp_path / 'leaf.png'
    _leaf(path)
    vegetationdrawer._Texture(MagicMock(), str(path))  # noqa: SLF001 the drawer's upload, with no device
    assert (uploaded[0][0, 0] == (40, 120, 20, 0)).all()
