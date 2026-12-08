"""Facades for the bridge scene's buildings: walls with openings, window reveals and sills, shopfronts, balconies, awnings, cornices, roofs and what stands on them.  No GL.

A wall is built in its own frame: x along the wall from 0 to its length, y up from its foot, z out of it.  :func:`build_wall` fills a
:class:`FacadeKit` with that wall's pieces (the wall in strips around each opening, the opening's reveal and glass and frame, a sill, shutters,
balconies, awnings, drainpipes, a cornice) and :func:`build_roof` a roof and its chimneys, tanks and aerials; the kit's geometry is then placed in the world
by the building.  Geometry is made with array operations a wall at a time (:func:`quads`, :func:`boxes`), so a street of walls is a second of NumPy.

The wall's maps hold the wall and nothing of its windows, which are geometry: a tile two bays wide and one floor high of brick, render, stone or concrete with
the stains of the weather, and a stain below each window's sill.  The glass wears a picture of a room (curtains, blinds, a lamp, shelves) and reflects the sky.  No GL.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from OpenGLContext.bin.showcase.bridgemap import _wrapped_distance
from OpenGLContext.bin.showcase.textures import _grain, _smooth
from OpenGLContext.scenegraph.surfaces import Geometry, Maps, merge

__all__ = ['STYLES', 'FacadeKit', 'Style', 'awning_image', 'boxes', 'build_roof', 'build_wall', 'interior_atlas', 'plain_wall', 'quads', 'wall_maps']


@dataclass(frozen=True)
class Style:
    """A kind of facade: its wall, storey height and bay width in metres, the opening's side margin, the sill's height above the floor and the head's clearance below
    the next, the colour of its wall (linear), its frames and its roof, and the share of windows with shutters and of bays with a balcony."""

    name: str
    wall: str
    colour: tuple[float, float, float]
    floor: float
    bay: float
    margin: float
    sill: float
    head: float
    frame: tuple[float, float, float]
    shutters: float
    balconies: float
    roof: str
    roof_colour: tuple[float, float, float]
    stone_trim: bool = True


STYLES: dict[str, Style] = {
    'brick': Style('brick', 'brick', (0.30, 0.10, 0.06), 3.2, 3.2, 0.85, 0.85, 0.55, (0.72, 0.70, 0.64), 0.0, 0.15, 'hip', (0.20, 0.07, 0.04)),
    'brick_ochre': Style('brick_ochre', 'brick', (0.46, 0.30, 0.12), 3.2, 3.2, 0.85, 0.85, 0.55, (0.12, 0.2, 0.17), 0.1, 0.2, 'hip', (0.07, 0.07, 0.08)),
    'render_cream': Style('render_cream', 'render', (0.66, 0.58, 0.42), 3.3, 3.4, 0.95, 0.8, 0.6, (0.7, 0.68, 0.62), 0.55, 0.3, 'hip', (0.23, 0.08, 0.05)),
    'render_terracotta': Style('render_terracotta', 'render', (0.55, 0.24, 0.13), 3.3, 3.4, 0.95, 0.8, 0.6, (0.7, 0.7, 0.66), 0.6, 0.3, 'hip', (0.23, 0.08, 0.05)),
    'render_blue': Style('render_blue', 'render', (0.33, 0.45, 0.52), 3.3, 3.4, 0.95, 0.8, 0.6, (0.72, 0.7, 0.66), 0.5, 0.25, 'hip', (0.09, 0.09, 0.1)),
    'stone': Style('stone', 'stone', (0.56, 0.5, 0.4), 3.6, 3.6, 0.95, 0.95, 0.7, (0.1, 0.1, 0.11), 0.0, 0.35, 'hip', (0.08, 0.08, 0.09)),
    'concrete': Style('concrete', 'concrete', (0.45, 0.44, 0.41), 3.4, 3.6, 0.35, 0.95, 0.6, (0.12, 0.13, 0.14), 0.0, 0.0, 'flat', (0.07, 0.07, 0.075), False),
}

#: The floors and bays of an opening's wall tile: the tile is :data:`TILE_BAYS` bays wide and one floor high.
TILE_BAYS = 2
#: How deep the glass sits behind the wall's face, in metres.
REVEAL = 0.22
#: The shopfront's opening: its height range on the ground floor.
SHOP_SILL, SHOP_HEAD = 0.45, 2.85


# --- the pieces ------------------------------------------------------------------------------------------------------

def quads(corners: np.ndarray, normal: np.ndarray | Sequence[float], uv: np.ndarray, tangent: Sequence[float] = (1.0, 0.0, 0.0)) -> Geometry:
    """One mesh of the quadrilaterals ``corners`` ``(N, 4, 3)`` taken in order round each, facing ``normal`` (a vector or one for each), with texture coordinates
    ``uv`` ``(N, 4, 2)``; each is wound to face its normal whichever way round its corners go."""
    corners = np.asarray(corners, 'f8').reshape(-1, 4, 3)
    count = len(corners)
    if count == 0:
        return Geometry(np.zeros((0, 3), 'f'), np.zeros((0, 3), 'f'), np.zeros((0, 2), 'f'), np.zeros((0, 4), 'f'), np.zeros(0, np.uint32))
    face = np.broadcast_to(np.asarray(normal, 'f8'), (count, 3))
    wound = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    flipped = np.sum(wound * face, axis=1) < 0.0
    base = (np.arange(count) * 4)[:, None]
    indices = (base + np.array([[0, 1, 2, 0, 2, 3]])).reshape(count, 6)
    indices[flipped] = indices[flipped][:, [0, 2, 1, 3, 5, 4]]
    tangents = np.broadcast_to(np.array([*tangent, 1.0], 'f'), (count * 4, 4))
    return Geometry(corners.reshape(-1, 3).astype('f'), np.repeat(face, 4, axis=0).astype('f'), np.asarray(uv, 'f').reshape(-1, 2), tangents.copy(),
                    indices.reshape(-1).astype(np.uint32))


def _rect_corners(x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, z: np.ndarray | float) -> np.ndarray:
    zs = np.broadcast_to(np.asarray(z, 'f8'), np.shape(x0))
    return np.stack([np.stack([x0, y0, zs], -1), np.stack([x1, y0, zs], -1), np.stack([x1, y1, zs], -1), np.stack([x0, y1, zs], -1)], axis=-2)


def _wall_uv(corners: np.ndarray, bay_tile: float, floor: float, top: float) -> np.ndarray:
    """Texture coordinates of ``corners`` in the wall's tile: u counts tiles along the wall, v counts floors down from ``top``."""
    return np.stack([corners[..., 0] / bay_tile, (top - corners[..., 1]) / floor], axis=-1)


