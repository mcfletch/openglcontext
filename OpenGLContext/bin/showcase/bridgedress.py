"""What is added to the bridge scene's concrete: the girders, cross beams and cable trays under the deck, tags and posters on the piers, and the quay's steps, rings and railings.  No GL.

Each function takes the scene's :class:`~OpenGLContext.bin.showcase.materials.Materials` and plan and answers shapes (static, pooled), so the scene adds them to its children.
Decals are cards cut out by alpha, laid a few millimetres off a column's surface in a strip that follows its curve.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from PIL import Image

from OpenGLContext.bin.showcase import bridgedecals, bridgeplan, build, viaduct
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['barge', 'column_decal', 'decal_material', 'pier_decals', 'quay_shapes', 'rafts', 'skiff', 'underside_shapes', 'wake_strip']

#: How far a decal stands off the concrete, in metres.
OFFSET = 0.006


def decal_material(picture: Image.Image, roughness: float = 0.75) -> PhysicalMaterial:
    """A material wearing ``picture``'s colour and alpha."""
    return PhysicalMaterial(baseTexture=ImageDataTexture(image=picture.convert('RGBA')), baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=roughness)


def column_decal(centre: tuple[float, float], radius: float, angle: float, width: float, height: float, y: float, steps: int = 10) -> Geometry:
    """A strip ``width`` by ``height`` metres bottom at height ``y`` wrapped round the upright column of ``radius`` at ``centre`` (x, z), its middle facing ``angle``
    radians from +x toward +z; its picture reads left to right to a viewer facing the column there, and is cut to the strip once."""
    span = width / radius
    phis = angle + span / 2.0 - span * np.arange(steps + 1) / steps
    cx, cz = centre
    r = radius + OFFSET
    bottom = np.stack([cx + r * np.cos(phis), np.full(steps + 1, y), cz + r * np.sin(phis)], axis=1)
    top = bottom + np.array([0.0, height, 0.0])
    positions = np.concatenate([bottom, top]).astype('f')
    normals = np.concatenate([np.stack([np.cos(phis), np.zeros(steps + 1), np.sin(phis)], axis=1)] * 2).astype('f')
    u = np.arange(steps + 1) / steps
    texcoords = np.concatenate([np.stack([u, np.ones(steps + 1)], axis=1), np.stack([u, np.zeros(steps + 1)], axis=1)]).astype('f')
    tangents = np.concatenate([np.stack([np.sin(phis), np.zeros(steps + 1), -np.cos(phis), np.ones(steps + 1)], axis=1)] * 2).astype('f')
    indices = []
    count = steps + 1
    for k in range(steps):
        indices += [k, k + 1, count + k + 1, k, count + k + 1, count + k]
    geometry = Geometry(positions, normals, texcoords, tangents, np.asarray(indices, np.uint32))
    # wound so the face a viewer outside sees is the front, whichever way the strip runs
    a, b, c = geometry.positions[geometry.indices[:3]]
    if float(np.dot(np.cross(b - a, c - a), normals[0])) < 0.0:
        geometry = geometry._replace(indices=geometry.indices.reshape(-1, 3)[:, ::-1].reshape(-1).copy())
    return geometry


def pier_decals(plan: bridgeplan.Viaduct, seed: int = 1, detail: float = 1.0) -> list[Any]:
    """Tags and posters on the piers' columns, on the faces that a promenade or the quay looks at and the ones along the street: static masked shapes."""
    rng = np.random.default_rng(seed)
    scale = max(0.5, detail)
    pieces: list[tuple[Any, Geometry]] = []
    face = {-9.5: (math.pi / 2, math.pi, 0.0), 18.5: (-math.pi / 2, math.pi, 0.0)}
    for z in plan.bents:
        if z not in face:
            continue
        toward, west, east = face[z]
        for x0, x1 in plan.carriageways:
            x = 0.5 * (x0 + x1)
            ground = bridgeplan.ground_height(z)
            faces = ((toward + rng.uniform(-0.25, 0.25), 'tag'), (west + rng.uniform(-0.2, 0.2), 'poster'), (east + rng.uniform(-0.2, 0.2), 'tag'),
                     (toward + rng.uniform(0.6, 0.9), 'poster'), (toward - rng.uniform(0.6, 0.9), 'poster'))
            for angle, kind in faces:
                if kind == 'tag':
                    picture = bridgedecals.graffiti(int(rng.integers(0, 10_000)), (int(1024 * scale), int(512 * scale)))
                    width, height, y = 1.7, 0.85, ground + 0.5 + 0.8 * float(rng.random())
                else:
                    picture = bridgedecals.poster(int(rng.integers(0, 10_000)), (int(384 * scale), int(576 * scale)))
                    width, height, y = 0.62, 0.93, ground + 1.1 + 0.7 * float(rng.random())
                pieces.append((decal_material(picture), column_decal((x, z), plan.column_radius, float(angle), width, height, y)))
    return [build.static_shape(geometry, material, cast_shadow=False, alpha='MASK', cutoff=0.5, solid=False) for material, geometry in pieces]


