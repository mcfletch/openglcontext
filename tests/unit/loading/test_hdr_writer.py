"""The Radiance RGBE writer: what it writes is what the decoder reads back.

RGBE keeps three 8-bit mantissas under one exponent, so a pixel is exact to a
share of its brightest channel: about 1/256 of it. The tests hold the writer to
that, to the header the decoder requires, and to refusing what it cannot write.
"""
import numpy as np
import pytest

from OpenGLContext.loaders import hdr


def _image(height=7, width=11, seed=3):
    return (np.random.RandomState(seed).rand(height, width, 3) ** 3 * 40.0).astype(np.float32)


def test_an_image_comes_back_within_the_precision_of_the_format():
    image = _image()
    back = hdr.load_hdr_bytes(hdr.save_hdr_bytes(image))
    assert back.shape == image.shape
    brightest = image.max(axis=2, keepdims=True)
    assert np.all(np.abs(back - image) <= brightest / 128.0 + 1e-12)


def test_black_stays_exactly_black():
    back = hdr.load_hdr_bytes(hdr.save_hdr_bytes(np.zeros((3, 4, 3), np.float32)))
    assert not back.any()


def test_a_value_far_above_one_survives():
    image = np.full((2, 2, 3), 5000.0, np.float32)
    back = hdr.load_hdr_bytes(hdr.save_hdr_bytes(image))
    assert np.allclose(back, 5000.0, rtol=1 / 128.0)


def test_a_value_far_below_one_survives():
    image = np.full((2, 2, 3), 1.0e-4, np.float32)
    back = hdr.load_hdr_bytes(hdr.save_hdr_bytes(image))
    assert np.allclose(back, 1.0e-4, rtol=1 / 128.0)


def test_the_first_row_written_is_the_first_row_read():
    image = np.zeros((2, 3, 3), np.float32)
    image[0] = 1.0
    back = hdr.load_hdr_bytes(hdr.save_hdr_bytes(image))
    assert back[0].min() > 0.9 and back[1].max() == 0.0


def test_the_header_is_the_one_radiance_writes():
    data = hdr.save_hdr_bytes(_image(5, 9))
    assert data.startswith(b'#?RADIANCE\n')
    assert b'FORMAT=32-bit_rle_rgbe\n' in data
    assert b'\n\n-Y 5 +X 9\n' in data


def test_a_wide_image_is_written_and_read():
    image = _image(4, 700)
    back = hdr.load_hdr_bytes(hdr.save_hdr_bytes(image))
    assert back.shape == (4, 700, 3)


@pytest.mark.parametrize('shape', [(4, 4), (4, 4, 4), (0, 4, 3), (4, 0, 3)])
def test_an_array_that_is_not_a_colour_image_is_refused(shape):
    with pytest.raises(ValueError, match='colour image'):
        hdr.save_hdr_bytes(np.zeros(shape, np.float32))


@pytest.mark.parametrize('bad', [np.nan, np.inf, -np.inf])
def test_a_value_that_is_not_finite_is_refused(bad):
    image = _image(2, 2)
    image[1, 1, 1] = bad
    with pytest.raises(ValueError, match='finite'):
        hdr.save_hdr_bytes(image)


def test_a_negative_value_is_written_as_black():
    image = np.full((1, 2, 3), -1.0, np.float32)
    assert not hdr.load_hdr_bytes(hdr.save_hdr_bytes(image)).any()


def test_a_file_is_written_whole(tmp_path):
    target = tmp_path / 'probe.hdr'
    image = _image()
    hdr.save_hdr(target, image)
    assert np.all(np.abs(hdr.load_hdr(str(target)) - image) <= image.max(axis=2, keepdims=True) / 128.0 + 1e-12)
    assert list(tmp_path.iterdir()) == [target]
