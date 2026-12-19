"""The sun of an equirectangular panorama, taken out as a directional light.

A panorama's sun is a few texels holding a large share of its light. Lighting a scene with it as part of the image-based light gives
the sun no shadow, and a traced ray finds it so rarely that its light arrives as scattered bright samples.
:func:`~OpenGLContext.loaders.panoramasun.split_sun` finds a compact source of that kind and returns it as a sun (a direction, an
illuminance and a colour) together with the panorama with the sun's texels filled from the sky around it.
"""
import math

import numpy as np
import pytest

from OpenGLContext.loaders import panoramasun

H, W = 256, 512


def direction_of(u: float, v: float) -> np.ndarray:
    """The direction the image-based light reads at texture coordinates (u, v): u = atan2(z, x) / 2pi + 1/2, v = acos(y) / pi."""
    longitude, polar = (u - 0.5) * 2.0 * math.pi, v * math.pi
    return np.array([math.cos(longitude) * math.sin(polar), math.cos(polar), math.sin(longitude) * math.sin(polar)])


def sky(level=(0.4, 0.5, 0.7)) -> np.ndarray:
    return np.broadcast_to(np.asarray(level, np.float32), (H, W, 3)).copy()


def with_disc(pixels: np.ndarray, u: float, v: float, radius_degrees: float, radiance) -> np.ndarray:
    """``pixels`` with a disc of ``radiance`` drawn about the direction at (u, v)."""
    centre = direction_of(u, v)
    directions = panoramasun.directions(H, W)
    inside = directions @ centre >= math.cos(math.radians(radius_degrees))
    pixels = pixels.copy()
    pixels[inside] = radiance
    return pixels


def irradiance_toward(pixels: np.ndarray, toward: np.ndarray) -> np.ndarray:
    """The RGB irradiance the panorama gives a plane facing ``toward``."""
    directions = panoramasun.directions(*pixels.shape[:2])
    weights = np.clip(directions @ toward, 0.0, None) * panoramasun.solid_angles(*pixels.shape[:2])
    return np.einsum('hw,hwc->c', weights, pixels)


SUN_U, SUN_V = 0.3, 0.3
SUN_RADIANCE = (40000.0, 36000.0, 30000.0)


@pytest.fixture
def sunny() -> np.ndarray:
    return with_disc(sky(), SUN_U, SUN_V, 1.0, SUN_RADIANCE)


def test_the_sun_is_found_where_the_light_reads_it(sunny):
    split = panoramasun.split_sun(sunny)
    assert split is not None
    angle = math.degrees(math.acos(min(1.0, float(split.sun.direction @ direction_of(SUN_U, SUN_V)))))
    assert angle < 0.5


def test_its_illuminance_is_the_light_of_the_disc_above_the_sky(sunny):
    split = panoramasun.split_sun(sunny)
    disc = panoramasun.directions(H, W) @ direction_of(SUN_U, SUN_V) >= math.cos(math.radians(1.0))
    solid_angle = panoramasun.solid_angles(H, W)[disc].sum()
    expected = (np.asarray(SUN_RADIANCE) - sky()[0, 0]) * solid_angle
    assert split.sun.illuminance == pytest.approx(expected.max(), rel=0.02)
    assert np.asarray(split.sun.colour) == pytest.approx(expected / expected.max(), rel=0.02)


def test_the_sky_and_the_sun_together_give_the_light_the_panorama_gave(sunny):
    split = panoramasun.split_sun(sunny)
    toward = split.sun.direction
    whole = irradiance_toward(sunny, toward)
    parts = irradiance_toward(split.sky, toward) + split.sun.illuminance * np.asarray(split.sun.colour)
    assert parts == pytest.approx(whole, rel=0.02)


def test_the_sky_left_has_no_sun_in_it(sunny):
    split = panoramasun.split_sun(sunny)
    assert split.sky.max() == pytest.approx(0.7, abs=0.01)
    assert split.sky.shape == sunny.shape and split.sky.dtype == np.float32


def test_the_panorama_given_is_not_changed(sunny):
    before = sunny.copy()
    panoramasun.split_sun(sunny)
    assert np.array_equal(sunny, before)


def test_the_sun_has_the_size_of_the_disc(sunny):
    split = panoramasun.split_sun(sunny)
    assert math.degrees(split.sun.angular_radius) == pytest.approx(1.0, rel=0.25)


def test_a_sky_without_a_bright_source_has_no_sun():
    gradient = sky() * np.linspace(0.2, 2.0, H, dtype=np.float32)[:, None, None]
    assert panoramasun.split_sun(gradient) is None


def test_a_long_strip_of_light_is_not_a_sun():
    strip = sky()
    strip[H // 2 - 2:H // 2 + 2, :] = 5000.0
    assert panoramasun.split_sun(strip) is None


def test_a_source_holding_little_of_the_light_is_not_taken_out():
    faint = with_disc(sky(), SUN_U, SUN_V, 0.5, (100.0, 100.0, 100.0))
    assert panoramasun.split_sun(faint) is None


def test_a_black_panorama_has_no_sun():
    assert panoramasun.split_sun(np.zeros((H, W, 3), np.float32)) is None


def test_a_sun_on_a_black_sky_is_found():
    split = panoramasun.split_sun(with_disc(np.zeros((H, W, 3), np.float32), SUN_U, SUN_V, 1.0, SUN_RADIANCE))
    assert split is not None
    assert split.sky.max() == 0.0


def test_a_panorama_with_no_three_channels_is_refused():
    with pytest.raises(ValueError, match='panorama'):
        panoramasun.split_sun(np.zeros((H, W), np.float32))
