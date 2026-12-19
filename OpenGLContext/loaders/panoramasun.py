"""The sun of an equirectangular panorama, as a directional light and the sky without it.

A sky photographed with its sun holds a large share of its light in a few texels: the sunflowers panorama of the glTF research
scenes holds half its light within a degree of the sun. Drawn as part of an image-based light, that sun casts no shadow, and a
traced ray finds it so seldom that its light arrives as scattered bright samples. :func:`split_sun` finds a compact source of that
kind and answers it as a :class:`Sun` (its direction, its illuminance and its colour) and the panorama with the sun's texels
filled with the sky around them. The sun lights a scene as a directional light, with a shadow, and the sky lights it as the
image-based light; together they give a surface the light the panorama gave it.

A source is a sun where:

* its brightest texel is :data:`SUN_RATIO` times the panorama's median luminance or more;
* the texels that bright within :data:`CAP` of it hold at least :data:`COMPACT` of the light of those within three times that
  angle, so a strip of studio lights or a bright horizon is not one;
* the light it gives a plane facing it, above the sky's, is at least :data:`LEAST_SHARE` of the light the whole panorama gives
  that plane.

Directions follow the image-based light's reading of a panorama: texture coordinate ``u = atan2(z, x) / 2 pi + 1/2`` and
``v = acos(y) / pi``, row 0 straight up. No GL.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

__all__ = ['CAP', 'COMPACT', 'LEAST_SHARE', 'SUN_RATIO', 'Sun', 'SunSplit', 'directions', 'solid_angles', 'split_sun']

#: How many times the panorama's median luminance a texel is to be part of a sun.
SUN_RATIO = 100.0
#: The angle about a sun's centre, in radians, its texels are found within.
CAP = math.radians(3.0)
#: The share of the bright light within three times :data:`CAP` that has to lie within :data:`CAP` for the source to be compact.
COMPACT = 0.9
#: The share of the light a plane facing the source receives from the panorama that the source has to give for it to be a sun.
LEAST_SHARE = 0.1

_LUMINANCE = np.array([0.2126, 0.7152, 0.0722])


@dataclass(frozen=True)
class Sun:
    """A panorama's sun: where it is, how much light it gives and of what colour."""

    #: The unit vector toward the sun, in the panorama's frame (y up).
    direction: np.ndarray
    #: The brightest channel of the illuminance the sun gives a plane facing it, in the panorama's units of radiance times steradians.
    illuminance: float
    #: The illuminance's colour, its brightest channel 1.
    colour: tuple[float, float, float]
    #: The radius, in radians, of the disc the sun's texels cover.
    angular_radius: float


@dataclass(frozen=True)
class SunSplit:
    """A panorama as its sun and the sky without it."""

    sun: Sun
    #: The panorama, ``(H, W, 3)`` float32, with the sun's texels the colour of the sky about them.
    sky: np.ndarray


def directions(height: int, width: int) -> np.ndarray:
    """The ``(height, width, 3)`` unit direction of each texel's centre, as the image-based light reads the panorama."""
    longitude = ((np.arange(width) + 0.5) / width - 0.5) * 2.0 * math.pi
    polar = (np.arange(height) + 0.5) / height * math.pi
    sin_polar = np.sin(polar)[:, None]
    return np.stack([np.cos(longitude)[None, :] * sin_polar,
                     np.broadcast_to(np.cos(polar)[:, None], (height, width)),
                     np.sin(longitude)[None, :] * sin_polar], axis=-1)


def solid_angles(height: int, width: int) -> np.ndarray:
    """The ``(height, width)`` solid angle each texel covers, in steradians; they sum to 4 pi."""
    edges = np.arange(height + 1) / height * math.pi
    rows = (2.0 * math.pi / width) * (np.cos(edges[:-1]) - np.cos(edges[1:]))
    return np.broadcast_to(rows[:, None], (height, width))


def split_sun(pixels: np.ndarray, sun_ratio: float = SUN_RATIO, cap: float = CAP, compact: float = COMPACT,
              least_share: float = LEAST_SHARE) -> Optional[SunSplit]:
    """The panorama's sun and the sky without it, or None where it has no sun.

    ``pixels`` is an ``(H, W, 3)`` linear equirectangular panorama with finite values; it is not changed.
    """
    pixels = np.asarray(pixels)
    if pixels.ndim != 3 or pixels.shape[2] < 3:
        raise ValueError('a panorama is (H, W, 3), not %s' % (pixels.shape,))
    radiance = pixels[..., :3].astype(np.float64)
    height, width = radiance.shape[:2]
    luminance = radiance @ _LUMINANCE
    peak = np.unravel_index(int(np.argmax(luminance)), luminance.shape)
    brightest = float(luminance[peak])
    if brightest <= 0.0:
        return None
    threshold = sun_ratio * float(np.median(luminance))
    if brightest < threshold:
        return None
    toward = directions(height, width)
    areas = solid_angles(height, width)
    bright = luminance > threshold
    power = np.where(bright, luminance * areas, 0.0)

    # The cap is centred on the bright light near the peak rather than on the peak texel, which may be at the disc's edge.
    centre = toward[peak]
    for _ in range(2):
        near = toward @ centre >= math.cos(cap)
        centre = _normalised(np.einsum('hw,hwc->c', power * near, toward), centre)
    cosine = toward @ centre
    within = bright & (cosine >= math.cos(cap))
    around = bright & (cosine >= math.cos(3.0 * cap))
    if power[within].sum() < compact * power[around].sum():
        return None

    ring = (cosine < math.cos(cap)) & (cosine >= math.cos(2.0 * cap)) & ~bright
    fill = radiance[ring].mean(axis=0) if ring.any() else np.zeros(3)
    excess = np.clip(radiance[within] - fill, 0.0, None)
    illuminance = np.einsum('n,nc->c', areas[within], excess)
    facing = np.clip(toward @ centre, 0.0, None) * areas
    whole = np.einsum('hw,hwc->c', facing, radiance) @ _LUMINANCE
    if illuminance @ _LUMINANCE < least_share * whole:
        return None

    direction = _normalised(np.einsum('n,nc->c', areas[within] * (excess @ _LUMINANCE), toward[within]), centre)
    strongest = float(illuminance.max())
    sky = np.array(pixels[..., :3], dtype=np.float32)
    sky[within] = fill
    sun = Sun(direction=direction, illuminance=strongest,
              colour=(float(illuminance[0] / strongest), float(illuminance[1] / strongest), float(illuminance[2] / strongest)),
              angular_radius=math.sqrt(float(areas[within].sum()) / math.pi))
    return SunSplit(sun=sun, sky=sky)


def _normalised(vector: np.ndarray, otherwise: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    return vector / length if length > 0.0 else otherwise
