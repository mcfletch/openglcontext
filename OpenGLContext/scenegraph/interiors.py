"""Lit rooms as one picture: an atlas of what a window shows, for geometry that puts rooms behind its windows.  NumPy only, no GL.

:func:`room_atlas` paints ``variants`` rooms into one image, each as four cells in a 2 by 2 block: the back wall, a side wall, the
ceiling and the floor.  Used as the emissive texture of a room built behind a window (:mod:`~OpenGLContext.scenegraph.facade`), the
atlas makes each window its own room: a lamp-lit living room, an office under tubes, a television's glow, a curtain lit from behind,
a blind half lowered, a dark room.  :class:`RoomAtlas` says where each cell is, as texture coordinates.

The picture is a lit view: a cell holds the light a surface gives off, in 0 to 1, and the material that wears it scales that to
radiance with its emissive strength.  A room's cells are made together, so that the walls, the ceiling and the floor share the tint of
the room's light and the far end of a side wall is brighter than the end at the window.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

__all__ = ['PARTS', 'RoomAtlas', 'room_atlas']

#: The four cells of a room's block, left to right and top to bottom.
PARTS: tuple[str, ...] = ('back', 'side', 'ceiling', 'floor')

#: The colour of the light in a room: warm tungsten, a paler bulb, a cool tube, a television's blue, a green fluorescent, a pink, and a violet.
LIGHTS: tuple[tuple[float, float, float], ...] = (
    (1.0, 0.68, 0.38), (1.0, 0.8, 0.55), (0.78, 0.88, 1.0), (0.45, 0.62, 1.0), (0.82, 1.0, 0.86), (1.0, 0.45, 0.62), (0.7, 0.4, 1.0))
#: Curtain colours.
CURTAINS: tuple[tuple[float, float, float], ...] = (
    (0.75, 0.2, 0.15), (0.8, 0.55, 0.2), (0.25, 0.5, 0.3), (0.25, 0.35, 0.7), (0.7, 0.65, 0.5), (0.5, 0.25, 0.55))
#: The room kinds, in the order :func:`room_atlas` cycles them so that a few variants of each exist: the name of the painter.
KINDS: tuple[str, ...] = ('living', 'office', 'television', 'curtain', 'blind', 'kitchen', 'bedroom', 'shelves', 'dark', 'club')

#: The share of a block's cell that is the room; the rest is the cell's own border, repeated from its edge, so that a filtered texture
#: sampled at the cell's edge does not read the next cell.
_GUTTER = 3


@dataclass(frozen=True)
class RoomAtlas:
    """Where the cells of :func:`room_atlas`'s image are: ``columns`` by ``rows`` blocks of 2 by 2 cells, ``cell`` pixels a side."""

    columns: int
    rows: int
    cell: int

    @property
    def variants(self) -> int:
        """How many different rooms the atlas holds."""
        return self.columns * self.rows

    @property
    def size(self) -> tuple[int, int]:
        """The image's width and height in pixels."""
        return self.columns * 2 * self.cell, self.rows * 2 * self.cell

    def uv(self, variant: int | np.ndarray, part: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """The texture coordinates ``(u0, v0, u1, v1)`` of ``part`` (one of :data:`PARTS`) of room ``variant``, row 0 of the image at v = 0.

        ``variant`` is a number or an array of them, taken modulo :attr:`variants`.  The rectangle is the cell without its border.
        """
        index = np.asarray(variant) % self.variants
        block_x, block_y = index % self.columns, index // self.columns
        offset_x, offset_y = divmod(PARTS.index(part), 2)[1], divmod(PARTS.index(part), 2)[0]
        width, height = self.size
        inset = _GUTTER / width, _GUTTER / height
        u0 = ((block_x * 2 + offset_x) * self.cell) / width + inset[0]
        v0 = ((block_y * 2 + offset_y) * self.cell) / height + inset[1]
        return u0, v0, u0 + self.cell / width - 2 * inset[0], v0 + self.cell / height - 2 * inset[1]


def _gradient(size: int, vertical: bool, a: float, b: float) -> np.ndarray:
    ramp = np.linspace(a, b, size, dtype='f4')
    return np.tile(ramp[:, None] if vertical else ramp[None, :], (1, size) if vertical else (size, 1))


def _box(picture: np.ndarray, x0: float, y0: float, x1: float, y1: float, colour: Sequence[float] | np.ndarray) -> None:
    """Fill the rectangle with corners at the fractions ``x0, y0`` and ``x1, y1`` of the picture."""
    size = picture.shape[0]
    picture[int(y0 * size):max(int(y1 * size), int(y0 * size) + 1), int(x0 * size):max(int(x1 * size), int(x0 * size) + 1)] = colour


def _glow(size: int, x: float, y: float, radius: float) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype('f4') / size
    return np.asarray(np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (radius * radius))[..., None], 'f4')


