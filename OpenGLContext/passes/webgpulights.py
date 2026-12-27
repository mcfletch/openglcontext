"""The lights of a Vulkan or WebGPU frame: how many the scene may have, and which of them reach a pixel.

A frame's lights are records in a storage buffer (:data:`~OpenGLContext.passes.webgpuscene.LIGHT_BYTES` each) that holds as
many as the scene has; the limit is the device's storage buffer range.  A view with more than :data:`TILED_FROM` lights is
divided into tiles of :data:`TILE` pixels square, and each tile lists the lights whose reach touches it, made on the device
(:mod:`~OpenGLContext.passes.webgpulightbin`) where it has compute shaders and by :func:`bin_rows` where it has not.  A lit pixel shades
by the lights of its tile.  A view with fewer lights has no tile lists and a pixel shades by all of them.

A light reaches as far as its colour, intensity and attenuation leave a contribution of at least :data:`CUTOFF`, its ``range``
or its ``radius`` where the light sets one.  A directional light, and a point or spot light that nothing attenuates, reach every
pixel and are in every tile's list ahead of the others.  The tile lists of a view take at most :data:`TILE_WORDS` words in all;
past that the weakest lights are left out of every tile, which the host decides (:func:`view_lights`) so that the lights left out do not change from frame to frame.

Everything here is NumPy over arrays and names no device.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional, Union

import numpy as np

from OpenGLContext import nativecore
from OpenGLContext.passes.webgpuscene import NO_TILES, LightRecord

#: The native loop (``native/render_core``), None where it is not installed or is built for another interface (:mod:`OpenGLContext.nativecore`) or ``OPENGLCONTEXT_NATIVE`` is ``off``; one built before ``tile_lists`` has none to list the lights of each tile with.
NATIVE: Any = nativecore.load()

__all__ = ['CUTOFF', 'DEVICE_FILL', 'DIRECTION', 'FACES', 'FLAGS', 'GLOWS', 'REACH', 'ROW_FLOATS', 'SCOPED_LIGHTS', 'SELECT_FROM', 'TILE', 'TILED_FROM', 'TILE_WORDS', 'DeviceTiles', 'LightTiles', 'ViewLights', 'bin_lights', 'bin_rows', 'device_tiles',
           'importance', 'importances', 'listed_words', 'nearest_indices', 'reach', 'reaches', 'rows_of', 'strongest', 'strongest_indices', 'strongest_rows', 'view_lights']

#: The side of a tile in pixels; ``TILE_SIZE`` in ``shaders/slang/_lit_frame.slang`` is the same.
TILE = 32
#: The words the tile lists of one view may take (a start word for each tile and a word for each light a tile lists).
TILE_WORDS = 1 << 22
#: The share of the room the device's lists have that the lists of a view may take for the device to make them (:func:`view_lights`).
DEVICE_FILL = 0.9
#: A view with more lights than this is tiled.
TILED_FROM = 8
#: The radiance, in the light's own units, below which a light is taken to reach nothing: under half a level of an 8-bit
#: channel after the surface's colour and the 1/pi of Lambert's law.
CUTOFF = 1.0 / 512.0
#: A pixel whose tile lists more lights than this is shaded by a selection of them (``shaders/slang/_light_select.slang``); the definition's ``sampleLightsFrom``.
SELECT_FROM = 24

#: The lights a draw's light scope (X3D's ``global`` field) can leave off it: a bit each of the draw's scope word, below the texture projectors'.
SCOPED_LIGHTS = 16

_KIND_DIRECTIONAL = 1


#: The columns of a light's row, the floats of :meth:`~OpenGLContext.passes.webgpuscene.LightRecord.pack` in order.
KIND, INTENSITY, RADIUS, FLOOR = 0, 1, 2, 3
COLOUR, AMBIENT = slice(4, 7), 7
POSITION = slice(8, 11)
#: The fourth float of a light's position: the light's flags, a sum of :data:`FACES` and :data:`GLOWS` (``LIGHT_FACES`` and ``LIGHT_GLOWS`` of
#: ``shaders/slang/_frame.slang``).
FLAGS = 11
#: The flag of a light that shines only on the side its direction faces, by the cosine to that direction (a glowing panel,
#: :mod:`~OpenGLContext.passes.webgpuemitters`); a light without it shines every way it is pointed.
FACES = 1
#: The flag of a light made from a glowing shape (:mod:`~OpenGLContext.passes.webgpuemitters`): its shadow rays meet the casters that do not
#: glow (:data:`~OpenGLContext.passes.webgpurays.DARK_CASTS`) and go the whole way to the light.
GLOWS = 2
#: The direction a spot light points, or a facing light faces, in eye space.
DIRECTION = slice(12, 15)
ATTENUATION, RANGE = slice(16, 19), 19
#: The fourth float of a light's direction, where a view whose tile lists the device makes holds its reach: how far in eye-space units it touches.
REACH = 15
#: The reach written for a light that nothing ends; the shader takes a reach from this as every tile's.
_EVERYWHERE = 1.0e30
#: The floats of a light's row.
ROW_FLOATS = 24


def rows_of(records: Sequence[LightRecord]) -> np.ndarray:
    """``records`` as an ``(n, ROW_FLOATS)`` array of the floats the light buffer holds."""
    if not records:
        return np.zeros((0, ROW_FLOATS), dtype=np.float32)
    return np.frombuffer(b''.join(each.pack() for each in records), dtype=np.float32).reshape(-1, ROW_FLOATS)


def importances(rows: np.ndarray) -> np.ndarray:
    """The brightest channel of each light's colour times its intensity: how strongly it lights a surface it touches at a metre's distance."""
    # two maxima of three columns take a tenth of the time of ``max(axis=1)``, and a view asks this of its lights several times a frame
    red, green, blue = (rows[:, at] for at in range(COLOUR.start, COLOUR.stop))
    peak: np.ndarray = np.maximum(np.maximum(red, green), blue).astype(np.float64) * rows[:, INTENSITY] * np.maximum(1.0, rows[:, AMBIENT])
    return peak


def reaches(rows: np.ndarray, cutoff: float = CUTOFF) -> np.ndarray:
    """How far in eye-space units each light's contribution is at least ``cutoff``: infinite for a light that attenuation does not end.

    A light's ``range`` and ``radius``, where set, end it earlier, and a light of no brightness reaches nowhere.
    """
    peak = importances(rows)
    constant, linear, quadratic = (rows[:, ATTENUATION][:, at].astype(np.float64) for at in range(3))
    wanted = peak / cutoff
    with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
        discriminant = linear * linear - 4.0 * quadratic * (constant - wanted)
        by_square = (-linear + np.sqrt(np.maximum(discriminant, 0.0))) / (2.0 * quadratic)
        by_line = (wanted - constant) / linear
    distance = np.where(quadratic > 0.0, np.where(discriminant >= 0.0, by_square, 0.0),
                        np.where(linear > 0.0, by_line, np.where(constant <= wanted, np.inf, 0.0)))
    # attenuation never exceeds 1 / its floor, so a light whose brightest point is under the cutoff reaches nowhere
    distance = np.where(peak / np.maximum(rows[:, FLOOR].astype(np.float64), 1e-4) < cutoff, 0.0, distance)
    for column in (RANGE, RADIUS):
        limit = rows[:, column].astype(np.float64)
        distance = np.where(limit > 0.0, np.minimum(distance, limit), distance)
    distance = np.where(rows[:, KIND] == _KIND_DIRECTIONAL, np.inf, np.where(peak <= 0.0, 0.0, distance))
    return np.maximum(distance, 0.0)


def importance(record: LightRecord) -> float:
    """:func:`importances` of one record."""
    return float(importances(rows_of([record]))[0])


def reach(record: LightRecord, cutoff: float = CUTOFF) -> float:
    """:func:`reaches` of one record."""
    return float(reaches(rows_of([record]), cutoff)[0])


def strongest_indices(rows: np.ndarray, count: int) -> list[int]:
    """The indices of the ``count`` most important of the lights ``rows``, in their own order; directional lights count as the most."""
    if len(rows) <= count:
        return list(range(len(rows)))
    ranked = np.lexsort((np.arange(len(rows)), -importances(rows), rows[:, KIND] != _KIND_DIRECTIONAL))
    return sorted(ranked[:count].tolist())


def nearest_indices(rows: np.ndarray, count: int, scale: float = 30.0) -> list[int]:
    """The indices of the ``count`` lights of ``rows`` (eye space) that matter most to what the eye sees, in their own order.

    A light is ranked by its importance over ``1 + (d / scale)^2`` for its distance ``d`` from the eye, so a bright light far away
    gives way to a dimmer one beside the camera; directional lights count as the most.
    """
    if len(rows) <= count:
        return list(range(len(rows)))
    distance = np.linalg.norm(rows[:, POSITION].astype(np.float64), axis=1)
    weight = importances(rows) / (1.0 + (distance / max(scale, 1e-6)) ** 2)
    ranked = np.lexsort((np.arange(len(rows)), -weight, rows[:, KIND] != _KIND_DIRECTIONAL))
    return sorted(ranked[:count].tolist())


def strongest_rows(rows: np.ndarray, count: int) -> list[LightRecord]:
    """The ``count`` most important of the lights ``rows`` as records, in their own order; directional lights count as the most."""
    return [LightRecord.from_row(rows[at]) for at in strongest_indices(rows, count)]


def strongest(records: Sequence[LightRecord], count: int) -> list[LightRecord]:
    """The ``count`` most important of ``records``, in their own order; directional lights count as the most."""
    if len(records) <= count:
        return list(records)
    rows = rows_of(records)
    ranked = np.lexsort((np.arange(len(records)), -importances(rows), rows[:, KIND] != _KIND_DIRECTIONAL))
    return [records[at] for at in sorted(ranked[:count].tolist())]


@dataclass
class LightTiles:
    """A view's tile lists, in the words the shader reads: a counter the device's binning uses, the first word and the length of each tile's list, then the lists.

    Tiles are in rows from the top; a list's first word is counted from the first word of the view's.
    """

    #: Tiles across and down.
    grid: tuple[int, int]
    #: The words the shader reads: the counter, ``tiles`` pairs of a list's first word and its length, then the lights of each tile in turn.
    words: np.ndarray
    #: Lights that did not fit the budget of a tile that reaches them, summed over the tiles.
    dropped: int = 0

    @property
    def tiles(self) -> int:
        return self.grid[0] * self.grid[1]

    @property
    def longest(self) -> int:
        """The most lights any tile lists."""
        return int(self.words[2:2 * self.tiles + 1:2].max(initial=0))

    def lights_of(self, x: int, y: int) -> list[int]:
        """The light indices tile ``(x, y)`` lists."""
        tile = y * self.grid[0] + x
        first, length = int(self.words[1 + 2 * tile]), int(self.words[2 + 2 * tile])
        return [int(each) for each in self.words[first:first + length]]


@dataclass
class DeviceTiles:
    """What the device bins a view's lights into tile lists with (:mod:`~OpenGLContext.passes.webgpulightbin`): the view's grid and projection, and the words its lists may take."""

    grid: tuple[int, int]
    #: ``(first_light, lights, tiles_across, tiles_down)``, and the view's rectangle in pixels.
    area: tuple[float, float, float, float]
    #: The row-vector projection entries the rectangles are made from, and the projection's kind: ``c00, c11, c20, c21, c30, c31, kind``,
    #: with ``kind`` 1 for a perspective, 2 for an orthographic projection and 0 for any other, which leaves every light in every tile.
    clip: tuple[float, float, float, float, float, float, int]
    #: The words the lists of the tiles may take, beyond the counter and the first words and lengths.
    capacity: int
    #: The row-vector projection's ``c22`` and ``c32``, which give a depth buffer value's distance in front of the eye for a perspective projection.
    depth_terms: tuple[float, float] = (0.0, 0.0)

    @property
    def tiles(self) -> int:
        return self.grid[0] * self.grid[1]

    @property
    def words(self) -> int:
        """The words the view takes of the tile buffer."""
        return 1 + 2 * self.tiles + self.capacity


@dataclass
class ViewLights:
    """The lights of one view as the buffers hold them: a row of floats each, and the tile lists where the view is tiled."""

    rows: np.ndarray
    tiles: Optional[LightTiles] = None
    #: The length of a pixel's list of lights past which it is shaded by a selection of them; 0 shades them all.
    select_from: int = 0
    #: Where the device is to make the tile lists, in place of ``tiles``.
    on_device: Optional[DeviceTiles] = None

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def tiled(self) -> bool:
        """Whether the view's pixels read the lights of their tile, listed by :func:`bin_rows` or made on the device."""
        return self.tiles is not None or self.on_device is not None

    @property
    def selects(self) -> bool:
        """Whether some pixel of the view is shaded by a selection of its lights: a tile lists more than ``select_from`` of them.

        Tile lists the device makes are not known here, so a view with more lights than that is taken to select.
        """
        if self.select_from <= 0:
            return False
        if self.on_device is not None:
            return self.count > self.select_from
        return self.tiles is not None and self.tiles.longest > self.select_from

    @property
    def records(self) -> bytes:
        return self.rows.tobytes()

    @property
    def tile_base(self) -> int:
        return NO_TILES if self.tiles is None and self.on_device is None else 0


