"""Aerial perspective, with no device: the medium past the froxel grid, integrated along each view ray.

The grid of :mod:`OpenGLContext.passes.fogvolume` ends at its range.  Past it, ``shaders/slang/fog_apply.slang``
integrates the medium of the Fog node along the ray to the surface, or to the end of the sky's reach, in closed form,
and scatters the haze's radiance toward the eye.  The medium has an extinction ``s0`` at and below a base height ``b``
that falls as ``exp(-k (h - b))`` above it, so along a ray of unit direction with vertical part ``slope`` from height
``h0`` the optical depth between two distances is an exponential's integral, which :func:`optical_depth` evaluates.  A
source of radiance ``S`` per unit of extinction scatters ``S (T(a) - T(b))`` toward the eye from the part of the ray
between ``a`` and ``b``, where ``T`` is the transmittance.

The functions are NumPy over scalars or arrays.  :func:`composite` is the arithmetic of the shader's per-pixel work and
the reference the shader is tested against; :func:`apply_block` and :func:`sky_of` are what the pass writes into its
block.
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional, cast

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.scenegraph.fog import Aerial

__all__ = [
    'BLEND_START', 'HALO_MIN_DISTANCE', 'HALO_SAMPLES', 'HAZE_LOD', 'HORIZON', 'NO_SKY', 'Atmosphere', 'Haze',
    'SkyLight', 'blend_weight',
    'composite', 'cone_interval', 'haze_direction', 'henyey_greenstein', 'light_attenuation', 'light_scatter',
    'optical_depth', 'reach_interval',
    'sky_of', 'sun_of', 'transmittance',
]

#: Where the grid hands over to aerial perspective, as a share of the grid's range: the haze's in-scatter is blended in
#: from here to the range.
BLEND_START = 0.5
#: The lowest the sky is sampled for the haze, as the vertical part of a unit direction: a ray that looks at the ground
#: takes the haze of the sky just above the horizon.
HORIZON = 0.03
#: The level of the prefiltered environment the haze is read from (``PREFILTER_LEVELS`` of
#: :mod:`OpenGLContext.passes.device.environmentprobe` has 5, from the sharp environment to a roughness of 1): a blur of
#: about a quarter of the sky.
HAZE_LOD = 2.5


#: The samples of the integral of a light's scattering along a view ray.
HALO_SAMPLES = 8
#: The closest a sample may come to a point light, in metres: the light has a source of this size.
HALO_MIN_DISTANCE = 0.3


class SkyLight(NamedTuple):
    """The sky as the fog reads it: whether the frame has a prefiltered environment of its own, the scale of its
    radiance as drawn, and the level it is read at.
    """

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


def optical_depth(extinction: float, falloff: float, base: float, height: float, slope: float, near: float,
                  far: float) -> np.ndarray:
    """The integral of the medium's extinction along a ray from the distance ``near`` to ``far``, in metres.

    The ray starts at ``height`` and climbs ``slope`` metres for each metre along it (the vertical part of its unit
    direction). The extinction is ``extinction`` at and below ``base`` and ``extinction * exp(-falloff * (h - base))``
    above it.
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
    low = np.where(flat, np.where(height > base, start_at, end_at),
                   np.where(rising, np.maximum(start_at, crossing), start_at))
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


def transmittance(extinction: float, falloff: float, base: float, height: float, slope: float, near: float,
                  far: float) -> np.ndarray:
    """The share of light that survives the medium between the distances ``near`` and ``far`` of a ray (see
    :func:`optical_depth`).
    """
    return np.asarray(np.exp(-optical_depth(extinction, falloff, base, height, slope, near, far)))


def henyey_greenstein(cosine: float, anisotropy: float) -> np.ndarray:
    """The Henyey-Greenstein phase function, per steradian, for the cosine of the angle between the light's travel and
    the way it is scattered.
    """
    g2 = anisotropy * anisotropy
    return cast('np.ndarray', (1.0 - g2) / (4.0 * math.pi * np.maximum(1.0 + g2 - 2.0 * anisotropy * np.asarray(cosine),
                                                                       1e-4) ** 1.5))


