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


def luminance(sky):
    return sky.mean(axis=-1)


def direction_pixel(sky, azimuth, elevation):
    """The pixel of an equirectangular ``sky`` that looks at ``azimuth`` (from -z toward +x) and ``elevation``, in radians."""
    height, width = sky.shape[:2]
    column = int((azimuth % (2.0 * math.pi) + math.pi) % (2.0 * math.pi) / (2.0 * math.pi) * width) % width
    row = int((math.pi / 2.0 - elevation) / math.pi * height)
    return row, column


class TestTheDuskBand:

    def test_a_bright_warm_band_lies_on_the_horizon_behind_the_skyline(self):
        sky = dusksky.dusk_panorama(512, sun_azimuth=math.radians(40.0), cloud=0.0)
        row, column = direction_pixel(sky, math.radians(40.0), math.radians(1.5))
        high_row, _ = direction_pixel(sky, math.radians(40.0), math.radians(45.0))
        assert luminance(sky)[row, column] > 6.0 * luminance(sky)[high_row, column]
        red, _green, blue = sky[row, column]
        assert red > 2.0 * blue and red > 1.5

    def test_the_band_is_brighter_toward_the_sun_than_away_from_it(self):
        sky = dusksky.dusk_panorama(512, sun_azimuth=math.radians(40.0), cloud=0.0)
        toward = luminance(sky)[direction_pixel(sky, math.radians(40.0), math.radians(1.5))]
        away = luminance(sky)[direction_pixel(sky, math.radians(220.0), math.radians(1.5))]
        assert toward > 2.5 * away

    def test_the_sun_is_below_the_horizon_at_dusk_and_a_disc_above_it_by_day(self):
        dusk = dusksky.panorama_for('dusk', 1024, cloud=0.0)
        assert dusk.max() < 20.0
        day = dusksky.panorama_for('day', 1024, sun_azimuth=0.5, cloud=0.0)
        row, column = direction_pixel(day, 0.5, math.radians(28.0))
        assert luminance(day)[row - 1:row + 2, column - 1:column + 2].max() > 30.0
        assert luminance(day)[direction_pixel(day, 0.5 + 1.0, math.radians(28.0))] < 3.0

    def test_haze_widens_the_band(self):
        clear = dusksky.dusk_panorama(512, cloud=0.0, haze=0.0)
        hazy = dusksky.dusk_panorama(512, cloud=0.0, haze=1.0)
        at = direction_pixel(clear, 0.35, math.radians(8.0))
        assert luminance(hazy)[at] > 1.3 * luminance(clear)[at]


class TestTheClouds:

    def test_the_cloud_is_lit_from_below_on_the_suns_side_and_dark_where_it_is_thick(self):
        clear = dusksky.dusk_panorama(512, cloud=0.0)
        cloudy = dusksky.dusk_panorama(512, cloud=0.9)
        band = (slice(46, 58), slice(220, 400))
        assert (luminance(cloudy)[band] > 1.15 * luminance(clear)[band]).any()
        overhead = (slice(20, 40), slice(None))
        assert (luminance(cloudy)[overhead] < 0.6 * luminance(clear)[overhead]).any()


class TestTheStars:

    def test_stars_are_faint_points_at_the_zenith_at_night_and_not_at_dusk(self):
        night = dusksky.panorama_for('night', 1024, cloud=0.0, stars=True)
        bare = dusksky.panorama_for('night', 1024, cloud=0.0, stars=False)
        cap = (slice(0, 120), slice(None))
        added = luminance(night)[cap] - luminance(bare)[cap]
        assert (added > 0.02).sum() > 40 and added.max() < 1.0
        dusk = dusksky.panorama_for('dusk', 256, stars=True)
        assert np.array_equal(dusk, dusksky.panorama_for('dusk', 256, stars=False))


class TestTheLightItGives:

    def test_a_wall_that_faces_the_band_is_lit_warm_and_one_that_faces_away_is_not(self):
        sky = dusksky.dusk_panorama(256, sun_azimuth=math.radians(90.0), cloud=0.0)
        toward = dusksky.irradiance(sky, (1.0, 0.0, 0.0))
        away = dusksky.irradiance(sky, (-1.0, 0.0, 0.0))
        assert toward[0] > 1.3 * toward[2]
        assert toward.sum() > 1.5 * away.sum()

    def test_an_even_sky_lights_a_surface_with_its_own_radiance(self):
        even = np.full((64, 128, 3), 0.7, np.float32)
        assert dusksky.irradiance(even, (0.0, 1.0, 0.0)) == pytest.approx((0.7, 0.7, 0.7), rel=0.02)


class TestTheTimesOfDay:

    def test_the_daylight_sky_is_blue_overhead(self):
        day = dusksky.panorama_for('day', 256, cloud=0.0)
        assert day[2, 100, 2] > 2.0 * day[2, 100, 0]

    def test_each_time_is_darker_than_the_one_before(self):
        means = [dusksky.panorama_for(name, 256).mean() for name in ('day', 'dusk', 'late', 'night')]
        assert means == sorted(means, reverse=True)

    def test_a_time_that_is_not_one_is_refused(self):
        with pytest.raises(ValueError, match='noon'):
            dusksky.panorama_for('noon')


def test_a_view_of_the_sky_is_a_picture():
    picture = dusksky.view_of(dusksky.dusk_panorama(128), 0.0, size=(32, 18))
    assert picture.shape == (18, 32, 3) and picture.dtype == np.uint8 and picture.max() > picture.min()
