"""The pictures the showcase assets' materials are made of, generated with NumPy and PIL.

Tileable noise with separate frequencies across and down (a streak is noise stretched along one axis), the
wear and dirt that make a painted surface look used, and the alpha-cut pictures of foliage.  Everything repeats
seamlessly where it is meant to tile, and the same seed gives the same picture.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from OpenGLContext.scenegraph.surfaces import Maps

__all__ = [
    'Maps', 'asphalt_maps', 'bark_rings_maps', 'clamp01', 'concrete_maps', 'fbm2', 'frond_image', 'grass_image', 'leaf_cluster_image',
    'noise2', 'orange_peel_maps', 'painted_metal_maps', 'rubber_maps', 'scratches', 'streaks', 'text_image',
    'galvanized_maps', 'plastic_maps', 'spangle', 'voronoi',
]


def clamp01(value: np.ndarray) -> np.ndarray:
    """``value`` limited to 0 through 1."""
    return np.asarray(np.clip(value, 0.0, 1.0))


def _smooth(t: np.ndarray) -> np.ndarray:
    return np.asarray(t * t * (3.0 - 2.0 * t))


def noise2(size: int | tuple[int, int], cx: int, cy: int, seed: int = 0) -> np.ndarray:
    """Smooth value noise with ``cx`` cells across and ``cy`` down, wrapping both ways; ``size`` is a side or (rows, columns); values 0 to 1."""
    rows, columns = (size, size) if isinstance(size, int) else size
    lattice = np.random.default_rng(seed).random((cy, cx))
    y = np.arange(rows) * (cy / float(rows))
    x = np.arange(columns) * (cx / float(columns))
    y0, x0 = np.floor(y).astype(int), np.floor(x).astype(int)
    fy, fx = _smooth(y - y0), _smooth(x - x0)
    y0 %= cy
    x0 %= cx
    y1, x1 = (y0 + 1) % cy, (x0 + 1) % cx
    top = lattice[y0][:, x0] * (1 - fx) + lattice[y0][:, x1] * fx
    bottom = lattice[y1][:, x0] * (1 - fx) + lattice[y1][:, x1] * fx
    return np.asarray(top * (1 - fy[:, None]) + bottom * fy[:, None])


def fbm2(size: int | tuple[int, int], cx: int, cy: int, seed: int = 0, octaves: int = 4) -> np.ndarray:
    """Octaves of :func:`noise2`, each twice as fine and half as strong."""
    rows, columns = (size, size) if isinstance(size, int) else size
    total = np.zeros((rows, columns))
    weight = 0.0
    for octave in range(octaves):
        amplitude = 0.5 ** octave
        total += amplitude * noise2((rows, columns), cx * 2 ** octave, cy * 2 ** octave, seed + 17 * octave)
        weight += amplitude
    return total / weight


def streaks(size: int, seed: int = 0, across: int = 24, down: int = 2, octaves: int = 3) -> np.ndarray:
    """Noise stretched down the picture: the runs rain leaves under a ledge; values 0 to 1."""
    return fbm2(size, across, down, seed, octaves)


def voronoi(size: int, cells: int, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Distance to the nearest of ``cells`` squared jittered points that wrap, and each point's random value; both ``size`` by ``size``."""
    rng = np.random.default_rng(seed)
    jitter = rng.random((cells, cells, 2))
    value = rng.random((cells, cells))
    scale = size / cells
    yy, xx = np.mgrid[0:size, 0:size] / scale
    cy, cx = np.floor(yy).astype(int), np.floor(xx).astype(int)
    best = np.full((size, size), 9.0)
    pick = np.zeros((size, size))
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            gy, gx = (cy + dy) % cells, (cx + dx) % cells
            py = cy + dy + jitter[gy, gx, 0]
            px = cx + dx + jitter[gy, gx, 1]
            distance = np.hypot(yy - py, xx - px)
            closer = distance < best
            best = np.where(closer, distance, best)
            pick = np.where(closer, value[gy, gx], pick)
    return best, pick


