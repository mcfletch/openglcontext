"""Plants of the bridge scene: lawn, blades of grass, leafy shrubs, flowering shrubs and clipped hedges.  NumPy and Pillow, no GL.

A shrub is cards cut out by the alpha of a picture of leaves (a sprig with a twig and a few leaves with veins) set round a skeleton of branches.  Every card's vertex
normals bend away from the shrub's centre, so it shades as a rounded mass whatever way its cards face, and the cards are two-sided and let light through
(``diffuseTransmission``).  The leaves are a picture in a few tints and each card wears one of them, so no two neighbours are the same green.  Grass is blades, each a tapered
strip of one to three triangles with a colour at every vertex (:func:`blades`), over a lawn mesh whose own vertices carry the lawn's colour and which wears a tile of turf
(:func:`lawn_detail_maps`), so the ground between the blades has the same hue as the blades and nothing is a picture of grass.  :class:`Flora` gathers what the scene plants
into static meshes by material and by square of ground, which the pass pools.  The same ``seed`` plants the same garden.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from OpenGLContext.bin.showcase import build
from OpenGLContext.bin.showcase.assets import kit
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.surfaces import Geometry, Maps

__all__ = ['Flora', 'LEAF_TINTS', 'LawnField', 'Species', 'SPECIES', 'blades', 'cards', 'hedge_maps', 'lawn_detail_maps', 'leaf_material', 'lawn_maps', 'sprig_image']

#: The tints a leaf card is given: each multiplies the picture's colour.  Fresh, mid, dark, sun-yellowed and new growth.
LEAF_TINTS: tuple[tuple[float, float, float], ...] = ((1.0, 1.0, 1.0), (0.82, 0.9, 0.7), (0.62, 0.78, 0.66), (1.2, 1.1, 0.7), (1.15, 0.95, 0.75))
_SUPER = 2
GOLDEN = math.pi * (3.0 - math.sqrt(5.0))


@dataclass(frozen=True)
class Species:
    """A kind of shrub: its leaf picture, flowers (a colour in sRGB or None), the number of cards per square metre of its surface, the card's size in
    metres, how rounded it stands (the share of the card's normal that points away from the centre) and the bark of its stems."""

    name: str
    leaf: tuple[int, int, int]
    flower: tuple[int, int, int] | None
    cards: float
    size: float
    shell: float
    bark: tuple[float, float, float]


SPECIES: dict[str, Species] = {
    'laurel': Species('laurel', (46, 92, 38), None, 150.0, 0.34, 0.6, (0.07, 0.045, 0.03)),
    'olive': Species('olive', (96, 120, 64), None, 190.0, 0.30, 0.55, (0.09, 0.07, 0.05)),
    'hydrangea': Species('hydrangea', (62, 112, 44), (214, 150, 200), 140.0, 0.38, 0.55, (0.10, 0.07, 0.05)),
    'white': Species('white', (58, 106, 48), (240, 238, 228), 140.0, 0.36, 0.55, (0.08, 0.06, 0.04)),
    'lavender': Species('lavender', (110, 128, 100), (124, 96, 184), 260.0, 0.22, 0.5, (0.12, 0.1, 0.07)),
}


# --- pictures -------------------------------------------------------------------------------------------------------

def _rgb(colour: Sequence[float], light: float) -> tuple[int, int, int]:
    r, g, b = (int(max(0, min(255, c * light))) for c in colour)
    return (r, g, b)


def _leaf(draw: ImageDraw.ImageDraw, base: tuple[float, float], angle: float, length: float, colour: tuple[int, int, int], rng: np.random.Generator,
          breadth: float = 0.36) -> None:
    """A leaf from ``base`` along ``angle``: a pointed oval with a midrib, side veins, a darker edge and a lit half."""
    steps = 14
    ts = np.linspace(0.0, 1.0, steps)
    half = breadth * length * np.sin(math.pi * ts ** 0.75) * (1.0 - 0.15 * ts)
    c, s = math.cos(angle), math.sin(angle)
    left = [(base[0] + c * t * length - s * h, base[1] + s * t * length + c * h) for t, h in zip(ts, half)]
    right = [(base[0] + c * t * length + s * h, base[1] + s * t * length - c * h) for t, h in zip(ts, half)]
    shade = rng.uniform(0.78, 1.18)
    outline = _rgb(colour, 0.55 * shade)
    draw.polygon(left + right[::-1], fill=_rgb(colour, shade), outline=outline)
    # the half toward the light is brighter
    draw.polygon(left + [(base[0] + c * t * length, base[1] + s * t * length) for t in ts[::-1]], fill=_rgb(colour, shade * 1.18))
    tip = (base[0] + c * length * 0.96, base[1] + s * length * 0.96)
    draw.line([base, tip], fill=_rgb(colour, shade * 1.45), width=max(1, int(length / 28)))
    for t in (0.25, 0.45, 0.65, 0.82):
        mid = (base[0] + c * t * length, base[1] + s * t * length)
        spread = breadth * length * math.sin(math.pi * t ** 0.75) * 0.8
        for side in (-1.0, 1.0):
            end = (mid[0] + c * 0.18 * length - side * s * spread, mid[1] + s * 0.18 * length + side * c * spread)
            draw.line([mid, end], fill=_rgb(colour, shade * 1.3), width=1)


def sprig_image(seed: int = 0, colour: tuple[int, int, int] = (60, 108, 44), flower: tuple[int, int, int] | None = None, size: int = 256) -> Image.Image:
    """A sprig, ``size`` pixels square, on a transparent ground: a curving twig that leaves the bottom middle with leaves in pairs along it, their
    size falling toward the tip, and clusters of small flowers at the ends where ``flower`` (sRGB) is given.  Leaves are 9 to 25 per cent of the height."""
    rng = np.random.default_rng(seed)
    big = size * _SUPER
    image = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    x, y = big * 0.5, big * 0.97
    heading = -math.pi / 2 + rng.uniform(-0.25, 0.25)
    bend = rng.uniform(-0.35, 0.35)
    twig = [(x, y)]
    count = 6
    step = big * 0.82 / count
    for _ in range(count):
        heading += bend * 0.18 + rng.normal(0, 0.05)
        x, y = x + math.cos(heading) * step, y + math.sin(heading) * step
        twig.append((x, y))
    draw.line(twig, fill=(58, 42, 28, 255), width=max(2, big // 60))
    for k in range(1, count + 1):
        along = math.atan2(twig[k][1] - twig[k - 1][1], twig[k][0] - twig[k - 1][0])
        length = big * (0.25 - 0.1 * k / count) * rng.uniform(0.85, 1.15)
        for side in (-1.0, 1.0):
            _leaf(draw, twig[k - 1], along + side * rng.uniform(0.7, 1.15), length, colour, rng)
    _leaf(draw, twig[-1], heading, big * 0.2, colour, rng)
    if flower is not None:
        for _ in range(3 + int(rng.integers(0, 3))):
            fx, fy = twig[-1][0] + rng.normal(0, big * 0.1), twig[-1][1] + rng.normal(0, big * 0.07)
            for _ in range(7):
                px, py = fx + rng.normal(0, big * 0.035), fy + rng.normal(0, big * 0.035)
                r = big * rng.uniform(0.018, 0.03)
                lit = rng.uniform(0.85, 1.1)
                draw.ellipse((px - r, py - r, px + r, py + r), fill=(*_rgb(flower, lit), 255), outline=(*_rgb(flower, 0.7), 255))
    return image.resize((size, size), Image.Resampling.LANCZOS)


def leaf_material(picture: Image.Image, tint: Sequence[float] = (1.0, 1.0, 1.0), transmission: tuple[float, tuple[float, float, float]] = (0.3, (0.4, 0.62, 0.15)),
                  roughness: float = 0.55) -> PhysicalMaterial:
    """A material wearing ``picture``'s colour and alpha, two-sided leaf stuff: ``tint`` multiplies the picture, and ``transmission`` (a share and a
    colour, linear) is the light a leaf lets through to its other side."""
    material = PhysicalMaterial(baseTexture=ImageDataTexture(image=picture.convert('RGBA')), baseColor=tuple(tint), metallic=0.0, roughness=roughness)
    material.diffuseTransmission = transmission[0]
    material.diffuseTransmissionColor = transmission[1]
    return material


# --- maps --------------------------------------------------------------------------------------------------------------

def _value(rng: np.random.Generator, shape: tuple[int, int], cell: float) -> np.ndarray:
    """Smooth noise 0 to 1 over ``shape`` (rows, columns) whose features are ``cell`` pixels across."""
    rows, columns = shape
    grid = rng.random((int(rows / cell) + 4, int(columns / cell) + 4)).astype('f4')
    image = Image.fromarray(grid, 'F').resize((int(grid.shape[1] * cell), int(grid.shape[0] * cell)), Image.Resampling.BICUBIC)
    return np.asarray(image, 'f4')[int(cell):int(cell) + rows, int(cell):int(cell) + columns]


def _fbm(rng: np.random.Generator, shape: tuple[int, int], cell: float, octaves: int = 4) -> np.ndarray:
    """Fractal noise over ``shape``: ``octaves`` of :func:`_value`, the first with features ``cell`` pixels across and each next half that."""
    total, amplitude, norm = np.zeros(shape, 'f4'), 1.0, 0.0
    for octave in range(octaves):
        total += amplitude * _value(rng, shape, max(2.0, cell / 2 ** octave))
        norm += amplitude
        amplitude *= 0.5
    return total / norm


def _smooth(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lawn_maps(extent: tuple[float, float] = (12.0, 8.0), px_per_m: float = 80.0, seed: int = 51, *, edge: float = 0.0,
              paths: Sequence[tuple[float, float]] = (), worn: float = 0.0, specks: bool = True) -> Maps:
    """A lawn of ``extent`` metres (along x, across the bank) that does not repeat: mown in stripes along x, broad patches of lush, yellowed and straw grass,
    clover with white flowers, dandelions, leaf litter, bare earth under the worn places and a desire path.

    ``edge`` is the metres of long, dark growth at the top of the map along a kerb; ``paths`` are ``(along, width)``, the fraction of the map's length and the metres
    of a trodden path running across the bank; ``worn`` from 0 to 1 is how much of the lawn is trodden bare in patches.  Without ``specks`` the flowers, dandelions and leaf litter, which are a pixel or two, are left out, as a map read
    for its colour at a metre's scale wants."""
    width, height = int(round(extent[0] * px_per_m)), int(round(extent[1] * px_per_m))
    shape = (height, width)
    rng = np.random.default_rng(seed)
    xs = (np.arange(width) + 0.5) / px_per_m
    ys = (np.arange(height) + 0.5) / px_per_m
    metre = px_per_m
    broad, mid, fine, blade = _fbm(rng, shape, 9.0 * metre), _fbm(rng, shape, 2.6 * metre), _fbm(rng, shape, 0.18 * metre, 3), rng.random(shape).astype('f4')
    lush, yellow, dark = np.array([0.07, 0.14, 0.03], 'f4'), np.array([0.17, 0.21, 0.05], 'f4'), np.array([0.04, 0.08, 0.025], 'f4')
    straw, earth = np.array([0.32, 0.26, 0.1], 'f4'), np.array([0.12, 0.085, 0.05], 'f4')
    pick = _smooth(0.35, 0.65, broad)[..., None]
    base = dark + (lush - dark) * _smooth(0.2, 0.7, mid)[..., None]
    base = base * (1.0 - pick) + yellow * pick * (0.7 + 0.5 * mid[..., None])
    stripe = 0.5 + 0.5 * np.sin(2.0 * math.pi * ys / 1.3)[:, None]
    base = base * (0.88 + 0.2 * stripe[..., None] * (0.6 + 0.4 * broad[..., None]))
    dry = _smooth(0.58, 0.8, _fbm(rng, shape, 7.0 * metre, 3) * 0.7 + 0.3 * mid)
    base = base * (1.0 - 0.75 * dry[..., None]) + straw * dry[..., None] * (0.7 + 0.6 * blade[..., None])
    base = base * (0.78 + 0.5 * fine[..., None]) * (0.9 + 0.2 * blade[..., None])
    # clover patches: paler blue-green, with a scatter of white flowers
    clover = _smooth(0.62, 0.78, _fbm(rng, shape, 1.4 * metre, 2)) * (1.0 - dry)
    base = base * (1.0 - 0.6 * clover[..., None]) + np.array([0.1, 0.27, 0.07], 'f4') * clover[..., None] * (0.7 + 0.5 * fine[..., None])
    flowers = (rng.random(shape) > 0.9985).astype('f4') * clover * float(specks)
    flowers = np.asarray(Image.fromarray((flowers * 255).astype('u1')).filter(ImageFilter.MaxFilter(3)), 'f4') / 255.0
    base = base * (1.0 - flowers[..., None]) + np.array([0.7, 0.68, 0.6], 'f4') * flowers[..., None]
    dandelions = (rng.random(shape) > 0.99985).astype('f4') * float(specks)
    dandelions = np.asarray(Image.fromarray((dandelions * 255).astype('u1')).filter(ImageFilter.MaxFilter(3)), 'f4') / 255.0
    base = base * (1.0 - dandelions[..., None]) + np.array([0.7, 0.5, 0.03], 'f4') * dandelions[..., None]
    # trodden ground: a path, and bare patches that follow the noise
    bare = np.zeros(shape, 'f4')
    for along, breadth in paths:
        wander = (_fbm(rng, (height, 8), 1.8 * metre, 2)[:, 0] - 0.5) * 1.6
        centre = along * extent[0] + wander
        distance = np.abs(xs[None, :] - centre[:, None])
        bare = np.maximum(bare, _smooth(breadth * 0.5 + 0.35, breadth * 0.5 - 0.1, distance) * (0.55 + 0.45 * fine))
    if worn > 0.0:
        bare = np.maximum(bare, _smooth(1.0 - 0.35 * worn, 1.0, _fbm(rng, shape, 5.0 * metre, 3)) * (0.5 + 0.5 * fine))
    base = base * (1.0 - bare[..., None]) + earth * bare[..., None] * (0.6 + 0.9 * fine[..., None])
    # leaf litter: small brown and yellow flecks, thicker under where the ground is dark
    litter = (rng.random(shape) > 0.9992).astype('f4') * float(specks)
    litter = np.asarray(Image.fromarray((litter * 255).astype('u1')).filter(ImageFilter.GaussianBlur(0.8)), 'f4')
    litter = np.clip(litter / max(float(litter.max()), 1e-6) * 2.0, 0.0, 1.0)
    tone = rng.random(shape).astype('f4')[..., None]
    base = base * (1.0 - 0.9 * litter[..., None]) + (np.array([0.17, 0.08, 0.025], 'f4') * (1.0 - tone) + np.array([0.3, 0.22, 0.04], 'f4') * tone) * 0.9 * litter[..., None]
    if edge > 0.0:
        band = _smooth(edge, 0.0, ys)[:, None] * (0.6 + 0.4 * _fbm(rng, shape, 0.9 * metre, 3))
        base = base * (1.0 - 0.55 * band[..., None]) + dark * 0.9 * band[..., None]
    roughness = np.clip(0.86 + 0.1 * blade - 0.1 * clover - 0.12 * bare, 0.0, 1.0)
    relief = np.clip(0.5 + 0.35 * blade + 0.25 * fine - 0.35 * bare - 0.25 * stripe[..., None][..., 0], 0.0, 1.0)
    return Maps(np.clip(base, 0.0, 1.0), roughness, np.zeros(shape, 'f4'), relief)


def hedge_maps(size: int = 512, seed: int = 3, colour: tuple[int, int, int] = (48, 96, 36), metre: float = 0.5) -> Maps:
    """A clipped hedge's surface, ``metre`` metres square: several hundred small leaves laid over one another, each its own shade with a lit edge, dark gaps between
    them, so that the normal map reads as a mass of leaves."""
    rng = np.random.default_rng(seed)
    big = size * 2
    colour_layer = Image.new('RGB', (big, big), _rgb(colour, 0.3))
    height_layer = Image.new('L', (big, big), 30)
    draw, hdraw = ImageDraw.Draw(colour_layer), ImageDraw.Draw(height_layer)
    leaves = int(1900 * (metre / 0.5) ** 2) + 600
    order = rng.random(leaves)
    for k in np.argsort(order):
        # a leaf, wrapping at the edges so that the picture tiles
        x, y = rng.random() * big, rng.random() * big
        length = big * rng.uniform(0.022, 0.045)
        angle = rng.uniform(0, 2 * math.pi)
        lit = rng.uniform(0.8, 1.2) * (0.78 + 0.34 * order[k])
        steps = 8
        ts = np.linspace(0, 1, steps)
        half = 0.4 * length * np.sin(math.pi * ts ** 0.8)
        c, s = math.cos(angle), math.sin(angle)
        left = [(x + c * t * length - s * h, y + s * t * length + c * h) for t, h in zip(ts, half)]
        right = [(x + c * t * length + s * h, y + s * t * length - c * h) for t, h in zip(ts, half)]
        outline = left + right[::-1]
        for dx in (-big, 0, big):
            for dy in (-big, 0, big):
                if -length < x + dx < big + length and -length < y + dy < big + length:
                    shifted = [(px + dx, py + dy) for px, py in outline]
                    draw.polygon(shifted, fill=_rgb(colour, lit), outline=_rgb(colour, lit * 0.6))
                    hdraw.polygon(shifted, fill=int(70 + 150 * order[k]))
    picture = np.asarray(colour_layer.resize((size, size), Image.Resampling.LANCZOS), 'f4') / 255.0
    heights = np.asarray(height_layer.resize((size, size), Image.Resampling.LANCZOS), 'f4') / 255.0
    base = picture ** 2.2
    return Maps(np.clip(base, 0, 1), np.full((size, size), 0.7, 'f4'), np.zeros((size, size), 'f4'), heights)


def lawn_detail_maps(size: int = 1024, metres: float = 1.6, seed: int = 7) -> Maps:
    """A tile of turf ``metres`` across that repeats, in neutral grey that a colour per vertex tints: a dark mat of thatch under thousands of blades seen from above
    (each a tapered stroke, lighter toward its tip), clover leaflets, and soil in the gaps; The height map carries the blades."""
    rng = np.random.default_rng(seed)
    big = size * 2
    layer = Image.new('L', (big, big), 38)
    height = Image.new('L', (big, big), 40)
    draw, hdraw = ImageDraw.Draw(layer), ImageDraw.Draw(height)
    per_metre = big / metres
    blades_count = int(metres * metres * 11000)
    order = rng.random(blades_count)
    for k in np.argsort(order):
        x, y = rng.random() * big, rng.random() * big
        length = per_metre * rng.uniform(0.016, 0.05)
        angle = rng.uniform(0.0, 2.0 * math.pi)
        bend = rng.normal(0.0, 0.5)
        width = per_metre * rng.uniform(0.0011, 0.0022)
        tone = rng.uniform(0.4, 0.85) * (0.55 + 0.45 * order[k])
        points = []
        for t in np.linspace(0.0, 1.0, 5):
            a = angle + bend * t
            points.append((x + math.cos(a) * length * t, y + math.sin(a) * length * t))
        left = [(px - math.sin(angle) * width * (1.0 - t) , py + math.cos(angle) * width * (1.0 - t)) for (px, py), t in zip(points, np.linspace(0, 1, 5))]
        right = [(px + math.sin(angle) * width * (1.0 - t), py - math.cos(angle) * width * (1.0 - t)) for (px, py), t in zip(points, np.linspace(0, 1, 5))]
        outline = left + right[::-1]
        for dx in (-big, 0, big):
            for dy in (-big, 0, big):
                if -length < x + dx < big + length and -length < y + dy < big + length:
                    shifted = [(px + dx, py + dy) for px, py in outline]
                    draw.polygon(shifted, fill=int(255 * tone ** 1.2))
                    hdraw.polygon(shifted, fill=int(60 + 190 * order[k]))
    for _ in range(int(metres * metres * 9)):
        x, y = rng.random() * big, rng.random() * big
        r = per_metre * rng.uniform(0.006, 0.011)
        for dx in (-big, 0, big):
            for dy in (-big, 0, big):
                if -r < x + dx < big + r and -r < y + dy < big + r:
                    for ox, oy in ((0.0, -0.7), (0.65, 0.4), (-0.65, 0.4)):
                        draw.ellipse((x + dx + ox * r - r * 0.6, y + dy + oy * r - r * 0.6, x + dx + ox * r + r * 0.6, y + dy + oy * r + r * 0.6), fill=int(150 + 40 * rng.random()))
                        hdraw.ellipse((x + dx + ox * r - r * 0.6, y + dy + oy * r - r * 0.6, x + dx + ox * r + r * 0.6, y + dy + oy * r + r * 0.6), fill=230)
    grey = np.asarray(layer.resize((size, size), Image.Resampling.LANCZOS), 'f4') / 255.0
    heights = np.asarray(height.resize((size, size), Image.Resampling.LANCZOS), 'f4') / 255.0
    linear = np.clip(grey ** 1.6 * 1.1, 0.02, 1.0)
    base = np.stack([linear * 1.03, linear, linear * 0.95], axis=-1)
    return Maps(base, np.clip(0.88 - 0.12 * heights, 0.0, 1.0).astype('f4'), np.zeros((size, size), 'f4'), heights)


class LawnField:
    """The colour of the lawn over the bank: a low-resolution picture of :func:`lawn_maps` read at a point by its x and its distance along the bank's profile, bilinear, linear RGB."""

    def __init__(self, maps: Maps, x0: float, x1: float, length: float) -> None:
        self.picture = np.asarray(maps.base, 'f4')
        self.x0, self.x1, self.length = x0, x1, length

    def at(self, x: np.ndarray, run: np.ndarray) -> np.ndarray:
        """The colours, ``(N, 3)``, at ``x`` metres along and ``run`` metres down the profile; points beyond the picture take its edge."""
        rows, columns = self.picture.shape[:2]
        u = np.clip((np.asarray(x, 'f8') - self.x0) / (self.x1 - self.x0), 0.0, 1.0) * (columns - 1)
        v = np.clip(np.asarray(run, 'f8') / self.length, 0.0, 1.0) * (rows - 1)
        c0, r0 = np.floor(u).astype(int), np.floor(v).astype(int)
        c1, r1 = np.minimum(c0 + 1, columns - 1), np.minimum(r0 + 1, rows - 1)
        fu, fv = (u - c0)[:, None], (v - r0)[:, None]
        top = self.picture[r0, c0] * (1 - fu) + self.picture[r0, c1] * fu
        bottom = self.picture[r1, c0] * (1 - fu) + self.picture[r1, c1] * fu
        return np.asarray(top * (1 - fv) + bottom * fv)


def blades(points: np.ndarray, rng: np.random.Generator, ground: np.ndarray, *, count: int = 10, height: tuple[float, float] = (0.12, 0.28), spread: float = 0.1,
           width: tuple[float, float] = (0.006, 0.012), lean: tuple[float, float] = (0.05, 0.4), scale: np.ndarray | float = 1.0, fade: np.ndarray | float = 0.0,
           segments: int = 2) -> tuple[Geometry, np.ndarray]:
    """A tuft of ``count`` blades standing at each of ``points`` (T, 3), as one mesh and a colour for each vertex.

    A blade is a tapered strip of ``segments`` quads and a tip, ``height`` metres tall times ``scale`` (a number or one for each tuft), leaning a fraction ``lean`` of its height
    in a random direction and standing within ``spread`` metres of the point.  Its colour runs from the dark of its foot, a fraction of the lawn's ``ground`` colour there, to the
    lighter and yellower tip, with a share of straw-coloured blades; ``fade`` (0 to 1, one for each tuft) takes the colour toward the ground's.  Normals tilt toward the sky, so
    a field of them shades as a surface and not as a pile of triangles, and the mesh is for a two-sided material."""
    tufts = len(points)
    shape = (tufts, count)
    centre = np.asarray(points, 'f8')[:, None, :]
    radius = spread * np.sqrt(rng.random(shape))
    turn = rng.uniform(0.0, 2.0 * math.pi, shape)
    base = centre + np.stack([np.cos(turn) * radius, np.zeros(shape), np.sin(turn) * radius], axis=-1)
    tall = rng.uniform(*height, shape) * np.broadcast_to(np.asarray(scale, 'f8').reshape(-1, 1) if np.ndim(scale) else scale, shape)
    heading = rng.uniform(0.0, 2.0 * math.pi, shape)
    away = np.stack([np.cos(heading), np.zeros(shape), np.sin(heading)], axis=-1)
    side = np.stack([-np.sin(heading), np.zeros(shape), np.cos(heading)], axis=-1)
    reach = rng.uniform(*lean, shape) * tall
    broad = rng.uniform(*width, shape)
    levels = np.linspace(0.0, 1.0, segments + 1)
    rows = []
    for t in levels:
        # a blade curves: it rises faster than it leans at first
        offset = away * (reach * t ** 1.7)[..., None]
        rise = np.stack([np.zeros(shape), tall * (1.0 - 0.18 * t * t) * t, np.zeros(shape)], axis=-1)
        half = (broad * (1.0 - t) * 0.5)[..., None] * side
        rows.append((base + offset + rise - half, base + offset + rise + half))
    tip = base + away * reach[..., None] + np.stack([np.zeros(shape), tall * 0.82, np.zeros(shape)], axis=-1)
    vertices = [v for pair in rows[:-1] for v in pair] + [tip]
    # vertex order per blade: (left0, right0, left1, right1, ..., tip)
    positions = np.stack(vertices, axis=2).reshape(-1, 3)
    per_blade = len(vertices)
    # colours: foot, tip
    ground_c = np.asarray(ground, 'f8')[:, None, :]
    jitter = rng.uniform(0.75, 1.3, shape)[..., None]
    straw = (rng.random(shape) < 0.14)[..., None]
    yellow = rng.random(shape)[..., None]
    foot = ground_c * (0.5 + 0.2 * yellow) * jitter
    top = ground_c * np.array([1.5, 1.45, 1.1]) * (0.9 + 0.5 * yellow) * jitter
    top = np.where(straw, np.array([0.3, 0.24, 0.1]) * jitter, top)
    foot = np.where(straw, ground_c * np.array([1.1, 0.9, 0.7]) * 0.7, foot)
    amount = np.broadcast_to(np.asarray(fade, 'f8').reshape(-1, 1, 1) if np.ndim(fade) else fade, (tufts, 1, 1))
    top = top * (1.0 - 0.75 * amount) + ground_c * 0.75 * amount
    colours = []
    for k in range(per_blade - 1):
        t = levels[k // 2]
        colours.append(foot + (top - foot) * t ** 0.8)
    colours.append(top)
    colour = np.stack(colours, axis=2).reshape(-1, 3)
    # triangles: each pair of rows is a quad (two triangles), the last pair meets the tip
    base_index = (np.arange(tufts * count) * per_blade)[:, None]
    triangles = []
    for k in range(segments - 1):
        a, b, c, d = 2 * k, 2 * k + 1, 2 * k + 2, 2 * k + 3
        triangles += [[a, b, c], [b, d, c]]
    last = 2 * (segments - 1)
    triangles.append([last, last + 1, 2 * segments])
    tri = np.asarray(triangles)
    indices = (base_index[:, None, :] + tri[None, :, :].reshape(1, -1, 3)).reshape(-1)
    # normals: the strip's own, tilted toward the sky
    face = np.cross(side, np.array([0.0, 1.0, 0.0]) + away * 0.3)
    face /= np.maximum(np.linalg.norm(face, axis=-1, keepdims=True), 1e-9)
    shaded = face * 0.45 + np.array([0.0, 1.0, 0.0]) * 0.55
    shaded /= np.linalg.norm(shaded, axis=-1, keepdims=True)
    normals = np.repeat(shaded.reshape(-1, 1, 3), per_blade, axis=1).reshape(-1, 3)
    rgba = np.concatenate([np.clip(colour, 0.0, 4.0), np.ones((len(colour), 1))], axis=1)
    geometry = Geometry(positions.astype('f'), normals.astype('f'), np.zeros((len(positions), 2), 'f'), np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (len(positions), 1)),
                        indices.astype(np.uint32))
    return geometry, rgba.astype('f')


# --- cards -------------------------------------------------------------------------------------------------------------

def cards(centres: np.ndarray, size: np.ndarray | float, rng: np.random.Generator, *, away_from: np.ndarray | None = None, shell: float = 0.55,
          tilt: float = 0.6, upright: bool = False, aspect: float = 1.0, uv_rect: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)) -> Geometry:
    """A card of ``size`` metres (a number or one a card) standing with its foot at each of ``centres`` (N, 3), as one mesh.

    A card faces away from ``away_from`` (a point; the card's own foot's direction from it, plus a random ``tilt``) and is two-sided; its vertex normals are
    ``shell`` toward the direction from ``away_from`` to each corner and the rest the card's face, which shades a mass of cards as the rounded mass they make.
    An ``upright`` card stands up with its face turned about the vertical, as a blade's does.  ``aspect`` is width over height."""
    points = np.asarray(centres, 'f8').reshape(-1, 3)
    count = len(points)
    sizes = np.broadcast_to(np.asarray(size, 'f8'), (count,))
    origin = np.zeros(3) if away_from is None else np.asarray(away_from, 'f8')
    out = points - origin
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    if upright:
        angle = rng.uniform(0.0, math.pi, count)
        normal = np.stack([np.cos(angle), np.zeros(count), np.sin(angle)], axis=1)
        v = np.tile(np.array([0.0, 1.0, 0.0]), (count, 1))
        lean = rng.normal(0.0, tilt, (count, 2))
        v = v + np.stack([lean[:, 0], np.zeros(count), lean[:, 1]], axis=1)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        u = np.cross(v, normal)
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9)
    else:
        normal = out + rng.normal(0.0, tilt, (count, 3))
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
        reference = np.where(np.abs(normal[:, 1:2]) > 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
        u = np.cross(reference, normal)
        u /= np.linalg.norm(u, axis=1, keepdims=True)
        v = np.cross(normal, u)
        spin = rng.uniform(-0.9, 0.9, count)
        cs, sn = np.cos(spin)[:, None], np.sin(spin)[:, None]
        u, v = cs * u + sn * v, cs * v - sn * u
    half = (sizes * aspect * 0.5)[:, None]
    tall = sizes[:, None]
    corners = np.stack([points - u * half, points + u * half, points + u * half + v * tall, points - u * half + v * tall], axis=1)
    toward = corners - origin
    toward /= np.maximum(np.linalg.norm(toward, axis=2, keepdims=True), 1e-9)
    face = np.cross(u, v)
    face = np.where((np.sum(face * out, axis=1) < 0.0)[:, None], -face, face)
    bent = shell * toward + (1.0 - shell) * face[:, None, :]
    bent /= np.linalg.norm(bent, axis=2, keepdims=True)
    u0, v0, u1, v1 = uv_rect
    uv = np.tile(np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v0]], 'f4'), (count, 1, 1))
    tangents = np.concatenate([np.repeat(u[:, None, :], 4, axis=1), np.ones((count, 4, 1))], axis=2)
    base = (np.arange(count) * 4)[:, None]
    indices = (base + np.array([[0, 1, 2, 0, 2, 3]])).reshape(-1)
    # a card whose geometric normal opposes the face is wound the other way, since the stored normals say which side is the front
    wound = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    flipped = np.sum(wound * face, axis=1) < 0.0
    indices = indices.reshape(count, 6)
    indices[flipped] = indices[flipped][:, [0, 2, 1, 3, 5, 4]]
    return Geometry(corners.reshape(-1, 3).astype('f'), bent.reshape(-1, 3).astype('f'), uv.reshape(-1, 2), tangents.reshape(-1, 4).astype('f'),
                    indices.reshape(-1).astype(np.uint32))


