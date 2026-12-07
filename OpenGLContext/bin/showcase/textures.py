"""The showcase's own maps: weathered concrete and asphalt, window grids, a price board.  NumPy and Pillow, no GL.

Each ground map covers a patch of known size in metres, so a joint is a few centimetres wide wherever it falls, and a patch is
made for the place it lies: stains, tyre marks, cracks and repairs are drawn into it rather than tiled over it.  The maps are
:class:`~OpenGLContext.scenegraph.surfaces.Maps`, the same arrays the engine's own procedural surfaces make.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import NamedTuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.surfaces import Maps

__all__ = ['Features', 'asphalt_road', 'kerb_painted', 'concrete_apron', 'concrete_plain', 'grimy_wall', 'painted_sign', 'price_board', 'shop_interior', 'tower_windows',
           'tyre_rubber', 'facade']


def _mask(size: tuple[int, int], draw: Callable[[ImageDraw.ImageDraw], None], blur: float = 0.0) -> np.ndarray:
    """A float mask of ``size`` (width, height) painted by ``draw(ImageDraw)``, blurred by ``blur`` pixels."""
    image = Image.new('L', size, 0)
    draw(ImageDraw.Draw(image))
    if blur > 0.0:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(image, 'f4') / 255.0


class Features(NamedTuple):
    """What is drawn into a patch of apron at known places, in metres from the patch's corner (across, down)."""

    #: Oil under something parked or a pump: (x, y, radius).
    oil: tuple[tuple[float, float, float], ...] = ()
    #: Tyre marks as arcs of a circle: (centre x, centre y, radius, start degrees, span degrees).
    arcs: tuple[tuple[float, float, float, float, float], ...] = ()
    #: Wet edges: a dark ring where a puddle meets the surface: (x, y, radius of the puddle).
    rings: tuple[tuple[float, float, float], ...] = ()
    #: Parking bays: (x, y of the back, length, width, count), each separated by a painted line; an arrow in each bay when ``arrows``.
    bays: tuple[tuple[float, float, float, float, int], ...] = ()
    arrows: bool = False
    #: Streaks left by a drain's water: (x, y start, length).
    streaks: tuple[tuple[float, float, float], ...] = ()


def _rectangle(size: tuple[int, int], box: tuple[float, float, float, float], blur: float = 1.0) -> np.ndarray:
    """A float mask of ``size`` (width, height) that is 1 inside ``box`` (x0, y0, x1, y1), blurred by ``blur`` pixels."""
    return _mask(size, lambda draw: draw.rectangle(box, fill=255), blur)


def _grain(shape: tuple[int, int], cells: int, seed: int, octaves: int = 4) -> np.ndarray:
    """Tileable fractal noise over ``shape`` (rows, columns): square noise stretched to the shape."""
    rows, columns = shape
    side = max(rows, columns)
    field = surfaces.fbm(side, cells, seed, octaves)
    return np.asarray(field[:rows, :columns], 'f4')