def underside_shapes(m: Any, plan: bridgeplan.Viaduct, z0: float, z1: float) -> list[Any]:
    """The girders, cross beams, cable trays with their cables and caged lamps under each carriageway between ``z0`` and ``z1``."""
    girders, trays, cables, cages, lenses = build.Kit(), build.Kit(), build.Kit(), build.Kit(), build.Kit()
    beams = build.Kit()
    for x0, x1 in plan.carriageways:
        under = viaduct.underside(plan, x0, x1, z0, z1)
        girders.add(m['girder'], *under.girders)
        beams.add(m['soffit_b'], *under.diaphragms)
        trays.add(m['galvanised'], *under.trays)
        cables.add(m['cable'], *under.cables)
        cages.add(m['steel_dark'], *under.cages)
        lenses.add(m['lamp_lens'], *under.lamps)
    shapes: list[Any] = []
    for kit_ in (girders, beams, trays, cables, cages, lenses):
        shapes += kit_.shapes()
    return shapes


def _stairs(x: float, width: float, z_wall: float, top: float, bottom: float, rise: float, run: float) -> list[Geometry]:
    """Landing steps against the wall at ``z_wall`` (whose face looks toward -z): from ``top`` down to ``bottom`` in steps of ``rise``, each ``run`` metres out from the
    one above it and ``width`` across, centred on ``x``; each is a block from the bed of its tread to ``bottom``."""
    count = int(math.ceil((top - bottom) / rise))
    out = []
    for i in range(count):
        height = top - rise * (i + 1)
        depth = run * (i + 1)
        centre = (x, 0.5 * (height + bottom), z_wall - 0.5 * depth)
        out.append(surfaces.moved(surfaces.block((width, height - bottom, depth), repeat=1.5), centre))
    return out


