"""The bridge scene's maps: weathered concrete, highway asphalt, paving, grass, ashlar and the facades of daytime buildings.  NumPy and Pillow, no GL.

Every map covers a patch of known size in metres and wraps at its edges where the extent is a whole number of its boards, slabs
or bays, so a surface tiles without a seam.  Where a map is made for a surface that is seen from one side (a girder's underside, a
pier) its streaks run the way water runs on it.  The maps are :class:`~OpenGLContext.scenegraph.surfaces.Maps`.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from PIL import ImageDraw

from OpenGLContext.bin.showcase.textures import _grain, _mask, _smooth, _walk
from OpenGLContext.scenegraph.surfaces import Maps

__all__ = ['ashlar', 'bay_tile', 'canal_bed', 'canal_wall', 'grass_lawn', 'highway_asphalt', 'paving', 'weathered_concrete']


def _wrapped_distance(coords: np.ndarray, period: float, offset: float = 0.0) -> np.ndarray:
    """The distance of each of ``coords`` to the nearest multiple of ``period`` (plus ``offset``)."""
    shifted = (coords - offset) % period
    return np.minimum(shifted, period - shifted)


def _discs(size: tuple[int, int], spots: np.ndarray, blur: float) -> np.ndarray:
    """A mask of ``size`` (width, height) with a disc at each row ``(x, y, radius)`` of ``spots``."""
    def draw(pen: ImageDraw.ImageDraw) -> None:
        for x, y, r in spots:
            pen.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return _mask(size, draw, blur)


def weathered_concrete(extent: tuple[float, float] = (7.2, 7.2), px_per_m: float = 40.0, seed: int = 1, *, streaks: str = 'v',
                       colour: Sequence[float] = (0.47, 0.455, 0.43), board: float = 0.6, panel: float = 2.4, dirt: float = 0.5,
                       moss: float = 0.0, foot: float = 0.0, efflorescence: float = 0.5, cracks: int = 3) -> Maps:
    """Cast concrete of ``extent`` metres (across, down): board-marked formwork with panel joints and tie holes, bug holes, mottle, drips that run along ``streaks``
    ('v' down the map, 'u' across it) with lime where they have dried, soot by ``dirt`` (0 to 1), moss and dirt at the foot by ``moss`` and ``foot``, and hairline cracks."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    metre = px_per_m
    xs = (np.arange(width) + 0.5) / metre
    ys = (np.arange(height) + 0.5) / metre
    mottle, medium, fine = _grain(shape, 4, seed), _grain(shape, 16, seed + 1), _grain(shape, 80, seed + 2, octaves=3)
    tone = 0.74 + 0.36 * mottle + 0.2 * medium + 0.1 * fine
    # boards: each course of the formwork a slightly different tone, a thin shadow line between them and a panel joint every `panel`
    course = np.floor(ys / board).astype(int)
    per_course = rng.uniform(0.93, 1.07, int(math.ceil(extent[1] / board)) + 1)
    tone = tone * per_course[course][:, None]
    seam_h = _smooth(0.012, 0.003, _wrapped_distance(ys, board))[:, None]
    seam_v = _smooth(0.02, 0.004, _wrapped_distance(xs, panel))[None, :]
    seams = np.maximum(seam_h * 0.55, seam_v)
    # bug holes and tie holes
    count = int(extent[0] * extent[1] * 0.35)
    spots = np.column_stack([rng.random(count) * width, rng.random(count) * height, rng.uniform(0.7, 1.6, count)])
    holes = _discs((width, height), spots, 0.7)
    ties = np.zeros(shape, 'f4')
    gx, gy = _wrapped_distance(xs, panel / 2.0, panel / 4.0)[None, :], _wrapped_distance(ys, 1.2, 0.3)[:, None]
    ties = _smooth(0.03, 0.012, np.hypot(gx, gy)).astype('f4')
    base = np.asarray(colour, 'f4') * tone[..., None] * (1.0 - 0.28 * seams[..., None]) * (1.0 - 0.3 * holes[..., None]) * (1.0 - 0.7 * ties[..., None])
    relief = 0.55 + 0.3 * fine + 0.1 * medium - 0.35 * seams - 0.4 * holes - 0.4 * ties

    # drips: columns (or rows) of dark streaks that run the way water does, fading along their run, with lime where dried
    across_len, along_len = (width, height) if streaks == 'v' else (height, width)
    line_noise = np.interp(np.arange(across_len) / 3.0, np.arange(across_len // 3 + 2), rng.random(across_len // 3 + 2))
    line_noise = 0.6 * line_noise + 0.4 * rng.random(across_len)
    drip = _smooth(0.55, 0.86, line_noise).astype('f4')
    fade = np.exp(-np.linspace(0.0, 1.0, along_len) * 0.8) * (0.35 + 0.65 * np.interp(np.linspace(0.0, 6.0, along_len), np.arange(8), rng.random(8)))
    drips = np.outer(fade, drip) if streaks == 'v' else np.outer(drip, fade)
    drips = (drips * (0.4 + 0.9 * _grain(shape, 7, seed + 5, octaves=3))).astype('f4')
    lime = _smooth(0.5, 0.8, _grain(shape, 11, seed + 6, octaves=2)) * drips * efflorescence
    base = base * (1.0 - 0.5 * drips[..., None]) + np.array([0.5, 0.5, 0.46], 'f4') * lime[..., None] * 0.9
    wet = drips * (1.0 - lime)

    # soot from traffic, in blotches; a band of dirt and moss at the foot of a pier
    soot = _smooth(0.4, 0.85, _grain(shape, 6, seed + 7, octaves=3)) * dirt
    base = base * (1.0 - 0.45 * soot[..., None]) * np.array([1.0, 0.99, 0.96], 'f4')
    if foot > 0.0:
        rows = (ys / extent[1])[:, None]
        band = _smooth(1.0 - foot, 1.0, rows) * (0.5 + 0.5 * _grain(shape, 9, seed + 8, octaves=3))
        base = base * (1.0 - 0.45 * band[..., None])
    if moss > 0.0:
        rows = (ys / extent[1])[:, None]
        patch = _smooth(0.5, 0.8, _grain(shape, 7, seed + 9, octaves=3)) * _smooth(1.0 - moss, 1.0, rows)
        base = base * (1.0 - patch[..., None]) + np.array([0.07, 0.13, 0.04], 'f4') * patch[..., None] * 1.3

    def cracking(draw: ImageDraw.ImageDraw) -> None:
        for _ in range(cracks):
            trunk = _walk(rng, (rng.random() * width, rng.random() * height), int(40 + rng.random() * 50), 0.05 * metre, 0.45)
            draw.line(trunk, fill=255, width=max(1, int(0.012 * metre)))
    crack = _mask((width, height), cracking, 0.7)
    base = base * (1.0 - 0.7 * crack[..., None])
    relief = relief - 0.4 * crack
    roughness = np.clip(0.9 + 0.08 * fine - 0.22 * wet - 0.05 * soot, 0.4, 1.0)
    return Maps(np.clip(base, 0.0, 1.0), roughness, np.zeros(shape), np.clip(relief, 0.0, 1.0))


def highway_asphalt(width: float = 12.0, length: float = 24.0, px_per_m: float = 32.0, seed: int = 31, *, lanes: int = 3,
                    dash: tuple[float, float] = (3.0, 9.0)) -> Maps:
    """A carriageway's surface, ``width`` metres across (columns) and ``length`` along (rows): dark worn asphalt, polished wheel tracks, tar seams, patches, solid
    edge lines 0.3 m in from each side and a dashed line between lanes, the paint worn.  ``length`` should be a whole number of the dash's period."""
    w, h = int(round(width * px_per_m)), int(round(length * px_per_m))
    shape = (h, w)
    rng = np.random.default_rng(seed)
    metre = px_per_m
    xs = (np.arange(w) + 0.5) / metre
    ys = (np.arange(h) + 0.5) / metre
    chip, wear = _grain(shape, 36, seed, octaves=3), _grain(shape, 6, seed + 2, octaves=3)
    stones = rng.random(shape).astype('f4')
    shade = 0.075 + 0.04 * chip + 0.03 * wear + 0.2 * (stones > 0.975) + 0.05 * (stones > 0.992)
    base = np.clip(shade[..., None] * np.array([1.0, 1.0, 1.04], 'f4'), 0.0, 1.0)
    roughness = np.clip(0.88 + 0.1 * chip - 0.14 * (stones > 0.975), 0.0, 1.0)
    lane = width / lanes
    track = np.zeros(shape, 'f4')
    for index in range(lanes):
        for side in (-0.8, 0.8):
            track = np.maximum(track, np.exp(-(((xs - (index + 0.5) * lane - side) / 0.3) ** 2))[None, :])
    track = track * (0.5 + 0.5 * _smooth(0.3, 0.7, _grain(shape, 8, seed + 6)))
    base = base * (1.0 + 0.12 * track[..., None])
    roughness = roughness - 0.18 * track

    def repairs(draw: ImageDraw.ImageDraw) -> None:
        for _ in range(int(length / 3)):
            draw.line(_walk(rng, (rng.random() * w, rng.random() * h), int(40 + rng.random() * 90), 0.06 * metre, 0.35), fill=255, width=max(2, int(0.03 * metre)))
    tar = _mask((w, h), repairs, 1.0)
    base = base * (1.0 - 0.45 * tar[..., None])
    roughness = roughness - 0.4 * tar
    paint = np.zeros(shape, 'f4')
    period = dash[0] + dash[1]
    dashed = ((ys % period) < dash[0])[:, None]
    for index in range(1, lanes):
        line = (np.abs(xs - index * lane) < 0.075)[None, :]
        paint = np.maximum(paint, (line & dashed).astype('f4') * 0.95)
    for edge in (0.3, width - 0.3):
        paint = np.maximum(paint, (np.abs(xs - edge) < 0.08)[None, :].astype('f4') * np.ones((h, 1), 'f4') * 0.95)
    rub = _smooth(0.25, 0.75, _grain(shape, 50, seed + 8, octaves=3) * 0.6 + wear * 0.3) * (1.0 - 0.4 * track)
    paint = paint * rub
    base = base * (1.0 - paint[..., None]) + np.array([0.6, 0.6, 0.55], 'f4') * paint[..., None]
    roughness = roughness * (1.0 - paint) + 0.55 * paint
    return Maps(np.clip(base, 0.0, 1.0), np.clip(roughness, 0.3, 1.0), np.zeros(shape), np.clip(0.4 + 0.35 * chip + 0.2 * (stones > 0.975), 0.0, 1.0))


def paving(extent: tuple[float, float] = (4.0, 4.0), px_per_m: float = 56.0, seed: int = 41, *, colour: Sequence[float] = (0.66, 0.58, 0.47),
           slab: tuple[float, float] = (1.0, 0.5)) -> Maps:
    """Pale concrete slabs of ``slab`` metres laid in running bond over ``extent`` (a whole number of slabs), each its own tone, with dark joints that carry moss,
    scuffs, a few stains and chewing gum.  A warm light colour: a sunlit surface of it gives a strong bounce."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    metre = px_per_m
    xs = (np.arange(width) + 0.5) / metre
    ys = (np.arange(height) + 0.5) / metre
    row = np.floor(ys / slab[1]).astype(int)
    shifted = xs[None, :] + (row % 2)[:, None] * slab[0] / 2.0
    column = np.floor(shifted / slab[0]).astype(int)
    tones = rng.uniform(0.88, 1.1, (int(extent[1] / slab[1]) + 1, int(extent[0] / slab[0]) + 2))
    tone = tones[row[:, None] % tones.shape[0], column % tones.shape[1]]
    gx = _wrapped_distance(shifted, slab[0])
    gy = _wrapped_distance(ys, slab[1])[:, None]
    joint = np.maximum(_smooth(0.014, 0.006, gx), _smooth(0.014, 0.006, gy))
    lip = np.maximum(_smooth(0.04, 0.014, gx), _smooth(0.04, 0.014, gy)) - joint
    mottle, medium, fine = _grain(shape, 5, seed), _grain(shape, 22, seed + 1), _grain(shape, 90, seed + 2, octaves=3)
    wear = _smooth(0.5, 0.85, _grain(shape, 4, seed + 4, octaves=2))
    value = tone * (0.78 + 0.3 * mottle + 0.12 * medium + 0.07 * fine) * (1.0 - 0.1 * wear)
    base = np.asarray(colour, 'f4') * value[..., None]
    stain = _smooth(0.62, 0.9, _grain(shape, 9, seed + 5, octaves=3)) * 0.35
    base = base * (1.0 - stain[..., None]) * (1.0 - 0.06 * lip[..., None])
    moss = joint * _smooth(0.5, 0.8, _grain(shape, 18, seed + 6, octaves=2))
    base = base * (1.0 - 0.75 * joint[..., None]) * (1.0 - 0.3 * moss[..., None]) + np.array([0.05, 0.09, 0.03], 'f4') * moss[..., None] * 0.6
    count = int(extent[0] * extent[1] * 2)
    gum = _discs((width, height), np.column_stack([rng.random(count) * width, rng.random(count) * height, np.full(count, 2.0)]), 0.8)
    base = base * (1.0 - 0.45 * gum[..., None])
    roughness = np.clip(0.8 + 0.12 * fine - 0.25 * wear * mottle + 0.1 * joint, 0.35, 1.0)
    return Maps(np.clip(base, 0.0, 1.0), roughness, np.zeros(shape), np.clip(0.55 + 0.3 * fine - 0.45 * joint - 0.1 * lip, 0.0, 1.0))


def grass_lawn(extent: tuple[float, float] = (8.0, 8.0), px_per_m: float = 40.0, seed: int = 51, *, colour: Sequence[float] = (0.11, 0.26, 0.05)) -> Maps:
    """A mown lawn: bright green in broad patches of two tones, blade-fine grain, clover, dry olive patches and a few bare scuffs."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    broad, medium = _grain(shape, 4, seed), _grain(shape, 14, seed + 1)
    blade = _grain(shape, 120, seed + 2, octaves=2)
    fine = rng.random(shape).astype('f4')
    tone = 0.75 + 0.5 * broad + 0.25 * medium + 0.3 * (blade - 0.5) + 0.12 * (fine - 0.5)
    base = np.asarray(colour, 'f4') * tone[..., None]
    dry = _smooth(0.6, 0.85, _grain(shape, 6, seed + 3, octaves=3))
    base = base * (1.0 - 0.6 * dry[..., None]) + np.array([0.28, 0.25, 0.08], 'f4') * dry[..., None] * 0.6
    clover = _smooth(0.66, 0.8, _grain(shape, 30, seed + 4, octaves=2)) * (1.0 - dry)
    base = base * (1.0 - 0.35 * clover[..., None]) + np.array([0.14, 0.34, 0.08], 'f4') * clover[..., None] * 0.35
    bare = _smooth(0.74, 0.86, _grain(shape, 9, seed + 5, octaves=3))
    base = base * (1.0 - 0.7 * bare[..., None]) + np.array([0.14, 0.09, 0.05], 'f4') * bare[..., None] * 0.7
    return Maps(np.clip(base, 0.0, 1.0), np.clip(0.88 + 0.08 * blade, 0.0, 1.0), np.zeros(shape), np.clip(0.5 + 0.35 * blade + 0.15 * fine - 0.2 * bare, 0.0, 1.0))


def ashlar(extent: tuple[float, float] = (6.0, 3.0), px_per_m: float = 48.0, seed: int = 61, *, colour: Sequence[float] = (0.58, 0.53, 0.44),
           block: tuple[float, float] = (0.9, 0.45)) -> Maps:
    """Dressed limestone blocks of ``block`` metres in running bond, each its own tone, the joints raked back, with weathering and streaks."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    metre = px_per_m
    xs = (np.arange(width) + 0.5) / metre
    ys = (np.arange(height) + 0.5) / metre
    row = np.floor(ys / block[1]).astype(int)
    shifted = xs[None, :] + (row % 2)[:, None] * block[0] / 2.0
    column = np.floor(shifted / block[0]).astype(int)
    tones = rng.uniform(0.85, 1.12, (int(math.ceil(extent[1] / block[1])) + 1, int(math.ceil(extent[0] / block[0])) + 2))
    tone = tones[row[:, None] % tones.shape[0], column % tones.shape[1]]
    joint = np.maximum(_smooth(0.016, 0.006, _wrapped_distance(shifted, block[0])), _smooth(0.016, 0.006, _wrapped_distance(ys, block[1]))[:, None])
    grain, medium = _grain(shape, 60, seed, octaves=3), _grain(shape, 10, seed + 1)
    face = np.asarray(colour, 'f4') * (tone * (0.82 + 0.2 * medium + 0.1 * grain))[..., None]
    streak = _smooth(0.55, 0.85, _grain((height, width), 40, seed + 2, octaves=2)) * np.linspace(1.0, 0.2, height)[:, None] * 0.4
    base = face * (1.0 - 0.7 * joint[..., None]) * (1.0 - streak[..., None])
    return Maps(np.clip(base, 0.0, 1.0), np.clip(0.85 + 0.1 * grain, 0.0, 1.0), np.zeros(shape), np.clip(0.55 + 0.3 * grain - 0.5 * joint, 0.0, 1.0))


def canal_bed(extent: tuple[float, float] = (8.0, 8.0), px_per_m: float = 24.0, seed: int = 71) -> Maps:
    """The bed of a canal: dark silt over stones with a green film of algae."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    broad, fine = _grain(shape, 5, seed), _grain(shape, 50, seed + 1, octaves=3)
    algae = _smooth(0.45, 0.8, _grain(shape, 8, seed + 2, octaves=3))
    base = np.array([0.07, 0.065, 0.05], 'f4') * (0.6 + 0.8 * broad + 0.5 * fine)[..., None]
    base = base * (1.0 - algae[..., None] * 0.5) + np.array([0.04, 0.09, 0.03], 'f4') * algae[..., None] * 0.6
    return Maps(np.clip(base, 0.0, 1.0), np.full(shape, 0.7, 'f4'), np.zeros(shape), np.clip(0.4 + 0.4 * fine, 0.0, 1.0))


def canal_wall(extent: tuple[float, float] = (5.4, 1.0), px_per_m: float = 64.0, seed: int = 81, *, waterline: float = 0.6,
               colour: Sequence[float] = (0.46, 0.43, 0.36)) -> Maps:
    """The course of a canal's quay wall at the water: dressed stone of ``extent`` metres (along, high) with the waterline ``waterline`` metres from the top, the
    picture's first row being the foot of the strip it is laid on. Above it the
    stone is damp and darkened, with a pale crust of lime at the tide mark; below, a skirt of green algae in strands that stream down it and a film of silt, darker toward the foot."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    base = ashlar(extent, px_per_m, seed, colour=colour, block=(0.9, 0.5))
    rng = np.random.default_rng(seed)
    ys = (np.arange(height) + 0.5) / px_per_m
    rows = ys[:, None]
    grain, strand = _grain(shape, 40, seed + 1, octaves=3), _grain((height, width), 120, seed + 2, octaves=1)
    columns = np.interp(np.arange(width) / 3.0, np.arange(width // 3 + 2), rng.random(width // 3 + 2))[None, :]
    below = _smooth(waterline - 0.04, waterline + 0.04, rows)
    damp = _smooth(waterline - 0.45, waterline, rows) * (1.0 - below)
    crust = np.exp(-(((rows - (waterline - 0.1)) / 0.045) ** 2)) * (0.5 + 0.5 * grain)
    reach = waterline + 0.12 + 0.5 * columns * (0.5 + 0.5 * grain)
    ramp = np.clip((rows - (reach + 0.3)) / -0.4, 0.0, 1.0)
    algae = below * (ramp * ramp * (3.0 - 2.0 * ramp)) * (0.5 + 0.5 * _smooth(0.3, 0.7, strand))
    silt = _smooth(waterline + 0.2, extent[1], rows)
    colour_map = base.base * (1.0 - 0.42 * damp[..., None])
    colour_map = colour_map * (1.0 - crust[..., None] * 0.2) + np.array([0.5, 0.48, 0.4], 'f4') * crust[..., None] * 0.55
    colour_map = colour_map * (1.0 - 0.5 * below[..., None]) * (1.0 - 0.35 * silt[..., None])
    colour_map = colour_map * (1.0 - algae[..., None]) + np.array([0.035, 0.1, 0.02], 'f4') * (0.5 + grain[..., None]) * algae[..., None]
    roughness = np.clip(base.roughness - 0.35 * damp - 0.25 * below + 0.2 * algae, 0.3, 1.0)
    flipped = lambda a: np.ascontiguousarray(a[::-1])  # noqa: E731 a strip's texture starts at its foot
    return Maps(np.clip(flipped(colour_map), 0.0, 1.0), flipped(roughness), np.zeros(shape), np.clip(flipped(base.height * (1.0 - 0.3 * algae)), 0.0, 1.0))


#: The look of a daytime building's bay: the tile is one floor by one bay.
_BAYS = {'curtain': (3.0, 3.6), 'concrete': (3.6, 3.4), 'brick': (3.2, 3.2), 'plaster': (3.4, 3.2)}


def bay_tile(kind: str, seed: int = 1, px_per_m: float = 40.0, tint: Sequence[float] = (0.035, 0.06, 0.07)) -> tuple[Maps, tuple[float, float]]:
    """One bay of a facade, as ``(maps, (width, height))`` in metres, to repeat across a wall: ``'curtain'`` a glass wall in aluminium mullions with a spandrel band,
    ``'concrete'`` a frame of pale concrete with deep window punches, ``'brick'`` running-bond brick with stone lintels and sills, ``'plaster'`` a rendered wall
    with shuttered windows.  ``tint`` colours the glass.  Glass is smooth and not metallic, so traced reflections show the sky in it."""
    if kind not in _BAYS:
        raise ValueError('a bay is one of %s, not %r' % (', '.join(sorted(_BAYS)), kind))
    bay_w, bay_h = _BAYS[kind]
    width, height = int(round(bay_w * px_per_m)), int(round(bay_h * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    xs = (np.arange(width) + 0.5) / px_per_m
    ys = (np.arange(height) + 0.5) / px_per_m
    gx, gy = np.meshgrid(xs, ys)
    grain, medium = _grain(shape, 50, seed, octaves=3), _grain(shape, 7, seed + 1)
    base = np.zeros(shape + (3,), 'f4')
    rough = np.full(shape, 0.9, 'f4')
    metal = np.zeros(shape, 'f4')
    relief = np.full(shape, 0.55, 'f4')
    glass = np.zeros(shape, bool)
    if kind == 'curtain':
        mullion = 0.06
        frame = (np.minimum(gx, bay_w - gx) < mullion) | (np.abs(gy - 0.95) < 0.05) | (gy > bay_h - 0.04)
        spandrel = (gy > 0.05) & (gy < 0.95)
        glass = ~frame & ~spandrel
        base[:] = np.array([0.55, 0.56, 0.57], 'f4')
        base[spandrel & ~frame] = np.array([0.16, 0.2, 0.22], 'f4') * (0.8 + 0.4 * medium[spandrel & ~frame])[:, None]
        metal[frame] = 1.0
        rough[frame] = 0.3
        rough[spandrel & ~frame] = 0.25
        relief[frame] = 0.85
    else:
        margin_x, top, bottom = (0.9, 0.7, 0.9) if kind != 'plaster' else (1.0, 0.6, 0.8)
        window = (gx > margin_x) & (gx < bay_w - margin_x) & (gy > top) & (gy < bay_h - bottom)
        if kind == 'brick':
            course = bay_h / (2 * round(bay_h / 0.0762 / 2.0))
            across = bay_w / round(bay_w / 0.2133)
            row = np.floor(gy / course)
            u = gx / across + 0.5 * (row % 2)
            which, fx, fy = np.floor(u), u - np.floor(u), gy / course - row
            mortar = (np.minimum(fx, 1 - fx) < 0.055) | (np.minimum(fy, 1 - fy) < 0.1)
            shades = rng.uniform(0.7, 1.25, (int(round(bay_h / course)) + 1, int(round(bay_w / across)) + 2))
            shade = shades[row.astype(int) % shades.shape[0], which.astype(int) % shades.shape[1]]
            colour = np.array([0.34, 0.12, 0.07], 'f4') if seed % 2 else np.array([0.46, 0.33, 0.16], 'f4')
            face = colour * (shade * (0.85 + 0.3 * grain))[..., None]
            base = np.where(mortar[..., None], np.array([0.46, 0.44, 0.4], 'f4') * (0.9 + 0.2 * grain)[..., None], face)
            relief = np.where(mortar, 0.15, 0.75 + 0.15 * grain)
            rough = np.where(mortar, 0.95, 0.8)
            soot = _smooth(0.5, 0.9, _grain(shape, 6, seed + 2, octaves=3)) * 0.4
            base = base * (1.0 - soot[..., None])
            stone = ((gy > top - 0.2) & (gy < top) | (gy > bay_h - bottom) & (gy < bay_h - bottom + 0.15)) & (gx > margin_x - 0.12) & (gx < bay_w - margin_x + 0.12)
            base[stone] = np.array([0.55, 0.53, 0.48], 'f4') * (0.9 + 0.2 * grain[stone])[:, None]
            relief[stone] = 0.7
        elif kind == 'concrete':
            base[:] = np.array([0.5, 0.49, 0.46], 'f4') * (0.82 + 0.3 * medium + 0.1 * grain)[..., None]
            streak = _smooth(0.55, 0.85, _grain(shape, 30, seed + 3, octaves=2)) * np.linspace(0.2, 1.0, height)[:, None] * 0.45
            base = base * (1.0 - streak[..., None])
            relief = 0.55 + 0.25 * grain
        else:
            base[:] = np.array([0.66, 0.58, 0.42], 'f4') * (0.88 + 0.2 * medium + 0.06 * grain)[..., None]
            relief = 0.5 + 0.2 * grain
        glass = window
        if kind == 'plaster':
            shutter = window & ((gx < margin_x + 0.28) | (gx > bay_w - margin_x - 0.28))
            base[shutter] = np.array([0.1, 0.22, 0.18], 'f4')
            glass = window & ~shutter
        relief[window] = 0.1
    glass_colour = np.asarray(tint, 'f4') * (0.8 + 0.5 * medium)[..., None]
    base = np.where(glass[..., None], glass_colour, base)
    rough = np.where(glass, 0.04, rough)
    metal = np.where(glass, 0.0, metal)
    relief = np.where(glass, 0.3, relief)
    return Maps(np.clip(base, 0.0, 1.0), np.clip(rough, 0.0, 1.0), metal, np.clip(relief, 0.0, 1.0)), (bay_w, bay_h)
