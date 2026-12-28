"""The arithmetic of volumetric fog, with no device: the froxel grid, the lights it is lit by and the blocks its shaders
read.

Volumetric fog (``fog.enabled`` on the context's definition) is a camera-aligned grid of cells over the frustum.  A cell
is a column of the view (``columns`` by ``rows`` of them) and a slice of its depth, the slices spaced exponentially from
:data:`NEAR` to the grid's ``range``.  ``shaders/slang/fog_inject.slang`` gives each cell the light the medium scatters
toward the eye and the medium's extinction, ``fog_integrate.slang`` accumulates both along each column, and
``fog_apply.slang`` takes the accumulated light and transmittance at each pixel's depth and composites them over the lit
image.  The passes are :mod:`OpenGLContext.passes.device.fogpasses`'s; this module holds what they are made from.

See ``docs/vulkan.rst#vulkan-volumetric-fog``.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import atmosphere
from OpenGLContext.passes.device import lighttiles, framescene
from OpenGLContext.passes.atmosphere import NO_SKY, SkyLight
from OpenGLContext.scenegraph.fog import VolumetricMedium

__all__ = [
    'APPLY_BYTES', 'DEFAULT_COLUMNS', 'DEFAULT_RANGE', 'DEFAULT_ROWS', 'DEFAULT_SLICES', 'HISTORY_WEIGHT',
    'MAX_FOG_LIGHTS', 'MOST_CELLS', 'NEAR', 'PARAMS_BYTES',
    'NO_ORIGIN', 'SKY_REACH', 'TRACED_LIGHTS', 'FogGrid', 'FogLights', 'FogPlan', 'HALO_LIGHTS', 'apply_block',
    'atmosphere_of', 'fog_lights', 'grid_of', 'halo_split',
    'jitter', 'params_block', 'traced_mask',
]

#: The grid's default size in cells across, up and in depth: 160 by 88 by 64, a 16:9 view with a cell every 12 pixels at
#: 1080p.
DEFAULT_COLUMNS, DEFAULT_ROWS, DEFAULT_SLICES = 160, 88, 64
#: The most cells a grid has across, up and in depth: 7.4 million cells, which at 16 bytes each is under the 128 MB a
#: storage buffer may hold on any Vulkan device.
MOST_CELLS = (320, 180, 128)
#: How far, in metres, the default grid reaches from the eye.
DEFAULT_RANGE = 160.0
#: Where the first slice starts, in metres of depth along the view axis.  Fog nearer than this is not drawn.
NEAR = 0.5
#: What the medium beyond the grid reaches, as a multiple of the grid's range, for a pixel that shows the sky.
SKY_REACH = 8.0
#: The share a frame's cells weigh against the history they are blended into.
HISTORY_WEIGHT = 0.1
#: The lights a cell is lit by, at most.
MAX_FOG_LIGHTS = 16
#: The lights whose visibility a cell traces, at most: the first that cast.
TRACED_LIGHTS = 4
#: The bytes of ``FogParams`` in ``shaders/slang/_fog_grid.slang``: three matrices, seven vectors, a vector of integers,
#: the index of each light in the frame's light buffer and the lights.
PARAMS_BYTES = 3 * 64 + 7 * 16 + 16 + MAX_FOG_LIGHTS * 4 + MAX_FOG_LIGHTS * 96
#: The origin of a light that is not a row of the frame's lamps, such as an emissive shape's: it has no shadow map.
NO_ORIGIN = 0xFFFFFFFF
#: The point and spot lights whose scattering the apply pass integrates along each view ray, at most.
HALO_LIGHTS = 8
#: The bytes of the apply pass's block: two matrices and three vectors, the aerial perspective's
#: (:data:`~OpenGLContext.passes.atmosphere.BLOCK_BYTES`), and the halo lights: a vector and a row of the light buffer
#: each.
APPLY_BYTES = 2 * 64 + 3 * 16 + atmosphere.BLOCK_BYTES + 16 + HALO_LIGHTS * 96
_LIGHT_BYTES = 96
#: The column of a light's row that is 1 for a light whose shadow is sampled.
_SAMPLED = 22


@dataclass(frozen=True)
class FogGrid:
    """The shape of the froxel grid: ``columns`` by ``rows`` cells across the view and ``slices`` in depth, out to
    ``range`` metres.
    """

    columns: int = DEFAULT_COLUMNS
    rows: int = DEFAULT_ROWS
    slices: int = DEFAULT_SLICES
    range: float = DEFAULT_RANGE

    def __post_init__(self) -> None:
        if min(self.columns, self.rows, self.slices) < 1:
            raise ValueError(
                'a fog grid has at least one cell each way, not %dx%dx%d' % (self.columns, self.rows, self.slices)
            )
        if self.range <= NEAR:
            raise ValueError('a fog grid reaches past %.1f m, not %s' % (NEAR, self.range))

    @property
    def cells(self) -> int:
        """How many cells the grid has."""
        return self.columns * self.rows * self.slices

    @property
    def log_ratio(self) -> float:
        """The natural log of the grid's range over its near depth, which spaces the slices."""
        return math.log(self.range / NEAR)

    def depth_of(self, slice_position: float) -> float:
        """The depth along the view axis, in metres, at ``slice_position`` slices from the eye: 0 is :data:`NEAR` and
        ``slices`` is the range.
        """
        return NEAR * math.exp(self.log_ratio * slice_position / self.slices)

    def slice_of(self, depth: float) -> float:
        """The inverse of :meth:`depth_of`, 0 for a depth nearer than :data:`NEAR`."""
        return max(0.0, self.slices * math.log(max(depth, NEAR) / NEAR) / self.log_ratio)