def quay_shapes(m: Any, rng: np.random.Generator, x_range: tuple[float, float] = (-150.0, 150.0)) -> list[Any]:
    """The quay wall's fittings along ``x_range``: two flights of stone steps down to the water, iron mooring rings low on the wall, bollards with a chain
    between them along the coping, a steel ladder, and wooden fender piles at the steps."""
    plan = bridgeplan
    wall_z = plan.QUAY_EDGE
    steps, rings, iron, wood = build.Kit(), build.Kit(), build.Kit(), build.Kit()
    wet = build.Kit()
    for x_stair in (-18.0, 28.0):
        flight = _stairs(x_stair, 2.6, wall_z, plan.KERB, plan.WATER_LEVEL - 0.6, 0.38, 0.55)
        above = [bool(g.positions[:, 1].max() > plan.WATER_LEVEL + 0.1) for g in flight]
        steps.add(m['footing'], *[g for g, up in zip(flight, above) if up])
        wet.add(m['ashlar_wet'], *[g for g, up in zip(flight, above) if not up])
        # iron posts and a rope at each side of the steps' head
        for side in (-1.0, 1.0):
            iron.add(m['steel_dark'], build.tube((x_stair + side * 1.45, plan.KERB, wall_z - 0.12), (x_stair + side * 1.45, plan.KERB + 0.9, wall_z - 0.12), 0.03, 6))
    for x in np.arange(x_range[0] + 3.0, x_range[1], 9.0):
        if min(abs(x - x_stair) for x_stair in (-18.0, 28.0)) < 2.5:
            continue
        y = plan.WATER_LEVEL + 0.9 + 0.05 * float(rng.random())
        rings.add(m['steel_dark'], _ring_on_wall(x, y, wall_z))
    for x in np.arange(x_range[0] + 6.0, x_range[1], 12.0):
        iron.add(m['steel_dark'], surfaces.moved(surfaces.cylinder(0.11, 0.5, 10, repeat=0.3), (float(x), plan.KERB + 0.25, wall_z + 0.35)),
                 surfaces.moved(surfaces.cylinder(0.15, 0.08, 10, repeat=0.3), (float(x), plan.KERB + 0.52, wall_z + 0.35)))
    for x in np.arange(x_range[0] + 6.0, x_range[1] - 12.0, 12.0):
        if min(abs(x - x_stair) for x_stair in (-18.0, 28.0)) < 6.0:
            continue
        iron.add(m['steel_dark'], build.tube((float(x), plan.KERB + 0.42, wall_z + 0.35), (float(x) + 12.0, plan.KERB + 0.42, wall_z + 0.35), 0.012, 4))
    # a ladder: two rails and rungs, down the wall from the coping into the water
    x = 8.0
    for dx in (-0.2, 0.2):
        iron.add(m['steel_dark'], build.tube((x + dx, plan.KERB + 0.4, wall_z - 0.09), (x + dx, plan.WATER_LEVEL - 1.0, wall_z - 0.09), 0.02, 6))
    for y in np.arange(plan.WATER_LEVEL - 0.9, plan.KERB, 0.3):
        iron.add(m['steel_dark'], build.tube((x - 0.2, float(y), wall_z - 0.09), (x + 0.2, float(y), wall_z - 0.09), 0.015, 5))
    # fender piles at the steps
    for x_pile in (-21.5, -14.5, 24.5, 31.5):
        wood.add(m['wood'], surfaces.moved(surfaces.cylinder(0.14, 3.6, 10, repeat=0.5), (x_pile, plan.WATER_LEVEL + 0.3 - 0.0, wall_z - 0.9)))
    shapes: list[Any] = []
    for kit_ in (steps, wet, rings, iron, wood):
        shapes += kit_.shapes()
    return shapes


def _ring_on_wall(x: float, y: float, z: float) -> Geometry:
    """An iron mooring ring on the wall's face (toward -z): a ring of ``tube`` pieces standing off the wall."""
    pieces = []
    sides = 12
    for k in range(sides):
        a0, a1 = 2.0 * math.pi * k / sides, 2.0 * math.pi * (k + 1) / sides
        r = 0.13
        pieces.append(build.tube((x + r * math.cos(a0), y + r * math.sin(a0), z - 0.07), (x + r * math.cos(a1), y + r * math.sin(a1), z - 0.07), 0.018, 5))
    pieces.append(surfaces.moved(surfaces.block((0.1, 0.1, 0.05)), (x, y + 0.15, z - 0.03)))
    return surfaces.merge(pieces)


def _smoothstep(a: float, b: float, x: float) -> float:
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _hull(length: float, beam: float, depth: float, stations: int = 11, points: int = 9) -> np.ndarray:
    """Rings ``(stations, points, 3)`` of a hull along x with its keel at y = 0: each a U from one gunwale down to the keel and up to the other, from a squared
    transom at -x to a pointed, upswept bow at +x."""
    rings = np.zeros((stations, points, 3))
    for i in range(stations):
        t = i / (stations - 1.0)
        width = beam / 2.0 * (1.0 - 0.9 * _smoothstep(0.5, 1.0, t) ** 1.3) * (0.72 + 0.28 * min(1.0, t * 3.0))
        gunwale = depth * (1.0 + 0.3 * _smoothstep(0.7, 1.0, t))
        keel = 0.3 * depth * _smoothstep(0.55, 1.0, t) ** 2
        for j in range(points):
            theta = (-1.0 + 2.0 * j / (points - 1.0)) * math.pi / 2.0
            rings[i, j] = (-length / 2.0 + length * t, keel + (gunwale - keel) * (1.0 - math.cos(theta) ** 0.85), width * math.sin(theta))
    return rings


