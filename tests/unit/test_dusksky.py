"""The dusk panorama: a function of direction and a seed, brighter where the sun went down."""
import math

import numpy as np
import pytest

from OpenGLContext.scenegraph import dusksky


@pytest.fixture(scope='module')
def dusk():
    return dusksky.dusk_panorama(256)


def test_shape_dtype_and_finite(dusk):
    assert dusk.shape == (128, 256, 3) and dusk.dtype == np.float32
    assert np.isfinite(dusk).all() and dusk.min() >= 0.0


def test_the_same_seed_makes_the_same_sky(dusk):
    assert np.array_equal(dusk, dusksky.dusk_panorama(256))
    assert not np.array_equal(dusk, dusksky.dusk_panorama(256, seed=8))


def test_the_middle_column_looks_along_minus_z():
    d = dusksky.sky_directions(9, 5)
    assert d[2, 4, 2] == pytest.approx(-1.0, abs=0.01) and abs(d[2, 4, 0]) < 0.01
    assert np.allclose(np.linalg.norm(d, axis=-1), 1.0)


def test_the_glow_is_where_the_sun_went_down():
    east, west = math.pi / 2, -math.pi / 2
    sky = dusksky.dusk_panorama(256, sun_azimuth=east, cloud=0.0)
    near = sky[60:66, 192 - 8:192 + 8].mean()
    far = sky[60:66, 64 - 8:64 + 8].mean()
    assert near > 4.0 * far
    other = dusksky.dusk_panorama(256, sun_azimuth=west, cloud=0.0)
    assert other[60:66, 64 - 8:64 + 8].mean() > 4.0 * other[60:66, 192 - 8:192 + 8].mean()


def test_the_zenith_is_darker_than_the_horizon():
    clear = dusksky.dusk_panorama(256, cloud=0.0)
    assert clear[:4].mean() < 0.2 * clear[60:68].mean()


def test_night_darkens_the_sky_and_shows_stars():
    dusk = dusksky.dusk_panorama(256, cloud=0.0, stars=False)
    night = dusksky.dusk_panorama(256, night=1.0, cloud=0.0, stars=False)
    assert night.mean() < 0.3 * dusk.mean()
    with_stars = dusksky.dusk_panorama(256, night=1.0, cloud=0.0, stars=True)
    assert with_stars.max() > night.max()


def test_cloud_changes_the_sky_and_clear_sky_is_smooth():
    clear = dusksky.dusk_panorama(256, cloud=0.0)
    cloudy = dusksky.dusk_panorama(256, cloud=0.9)
    row = slice(20, 50)
    assert np.abs(np.diff(cloudy[row], axis=1)).mean() > 2.0 * np.abs(np.diff(clear[row], axis=1)).mean()


def test_brightness_scales_the_whole_sky():
    plain = dusksky.dusk_panorama(128, brightness=1.0)
    assert np.allclose(dusksky.dusk_panorama(128, brightness=0.5), plain * 0.5, rtol=1e-5)