def scratches(size: int, count: int, seed: int = 0, length: float = 0.12) -> np.ndarray:
    """Thin light scratches at random angles, wrapping; values 0 to 1."""
    rng = np.random.default_rng(seed)
    image = Image.new('L', (size * 2, size * 2), 0)
    draw = ImageDraw.Draw(image)
    for _ in range(count):
        x, y = rng.random(2) * size
        angle = rng.random() * math.pi
        reach = length * size * (0.3 + rng.random())
        dx, dy = math.cos(angle) * reach, math.sin(angle) * reach
        for ox in (0, size):
            for oy in (0, size):
                draw.line([(x + ox, y + oy), (x + dx + ox, y + dy + oy)], fill=int(90 + 160 * rng.random()), width=1)
    array = np.asarray(image, 'f') / 255.0
    folded = np.maximum.reduce([array[:size, :size], array[size:, :size], array[:size, size:], array[size:, size:]])
    return np.asarray(folded)


def spangle(size: int, cells: int, seed: int = 0) -> np.ndarray:
    """The crystalline patches of hot-dip galvanising: each cell its own brightness, 0 to 1."""
    _, value = voronoi(size, cells, seed)
    return value


# --- surfaces --------------------------------------------------------------------------------------------------

def _linear(colour: Sequence[float]) -> np.ndarray:
    return np.asarray(colour, 'd')


def orange_peel_maps(size: int, colour: Sequence[float], flake: float = 0.0, seed: int = 0) -> Maps:
    """Automotive paint: a faint orange-peel ripple under a clear coat and, where ``flake`` is above 0, metallic flakes that catch the light."""
    base = _linear(colour)
    mottle = fbm2(size, 3, 3, seed, 3)
    peel = fbm2(size, 48, 48, seed + 3, 2)
    sparkle = (np.random.default_rng(seed + 9).random((size, size)) ** 40) * flake
    image = base[None, None, :] * (0.97 + 0.06 * mottle)[..., None] + sparkle[..., None] * 0.12
    rough = 0.32 + 0.05 * mottle - 0.1 * sparkle
    flakes = (np.random.default_rng(seed + 11).random((size, size)) ** 6) * flake
    metal = np.full((size, size), 0.12 + 0.35 * min(1.0, flake)) + 0.5 * flakes
    return Maps(clamp01(image), clamp01(rough), clamp01(metal), 0.5 * peel + 0.1 * sparkle)


def painted_metal_maps(size: int, colour: Sequence[float], wear: float = 0.5, grime: float = 0.5, seed: int = 0,
                       rust: Sequence[float] = (0.30, 0.11, 0.045), gloss: float = 0.45) -> Maps:
    """Enamel on steel that has stood outdoors: rain streaks of grime, paint chipped to bare metal and rust at its edges, fine scratches.

    ``wear`` is the share of surface chipped, ``grime`` the darkness of the streaks, ``gloss`` the roughness the
    enamel starts with, as for a new coat.
    """
    base = _linear(colour)
    big = fbm2(size, 4, 4, seed, 4)
    streak = streaks(size, seed + 1, 28, 2, 3)
    fine = fbm2(size, 64, 64, seed + 2, 2)
    chip_field = fbm2(size, 10, 10, seed + 3, 4)
    chips = _smooth(clamp01((chip_field - (1.0 - 0.45 * wear)) * 7.0)) * (wear > 0)
    rust_field = fbm2(size, 14, 14, seed + 4, 4)
    rusty = chips * _smooth(clamp01((rust_field - 0.4) * 4.0))
    scratch = scratches(size, int(60 * wear + 10), seed + 5)
    dirt = clamp01(0.55 * streak + 0.35 * big - 0.1) * grime
    image = base[None, None, :] * (1.0 - 0.55 * dirt[..., None])
    image = image * (0.93 + 0.14 * fine[..., None])
    steel = np.array([0.42, 0.42, 0.43])
    image = image * (1 - chips[..., None]) + steel * chips[..., None]
    image = image * (1 - rusty[..., None]) + np.asarray(rust)[None, None, :] * (0.7 + 0.5 * rust_field[..., None]) * rusty[..., None]
    image = image + scratch[..., None] * 0.18 * (1 - chips[..., None])
    rough = gloss + 0.3 * dirt + 0.35 * chips + 0.2 * rusty + 0.05 * fine
    metallic = clamp01(chips * (1 - rusty))
    height = 0.15 * fine - 0.9 * chips + 0.5 * rusty * rust_field - 0.4 * scratch
    return Maps(clamp01(image), clamp01(rough), metallic, height)