def skiff(m: Any, at: tuple[float, float, float], yaw: float = 0.0, length: float = 4.6, paint: str = 'boat_blue') -> list[Any]:
    """A rowing boat with its keel at ``at`` (x, y, z), pointing along x turned by ``yaw``: a painted hull, wooden thwarts and gunwales, oars shipped."""
    from OpenGLContext.bin.showcase.assets import kit as akit  # noqa: PLC0415 only the boats need it

    beam, depth = length * 0.34, 0.5
    rings = _hull(length, beam, depth)
    inside = rings * np.array([0.94, 1.0, 0.9]) + np.array([0.0, 0.04, 0.0])
    hull = build.Kit()
    place = lambda g: build.turned(g, yaw, at)  # noqa: E731 every piece is turned and moved the same way
    hull.add(m[paint], place(akit.loft(rings, False, 0.8, True)))
    hull.add(m['wood_boat'], place(akit.loft(inside, False, 0.8, False)))
    for x in (-0.15 * length, 0.12 * length, 0.28 * length):
        hull.add(m['wood_boat'], place(surfaces.moved(surfaces.block((0.22, 0.04, beam * 0.9)), (x, depth * 0.55, 0.0))))
    for side in (-1.0, 1.0):
        hull.add(m['wood_boat'], place(surfaces.moved(surfaces.block((length * 0.8, 0.03, 0.04)), (-0.05 * length, depth * 0.98, side * beam * 0.46))))
    hull.add(m['wood_boat'], place(build.tube((-0.3, depth * 0.75, -beam * 0.15), (-1.7, depth * 0.45, beam * 1.05), 0.022, 6)),
             place(build.tube((0.2, depth * 0.75, beam * 0.15), (1.5, depth * 0.45, -beam * 1.05), 0.022, 6)))
    return hull.shapes()


def barge(m: Any, at: tuple[float, float, float], length: float = 11.0, beam: float = 3.2) -> list[Any]:
    """A canal barge moored along x with its waterline at ``at`` (x, y, z): a steel hull with a rubbing strake, a cabin of painted planks with windows, a roof with
    planters and a bicycle's worth of clutter, a chimney, a wheelhouse at the stern."""
    kit_ = build.Kit()
    x, y, z = at
    from OpenGLContext.bin.showcase.assets import kit as akit  # noqa: PLC0415 only the boats need it

    rings = _hull(length, beam, 1.15, stations=13, points=11) + np.array([x, y - 0.9, z])
    kit_.add(m['barge_hull'], akit.loft(rings, False, 1.6, True))
    kit_.add(m['barge_hull'], akit.loft(rings * np.array([1.0, 1.0, 1.0]) + np.array([0.0, 0.0, 0.0]) - (rings - np.array([x, y - 0.9, z])) * np.array([0.04, 0.0, 0.06]), False, 1.6, False))
    for side in (-1.0, 1.0):
        kit_.add(m['steel_dark'], surfaces.moved(surfaces.block((length * 0.86, 0.12, 0.08)), (x - length * 0.04, y + 0.22, z + side * (beam / 2.0 - 0.03))))
    cabin_len = length * 0.62
    cabin = surfaces.moved(surfaces.block((cabin_len, 1.85, beam * 0.82), repeat=1.0), (x - length * 0.1, y + 0.2 + 0.925, z))
    kit_.add(m['barge_cabin'], cabin)
    kit_.add(m['barge_roof'], surfaces.moved(surfaces.block((cabin_len + 0.2, 0.1, beam * 0.82 + 0.2)), (x - length * 0.1, y + 0.2 + 1.9, z)))
    for k in range(5):
        wx = x - length * 0.1 - cabin_len / 2 + 0.9 + k * (cabin_len - 1.4) / 4
        for side in (-1.0, 1.0):
            kit_.add(m['barge_glass'], surfaces.moved(surfaces.block((0.8, 0.7, 0.02)), (wx, y + 0.2 + 1.05, z + side * (beam * 0.41 + 0.005))))
            kit_.add(m['barge_trim'], surfaces.moved(surfaces.block((0.92, 0.82, 0.015)), (wx, y + 0.2 + 1.05, z + side * (beam * 0.41 - 0.002))))
    kit_.add(m['steel_dark'], build.tube((x - length * 0.1 + 1.5, y + 2.1, z + 0.5), (x - length * 0.1 + 1.5, y + 3.0, z + 0.5), 0.09, 8))
    for k in range(3):
        kit_.add(m['planter'], surfaces.moved(surfaces.block((1.1, 0.3, 0.5)), (x - length * 0.1 - 1.8 + 1.5 * k, y + 2.2, z - 0.7 + 0.2 * (k % 2))))
    kit_.add(m['wood_boat'], surfaces.moved(surfaces.block((length * 0.2, 0.75, beam * 0.7)), (x - length * 0.4 + 0.2, y + 0.55, z)))
    return kit_.shapes()


