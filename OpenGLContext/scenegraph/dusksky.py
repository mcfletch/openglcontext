"""A sky from noon to night as an equirectangular HDR panorama, for an ``HDRBackground``. NumPy only, no GL.

:func:`dusk_panorama` paints the sky for a sun at a given height: a blue day sky with the sun's disc and glare above the horizon, and
below it the twilight sequence.  Just under the horizon a thin band of orange to pink light lies low behind the skyline, brightest
toward the sun's azimuth, with the pink "belt of Venus" above the dark blue of the earth's shadow opposite it.  Cloud is a fractal layer
lit from below on the sun's side, so its undersides glow and the thick middles stay dark; as the sun sinks the glow shrinks and
darkens and stars show at the zenith.  ``overcast`` replaces that cloud with a low, thick deck: soft large patches of thicker and
thinner grey-violet cloud, lit from below by the horizon's glow, with no edges and no clear sky between.  The result is linear radiance with values above 1 in the glow, which is what an image-based
light wants: an ``HDRBackground`` draws it as the sky and lights the scene with it, so the surfaces that face the band are lit warm.

The columns of the image run round the horizon, so the picture is a function of direction alone: the same ``seed`` makes the same sky.
:data:`TIMES` names four skies (``day``, ``dusk``, ``late`` and ``night``) and :func:`panorama_for` makes one; :func:`view_of` looks
through the panorama as a camera does, for a picture of it.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from OpenGLContext import diskcache, noise

#: The width from which a panorama is kept in the user's cache directory (:mod:`OpenGLContext.diskcache`): a smaller one is made faster than it is read.
_CACHED_WIDTH = 1024

__all__ = ['TIMES', 'dusk_panorama', 'irradiance', 'panorama_for', 'sky_directions', 'view_of']

#: The skies :func:`panorama_for` makes: the sun's height in degrees and ``night``, the share of the way from a dusk sun to the dark.
TIMES: dict[str, dict[str, float]] = {
    'day': {'sun_elevation': 28.0, 'night': 0.0},
    'dusk': {'sun_elevation': -2.0, 'night': 0.0},
    'late': {'sun_elevation': -2.0, 'night': 0.45},
    'night': {'sun_elevation': -2.0, 'night': 1.0},
}

#: How far the sun sinks, in degrees, between ``night`` 0 and 1.
_NIGHT_DEPTH = 14.0
#: The sun's angular radius in radians (half a degree), and the radiance of its disc.
_SUN_RADIUS = math.radians(0.27)
_SUN_RADIANCE = 120.0


def sky_directions(width: int, height: int) -> np.ndarray:
    """The unit direction of each pixel of a ``(height, width)`` equirectangular image, as ``(height, width, 3)``.

    The middle column looks along -z, the left edge to the left of it, row 0 straight up.
    """
    lon = (np.arange(width) + 0.5) / width * 2.0 * math.pi - math.pi
    lat = math.pi / 2.0 - (np.arange(height) + 0.5) / height * math.pi
    cos_lat = np.cos(lat)[:, None]
    return np.stack([np.sin(lon)[None, :] * cos_lat, np.broadcast_to(np.sin(lat)[:, None], (height, width)),
                     -np.cos(lon)[None, :] * cos_lat], axis=-1)


def _smooth(a: float, b: float, x: np.ndarray | float) -> np.ndarray:
    t = np.clip((np.asarray(x) - a) / (b - a), 0.0, 1.0)
    eased: np.ndarray = t * t * (3.0 - 2.0 * t)
    return eased


def _rgb(*values: float) -> np.ndarray:
    return np.array(values, dtype=np.float64)


def _glow(elevation: np.ndarray, away: np.ndarray, depth: float, haze: float) -> np.ndarray:
    """The twilight light at ``elevation`` radians above the horizon and ``away`` radians of azimuth from the sun, as ``(..., 3)``.

    ``depth`` is how far into the dark the sun is, 0 at the horizon to 1 at full night.  The light is a thin orange band on the horizon,
    pink above it, brightest toward the sun, and a broad purple that fades to the zenith's indigo.
    """
    above = np.clip(elevation, 0.0, None)
    strength = (1.0 - 0.93 * depth) ** 2.2
    toward = np.exp(-(away / 0.95) ** 2)
    thickness = 1.0 + 2.2 * haze
    band = np.exp(-above / (0.030 * thickness)) * (0.16 + 0.84 * toward)
    glow = np.exp(-above / (0.10 * thickness)) * (0.08 + 0.92 * toward)
    broad = np.exp(-above / 0.50) * (0.30 + 0.70 * toward)
    orange = _rgb(2.7, 1.00, 0.16)
    pink = _rgb(0.85, 0.20, 0.34)
    purple = _rgb(0.42, 0.15, 0.46)
    # the belt of Venus: pink, over the earth's shadow, opposite the sun
    opposite = np.exp(-((math.pi - away) / 1.1) ** 2) * (1.0 - depth)
    shadow_edge = np.exp(-((above - 0.10) / 0.07) ** 2) * opposite
    sky = (orange * (band * strength)[..., None] + pink * (glow * strength)[..., None] + purple * (broad * strength)[..., None]
           + _rgb(0.55, 0.22, 0.34) * (shadow_edge * 0.45 * strength)[..., None])
    ramp = _smooth(0.0, 1.0, np.sqrt(above / (0.5 * math.pi)))[..., None]
    zenith = _rgb(0.018, 0.026, 0.085) * (1.0 - 0.8 * depth)
    floor_light = _rgb(0.012, 0.016, 0.034)
    return np.asarray(sky * (1.0 - 0.35 * ramp) + zenith * ramp + floor_light)


def _day_sky(elevation: np.ndarray, theta: np.ndarray, sun_height: float) -> np.ndarray:
    """The daylight sky: blue overhead, paler toward the horizon, a glare about the sun and its disc."""
    above = np.clip(elevation, 0.0, None)
    ramp = np.power(np.clip(above / (0.5 * math.pi), 0.0, 1.0), 0.55)[..., None]
    sky = _rgb(0.36, 0.50, 0.80) * (1.0 - ramp) + _rgb(0.05, 0.16, 0.62) * ramp
    warmth = _smooth(0.0, 0.5, 1.0 - sun_height / (0.5 * math.pi))
    glare = np.exp(-(theta / 0.28) ** 2)[..., None] * _rgb(1.1, 0.8, 0.4) + np.exp(-(theta / 1.0) ** 2)[..., None] * _rgb(0.18, 0.13, 0.08) * (0.6 + warmth)
    disc = (1.0 - _smooth(_SUN_RADIUS, 1.6 * _SUN_RADIUS + 0.004, theta))[..., None] * _rgb(1.0, 0.92, 0.78) * _SUN_RADIANCE
    return np.asarray(sky + glare + disc)


@diskcache.cached_array('sky', noise, worth=lambda arguments: arguments['width'] >= _CACHED_WIDTH)
def dusk_panorama(width: int = 2048, *, night: float = 0.0, sun_azimuth: float = 0.35, sun_elevation: float = -2.0,
                  cloud: float = 0.55, seed: int = 7, stars: bool = True, brightness: float = 1.0, haze: float = 0.3,
                  overcast: float = 0.0) -> np.ndarray:
    """The sky as ``(width // 2, width, 3)`` float32 radiance.

    ``sun_azimuth`` is the angle of the sun from -z toward +x, in radians, and ``sun_elevation`` its height in degrees above the horizon
    (below it where negative), lowered a further 14 degrees as ``night`` goes from 0 to 1.  At a sun height of 10 degrees or more the sky
    is a day sky with the sun's disc in it; from the horizon down it is the twilight.  ``cloud`` is the share of the sky that cloud covers, 0 to 1;
    ``haze`` the thickness of the air near the horizon, 0 to 1, which widens the bright band and softens it.  ``overcast`` is how far the
    sky is covered by a low deck of cloud, 0 to 1: the wisps of ``cloud`` thin out as it rises and at 1 the whole sky above the horizon is
    the deck.  ``stars`` shows the stars from a
    sun 6 degrees under the horizon on.  ``brightness`` multiplies the whole sky, for a scene whose exposure is set by its lamps.

    A panorama of 1024 columns or more is kept in the user's cache directory under its arguments and read from there by a later run.
    """
    night = float(np.clip(night, 0.0, 1.0))
    haze = float(np.clip(haze, 0.0, 1.0))
    overcast = float(np.clip(overcast, 0.0, 1.0))
    cloud = cloud * (1.0 - overcast)
    height = width // 2
    d = sky_directions(width, height)
    elevation = np.arcsin(np.clip(d[..., 1], -1.0, 1.0))
    sun_degrees = sun_elevation - night * _NIGHT_DEPTH
    sun_height = math.radians(sun_degrees)
    sun = np.array([math.sin(sun_azimuth) * math.cos(sun_height), math.sin(sun_height), -math.cos(sun_azimuth) * math.cos(sun_height)])
    theta = np.arccos(np.clip(np.sum(d * sun, axis=-1), -1.0, 1.0))
    horizontal = np.hypot(d[..., 0], d[..., 2])
    toward = (d[..., 0] * math.sin(sun_azimuth) - d[..., 2] * math.cos(sun_azimuth)) / np.maximum(horizontal, 1e-6)
    away = np.arccos(np.clip(toward, -1.0, 1.0))
    depth = float(_smooth(0.0, 18.0, max(-sun_degrees, 0.0)))
    day = float(_smooth(-2.0, 14.0, sun_degrees))

    sky = _glow(elevation, away, depth, haze)
    if day > 0.0:
        sky = sky * (1.0 - day) + _day_sky(elevation, theta, sun_height) * day

    # cloud on a plane overhead: the further from straight up, the further the plane
    plane = 1.0 / np.maximum(d[..., 1], 0.10)
    cx, cz = d[..., 0] * plane * 1.8, d[..., 2] * plane * 1.8
    body = noise.fbm(cx, cz, seed, octaves=5)
    detail = noise.fbm(cx * 3.1 + 17.0, cz * 3.1 - 5.0, seed + 1, octaves=3)
    thickness = body * 0.8 + detail * 0.2
    edge = 1.0 - cloud * 0.9
    density = _smooth(edge - 0.03, edge + 0.14, thickness) * _smooth(0.10, 0.30, d[..., 1])
    # the cloud's thickness a step toward the sun: where it is less, the surface faces the sun and its underside is lit
    step = 0.16
    toward_x, toward_z = math.sin(sun_azimuth), -math.cos(sun_azimuth)
    ahead = noise.fbm(cx + toward_x * step, cz + toward_z * step, seed, octaves=5) * 0.8 + noise.fbm(
        (cx + toward_x * step) * 3.1 + 17.0, (cz + toward_z * step) * 3.1 - 5.0, seed + 1, octaves=3) * 0.2
    facing = np.clip(0.5 + (thickness - ahead) * 7.0, 0.0, 1.0)
    shade = np.clip(1.0 - (thickness - edge) * 2.4, 0.0, 1.0)
    above = np.clip(elevation, 0.0, None)
    lit_by = _glow(above * 0.35, away, depth, 0.0) * np.exp(-above / 1.3)[..., None]
    rim = 1.0 - _smooth(0.0, 0.5, thickness - edge)
    dark = _rgb(0.028, 0.021, 0.055) * (1.0 - 0.7 * depth) * (1.0 - day) + _rgb(0.42, 0.46, 0.55) * day
    lit = (0.08 + 0.92 * (facing ** 2 * (0.15 + 0.85 * shade) + 0.8 * rim * facing))[..., None]
    shine = np.clip(lit, 0.0, 1.0)
    cloud_colour = dark * (1.0 - shine) + lit_by * lit * (1.0 - day) * 1.9 + _rgb(1.3, 1.28, 1.25) * day * shine
    sky = sky * (1.0 - density[..., None]) + cloud_colour * density[..., None]
    if overcast > 0.0:
        deck, cover = _overcast_deck(d, elevation, away, depth, day, seed, overcast)
        sky = sky * (1.0 - cover[..., None]) + deck * cover[..., None]
        density = np.maximum(density, cover)

    if stars and sun_degrees < -6.0:
        sky = sky + _stars(width, height, elevation, sky, density, seed, float(_smooth(6.0, 14.0, -sun_degrees)))

    # below the horizon: the haze colour at that azimuth, darkening downward
    ground = _glow(np.zeros_like(elevation), away, depth, haze) * 0.035
    if day > 0.0:
        ground = ground * (1.0 - day) + _rgb(0.30, 0.34, 0.40) * day
    below = _smooth(0.0, 0.25, -elevation)[..., None]
    fall = np.exp(-np.clip(-elevation, 0.0, None) * 2.0)[..., None]
    sky = sky * (1.0 - below) + ground * fall * below
    return np.asarray(np.maximum(sky * brightness, 0.0), np.float32)


def _overcast_deck(d: np.ndarray, elevation: np.ndarray, away: np.ndarray, depth: float, day: float, seed: int,
                   overcast: float) -> tuple[np.ndarray, np.ndarray]:
    """The overcast deck for the directions ``d``: its radiance as ``(..., 3)`` and its opacity, 0 to 1.

    The deck is a layer a few hundred metres up, so a direction near the horizon meets it far off and sees it brighter and flatter.  Its
    thickness is fractal noise of a coarse scale, so that the grey lightens and darkens in broad soft patches; where it is thin the glow
    below shows through.  What lights it is the horizon's glow, strongest toward the sun's azimuth and falling off with height.
    """
    above = np.clip(elevation, 0.0, None)
    plane = 1.0 / np.maximum(d[..., 1], 0.12)
    cx, cz = d[..., 0] * plane * 0.9 + 31.0, d[..., 2] * plane * 0.9 - 7.0
    patches = noise.fbm(cx * 0.6, cz * 0.6, seed + 40, octaves=4)
    mottle = noise.fbm(cx * 2.4, cz * 2.4, seed + 41, octaves=4)
    # toward the horizon the noise coordinates stop changing with height, so the patches fade out there rather than streak
    contrast = _smooth(0.05, 0.40, d[..., 1])
    thickness = np.clip(0.5 + ((patches - 0.5) * 2.2 + (mottle - 0.5) * 0.7) * contrast, 0.0, 1.0)
    # darker and denser where thick; the glow lights the thin parts and the underside of the thick ones less
    glow = _glow(above * 0.35, away, depth, 0.0) * np.exp(-above / 0.8)[..., None]
    grey = _rgb(0.082, 0.064, 0.108) * (1.0 - 0.75 * depth)
    shade = (0.55 + 0.8 * (1.0 - thickness))[..., None]
    lit = glow * (0.35 + 0.65 * (1.0 - thickness) ** 1.4)[..., None] * 0.85
    night_deck = grey * shade + lit
    day_deck = _rgb(0.46, 0.47, 0.50) * (0.7 + 0.5 * (1.0 - thickness))[..., None]
    deck = night_deck * (1.0 - day) + day_deck * day
    # the deck closes over the sky as `overcast` rises: broken gaps in the thinnest places first, none at 1
    reach = 1.0 - 1.5 * overcast
    cover = _smooth(reach, reach + 0.5, patches) * _smooth(0.0, 0.08, elevation) * (0.9 + 0.1 * thickness)
    return np.asarray(deck), np.asarray(cover)


def _stars(width: int, height: int, elevation: np.ndarray, sky: np.ndarray, density: np.ndarray, seed: int, amount: float) -> np.ndarray:
    """The stars as an ``(height, width, 3)`` array of radiance to add: faint points, fewer and fainter toward the horizon glow, hidden by cloud."""
    rng = np.random.default_rng(seed)
    count = int(width * height * 0.0011)
    rows, columns = rng.integers(0, height, count), rng.integers(0, width, count)
    magnitude = rng.random(count) ** 5 * 0.8 + 0.02
    tint = np.array([0.95, 0.97, 1.1]) + rng.normal(0.0, 0.08, (count, 3))
    luminance = sky.mean(axis=-1)
    seen = (elevation[rows, columns] > 0.02) * (1.0 - density[rows, columns]) * np.exp(-luminance[rows, columns] * 10.0) * amount
    out = np.zeros((height, width, 3))
    weights = ((0, 0, 1.0), (1, 0, 0.12), (-1, 0, 0.12), (0, 1, 0.12), (0, -1, 0.12))
    for dy, dx, weight in weights:
        np.add.at(out, (np.clip(rows + dy, 0, height - 1), (columns + dx) % width), (magnitude * seen * weight)[:, None] * tint)
    return out


def panorama_for(time: str, width: int = 2048, **changes: Any) -> np.ndarray:
    """The sky of ``time`` (a key of :data:`TIMES`), made by :func:`dusk_panorama` with ``changes`` over its parameters."""
    if time not in TIMES:
        raise ValueError('a time of day is one of %s, not %r' % (', '.join(sorted(TIMES)), time))
    return dusk_panorama(width, **{**TIMES[time], **changes})


def irradiance(panorama: np.ndarray, normal: tuple[float, float, float]) -> np.ndarray:
    """The light a surface facing ``normal`` receives from ``panorama``, as RGB: the radiance weighted by the cosine to the normal, over the sphere, divided by pi.

    A white surface lit by an even sky of radiance L returns L.
    """
    height, width = panorama.shape[:2]
    d = sky_directions(width, height)
    weight = np.clip(d @ (np.asarray(normal, dtype=np.float64) / np.linalg.norm(normal)), 0.0, None)
    solid_angle = (2.0 * math.pi / width) * (math.pi / height) * np.cos(np.arcsin(d[..., 1]))
    return np.asarray((panorama * (weight * solid_angle)[..., None]).sum(axis=(0, 1)) / math.pi)


def view_of(panorama: np.ndarray, azimuth: float, elevation: float = 0.0, fov: float = 100.0, size: tuple[int, int] = (640, 360),
            exposure: float = 1.0) -> np.ndarray:
    """A picture of ``panorama`` as a camera sees it, ``(height, width, 3)`` uint8 with a filmic curve and the sRGB encoding.

    The camera looks at ``azimuth`` (radians from -z toward +x) and ``elevation`` (radians above the horizon) with a horizontal field of
    view of ``fov`` degrees; ``exposure`` multiplies the radiance.
    """
    width, height = size
    scale = math.tan(math.radians(fov) / 2.0)
    x = (np.arange(width) + 0.5) / width * 2.0 - 1.0
    y = 1.0 - (np.arange(height) + 0.5) / height * 2.0
    grid_x, grid_y = np.meshgrid(x * scale, y * scale * height / width)
    forward = np.array([math.sin(azimuth) * math.cos(elevation), math.sin(elevation), -math.cos(azimuth) * math.cos(elevation)])
    right = np.array([math.cos(azimuth), 0.0, math.sin(azimuth)])
    up = np.cross(right, forward)
    rays = forward + grid_x[..., None] * right + grid_y[..., None] * up
    rays = rays / np.linalg.norm(rays, axis=-1, keepdims=True)
    lon = np.arctan2(rays[..., 0], -rays[..., 2])
    lat = np.arcsin(np.clip(rays[..., 1], -1.0, 1.0))
    source_h, source_w = panorama.shape[:2]
    column = np.clip(((lon + math.pi) / (2.0 * math.pi) * source_w).astype(int), 0, source_w - 1)
    row = np.clip(((math.pi / 2.0 - lat) / math.pi * source_h).astype(int), 0, source_h - 1)
    colour = panorama[row, column].astype(np.float64) * exposure
    mapped = (colour * (2.51 * colour + 0.03)) / (colour * (2.43 * colour + 0.59) + 0.14)
    mapped = np.clip(mapped, 0.0, 1.0)
    encoded = np.where(mapped <= 0.0031308, mapped * 12.92, 1.055 * np.power(mapped, 1.0 / 2.4) - 0.055)
    return np.asarray(np.round(encoded * 255.0), dtype=np.uint8)