def _screen_rects(centres: np.ndarray, radii: np.ndarray, clip: np.ndarray, area: tuple[float, float, float, float],
                  grid: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """The tiles each sphere (eye-space ``centres`` and ``radii``) can touch, as ``(n, 4)`` first and last columns and rows, and which are on screen.

    The rectangle is that of the sphere's eye-space box over its range of depths, which contains the sphere's own;
    a projection of any other form than a perspective or an orthographic one has every sphere touch every tile.
    """
    count = len(centres)
    whole = np.tile(np.array([0, grid[0] - 1, 0, grid[1] - 1]), (count, 1))
    if (abs(clip[0, 1]) > 1e-9 or abs(clip[1, 0]) > 1e-9 or abs(clip[0, 3]) > 1e-9 or abs(clip[1, 3]) > 1e-9):
        return whole, np.ones(count, bool)
    left, right = centres[:, 0] - radii, centres[:, 0] + radii
    low, high = centres[:, 1] - radii, centres[:, 1] + radii
    if abs(clip[2, 3] + 1.0) < 1e-9 and abs(clip[3, 3]) < 1e-9:
        distance_near = np.maximum(-centres[:, 2] - radii, 1e-3)
        distance_far = -centres[:, 2] + radii
        seen = distance_far > 0.0
        # x / depth over the box: the extremes are at the near depth for the side that is farther from the axis, else the far depth
        t_low = np.where(left < 0.0, left / distance_near, left / np.maximum(distance_far, 1e-3))
        t_high = np.where(right > 0.0, right / distance_near, right / np.maximum(distance_far, 1e-3))
        u_low = np.where(low < 0.0, low / distance_near, low / np.maximum(distance_far, 1e-3))
        u_high = np.where(high > 0.0, high / distance_near, high / np.maximum(distance_far, 1e-3))
        ndc_x = (clip[0, 0] * t_low - clip[2, 0], clip[0, 0] * t_high - clip[2, 0])
        ndc_y = (clip[1, 1] * u_low - clip[2, 1], clip[1, 1] * u_high - clip[2, 1])
    elif abs(clip[2, 3]) < 1e-9 and abs(clip[3, 3] - 1.0) < 1e-9:
        seen = np.ones(count, bool)
        ndc_x = (clip[0, 0] * left + clip[3, 0], clip[0, 0] * right + clip[3, 0])
        ndc_y = (clip[1, 1] * low + clip[3, 1], clip[1, 1] * high + clip[3, 1])
    else:
        return whole, np.ones(count, bool)
    x_a, x_b = np.minimum(*ndc_x), np.maximum(*ndc_x)
    y_a, y_b = np.minimum(*ndc_y), np.maximum(*ndc_y)
    left_pixel = (x_a * 0.5 + 0.5) * area[2]
    right_pixel = (x_b * 0.5 + 0.5) * area[2]
    # rows run down the target, and clip y runs up
    top_pixel = (0.5 - 0.5 * y_b) * area[3]
    bottom_pixel = (0.5 - 0.5 * y_a) * area[3]
    seen &= (right_pixel >= -1.0) & (left_pixel <= area[2] + 1.0) & (bottom_pixel >= -1.0) & (top_pixel <= area[3] + 1.0)
    first_x = np.clip(np.floor((left_pixel - 1.0) / TILE), 0, grid[0] - 1)
    last_x = np.clip(np.floor((right_pixel + 1.0) / TILE), 0, grid[0] - 1)
    first_y = np.clip(np.floor((top_pixel - 1.0) / TILE), 0, grid[1] - 1)
    last_y = np.clip(np.floor((bottom_pixel + 1.0) / TILE), 0, grid[1] - 1)
    return np.stack([first_x, last_x, first_y, last_y], axis=1).astype(np.int64), seen


def _words_of(tiles: int, counts: np.ndarray, lights: np.ndarray) -> np.ndarray:
    """The words of the tile lists of ``tiles`` tiles that list ``counts`` lights each, ``lights`` being the lists one after the other."""
    words = np.zeros(1 + 2 * tiles + len(lights), dtype=np.uint32)
    words[1:2 * tiles + 1:2] = 1 + 2 * tiles + np.cumsum(counts) - counts
    words[2:2 * tiles + 2:2] = counts
    words[1 + 2 * tiles:] = lights
    return words


def _light_rects(rows: np.ndarray, clip: np.ndarray, area: tuple[float, float, float, float], grid: tuple[int, int],
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The reach of each of the lights ``rows``, which reach every tile, the tiles each touches as ``(n, 4)`` first and last columns and rows, and which are seen."""
    clip = np.asarray(clip, dtype=np.float64)
    distances = reaches(rows)
    everywhere = np.isinf(distances)
    rects, seen = _screen_rects(rows[:, POSITION].astype(np.float64), np.where(everywhere, 0.0, distances), clip, area, grid)
    rects[everywhere] = (0, grid[0] - 1, 0, grid[1] - 1)
    seen = (seen & (distances > 0.0)) | everywhere
    return distances, everywhere, rects, seen


def listed_words(rows: np.ndarray, clip: np.ndarray, area: tuple[float, float, float, float]) -> int:
    """The words the lists of a view's tiles take for the lights ``rows``: one for each light in each tile it can touch."""
    grid = (max(1, math.ceil(area[2] / TILE)), max(1, math.ceil(area[3] / TILE)))
    if len(rows) == 0:
        return 0
    _distances, _everywhere, rects, seen = _light_rects(rows, clip, area, grid)
    wide = rects[seen, 1] - rects[seen, 0] + 1
    high = rects[seen, 3] - rects[seen, 2] + 1
    return int((wide * high).sum())


def bin_rows(rows: np.ndarray, clip: np.ndarray, area: tuple[float, float, float, float], budget: int = TILE_WORDS) -> LightTiles:
    """The tile lists of the lights ``rows`` (:func:`rows_of`), of a view of ``area`` (pixels: x, y, width, height) drawn with the row-vector projection ``clip``.

    ``clip`` is the projection the view's pixels are drawn with, jitter included; the lights' positions are in eye space.
    A tile lists the lights that reach it, directional and unattenuated ones first and then by importance.  The lists take
    at most ``budget`` words: where more would be listed, the weakest lights are left out of every tile, ``dropped`` counting the places
    they would have had.
    """
    grid = (max(1, math.ceil(area[2] / TILE)), max(1, math.ceil(area[3] / TILE)))
    tiles = grid[0] * grid[1]
    empty = LightTiles(grid, _words_of(tiles, np.zeros(tiles, dtype=np.int64), np.zeros(0, dtype=np.uint32)))
    if len(rows) == 0:
        return empty
    distances, everywhere, rects, seen = _light_rects(rows, clip, area, grid)
    ranked = np.lexsort((np.arange(len(rows)), -importances(rows), ~everywhere))
    ranked = ranked[seen[ranked]]
    if len(ranked) == 0:
        return empty
    wide = rects[ranked, 1] - rects[ranked, 0] + 1
    high = rects[ranked, 3] - rects[ranked, 2] + 1
    sizes = wide * high
    fits = np.cumsum(sizes) <= max(budget - 2 * tiles - 1, 0)
    dropped = int(sizes[~fits].sum())
    ranked, wide, high, sizes = ranked[fits], wide[fits], high[fits], sizes[fits]
    if len(ranked) == 0:
        return LightTiles(grid, empty.words, dropped)
    native_lists = getattr(NATIVE, 'tile_lists', None)
    if native_lists is not None:
        # The native function answers the start of each tile's list and then the lists; the words the shader reads are a counter and
        # the first word and length of each tile's list.
        made = native_lists(np.ascontiguousarray(rects[ranked], dtype=np.int64), np.ascontiguousarray(ranked, dtype=np.uint32), grid[0], tiles)
        return LightTiles(grid, _words_of(tiles, np.diff(made[:tiles + 1].astype(np.int64)), made[tiles + 1:]), dropped)
    # A light covers a rectangle of tiles: a run of consecutive tiles for each row of it.  The runs are made light by light in rank
    # order, so a stable sort of the tiles of every run keeps each tile's lights in rank order; a 16-bit key is sorted by radix.
    lights_in_rank = np.arange(len(ranked), dtype=np.int32)
    run_light = np.repeat(lights_in_rank, high)
    run_row = np.arange(len(run_light), dtype=np.int32) - np.repeat(np.cumsum(high) - high, high).astype(np.int32)
    run_width = wide[run_light]
    run_first = (rects[ranked, 2][run_light] + run_row) * grid[0] + rects[ranked, 0][run_light]
    run_start = np.cumsum(run_width) - run_width
    tile_of = np.repeat((run_first - run_start).astype(np.int32), run_width) + np.arange(int(sizes.sum()), dtype=np.int32)
    light_of = np.repeat(ranked[run_light].astype(np.uint32), run_width)
    by_tile = np.argsort(tile_of.astype(np.uint16 if tiles <= 0xFFFF else np.uint32), kind='stable')
    tile_of, light_of = tile_of[by_tile], light_of[by_tile]
    counts = np.bincount(tile_of, minlength=tiles)
    return LightTiles(grid, _words_of(tiles, counts, light_of), dropped)


def bin_lights(records: Sequence[LightRecord], clip: np.ndarray, area: tuple[float, float, float, float],
               budget: int = TILE_WORDS) -> LightTiles:
    """:func:`bin_rows` of ``records``."""
    return bin_rows(rows_of(records), clip, area, budget)


def view_lights(lights: Union[np.ndarray, Sequence[LightRecord]], clip: np.ndarray, area: tuple[float, float, float, float],
                tiled_from: Optional[int] = None, more: Optional[np.ndarray] = None, select_from: int = 0,
                on_device: bool = False, budget: Optional[int] = None) -> ViewLights:
    """The buffers' contents for a view: ``lights``, records or rows (:func:`rows_of`), and the ``more`` rows after them, and tile lists where there are more than ``tiled_from`` lights (:data:`TILED_FROM`).

    With ``on_device`` the lists are left for the device to make (:func:`device_tiles`): each light's reach is written into the fourth float
    of its direction, which no shader reads for another purpose.  A view whose lists would take more than ``budget`` words (:data:`TILE_WORDS`) is
    listed by the host instead, which leaves out the weakest lights of every tile: the device's tiles take their words in no fixed order, so the
    tiles that found no room would change from frame to frame.
    """
    rows = lights if isinstance(lights, np.ndarray) else rows_of(lights)
    if more is not None and len(more):
        rows = np.concatenate([rows, more.astype(np.float32)])
    if len(rows) <= (TILED_FROM if tiled_from is None else tiled_from):
        return ViewLights(rows, None, select_from)
    budget = TILE_WORDS if budget is None else budget
    if on_device:
        shape = device_tiles(len(rows), clip, area, budget)
        # A rectangle the device finds in 32-bit floats can differ by a tile from the host's, so the lists are kept a tenth under the room.
        if shape.capacity >= len(rows) * shape.tiles or listed_words(rows, clip, area) <= DEVICE_FILL * shape.capacity:
            rows = np.array(rows, dtype=np.float32)
            rows[:, REACH] = np.minimum(reaches(rows), _EVERYWHERE)
            return ViewLights(rows, None, select_from, shape)
    return ViewLights(rows, bin_rows(rows, clip, area, budget), select_from)


def device_tiles(count: int, clip: np.ndarray, area: tuple[float, float, float, float], budget: int = TILE_WORDS) -> DeviceTiles:
    """What the device bins ``count`` lights of a view of ``area`` drawn with the row-vector projection ``clip`` into tile lists with.

    The lists may take at most ``budget`` words with the counter and the first words and lengths of the tiles; a tile whose list does not fit is
    listed fewer lights than reach it.
    """
    grid = (max(1, math.ceil(area[2] / TILE)), max(1, math.ceil(area[3] / TILE)))
    tiles = grid[0] * grid[1]
    clip = np.asarray(clip, dtype=np.float64)
    kind = 0
    if not (abs(clip[0, 1]) > 1e-9 or abs(clip[1, 0]) > 1e-9 or abs(clip[0, 3]) > 1e-9 or abs(clip[1, 3]) > 1e-9):
        if abs(clip[2, 3] + 1.0) < 1e-9 and abs(clip[3, 3]) < 1e-9:
            kind = 1
        elif abs(clip[2, 3]) < 1e-9 and abs(clip[3, 3] - 1.0) < 1e-9:
            kind = 2
    capacity = max(min(count * tiles, budget - 1 - 2 * tiles), 0)
    return DeviceTiles(grid, area, (float(clip[0, 0]), float(clip[1, 1]), float(clip[2, 0]), float(clip[2, 1]), float(clip[3, 0]), float(clip[3, 1]), kind),
                       capacity, (float(clip[2, 2]), float(clip[3, 2])))
