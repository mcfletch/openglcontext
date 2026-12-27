"""Lettering as geometry: a line of text from a TrueType face's outlines, extruded into the letters of a sign. No GL.

:func:`channel_letters` reads the glyph outlines with FontTools, flattens each curve to line segments, fills the letters with the
constrained Delaunay tessellator of ``opengl_extrusions`` and sweeps the outlines back along -z for the walls. It returns the
front face and the walls as separate :class:`~OpenGLContext.scenegraph.surfaces.Geometry`, so a sign can give the face an
emissive acrylic material and the walls a painted or chromed metal one, as a channel letter has.  The letters face +z, with their
baseline at ``y = 0`` and the line centred on ``x = 0``.

:func:`find_font` names a font file: one given, one found in the usual places by name, or a face the packages installed with the
engine carry.  Everything else here is arithmetic on arrays, so the same text, size and depth make the same arrays.
"""
from __future__ import annotations

import importlib
import math
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from OpenGLContext.scenegraph.surfaces import Geometry, merge

__all__ = ['Lettering', 'channel_letters', 'extrude_outline', 'find_font', 'glyph_contours', 'text_width']

#: Where a bold sans-serif face is looked for when none is named, in order.
CANDIDATES: tuple[str, ...] = (
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf',
    '/usr/share/fonts/TTF/DejaVuSans-Bold.ttf',
    '/Library/Fonts/Arial Bold.ttf',
    'C:/Windows/Fonts/arialbd.ttf',
    'C:/Windows/Fonts/segoeuib.ttf',
)


def _registered(name: str) -> Path | None:
    """The file of the face the font registry knows by ``name``, else None

    ``name`` is a face's own name (``DejaVu Serif Bold``) or a family's, which gives its upright regular face.
    """
    from OpenGLContext.contextconfig import ContextConfigMixin

    try:
        registry = ContextConfigMixin.getTTFFiles()
        if name in registry.specificFonts:
            return Path(registry.fontFile(name))
        matched = registry.matchName(name)
        family = next((each for each in matched if each.lower() == name.lower()), sorted(matched)[0])
        faces = registry.fontMembers(family, 'normal', 0) or registry.fontMembers(family)
        return Path(registry.fontFile(faces[0]))
    except (KeyError, OSError):         # no face of that name, or the registry's cache cannot be read or written
        return None


def find_font(name: str | Path | None = None) -> Path:
    """The path of a TrueType face: ``name`` where that is a file, a face named ``name`` the font registry knows, or a bold sans face.

    Raises :class:`FileNotFoundError` naming what was tried where nothing is found.
    """
    tried: list[str] = []
    if name is not None and Path(name).is_file():
        return Path(name)
    if name is not None:
        tried.append(str(name))
        found = _registered(str(name))
        if found is not None and found.is_file():
            return found
    for candidate in CANDIDATES:
        tried.append(candidate)
        if Path(candidate).is_file():
            return Path(candidate)
    try:
        matplotlib = importlib.import_module('matplotlib')  # an optional source of DejaVu

        bundled = Path(matplotlib.get_data_path()) / 'fonts' / 'ttf' / 'DejaVuSans-Bold.ttf'
        tried.append(str(bundled))
        if bundled.is_file():
            return bundled
    except ImportError:
        pass
    raise FileNotFoundError('no TrueType face found; tried ' + ', '.join(tried))


class Lettering(NamedTuple):
    """A line of letters: the faces, the walls, and the size the line takes up in the units the text was asked for in."""

    face: Geometry
    walls: Geometry
    back: Geometry
    width: float
    height: float
    #: The number of glyphs drawn; a space is not one.
    glyphs: int