def _sphere_points(rng: np.random.Generator, count: int, radii: np.ndarray, centre: np.ndarray, hollow: float = 0.55) -> np.ndarray:
    """``count`` points in an ellipsoid of ``radii`` about ``centre`` (the upper half only), most of them in the outer shell."""
    direction = rng.normal(size=(count, 3))
    direction[:, 1] = np.abs(direction[:, 1]) * 0.8 + 0.05
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    depth = hollow + (1.0 - hollow) * rng.random(count) ** 0.5
    points: np.ndarray = centre + direction * radii * depth[:, None]
    return points


# --- the scene's plants ------------------------------------------------------------------------------------------------

@dataclass
class Flora:
    """What the scene plants, gathered: ``plant_shrub``, ``plant_hedge`` and ``plant_tufts`` add; :meth:`shapes` answers static shapes merged by
    material and by square of ground of ``cell`` metres."""

    seed: int = 1
    cell: float = 48.0
    detail: float = 1.0
    _leaf: dict[Any, PhysicalMaterial] = field(default_factory=dict)
    _opaque: dict[Any, tuple[Any, list[Geometry], list[np.ndarray], bool]] = field(default_factory=dict)
    _masked: dict[Any, tuple[Any, list[Geometry], bool, bool, float]] = field(default_factory=dict)
    _pictures: dict[Any, Image.Image] = field(default_factory=dict)

    # -- materials --
    def _picture(self, key: tuple[Any, ...], make: Any) -> Image.Image:
        if key not in self._pictures:
            self._pictures[key] = make()
        return self._pictures[key]

    def leaf(self, species: str, variant: int, tint: int) -> PhysicalMaterial:
        """The material of ``species``'s sprig number ``variant`` in tint ``tint``."""
        key = (species, variant, tint)
        if key not in self._leaf:
            spec = SPECIES[species]
            picture = self._picture((species, variant), lambda: sprig_image(variant + 11 * len(species), spec.leaf, spec.flower, int(256 * max(0.5, self.detail))))
            self._leaf[key] = leaf_material(picture, LEAF_TINTS[tint])
        return self._leaf[key]

    def hedge_material(self, colour: tuple[int, int, int] = (48, 96, 36), variant: int = 0) -> Any:
        """The opaque material of a clipped hedge's surface."""
        key = ('hedge', colour, variant)
        if key not in self._leaf:
            self._leaf[key] = surfaces.pbr_material(hedge_maps(int(512 * max(0.5, self.detail)), 3 + variant, colour), relief=5.0, roughness=1.0, metallic=0.0)
        return self._leaf[key]

    # -- gathering --
    def _cell(self, geometry: Geometry) -> tuple[int, int]:
        centre = geometry.positions.mean(axis=0)
        return (int(math.floor(centre[0] / self.cell)), int(math.floor(centre[2] / self.cell)))

    def add_opaque(self, material: Any, geometry: Geometry, colors: np.ndarray | None = None, *, solid: bool = True) -> None:
        """Gather ``geometry`` in ``material``, not cut out by alpha; ``colors`` are a colour for each vertex, and a geometry of ``solid`` false is drawn from both sides."""
        key = (id(material), self._cell(geometry), colors is not None, solid)
        group = self._opaque.setdefault(key, (material, [], [], solid))
        group[1].append(geometry)
        if colors is not None:
            group[2].append(colors)

    def add_masked(self, material: Any, geometry: Geometry, *, casts: bool = True, solid: bool = False, cutoff: float = 0.5) -> None:
        """Gather ``geometry`` in ``material``, cut out where its alpha is under ``cutoff``; ``casts`` false leaves it out of the shadow rays."""
        key = (id(material), self._cell(geometry), casts, solid, cutoff)
        self._masked.setdefault(key, (material, [], casts, solid, cutoff))[1].append(geometry)

    def shapes(self) -> list[Any]:
        """The static shapes of everything gathered."""
        out = [build.static_shape(surfaces.merge(parts), material, solid=solid, colors=np.concatenate(colours) if colours else None)
               for material, parts, colours, solid in self._opaque.values()]
        for material, parts, casts, solid, cutoff in self._masked.values():
            out.append(build.static_shape(surfaces.merge(parts), material, cast_shadow=casts, alpha='MASK', cutoff=cutoff, solid=solid))
        return out

    # -- plants --
    def plant_shrub(self, species: str, at: Sequence[float], radius: float = 0.9, height: float | None = None, seed: int = 0) -> None:
        """A shrub of ``species`` standing at ``at`` (x, y, z), ``radius`` metres across its widest and ``height`` high (0.8 of the radius by default
        ... a rounded mound): stems from the root that fork, and cards of leaves over them, thinner inside so the stems show through."""
        spec = SPECIES[species]
        rng = np.random.default_rng(self.seed * 1000 + seed)
        x, y, z = (float(v) for v in at)
        height = float(height) if height is not None else radius * 1.15
        radii = np.array([radius, height * 0.5, radius])
        centre = np.array([x, y + height * 0.5, z])
        bark = self.bark(spec.bark)
        stems = 5 + int(radius * 3)
        for k in range(stems):
            angle = k * GOLDEN + rng.normal(0, 0.2)
            reach = radius * rng.uniform(0.45, 0.85)
            top = np.array([x + math.cos(angle) * reach, y + height * rng.uniform(0.7, 0.95), z + math.sin(angle) * reach])
            mid = np.array([x + math.cos(angle) * reach * 0.35, y + height * 0.35, z + math.sin(angle) * reach * 0.35])
            path = kit.bezier([(x, y - 0.02, z), tuple(mid), tuple(top)], 6)
            self.add_opaque(bark, kit.tube(path, np.linspace(0.028 * radius + 0.012, 0.01, len(path)), 5, 0.3))
            for _ in range(2):
                branch_at = path[int(rng.integers(2, len(path) - 1))]
                spread = rng.normal(0, 0.5, 3) * radius * 0.45
                spread[1] = abs(spread[1]) * 0.6
                twig = kit.bezier([tuple(branch_at), tuple(branch_at + spread * 0.5 + (0, 0.1, 0)), tuple(branch_at + spread + (0, 0.12, 0))], 4)
                self.add_opaque(bark, kit.tube(twig, np.linspace(0.011, 0.004, len(twig)), 4, 0.2))
        count = int(spec.cards * 2.0 * math.pi * radius ** 2 * 0.45 * min(1.0, 0.4 + self.detail))
        points = _sphere_points(rng, count, radii, centre)
        points[:, 1] = np.maximum(points[:, 1], y + 0.05)
        sizes = spec.size * rng.uniform(0.75, 1.3, count)
        variants = rng.integers(0, 3, count)
        tints = rng.choice(len(LEAF_TINTS), count, p=[0.3, 0.25, 0.2, 0.15, 0.1])
        for variant in range(3):
            for tint in range(len(LEAF_TINTS)):
                chosen = (variants == variant) & (tints == tint)
                if chosen.any():
                    geometry = cards(points[chosen], sizes[chosen], rng, away_from=centre - (0, 0.15 * height, 0), shell=spec.shell, tilt=0.5)
                    self.add_masked(self.leaf(species, variant, tint), geometry)

    def bark(self, colour: tuple[float, float, float]) -> Any:
        """A bark material of ``colour`` (linear), shared."""
        key = ('bark', colour)
        if key not in self._leaf:
            value = np.random.default_rng(2).random((128, 128)).astype('f4')
            ridges = np.asarray(Image.fromarray((value * 255).astype('u1')).resize((128, 128), Image.Resampling.BICUBIC), 'f4') / 255.0
            base = np.asarray(colour, 'f4') * (0.6 + 0.8 * ridges[..., None])
            self._leaf[key] = surfaces.pbr_material(Maps(base, np.full((128, 128), 0.9, 'f4'), np.zeros((128, 128), 'f4'), ridges), relief=3.0, roughness=1.0, metallic=0.0)
        return self._leaf[key]

    def plant_hedge(self, a: Sequence[float], b: Sequence[float], height: float = 1.1, width: float = 0.75, seed: int = 0,
                    colour: tuple[int, int, int] = (48, 96, 36)) -> None:
        """A clipped hedge from ``a`` to ``b`` (x, y, z): a rounded block wearing a leaf-clump surface, with a few cards that stand out of it and break the clipped line."""
        rng = np.random.default_rng(self.seed * 100 + seed)
        start, end = np.asarray(a, 'f8'), np.asarray(b, 'f8')
        along = end - start
        length = float(np.linalg.norm(along))
        along /= length
        side = np.array([-along[2], 0.0, along[0]])
        stations = max(2, int(length / 0.25))
        sides = 24
        angles = np.linspace(0.0, 2 * math.pi, sides, endpoint=False)
        c, s = np.cos(angles), np.sin(angles)
        ring_w = width / 2.0 * np.sign(c) * np.abs(c) ** 0.45
        ring_h = height / 2.0 * np.sign(s) * np.abs(s) ** 0.35 + height / 2.0
        rings = []
        for i in range(stations):
            t = i / (stations - 1.0)
            point = start + along * length * t
            lump = 0.025 * np.sin(angles * 7 + t * 20 + seed) * rng.uniform(0.7, 1.3)
            ring = np.stack([point[0] + side[0] * (ring_w + lump), point[1] + np.maximum(ring_h + lump, 0.0), point[2] + side[2] * (ring_w + lump)], axis=1)
            rings.append(ring)
        # the ends are rounded off: the first and last stations shrink toward the hedge's own centre line
        ring_array = np.asarray(rings)
        axis_points = ring_array.mean(axis=1, keepdims=True)
        taper = np.ones(stations)
        for index, factor in ((0, 0.0), (1, 0.55), (2, 0.85)):
            taper[index] = min(taper[index], factor)
            taper[stations - 1 - index] = min(taper[stations - 1 - index], factor)
        ring_array = axis_points + (ring_array - axis_points) * taper[:, None, None]
        geometry = kit.loft(ring_array, True, 0.5, True)
        self.add_opaque(self.hedge_material(colour, seed % 2), geometry)
        count = int(length * 22)
        spots = np.zeros((count, 3))
        along_t = rng.random(count)
        around = rng.uniform(0.15, 0.85, count) * math.pi
        spots[:, 0] = start[0] + along[0] * length * along_t + side[0] * np.cos(around) * (width / 2.0)
        spots[:, 2] = start[2] + along[2] * length * along_t + side[2] * np.cos(around) * (width / 2.0)
        spots[:, 1] = start[1] + np.sin(around) * height * 0.95
        sprout = rng.integers(0, 3, count)
        for variant in range(3):
            chosen = sprout == variant
            if chosen.any():
                centre = np.array([(start[0] + end[0]) / 2, start[1] + height * 0.4, (start[2] + end[2]) / 2])
                part = cards(spots[chosen], 0.17 * rng.uniform(0.8, 1.3, int(chosen.sum())), rng, away_from=centre + np.array([0.0, 0.2, 0.0]), shell=0.4, tilt=0.4)
                self.add_masked(self.leaf('laurel', variant, int(rng.integers(0, 3))), part)

    def blade_material(self) -> PhysicalMaterial:
        """The material of blades of grass: white, so that each vertex's colour is the blade's, two-sided and translucent."""
        if 'blade' not in self._leaf:
            material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.7)
            material.diffuseTransmission = 0.4
            material.diffuseTransmissionColor = (0.45, 0.7, 0.18)
            self._leaf['blade'] = material
        return self._leaf['blade']

    def plant_blades(self, points: np.ndarray, rng: np.random.Generator, ground: np.ndarray, *, patch: float = 16.0, **options: Any) -> None:
        """Tufts of blades (:func:`blades`) at ``points`` over ground of the colours ``ground`` (one for each point), one mesh for each ``patch`` metres along x.  ``options``
        are :func:`blades`' keywords; an array among them with a value for each point is cut to a patch's points with them."""
        if not len(points):
            return
        columns = np.floor(points[:, 0] / patch).astype(int)
        for column in np.unique(columns):
            chosen = columns == column
            sized = {key: (value[chosen] if isinstance(value, np.ndarray) and len(value) == len(points) else value) for key, value in options.items()}
            geometry, colours = blades(points[chosen], rng, ground[chosen], **sized)
            self.add_opaque(self.blade_material(), geometry, colours, solid=False)
