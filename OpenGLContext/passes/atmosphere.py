"""Aerial perspective, with no device: the medium past the froxel grid, integrated along each view ray.

The grid of :mod:`OpenGLContext.passes.fogvolume` ends at its range.  Past it, ``shaders/slang/fog_apply.slang`` integrates the
medium of the Fog node along the ray to the surface, or to the end of the sky's reach, in closed form, and scatters the haze's
radiance toward the eye.  The medium has an extinction ``s0`` at and below a base height ``b`` that falls as ``exp(-k (h - b))``
above it, so along a ray of unit direction with vertical part ``slope`` from height ``h0`` the optical depth between two distances
is an exponential's integral, which :func:`optical_depth` evaluates.  A source of radiance ``S`` per unit of extinction scatters
``S (T(a) - T(b))`` toward the eye from the part of the ray between ``a`` and ``b``, where ``T`` is the transmittance.

The functions are NumPy over scalars or arrays.  :func:`composite` is the arithmetic of the shader's per-pixel work and the
reference the shader is tested against; :func:`apply_block` and :func:`sky_of` are what the pass writes into its block.
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.scenegraph.fog import Aerial

__all__ = [
    'BLEND_START', 'HAZE_LOD', 'HORIZON', 'NO_SKY', 'Atmosphere', 'Haze', 'SkyLight', 'blend_weight', 'composite', 'haze_direction',
    'henyey_greenstein', 'optical_depth', 'sky_of', 'sun_of', 'transmittance',
]

#: Where the grid hands over to aerial perspective, as a share of the grid's range: the haze's in-scatter is blended in from here
#: to the range.
BLEND_START = 0.5
#: The lowest the sky is sampled for the haze, as the vertical part of a unit direction: a ray that looks at the ground takes the
#: haze of the sky just above the horizon.
HORIZON = 0.03
#: The level of the prefiltered environment the haze is read from (``PREFILTER_LEVELS`` of :mod:`OpenGLContext.passes.webgpuibl` has
#: 5, from the sharp environment to a roughness of 1): a blur of about a quarter of the sky.
HAZE_LOD = 2.5


class SkyLight(NamedTuple):
    """The sky as the fog reads it: whether the frame has a prefiltered environment of its own, the scale of its radiance as drawn, and the level it is read at."""

    available: bool = False
    #: The multiple of the environment's radiance the sky is drawn at, which is the background's exposure.
    scale: float = 1.0
    lod: float = HAZE_LOD


#: A frame with no environment of its own to take the haze from.
NO_SKY = SkyLight()


class Atmosphere(NamedTuple):
    """The medium and the haze of a frame, as aerial perspective reads them."""

    #: The extinction at and below ``base``, in 1/m, already scaled by the frame's density and the Fog's distance scale.
    extinction: float
    #: How fast the extinction falls above ``base``, in 1/m.
    falloff: float
    #: The height, in metres, the extinction starts to fall at.
    base: float
    #: The haze's radiance per unit of extinction where it is the medium's own: the colour times the ambient radiance.
    ambient: tuple[float, float, float]
    #: The medium's colour, which tints what a light scatters.
    colour: tuple[float, float, float]
    aerial: Aerial


class Haze(NamedTuple):
    """The radiance scattered toward the eye per unit of extinction in one direction: the sky's, and the sun's glow."""

    sky: tuple[float, float, float]
    sun: tuple[float, float, float]


def optical_depth(extinction: float, falloff: float, base: float, height: float, slope: float, near: float, far: float) -> np.ndarray:
    """The integral of the medium's extinction along a ray from the distance ``near`` to ``far``, in metres.

    The ray starts at ``height`` and climbs ``slope`` metres for each metre along it (the vertical part of its unit direction).
    The extinction is ``extinction`` at and below ``base`` and ``extinction * exp(-falloff * (h - base))`` above it.
    """
    start_at = np.asarray(near, dtype=np.float64)
    end_at = np.maximum(np.asarray(far, dtype=np.float64), start_at)
    climb = np.asarray(slope, dtype=np.float64)
    if falloff <= 0.0:
        return np.asarray(extinction * (end_at - start_at))
    flat = np.abs(climb) < 1e-9
    with np.errstate(divide='ignore', invalid='ignore'):
        crossing = np.where(flat, np.inf, (base - height) / np.where(flat, 1.0, climb))
    rising = climb > 0.0
    # the part of the ray above the base height, [low, high], and the part at or below it
    low = np.where(flat, np.where(height > base, start_at, end_at), np.where(rising, np.maximum(start_at, crossing), start_at))
    high = np.where(flat, end_at, np.where(rising, end_at, np.minimum(end_at, crossing)))
    high = np.maximum(high, low)
    above = high - low
    below = (end_at - start_at) - above
    start = height + climb * low - base
    x = falloff * climb * above
    # (1 - exp(-x)) / x, which is 1 - x / 2 where x is too small to divide by
    small = np.abs(x) < 1e-4
    safe = np.where(small, 1.0, x)
    ratio = np.where(small, 1.0 - 0.5 * x, -np.expm1(-safe) / safe)
    return np.asarray(extinction * (below + np.exp(-falloff * np.maximum(start, 0.0)) * above * ratio))


def transmittance(extinction: float, falloff: float, base: float, height: float, slope: float, near: float, far: float) -> np.ndarray:
    """The share of light that survives the medium between the distances ``near`` and ``far`` of a ray (see :func:`optical_depth`)."""
    return np.asarray(np.exp(-optical_depth(extinction, falloff, base, height, slope, near, far)))


def henyey_greenstein(cosine: float, anisotropy: float) -> np.ndarray:
    """The Henyey-Greenstein phase function, per steradian, for the cosine of the angle between the light's travel and the way it is scattered."""
    g2 = anisotropy * anisotropy
    return (1.0 - g2) / (4.0 * math.pi * np.maximum(1.0 + g2 - 2.0 * anisotropy * np.asarray(cosine), 1e-4) ** 1.5)