def _smooth(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _walk(rng: np.random.Generator, start: tuple[float, float], steps: int, step: float, wander: float,
          heading: float | None = None) -> list[tuple[float, float]]:
    """A crack: a random walk of ``steps`` segments of length ``step`` that bends by up to ``wander`` radians."""
    angle = rng.random() * 2.0 * math.pi if heading is None else heading
    x, y = start
    points = [(x, y)]
    for _ in range(steps):
        angle += (rng.random() - 0.5) * 2.0 * wander
        x, y = x + math.cos(angle) * step, y + math.sin(angle) * step
        points.append((x, y))
    return points


def _sweeps(shape: tuple[int, int], seed: int, metre: float) -> np.ndarray:
    """Broom marks as a height field from -1 to 1: ridges about a centimetre apart that run along the columns, each row a height of its own
    that comes and goes along the row, so the lines are not ruled."""
    rows, columns = shape
    rng = np.random.default_rng(seed)
    pitch = max(1.0, 0.012 * metre)
    ridge = rng.random(int(rows / pitch) + 2).astype('f4')
    lines = np.interp(np.arange(rows) / pitch, np.arange(len(ridge)), ridge)[:, None] - 0.5
    along = _grain((rows, columns), 8, seed + 1, octaves=2)
    return np.asarray(lines * 2.0 * _smooth(0.35, 0.65, along), 'f4')


def concrete_plain(size: int = 512, seed: int = 3, colour: Sequence[float] = (0.34, 0.335, 0.32)) -> Maps:
    """Pale mottled concrete with aggregate, for kerbs, bases and walls; tileable."""
    mottle = surfaces.fbm(size, 5, seed)
    medium = surfaces.fbm(size, 18, seed + 1)
    fine = surfaces.fbm(size, 80, seed + 2, octaves=2)
    rng = np.random.default_rng(seed)
    specks = rng.random((size, size)).astype('f4')
    tone = 0.72 + 0.34 * mottle + 0.18 * medium + 0.1 * fine + 0.12 * (specks > 0.97) - 0.1 * (specks < 0.02)
    base = np.clip(np.asarray(colour, 'f4') * tone[..., None], 0.0, 1.0)
    return Maps(base, np.clip(0.88 + 0.1 * fine - 0.08 * (specks > 0.97), 0.0, 1.0), np.zeros((size, size)), np.clip(0.45 + 0.4 * fine + 0.15 * (specks > 0.97), 0.0, 1.0))


def concrete_apron(extent: tuple[float, float] = (8.0, 8.0), px_per_m: float = 192.0, seed: int = 1, *, slab: float = 4.0,
                   features: Features | None = None, wear: float = 1.0, stains: int = 6, cracks: int = 5, patches: int = 1, tyre_marks: int = 3,
                   colour: Sequence[float] = (0.34, 0.335, 0.32)) -> Maps:
    """A concrete apron patch of ``extent`` metres (across, down): slabs of ``slab`` metres with joints, and by ``wear`` (0 to 2)
    oil stains, tyre marks, cracks and a repair, each placed by the seed."""
    width, height = int(extent[0] * px_per_m), int(extent[1] * px_per_m)
    rng = np.random.default_rng(seed)
    shape = (height, width)
    metre = px_per_m
    mottle = _grain(shape, 6, seed)
    medium = _grain(shape, 22, seed + 1)
    fine = _grain(shape, 90, seed + 2, octaves=3)
    grit = rng.random(shape).astype('f4')
    tone = 0.7 + 0.36 * mottle + 0.2 * medium + 0.12 * fine + 0.1 * (grit > 0.965) - 0.09 * (grit < 0.025)
    warm = _grain(shape, 3, seed + 9)
    base = np.clip(np.asarray(colour, 'f4') * tone[..., None] * (0.96 + 0.08 * warm[..., None] * np.array([1.05, 1.0, 0.92])), 0.0, 1.0)
    # Concrete is rough at the scale of its aggregate whatever the light on it, so the roughness stays high and varies by the grain; the
    # little polish that traffic gives is a patch, not a sheet.
    roughness = np.clip(0.9 + 0.1 * fine - 0.05 * medium - 0.12 * _smooth(0.5, 0.8, _grain(shape, 3, seed + 11, octaves=2)) + 0.06 * _smooth(0.55, 0.9, _grain(shape, 5, seed + 12, octaves=2))
                        - 0.1 * (grit > 0.965), 0.0, 1.0)
    # the finishing broom drew fine ridges across the slab, each row of them its own height and fading in and out along its length
    sweeps = _sweeps(shape, seed + 21, metre)
    relief = 0.42 + 0.36 * fine + 0.1 * medium + 0.1 * (grit > 0.965) + 0.16 * sweeps

    # expansion joints between slabs: a dark gap a couple of centimetres wide with a lip each side
    xs = (np.arange(width) + 0.5) / metre
    ys = (np.arange(height) + 0.5) / metre
    gap_x = np.abs(((xs + slab / 2.0) % slab) - slab / 2.0)
    gap_y = np.abs(((ys + slab / 2.0) % slab) - slab / 2.0)
    joint = np.maximum(_smooth(0.022, 0.008, gap_x)[None, :], _smooth(0.022, 0.008, gap_y)[:, None])
    # the joint sealant is patchy: some runs of it have lifted, and show the dark gap
    patchy = _grain(shape, 14, seed + 4, octaves=2)
    joint_dark = joint * (0.45 + 0.55 * _smooth(0.35, 0.7, patchy))
    lip = np.maximum(_smooth(0.05, 0.022, gap_x)[None, :], _smooth(0.05, 0.022, gap_y)[:, None]) - joint
    base = base * (1.0 - 0.8 * joint_dark[..., None]) * (1.0 - 0.06 * lip[..., None])
    relief = relief - 0.45 * joint - 0.05 * lip

    amount = float(np.clip(wear, 0.0, 2.0))
    # tyre marks: arcs of dark rubber, broken up by noise
    def arcs(draw: ImageDraw.ImageDraw) -> None:
        for _ in range(int(round(tyre_marks * amount))):
            cx, cy = rng.random() * width, rng.random() * height
            radius = (3.0 + rng.random() * 6.0) * metre
            start = rng.random() * 360.0
            span = 40.0 + rng.random() * 70.0
            for offset in (-0.8 * metre / 2.0, 0.8 * metre / 2.0):
                box = (cx - radius + offset, cy - radius + offset, cx + radius + offset, cy + radius + offset)
                draw.arc(box, start, start + span, fill=int(150 + rng.random() * 100), width=max(2, int(0.14 * metre)))
    marks = _mask((width, height), arcs, blur=2.2) * _smooth(0.3, 0.62, _grain(shape, 60, seed + 5, octaves=3))
    base = base * (1.0 - 0.5 * marks[..., None])
    roughness = roughness - 0.18 * marks

    # oil: dark glossy blots with a halo, as a threshold of noise inside a falloff
    oil = np.zeros(shape, 'f4')
    for _ in range(int(round(stains * amount))):
        cx, cy = rng.random() * width, rng.random() * height
        radius = (0.12 + rng.random() * 0.5) * metre
        yy, xx = np.ogrid[max(0, int(cy - 3 * radius)):min(height, int(cy + 3 * radius)),
                          max(0, int(cx - 3 * radius)):min(width, int(cx + 3 * radius))]
        warp = 0.35 + 1.3 * medium[yy, xx]
        falloff = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (radius * radius * warp)))
        rough = fine[yy, xx] * 0.6 + medium[yy, xx] * 0.4
        oil[yy, xx] = np.maximum(oil[yy, xx], _smooth(0.15, 0.7, falloff * (0.5 + rough)) * (0.35 + 0.5 * rng.random()))
    base = base * (1.0 - 0.4 * oil[..., None])
    roughness = roughness * (1.0 - 0.45 * oil)

    # cracks, one with a few branches; sealed repairs show as lighter lines
    def cracking(draw: ImageDraw.ImageDraw) -> None:
        for _ in range(int(round(cracks * amount))):
            start = (rng.random() * width, rng.random() * height)
            trunk = _walk(rng, start, int(40 + rng.random() * 60), 0.05 * metre, 0.5)
            draw.line(trunk, fill=255, width=max(1, int(0.012 * metre)))
            for _ in range(3):
                at = trunk[int(rng.random() * len(trunk))]
                draw.line(_walk(rng, at, int(8 + rng.random() * 18), 0.04 * metre, 0.6), fill=200, width=max(1, int(0.008 * metre)))
    crack = _mask((width, height), cracking, blur=0.8)
    base = base * (1.0 - 0.75 * crack[..., None])
    relief = relief - 0.4 * crack

    # a repair patch: a rectangle of newer concrete, its edge cut and sealed
    for _ in range(int(round(patches * amount))):
        pw, ph = (0.9 + rng.random()) * metre, (0.6 + rng.random() * 0.8) * metre
        x0, y0 = rng.random() * (width - pw), rng.random() * (height - ph)

        inside = _rectangle((width, height), (x0, y0, x0 + pw, y0 + ph))
        inset = 0.03 * metre
        outline = np.clip(inside - _rectangle((width, height), (x0 + inset, y0 + inset, x0 + pw - inset, y0 + ph - inset)), 0.0, 1.0)
        base = base * (1.0 + 0.1 * inside[..., None]) * (1.0 - 0.7 * outline[..., None])
        relief = relief + 0.08 * inside - 0.3 * outline
        roughness = roughness + 0.03 * inside

    if features is not None:
        base, roughness, relief = _apply_features(features, base, roughness, relief, (width, height), metre, medium, fine, rng)

    # the surface worn smooth and a little paler along where people walk: low-frequency polish
    polish = _smooth(0.55, 0.85, _grain(shape, 4, seed + 7, octaves=2)) * 0.5 * amount
    roughness = roughness - 0.1 * polish
    return Maps(np.clip(base, 0.0, 1.0), np.clip(roughness, 0.4, 1.0), np.zeros(shape), np.clip(relief, 0.0, 1.0))


