"""Signs: a lattice mast, a giant tyre, an illuminated price board, neon lettering and arrow signs, and the tower that combines them.

Neon lettering is real geometry: the outlines of a TrueType font's glyphs, read with ``fontTools`` and flattened, are swept into glowing
tubes (:func:`neon_sign`), so a letter has the roundness, the highlights and the hot core of a bent glass tube, with the stand-offs and the dark
backing a sign has.  The tyre is the car tyre of :mod:`~OpenGLContext.bin.showcase.assets.wheels` at five times the size, hung on a steel hoop.
"""
from __future__ import annotations

import math
import os
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext.bin.showcase.assets import kit, materials, textures, wheels

__all__ = ['arrow_sign', 'gas_tower', 'glyph_paths', 'lattice_mast', 'neon_sign', 'price_sign', 'tyre_sign']

_FONT_FILES = (
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/open-sans/OpenSans-ExtraBold.ttf',
    '/usr/share/fonts/truetype/open-sans/OpenSans-Bold.ttf', 'DejaVuSans-Bold.ttf', 'arialbd.ttf', 'Arial Bold.ttf',
)


@lru_cache(maxsize=1)
def _font() -> Any:
    from fontTools.ttLib import TTFont  # noqa: PLC0415 only neon lettering reads outlines
    for name in _FONT_FILES:
        if os.path.exists(name):
            return TTFont(name)
    raise FileNotFoundError('no bold sans TrueType font found for neon lettering; tried %s' % ', '.join(_FONT_FILES[:3]))


def _flatten(points: list[tuple[float, float, bool]], steps: int = 6) -> list[tuple[float, float]]:
    """A TrueType contour (on and off curve points) as a polyline."""
    count = len(points)
    start = next((i for i, p in enumerate(points) if p[2]), None)
    if start is None:
        mid = ((points[0][0] + points[-1][0]) / 2.0, (points[0][1] + points[-1][1]) / 2.0)
        points = [(mid[0], mid[1], True)] + points
        start, count = 0, count + 1
    ordered = points[start:] + points[:start]
    ordered.append(ordered[0])
    path: list[tuple[float, float]] = [(ordered[0][0], ordered[0][1])]
    i = 1
    previous = ordered[0]
    while i < len(ordered):
        point = ordered[i]
        if point[2]:
            path.append((point[0], point[1]))
            previous = point
            i += 1
            continue
        control = point
        following = ordered[i + 1] if i + 1 < len(ordered) else ordered[0]
        if following[2]:
            end = following
            i += 2
        else:
            end = ((control[0] + following[0]) / 2.0, (control[1] + following[1]) / 2.0, True)
            i += 1
        for step in range(1, steps + 1):
            t = step / steps
            x = (1 - t) ** 2 * previous[0] + 2 * (1 - t) * t * control[0] + t ** 2 * end[0]
            y = (1 - t) ** 2 * previous[1] + 2 * (1 - t) * t * control[1] + t ** 2 * end[1]
            path.append((x, y))
        previous = end
    return path


def glyph_paths(text: str, cap_height: float = 1.0, tracking: float = 0.04) -> tuple[list[np.ndarray], float]:
    """The outlines of ``text`` as closed polylines in the xy plane, ``cap_height`` metres high with x running along the line from 0, and the line's width.

    Each outline is an ``(N, 2)`` array; a letter with a hole (an ``A``, an ``O``) has two.
    """
    font = _font()
    glyf = font['glyf']
    cmap = font.getBestCmap()
    em = font['head'].unitsPerEm
    cap = float(getattr(font['OS/2'], 'sCapHeight', 0.73 * em)) or 0.73 * em
    scale = cap_height / cap
    paths: list[np.ndarray] = []
    cursor = 0.0
    for character in text:
        if character == ' ':
            cursor += 0.3 * em * scale
            continue
        name = cmap.get(ord(character))
        if name is None:
            continue
        glyph = glyf[name]
        advance = font['hmtx'][name][0]
        if glyph.numberOfContours > 0:
            coords, ends, flags = glyph.getCoordinates(glyf)
            start = 0
            for end in ends:
                contour = [(float(coords[k][0]), float(coords[k][1]), bool(flags[k] & 1)) for k in range(start, end + 1)]
                polyline = np.asarray(_flatten(contour)) * scale + (cursor, 0.0)
                paths.append(polyline)
                start = end + 1
        cursor += advance * scale + tracking * cap_height
    return paths, cursor - tracking * cap_height