def _painted(kind: str, size: int, rng: np.random.Generator, light: np.ndarray, level: float) -> np.ndarray:
    """The back wall of a room of ``kind`` lit by ``light`` at ``level`` (0 to 1): ``(size, size, 3)`` float."""
    wall = light * (0.55 + 0.25 * rng.random())
    picture = np.zeros((size, size, 3), 'f4')
    picture[:] = wall * (0.5 + 0.5 * _gradient(size, True, 1.0, 0.7)[..., None])
    if kind == 'living':
        picture += light * 0.9 * _glow(size, 0.2 + 0.6 * rng.random(), 0.3, 0.28)
        _box(picture, 0.1, 0.62, 0.9, 0.92, light * 0.07)
        _box(picture, 0.15, 0.55, 0.85, 0.66, light * 0.12)
        _box(picture, 0.3 + 0.2 * rng.random(), 0.2, 0.55 + 0.2 * rng.random(), 0.38, light * 0.18)
    elif kind == 'office':
        picture[:] = np.array([0.8, 0.88, 1.0], 'f4') * (0.65 + 0.2 * _gradient(size, True, 1.0, 0.8)[..., None])
        for x in (0.15, 0.6):
            _box(picture, x, 0.04, x + 0.3, 0.1, (1.0, 1.0, 1.0))
        _box(picture, 0.0, 0.64, 1.0, 0.7, (0.06, 0.06, 0.07))
        for x in np.linspace(0.12, 0.8, 3):
            _box(picture, x, 0.42, x + 0.13, 0.58, (0.2, 0.55, 0.9) if rng.random() < 0.5 else (0.05, 0.05, 0.06))
        _box(picture, 0.0, 0.7, 1.0, 1.0, (0.1, 0.1, 0.12))
    elif kind == 'television':
        picture *= 0.12
        screen = np.array([0.45, 0.65, 1.0], 'f4') * (0.6 + 0.4 * rng.random())
        picture += screen * 0.7 * _glow(size, 0.5, 0.5, 0.45)
        _box(picture, 0.28, 0.32, 0.72, 0.62, screen)
        _box(picture, 0.1, 0.68, 0.9, 0.95, (0.015, 0.012, 0.012))
    elif kind == 'curtain':
        colour = np.asarray(CURTAINS[int(rng.integers(len(CURTAINS)))], 'f4')
        folds = 0.62 + 0.38 * np.sin(np.linspace(0.0, 2.0 * math.pi * (3 + int(rng.integers(3))), size, dtype='f4'))[None, :, None]
        glow = 0.45 + 0.9 * _glow(size, 0.5, 0.45, 0.6)
        picture[:] = colour * folds * glow * light * 0.95
        if rng.random() < 0.5:
            _box(picture, 0.0, 0.0, 1.0, 0.07, (0.05, 0.04, 0.03))
        gap = 0.04 + 0.22 * rng.random()
        _box(picture, 0.5 - gap / 2.0, 0.07, 0.5 + gap / 2.0, 1.0, light * 1.1)
    elif kind == 'blind':
        slats = (np.arange(size) // 2 % 2 == 0).astype('f4')[:, None, None]
        lowered = 0.35 + 0.65 * rng.random()
        picture[:] = light * (0.35 + 0.5 * slats) * 0.9
        _box(picture, 0.0, lowered, 1.0, 1.0, light * 1.05 * _gradient(size, True, 1.0, 1.0)[int(lowered * size):, :, None].mean())
        _box(picture, 0.0, 0.0, 1.0, 0.05, (0.08, 0.08, 0.08))
    elif kind == 'kitchen':
        picture[:] = np.array([0.9, 0.95, 0.88], 'f4') * 0.7
        _box(picture, 0.0, 0.15, 1.0, 0.4, (0.35, 0.28, 0.18))
        _box(picture, 0.0, 0.62, 1.0, 0.7, (0.55, 0.55, 0.55))
        _box(picture, 0.0, 0.7, 1.0, 1.0, (0.3, 0.26, 0.2))
        _box(picture, 0.35, 0.04, 0.65, 0.1, (1.0, 1.0, 0.9))
    elif kind == 'bedroom':
        picture *= 0.3
        picture += light * 0.8 * _glow(size, 0.8 if rng.random() < 0.5 else 0.2, 0.55, 0.2)
        _box(picture, 0.05, 0.6, 0.95, 0.95, light * 0.25)
        _box(picture, 0.05, 0.55, 0.95, 0.62, light * 0.45)
    elif kind == 'shelves':
        for row in range(4):
            top = 0.12 + row * 0.2
            _box(picture, 0.0, top + 0.17, 1.0, top + 0.19, (0.06, 0.05, 0.04))
            x = 0.0
            while x < 0.96:
                width = 0.04 + 0.07 * rng.random()
                height = 0.07 + 0.08 * rng.random()
                tint = np.array(CURTAINS[int(rng.integers(len(CURTAINS)))], 'f4') * (0.25 + 0.4 * rng.random())
                _box(picture, x, top + 0.17 - height, x + width, top + 0.17, tint)
                x += width + 0.01
    elif kind == 'club':
        colour = np.asarray(LIGHTS[int(rng.integers(5, len(LIGHTS)))], 'f4')
        picture[:] = colour * 0.1
        picture += colour * 1.2 * _glow(size, 0.2 + 0.6 * rng.random(), 0.4 + 0.2 * rng.random(), 0.3)
        picture += np.array([0.2, 0.9, 1.0], 'f4') * 0.7 * _glow(size, rng.random(), rng.random(), 0.15)
    elif kind == 'dark':
        picture *= 0.04
        picture += light * 0.12 * _glow(size, rng.random(), 0.5, 0.2)
    return np.asarray(picture * level, 'f4')


def _shell(part: str, size: int, light: np.ndarray, level: float) -> np.ndarray:
    """A side wall, the ceiling or the floor: ``(size, size, 3)`` float, the window end of the room at the left of the picture and the far end at its right."""
    far = _gradient(size, False, 0.38, 1.0)
    across = _gradient(size, True, 1.0, 0.75)
    if part == 'ceiling':
        shade = 0.9 * far * (1.0 + 0.5 * np.exp(-((np.linspace(0, 1, size)[None, :] - 0.5) ** 2) / 0.04) * np.ones((size, 1)))
    elif part == 'floor':
        shade = 0.38 * far * across
    else:
        shade = 0.62 * far * across
    return np.asarray(light * shade[..., None] * level, 'f4')


def room_atlas(columns: int = 8, rows: int = 6, cell: int = 48, seed: int = 1) -> tuple[np.ndarray, RoomAtlas]:
    """The atlas image, ``(rows * 2 * cell, columns * 2 * cell, 3)`` uint8, and the :class:`RoomAtlas` that locates its cells.

    The atlas holds ``columns * rows`` rooms.  Room ``n`` is of kind ``KINDS[n % len(KINDS)]`` and takes a light colour and a level of
    brightness (a fifth of the rooms are dim) from the seed, so the same seed makes the same atlas.
    """
    atlas = RoomAtlas(columns, rows, cell)
    rng = np.random.default_rng(seed)
    width, height = atlas.size
    picture = np.zeros((height, width, 3), 'f4')
    content = cell - 2 * _GUTTER
    for variant in range(atlas.variants):
        kind = KINDS[variant % len(KINDS)]
        light = np.asarray(LIGHTS[int(rng.integers(len(LIGHTS) - 2 if kind not in ('television', 'club') else len(LIGHTS)))] if kind != 'television' else LIGHTS[3], 'f4')
        if kind == 'office':
            light = np.asarray(LIGHTS[2], 'f4')
        level = float(0.55 + 0.45 * rng.random()) if rng.random() > 0.2 else float(0.18 + 0.2 * rng.random())
        cells = {'back': _painted(kind, content, rng, light, level)}
        for part in PARTS[1:]:
            cells[part] = _shell(part, content, light, level)
        block_x, block_y = variant % columns, variant // columns
        for part, art in cells.items():
            ox, oy = divmod(PARTS.index(part), 2)[1], divmod(PARTS.index(part), 2)[0]
            x0, y0 = (block_x * 2 + ox) * cell, (block_y * 2 + oy) * cell
            framed = np.pad(art, ((_GUTTER, _GUTTER), (_GUTTER, _GUTTER), (0, 0)), mode='edge')
            picture[y0:y0 + cell, x0:x0 + cell] = framed
    return np.asarray(np.clip(picture * 255.0, 0, 255), np.uint8), atlas