def _apply_features(features: Features, base: np.ndarray, roughness: np.ndarray, relief: np.ndarray, size: tuple[int, int], metre: float,
                    medium: np.ndarray, fine: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Draw ``features`` into the maps: oil blots, tyre-mark arcs, dark rings round puddles, painted bays with arrows and drain streaks."""
    width, height = size
    shape = (height, width)
    oil = np.zeros(shape, 'f4')
    for x, y, radius in features.oil:
        cx, cy, r = x * metre, y * metre, radius * metre
        low_y, high_y = max(0, int(cy - 2.5 * r)), min(height, int(cy + 2.5 * r))
        low_x, high_x = max(0, int(cx - 2.5 * r)), min(width, int(cx + 2.5 * r))
        if low_y >= high_y or low_x >= high_x:
            continue
        yy, xx = np.ogrid[low_y:high_y, low_x:high_x]
        warp = 0.4 + 1.2 * medium[low_y:high_y, low_x:high_x]
        falloff = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (r * r * warp)))
        oil[low_y:high_y, low_x:high_x] = np.maximum(oil[low_y:high_y, low_x:high_x], _smooth(0.1, 0.6, falloff * (0.6 + fine[low_y:high_y, low_x:high_x])))
    base = base * (1.0 - 0.8 * oil[..., None])
    roughness = roughness * (1.0 - 0.6 * oil)

    def arcs(draw: ImageDraw.ImageDraw) -> None:
        for x, y, radius, start, span in features.arcs:
            cx, cy, r = x * metre, y * metre, radius * metre
            for offset in (-0.8 * metre / 2.0, 0.8 * metre / 2.0):
                draw.arc((cx - r + offset, cy - r + offset, cx + r + offset, cy + r + offset), start, start + span, fill=int(170 + rng.random() * 70), width=max(2, int(0.16 * metre)))
    marks = _mask((width, height), arcs, blur=2.4) * _smooth(0.25, 0.6, _grain(shape, 70, 5, octaves=3))
    base = base * (1.0 - 0.8 * marks[..., None])
    roughness = roughness - 0.25 * marks

    def rings(draw: ImageDraw.ImageDraw) -> None:
        for x, y, radius in features.rings:
            cx, cy, r = x * metre, y * metre, radius * metre
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=255, width=max(3, int(0.12 * metre)))
    wet = _mask((width, height), rings, blur=0.07 * metre)
    base = base * (1.0 - 0.38 * wet[..., None])
    roughness = roughness - 0.15 * wet

    def paint(draw: ImageDraw.ImageDraw) -> None:
        for x, y, length, bay, count in features.bays:
            for k in range(count + 1):
                lx = (x + k * bay) * metre
                draw.rectangle((lx - 0.05 * metre, y * metre, lx + 0.05 * metre, (y + length) * metre), fill=255)
            draw.rectangle((x * metre, y * metre - 0.05 * metre, (x + count * bay) * metre, y * metre + 0.05 * metre), fill=255)
            if features.arrows:
                for k in range(count):
                    cx, top = (x + (k + 0.5) * bay) * metre, (y + 0.35 * length) * metre
                    draw.rectangle((cx - 0.06 * metre, top, cx + 0.06 * metre, top + 1.4 * metre), fill=255)
                    draw.polygon([(cx - 0.3 * metre, top + 1.4 * metre), (cx + 0.3 * metre, top + 1.4 * metre), (cx, top + 2.0 * metre)], fill=255)
    painted = _mask((width, height), paint, blur=0.8) * _smooth(0.2, 0.7, _grain(shape, 50, 9, octaves=3)) * 0.9
    base = base * (1.0 - painted[..., None]) + np.array([0.5, 0.5, 0.45], 'f4') * painted[..., None]
    roughness = roughness * (1.0 - painted) + 0.6 * painted

    def streaks(draw: ImageDraw.ImageDraw) -> None:
        for x, y, length in features.streaks:
            for _ in range(5):
                dx = (rng.random() - 0.5) * 0.5
                draw.line([(x + dx) * metre, y * metre, (x + dx + (rng.random() - 0.5) * 0.3) * metre, (y + length) * metre], fill=int(120 + rng.random() * 100), width=max(2, int(0.05 * metre)))
    runs = _mask((width, height), streaks, blur=2.0)
    base = base * (1.0 - 0.3 * runs[..., None])
    return base, roughness, relief


def asphalt_road(length: float = 32.0, width: float = 9.0, px_per_m: float = 64.0, seed: int = 11, *, x0: float = 0.0,
                 dash: tuple[float, float] = (3.0, 6.0), crosswalks: Sequence[float] = (), manholes: Sequence[tuple[float, float]] = (),
                 lanes: int = 2, arrows: Sequence[tuple[float, float]] = (), chips: float = 0.2, tone: float = 1.0) -> Maps:
    """A road patch ``length`` metres along (columns) and ``width`` across (rows), whose first column is at world ``x0``.

    The centre line is dashed by ``dash`` (paint, gap) in world x so patches laid end to end continue it; ``crosswalks`` are the
    world x of zebra crossings, ``manholes`` the (x, across) of covers, ``arrows`` the (x, across) of turn arrows.  Wheel tracks
    are polished, with patches, tar sealant and cracks, and the paint is worn.  ``chips`` is the brightness of the pale stones in the surface and ``tone`` a multiple of the surface's grey, for asphalt the sun has bleached.
    """
    w, h = int(length * px_per_m), int(width * px_per_m)
    shape = (h, w)
    metre = px_per_m
    rng = np.random.default_rng(abs(seed + int(x0)))
    chip = _grain(shape, 40, seed, octaves=3)
    wear = _grain(shape, 7, seed + 2, octaves=3)
    stones = rng.random(shape).astype('f4')
    shade = tone * (0.062 + 0.04 * chip + 0.03 * wear) + chips * (stones > 0.972) + 0.3 * chips * (stones > 0.99)
    base = np.clip(shade[..., None] * np.array([1.0, 1.0, 1.05], 'f4'), 0.0, 1.0)
    roughness = np.clip(0.52 + 0.08 * chip - 0.1 * (stones > 0.972), 0.0, 1.0)
    relief = np.clip(0.4 + 0.35 * chip + 0.25 * (stones > 0.972), 0.0, 1.0)

    ys = (np.arange(h) + 0.5) / metre
    xs = (np.arange(w) + 0.5) / metre + x0
    lane_width = width / lanes
    # wheel tracks: two polished bands in each lane, darker with rubber and oil
    track = np.zeros(shape, 'f4')
    for lane in range(lanes):
        centre = (lane + 0.5) * lane_width
        for side in (-0.8, 0.8):
            track = np.maximum(track, np.exp(-(((ys - centre - side) / 0.32) ** 2))[:, None])
    track = track * (0.55 + 0.45 * _smooth(0.3, 0.7, _grain(shape, 9, seed + 6)))
    base = base * (1.0 + 0.1 * track[..., None])
    roughness = roughness - 0.12 * track

    # tar snakes and patches
    def repairs(draw: ImageDraw.ImageDraw) -> None:
        for _ in range(7):
            start = (rng.random() * w, rng.random() * h)
            draw.line(_walk(rng, start, int(50 + rng.random() * 100), 0.06 * metre, 0.35), fill=255, width=max(2, int(0.035 * metre)))
    tar = _mask((w, h), repairs, blur=1.0)
    base = base * (1.0 - 0.5 * tar[..., None])
    roughness = roughness - 0.25 * tar
    for _ in range(3):
        pw, ph = (1.2 + rng.random() * 2.0) * metre, (0.8 + rng.random()) * metre
        px, py = rng.random() * (w - pw), rng.random() * (h - ph)
        inside = _rectangle((w, h), (px, py, px + pw, py + ph))
        edge = np.clip(inside - _rectangle((w, h), (px + 3, py + 3, px + pw - 3, py + ph - 3)), 0, 1)
        base = base * (1.0 - 0.18 * inside[..., None]) * (1.0 - 0.5 * edge[..., None])
        roughness = roughness - 0.06 * inside - 0.3 * edge

    # paint: worn by traffic, the wheel tracks having rubbed it most
    paint = np.zeros(shape, 'f4')
    period = dash[0] + dash[1]
    along = (xs % period) < dash[0]
    centre_line = np.exp(-(((ys - width / 2.0) / 0.075) ** 2)) > 0.5
    paint = np.maximum(paint, (centre_line[:, None] & along[None, :]).astype('f4') * 0.95)
    for edge_y in (0.35, width - 0.35):
        paint = np.maximum(paint, (np.abs(ys - edge_y) < 0.07)[:, None].astype('f4') * np.ones(w, 'f4')[None, :] * 0.9)
    for cross in crosswalks:
        in_cross = ((xs > cross) & (xs < cross + 3.2))[None, :]
        bars = ((ys % 0.9) < 0.45)[:, None] & (ys > 0.6)[:, None] & (ys < width - 0.6)[:, None]
        paint = np.maximum(paint, (bars & in_cross).astype('f4') * 0.95)
    for ax, ay in arrows:
        def shaft(draw: ImageDraw.ImageDraw, ax: float = ax, ay: float = ay) -> None:
            cx, cy = (ax - x0) * metre, ay * metre
            draw.rectangle((cx - 0.9 * metre, cy - 0.11 * metre, cx + 0.5 * metre, cy + 0.11 * metre), fill=255)
            draw.polygon([(cx + 0.5 * metre, cy - 0.45 * metre), (cx + 1.5 * metre, cy), (cx + 0.5 * metre, cy + 0.45 * metre)], fill=255)
        paint = np.maximum(paint, _mask((w, h), shaft, blur=0.6) * 0.95)
    rub = _smooth(0.25, 0.75, _grain(shape, 55, seed + 8, octaves=3) * 0.6 + wear * 0.3) * (1.0 - 0.45 * track)
    paint = paint * rub
    paint_colour = np.array([0.55, 0.54, 0.46], 'f4')
    base = base * (1.0 - paint[..., None]) + paint_colour * paint[..., None]
    roughness = roughness * (1.0 - paint) + 0.6 * paint
    relief = relief + 0.04 * paint

    # manhole covers: a disc of iron with a diamond pattern, a dark ring of gap round it
    for mx, my in manholes:
        cx, cy = (mx - x0) * metre, my * metre
        radius = 0.38 * metre
        yy, xx = np.ogrid[:h, :w]
        distance = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        cover = distance < radius
        ring = (distance > radius) & (distance < radius + 0.025 * metre)
        pattern = (((xx - cx) + (yy - cy)) // (0.05 * metre)).astype(int) % 2
        iron = np.array([0.045, 0.043, 0.04], 'f4') * (0.8 + 0.4 * pattern[..., None])
        base = np.where(cover[..., None], iron, base)
        base = np.where(ring[..., None], base * 0.2, base)
        roughness = np.where(cover, 0.5 - 0.1 * pattern, roughness)
        relief = np.where(cover, 0.55 + 0.1 * pattern, relief)
        relief = np.where(ring, 0.0, relief)
    return Maps(np.clip(base, 0.0, 1.0), np.clip(roughness, 0.2, 1.0), np.zeros(shape), relief)


def grimy_wall(base: Sequence[float] = (0.55, 0.5, 0.42), size: int = 512, seed: int = 21, courses: int = 0) -> Maps:
    """A painted render wall, tileable: dirt streaks running down from the top, a darker foot, hairline cracks and patches.

    ``courses`` > 0 cuts that many horizontal shadow lines (a lapped board or a block coursing).
    """
    plaster = surfaces.plaster(size, colour=tuple(base), seed=seed)
    streak_x = surfaces.fbm(size, 40, seed + 3, octaves=2)
    rows = np.linspace(0.0, 1.0, size)[:, None]
    streak = _smooth(0.45, 0.8, streak_x) * (0.25 + 0.75 * (1.0 - rows)) * surfaces.fbm(size, 5, seed + 4)
    foot = _smooth(0.75, 1.0, rows) * 0.45
    tone = 1.0 - 0.38 * streak[..., None] - foot[..., None]
    colour = np.asarray(plaster.base) * tone
    height = np.asarray(plaster.height)
    if courses:
        line = (np.linspace(0.0, courses, size, endpoint=False)[:, None] % 1.0) < 0.04
        colour = colour * (1.0 - 0.4 * line[..., None])
        height = height - 0.3 * line
    return Maps(np.clip(colour, 0.0, 1.0), np.asarray(plaster.roughness), np.zeros((size, size)), height)


def tower_windows(width_cells: int, floors: int, seed: int, *, size: tuple[int, int] = (256, 512), lit: float = 0.5,
                  palette: Sequence[Sequence[float]] = ((1.0, 0.78, 0.45), (1.0, 0.88, 0.7), (0.75, 0.85, 1.0))) -> np.ndarray:
    """The emissive picture of a tower's face: a grid of ``width_cells`` by ``floors`` windows, some lit, as ``(h, w, 3)`` uint8.

    Floors are lit in runs (an office floor is on or off) and a few windows are brighter.  A lit window is a room seen through its glass: the
    ceiling end brighter than the floor end, a sill and a frame in shadow at its edges, and in some a blind half down, curtains drawn
    to either side or a piece of furniture in front of the light.  No two windows are alike in brightness.  The same seed makes the same picture.
    """
    rng = np.random.default_rng(seed)
    width, height = size
    picture = np.zeros((height, width, 3), 'f4')
    cell_w, cell_h = width / width_cells, height / floors
    floor_on = rng.random(floors) < lit + 0.15
    for floor in range(floors):
        for column in range(width_cells):
            chance = 0.85 if floor_on[floor] else 0.12
            if rng.random() > chance:
                continue
            tint = np.asarray(palette[int(rng.integers(len(palette)))], 'f4') * (0.3 + 0.7 * rng.random() ** 1.4)
            x0, x1 = int(column * cell_w + cell_w * 0.14), int((column + 1) * cell_w - cell_w * 0.14)
            y0, y1 = int(floor * cell_h + cell_h * 0.2), int((floor + 1) * cell_h - cell_h * 0.2)
            rows, cols = y1 - y0, x1 - x0
            if rows < 1 or cols < 1:
                continue
            ramp = np.linspace(1.15, 0.55, rows, dtype='f4')[:, None, None]
            window = np.broadcast_to(tint, (rows, cols, 3)) * ramp
            if rows >= 4 and cols >= 4:
                kind = rng.random()
                if kind < 0.18:
                    lowered = max(1, int(rows * (0.3 + 0.5 * rng.random())))
                    window[:lowered] *= (0.35 + 0.5 * (np.arange(lowered) % 2))[:, None, None]
                elif kind < 0.35:
                    edge = max(1, cols // 4)
                    window[:, :edge] *= 0.25
                    window[:, cols - edge:] *= 0.25
                elif kind < 0.5:
                    window[int(rows * 0.6):, int(cols * 0.15):int(cols * 0.7)] *= 0.12
                window[-1:, :] *= 0.4
                window[:, :1] *= 0.6
                window[:, -1:] *= 0.6
            picture[y0:y1, x0:x1] = window
    return np.asarray(np.clip(picture * 255.0, 0, 255).astype(np.uint8))


def price_board(rows: Sequence[tuple[str, str]], size: tuple[int, int] = (512, 512), font: str | None = None,
                ink: tuple[int, int, int] = (255, 196, 80), name: str = '') -> Image.Image:
    """A fuel price board's face: fuel names and prices in warm digits on black, as the texture of a :func:`surfaces.panel`."""
    from PIL import ImageFont

    from OpenGLContext.scenegraph import lettering

    path = str(lettering.find_font(font))
    image = Image.new('RGB', size, (12, 8, 6))
    draw = ImageDraw.Draw(image)
    count = max(len(rows), 1)
    pad = size[1] * 0.05
    top = pad + (size[1] * 0.16 if name else 0.0)
    if name:
        title = ImageFont.truetype(path, int(size[1] * 0.1))
        draw.text((size[0] / 2.0, pad + size[1] * 0.07), name, fill=(235, 235, 235), font=title, anchor='mm')
    row_height = (size[1] - top - pad) / count
    price_font = ImageFont.truetype(path, int(row_height * 0.5))
    label_font = ImageFont.truetype(path, int(row_height * 0.2))
    for number, (label, price) in enumerate(rows):
        y = top + number * row_height
        draw.rectangle((pad, y + 4, size[0] - pad, y + row_height - 4), outline=tuple(int(c * 0.45) for c in ink), width=3)
        draw.text((pad * 2.0, y + row_height / 2.0), label, fill=(240, 240, 240), font=label_font, anchor='lm')
        draw.text((size[0] - pad * 2.0, y + row_height / 2.0), price, fill=ink, font=price_font, anchor='rm')
    return image


def shop_interior(size: tuple[int, int] = (1024, 320), seed: int = 5) -> np.ndarray:
    """The lit inside of a shop seen through its window, as ``(h, w, 3)`` uint8: a bright ceiling, rows of shelving with coloured
    goods, a floor that catches the light and a dark counter."""
    rng = np.random.default_rng(seed)
    width, height = size
    picture = np.zeros((height, width, 3), 'f4')
    rows = np.linspace(0.0, 1.0, height)[:, None, None]
    picture += np.array([1.0, 0.82, 0.55], 'f4') * (0.55 * np.exp(-rows * 7.0))
    picture += np.array([0.95, 0.75, 0.5], 'f4') * (0.32 * np.clip((rows - 0.78) * 4.0, 0.0, 1.0))
    for shelf in range(4):
        top = int(height * (0.2 + shelf * 0.13))
        picture[top:top + 3, :] = np.array([0.1, 0.09, 0.08], 'f4')
        x = 0
        while x < width:
            w = int(10 + rng.random() * 26)
            h = int(14 + rng.random() * 26)
            tint = np.array([[0.9, 0.15, 0.1], [0.95, 0.75, 0.1], [0.1, 0.5, 0.9], [0.9, 0.9, 0.85], [0.2, 0.7, 0.3], [0.8, 0.3, 0.7]][int(rng.integers(6))], 'f4')
            picture[top - h:top, x:x + w] = tint * (0.35 + 0.45 * rng.random())
            x += w + int(2 + rng.random() * 6)
    # aisle uprights and the counter
    for column in range(0, width, int(width / 6)):
        picture[int(height * 0.18):int(height * 0.78), column:column + 8] *= 0.25
    picture[int(height * 0.66):int(height * 0.82), int(width * 0.55):int(width * 0.9)] = np.array([0.06, 0.05, 0.05], 'f4')
    picture[int(height * 0.62):int(height * 0.66), int(width * 0.55):int(width * 0.9)] = np.array([0.9, 0.7, 0.4], 'f4') * 0.8
    return np.asarray(np.clip(picture * 255.0, 0, 255).astype(np.uint8))


def painted_sign(lines: Sequence[str], size: tuple[int, int] = (1024, 256), ground: Sequence[float] = (0.07, 0.16, 0.3),
                 ink: Sequence[float] = (0.92, 0.9, 0.82), seed: int = 4, font: str | None = None) -> Maps:
    """A hand-painted wall sign: ``lines`` of lettering in ``ink`` on a ``ground`` coat, with the paint worn, streaked from the top and
    cracked at its edges.  The lettering is a little raised."""
    from PIL import ImageFont

    from OpenGLContext.scenegraph import lettering

    width, height = size
    path = str(lettering.find_font(font))
    count = max(len(lines), 1)

    def paint(draw: ImageDraw.ImageDraw) -> None:
        for number, text in enumerate(lines):
            band = height / count
            face = ImageFont.truetype(path, int(band * 0.74))
            while face.getlength(text) > width * 0.94 and face.size > 8:
                face = ImageFont.truetype(path, face.size - 2)
            draw.text((width / 2.0, band * (number + 0.5)), text, fill=255, font=face, anchor='mm')
    lettering_mask = _mask((width, height), paint, blur=0.7)
    rng_noise = surfaces.fbm(max(size), 24, seed, octaves=3)[:height, :width]
    wear = _smooth(0.55, 0.85, rng_noise)
    streaks = _smooth(0.5, 0.9, surfaces.fbm(max(size), 60, seed + 1, octaves=2)[:height, :width]) * np.linspace(1.0, 0.0, height)[:, None]
    coat = np.asarray(ground, 'f4')[None, None, :] * (1.0 - 0.3 * streaks[..., None] - 0.12 * wear[..., None])
    paint_colour = np.asarray(ink, 'f4')[None, None, :] * (1.0 - 0.45 * wear[..., None])
    mask = lettering_mask[..., None] * (1.0 - 0.7 * wear[..., None] * (rng_noise[..., None] > 0.6))
    base = coat * (1.0 - mask) + paint_colour * mask
    return Maps(np.clip(base, 0.0, 1.0), np.clip(0.75 - 0.25 * lettering_mask + 0.1 * wear, 0.2, 1.0), np.zeros((height, width)),
                np.clip(0.4 + 0.3 * lettering_mask + 0.1 * rng_noise, 0.0, 1.0))


def tyre_rubber(size: tuple[int, int] = (2048, 512), names: Sequence[str] = ('TALLOW', 'ALL-WEATHER RADIAL 255/45 R20'), seed: int = 8,
                font: str | None = None) -> Maps:
    """A tyre's maps in the space :func:`~OpenGLContext.bin.showcase.build.torus_tread` is laid out in: u round the ring, v across the
    section from one bead to the other.  The sidewalls carry raised white lettering, ribs and a moulded ring; the tread is plain."""
    from PIL import ImageFont

    from OpenGLContext.scenegraph import lettering

    width, height = size
    path = str(lettering.find_font(font))
    big = ImageFont.truetype(path, int(height * 0.12))
    small = ImageFont.truetype(path, int(height * 0.052))

    def words(draw: ImageDraw.ImageDraw) -> None:
        for side, centre in enumerate((0.2, 0.8)):
            for column in range(2):
                cx = width * (column + 0.5) / 2.0 + side * width * 0.1
                draw.text((cx, height * centre), names[0], fill=255, font=big, anchor='mm')
                draw.text((cx, height * (centre + (0.1 if side == 0 else -0.1))), names[-1], fill=255, font=small, anchor='mm')
            # moulded ring marks
            for r in (0.1, 0.3) if side == 0 else (0.7, 0.9):
                draw.line([(0, height * r), (width, height * r)], fill=90, width=2)
    mask = _mask((width, height), words, blur=0.6)
    rng = np.random.default_rng(seed)
    grain = surfaces.fbm(max(size), 60, seed, octaves=3)[:height, :width]
    fleck = rng.random((height, width)).astype('f4')
    base = np.full((height, width, 3), 0.024, 'f4') * (0.7 + 0.6 * grain[..., None]) + 0.01 * (fleck[..., None] > 0.985)
    base = base * (1.0 - mask[..., None]) + np.array([0.55, 0.55, 0.52], 'f4') * (0.6 + 0.4 * grain[..., None]) * mask[..., None]
    return Maps(np.clip(base, 0.0, 1.0), np.clip(0.8 - 0.1 * mask, 0.0, 1.0), np.zeros((height, width)), np.clip(0.35 + 0.35 * mask + 0.2 * grain, 0.0, 1.0))


def facade(columns: int, floors: int, scale: int = 6, seed: int = 0, tint: Sequence[float] = (0.012, 0.016, 0.026)) -> Maps:
    """The base maps of a tower's curtain wall, ``columns`` by ``floors`` panes of ``scale`` pixels: dark reflective glass, metal mullions between the columns,
    spandrel bands at the floors, and a few panes that are a different glass.  Roughness is low on glass so that traced reflections show the sky."""
    rng = np.random.default_rng(seed)
    width, height = columns * scale, floors * scale
    base = np.empty((height, width, 3), 'f4')
    base[:] = np.asarray(tint, 'f4')
    rough = np.full((height, width), 0.06, 'f4')
    metal = np.zeros((height, width), 'f4')
    relief = np.full((height, width), 0.5, 'f4')
    for column in range(columns + 1):
        x0 = min(column * scale, width - 1)
        base[:, max(0, x0 - 0): x0 + 1] = (0.09, 0.09, 0.1)
        rough[:, max(0, x0 - 0): x0 + 1] = 0.35
        metal[:, max(0, x0 - 0): x0 + 1] = 1.0
        relief[:, max(0, x0 - 0): x0 + 1] = 0.8
    for floor in range(floors):
        y0 = floor * scale
        base[y0:y0 + max(1, scale // 5), :] = (0.07, 0.07, 0.08)
        rough[y0:y0 + max(1, scale // 5), :] = 0.4
        metal[y0:y0 + max(1, scale // 5), :] = 1.0
    shifted = rng.random((floors, columns)) < 0.12
    for floor, column in zip(*np.nonzero(shifted)):
        base[floor * scale + 1:(floor + 1) * scale, column * scale + 1:(column + 1) * scale] = (0.02, 0.04, 0.06)
    return Maps(base, rough, metal, relief)


def kerb_painted(size: int = 512, seed: int = 4, colour: Sequence[float] = (0.7, 0.5, 0.05)) -> Maps:
    """Kerb concrete (:func:`concrete_plain`) with a band of yellow paint on the kerb's face and chamfer, worn by traffic and dirt.

    The map is laid on a kerb strip whose texture repeats every 2 metres across the profile: the face is the band at about 0.13 to
    0.26 of the map's height."""
    maps = concrete_plain(size, seed, (0.38, 0.375, 0.36))
    rows = (np.arange(size) + 0.5) / size
    band = ((rows > 0.12) & (rows < 0.27)).astype('f4')[:, None] * np.ones((1, size), 'f4')
    wear = _smooth(0.35, 0.8, _grain((size, size), 12, seed + 3, octaves=4))
    dirt = 0.55 + 0.45 * wear
    painted = band * dirt
    base = np.asarray(maps.base) * (1.0 - painted[..., None]) + np.asarray(colour, 'f4') * painted[..., None]
    return Maps(np.clip(base, 0.0, 1.0), np.asarray(maps.roughness) * (1.0 - 0.2 * painted), np.asarray(maps.metallic), np.asarray(maps.height))