def _flatten(glyph_set: Any, name: str, steps: int) -> list[np.ndarray]:
    """The contours of glyph ``name`` in font units, curves cut into ``steps`` segments each."""
    from fontTools.pens.basePen import BasePen

    class Collect(BasePen):
        def __init__(self) -> None:
            super().__init__(glyph_set)
            self.rings: list[list[tuple[float, float]]] = []
            self.here: tuple[float, float] = (0.0, 0.0)

        def _moveTo(self, pt: tuple[float, float]) -> None:
            self.rings.append([pt])
            self.here = pt

        def _lineTo(self, pt: tuple[float, float]) -> None:
            self.rings[-1].append(pt)
            self.here = pt

        def _curveToOne(self, p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]) -> None:
            p0 = self.here
            for step in range(1, steps + 1):
                t = step / steps
                u = 1.0 - t
                self.rings[-1].append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                                       u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
            self.here = p3

        def _qCurveToOne(self, p1: tuple[float, float], p2: tuple[float, float]) -> None:
            p0 = self.here
            for step in range(1, steps + 1):
                t = step / steps
                u = 1.0 - t
                self.rings[-1].append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                                       u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
            self.here = p2

        def _closePath(self) -> None:
            pass

    pen = Collect()
    glyph_set[name].draw(pen)
    return [np.asarray(ring, 'f8') for ring in pen.rings if len(ring) >= 3]


def _area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _tidy(ring: np.ndarray) -> np.ndarray:
    """``ring`` without a repeated last point and without points on top of one another."""
    if np.allclose(ring[0], ring[-1]):
        ring = ring[:-1]
    keep = np.ones(len(ring), bool)
    keep[1:] = np.linalg.norm(np.diff(ring, axis=0), axis=1) > 1e-6
    return ring[keep]


def glyph_contours(font: str | Path, character: str, steps: int = 4) -> tuple[list[np.ndarray], float, float]:
    """``(contours, advance, units_per_em)`` of ``character``: closed rings in font units, outer rings counter-clockwise and holes clockwise."""
    from fontTools.ttLib import TTFont

    with TTFont(str(font), lazy=True) as face:
        return _contours_in(face, str(font), character, steps)


def _contours_in(face: Any, label: str, character: str, steps: int) -> tuple[list[np.ndarray], float, float]:
    """:func:`glyph_contours` of an open ``face``, which ``label`` names in the error for a character it has no glyph for."""
    cmap = face.getBestCmap()
    name = cmap.get(ord(character))
    if name is None:
        raise KeyError('%r has no glyph for %r' % (label, character))
    glyph_set = face.getGlyphSet()
    advance = float(face['hmtx'][name][0])
    scale = float(face['head'].unitsPerEm)
    rings = [_tidy(ring) for ring in _flatten(glyph_set, name, steps)]
    rings = [ring for ring in rings if len(ring) >= 3 and abs(_area(ring)) > 1e-6]
    if not rings:
        return [], advance, scale
    # The largest ring is an outer one in any face, whichever way the face winds them.
    outer = math.copysign(1.0, _area(max(rings, key=lambda ring: abs(_area(ring)))))
    oriented = []
    for ring in rings:
        is_outer = math.copysign(1.0, _area(ring)) == outer
        counter_clockwise = _area(ring) > 0.0
        oriented.append(ring if is_outer == counter_clockwise else ring[::-1])
    return oriented, advance, scale


def text_width(text: str, height: float, font: str | Path | None = None, tracking: float = 0.0) -> float:
    """How wide ``text`` is when its capital letters are ``height`` tall, in the same units, with ``tracking`` extra between letters."""
    from fontTools.ttLib import TTFont

    with TTFont(str(find_font(font)), lazy=True) as face:
        scale = float(face['head'].unitsPerEm)
        cap = float(getattr(face['OS/2'], 'sCapHeight', 0) or 0.72 * scale)
        cmap = face.getBestCmap()
        total = sum(float(face['hmtx'][cmap[ord(c)]][0]) for c in text if ord(c) in cmap)
    return total * (height / cap) + tracking * height * max(len(text) - 1, 0)