def blend_weight(distance: float, start: float, end: float) -> np.ndarray:
    """0 at ``start`` and 1 at ``end``, a smooth step between."""
    t = np.clip((np.asarray(distance, dtype=np.float64) - start) / max(end - start, 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def haze_direction(direction: np.ndarray) -> np.ndarray:
    """The world direction the sky is read at for a ray of ``direction``: the ray's, raised to :data:`HORIZON` where it
    looks lower, as a unit vector.
    """
    direction = np.asarray(direction, dtype=np.float64)
    raised = np.array([direction[0], max(direction[1], HORIZON), direction[2]])
    return np.asarray(raised / np.linalg.norm(raised))


def sun_of(rows: np.ndarray, to_world: Optional[np.ndarray] = None) -> tuple[np.ndarray, np.ndarray]:
    """The unit direction toward the brightest directional light of ``rows`` (a light buffer's rows, in eye space) and
    its radiance.

    Both are zero where there is none.  ``to_world`` is the row-vector matrix that carries the direction out of eye
    space.
    """
    from OpenGLContext.passes.device import lighttiles  # noqa: PLC0415 kept with its use

    nothing = np.zeros(3), np.zeros(3)
    if not len(rows):
        return nothing
    directional = np.flatnonzero(rows[:, lighttiles.KIND] == 1)
    if not len(directional):
        return nothing
    strengths = lighttiles.importances(rows[directional])
    row = rows[directional[int(np.argmax(strengths))]]
    toward = -np.asarray(row[12:15], dtype=np.float64)
    length = np.linalg.norm(toward)
    if length < 1e-9:
        return nothing
    toward = toward / length
    if to_world is not None:
        toward = toward @ np.asarray(to_world, dtype=np.float64)[:3, :3]
    return toward, np.asarray(row[lighttiles.COLOUR], dtype=np.float64) * float(row[lighttiles.INTENSITY])


def sky_of(available: bool, scale: float = 1.0, lod: float = HAZE_LOD) -> SkyLight:
    """The :class:`SkyLight` of a frame whose environment is ``available``, drawn at ``scale`` and read at level ``lod``
    (held to 0 and up).
    """
    return SkyLight(bool(available), max(float(scale), 0.0), max(float(lod), 0.0))


def composite(scene: np.ndarray, grid_light: np.ndarray, grid_transmittance: float, grid_transmittance_at_start: float,
              *,
              atmosphere: Atmosphere, haze: Haze, height: float, slope: float, distance: float, grid_range: float,
              exposure: float = 1.0) -> np.ndarray:
    """The colour of a pixel, ``scene`` as the grid leaves it and aerial perspective applied: what ``fog_apply.slang``
    returns.

    ``grid_light`` and ``grid_transmittance`` are the grid's integral along the ray to the distance of the surface or
    the range of the grid, whichever is nearer, and ``grid_transmittance_at_start`` the grid's transmittance at
    :data:`BLEND_START` of the range. ``distance`` is how far the surface is along the ray in metres (the end of the
    sky's reach for a pixel that shows the sky), ``grid_range`` the grid's range along the ray, ``height`` the eye's and
    ``slope`` the ray's vertical part.  The haze is scaled by ``exposure`` here as the grid's light is by its
    integration.
    """
    aerial = atmosphere.aerial
    ambient = np.asarray(atmosphere.ambient, dtype=np.float64)
    colour = np.asarray(atmosphere.colour, dtype=np.float64)
    source = (
        ambient + aerial.strength * (np.asarray(haze.sky, dtype=np.float64) - ambient) if aerial.from_sky else ambient
    )
    start = BLEND_START * grid_range
    weight = blend_weight(distance, start, grid_range)
    light = np.asarray(grid_light, dtype=np.float64) + exposure * weight * (source - ambient) * max(
        grid_transmittance_at_start - grid_transmittance, 0.0
    )
    kept = 1.0
    if distance > grid_range:
        kept = float(transmittance(atmosphere.extinction * aerial.distance_scale, atmosphere.falloff, atmosphere.base,
                                   height, slope,
                                   grid_range, distance))
        glow = aerial.sun_glow * colour * np.asarray(haze.sun, dtype=np.float64)
        light = light + exposure * grid_transmittance * (source + glow) * (1.0 - kept)
    return cast('np.ndarray', np.asarray(scene, dtype=np.float64) * grid_transmittance * kept + light)


#: The bytes of the aerial part of the apply pass's block: the eye-to-world matrix and six vectors.
BLOCK_BYTES = 64 + 6 * 16


def apply_block(atmosphere: Atmosphere, sky: SkyLight, sun: tuple[np.ndarray, np.ndarray],
                eye_to_world: np.ndarray) -> bytes:
    """The aerial perspective words of the apply pass's block: ``eye_to_world`` (row-vector) and six vectors.

    The vectors are the medium (extinction beyond the grid, falloff, base height, the strength), the medium's colour and
    whether the sky is read, the haze of the medium's own ambient radiance and the sky's scale, the sun's direction in
    eye space and its glow's anisotropy, the sun's radiance times its glow and the level the sky is read at, and the
    eye's position in the world.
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
    block = framescene.matrix_bytes(eye) + rows.tobytes()
    assert len(block) == BLOCK_BYTES
    return block


def light_attenuation(row: np.ndarray, point: np.ndarray) -> tuple[float, np.ndarray]:
    """The share of the light in ``row`` (a light buffer row, in eye space) that arrives at ``point`` for its distance
    and cone, and the unit vector toward it.

    This is ``light_attenuation`` of ``_frame.slang`` for a point or spot light.
    """
    position = np.asarray(row[8:11], dtype=np.float64)
    to_light = position - point
    distance = float(np.linalg.norm(to_light))
    toward = to_light / max(distance, 1e-4)
    constant, linear, quadratic = (float(v) for v in row[16:19])
    attenuation = 1.0 / max(constant + linear * distance + quadratic * distance * distance, max(float(row[3]), 1e-4))
    if row[19] > 0.0:
        attenuation *= min(max(1.0 - (distance / float(row[19])) ** 4, 0.0), 1.0)
    if row[2] > 0.0 and distance > row[2]:
        attenuation = 0.0
    if int(row[0] + 0.5) == 3:
        axis = np.asarray(row[12:15], dtype=np.float64)
        axis = axis / np.linalg.norm(axis)
        cosine = float(np.dot(-toward, axis))
        cutoff, beam = math.cos(float(row[21])), math.cos(float(row[20]))
        t = min(max((cosine - cutoff) / max(beam - cutoff, 1e-4), 0.0), 1.0)
        attenuation *= t * t
    return attenuation, toward


def cone_interval(row: np.ndarray, direction: np.ndarray, end: float) -> tuple[float, float]:
    """The part of the ray from the eye along ``direction`` (eye space, unit) to the distance ``end`` that can lie in
    the cone of the spot light ``row``, as ``(near, far)``.

    The hull of the pieces of the ray inside the cone of the light's cut-off angle; ``near`` is ``far`` where the ray
    misses it.  A point light has the whole ray.
    """
    if int(row[0] + 0.5) != 3:
        return 0.0, end
    apex = np.asarray(row[8:11], dtype=np.float64)
    axis = np.asarray(row[12:15], dtype=np.float64)
    axis = axis / np.linalg.norm(axis)
    c2 = math.cos(float(row[21])) ** 2
    q, r = float(np.dot(direction, axis)), float(np.dot(apex, axis))
    along = float(np.dot(direction, apex))
    a = q * q - c2
    b = -2.0 * q * r + 2.0 * c2 * along
    c = r * r - c2 * float(np.dot(apex, apex))
    inside = []
    if abs(a) < 1e-9:
        if abs(b) > 1e-12:
            root = -c / b
            inside = [(root, math.inf)] if b > 0.0 else [(-math.inf, root)]
        elif c >= 0.0:
            inside = [(-math.inf, math.inf)]
    else:
        discriminant = b * b - 4.0 * a * c
        if discriminant < 0.0:
            inside = [(-math.inf, math.inf)] if a > 0.0 else []
        else:
            root = math.sqrt(discriminant)
            low, high = sorted(((-b - root) / (2.0 * a), (-b + root) / (2.0 * a)))
            inside = [(-math.inf, low), (high, math.inf)] if a > 0.0 else [(low, high)]
    # in front of the light: t q - r >= 0
    if abs(q) < 1e-9:
        front = (-math.inf, math.inf) if -r >= 0.0 else None
    else:
        front = (r / q, math.inf) if q > 0.0 else (-math.inf, r / q)
    near, far = math.inf, -math.inf
    if front is not None:
        for low, high in inside:
            low, high = max(low, front[0], 0.0), min(high, front[1], end)
            if low < high:
                near, far = min(near, low), max(far, high)
    return (near, far) if near < far else (0.0, 0.0)


def reach_interval(row: np.ndarray, direction: np.ndarray, end: float) -> tuple[float, float]:
    """The part of the ray from the eye along ``direction`` (eye space, unit) to the distance ``end`` that lies within
    the reach of the light ``row``, as ``(near, far)``.

    A light reaches as far as the smaller of its radius and its range that is above 0, past which
    :func:`light_attenuation` is 0; ``near`` is ``far`` where the ray passes outside that sphere.  A light with neither
    has the whole ray.
    """
    limits = [float(value) for value in (row[2], row[19]) if value > 0.0]
    if not limits:
        return 0.0, end
    reach = min(limits)
    position = np.asarray(row[8:11], dtype=np.float64)
    along = float(np.dot(position, direction))
    half_squared = reach * reach - (float(np.dot(position, position)) - along * along)
    if half_squared <= 0.0:
        return 0.0, 0.0
    half = math.sqrt(half_squared)
    near, far = max(along - half, 0.0), min(along + half, end)
    return (near, far) if near < far else (0.0, 0.0)


def light_scatter(row: np.ndarray, *, direction: np.ndarray, end: float, atmosphere: Atmosphere, anisotropy: float,
                  eye_to_world: np.ndarray,
                  samples: int = HALO_SAMPLES) -> np.ndarray:
    """The radiance the point or spot light ``row`` scatters toward the eye along a view ray, as RGB before the
    exposure: what ``fog_apply.slang`` adds for each halo light.

    ``direction`` is the ray's unit vector in eye space and ``end`` how far it goes in metres.  The integral of the
    medium's extinction, the light's radiance at the point, the phase function and the transmittance back to the eye is
    taken at ``samples`` points spread by equal steps of the angle the light sees along the ray, which is where the
    integrand is smoothest.  ``atmosphere.extinction`` is used as it is, with no distance scale.  The samples are spread
    over the part of the ray in the light's cone (:func:`cone_interval`) and within its reach (:func:`reach_interval`),
    outside which it gives no light.
    """
    near, far = cone_interval(row, direction, end)
    if far > near:
        low, high = reach_interval(row, direction, end)
        near, far = max(near, low), min(far, high)
    if far <= near:
        return np.zeros(3)
    position = np.asarray(row[8:11], dtype=np.float64)
    along = float(np.dot(position, direction))
    closest = max(math.sqrt(max(float(np.dot(position, position)) - along * along, 0.0)), HALO_MIN_DISTANCE)
    angle_near, angle_far = math.atan((near - along) / closest), math.atan((far - along) / closest)
    world = np.asarray(eye_to_world, dtype=np.float64)
    height = float(world[3, 1])
    slope = float(direction @ world[:3, :3][:, 1])
    total = np.zeros(3)
    for k in range(samples):
        angle = angle_near + (k + 0.5) / samples * (angle_far - angle_near)
        t = along + closest * math.tan(angle)
        weight = (closest * closest + (t - along) ** 2) / closest * (angle_far - angle_near) / samples
        point = direction * t
        attenuation, toward = light_attenuation(row, point)
        if attenuation <= 0.0:
            continue
        sample_height = height + slope * t
        extinction = atmosphere.extinction * math.exp(-atmosphere.falloff * max(sample_height - atmosphere.base, 0.0))
        kept = float(transmittance(atmosphere.extinction, atmosphere.falloff, atmosphere.base, height, slope, 0.0, t))
        radiance = np.asarray(row[4:7], dtype=np.float64) * float(row[1]) * attenuation
        total += (
            weight
            * extinction
            * kept
            * radiance
            * float(henyey_greenstein(float(np.dot(toward, direction)), anisotropy))
        )
    return total * np.asarray(atmosphere.colour, dtype=np.float64)
