"""The pictures the garden scene's plants wear: broad leaves with veins and a variation of colour, a bed of flowers, shrub foliage.  NumPy and Pillow, no GL.

Each is an RGBA picture cut out by its alpha (a material of ``alphaMode='MASK'``), with the colour of the leaf carried into the transparent
texels about it so that a filtered edge takes no dark fringe.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from OpenGLContext.bin.showcase.assets.textures import fbm2

__all__ = ['flower_spray', 'leaf_spray', 'single_leaf']

Colour = tuple[int, int, int]


def _matte(image: Image.Image, colour: Colour) -> Image.Image:
    """``image`` with the colour of its edges spread into its transparent texels, so a sample between the two is the leaf's colour with less alpha."""
    alpha = image.getchannel('A')
    solid = Image.merge('RGB', image.split()[:3])
    background = Image.new('RGB', image.size, colour)
    # blur the opaque colour outward: the texels without alpha take the average of those near them that have it
    weight = alpha.filter(ImageFilter.GaussianBlur(6))
    blurred = solid.filter(ImageFilter.GaussianBlur(6))
    outward = Image.composite(blurred, background, weight.point(lambda v: 255 if v > 4 else 0))
    flat = Image.composite(solid, outward, alpha.point(lambda v: 255 if v > 127 else 0))
    flat.putalpha(alpha)
    return flat


def _shade(colour: Sequence[float], factor: float) -> tuple[int, int, int, int]:
    return (min(255, int(colour[0] * factor)), min(255, int(colour[1] * factor)), min(255, int(colour[2] * factor)), 255)


def _leaf(draw: ImageDraw.ImageDraw, base: np.ndarray, angle: float, length: float, width: float, colour: Sequence[float], rng: np.random.Generator,
          teeth: int = 0) -> None:
    """One leaf: an ovate blade pointed at its tip, a midrib, side veins that sweep toward the tip, a darker rim, a lighter and a darker half."""
    direction = np.array([math.cos(angle), math.sin(angle)])
    side = np.array([-direction[1], direction[0]])
    stations = 18
    t = np.linspace(0.0, 1.0, stations)
    # an ovate outline widest a third of the way along, drawn to a point; serrations ride the outline when asked for
    profile = np.sin(math.pi * t ** 0.75) ** 0.9 * width * (1.0 - 0.35 * t)
    if teeth:
        profile = profile * (1.0 + 0.07 * np.sign(np.sin(teeth * math.pi * t)))
    left = [tuple(base + direction * length * ti + side * w) for ti, w in zip(t, profile)]
    right = [tuple(base + direction * length * ti - side * w) for ti, w in zip(t[::-1], profile[::-1])]
    tone = rng.uniform(0.62, 1.32)
    hue = rng.uniform(-1.0, 1.0)
    body = (colour[0] * tone * (1.0 + 0.18 * hue), colour[1] * tone, colour[2] * tone * (1.0 - 0.2 * hue))
    draw.polygon(left + right, fill=_shade(body, 1.0))
    # the half of the blade on one side of the midrib is lighter than the other, as a leaf folds toward the light
    half = [tuple(base + direction * length * ti + side * w) for ti, w in zip(t, profile)] + [tuple(base + direction * length * ti) for ti in t[::-1]]
    draw.polygon(half, fill=_shade(body, 1.14))
    rim = left + right + [left[0]]
    draw.line(rim, fill=_shade(body, 0.62), width=max(1, int(length * 0.012)))
    vein = _shade(body, 1.42)
    draw.line([tuple(base), tuple(base + direction * length * 0.97)], fill=vein, width=max(2, int(length * 0.03)))
    for k in range(1, 7):
        along = 0.12 + 0.12 * k
        start = base + direction * length * along
        reach = float(np.interp(along, t, profile)) * 0.72
        for sign in (1.0, -1.0):
            end = start + direction * length * 0.11 + side * sign * reach
            draw.line([tuple(start), tuple(end)], fill=vein, width=max(1, int(length * 0.014)))


def _mottle(image: Image.Image, seed: int, strength: float = 0.16) -> Image.Image:
    """``image`` with its colour varied by a soft noise, so that a leaf is not one flat tone from edge to edge."""
    rgba = np.asarray(image, np.float32).copy()
    size = rgba.shape[0]
    noise = fbm2(size, 14, 14, seed, 4) * 0.6 + fbm2(size, 60, 60, seed + 5, 3) * 0.4
    rgba[..., :3] *= (1.0 + strength * (noise[..., None] - 0.5) * 2.0)
    return Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), 'RGBA')


def _spray(size: int, seed: int, leaves: int, colour: Sequence[float], reach: float, widths: tuple[float, float], teeth: int, scale: int = 2) -> Image.Image:
    S = size * scale
    image = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    centre = np.array([S / 2.0, S * 0.66])
    order = []
    for _ in range(leaves):
        angle = (rng.random() - 0.5) * math.pi * 1.75 - math.pi / 2
        distance = S * reach * (0.15 + 0.85 * rng.random() ** 0.75)
        order.append((distance, angle))
    # the leaves nearest the base are drawn first so the outer ones overlap them
    for distance, angle in sorted(order):
        base = centre + np.array([math.cos(angle), math.sin(angle)]) * distance * 0.35
        length = S * (0.16 + 0.11 * rng.random()) * (0.75 + 0.5 * distance / (S * reach))
        _leaf(draw, base, angle + rng.normal() * 0.28, length, length * rng.uniform(*widths), colour, rng, teeth)
    small = _mottle(image.resize((size, size), Image.Resampling.LANCZOS), seed)
    return _matte(small, (int(colour[0]), int(colour[1]), int(colour[2])))


