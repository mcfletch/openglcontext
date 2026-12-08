"""The highway viaduct's geometry: deck sections swept along z, piers with cap beams and bearings, guard rails, expansion joints and down pipes.

Every function answers :class:`~OpenGLContext.scenegraph.surfaces.Geometry` in world space for the caller to give a material and gather
in a :class:`~OpenGLContext.bin.showcase.build.Kit`.  :func:`in_deck_shadow` answers whether the deck's sections stand between a point and the sun,
for placing what should be in shade.  No GL.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from OpenGLContext.bin.showcase import bridgeplan
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['BEARING_HEIGHT', 'JOINT_WIDTH', 'PierBent', 'Underside', 'cable_tray', 'deck_outline', 'down_pipe', 'expansion_joint', 'guard_rail', 'in_deck_shadow',
           'pier_bent', 'prism_along_z', 'underside']

#: The height of an elastomeric bearing pad between a cap beam and the deck.
BEARING_HEIGHT = 0.14
#: The width of an expansion joint's cover plate along the road.
JOINT_WIDTH = 0.4
#: The cap beam's depth along z, and how far below the soffit it hangs.
CAP_DEPTH, CAP_DROP = 2.2, 1.5


def _area(points: np.ndarray) -> float:
    return 0.5 * float(np.sum(points[:, 0] * np.roll(points[:, 1], -1) - np.roll(points[:, 0], -1) * points[:, 1]))


def prism_along_z(outline: Sequence[tuple[float, float]], z0: float, z1: float, uv: float = 1.0) -> Geometry:
    """A convex ``outline`` of (x, y) points swept from ``z0`` to ``z1``, flat-shaded and capped, either way round.

    Texture coordinates are the metre along z and along the outline divided by ``uv``, and tangents run along z.
    """
    points = np.asarray(outline, 'f8')
    if _area(points) < 0.0:
        points = points[::-1]
    count = len(points)
    following = np.roll(points, -1, axis=0)
    lengths = np.linalg.norm(following - points, axis=1)
    walked = np.concatenate([[0.0], np.cumsum(lengths)])
    positions: list[tuple[float, float, float]] = []
    normals: list[tuple[float, float, float]] = []
    texcoords: list[tuple[float, float]] = []
    indices: list[int] = []
    span = z1 - z0
    for side in range(count):
        (ax, ay), (bx, by) = points[side], following[side]
        dx, dy = (bx - ax) / lengths[side], (by - ay) / lengths[side]
        base = len(positions)
        positions += [(ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1)]
        normals += [(dy, -dx, 0.0)] * 4
        texcoords += [(0.0, walked[side]), (0.0, walked[side + 1]), (span, walked[side + 1]), (span, walked[side])]
        indices += [base, base + 1, base + 2, base, base + 2, base + 3]
    tangents = [(0.0, 0.0, 1.0, 1.0)] * len(positions)
    centre = points.mean(axis=0)
    for z, facing in ((z0, -1.0), (z1, 1.0)):
        base = len(positions)
        ring = [(centre[0], centre[1])] + [tuple(p) for p in points]
        positions += [(x, y, z) for x, y in ring]
        normals += [(0.0, 0.0, facing)] * len(ring)
        texcoords += [(x, y) for x, y in ring]
        tangents += [(1.0, 0.0, 0.0, 1.0)] * len(ring)
        for side in range(count):
            first, second = base + 1 + side, base + 1 + (side + 1) % count
            indices += [base, first, second] if facing > 0 else [base, second, first]
    return Geometry(np.asarray(positions, 'f'), np.asarray(normals, 'f'), (np.asarray(texcoords, 'f') / float(uv)).astype('f'),
                    np.asarray(tangents, 'f'), np.asarray(indices, np.uint32))


def deck_outline(x0: float, x1: float, soffit: float, top: float, wing: float = 2.4, tip: float = 0.7) -> list[tuple[float, float]]:
    """The section of one carriageway from ``x0`` to ``x1``: flat on top at ``top``, flat underneath at ``soffit`` between two wings
    that thin to ``tip`` metres at the edge, counter-clockwise."""
    return [(x0, top - tip), (x0 + wing, soffit), (x1 - wing, soffit), (x1, top - tip), (x1, top), (x0, top)]


def _clip_ray(outline: np.ndarray, origin: np.ndarray, direction: np.ndarray) -> tuple[float, float] | None:
    """The parameters where the ray enters and leaves the convex counter-clockwise ``outline``, or ``None``."""
    enter, leave = 0.0, np.inf
    following = np.roll(outline, -1, axis=0)
    for a, b in zip(outline, following):
        edge = b - a
        inward = np.array([-edge[1], edge[0]])
        along = float(inward @ direction)
        distance = float(inward @ (origin - a))
        if abs(along) < 1e-12:
            if distance < 0.0:
                return None
            continue
        t = -distance / along
        if along > 0.0:
            enter = max(enter, t)
        else:
            leave = min(leave, t)
        if enter > leave:
            return None
    return enter, leave


def in_deck_shadow(point: Sequence[float], toward: Sequence[float], plan: bridgeplan.Viaduct) -> bool:
    """Whether the highway's deck stands between ``point`` and the sun, which is along the unit vector ``toward`` from it."""
    p, s = np.asarray(point, 'f8'), np.asarray(toward, 'f8')
    direction = np.array([s[0], s[1]])
    if abs(direction[1]) < 1e-9:
        return False
    for x0, x1 in plan.carriageways:
        outline = np.asarray(deck_outline(x0, x1, plan.soffit, plan.top, plan.wing, plan.tip), 'f8')
        found = _clip_ray(outline, np.array([p[0], p[1]]), direction)
        if found is None:
            continue
        enter, leave = found
        # the deck lies over a range of z: the ray is in it where its z is inside that range at some t of the crossing
        z_enter, z_leave = p[2] + enter * s[2], p[2] + leave * s[2]
        low, high = plan.length
        if max(z_enter, z_leave) >= low and min(z_enter, z_leave) <= high:
            return True
    return False