def _wall_normals(ring: np.ndarray, smooth: float) -> tuple[np.ndarray, np.ndarray]:
    """The normals of a ring's edges and, at each of its points, the normals of the edge before and the edge after.

    The ring winds counter-clockwise for an outer ring, so the normal of an edge is the direction turned a quarter to the right.
    A point whose two edges meet at less than ``smooth`` radians shares one normal between them, so a curve shades smoothly and a
    corner stays sharp.
    """
    edges = np.roll(ring, -1, axis=0) - ring
    length = np.maximum(np.linalg.norm(edges, axis=1, keepdims=True), 1e-12)
    flat = np.stack([edges[:, 1], -edges[:, 0]], axis=1) / length
    before = np.roll(flat, 1, axis=0)
    turn = np.arccos(np.clip(np.sum(before * flat, axis=1), -1.0, 1.0))
    mean = before + flat
    mean /= np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-12)
    start = np.where((turn < smooth)[:, None], mean, flat)
    after = np.roll(flat, -1, axis=0)
    next_turn = np.roll(turn, -1)
    mean_next = flat + after
    mean_next /= np.maximum(np.linalg.norm(mean_next, axis=1, keepdims=True), 1e-12)
    end = np.where((next_turn < smooth)[:, None], mean_next, flat)
    return start, end


def channel_letters(
        text: str, height: float = 1.0, depth: float = 0.2, *, font: str | Path | None = None, tracking: float = 0.06,
        steps: int = 5, smooth: float = math.radians(40.0), justify: str = 'MIDDLE', repeat: float = 1.0) -> Lettering:
    """Letters of ``text`` whose capitals are ``height`` tall, ``depth`` deep, facing +z with the baseline at ``y = 0``.

    ``tracking`` is the space between letters in units of ``height``, ``steps`` the segments a curve is cut into, ``smooth`` the
    angle in radians under which the wall of a curve is shaded as one surface, ``justify`` ``'MIDDLE'``, ``'BEGIN'`` or ``'END'``
    about ``x = 0``, and ``repeat`` the metres one repeat of a texture covers on the faces and walls. The front face is at
    ``z = depth / 2`` and the back at ``-depth / 2``.
    """
    from fontTools.ttLib import TTFont
    from opengl_extrusions.tessellate import tessellate

    path = find_font(font)
    cursor = 0.0
    fronts: list[Geometry] = []
    walls: list[Geometry] = []
    backs: list[Geometry] = []
    glyphs = 0
    with TTFont(str(path), lazy=True) as face:
        units = float(face['head'].unitsPerEm)
        cap = float(getattr(face['OS/2'], 'sCapHeight', 0) or 0.72 * units)
        scale = height / cap
        for character in text:
            try:
                contours, advance, _ = _contours_in(face, str(path), character, steps)
            except KeyError:
                contours, advance = [], 0.5 * units
            rings = [ring * scale + np.array([cursor, 0.0]) for ring in contours]
            cursor += advance * scale + tracking * height
            if not rings:
                continue
            glyphs += 1
            fronts.append(_cap(rings, depth / 2.0, +1.0, repeat, tessellate))
            backs.append(_cap(rings, -depth / 2.0, -1.0, repeat, tessellate))
            if depth > 0.0:
                walls.append(_walls(rings, depth, smooth, repeat))
    width = max(cursor - tracking * height, 0.0)
    shift = {'MIDDLE': -width / 2.0, 'BEGIN': 0.0, 'END': -width}[justify.upper()]
    return Lettering(_shifted(fronts, shift), _shifted(walls, shift), _shifted(backs, shift), width, height, glyphs)


def _shifted(parts: Sequence[Geometry], dx: float) -> Geometry:
    if not parts:
        empty = np.zeros((0, 3), 'f')
        return Geometry(empty, empty.copy(), np.zeros((0, 2), 'f'), np.zeros((0, 4), 'f'), np.zeros(0, np.uint32))
    whole = merge(list(parts))
    positions = whole.positions.copy()
    positions[:, 0] += dx
    return whole._replace(positions=positions)