@lru_cache(maxsize=8)
def leaf_spray(size: int = 512, seed: int = 0, leaves: int = 26, tone: Colour = (56, 112, 38), teeth: int = 0) -> Image.Image:
    """A spray of broad leaves pointing out from the lower middle of the picture on a transparent ground: ovate blades with a midrib and side veins, each of its own tone."""
    return _spray(size, seed, leaves, tone, 0.43, (0.3, 0.42), teeth)


@lru_cache(maxsize=8)
def single_leaf(size: int = 256, seed: int = 0, tone: Colour = (62, 118, 40)) -> Image.Image:
    """One large leaf standing up from the bottom edge, for the broad leaves of a flowering bed and a shrub's lower growth."""
    scale = 2
    S = size * scale
    image = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    _leaf(draw, np.array([S / 2.0, S * 0.97]), -math.pi / 2, S * 0.92, S * 0.3, tone, rng, 9)
    return _matte(_mottle(image.resize((size, size), Image.Resampling.LANCZOS), seed), tone)


@lru_cache(maxsize=8)
def flower_spray(size: int = 512, seed: int = 0, petals: Colour = (236, 90, 130), heads: int = 9, centre: Colour = (232, 190, 40)) -> Image.Image:
    """A cluster of flower heads on stalks above leaves, on a transparent ground: each head a ring of petals of its own tone about a coloured eye."""
    scale = 2
    S = size * scale
    image = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rng = np.random.default_rng(seed)
    root = np.array([S / 2.0, S * 0.98])
    # the leaves under the heads
    for _ in range(7):
        angle = -math.pi / 2 + rng.normal() * 0.75
        _leaf(draw, root + (rng.normal() * S * 0.05, 0.0), angle, S * rng.uniform(0.3, 0.5), S * rng.uniform(0.07, 0.1), (60, 112, 40), rng, 7)
    for _ in range(heads):
        top = np.array([S * (0.5 + 0.34 * rng.normal() * 0.8), S * rng.uniform(0.2, 0.62)])
        top[0] = float(np.clip(top[0], S * 0.12, S * 0.88))
        start = root + (rng.normal() * S * 0.05, 0.0)
        bend = (start + top) / 2.0 + (rng.normal() * S * 0.04, 0.0)
        steps = np.linspace(0.0, 1.0, 10)
        curve = [tuple((1 - t) ** 2 * start + 2 * (1 - t) * t * bend + t * t * top) for t in steps]
        draw.line(curve, fill=(70, 118, 44, 255), width=max(2, S // 120))
        radius = S * rng.uniform(0.045, 0.075)
        count = int(rng.integers(7, 12))
        tone = rng.uniform(0.82, 1.15)
        turn = rng.random() * math.tau
        for k in range(count):
            a = turn + k * math.tau / count
            tip = top + np.array([math.cos(a), math.sin(a)]) * radius
            across = np.array([-math.sin(a), math.cos(a)]) * radius * 0.28
            petal = [tuple(top + across * 0.3), tuple(top + (tip - top) * 0.55 + across), tuple(tip), tuple(top + (tip - top) * 0.55 - across), tuple(top - across * 0.3)]
            draw.polygon(petal, fill=_shade(petals, tone * rng.uniform(0.9, 1.08)))
            draw.line([tuple(top), tuple(tip)], fill=_shade(petals, tone * 0.78), width=1)
        draw.ellipse([tuple(top - radius * 0.28), tuple(top + radius * 0.28)], fill=_shade(centre, rng.uniform(0.85, 1.1)))
    return _matte(_mottle(image.resize((size, size), Image.Resampling.LANCZOS), seed, 0.1), (70, 118, 44))


def lawn_detail(size: int, seed: int, tone: Colour = (64, 108, 40)) -> np.ndarray:
    """A lawn's base colour as an ``(size, size, 3)`` float array in 0 to 1: blades' tone noise, patches of drier and fresher growth, and clover."""
    fine = fbm2(size, 96, 96, seed, 4)
    patches = fbm2(size, 6, 6, seed + 1, 4)
    clover = fbm2(size, 40, 40, seed + 2, 3)
    base = np.array(tone, np.float32) / 255.0
    dry = np.array([0.78, 0.7, 0.34], np.float32)
    mix = np.clip((patches - 0.5) * 2.2 + 0.35, 0.0, 1.0)[..., None]
    colour = base * (1.0 - 0.45 * mix) + dry * base * 0.45 * mix
    colour = colour * (0.62 + 0.8 * fine[..., None])
    colour = colour * (1.0 + 0.35 * (clover[..., None] > 0.64) * np.array([-0.2, 0.25, -0.1], np.float32))
    return np.clip(colour, 0.0, 1.0)