def galvanized_maps(size: int, seed: int = 0, grime: float = 0.4) -> Maps:
    """Galvanised steel, the spangle of its zinc and the stains of weather on it."""
    cells = spangle(size, 10, seed)
    fine = fbm2(size, 40, 40, seed + 1, 3)
    streak = streaks(size, seed + 2, 20, 2, 3)
    scratch = scratches(size, 70, seed + 3, 0.18)
    tone = 0.46 + 0.1 * cells + 0.04 * fine - 0.22 * grime * streak
    image = np.stack([tone, tone * 1.01, tone * 1.03], axis=-1)
    image = image * (1 - 0.35 * grime * (streak[..., None] ** 2) * np.array([0.8, 0.9, 1.0])) + scratch[..., None] * 0.1
    rough = 0.38 + 0.15 * fine + 0.3 * grime * streak
    return Maps(clamp01(image), clamp01(rough), np.ones((size, size)) * 0.9, 0.4 * fine + 0.3 * cells + 0.3 * scratch)


def rubber_maps(size: int, seed: int = 0, base: float = 0.035) -> Maps:
    """Vulcanised rubber: a dull dark surface with a fine mould grain."""
    grain = fbm2(size, 96, 96, seed, 2)
    mottle = fbm2(size, 4, 4, seed + 1, 3)
    tone = base * (0.85 + 0.5 * mottle) + 0.02 * grain
    image = np.stack([tone, tone, tone * 1.05], axis=-1)
    return Maps(clamp01(image), clamp01(0.82 + 0.15 * mottle - 0.1 * grain), np.zeros((size, size)), grain)


def plastic_maps(size: int, colour: Sequence[float], seed: int = 0, gloss: float = 0.45, grain: float = 1.0) -> Maps:
    """Moulded plastic with a fine texture and a few scuffs."""
    fine = fbm2(size, 80, 80, seed, 2)
    mottle = fbm2(size, 5, 5, seed + 1, 3)
    scuff = scratches(size, 40, seed + 2, 0.1)
    base = _linear(colour)
    image = base[None, None, :] * (0.92 + 0.12 * mottle[..., None]) + scuff[..., None] * 0.05
    return Maps(clamp01(image), clamp01(gloss + 0.25 * fine * grain + 0.2 * scuff), np.zeros((size, size)),
                0.4 * fine * grain - 0.3 * scuff)


def concrete_maps(size: int, seed: int = 0, tone: float = 0.42, stain: float = 0.5) -> Maps:
    """Poured concrete: aggregate speckle, shuttering marks and run-down stains."""
    broad = fbm2(size, 3, 3, seed, 4)
    speck = fbm2(size, 110, 110, seed + 1, 2)
    pits = (np.random.default_rng(seed + 2).random((size, size)) > 0.994).astype('f')
    stains = streaks(size, seed + 3, 14, 2, 3)
    value = tone * (0.82 + 0.3 * broad) + 0.06 * (speck - 0.5) - 0.12 * stain * stains * stains - 0.08 * pits
    image = np.stack([value * 1.0, value * 0.99, value * 0.95], axis=-1)
    return Maps(clamp01(image), clamp01(0.82 + 0.12 * speck - 0.15 * stains), np.zeros((size, size)),
                0.6 * speck + 0.3 * broad - 0.8 * pits)