def neon_sign(text: str = 'GAS', colour: str = '#ff2a3a', height: float = 0.7, backing: bool = True, strength: float = 12.0,
              light: float = 10.0) -> kit.Asset:
    """Neon lettering ``text``, ``height`` metres tall, on a dark backing, facing -z, its origin at the foot of the middle of the line.

    Each outline of each letter is a glass tube (a ``neon:<colour>`` emissive tube with a glass skin) held off the backing on short stand-offs.  A
    ``PointLight`` named ``'neon'`` in the colour of the tube stands in front of it.  ``strength`` is the tube's emission; ``light`` the point light's intensity.
    """
    key = ('neon_sign', text, colour, round(float(height), 3), backing, strength, light)

    def make() -> kit.Builder:
        builder = kit.Builder('neon_sign')
        paths, width = glyph_paths(text, height)
        radius = max(0.006, height * 0.022)
        tube = 'neon:%s:%s' % (colour, strength)
        if backing:
            builder.add('enamel:#15171a:0.4', kit.box((width + height * 0.5, height * 1.2, 0.04), 0.01, 0.4), matrix=kit.trs((0.0, height * 0.5, 0.045)))
        for outline in paths:
            points = [(width / 2.0 - float(x), float(y), 0.0) for x, y in outline]      # x is turned so the text reads for a viewer at -z
            ring = np.asarray(points + [points[0]])
            builder.add(tube, kit.tube(ring, radius, 6, 0.2, caps=False))
        if backing:
            for x in np.linspace(-width / 2.0, width / 2.0, max(2, int(width / (height * 1.2)) + 2)):
                for y in (0.05 * height, 0.95 * height):
                    builder.add('steel.brushed', kit.bar((x, y, 0.025), (x, y, 0.0), radius * 0.7, 5, 0.1))
        builder.light('PointLight', 'neon', location=(0.0, height * 0.5, -0.5 * height), color=materials.hex_colour(colour), intensity=light, radius=14.0,
                      attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(key, make).instance()


def _arrow_outline(width: float, height: float, tip: float) -> list[tuple[float, float]]:
    """A right-pointing arrow sign's outline, counter-clockwise: a rectangle with a point at the right."""
    return [(-width / 2.0, -height / 2.0), (width / 2.0 - tip, -height / 2.0), (width / 2.0, 0.0), (width / 2.0 - tip, height / 2.0), (-width / 2.0, height / 2.0)]


def arrow_sign(text: str = 'GAS', width: float = 3.0, height: float = 1.2, colour: str = '#ff1830', point: str = 'left') -> kit.Asset:
    """An arrow-shaped light-box sign facing -z: a dark enamel body with a rim of neon tube along its outline and neon lettering inside, pointing ``'left'`` or ``'right'`` (as seen from -z).

    The origin is under its middle on the ground; the sign hangs 0.5 m up so a stand can hold it.  It has the neon ``PointLight`` of its lettering.
    """
    key = ('arrow_sign', text, round(float(width), 2), round(float(height), 2), colour, point)

    def make() -> kit.Builder:
        builder = kit.Builder('arrow_sign')
        tip = height * 0.5
        outline = _arrow_outline(width, height, tip)
        if point == 'left':
            outline = [(-x, y) for x, y in outline][::-1]
        body = kit.extruded(outline, 0.16, 0.5)
        centre = (0.0, 0.5 + height / 2.0, 0.0)
        builder.add('enamel:#2a0f12:0.5', body, matrix=kit.trs(centre))
        tube = 'neon:%s:14' % colour
        radius = 0.016
        for inset in (1.0, 0.82):
            ring = [(centre[0] + x * inset, centre[1] + y * inset, -0.1) for x, y in outline] + [(centre[0] + outline[0][0] * inset, centre[1] + outline[0][1] * inset, -0.1)]
            builder.add(tube if inset == 1.0 else 'neon:%s:9' % colour, kit.tube(np.asarray(ring), radius if inset == 1.0 else radius * 0.7, 6, 0.2, caps=False))
        paths, text_w = glyph_paths(text, height * 0.42)
        shift = -tip * 0.5 if point == 'right' else tip * 0.5
        for letters in paths:
            points = [(centre[0] + shift + text_w / 2.0 - float(x), centre[1] - height * 0.21 + float(y), -0.1) for x, y in letters]
            builder.add('neon:#ffe8ec:9', kit.tube(np.asarray(points + [points[0]]), 0.012, 6, 0.2, caps=False))
        builder.add('steel.galvanized', kit.box((0.3, 0.5, 0.2), 0.02, 0.5), matrix=kit.trs((0.0, 0.25, 0.0)))
        builder.light('PointLight', 'neon', location=(0.0, centre[1], -1.0), color=materials.hex_colour(colour), intensity=14.0, radius=16.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(key, make).instance()


# --- the mast ---------------------------------------------------------------------------------------------------

def lattice_mast(height: float = 14.0, base: float = 1.3, top: float = 0.55) -> kit.Asset:
    """A square steel lattice mast ``height`` metres tall: four tapering legs, a horizontal frame and crossed diagonals in every bay, a footing with a base plate and bolts, a ladder up one face and a platform with a rail at the top, with a red beacon.

    The mast stands on a concrete footing and a ``PointLight`` named ``'beacon'`` stands for its warning lamp.
    """
    def make() -> kit.Builder:
        builder = kit.Builder('lattice_mast')
        steel = 'steel.galvanized.dirty'
        bays = max(4, int(height / 1.3))
        levels = [base + (top - base) * i / bays for i in range(bays + 1)]
        ys = [0.5 + (height - 0.5) * i / bays for i in range(bays + 1)]
        builder.add('concrete', kit.box((base + 0.9, 0.5, base + 0.9), 0.02, 0.6), matrix=kit.trs((0, 0.25, 0)))
        builder.add(steel, kit.box((base + 0.3, 0.04, base + 0.3), 0.008, 0.5), matrix=kit.trs((0, 0.52, 0)))
        for sx in (-1, 1):
            for sz in (-1, 1):
                leg_pts = [(sx * w / 2.0, y, sz * w / 2.0) for w, y in zip(levels, ys)]
                builder.add(steel, kit.tube(np.asarray(leg_pts), 0.045, 6, 0.4))
                builder.add('steel.brushed', kit.cylinder(0.03, 0.08, 6), matrix=kit.trs((sx * (base / 2.0 + 0.1), 0.5, sz * (base / 2.0 + 0.1))))
        for i in range(bays):
            w0, w1, y0, y1 = levels[i], levels[i + 1], ys[i], ys[i + 1]
            corners0 = [(-w0 / 2, y0, -w0 / 2), (w0 / 2, y0, -w0 / 2), (w0 / 2, y0, w0 / 2), (-w0 / 2, y0, w0 / 2)]
            corners1 = [(-w1 / 2, y1, -w1 / 2), (w1 / 2, y1, -w1 / 2), (w1 / 2, y1, w1 / 2), (-w1 / 2, y1, w1 / 2)]
            for k in range(4):
                a, b = corners0[k], corners0[(k + 1) % 4]
                builder.add(steel, kit.bar(a, b, 0.022, 5, 0.4))
                c, d = corners1[k], corners1[(k + 1) % 4]
                builder.add(steel, kit.bar(a, d, 0.016, 4, 0.4))
                builder.add(steel, kit.bar(b, c, 0.016, 4, 0.4))
        for k in range(4):
            square = [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)]
            top_a = (levels[-1] / 2) * np.array(square[k]) + (0, ys[-1], 0)
            top_b = (levels[-1] / 2) * np.array(square[(k + 1) % 4]) + (0, ys[-1], 0)
            builder.add(steel, kit.bar(top_a, top_b, 0.022, 5, 0.4))
        # a ladder up the +x face
        face = levels[0] / 2.0
        for sz in (-1, 1):
            rail = [(face * 0.0 + (levels[i] / 2.0 + 0.1), ys[i] + 0.0, sz * 0.2) for i in range(bays + 1)]
            builder.add(steel, kit.tube(np.asarray(rail), 0.015, 5, 0.4))
        for i in range(int((height - 1.0) / 0.3)):
            y = 1.0 + 0.3 * i
            t = (y - 0.5) / (height - 0.5)
            x = levels[0] / 2.0 + (levels[-1] / 2.0 - levels[0] / 2.0) * t + 0.1
            builder.add('steel.brushed', kit.bar((x, y, -0.2), (x, y, 0.2), 0.01, 4, 0.2))
        # platform and rail at the top
        w = levels[-1]
        builder.add(steel, kit.box((w + 0.5, 0.05, w + 0.5), 0.01, 0.5), matrix=kit.trs((0, ys[-1] + 0.03, 0)))
        for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            builder.add(steel, kit.bar((sx * (w / 2 + 0.25), ys[-1], sz * (w / 2 + 0.25)), (sx * (w / 2 + 0.25), ys[-1] + 1.0, sz * (w / 2 + 0.25)), 0.016, 5, 0.4))
        ring = [(-w / 2 - 0.25, ys[-1] + 1.0, -w / 2 - 0.25), (w / 2 + 0.25, ys[-1] + 1.0, -w / 2 - 0.25), (w / 2 + 0.25, ys[-1] + 1.0, w / 2 + 0.25),
                (-w / 2 - 0.25, ys[-1] + 1.0, w / 2 + 0.25), (-w / 2 - 0.25, ys[-1] + 1.0, -w / 2 - 0.25)]
        builder.add(steel, kit.tube(np.asarray(ring), 0.016, 5, 0.4, caps=False))
        builder.add('lens:#ff1810:4', kit.sphere((0.07, 0.09, 0.07), 10), matrix=kit.trs((0, ys[-1] + 1.12, 0)))
        builder.add(steel, kit.bar((0, ys[-1] + 0.03, 0), (0, ys[-1] + 1.05, 0), 0.025, 6, 0.3))
        builder.light('PointLight', 'beacon', location=(0.0, ys[-1] + 1.4, 0.0), color=(1.0, 0.1, 0.05), intensity=6.0, radius=12.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(('lattice_mast', round(float(height), 2), round(float(base), 2), round(float(top), 2)), make).instance()


# --- the tyre ---------------------------------------------------------------------------------------------------

def tyre_sign(diameter: float = 3.2, lit: bool = True, footing: bool = True) -> kit.Asset:
    """A giant tyre standing on its edge, 3.2 m across by default, facing -z, its lettered sidewall toward the viewer.

    The tyre has a grooved tread with the shoulders and sidewall bulge of the car tyre it is modelled on and moulded sidewall lettering; a steel hoop on
    the inside edge holds it to three struts and a spine.  Its origin is at the foot of the spine, the tyre centred 0.2 m above the ground plus its radius.
    ``footing`` false leaves out the concrete block the spine stands in, for a tyre hung on a mast.  ``lit`` adds two floodlights on arms from the spine below it aimed up the face (``SpotLight`` named ``'flood.left'`` and ``'flood.right'``), as a tyre of this size
    would be lit.
    """
    key = ('tyre_sign', round(float(diameter), 2), bool(lit), bool(footing))

    def make() -> kit.Builder:
        builder = kit.Builder('tyre_sign')
        r = diameter / 2.0
        width = r * 0.34
        rim_r = r * 0.56
        centre = (0.0, r + 0.9, 0.0)
        tread, walls = wheels.tyre(r, width, rim_r, 96, grooves=5)
        turn = kit.trs(centre, (0, 1, 0, math.pi / 2))        # the axle along x becomes the axle along z
        builder.add('rubber', tread, matrix=turn)
        builder.add('tyre.sidewall', walls, matrix=turn)
        hoop = [(centre[0] + (rim_r - 0.02) * math.cos(a), centre[1] + (rim_r - 0.02) * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 56)]
        builder.add('steel.galvanized.dirty', kit.tube(np.asarray(hoop + [hoop[0]]), 0.035, 8, 0.4, caps=False))
        for k in range(3):
            a = math.pi / 2 + 2 * math.pi * k / 3 + math.pi
            builder.add('steel.galvanized.dirty', kit.bar((0.0, centre[1], 0.18), (centre[0] + (rim_r - 0.02) * math.cos(a), centre[1] + (rim_r - 0.02) * math.sin(a), 0.0), 0.03, 6, 0.4))
        builder.add('steel.galvanized.dirty', kit.box((0.3, centre[1] + 0.2, 0.22), 0.02, 0.5), matrix=kit.trs((0.0, (centre[1] + 0.2) / 2.0 - 0.0, 0.2)))
        if footing:
            builder.add('concrete', kit.box((0.9, 0.3, 0.9), 0.02, 0.6), matrix=kit.trs((0, 0.15, 0.2)))
        if lit:
            for side, name in ((-1, 'flood.left'), (1, 'flood.right')):
                x = side * r * 0.9
                builder.add('steel.galvanized.dirty', kit.bar((0.0, 0.45, 0.2), (x, 0.62, -0.5), 0.03, 6, 0.4))
                builder.add('lamp.housing', kit.box((0.5, 0.1, 0.32), 0.03, 0.4), matrix=kit.trs((x, 0.64, -0.5), (1, 0, 0, 0.9)))
                builder.add('emit:#fff0d8:8', kit.quad(0.44, 0.26), matrix=kit.trs((x, 0.69, -0.58), (1, 0, 0, 0.9)) @ kit.trs(rotation=(1, 0, 0, 0.0)))
                builder.light('SpotLight', name, location=(x, 0.72, -0.62), direction=(-side * 0.25, 0.9, 0.5), color=(1.0, 0.9, 0.78), intensity=60.0, cutOffAngle=0.5,
                              beamWidth=0.25, radius=14.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(key, make).instance()


# --- the price board ----------------------------------------------------------------------------------------------

def _price_image() -> Image.Image:
    image = Image.new('RGB', (384, 512), (8, 8, 12))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([6, 6, 378, 112], radius=14, fill=(190, 20, 34))
    draw.text((56, 24), 'FUEL', font=textures.font(70, True), fill=(255, 255, 255))
    rows = (('REGULAR', '3.79', (60, 200, 90)), ('PLUS', '3.99', (240, 170, 40)), ('PREMIUM', '4.29', (230, 60, 70)), ('DIESEL', '4.09', (150, 200, 250)))
    for index, (label, price, colour) in enumerate(rows):
        y = 130 + index * 92
        draw.rounded_rectangle([6, y, 378, y + 82], radius=10, fill=(20, 22, 28), outline=colour, width=3)
        draw.text((18, y + 22), label, font=textures.font(30, True), fill=(235, 235, 240))
        draw.text((210, y + 4), price, font=textures.font(66, True), fill=colour)
        draw.text((344, y + 4), '9', font=textures.font(30, True), fill=colour)
    return image


materials.image_material('screen.prices', _price_image(), emissive=3.0, roughness=0.3)


def price_sign(height: float = 5.5, width: float = 1.5) -> kit.Asset:
    """A fuel-price pylon facing -z: a lit cabinet of a red header and four price rows (grade, price in glowing digits) with a neon rim, on a steel post with a base plate.

    The cabinet is ``width`` wide and 1.9 times that tall; ``height`` is the height of its top.  A ``PointLight`` named ``'cabinet'`` stands in front of the face.
    """
    key = ('price_sign', round(float(height), 2), round(float(width), 2))

    def make() -> kit.Builder:
        builder = kit.Builder('price_sign')
        cabinet_h = width * 1.9
        centre_y = height - cabinet_h / 2.0
        builder.add('enamel:#e8e8ea:0.4', kit.box((width, cabinet_h, 0.32), 0.04, 0.5), matrix=kit.trs((0.0, centre_y, 0.0)))
        builder.add('screen.prices', kit.quad(width - 0.12, cabinet_h - 0.12), matrix=kit.trs((0.0, centre_y, -0.17)))
        builder.add('glass.clear', kit.quad(width - 0.12, cabinet_h - 0.12), matrix=kit.trs((0.0, centre_y, -0.175)))
        rim = [(-width / 2 + 0.03, centre_y - cabinet_h / 2 + 0.03), (width / 2 - 0.03, centre_y - cabinet_h / 2 + 0.03), (width / 2 - 0.03, centre_y + cabinet_h / 2 - 0.03),
               (-width / 2 + 0.03, centre_y + cabinet_h / 2 - 0.03)]
        path = [(x, y, -0.19) for x, y in rim] + [(rim[0][0], rim[0][1], -0.19)]
        builder.add('neon:#ff2a3a:12', kit.tube(np.asarray(path), 0.012, 6, 0.2, caps=False))
        builder.add('enamel:#2c3034:0.6', kit.box((0.22, centre_y - cabinet_h / 2.0, 0.22), 0.02, 0.4), matrix=kit.trs((0.0, (centre_y - cabinet_h / 2.0) / 2.0, 0.04)))
        builder.add('enamel:#2c3034:0.6', kit.box((0.6, 0.04, 0.6), 0.01, 0.4), matrix=kit.trs((0.0, 0.02, 0.04)))
        for sx in (-1, 1):
            for sz in (-1, 1):
                builder.add('steel.brushed', kit.cylinder(0.018, 0.06, 6), matrix=kit.trs((sx * 0.25, 0.04, 0.04 + sz * 0.25)))
        builder.light('PointLight', 'cabinet', location=(0.0, centre_y, -0.9), color=(1.0, 0.9, 0.9), intensity=8.0, radius=10.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(key, make).instance()


# --- the composite ---------------------------------------------------------------------------------------------------

def gas_tower(height: float = 13.0, tyre_diameter: float = 3.0, text: str = 'GAS') -> kit.Asset:
    """The station's landmark facing -z: a lattice mast carrying a giant tyre at its top, a red neon arrow sign reading ``text`` over a fuel-price board low on the mast, with the mast's beacon and the lights of its parts.

    Built from :func:`lattice_mast`, :func:`tyre_sign`, :func:`arrow_sign` and :func:`price_sign`; their lights are in ``lights`` with names like ``'tyre.flood.left'``.
    """
    mast = lattice_mast(height, 1.1, 0.5)
    group = kit.Asset()
    group.children.append(mast)
    parts: list[tuple[str, kit.Asset, Sequence[float]]] = [('mast', mast, (0, 0, 0))]
    tyre = tyre_sign(tyre_diameter, True, False)
    tyre.translation = (0.0, height - 1.1 - tyre_diameter / 2.0 - 0.9 + 0.5, -0.9)
    arrow = arrow_sign(text, 3.4, 1.3)
    arrow.translation = (0.4, height - tyre_diameter - 2.7 + 0.5, -0.9)
    price = price_sign(5.0, 1.3)
    price.translation = (-2.3, 0.0, -1.0)
    for name, part in (('tyre', tyre), ('arrow', arrow), ('price', price)):
        group.children.append(part)
        parts.append((name, part, part.translation))
    lows, highs = [], []
    for name, part, at in parts:
        group.lights.extend(part.lights)
        for key, light in part.named.items():
            group.named['%s.%s' % (name, key)] = light
        group.triangles += part.triangles
        group.material_names = group.material_names | part.material_names
        low, high = part.bounds
        lows.append(low + np.asarray(at, 'd'))
        highs.append(high + np.asarray(at, 'd'))
    group.bounds = (np.min(lows, axis=0), np.max(highs, axis=0))
    group.named['mast'], group.named['tyre'], group.named['arrow'], group.named['price'] = mast, tyre, arrow, price
    return group
