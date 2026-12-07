"""A sky at dusk or night as an equirectangular HDR panorama, for an ``HDRBackground``. NumPy only, no GL.

:func:`dusk_panorama` paints a graded sky: indigo overhead, purple through the middle, and a pink and orange glow about the point
on the horizon where the sun went down, with cloud lit from below by what is left of it and, as the night deepens, stars.  The
result is linear radiance with values above 1 near the glow, which is what an image-based light wants; an ``HDRBackground``
draws it as the sky and lights the scene with it.

``night`` runs from 0 (the sun just below the horizon) to 1 (full night): the glow shrinks and darkens and the cloud loses its
colour.  The columns of the image run round the horizon, so the picture is a function of direction alone: the same
``seed`` makes the same sky.
"""
from __future__ import annotations

import math

import numpy as np

from OpenGLContext import noise

__all__ = ['dusk_panorama', 'sky_directions']


def sky_directions(width: int, height: int) -> np.ndarray:
    """The unit direction of each pixel of a ``(height, width)`` equirectangular image, as ``(height, width, 3)``.

    The middle column looks along -z, the left edge to the left of it, row 0 straight up.
    """
    lon = (np.arange(width) + 0.5) / width * 2.0 * math.pi - math.pi
    lat = math.pi / 2.0 - (np.arange(height) + 0.5) / height * math.pi
    cos_lat = np.cos(lat)[:, None]
    return np.stack([np.sin(lon)[None, :] * cos_lat, np.broadcast_to(np.sin(lat)[:, None], (height, width)),
                     -np.cos(lon)[None, :] * cos_lat], axis=-1)


def _smooth(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def dusk_panorama(width: int = 2048, *, night: float = 0.0, sun_azimuth: float = 0.35, sun_elevation: float = -2.0,
                  cloud: float = 0.55, seed: int = 7, stars: bool = True, brightness: float = 1.0) -> np.ndarray:
    """The sky as ``(width // 2, width, 3)`` float32 radiance.

    ``brightness`` scales the whole sky, for a scene whose exposure is set by its lamps.  ``sun_azimuth`` is the angle of the glow from -z toward +x in radians, ``sun_elevation`` the sun's height in degrees before
    ``night`` lowers it, ``cloud`` the share of the sky that cloud covers (0 to 1).
    """
    night = float(np.clip(night, 0.0, 1.0))
    height = width // 2
    d = sky_directions(width, height)
    elevation = np.arcsin(np.clip(d[..., 1], -1.0, 1.0))
    sun_height = math.radians(sun_elevation) - night * math.radians(14.0)
    sun = np.array([math.sin(sun_azimuth) * math.cos(sun_height), math.sin(sun_height), -math.cos(sun_azimuth) * math.cos(sun_height)])
    toward = np.clip(np.sum(d * sun, axis=-1), -1.0, 1.0)
    angle = np.arccos(toward)
    above = np.clip(elevation, 0.0, None)

    glow_strength = (1.0 - 0.92 * night) ** 2
    zenith = np.array([0.018, 0.026, 0.085]) * (1.0 - 0.8 * night)
    mid = np.array([0.20, 0.085, 0.24]) * (1.0 - 0.9 * night) + np.array([0.004, 0.006, 0.016])
    low = np.array([0.95, 0.28, 0.30]) * glow_strength + np.array([0.01, 0.014, 0.03])
    warm = np.array([2.6, 0.95, 0.32]) * glow_strength
    ramp = np.clip(above / (0.5 * math.pi), 0.0, 1.0)
    towards_zenith = np.power(ramp, 0.55)[..., None]
    towards_mid = _smooth(0.0, 0.45, ramp)[..., None]
    side = (0.45 + 0.55 * np.exp(-(angle / 1.3) ** 2))[..., None]
    sky = low * side * (1.0 - towards_mid) + mid * towards_mid
    sky = sky * (1.0 - towards_zenith) + zenith * towards_zenith
    glow = np.exp(-(angle / 0.55) ** 2)[..., None] * np.exp(-above / 0.22)[..., None]
    band = (np.exp(-above / 0.11) * np.exp(-(angle / 2.2) ** 2))[..., None]
    sky = sky + np.array([1.9, 0.62, 0.34]) * glow_strength * band * 0.55 + warm * glow * 0.5 + np.array([0.9, 0.4, 0.55]) * glow_strength * np.exp(-(angle / 1.2) ** 2)[..., None] * 0.25

    # cloud on a plane overhead: the further from straight up, the further the plane
    plane = 1.0 / np.maximum(d[..., 1], 0.06)
    cx, cz = d[..., 0] * plane * 1.8, d[..., 2] * plane * 1.8
    body = noise.fbm(cx, cz, seed, octaves=5)
    detail = noise.fbm(cx * 3.1 + 17.0, cz * 3.1 - 5.0, seed + 1, octaves=3)
    thickness = body * 0.8 + detail * 0.2
    edge = 1.0 - cloud * 0.9
    density = _smooth(edge - 0.03, edge + 0.14, thickness) * _smooth(0.0, 0.08, d[..., 1])
    # lit from the side the sun is on, from below: brighter toward it and low down, darker on the thick middle
    near_sun = np.exp(-(angle / 1.1) ** 2)
    shade = np.clip(1.0 - (thickness - edge) * 2.4, 0.0, 1.0)
    underlit = np.exp(-above / 0.5)
    lit = (near_sun * underlit * (0.35 + 0.65 * shade))[..., None]
    dark = np.array([0.045, 0.035, 0.085]) * (1.0 - 0.7 * night)
    pink = np.array([1.7, 0.55, 0.50]) * glow_strength
    cloud_colour = dark * (1.0 - lit) + pink * lit + np.array([0.12, 0.06, 0.12]) * (1.0 - night) * shade[..., None]
    sky = sky * (1.0 - density[..., None]) + cloud_colour * density[..., None]

    if stars and night > 0.05:
        rng = np.random.default_rng(seed)
        count = int(width * height * 0.0009)
        rows, columns = rng.integers(0, height, count), rng.integers(0, width, count)
        glint = rng.random(count) ** 4 * 1.6 * night
        seen = (elevation[rows, columns] > 0.02) * (1.0 - density[rows, columns])
        sky[rows, columns] += (glint * seen)[:, None] * np.array([0.95, 0.97, 1.1])

    # below the horizon: the haze colour, darkening downward
    ground = (low * 0.45)[0] if low.ndim > 1 else low * 0.45
    below = _smooth(0.0, 0.25, -elevation)[..., None]
    sky = sky * (1.0 - below) + (ground * np.exp(-np.clip(-elevation, 0.0, None) * 2.0)[..., None]) * below
    return np.asarray(np.maximum(sky * brightness, 0.0), np.float32)