def asphalt_maps(size: int, seed: int = 0, wet: float = 0.0) -> Maps:
    """Road asphalt with its stone chips, tar patches and cracks; ``wet`` darkens it and lowers its roughness."""
    chips, which = voronoi(size, 64, seed)
    broad = fbm2(size, 4, 4, seed + 1, 4)
    grit = fbm2(size, 120, 120, seed + 2, 2)
    tone = 0.11 + 0.05 * which * (chips < 0.45) + 0.04 * (broad - 0.5) + 0.03 * grit
    tone = tone * (1.0 - 0.45 * wet)
    image = np.stack([tone, tone * 0.98, tone * 0.96], axis=-1)
    rough = (0.92 - 0.2 * (chips < 0.3) - 0.1 * broad) * (1.0 - 0.7 * wet) + 0.05
    return Maps(clamp01(image), clamp01(rough), np.zeros((size, size)), 0.5 * (chips < 0.45) * which + 0.3 * grit)


def bark_rings_maps(size: int, seed: int = 0, colour: Sequence[float] = (0.26, 0.2, 0.15), rings: int = 18) -> Maps:
    """A palm trunk's bark: raised ring scars round the trunk (v runs along it) with vertical fibres between them."""
    y = np.arange(size)[:, None] / size
    ring = 0.5 + 0.5 * np.cos(2 * math.pi * (y * rings + 0.5 * fbm2(size, 3, 6, seed, 2)))
    ring = ring ** 0.7
    fibres = fbm2(size, 64, 4, seed + 1, 3)
    crack = fbm2(size, 24, 3, seed + 2, 3)
    value = (0.55 + 0.55 * ring * (0.6 + 0.6 * fibres) - 0.28 * (crack > 0.62) - 0.15 * (1 - ring)) * np.ones((size, size))
    tint = _linear(colour)
    image = tint[None, None, :] * value[..., None]
    moss = fbm2(size, 5, 5, seed + 3, 3)
    image = image * (1 - 0.25 * (moss[..., None] > 0.62)) + np.array([0.02, 0.05, 0.015]) * 0.3 * (moss[..., None] > 0.62)
    return Maps(clamp01(image), clamp01(0.75 + 0.2 * (1 - ring)), np.zeros((size, size)), 0.8 * ring + 0.3 * fibres - 0.4 * (crack > 0.62))


# --- text ------------------------------------------------------------------------------------------------------

_FONTS = (
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/open-sans/OpenSans-ExtraBold.ttf',
    'DejaVuSans-Bold.ttf', 'Arial Bold.ttf', 'arialbd.ttf',
)
_CONDENSED = (
    '/usr/share/fonts/truetype/open-sans/OpenSans-CondBold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf',
    'DejaVuSansCondensed-Bold.ttf', 'arialbd.ttf',
)


@lru_cache(maxsize=64)
def font(size: int, condensed: bool = False) -> Any:
    """A bold sans font ``size`` pixels tall from the first installed of a short list, or PIL's own."""
    for name in (_CONDENSED if condensed else _FONTS):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def text_image(lines: Sequence[str], size: tuple[int, int], colour: Sequence[int] = (255, 255, 255),
               background: Sequence[int] = (0, 0, 0, 0), condensed: bool = False, margin: float = 0.08,
               line_gap: float = 0.1) -> Image.Image:
    """Centred lines of text sized to fill an RGBA picture of ``size`` (width, height), the lines of one size."""
    width, height = size
    image = Image.new('RGBA', size, tuple(background) if len(background) == 4 else (*background, 255))
    draw = ImageDraw.Draw(image)
    low, high = 4, height
    while low < high:
        mid = (low + high + 1) // 2
        face = font(mid, condensed)
        extents = [draw.textbbox((0, 0), line, font=face) for line in lines]
        needed_w = max(e[2] - e[0] for e in extents)
        needed_h = sum(e[3] - e[1] for e in extents) + line_gap * mid * (len(lines) - 1)
        if needed_w <= width * (1 - 2 * margin) and needed_h <= height * (1 - 2 * margin):
            low = mid
        else:
            high = mid - 1
    face = font(low, condensed)
    extents = [draw.textbbox((0, 0), line, font=face) for line in lines]
    total = sum(e[3] - e[1] for e in extents) + line_gap * low * (len(lines) - 1)
    y = (height - total) / 2.0
    for line, extent in zip(lines, extents):
        w, h = extent[2] - extent[0], extent[3] - extent[1]
        draw.text(((width - w) / 2.0 - extent[0], y - extent[1]), line, font=face, fill=tuple(colour))
        y += h + line_gap * low
    return image