def blend_weight(distance: float, start: float, end: float) -> np.ndarray:
    """0 at ``start`` and 1 at ``end``, a smooth step between."""
    t = np.clip((np.asarray(distance, dtype=np.float64) - start) / max(end - start, 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def haze_direction(direction: np.ndarray) -> np.ndarray:
    """The world direction the sky is read at for a ray of ``direction``: the ray's, raised to :data:`HORIZON` where it looks lower, as a unit vector."""
    direction = np.asarray(direction, dtype=np.float64)
    raised = np.array([direction[0], max(direction[1], HORIZON), direction[2]])
    return np.asarray(raised / np.linalg.norm(raised))


def sun_of(rows: np.ndarray, to_world: Optional[np.ndarray] = None) -> tuple[np.ndarray, np.ndarray]:
    """The unit direction toward the brightest directional light of ``rows`` (a light buffer's rows, in eye space) and its radiance.

    Both are zero where there is none.  ``to_world`` is the row-vector matrix that carries the direction out of eye space.
    """
    from OpenGLContext.passes import webgpulights  # noqa: PLC0415 kept with its use

    nothing = np.zeros(3), np.zeros(3)
    if not len(rows):
        return nothing
    directional = np.flatnonzero(rows[:, webgpulights.KIND] == 1)
    if not len(directional):
        return nothing
    strengths = webgpulights.importances(rows[directional])
    row = rows[directional[int(np.argmax(strengths))]]
    toward = -np.asarray(row[12:15], dtype=np.float64)
    length = np.linalg.norm(toward)
    if length < 1e-9:
        return nothing
    toward = toward / length
    if to_world is not None:
        toward = toward @ np.asarray(to_world, dtype=np.float64)[:3, :3]
    return toward, np.asarray(row[webgpulights.COLOUR], dtype=np.float64) * float(row[webgpulights.INTENSITY])


def sky_of(available: bool, scale: float = 1.0, lod: float = HAZE_LOD) -> SkyLight:
    """The :class:`SkyLight` of a frame whose environment is ``available``, drawn at ``scale`` and read at level ``lod`` (held to 0 and up)."""
    return SkyLight(bool(available), max(float(scale), 0.0), max(float(lod), 0.0))


def composite(scene: np.ndarray, grid_light: np.ndarray, grid_transmittance: float, grid_transmittance_at_start: float, *,
              atmosphere: Atmosphere, haze: Haze, height: float, slope: float, distance: float, grid_range: float,
              exposure: float = 1.0) -> np.ndarray:
    """The colour of a pixel, ``scene`` as the grid leaves it and aerial perspective applied: what ``fog_apply.slang`` returns.

    ``grid_light`` and ``grid_transmittance`` are the grid's integral along the ray to the distance of the surface or the range of
    the grid, whichever is nearer, and ``grid_transmittance_at_start`` the grid's transmittance at :data:`BLEND_START` of the range.
    ``distance`` is how far the surface is along the ray in metres (the end of the sky's reach for a pixel that shows the sky),
    ``grid_range`` the grid's range along the ray, ``height`` the eye's and ``slope`` the ray's vertical part.  The haze is scaled by
    ``exposure`` here as the grid's light is by its integration.
    """
    aerial = atmosphere.aerial
    ambient = np.asarray(atmosphere.ambient, dtype=np.float64)
    colour = np.asarray(atmosphere.colour, dtype=np.float64)
    source = ambient + aerial.strength * (np.asarray(haze.sky, dtype=np.float64) - ambient) if aerial.from_sky else ambient
    start = BLEND_START * grid_range
    weight = blend_weight(distance, start, grid_range)
    light = np.asarray(grid_light, dtype=np.float64) + exposure * weight * (source - ambient) * max(grid_transmittance_at_start - grid_transmittance, 0.0)
    kept = 1.0
    if distance > grid_range:
        kept = float(transmittance(atmosphere.extinction * aerial.distance_scale, atmosphere.falloff, atmosphere.base, height, slope,
                                   grid_range, distance))
        glow = aerial.sun_glow * colour * np.asarray(haze.sun, dtype=np.float64)
        light = light + exposure * grid_transmittance * (source + glow) * (1.0 - kept)
    return np.asarray(scene, dtype=np.float64) * grid_transmittance * kept + light


#: The bytes of the aerial part of the apply pass's block: the eye-to-world matrix and six vectors.
BLOCK_BYTES = 64 + 6 * 16


def apply_block(atmosphere: Atmosphere, sky: SkyLight, sun: tuple[np.ndarray, np.ndarray], eye_to_world: np.ndarray) -> bytes:
    """The aerial perspective words of the apply pass's block: ``eye_to_world`` (row-vector) and six vectors.

    The vectors are the medium (extinction beyond the grid, falloff, base height, the strength), the medium's colour and whether the sky is
    read, the haze of the medium's own ambient radiance and the sky's scale, the sun's direction in eye space and its glow's anisotropy,
    the sun's radiance times its glow and the level the sky is read at, and the eye's position in the world.
    """
    aerial = atmosphere.aerial
    toward, radiance = sun
    eye = np.asarray(eye_to_world, dtype=np.float64)
    rows = np.array([
        (atmosphere.extinction * aerial.distance_scale, atmosphere.falloff, atmosphere.base, aerial.strength),
        (*atmosphere.colour, 1.0 if aerial.from_sky and sky.available else 0.0),
        (*atmosphere.ambient, sky.scale),
        (*toward, aerial.sun_anisotropy),
        (*(radiance * aerial.sun_glow), sky.lod),
        (*eye[3, :3], 0.0),
    ], dtype=np.float32)
    block = webgpuscene.matrix_bytes(eye) + rows.tobytes()
    assert len(block) == BLOCK_BYTES
    return block