def grid_of(source: Any) -> FogGrid:
    """The grid ``source``'s definition asks for: ``fog.grid`` (columns, rows, slices, each held to :data:`MOST_CELLS`)
    and ``fog.range``.
    """
    sizes = renderoptions.option_sequence(source, 'fog.grid')
    given = (tuple(sizes) + (DEFAULT_COLUMNS, DEFAULT_ROWS, DEFAULT_SLICES)[len(sizes):])[:3]
    columns, rows, slices = (min(max(1, int(each)), most) for each, most in zip(given, MOST_CELLS))
    return FogGrid(columns, rows, slices, max(NEAR * 2.0, renderoptions.option_number(source, 'fog.range')))


class FogLights(NamedTuple):
    """The lights a medium is lit by: their rows of the light buffer, where each is in the frame's lamps and a bit for
    each that traces.
    """

    #: An ``(n, ROW_FLOATS)`` array, at most :data:`MAX_FOG_LIGHTS` rows, in the order the frame's lights are in.
    rows: np.ndarray
    #: Each light's index among the frame's lamps, which the shadow maps are named by, or :data:`NO_ORIGIN` for a light
    #: that is no lamp.
    origins: tuple[int, ...]
    #: A bit for each of the rows whose visibility is a traced ray, at most :data:`TRACED_LIGHTS` of them.
    traced: int
    #: The rows of the lights the apply pass integrates along the view rays instead (:func:`halo_split`), at most
    #: :data:`HALO_LIGHTS`.
    halos: np.ndarray = np.zeros((0, lighttiles.ROW_FLOATS), dtype=np.float32)


def fog_lights(rows: np.ndarray, headlight: bool, casting: int = 0, more: Optional[np.ndarray] = None) -> FogLights:
    """The lights a medium is lit by: the :data:`MAX_FOG_LIGHTS` that matter most to the eye
    (:func:`~OpenGLContext.passes.device.lighttiles.nearest_indices`), except a headlight, which lights what is seen and
    not the air between.

    ``rows`` are the frame's lamps in the light buffer's layout (``headlight`` saying whether the last is the headlight)
    and ``more`` the rows of the lights that follow them there, such as the emissive shapes'.  ``casting`` has a bit for
    each lamp with a ray of its own; a light traces its visibility where it has one or where it is a sampled light, and
    the first :data:`TRACED_LIGHTS` of them do.
    """
    lamps = rows[:-1] if headlight and len(rows) else rows
    pool = lamps if more is None or not len(more) else np.concatenate([lamps, more])
    chosen = lighttiles.nearest_indices(pool, MAX_FOG_LIGHTS)
    origins = tuple(at if at < len(lamps) else NO_ORIGIN for at in chosen)
    casts = 0
    for place, (at, origin) in enumerate(zip(chosen, origins)):
        sampled = bool(pool[at, _SAMPLED] > 0.5)
        if sampled or (origin < 32 and casting >> origin & 1):
            casts |= 1 << place
    return FogLights(np.ascontiguousarray(pool[chosen], dtype=np.float32), origins, traced_mask(casts))