@dataclass
class PierBent:
    """The parts of one row of piers: a column under each carriageway, the cap beam across them and a bearing pad on the beam for each column."""

    columns: list[Geometry]
    cap: Geometry
    bearings: list[Geometry]
    footings: list[Geometry]


def pier_bent(plan: bridgeplan.Viaduct, z: float) -> PierBent:
    """The piers of ``plan`` at ``z``: round columns from the ground to a cap beam that hangs :data:`CAP_DROP` under the soffit."""
    ground = bridgeplan.ground_height(z)
    beam_top = plan.soffit - BEARING_HEIGHT
    beam_bottom = plan.soffit - CAP_DROP
    columns, bearings, footings = [], [], []
    for x0, x1 in plan.carriageways:
        x = 0.5 * (x0 + x1)
        columns.append(surfaces.moved(surfaces.cylinder(plan.column_radius, beam_bottom - ground, 20, repeat=2.0), (x, 0.5 * (beam_bottom + ground), z)))
        footings.append(surfaces.moved(surfaces.block((2.6, 0.4, 2.6), repeat=2.0), (x, ground + 0.2, z)))
        for dx in (-1.9, 1.9):
            bearings.append(surfaces.moved(surfaces.block((0.7, BEARING_HEIGHT, 0.7)), (x + dx, beam_top + 0.5 * BEARING_HEIGHT, z)))
    reach = 0.5 * plan.width - 2.0
    cap = surfaces.moved(surfaces.block((2.0 * reach, beam_top - beam_bottom, CAP_DEPTH), repeat=2.0, chamfer=0.0),
                         (0.5 * (plan.carriageways[0][0] + plan.carriageways[1][1]), 0.5 * (beam_top + beam_bottom), z))
    return PierBent(columns, cap, bearings, footings)


def guard_rail(x: float, y: float, z0: float, z1: float, spacing: float = 2.0, height: float = 0.75) -> tuple[list[Geometry], list[Geometry]]:
    """Steel posts every ``spacing`` metres from ``z0`` to ``z1`` at ``x`` standing on ``y``, and the two rails along them, as ``(posts, rails)``."""
    count = int(round((z1 - z0) / spacing)) + 1
    zs = np.linspace(z0, z1, count)
    posts = [surfaces.moved(surfaces.block((0.1, height, 0.08)), (x, y + 0.5 * height, float(z))) for z in zs]
    rails = [surfaces.moved(surfaces.block((0.06, 0.12, z1 - z0)), (x, y + h * height, 0.5 * (z0 + z1))) for h in (0.55, 0.9)]
    return posts, rails


def expansion_joint(x0: float, x1: float, y: float, z: float) -> Geometry:
    """A joint's cover plate across the soffit from ``x0`` to ``x1`` at height ``y``, centred on ``z``."""
    return surfaces.moved(surfaces.block((x1 - x0, 0.05, JOINT_WIDTH)), (0.5 * (x0 + x1), y, z))


def down_pipe(x: float, y0: float, y1: float, z: float, radius: float = 0.08, sides: int = 10) -> Geometry:
    """A vertical pipe at ``(x, z)`` from height ``y0`` to ``y1``."""
    return surfaces.moved(surfaces.cylinder(radius, y1 - y0, sides, repeat=0.5), (x, 0.5 * (y0 + y1), z))


#: The girders under a carriageway: how many, how wide and how deep, in metres.
GIRDERS, GIRDER_WIDTH, GIRDER_DEPTH = 3, 0.5, 0.62
#: The cross beams between the girders: their spacing along z, their width along z and their depth.
DIAPHRAGM_SPACING, DIAPHRAGM_WIDTH, DIAPHRAGM_DEPTH = 7.5, 0.32, 0.42


@dataclass
class Underside:
    """What hangs under the deck of one carriageway: ``girders`` along z, ``diaphragms`` across between them, the ``trays`` that carry cable
    along a girder with their ``cables``, and ``lamps`` (a cage over a bulkhead light) hung from the trays."""

    girders: list[Geometry]
    diaphragms: list[Geometry]
    trays: list[Geometry]
    cables: list[Geometry]
    lamps: list[Geometry]
    cages: list[Geometry]