def _cap(rings: Iterable[np.ndarray], z: float, facing: float, repeat: float, tessellate: Any) -> Geometry:
    cut = tessellate(list(rings), winding='nonzero')
    points = np.asarray(cut.points, 'f')
    triangles = np.asarray(cut.triangles, np.uint32)
    count = len(points)
    positions = np.column_stack([points, np.full(count, z, 'f')])
    normals = np.tile(np.array([0.0, 0.0, facing], 'f'), (count, 1))
    texcoords = np.column_stack([points[:, 0] / repeat, -points[:, 1] / repeat]).astype('f')
    tangents = np.tile(np.array([facing, 0.0, 0.0, 1.0], 'f'), (count, 1))
    if facing < 0.0:
        triangles = triangles[:, ::-1]
    return Geometry(positions, normals, texcoords, tangents, triangles.ravel())


def _walls(rings: Iterable[np.ndarray], depth: float, smooth: float, repeat: float) -> Geometry:
    positions: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    texcoords: list[np.ndarray] = []
    tangents: list[np.ndarray] = []
    indices: list[np.ndarray] = []
    base = 0
    for ring in rings:
        count = len(ring)
        start, end = _wall_normals(ring, smooth)
        following = np.roll(ring, -1, axis=0)
        run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(np.vstack([ring, ring[:1]]), axis=0), axis=1))])[:count]
        run_end = run + np.linalg.norm(following - ring, axis=1)
        front, back = depth / 2.0, -depth / 2.0
        # four vertices an edge: its start and end, each at the front and at the back
        for point, normal, along, z in (
                (ring, start, run, front), (following, end, run_end, front), (following, end, run_end, back), (ring, start, run, back)):
            positions.append(np.column_stack([point, np.full(count, z)]))
            normals.append(np.column_stack([normal, np.zeros(count)]))
            texcoords.append(np.column_stack([along / repeat, np.full(count, (front - z) / repeat)]))
            direction = following - ring
            direction /= np.maximum(np.linalg.norm(direction, axis=1, keepdims=True), 1e-12)
            tangents.append(np.column_stack([direction, np.zeros(count), np.ones(count)]))
        edge = np.arange(count)
        a, b, c, d = (base + edge, base + count + edge, base + 2 * count + edge, base + 3 * count + edge)
        # counter-clockwise seen from outside: the outward normal is the direction turned right
        indices.append(np.column_stack([a, d, c, a, c, b]).ravel())
        base += 4 * count
    return Geometry(np.vstack(positions).astype('f'), np.vstack(normals).astype('f'), np.vstack(texcoords).astype('f'),
                    np.vstack(tangents).astype('f'), np.concatenate(indices).astype(np.uint32))


def extrude_outline(outline: Iterable[Iterable[float]] | np.ndarray, depth: float, *, holes: Iterable[np.ndarray] = (),
                    smooth: float = math.radians(40.0), repeat: float = 1.0) -> Lettering:
    """A flat shape of any outline, extruded like a letter: ``outline`` is (x, y) points round the shape, ``holes`` the rings of its
    openings, in the units the caller works in.  The result is a :class:`Lettering` whose ``width`` and ``height`` are the outline's
    extent and whose ``glyphs`` is 1; the face is at ``z = depth / 2``.
    """
    from opengl_extrusions.tessellate import tessellate

    outer = np.asarray(list(map(list, outline)) if not isinstance(outline, np.ndarray) else outline, 'f8')
    rings = [outer if _area(outer) > 0.0 else outer[::-1]]
    for hole in holes:
        ring = np.asarray(hole, 'f8')
        rings.append(ring if _area(ring) < 0.0 else ring[::-1])
    face = _cap(rings, depth / 2.0, +1.0, repeat, tessellate)
    back = _cap(rings, -depth / 2.0, -1.0, repeat, tessellate)
    walls = _walls(rings, depth, smooth, repeat) if depth > 0.0 else _shifted([], 0.0)
    low, high = outer.min(axis=0), outer.max(axis=0)
    return Lettering(face, walls, back, float(high[0] - low[0]), float(high[1] - low[1]), 1)