def wake_strip(length: float = 14.0, half_width: float = 3.6, y: float = 0.0) -> Geometry:
    """A flat V of foam, ``length`` long behind a point at the origin along -x, opening to ``half_width`` each side, facing up; texture across the V, 0 at the point."""
    rows, columns = 12, 24
    xs = np.linspace(0.0, -length, rows)
    zs = np.linspace(-1.0, 1.0, columns)
    positions, texcoords = [], []
    for i, x in enumerate(xs):
        spread = half_width * (i / (rows - 1.0)) ** 0.9 + 0.3
        for j, s in enumerate(zs):
            positions.append((x, y, s * spread))
            texcoords.append((j / (columns - 1.0), i / (rows - 1.0)))
    indices = []
    for i in range(rows - 1):
        for j in range(columns - 1):
            a = i * columns + j
            indices += [a, a + 1, a + columns, a + 1, a + columns + 1, a + columns]
    pos = np.asarray(positions, 'f')
    geometry = Geometry(pos, np.tile(np.array([0.0, 1.0, 0.0], 'f'), (len(pos), 1)), np.asarray(texcoords, 'f'), np.tile(np.array([0.0, 0.0, 1.0, 1.0], 'f'), (len(pos), 1)),
                        np.asarray(indices, np.uint32))
    a, b, c = geometry.positions[geometry.indices[:3]]
    if float(np.cross(b - a, c - a)[1]) < 0.0:
        geometry = geometry._replace(indices=geometry.indices.reshape(-1, 3)[:, ::-1].reshape(-1).copy())
    return geometry


def rafts(level: float, runs: Sequence[tuple[float, float, float, float]], seed: int = 1, detail: float = 1.0) -> list[Any]:
    """Rafts of flotsam lying on the water at ``level``: each run is ``(x from, x to, z of the wall, width)``, a flat strip from the wall out to ``width`` metres (toward
    +z where the width is positive, -z where it is negative) wearing :func:`~OpenGLContext.bin.showcase.bridgedecals.flotsam`, densest at the wall.  Static masked shapes."""
    pictures = [decal_material(bridgedecals.flotsam(seed + k, (int(1024 * max(0.5, detail)), int(256 * max(0.5, detail)))), 0.8) for k in range(3)]
    groups: dict[int, list[Geometry]] = {}
    for index, (x0, x1, z_wall, width) in enumerate(runs):
        near, far = z_wall, z_wall + width
        quad = np.array([[x0, level, near], [x1, level, near], [x1, level, far], [x0, level, far]], 'f')
        length = x1 - x0
        uv = np.array([[0.0, 1.0], [length / 4.0, 1.0], [length / 4.0, 0.0], [0.0, 0.0]], 'f')
        geometry = Geometry(quad, np.tile(np.array([0.0, 1.0, 0.0], 'f'), (4, 1)), uv, np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (4, 1)), np.array([0, 3, 2, 0, 2, 1], np.uint32))
        a, b, c = geometry.positions[geometry.indices[:3]]
        if float(np.cross(b - a, c - a)[1]) < 0.0:
            geometry = geometry._replace(indices=geometry.indices.reshape(-1, 3)[:, ::-1].reshape(-1).copy())
        groups.setdefault(index % 3, []).append(geometry)
    return [build.static_shape(surfaces.merge(parts), pictures[k], cast_shadow=False, alpha='MASK', cutoff=0.5, solid=False) for k, parts in groups.items()]