def boxes(centres: np.ndarray, sizes: np.ndarray, repeat: float = 1.0) -> Geometry:
    """One mesh of the boxes of ``sizes`` (N, 3) centred on ``centres`` (N, 3), each face outward and its texture the metre over ``repeat`` from its own corner."""
    centres = np.asarray(centres, 'f8').reshape(-1, 3)
    sizes = np.broadcast_to(np.asarray(sizes, 'f8'), centres.shape)
    parts = []
    for axis in range(3):
        a, b = (axis + 1) % 3, (axis + 2) % 3
        for sign in (-1.0, 1.0):
            offset = np.zeros_like(centres)
            offset[:, axis] = sign * sizes[:, axis] / 2.0
            corners = np.zeros((len(centres), 4, 3))
            for k, (ua, ub) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
                corners[:, k] = centres + offset
                corners[:, k, a] += ua * sizes[:, a] / 2.0
                corners[:, k, b] += ub * sizes[:, b] / 2.0
            normal = np.zeros(3)
            normal[axis] = sign
            u_axis = a
            uv = np.stack([corners[..., u_axis], -corners[..., b if axis != 1 else 2]], axis=-1) / repeat
            parts.append(quads(corners, normal, uv, tangent=(1.0, 0.0, 0.0)))
    return merge(parts)


# --- maps ----------------------------------------------------------------------------------------------------------------