def halo_split(lights: FogLights, casting: int, rays: bool, limit: int = HALO_LIGHTS) -> FogLights:
    """``lights`` with the point and spot lights that nothing shadows moved from the grid to the halos, at most
    ``limit`` of them (``fog.haloLights``) and never more than :data:`HALO_LIGHTS`.

    The apply pass integrates a halo light's scattering along each view ray, so that the glow about a lamp and the cone
    of a spot light are as sharp as the pixels and have no noise, which a grid cell is too coarse for.  A light whose
    visibility is read, a traced ray where the frame traces its shadows (``rays``) or the shadow map of a lamp that
    casts (``casting``, a bit for each lamp) where it does not, stays in the grid, as does a directional light.  The
    halos are unshadowed.
    """
    limit = min(limit, HALO_LIGHTS)
    keep: list[int] = []
    halos: list[int] = []
    for place, row in enumerate(lights.rows):
        origin = lights.origins[place]
        if rays:
            shadowed = bool(lights.traced >> place & 1)
        else:
            shadowed = bool(row[_SAMPLED] > 0.5) or (origin < 32 and bool(casting >> origin & 1))
        if int(row[lighttiles.KIND] + 0.5) in (2, 3) and not shadowed and len(halos) < limit:
            halos.append(place)
        else:
            keep.append(place)
    if not halos:
        return lights
    traced = 0
    for new, place in enumerate(keep):
        traced |= (lights.traced >> place & 1) << new
    return FogLights(np.ascontiguousarray(lights.rows[keep]), tuple(lights.origins[place] for place in keep), traced,
                     np.ascontiguousarray(lights.rows[halos]))


def traced_mask(casting: int, limit: int = TRACED_LIGHTS) -> int:
    """``casting`` (a bit for each light that casts) with all but the first ``limit`` of its bits cleared."""
    kept = 0
    for index in range(casting.bit_length()):
        if casting >> index & 1:
            if limit <= 0:
                break
            kept |= 1 << index
            limit -= 1
    return kept


def jitter(frame: int) -> tuple[float, float, float]:
    """Where in its cell a frame samples: the Halton sequence of bases 2, 3 and 5, repeating every 16 frames."""
    def halton(index: int, base: int) -> float:
        result, fraction = 0.0, 1.0
        while index > 0:
            fraction /= base
            result += fraction * (index % base)
            index //= base
        return result

    number = frame % 16 + 1
    return (halton(number, 2), halton(number, 3), halton(number, 5))


class FogPlan(NamedTuple):
    """What a frame's fog is made from: the medium, its grid, the lights and the camera."""

    medium: VolumetricMedium
    grid: FogGrid
    #: The scale of the medium's extinction, ``fog.density``.
    density: float
    #: The lights of :func:`fog_lights` and the frame's exposure.
    lights: FogLights
    exposure: float
    #: The camera's row-vector model-view, the unjittered projection the grid is laid over, and the projection the frame
    #: was drawn with.
    model_view: np.ndarray
    projection: np.ndarray
    drawn: np.ndarray
    #: The sky the haze beyond the grid is read from.
    sky: SkyLight = NO_SKY


