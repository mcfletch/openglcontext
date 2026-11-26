"""A gradient Background as an equirectangular panorama the environment can be lit and reflected by."""
import numpy as np
import pytest

from OpenGLContext.passes import ibl
from OpenGLContext.scenegraph.background import Background
from OpenGLContext.scenegraph.texturebackground import TextureBackground

GREEN, RED = (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)


@pytest.fixture(autouse=True)
def _clear_env():
    ibl.set_equirect_env(None)
    yield
    ibl.set_equirect_env(None)


def sky():
    return Background(skyColor=[GREEN, RED], skyAngle=[1.0],
                      groundColor=[(0, 0, 1), (0, 0, 0)], groundAngle=[1.0])


def test_the_panorama_is_a_float_image_two_to_one():
    found = sky().gradientPanorama
    assert found.dtype == np.float32 and found.ndim == 3 and found.shape[2] == 3
    assert found.shape[1] == 2 * found.shape[0]


def test_the_zenith_is_the_first_sky_colour_and_the_nadir_the_first_ground_colour():
    found = sky().gradientPanorama
    assert found[0, 0] == pytest.approx(GREEN, abs=0.2)
    assert found[-1, 0] == pytest.approx((0, 0, 1), abs=0.2)


def test_a_row_varies_with_elevation_and_not_with_longitude():
    found = sky().gradientPanorama
    assert np.allclose(found, found[:, :1, :])
    assert not np.allclose(found[0], found[found.shape[0] // 2])


def test_the_colours_are_linear_radiance():
    flat = Background(skyColor=[(0.5, 0.5, 0.5)])
    assert flat.gradientPanorama[0, 0, 0] == pytest.approx(0.2140, abs=0.01)


def test_a_background_of_black_has_no_panorama():
    assert Background().gradientPanorama is None
    assert Background(skyColor=[(0, 0, 0)], groundColor=[(0, 0, 0)]).gradientPanorama is None


def test_a_background_with_side_images_has_no_panorama():
    assert TextureBackground(skyColor=[RED]).gradientPanorama is not None
    side = TextureBackground(skyColor=[RED], frontTexture=_image())
    assert side.gradientPanorama is None


def _image():
    from OpenGLContext.scenegraph import basenodes
    return basenodes.PixelTexture(image=[1, 1, 3, 0xFF0000])


def test_an_edit_of_a_colour_makes_a_new_panorama():
    background = sky()
    first = background.gradientPanorama
    assert background.gradientPanorama is first
    background.skyColor = [RED, GREEN]
    assert background.gradientPanorama is not first
    assert background.gradientPanorama[0, 0] == pytest.approx(RED, abs=0.2)


def test_the_environment_follows_a_bound_gradient():
    background = sky()
    ibl.follow_background(background, gradients=True)
    assert ibl.get_equirect_env() is background.gradientPanorama
    background.skyColor = [RED, GREEN]
    ibl.follow_background(background, gradients=True)
    assert ibl.get_equirect_env() is background.gradientPanorama


def test_a_scene_built_in_code_keeps_its_own_environment_under_a_gradient():
    ibl.set_equirect_env(np.ones((2, 4, 3), np.float32))
    ibl.follow_background(sky())
    assert ibl.get_equirect_env().shape == (2, 4, 3)