def cable_tray(x: float, y: float, z0: float, z1: float, width: float = 0.3, lip: float = 0.05) -> list[Geometry]:
    """A steel cable tray along z from ``z0`` to ``z1`` centred on ``x`` with its floor at ``y``: a flat bed and two lips, as boxes."""
    length = z1 - z0
    zc = 0.5 * (z0 + z1)
    bed = surfaces.moved(surfaces.block((width, 0.025, length), repeat=1.0), (x, y, zc))
    sides = [surfaces.moved(surfaces.block((0.025, lip, length), repeat=1.0), (x + side * 0.5 * width, y + 0.5 * lip, zc)) for side in (-1.0, 1.0)]
    return [bed, *sides]


def underside(plan: bridgeplan.Viaduct, x0: float, x1: float, z0: float, z1: float, *, lamp_spacing: float = 9.0) -> Underside:
    """The underside of the carriageway from ``x0`` to ``x1`` between ``z0`` and ``z1``, under its flat soffit: three girders along z, cross beams
    between them every :data:`DIAPHRAGM_SPACING` metres, a cable tray beside the middle girder with a bundle of cables in it, and a caged lamp every
    ``lamp_spacing`` metres.  The cross beams and lamps keep clear of the cap beams at the plan's bents."""
    soffit = plan.soffit
    flat = (x0 + plan.wing, x1 - plan.wing)
    span = flat[1] - flat[0]
    xs = [flat[0] + span * (k + 0.5) / GIRDERS for k in range(GIRDERS)]
    length = z1 - z0
    zc = 0.5 * (z0 + z1)
    girders = [surfaces.moved(surfaces.block((GIRDER_WIDTH, GIRDER_DEPTH, length), repeat=2.0), (x, soffit - 0.5 * GIRDER_DEPTH, zc)) for x in xs]
    diaphragms: list[Geometry] = []
    z = z0 + DIAPHRAGM_SPACING * 0.5
    while z < z1 - 1.0:
        if all(abs(z - bent) > 2.0 for bent in plan.bents):
            for left, right in zip(xs, xs[1:]):
                width = right - left - GIRDER_WIDTH
                diaphragms.append(surfaces.moved(surfaces.block((width, DIAPHRAGM_DEPTH, DIAPHRAGM_WIDTH), repeat=2.0),
                                                 (0.5 * (left + right), soffit - 0.5 * DIAPHRAGM_DEPTH, z)))
        z += DIAPHRAGM_SPACING
    tray_x = xs[1] + 0.5 * GIRDER_WIDTH + 0.3
    tray_y = soffit - 0.3
    trays: list[Geometry] = []
    cables: list[Geometry] = []
    lamps: list[Geometry] = []
    cages: list[Geometry] = []
    for a, b in _runs(z0, z1, plan.bents, 1.2):
        trays += cable_tray(tray_x, tray_y, a, b)
        for k, dx in enumerate((-0.07, 0.0, 0.07)):
            cables.append(_along_z(surfaces.cylinder(0.022, b - a, 8, repeat=0.2), (tray_x + dx, tray_y + 0.04 + 0.02 * (k % 2), 0.5 * (a + b))))
        # brackets that hang the tray from the soffit, every 2.4 m
        for zb in np.arange(a + 0.6, b - 0.3, 2.4):
            for side in (-1.0, 1.0):
                trays.append(surfaces.moved(surfaces.block((0.02, 0.3, 0.04)), (tray_x + side * 0.15, soffit - 0.15, float(zb))))
    z = z0 + lamp_spacing * 0.5
    while z < z1:
        if all(abs(z - bent) > 2.5 for bent in plan.bents):
            lamps.append(surfaces.moved(surfaces.block((0.34, 0.12, 0.2)), (tray_x + 0.5, soffit - 0.06, z)))
            cages.append(surfaces.moved(surfaces.block((0.4, 0.16, 0.26)), (tray_x + 0.5, soffit - 0.08, z)))
        z += lamp_spacing
    return Underside(girders, diaphragms, trays, cables, lamps, cages)


def _runs(z0: float, z1: float, bents: Sequence[float], clear: float) -> list[tuple[float, float]]:
    """The stretches of ``z0`` to ``z1`` between the cap beams at ``bents``, each ``clear`` metres short of a beam."""
    marks = sorted(bent for bent in bents if z0 < bent < z1)
    edges = [z0 + 0.3] + [m for bent in marks for m in (bent - CAP_DEPTH / 2.0 - clear, bent + CAP_DEPTH / 2.0 + clear)] + [z1 - 0.3]
    return [(a, b) for a, b in zip(edges[0::2], edges[1::2]) if b - a > 1.0]


def _along_z(geometry: Geometry, at: Sequence[float]) -> Geometry:
    """An upright cylinder laid along z, centred on ``at``."""
    return surfaces.placed(geometry, tuple(float(v) for v in at), (1.0, 0.0, 0.0, 1.5707963267948966))