def wall_maps(style: Style, seed: int = 1, px_per_m: float = 48.0) -> Maps:
    """The wall of ``style`` over a tile :data:`TILE_BAYS` bays wide and one floor high: the surface alone, with a stain below where each bay's sill is and the
    streaks the weather leaves from the head down."""
    width, height = int(round(TILE_BAYS * style.bay * px_per_m)), int(round(style.floor * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    xs = (np.arange(width) + 0.5) / px_per_m
    ys = (np.arange(height) + 0.5) / px_per_m
    gx, gy = np.meshgrid(xs, ys)
    grain, medium = _grain(shape, 60, seed, octaves=3), _grain(shape, 6, seed + 1)
    colour = np.asarray(style.colour, 'f4')
    if style.wall == 'brick':
        course = style.floor / (2 * round(style.floor / 0.0762 / 2.0))
        across = style.bay * TILE_BAYS / round(style.bay * TILE_BAYS / 0.2133)
        row = np.floor(gy / course)
        u = gx / across + 0.5 * (row % 2)
        fx, fy = u - np.floor(u), gy / course - row
        mortar = (np.minimum(fx, 1 - fx) < 0.055) | (np.minimum(fy, 1 - fy) < 0.1)
        shades = rng.uniform(0.7, 1.28, (int(round(style.floor / course)) + 1, int(round(style.bay * TILE_BAYS / across)) + 2))
        shade = shades[row.astype(int) % shades.shape[0], np.floor(u).astype(int) % shades.shape[1]]
        base = np.where(mortar[..., None], np.array([0.46, 0.44, 0.4], 'f4') * (0.9 + 0.2 * grain)[..., None], colour * (shade * (0.8 + 0.35 * grain))[..., None])
        relief = np.where(mortar, 0.15, 0.75 + 0.15 * grain)
        rough = np.where(mortar, 0.95, 0.8)
    elif style.wall == 'stone':
        block = (0.9, 0.45)
        row = np.floor(gy / block[1])
        shifted = gx + (row % 2) * block[0] / 2.0
        joint = np.maximum(_smooth(0.016, 0.006, _wrapped_distance(shifted, block[0])), _smooth(0.016, 0.006, _wrapped_distance(gy, block[1])))
        tones = rng.uniform(0.85, 1.12, (int(style.floor / block[1]) + 2, int(style.bay * TILE_BAYS / block[0]) + 3))
        tone = tones[row.astype(int) % tones.shape[0], np.floor(shifted / block[0]).astype(int) % tones.shape[1]]
        base = colour * (tone * (0.82 + 0.2 * medium + 0.12 * grain))[..., None] * (1.0 - 0.6 * joint[..., None])
        relief = 0.55 + 0.3 * grain - 0.5 * joint
        rough = np.full(shape, 0.88, 'f4')
    elif style.wall == 'concrete':
        board = 0.6
        seam = _smooth(0.012, 0.003, _wrapped_distance(gy, board))
        tone = (0.82 + 0.3 * medium + 0.12 * grain) * rng.uniform(0.93, 1.07, int(style.floor / board) + 2)[np.floor(gy / board).astype(int)]
        base = colour * tone[..., None] * (1.0 - 0.3 * seam[..., None])
        relief = 0.55 + 0.3 * grain - 0.35 * seam
        rough = np.full(shape, 0.9, 'f4')
    else:
        cracks = _smooth(0.55, 0.62, _grain(shape, 18, seed + 7, octaves=2)) * _smooth(0.62, 0.55, _grain(shape, 18, seed + 7, octaves=2))
        base = colour * (0.86 + 0.22 * medium + 0.08 * grain)[..., None]
        base = base * (1.0 - 0.4 * (cracks * (_grain(shape, 4, seed + 8) > 0.55))[..., None])
        # patches where the render has come away and the wall shows through
        patch = _smooth(0.78, 0.86, _grain(shape, 7, seed + 9, octaves=3))
        base = base * (1.0 - patch[..., None]) + np.array([0.3, 0.12, 0.07], 'f4') * (0.7 + 0.5 * grain[..., None]) * patch[..., None]
        relief = 0.5 + 0.2 * grain - 0.25 * patch
        rough = np.full(shape, 0.9, 'f4')
    # a stain below each bay's sill: a dark tongue that runs down, and soot under the head
    sill = style.sill
    for k in range(TILE_BAYS):
        cx = (k + 0.5) * style.bay
        tongue = np.exp(-(((gx - cx) / (0.4 * (style.bay - 2 * style.margin) + 0.1)) ** 2)) * _smooth(sill + 0.1, sill - 0.5, style.floor - gy) * (0.4 + 0.6 * _grain(shape, 22, seed + 3 + k, octaves=2))
        base = base * (1.0 - 0.38 * np.clip(tongue, 0, 1)[..., None])
    streak = _smooth(0.6, 0.85, _grain(shape, 28, seed + 5, octaves=2)) * _smooth(0.0, 0.8, 1.0 - gy / style.floor)
    base = base * (1.0 - 0.28 * streak[..., None])
    return Maps(np.clip(base, 0.0, 1.0), np.asarray(rough, 'f4'), np.zeros(shape, 'f4'), np.clip(relief, 0.0, 1.0).astype('f4'))


def interior_atlas(seed: int = 3, cell: tuple[int, int] = (96, 128), columns: int = 4, rows: int = 2) -> Image.Image:
    """A picture of ``columns`` by ``rows`` rooms seen through a window, each ``cell`` pixels: a curtain, a blind, a plant on the sill, a lamp, shelves, a bare dark room."""
    rng = np.random.default_rng(seed)
    w, h = cell
    atlas = Image.new('RGB', (w * columns, h * rows), (10, 10, 12))
    kinds = ['curtain', 'blind', 'lamp', 'drape', 'plant', 'shelves', 'dark', 'sheer']
    for index in range(columns * rows):
        room = Image.new('RGB', cell, (18 + int(rng.integers(0, 14)), 18 + int(rng.integers(0, 12)), 22 + int(rng.integers(0, 12))))
        draw = ImageDraw.Draw(room)
        kind = kinds[index % len(kinds)]
        draw.rectangle((0, int(h * 0.82), w, h), fill=(30, 26, 24))
        if kind == 'curtain':
            for x in range(0, w // 3, 3):
                draw.line((x, 0, x, h), fill=(150 + int(rng.integers(0, 30)),) * 3)
                draw.line((w - 1 - x, 0, w - 1 - x, h), fill=(150 + int(rng.integers(0, 30)),) * 3)
        elif kind == 'blind':
            for y in range(0, int(h * 0.7), 4):
                draw.rectangle((0, y, w, y + 2), fill=(176, 170, 156))
        elif kind == 'lamp':
            draw.ellipse((w * 0.4, h * 0.25, w * 0.62, h * 0.45), fill=(255, 220, 150))
            draw.rectangle((w * 0.49, h * 0.45, w * 0.53, h * 0.8), fill=(60, 50, 40))
        elif kind == 'drape':
            for x in range(0, w, 4):
                draw.line((x, 0, x, h), fill=(150 + int(rng.integers(-30, 30)), 50, 40))
        elif kind == 'plant':
            draw.rectangle((0, 0, w, int(h * 0.82)), fill=(196, 198, 190))
            draw.ellipse((w * 0.3, h * 0.38, w * 0.7, h * 0.82), fill=(34, 74, 34))
            draw.rectangle((w * 0.4, h * 0.78, w * 0.6, h * 0.86), fill=(120, 60, 40))
        elif kind == 'shelves':
            for y in range(int(h * 0.15), int(h * 0.8), int(h * 0.2)):
                draw.line((0, y, w, y), fill=(70, 50, 30), width=2)
                x = 2
                while x < w - 6:
                    bw = int(rng.integers(4, 9))
                    draw.rectangle((x, y - int(rng.integers(8, 22)), x + bw, y - 2), fill=tuple(int(c) for c in rng.integers(40, 200, 3)))
                    x += bw + 1
        elif kind == 'sheer':
            draw.rectangle((0, 0, w, int(h * 0.82)), fill=(150, 154, 148))
        atlas.paste(room, ((index % columns) * w, (index // columns) * h))
    muted = np.asarray(atlas.filter(ImageFilter.GaussianBlur(0.6)), 'f4') * 0.62 + 6.0
    return Image.fromarray(np.clip(muted, 0, 255).astype('u1'), 'RGB')


def awning_image(colours: tuple[tuple[int, int, int], tuple[int, int, int]], stripes: int = 8, size: int = 128) -> Image.Image:
    """Canvas of ``stripes`` stripes alternating ``colours``, ``size`` pixels square, with the weave and a little fading."""
    rng = np.random.default_rng(len(colours[0]) + colours[0][0])
    arr = np.zeros((size, size, 3), 'f4')
    index = (np.arange(size) * stripes // size) % 2
    for k in (0, 1):
        arr[:, index == k] = np.asarray(colours[k], 'f4')
    weave = 0.93 + 0.07 * np.sin(np.arange(size) * 2.4)[None, :, None] * np.sin(np.arange(size) * 2.4)[:, None, None]
    arr = arr * weave * (0.9 + 0.1 * rng.random((size, size, 1)))
    return Image.fromarray(np.clip(arr, 0, 255).astype('u1'), 'RGB')


# --- the kit and the wall --------------------------------------------------------------------------------------------

@dataclass
class FacadeKit:
    """Geometry by material name, in the frame of the wall or roof being built."""

    parts: dict[str, list[Geometry]] = field(default_factory=dict)

    def add(self, material: str, geometry: Geometry) -> None:
        """Gather ``geometry`` under ``material``; an empty mesh is dropped."""
        if len(geometry.indices):
            self.parts.setdefault(material, []).append(geometry)


def _openings(style: Style, floors: int, length: float, shop: bool) -> tuple[np.ndarray, np.ndarray, int, float]:
    """The openings of a wall as ``(rects, floor_of_each, bays, bay_width)``: each ``(x0, y0, x1, y1)`` in the wall's frame."""
    bays = max(1, int(round(length / style.bay)))
    bw = length / bays
    rects, owner = [], []
    for f in range(floors):
        base = f * style.floor
        for b in range(bays):
            x0 = b * bw
            if f == 0 and shop:
                rects.append((x0 + 0.3, SHOP_SILL, x0 + bw - 0.3, SHOP_HEAD))
            else:
                rects.append((x0 + style.margin, base + style.sill, x0 + bw - style.margin, base + style.floor - style.head))
            owner.append(f)
    return np.asarray(rects, 'f8').reshape(-1, 4), np.asarray(owner), bays, bw


def build_wall(kit: FacadeKit, style: Style, length: float, floors: int, rng: np.random.Generator, *, shop: bool = True, detail: str = 'full') -> dict[str, int]:
    """Fill ``kit`` with a wall of ``length`` metres and ``floors`` floors of ``style``, in the wall's frame; the counts of what it has, by name.

    ``shop`` makes the ground floor a shopfront with a fascia over its glass; ``detail`` ``'full'`` adds frames, sills, shutters, balconies, awnings, pipes and signs
    and ``'mid'`` only the wall, the reveals, the glass and the cornice."""
    rects, owner, bays, bw = _openings(style, floors, length, shop)
    top = floors * style.floor
    _wall_strips(kit, style, rects, owner, bw, top, shop)
    _reveals(kit, style, rects)
    ground = (owner == 0) if shop else np.zeros(len(owner), bool)
    _glass(kit, rects, ground, rng)
    if detail == 'full':
        _frames(kit, style, rects, ground)
        _trim(kit, style, rects, owner, bays, bw, floors, rng, shop)
    _cornice(kit, style, length, top)
    return {'openings': len(rects), 'bays': bays}


def _wall_strips(kit: FacadeKit, style: Style, rects: np.ndarray, owner: np.ndarray, bw: float, top: float, shop: bool) -> None:
    """The wall as a strip beside, below and above each opening, so that the openings are open; the plinth under a shopfront is stone."""
    x0, y0, x1, y1 = rects.T
    floor_y = owner * style.floor
    cell_x0 = np.floor(x0 / bw + 1e-6) * bw
    cell_x1 = cell_x0 + bw
    ceiling = floor_y + style.floor
    tile = style.bay * TILE_BAYS
    wall_material = 'wall:%s' % style.name
    for a, b, c, d in ((cell_x0, floor_y, x0, ceiling), (x1, floor_y, cell_x1, ceiling), (x0, floor_y, x1, y0), (x0, y1, x1, ceiling)):
        corners = _rect_corners(a, b, c, d, 0.0)
        keep = ((c - a) > 1e-4) & ((d - b) > 1e-4)
        plinth = (b < 0.6) & (owner == 0) if shop else np.zeros(len(owner), bool)
        for material, chosen, extent in ((wall_material, keep & ~plinth, (tile, style.floor)), ('plinth', keep & plinth, (1.6, 1.6))):
            if chosen.any():
                kit.add(material, quads(corners[chosen], (0.0, 0.0, 1.0), _wall_uv(corners[chosen], extent[0], extent[1], top)))


def _reveals(kit: FacadeKit, style: Style, rects: np.ndarray) -> None:
    """The four inner faces of each opening, from the wall's face back to the glass, facing into the opening."""
    x0, y0, x1, y1 = rects.T
    back = -np.full_like(x0, REVEAL)
    flush = np.zeros_like(x0)
    left = np.stack([np.stack([x0, y0, flush], -1), np.stack([x0, y0, back], -1), np.stack([x0, y1, back], -1), np.stack([x0, y1, flush], -1)], axis=-2)
    right = left.copy()
    right[..., 0] = x1[:, None]
    bottom = np.stack([np.stack([x0, y0, flush], -1), np.stack([x1, y0, flush], -1), np.stack([x1, y0, back], -1), np.stack([x0, y0, back], -1)], axis=-2)
    head = bottom.copy()
    head[..., 1] = y1[:, None]
    material = 'sill' if style.stone_trim else 'wall:%s' % style.name
    for corners, normal in ((left, (1.0, 0.0, 0.0)), (right, (-1.0, 0.0, 0.0)), (bottom, (0.0, 1.0, 0.0)), (head, (0.0, -1.0, 0.0))):
        uv = np.stack([corners[..., 0] + corners[..., 2], corners[..., 1] + corners[..., 2]], axis=-1) * 0.8
        kit.add(material, quads(corners, normal, uv))


def _glass(kit: FacadeKit, rects: np.ndarray, ground: np.ndarray, rng: np.random.Generator) -> None:
    """The panes, set back at the reveal's depth: a picture of a room in an upper window and of the inside of a shop on the ground floor."""
    x0, y0, x1, y1 = rects.T
    glass = _rect_corners(x0, y0, x1, y1, -REVEAL)
    rooms = np.zeros((len(rects), 4, 2))
    for k, c in enumerate(rng.integers(0, 8, len(rects))):
        cx, cy = (c % 4) / 4.0, (c // 4) / 2.0
        rooms[k] = [[cx, cy + 0.5], [cx + 0.25, cy + 0.5], [cx + 0.25, cy], [cx, cy]]
    if ground.any():
        shop_uv = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]])
        kit.add('glass_shop', quads(glass[ground], (0.0, 0.0, 1.0), np.broadcast_to(shop_uv, (int(ground.sum()), 4, 2))))
    kit.add('glass_room', quads(glass[~ground], (0.0, 0.0, 1.0), rooms[~ground]))


def _frames(kit: FacadeKit, style: Style, rects: np.ndarray, ground: np.ndarray) -> None:
    """The window frames: flat bars at the glass, a stile each side, a rail top and bottom, a mullion up the middle of a wide window and a transom."""
    x0, y0, x1, y1 = rects.T
    w, h = x1 - x0, y1 - y0
    bar = 0.06
    z = -REVEAL + 0.03
    centres, sizes = [], []
    for k in range(len(rects)):
        cx, cy = 0.5 * (x0[k] + x1[k]), 0.5 * (y0[k] + y1[k])
        stiles = [(x0[k] + bar / 2, cy, bar, h[k]), (x1[k] - bar / 2, cy, bar, h[k]), (cx, y0[k] + bar / 2, w[k], bar), (cx, y1[k] - bar / 2, w[k], bar)]
        if w[k] > 1.0:
            stiles.append((cx, cy, bar * 0.8, h[k]))
        if not ground[k]:
            stiles.append((cx, y0[k] + h[k] * 0.68, w[k], bar * 0.8))
        for sx, sy, sw, sh in stiles:
            centres.append((sx, sy, z))
            sizes.append((sw, sh, 0.05))
    kit.add('frame:%s' % style.name, boxes(np.asarray(centres), np.asarray(sizes), 0.5))
    # a sill under each window, projecting; a lintel over each where the style has stone trim
    sills = np.stack([0.5 * (x0 + x1), y0 - 0.04, np.full(len(rects), 0.05)], axis=1)
    kit.add('sill', boxes(sills, np.stack([w + 0.3, np.full(len(rects), 0.08), np.full(len(rects), 0.2)], axis=1), 0.6))
    if style.stone_trim:
        lintels = np.stack([0.5 * (x0 + x1), y1 + 0.1, np.full(len(rects), 0.03)], axis=1)
        kit.add('sill', boxes(lintels, np.stack([w + 0.3, np.full(len(rects), 0.2), np.full(len(rects), 0.08)], axis=1), 0.6))


def _trim(kit: FacadeKit, style: Style, rects: np.ndarray, owner: np.ndarray, bays: int, bw: float, floors: int, rng: np.random.Generator, shop: bool) -> None:
    """What hangs on a wall: shutters, balconies with railings and laundry, awnings, air conditioners, a drainpipe at each end and fascia signs on the shops."""
    x0, y0, x1, y1 = rects.T
    centres, sizes, shutter_c, shutter_s = [], [], [], []
    cloth_c: dict[int, list[tuple[tuple[float, float, float], tuple[float, float, float]]]] = {}
    awnings = []
    for k in range(len(rects)):
        f = int(owner[k])
        if f == 0 and shop:
            continue
        w, h = x1[k] - x0[k], y1[k] - y0[k]
        cx, cy = 0.5 * (x0[k] + x1[k]), 0.5 * (y0[k] + y1[k])
        if rng.random() < style.shutters:
            leaf = min(w * 0.5, style.margin - 0.08)
            closed = rng.random() < 0.2
            for side in (-1.0, 1.0):
                if closed and side > 0:
                    shutter_c.append((cx + w * 0.25, cy, 0.04))
                    shutter_s.append((w * 0.5, h, 0.04))
                else:
                    shutter_c.append(((x0[k] - leaf / 2 - 0.03) if side < 0 else (x1[k] + leaf / 2 + 0.03), cy, 0.025))
                    shutter_s.append((leaf, h, 0.04))
        elif rng.random() < 0.05 and w > 0.8:
            centres.append((cx + w * 0.2, y0[k] - 0.3, 0.3))
            sizes.append((0.7, 0.5, 0.35))
        if f >= 1 and rng.random() < style.balconies:
            slab_w = w + 0.5
            for center, size in (((cx, y0[k] - 0.02, 0.55), (slab_w, 0.1, 1.1)),):
                centres.append(center)
                sizes.append(size)
            bars = int(slab_w / 0.16)
            for b in range(bars + 1):
                bx = cx - slab_w / 2 + b * slab_w / bars
                centres.append((bx, y0[k] + 0.5, 1.07))
                sizes.append((0.022, 1.0, 0.022))
            for side in (-1.0, 1.0):
                for z in np.linspace(0.07, 1.05, 6):
                    centres.append((cx + side * (slab_w / 2 - 0.011), y0[k] + 0.5, z))
                    sizes.append((0.022, 1.0, 0.022))
            centres.append((cx, y0[k] + 1.0, 1.07))
            sizes.append((slab_w, 0.04, 0.05))
            if rng.random() < 0.4:
                # a line of washing across the balcony's front, a few pieces hanging from it
                centres.append((cx, y0[k] + 1.85, 1.02))
                sizes.append((slab_w + 0.3, 0.012, 0.012))
                for piece in range(int(rng.integers(3, 7))):
                    px = cx - slab_w / 2 + (piece + 0.5) * slab_w / 6 + float(rng.uniform(-0.05, 0.05))
                    wide, long = float(rng.uniform(0.25, 0.5)), float(rng.uniform(0.35, 0.8))
                    cloth_c.setdefault(int(rng.integers(0, 5)), []).append(((px, y0[k] + 1.85 - long / 2, 1.02), (wide, long, 0.012)))
            for side in (-1.0, 1.0):
                centres.append((cx + side * (slab_w / 2 - 0.02), y0[k] + 1.0, 0.56))
                sizes.append((0.04, 0.04, 1.04))
        if f >= 1 and rng.random() < 0.18:
            awnings.append((cx, y1[k] + 0.05, w + 0.3, rng.integers(0, 4)))
    if centres:
        kit.add('metal_dark', boxes(np.asarray(centres), np.asarray(sizes), 0.4))
    for colour, pieces in cloth_c.items():
        kit.add('cloth:%d' % colour, boxes(np.array([c for c, _ in pieces]), np.array([sz for _, sz in pieces]), 1.0))
    if shutter_c:
        kit.add('shutter', boxes(np.asarray(shutter_c), np.asarray(shutter_s), 0.5))
    for cx, y, w, tint in awnings:
        _awning(kit, cx, y, w, 1.0, 0.9, int(tint))
    # the shopfronts: a fascia board with a name, an awning over some, and a downpipe at each end of the wall
    if shop:
        for b in range(bays):
            if rng.random() < 0.8:
                kit.add('fascia:%d' % int(rng.integers(0, 8)), boxes(np.array([[(b + 0.5) * bw, 3.1, 0.12]]), np.array([[bw - 0.5, 0.65, 0.22]]), 1.0))
            if rng.random() < 0.3:
                _awning(kit, (b + 0.5) * bw, 2.95, bw - 0.4, 1.5, 0.8, int(rng.integers(0, 4)))
    top = floors * style.floor
    for x in (0.12, bays * bw - 0.12):
        kit.add('metal_dark', boxes(np.array([[x, top / 2.0, 0.07]]), np.array([[0.1, top, 0.1]]), 0.4))
    for y in np.arange(1.0, top, 2.0):
        for x in (0.12, bays * bw - 0.12):
            kit.add('metal_dark', boxes(np.array([[x, y, 0.04]]), np.array([[0.16, 0.05, 0.04]]), 0.4))


def _awning(kit: FacadeKit, x: float, y: float, width: float, drop: float, project: float, colour: int) -> None:
    """A sloped canvas awning of ``width`` over ``x``, from ``y`` on the wall dropping ``drop`` to ``project`` out from it, with a valance and two triangular sides."""
    half = width / 2.0
    slope = np.array([[[x - half, y, 0.0], [x + half, y, 0.0], [x + half, y - drop, project], [x - half, y - drop, project]]])
    normal = np.array([0.0, project, drop])
    normal = normal / np.linalg.norm(normal)
    stripes = np.array([[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]])
    name = 'awning:%d' % colour
    kit.add(name, quads(slope, normal, stripes))
    valance = np.array([[[x - half, y - drop, project], [x + half, y - drop, project], [x + half, y - drop - 0.2, project], [x - half, y - drop - 0.2, project]]])
    kit.add(name, quads(valance, (0.0, 0.0, 1.0), stripes))
    for side in (-1.0, 1.0):
        tri = np.array([[[x + side * half, y, 0.0], [x + side * half, y - drop, project], [x + side * half, y - drop, project], [x + side * half, y - drop - 0.2, project]]])
        kit.add(name, quads(tri[:, [0, 1, 3, 3]], (side, 0.0, 0.0), np.array([[[0.0, 0.0], [1.0, 0.5], [1.0, 1.0], [1.0, 1.0]]])))


def _cornice(kit: FacadeKit, style: Style, length: float, top: float) -> None:
    """The head of the wall: a frieze band, a cornice that projects, and where the roof is flat a parapet above it."""
    kit.add('sill', boxes(np.array([[length / 2, top - 0.15, 0.04]]), np.array([[length + 0.1, 0.3, 0.08]]), 0.6))
    kit.add('sill', boxes(np.array([[length / 2, top + 0.02, 0.2]]), np.array([[length + 0.3, 0.16, 0.5]]), 0.6))
    if style.roof == 'flat':
        kit.add('wall:%s' % style.name, boxes(np.array([[length / 2, top + 0.45, 0.0]]), np.array([[length + 0.2, 0.7, 0.3]]), 1.0))


def plain_wall(kit: FacadeKit, style: Style, length: float, floors: int) -> None:
    """A wall of ``length`` by ``floors`` floors of ``style`` with nothing in it, for a side no one looks at."""
    top = floors * style.floor
    corners = _rect_corners(np.array([0.0]), np.array([0.0]), np.array([length]), np.array([top]), 0.0)
    kit.add('wall:%s' % style.name, quads(corners, (0.0, 0.0, 1.0), _wall_uv(corners, style.bay * TILE_BAYS, style.floor, top)))
    _cornice(kit, style, length, top)


# --- roofs -----------------------------------------------------------------------------------------------------------

def _hip(width: float, depth: float, base: float, rise: float, overhang: float = 0.35) -> Geometry:
    """A hipped roof over a ``width`` by ``depth`` plan standing on height ``base``, rising ``rise`` to a ridge along the longer side; tile texture the metre."""
    w, d = width / 2.0 + overhang, depth / 2.0 + overhang
    long_x = width >= depth
    slope_rise = rise
    ridge = abs(width - depth) / 2.0
    if long_x:
        corners = [(-w, -d), (w, -d), (w, d), (-w, d)]
        apex = [(-ridge, 0.0), (ridge, 0.0)]
        faces = [[corners[0], corners[1], apex[1], apex[0]], [corners[2], corners[3], apex[0], apex[1]], [corners[3], corners[0], apex[0], apex[0]], [corners[1], corners[2], apex[1], apex[1]]]
    else:
        corners = [(-w, -d), (w, -d), (w, d), (-w, d)]
        apex = [(0.0, -ridge), (0.0, ridge)]
        faces = [[corners[3], corners[0], apex[0], apex[1]], [corners[1], corners[2], apex[1], apex[0]], [corners[0], corners[1], apex[0], apex[0]], [corners[2], corners[3], apex[1], apex[1]]]
    parts = []
    for face in faces:
        points = np.array([[p[0], base if k < 2 else base + slope_rise, p[1]] for k, p in enumerate(face)])
        normal = np.cross(points[1] - points[0], points[3] - points[0]) if not np.allclose(points[2], points[3]) else np.cross(points[1] - points[0], points[2] - points[0])
        norm = np.linalg.norm(normal)
        if norm < 1e-9:
            continue
        normal = normal / norm
        if normal[1] < 0.0:
            normal = -normal
        uv = np.stack([points[:, 0] + points[:, 2], points[:, 1] * 1.4 + points[:, 2] * 0.3 + points[:, 0] * 0.0], axis=1) / 1.0
        parts.append(quads(points[None], normal, uv[None]))
    return merge(parts)


def build_roof(kit: FacadeKit, style: Style, width: float, depth: float, base: float, rng: np.random.Generator) -> None:
    """The roof of a building of ``width`` by ``depth`` metres on top at height ``base``, centred on the origin of the kit: a hipped tile roof with chimneys and
    a dormer, or a flat one with a parapet, a plant room, tanks on legs, aerials and a skylight."""
    if style.roof == 'hip':
        rise = min(width, depth) * 0.3
        kit.add('roof_tile:%s' % style.name, _hip(width, depth, base, rise))
        for _ in range(1 + int(rng.integers(0, 3))):
            x = float(rng.uniform(-0.4, 0.4)) * width
            z = float(rng.uniform(-0.25, 0.25)) * depth
            height = 1.4 + 0.7 * float(rng.random())
            low = base + rise * 0.55
            kit.add('chimney', boxes(np.array([[x, low + height / 2.0, z]]), np.array([[0.7, height, 0.7]]), 0.5))
            kit.add('chimney', boxes(np.array([[x, low + height + 0.05, z]]), np.array([[0.9, 0.1, 0.9]]), 0.5))
            for dx in (-0.2, 0.2):
                kit.add('pot', boxes(np.array([[x + dx, low + height + 0.3, z]]), np.array([[0.22, 0.4, 0.22]]), 0.3))
    else:
        kit.add('roof_flat', boxes(np.array([[0.0, base - 0.05, 0.0]]), np.array([[width + 0.2, 0.1, depth + 0.2]]), 2.0))
        if width * depth > 150.0:
            kit.add('plant', boxes(np.array([[float(rng.uniform(-0.2, 0.2)) * width, base + 1.3, 0.0]]), np.array([[width * 0.25, 2.6, depth * 0.25]]), 1.5))
        for _ in range(2 + int(rng.integers(0, 3))):
            x, z = float(rng.uniform(-0.4, 0.4)) * width, float(rng.uniform(-0.4, 0.4)) * depth
            kit.add('metal_light', boxes(np.array([[x, base + 0.6, z]]), np.array([[2.0, 1.2, 1.4]]), 0.6))
        x, z = float(rng.uniform(-0.3, 0.3)) * width, float(rng.uniform(-0.3, 0.3)) * depth
        legs = np.array([[x + dx, base + 1.2, z + dz] for dx in (-0.8, 0.8) for dz in (-0.8, 0.8)])
        kit.add('metal_dark', boxes(legs, np.tile([[0.12, 2.4, 0.12]], (4, 1)), 0.4))
        kit.add('tank', boxes(np.array([[x, base + 3.1, z]]), np.array([[2.0, 1.4, 2.0]]), 1.0))
        for _ in range(3):
            ax, az = float(rng.uniform(-0.45, 0.45)) * width, float(rng.uniform(-0.45, 0.45)) * depth
            kit.add('metal_light', boxes(np.array([[ax, base + 2.2, az]]), np.array([[0.04, 4.4, 0.04]]), 0.4))
            kit.add('metal_light', boxes(np.array([[ax, base + 3.8, az], [ax, base + 3.2, az]]), np.array([[1.2, 0.03, 0.03], [0.9, 0.03, 0.03]]), 0.4))