def params_block(plan: FogPlan, previous: Optional[np.ndarray], frame: int, reach: tuple[float, float],
                 history: float) -> bytes:
    """The ``FogParams`` block of ``plan``.

    ``previous`` is the row-vector model-view and projection of the frame before, multiplied (None where the history of
    the grid is not to be read), ``frame`` counts the frames and picks the jitter, and ``reach`` is how far a ray starts
    off a point and how far a ray toward a directional light goes, in metres.  ``history`` is the weight of the frame
    against the history.  The block also holds the terms of ``plan.drawn`` that turn a depth buffer value into a depth
    along the view axis.
    """
    grid, medium = plan.grid, plan.medium
    drawn = np.asarray(plan.drawn, dtype=np.float64)
    model_view = np.asarray(plan.model_view, dtype=np.float64)
    eye_to_world = np.linalg.inv(model_view)
    inverse_projection = np.linalg.inv(np.asarray(plan.projection, dtype=np.float64))
    head = (framescene.matrix_bytes(eye_to_world) + framescene.matrix_bytes(inverse_projection)
            + framescene.matrix_bytes(np.identity(4) if previous is None else previous))
    jx, jy, jz = jitter(frame)
    rows = np.array([
        (grid.columns, grid.rows, grid.slices, 0.0 if previous is None else 1.0),
        (NEAR, grid.log_ratio, grid.range, plan.exposure),
        (medium.extinction * plan.density, medium.anisotropy, medium.height_falloff, medium.base_height),
        (*medium.color, history),
        (medium.ambient, medium.ambient, medium.ambient, 0.0),
        (jx, jy, jz, float(frame)),
        (reach[0], reach[1], drawn[3][2], drawn[2][2]),
    ], dtype=np.float32).tobytes()
    held = plan.lights
    counts = np.array([len(held.rows), held.traced, 0, 0], dtype=np.uint32).tobytes()
    origins = np.full(MAX_FOG_LIGHTS, NO_ORIGIN, dtype=np.uint32)
    origins[:len(held.origins)] = held.origins
    lights = np.ascontiguousarray(held.rows, dtype=np.float32).tobytes() + bytes(
        _LIGHT_BYTES * (MAX_FOG_LIGHTS - len(held.rows))
    )
    block = head + rows + counts + origins.tobytes() + lights
    assert len(block) == PARAMS_BYTES, (len(block), PARAMS_BYTES)
    return block


def atmosphere_of(plan: FogPlan) -> atmosphere.Atmosphere:
    """The medium of ``plan`` as aerial perspective reads it: its extinction scaled by the frame's density."""
    medium = plan.medium
    red, green, blue = (float(c) for c in medium.color)
    shine = medium.ambient
    return atmosphere.Atmosphere(medium.extinction * plan.density, medium.height_falloff, medium.base_height,
                                 (red * shine, green * shine, blue * shine), (red, green, blue), medium.aerial)


def apply_block(plan: FogPlan, size: tuple[int, int], halo_scale: int = 1) -> bytes:
    """The block of the pass that composites the fog over a frame of ``size`` pixels, whose halo lights are drawn at one
    pixel of each ``halo_scale`` by ``halo_scale`` block.

    The matrices are the projection the frame was drawn with, inverted, and the projection the grid is laid over.  The
    aerial perspective's words follow (:func:`~OpenGLContext.passes.atmosphere.apply_block`), then the halo lights: how
    many, the extinction and anisotropy of the medium, and their rows.
    """
    grid = plan.grid
    halos = plan.lights.halos
    block = (framescene.matrix_bytes(np.linalg.inv(np.asarray(plan.drawn, dtype=np.float64)))
             + framescene.matrix_bytes(plan.projection)
             + np.array([
                 (grid.columns, grid.rows, grid.slices, plan.exposure),
                 (NEAR, grid.log_ratio, grid.range, SKY_REACH),
                 (1.0 / size[0], 1.0 / size[1], float(halo_scale), 0.0),
             ], dtype=np.float32).tobytes()
             + atmosphere.apply_block(atmosphere_of(plan), plan.sky, atmosphere.sun_of(plan.lights.rows),
                                      np.linalg.inv(np.asarray(plan.model_view, dtype=np.float64)))
             + np.array([(len(halos), plan.medium.extinction * plan.density, plan.medium.anisotropy, 0.0)],
                        dtype=np.float32).tobytes()
             + np.ascontiguousarray(halos, dtype=np.float32).tobytes()
             + bytes(_LIGHT_BYTES * (HALO_LIGHTS - len(halos))))
    assert len(block) == APPLY_BYTES
    return block