# --- foliage ---------------------------------------------------------------------------------------------------

def _bezier(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, steps: int) -> np.ndarray:
    t = np.linspace(0.0, 1.0, steps)[:, None]
    return np.asarray((1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2)


def _fill_matte(image: Image.Image, colour: tuple[int, int, int]) -> Image.Image:
    """The picture with the colour of its transparent texels set to ``colour``, so a filtered edge does not pick up a halo."""
    flat = Image.new('RGBA', image.size, (*colour, 0))
    flat.alpha_composite(image)
    r, g, b, a = flat.split()
    # keep alpha, take the colour of what is drawn and the matte elsewhere
    back = Image.new('RGB', image.size, colour)
    back.paste(image.convert('RGB'), mask=a.point(lambda v: 255 if v > 8 else 0))
    return Image.merge('RGBA', (*back.split(), a))


@lru_cache(maxsize=8)
def frond_image(width: int = 384, height: int = 1024, seed: int = 0, leaflets: int = 46, dry: float = 0.0) -> Image.Image:
    """A palm frond, its base at the bottom of the picture and its tip at the top: a midrib with ``leaflets`` leaflets a side, long in the middle and short at the ends, drooping.

    RGBA, alpha 0 between the leaflets, for a card that is cut out by its alpha.  ``dry`` browns the leaflets for a dead frond.
    """
    scale = 2
    W, H = width * scale, height * scale
    image = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    centre = W / 2.0
    top = H * 0.02
    bottom = H * 0.99

    def green(t: float, shade: float) -> tuple[int, int, int, int]:
        fresh = np.array([28, 82, 24]) * (0.75 + 0.5 * shade) + np.array([34, 36, 0]) * t * (0.4 + shade * 0.3)
        brown = np.array([128, 96, 52]) * (0.6 + 0.5 * shade)
        mixed = fresh * (1 - dry) + brown * dry
        return (int(min(255, mixed[0])), int(min(255, mixed[1])), int(min(255, mixed[2])), 255)

    # the midrib is nearly straight and a little wobbly
    ys = np.linspace(bottom, top, 200)
    wobble = (rng.random() - 0.5) * W * 0.02
    xs = centre + wobble * np.sin(np.linspace(0, math.pi, 200))
    draw.line(list(zip(xs, ys)), fill=(96, 120, 58, 255) if not dry else (118, 92, 60, 255), width=int(W * 0.018))
    for side in (-1, 1):
        for index in range(leaflets):
            t = 0.07 + 0.91 * index / (leaflets - 1)
            row = int(t * 199)
            rx, ry = xs[row], ys[row]
            envelope = math.sin(math.pi * min(1.0, 0.18 + 0.82 * (1 - t) ** 0.9 * 1.0)) * (1 - 0.35 * t) + 0.15
            reach = (W * 0.5 - 6) * min(1.0, envelope) * (0.88 + 0.24 * rng.random())
            forward = 0.95 - 0.55 * t
            angle = math.atan2(forward, 1.0)
            direction = np.array([side * math.cos(angle), -math.sin(angle)])
            p0 = np.array([rx, ry])
            p2 = p0 + direction * reach
            p2[1] += reach * 0.18          # the leaflet hangs
            p1 = p0 + direction * reach * 0.55 + np.array([0.0, -reach * 0.07])
            curve = _bezier(p0, p1, p2, 14)
            widths = (W * 0.014) * (1.0 - 0.8 * np.linspace(0, 1, 14) ** 1.3) + 1.0
            left = curve + np.stack([np.zeros(14), -widths], axis=1)
            right = curve + np.stack([np.zeros(14), widths], axis=1)
            shade = float(rng.random())
            polygon = [tuple(p) for p in left] + [tuple(p) for p in right[::-1]]
            draw.polygon(polygon, fill=green(t, shade))
            draw.line([tuple(p) for p in curve[:11]], fill=green(t, shade + 0.6), width=2)
    small = image.resize((width, height), Image.Resampling.LANCZOS)
    return _fill_matte(small, (30, 78, 26) if not dry else (110, 84, 48))


@lru_cache(maxsize=8)
def leaf_cluster_image(size: int = 512, seed: int = 0, leaves: int = 70, tone: tuple[int, int, int] = (46, 92, 34)) -> Image.Image:
    """A spray of broad leaves, as many as ``leaves`` of them drawn pointing outward from the middle, on a transparent ground, for a canopy card."""
    scale = 2
    S = size * scale
    image = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    centre = np.array([S / 2.0, S * 0.62])
    for _ in range(leaves):
        angle = (rng.random() - 0.5) * math.pi * 1.7 - math.pi / 2
        reach = S * (0.1 + 0.34 * rng.random() ** 0.7)
        base = centre + np.array([math.cos(angle), math.sin(angle)]) * reach * 0.3
        tip = centre + np.array([math.cos(angle), math.sin(angle)]) * reach
        along = tip - base
        length = float(np.linalg.norm(along))
        side = np.array([-along[1], along[0]]) / max(length, 1e-6)
        halfwidth = length * (0.28 + 0.1 * rng.random())
        t = np.linspace(0, 1, 12)
        profile = np.sin(math.pi * t ** 0.8) * halfwidth
        left = [tuple(base + along * ti + side * w) for ti, w in zip(t, profile)]
        right = [tuple(base + along * ti - side * w) for ti, w in zip(t[::-1], profile[::-1])]
        shade = 0.7 + 0.6 * rng.random()
        colour = (int(tone[0] * shade), int(tone[1] * shade), int(tone[2] * shade), 255)
        draw.polygon(left + right, fill=colour)
        draw.line([tuple(base), tuple(tip)], fill=(int(tone[0] * shade * 1.4), int(tone[1] * shade * 1.35), int(tone[2] * shade * 1.2), 255), width=3)
    small = image.resize((size, size), Image.Resampling.LANCZOS)
    return _fill_matte(small, tone)


@lru_cache(maxsize=8)
def grass_image(size: int = 256, seed: int = 0, blades: int = 26) -> Image.Image:
    """A tuft of grass blades fanning up from the bottom edge of a transparent picture."""
    scale = 3
    S = size * scale
    image = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    for _ in range(blades):
        x0 = S * (0.25 + 0.5 * rng.random())
        lean = (rng.random() - 0.5) * S * 0.7
        height = S * (0.45 + 0.5 * rng.random())
        p0 = np.array([x0, S * 1.0])
        p2 = np.array([x0 + lean, S - height])
        p1 = np.array([x0 + lean * 0.15, S - height * 0.6])
        curve = _bezier(p0, p1, p2, 16)
        widths = S * 0.012 * (1 - np.linspace(0, 1, 16) ** 1.5) + 0.8
        left = [tuple(p + [-w, 0]) for p, w in zip(curve, widths)]
        right = [tuple(p + [w, 0]) for p, w in zip(curve[::-1], widths[::-1])]
        shade = 0.6 + 0.7 * rng.random()
        draw.polygon(left + right, fill=(int(95 * shade), int(150 * shade), int(45 * shade), 255))
    small = image.resize((size, size), Image.Resampling.LANCZOS)
    return _fill_matte(small, (80, 120, 36))
