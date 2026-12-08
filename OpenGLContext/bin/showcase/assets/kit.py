"""The geometry and assembly tools the showcase assets are built with.

Geometry is :class:`~OpenGLContext.scenegraph.surfaces.Geometry`: positions, normals, texture coordinates in
metres over a texture's repeat, tangents and triangle indices.  The builders here make the shapes the assets
are made of (rounded boxes, surfaces of revolution, lofts through rings of points, tubes, cards) and move,
mirror and merge them.  Tubes are swept with :mod:`opengl_extrusions`.

An asset is assembled in a :class:`Builder`: geometry added under a material's name, sub-assemblies that
move (:meth:`Builder.child`) and lights.  :meth:`Builder.template` merges what was added into one static mesh
for each material and each part.  A :class:`Template` is made once for a kind of asset; each
:meth:`Template.instance` is a new :class:`Asset` whose shapes share the template's meshes and the registry's
appearances, so the renderer sees one geometry and one appearance for every copy and draws them as a batch.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from OpenGLContext.scenegraph import basenodes, natural
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.surfaces import Geometry, merge

__all__ = [
    'Asset', 'Builder', 'Geometry', 'Grid', 'bar', 'beam', 'bezier', 'catenary', 'cylinder', 'LightSpec', 'Template', 'box', 'card_strip', 'cached', 'combine', 'extruded',
    'from_mesh', 'identity', 'loft', 'merge', 'mirror_x', 'planar', 'quad', 'revolve', 'rotation_matrix', 'sheet', 'sphere',
    'tangents_from_uv', 'transformed', 'trs', 'tube', 'turned', 'bounds_of', 'ring_xy', 'ring_xz',
]


#: A point and a run of points: a sequence of numbers or an array.
Point = Sequence[float] | np.ndarray
Points = Sequence[Sequence[float]] | np.ndarray


# --- matrices ------------------------------------------------------------------------------------------------

def identity() -> np.ndarray:
    """The 4 by 4 identity."""
    return np.eye(4)


def rotation_matrix(axis: Point, angle: float) -> np.ndarray:
    """The 3 by 3 rotation of ``angle`` radians about ``axis``."""
    vector = np.asarray(axis, 'd')
    length = float(np.linalg.norm(vector))
    if length == 0.0 or angle == 0.0:
        return np.eye(3)
    x, y, z = vector / length
    cos, sin = math.cos(angle), math.sin(angle)
    cross = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    return np.asarray(cos * np.eye(3) + (1.0 - cos) * np.outer((x, y, z), (x, y, z)) + sin * cross)


def trs(translation: Point = (0.0, 0.0, 0.0), rotation: Point = (0.0, 1.0, 0.0, 0.0),
        scale: Sequence[float] | float = 1.0) -> np.ndarray:
    """The 4 by 4 matrix of a translation, a rotation (axis and angle, as VRML97 has it) and a scale, applied in that order's reverse (scale first)."""
    matrix = np.eye(4)
    scales = np.broadcast_to(np.asarray(scale, 'd'), (3,))
    matrix[:3, :3] = rotation_matrix(rotation[:3], float(rotation[3])) @ np.diag(scales)
    matrix[:3, 3] = translation
    return matrix


# --- geometry operations ---------------------------------------------------------------------------------------

def transformed(geometry: Geometry, matrix: np.ndarray) -> Geometry:
    """``geometry`` under a 4 by 4 matrix; normals and tangents turn with it, and a mirroring matrix turns the winding over."""
    linear = np.asarray(matrix, 'd')[:3, :3]
    positions = geometry.positions @ linear.T + np.asarray(matrix, 'd')[:3, 3]
    inverse = np.linalg.inv(linear).T
    normals = geometry.normals @ inverse.T
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    tangents = geometry.tangents.astype('d')
    xyz = tangents[:, :3] @ linear.T
    xyz /= np.maximum(np.linalg.norm(xyz, axis=1, keepdims=True), 1e-12)
    indices = geometry.indices
    if np.linalg.det(linear) < 0.0:
        indices = indices.reshape(-1, 3)[:, ::-1].reshape(-1)
        tangents[:, 3] = -tangents[:, 3]
    return Geometry(positions.astype('f'), normals.astype('f'), geometry.texcoords,
                    np.concatenate([xyz, tangents[:, 3:]], axis=1).astype('f'), np.ascontiguousarray(indices, np.uint32))


def turned(geometry: Geometry, translation: Point = (0.0, 0.0, 0.0),
           rotation: Point = (0.0, 1.0, 0.0, 0.0), scale: Sequence[float] | float = 1.0) -> Geometry:
    """``geometry`` scaled, rotated and moved, in that order."""
    return transformed(geometry, trs(translation, rotation, scale))


def mirror_x(geometry: Geometry) -> Geometry:
    """``geometry`` reflected across the plane x = 0, texture and winding kept right."""
    return transformed(geometry, np.diag([-1.0, 1.0, 1.0, 1.0]))


def combine(*parts: Geometry | Iterable[Geometry] | None) -> Geometry:
    """One mesh of the geometries given, each either a geometry or a sequence of them; ``None`` is skipped."""
    flat: list[Geometry] = []
    for part in parts:
        if part is None:
            continue
        if isinstance(part, Geometry):
            flat.append(part)
        else:
            flat.extend(item for item in part if item is not None)
    return merge(flat)


def bounds_of(geometry: Geometry) -> tuple[np.ndarray, np.ndarray]:
    """The corners of the box round ``geometry``'s positions."""
    return geometry.positions.min(axis=0).astype('d'), geometry.positions.max(axis=0).astype('d')


def tangents_from_uv(positions: np.ndarray, normals: np.ndarray, texcoords: np.ndarray,
                     indices: np.ndarray) -> np.ndarray:
    """Tangents, ``(N, 4)``: along u, with a handedness that puts the bitangent toward the top of the map (against v), as ``surfaces`` has them."""
    points = np.asarray(positions, 'd')
    uv = np.asarray(texcoords, 'd')
    triangles = np.asarray(indices).reshape(-1, 3)
    p0, p1, p2 = points[triangles[:, 0]], points[triangles[:, 1]], points[triangles[:, 2]]
    e1, e2 = p1 - p0, p2 - p0
    d1, d2 = uv[triangles[:, 1]] - uv[triangles[:, 0]], uv[triangles[:, 2]] - uv[triangles[:, 0]]
    determinant = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    safe = np.where(np.abs(determinant) < 1e-18, 1.0, determinant)
    along_u = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / safe[:, None]
    along_v = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / safe[:, None]
    along_u[np.abs(determinant) < 1e-18] = 0.0
    along_v[np.abs(determinant) < 1e-18] = 0.0
    u_sum = np.zeros_like(points)
    v_sum = np.zeros_like(points)
    for corner in range(3):
        np.add.at(u_sum, triangles[:, corner], along_u)
        np.add.at(v_sum, triangles[:, corner], along_v)
    unit = np.asarray(normals, 'd')
    tangent = u_sum - unit * np.sum(u_sum * unit, axis=1, keepdims=True)
    length = np.linalg.norm(tangent, axis=1, keepdims=True)
    fallback = np.cross(unit, np.array([0.0, 1.0, 0.0]) + 1e-3)
    fallback /= np.maximum(np.linalg.norm(fallback, axis=1, keepdims=True), 1e-12)
    tangent = np.where(length < 1e-12, fallback, tangent / np.maximum(length, 1e-12))
    handed = np.sum(np.cross(unit, tangent) * -v_sum, axis=1)
    sign = np.where(handed >= 0.0, 1.0, -1.0)
    return np.concatenate([tangent, sign[:, None]], axis=1).astype('f')


def _smooth_normals(positions: np.ndarray, indices: np.ndarray) -> np.ndarray:
    return np.asarray(natural.smooth_normals(np.asarray(positions, 'd'), np.asarray(indices).reshape(-1, 3)))


def planar(positions: np.ndarray, normals: np.ndarray, repeat: float = 1.0) -> np.ndarray:
    """Texture coordinates in metres over ``repeat``, each vertex projected along the axis its normal points along most.

    u runs along x for a face facing y or z and along z for a face facing x; v runs down the y axis, and along z
    on a face that faces up or down.
    """
    n = np.abs(normals)
    axis = np.argmax(n, axis=1)
    uv = np.empty((len(positions), 2))
    x_face, y_face, z_face = axis == 0, axis == 1, axis == 2
    uv[x_face] = np.stack([positions[x_face, 2], -positions[x_face, 1]], axis=1)
    uv[y_face] = np.stack([positions[y_face, 0], positions[y_face, 2]], axis=1)
    uv[z_face] = np.stack([positions[z_face, 0], -positions[z_face, 1]], axis=1)
    return (uv / float(repeat)).astype('f')


def _oriented(positions: np.ndarray, normals: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """``indices`` with each triangle wound so that it faces the way its vertex normals face."""
    triangles = np.asarray(indices).reshape(-1, 3)
    corners = positions[triangles]
    faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    average = normals[triangles].sum(axis=1)
    wrong = np.sum(faces * average, axis=1) < 0.0
    triangles = triangles.copy()
    triangles[wrong] = triangles[wrong][:, ::-1]
    return np.ascontiguousarray(triangles.reshape(-1), np.uint32)


def sheet(positions: np.ndarray, indices: np.ndarray, repeat: float = 1.0, normals: Optional[np.ndarray] = None,
          texcoords: Optional[np.ndarray] = None, smooth: bool = True, orient: bool = True) -> Geometry:
    """Geometry from points and triangles: smooth normals where none are given, planar texture coordinates where none are given, tangents, and a winding that agrees with the normals."""
    points = np.asarray(positions, 'd')
    triangles = np.asarray(indices, np.uint32).reshape(-1)
    if normals is None:
        normals = _smooth_normals(points, triangles) if smooth else _faceted_normals(points, triangles)
    unit = np.asarray(normals, 'd')
    uv = planar(points, unit, repeat) if texcoords is None else np.asarray(texcoords, 'f')
    if orient:
        triangles = _oriented(points, unit, triangles)
    return Geometry(points.astype('f'), unit.astype('f'), uv.astype('f'),
                    tangents_from_uv(points, unit, uv, triangles), triangles)


def _faceted_normals(points: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    corners = points[triangles.reshape(-1, 3)]
    faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals = np.zeros_like(points)
    for corner in range(3):
        normals[triangles.reshape(-1, 3)[:, corner]] = faces
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    return np.asarray(normals / np.maximum(length, 1e-12))


# --- shapes ----------------------------------------------------------------------------------------------------

def _axis_samples(half: float, radius: float, segments: int) -> np.ndarray:
    """Coordinates across one side of a rounded box: the flat part's two ends, and the round at each end."""
    fractions = (1.0 - np.cos(np.linspace(0.0, math.pi / 2.0, segments + 1))) if segments > 0 else np.array([0.0, 1.0])
    low = -half + radius * fractions
    return np.concatenate([low, -low[::-1]])


def box(size: Sequence[float], radius: float = 0.0, repeat: float = 1.0, segments: Optional[int] = None,
        faces: str = 'xXyYzZ') -> Geometry:
    """A box of ``size`` (x, y, z) centred on its origin whose edges are rounded to ``radius`` metres.

    ``segments`` are the facets of each rounded edge: 2 by default, 1 where ``radius`` is under 2 cm.  ``faces`` names those wanted: lower case is the face
    toward -x, -y or -z and upper case the face toward +x, +y or +z, so ``'xXyYzZ'`` is the whole box and a
    bench top without an underside leaves out ``'y'``.  Texture coordinates are planar over each face, in metres
    over ``repeat``.
    """
    half = np.asarray(size, 'd') / 2.0
    radius = float(min(radius, half.min() * 0.999))
    if segments is None:
        segments = 2 if radius > 0.02 else 1
    inner = half - radius
    parts: list[Geometry] = []
    for letter in faces:
        axis = 'xyz'.index(letter.lower())
        sign = 1.0 if letter.isupper() else -1.0
        across = [a for a in range(3) if a != axis]
        samples = [_axis_samples(half[a], radius, segments if radius > 0 else 0) for a in across]
        if radius <= 0.0:
            samples = [np.array([-half[a], half[a]]) for a in across]
        grid_u, grid_v = np.meshgrid(samples[0], samples[1], indexing='ij')
        flat = np.zeros((grid_u.size, 3))
        flat[:, axis] = sign * half[axis]
        flat[:, across[0]] = grid_u.reshape(-1)
        flat[:, across[1]] = grid_v.reshape(-1)
        clamped = np.clip(flat, -inner, inner)
        delta = flat - clamped
        length = np.linalg.norm(delta, axis=1, keepdims=True)
        normals = np.where(length > 1e-12, delta / np.maximum(length, 1e-12), 0.0)
        face_normal = np.zeros(3)
        face_normal[axis] = sign
        if radius <= 0.0:
            normals = np.tile(face_normal, (len(flat), 1))
            positions = flat
        else:
            positions = clamped + normals * radius
        rows, columns = len(samples[0]), len(samples[1])
        index = np.arange(rows * columns).reshape(rows, columns)
        quads = np.stack([index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]], axis=-1).reshape(-1, 4)
        triangles = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]).reshape(-1)
        # texture coordinates from the unrounded face: u across the first free axis, v down y or along the other
        uv = _face_uv(flat, axis, sign)
        triangles = _oriented(positions, normals, triangles)
        parts.append(Geometry(positions.astype('f'), normals.astype('f'), (uv / float(repeat)).astype('f'),
                              tangents_from_uv(positions, normals, uv / float(repeat), triangles), triangles))
    return merge(parts)


def _face_uv(flat: np.ndarray, axis: int, sign: float) -> np.ndarray:
    if axis == 0:
        return np.stack([flat[:, 2] * sign, -flat[:, 1]], axis=1)
    if axis == 1:
        return np.stack([flat[:, 0], flat[:, 2] * sign], axis=1)
    return np.stack([flat[:, 0] * sign, -flat[:, 1]], axis=1)


def quad(width: float, height: float, uv_rect: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)) -> Geometry:
    """A rectangle centred on the origin in the xy plane, facing -z, wearing a picture over its whole face with its top edge up.

    ``uv_rect`` is the part of the picture shown, (u0, v0, u1, v1) with v down as in an image.  The picture reads left to right for
    a viewer at -z looking toward +z.
    """
    hw, hh = width / 2.0, height / 2.0
    positions = np.array([[hw, -hh, 0.0], [-hw, -hh, 0.0], [-hw, hh, 0.0], [hw, hh, 0.0]])
    u0, v0, u1, v1 = uv_rect
    uv = np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v0]])
    normals = np.tile(np.array([0.0, 0.0, -1.0]), (4, 1))
    indices = np.array([0, 2, 1, 0, 3, 2], np.uint32)
    return sheet(positions, indices, normals=normals, texcoords=uv)


def sphere(radius: Sequence[float] | float, sides: int = 16, repeat: float = 1.0,
           rings: Optional[int] = None) -> Geometry:
    """An ellipsoid of the given radii about the origin; ``sides`` facets round the equator."""
    radii = np.broadcast_to(np.asarray(radius, 'd'), (3,))
    rings = rings or max(3, sides // 2)
    lat = np.linspace(-math.pi / 2, math.pi / 2, rings + 1)
    lon = np.linspace(0.0, 2 * math.pi, sides + 1)
    la, lo = np.meshgrid(lat, lon, indexing='ij')
    unit = np.stack([np.cos(la) * np.cos(lo), np.sin(la), np.cos(la) * np.sin(lo)], axis=-1).reshape(-1, 3)
    positions = unit * radii
    normals = unit / radii
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    uv = np.stack([lo.reshape(-1) / (2 * math.pi) * 2 * math.pi * radii.max(), -(la.reshape(-1) * radii.max())], axis=1) / repeat
    index = np.arange((rings + 1) * (sides + 1)).reshape(rings + 1, sides + 1)
    quads = np.stack([index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]], axis=-1).reshape(-1, 4)
    triangles = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]).reshape(-1)
    keep = _non_degenerate(positions, triangles)
    return sheet(positions, keep, normals=normals, texcoords=uv)


def _non_degenerate(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    tri = np.asarray(triangles).reshape(-1, 3)
    corners = positions[tri]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    return np.ascontiguousarray(tri[area > 1e-12].reshape(-1), np.uint32)


def revolve(profile: Sequence[tuple[float, float]], sides: int = 24, repeat: float = 1.0, arc: float = 2 * math.pi,
            sharp: Sequence[int] = (), u_repeats: Optional[int] = None, closed_ends: bool = False) -> Geometry:
    """A surface of revolution about the y axis from a profile of (radius, height) points.

    The profile runs so that the outside is on its right as it climbs: up the outside of a column, then in over the
    top.  Normals are smoothed along it except at the indices in ``sharp``, where the surface creases.  u goes round
    the axis in whole repeats (``u_repeats``, or as many as the largest radius holds), v along the profile.
    """
    points = np.asarray(profile, 'd')
    count = len(points)
    segment = points[1:] - points[:-1]
    seg_length = np.linalg.norm(segment, axis=1)
    seg_normal = np.stack([segment[:, 1], -segment[:, 0]], axis=1) / np.maximum(seg_length, 1e-12)[:, None]
    # one vertex ring per (point, side of a crease)
    rings: list[tuple[int, np.ndarray, float]] = []
    arc_length = np.concatenate([[0.0], np.cumsum(seg_length)])
    for i in range(count):
        before = seg_normal[i - 1] if i > 0 else None
        after = seg_normal[i] if i < count - 1 else None
        if i in sharp and before is not None and after is not None:
            rings.append((i, before, arc_length[i]))
            rings.append((i, after, arc_length[i]))
        else:
            parts = [n for n in (before, after) if n is not None]
            normal = np.mean(parts, axis=0)
            normal /= max(np.linalg.norm(normal), 1e-12)
            rings.append((i, normal, arc_length[i]))
    around = max(3, int(sides))
    theta = np.linspace(0.0, arc, around + 1)
    repeats = u_repeats or max(1, int(round(2 * math.pi * points[:, 0].max() / repeat)))
    positions, normals, uvs = [], [], []
    for i, normal2, distance in rings:
        radius, height = points[i]
        for t in theta:
            c, s = math.cos(t), math.sin(t)
            positions.append((radius * c, height, radius * s))
            normals.append((normal2[0] * c, normal2[1], normal2[0] * s))
            uvs.append((t / arc * repeats * repeat, -distance))
    columns = around + 1
    triangles: list[int] = []
    ring_of = [r[0] for r in rings]
    for row in range(len(rings) - 1):
        if ring_of[row] == ring_of[row + 1]:
            continue          # the two sides of a crease are not joined
        a, b = row * columns, (row + 1) * columns
        for j in range(around):
            triangles.extend((a + j, b + j, b + j + 1, a + j, b + j + 1, a + j + 1))
    pts = np.asarray(positions)
    tri = _non_degenerate(pts, np.asarray(triangles, np.uint32))
    uv = np.asarray(uvs) / float(repeat)
    return sheet(pts, tri, normals=np.asarray(normals), texcoords=uv)


def loft(rings: np.ndarray, closed: bool = True, repeat: float = 1.0, outward: bool = True,
         sharp_every: int = 0, caps: str = '') -> Geometry:
    """A skin over ``rings``, ``(stations, points, 3)``: each ring's points joined to the next ring's.

    ``closed`` joins the last point of a ring to its first.  Normals are the average of the faces about a vertex;
    ``sharp_every`` splits the ring into runs of that many points, each smooth by itself, for a section with
    creases (a ``0`` keeps one smooth ring).  ``caps`` is ``'f'``, ``'b'`` or both, closing the first or last
    station with a fan.  The winding is turned so the normals point away from the middle of the shape, or toward it
    where ``outward`` is false.  Texture coordinates are metres along the ring and between stations.
    """
    rings = np.asarray(rings, 'd')
    stations, count, _ = rings.shape
    if sharp_every:
        runs = [(start, min(start + sharp_every, count - 1 + (1 if closed else 0)))
                for start in range(0, count - (0 if closed else 1), sharp_every)]
    else:
        runs = [(0, count - 1 + (1 if closed else 0))]
    parts = []
    for first, last in runs:
        columns = [index % count for index in range(first, last + 1)]
        section = rings[:, columns, :]
        parts.append(_skin(section, repeat, outward, wrap=closed and not sharp_every))
    skin = merge(parts)
    pieces = [skin]
    for end, flag in ((0, 'f'), (stations - 1, 'b')):
        if flag in caps:
            pieces.append(_cap(rings[end], repeat, toward=-1 if end == 0 else 1, along=rings[1] - rings[0] if end == 0 else rings[-1] - rings[-2]))
    return merge(pieces)


class Grid:
    """A skin over rings that can be cut into pieces by the quad: the vertices and normals of the whole surface, and :meth:`select` the faces of any part of it.

    ``rings`` is ``(stations, points, 3)``; the points of a ring join the next ring's, and where ``closed`` the last joins the first.
    Normals are smooth over the whole grid, so pieces cut from it (a window, a door panel) meet the rest without a crease.  Texture
    coordinates are planar over each vertex's dominant axis, in metres over ``repeat``.
    """

    def __init__(self, rings: np.ndarray, closed: bool = False, repeat: float = 1.0, outward: bool = True) -> None:
        self.rings = np.asarray(rings, 'd')
        self.closed = closed
        stations, count, _ = self.rings.shape
        self.stations, self.count = stations, count
        flat = self.rings.reshape(-1, 3)
        normals = _grid_normals(self.rings, closed)
        centre = flat.mean(axis=0)
        if (np.sum(normals * (flat - centre), axis=1).mean() < 0) == outward:
            normals = -normals
        self.normals = normals
        self.positions = flat
        self.texcoords = planar(flat, normals, repeat)
        self.columns = count if closed else count - 1

    def selected(self, mask: np.ndarray) -> np.ndarray:
        """Indices of the triangles of the quads where ``mask`` ``(stations - 1, columns)`` is true."""
        index = np.arange(self.stations * self.count).reshape(self.stations, self.count)
        right = np.roll(index, -1, axis=1) if self.closed else index[:, 1:]
        a, b = index[:-1, :self.columns], index[1:, :self.columns]
        c = right[1:, :] if self.closed else right[1:]
        d = right[:-1, :] if self.closed else right[:-1]
        quads = np.stack([a, b, c, d], axis=-1)[mask[:, :self.columns]]
        return np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]).reshape(-1).astype(np.uint32)

    def select(self, mask: np.ndarray, offset: float = 0.0) -> Geometry:
        """The part of the surface under ``mask``, moved ``offset`` metres along its normals (negative sinks it)."""
        triangles = self.selected(mask)
        if len(triangles) == 0:
            return merge([])
        used, inverse = np.unique(triangles, return_inverse=True)
        positions = self.positions[used] + self.normals[used] * offset
        normals = self.normals[used]
        uv = self.texcoords[used]
        indices = _oriented(positions, normals, inverse.astype(np.uint32))
        return Geometry(positions.astype('f'), normals.astype('f'), uv.astype('f'), tangents_from_uv(positions, normals, uv, indices), indices)

    def edge_between(self, mask: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
        """The edges of the grid where the quads under ``mask`` meet quads that are not: ``(start, end)`` point pairs."""
        padded = np.zeros((self.stations + 1, self.columns + 2), bool)
        padded[1:-1, 1:-1] = mask[:, :self.columns]
        if self.closed:
            padded[1:-1, 0], padded[1:-1, -1] = mask[:, self.columns - 1], mask[:, 0]
        found = []
        for s in range(self.stations - 1):
            for j in range(self.columns):
                inside = padded[s + 1, j + 1]
                for ds, dj in ((-1, 0), (0, -1), (1, 0), (0, 1)):
                    other = padded[s + 1 + ds, j + 1 + dj]
                    if inside and not other:
                        s0, s1, j0, j1 = s, s + 1, j, (j + 1) % self.count
                        if ds == -1:
                            a, b = (s0, j0), (s0, j1)
                        elif ds == 1:
                            a, b = (s1, j0), (s1, j1)
                        elif dj == -1:
                            a, b = (s0, j0), (s1, j0)
                        else:
                            a, b = (s0, j1), (s1, j1)
                        found.append((self.rings[a], self.rings[b]))
        return found


def _skin(section: np.ndarray, repeat: float, outward: bool, wrap: bool) -> Geometry:
    stations, columns, _ = section.shape
    flat = section.reshape(-1, 3)
    index = np.arange(stations * columns).reshape(stations, columns)
    quads = np.stack([index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]], axis=-1).reshape(-1, 4)
    triangles = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]).reshape(-1)
    normals = _grid_normals(section, wrap)
    centre = flat.mean(axis=0)
    toward = np.sum(normals * (flat - centre), axis=1).mean()
    if (toward < 0) == outward:
        normals = -normals
    along = np.linalg.norm(np.diff(section, axis=1), axis=2)
    u = np.concatenate([np.zeros((stations, 1)), np.cumsum(along, axis=1)], axis=1) if columns > 1 else np.zeros((stations, 1))
    down = np.linalg.norm(np.diff(section, axis=0), axis=2)
    v = np.concatenate([np.zeros((1, columns)), np.cumsum(down, axis=0)], axis=0)
    uv = np.stack([u, -v], axis=-1).reshape(-1, 2) / float(repeat)
    keep = _non_degenerate(flat, triangles)
    return sheet(flat, keep, normals=normals, texcoords=uv)


def _grid_normals(section: np.ndarray, wrap: bool) -> np.ndarray:
    # the stations are not evenly spaced, so the slope between them is taken over the distance between them
    centre = section.mean(axis=1)
    distance = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(centre, axis=0), axis=1))])
    if len(distance) > 1 and np.all(np.diff(distance) > 1e-9):
        along_station = np.gradient(section, distance, axis=0)
    else:
        along_station = np.gradient(section, axis=0)
    if wrap:
        along_ring = (np.roll(section, -1, axis=1) - np.roll(section, 1, axis=1)) * 0.5
    else:
        along_ring = np.gradient(section, axis=1)
    normals = np.cross(along_ring, along_station)
    length = np.linalg.norm(normals, axis=-1, keepdims=True)
    bad = length[..., 0] < 1e-12
    normals = normals / np.maximum(length, 1e-12)
    if bad.any():
        normals[bad] = np.array([0.0, 1.0, 0.0])
    return np.asarray(normals.reshape(-1, 3))


def _cap(ring: np.ndarray, repeat: float, toward: float, along: np.ndarray) -> Geometry:
    centre = ring.mean(axis=0)
    direction = along.mean(axis=0)
    direction = direction / max(np.linalg.norm(direction), 1e-12) * toward
    count = len(ring)
    positions = np.vstack([centre, ring])
    triangles = np.array([[0, 1 + i, 1 + (i + 1) % count] for i in range(count)], np.uint32).reshape(-1)
    normals = np.tile(direction, (len(positions), 1))
    return sheet(positions, triangles, repeat, normals=normals)


def fan(ring: np.ndarray, direction: Sequence[float], repeat: float = 1.0) -> Geometry:
    """A flat fan of triangles closing a ring of points, its normals along ``direction``."""
    points = np.asarray(ring, 'd')
    count = len(points)
    positions = np.vstack([points.mean(axis=0), points])
    triangles = np.array([[0, 1 + i, 1 + (i + 1) % count] for i in range(count)], np.uint32).reshape(-1)
    normals = np.tile(np.asarray(direction, 'd'), (len(positions), 1))
    return sheet(positions, triangles, repeat, normals=normals)


def ring_xy(points: Sequence[tuple[float, float]], z: float = 0.0) -> np.ndarray:
    """A ring in the plane z = ``z`` from (x, y) points, ``(N, 3)``."""
    xy = np.asarray(points, 'd')
    return np.column_stack([xy, np.full(len(xy), z)])


def ring_xz(points: Sequence[tuple[float, float]], y: float = 0.0) -> np.ndarray:
    """A ring in the plane y = ``y`` from (x, z) points, ``(N, 3)``."""
    xz = np.asarray(points, 'd')
    return np.column_stack([xz[:, 0], np.full(len(xz), y), xz[:, 1]])


def cylinder(radius: float, height: float, sides: int = 16, top_radius: Optional[float] = None, repeat: float = 1.0,
             caps: bool = True, y0: float = 0.0, bevel: float = 0.0) -> Geometry:
    """A cylinder, or a cone frustum where ``top_radius`` differs, standing on y = ``y0``, capped unless ``caps`` is false.

    ``bevel`` rounds both rims with a chamfer of that size.
    """
    top = radius if top_radius is None else top_radius
    profile: list[tuple[float, float]] = []
    if caps:
        profile.append((0.0, y0))
    if bevel > 0.0 and caps:
        profile += [(radius - bevel, y0), (radius, y0 + bevel), (top, y0 + height - bevel), (max(top - bevel, 0.0), y0 + height)]
    else:
        profile += [(radius, y0), (top, y0 + height)]
    if caps:
        profile.append((0.0, y0 + height))
    sharp = list(range(1, len(profile) - 1)) if caps else []
    return revolve(profile, sides, repeat, sharp=sharp)


def bar(start: Point, end: Point, radius: float, sides: int = 8, repeat: float = 1.0,
        end_radius: Optional[float] = None, caps: bool = True) -> Geometry:
    """A round bar from ``start`` to ``end``, tapering to ``end_radius`` where one is given."""
    a, b = np.asarray(start, 'd'), np.asarray(end, 'd')
    length = float(np.linalg.norm(b - a))
    along = (b - a) / max(length, 1e-12)
    rotation = _align_y(along)
    geometry = cylinder(radius, length, sides, end_radius, repeat, caps)
    return transformed(geometry, _rigid(rotation, a))


def _align_y(direction: np.ndarray) -> np.ndarray:
    """The rotation matrix taking +y to ``direction``."""
    y = np.array([0.0, 1.0, 0.0])
    cross = np.cross(y, direction)
    dot = float(np.dot(y, direction))
    if np.linalg.norm(cross) < 1e-9:
        return np.eye(3) if dot > 0 else np.diag([1.0, -1.0, 1.0])
    return rotation_matrix(tuple(float(v) for v in cross), math.acos(max(-1.0, min(1.0, dot))))


def _rigid(rotation: np.ndarray, translation: np.ndarray) -> np.ndarray:
    matrix = np.eye(4)
    matrix[:3, :3] = rotation
    matrix[:3, 3] = translation
    return matrix


def beam(start: Point, end: Point, width: float, depth: float, radius: float = 0.0,
         repeat: float = 1.0, up: Point = (0.0, 1.0, 0.0)) -> Geometry:
    """A rectangular bar from ``start`` to ``end``, ``width`` across and ``depth`` through, whose width runs across ``up``."""
    a, b = np.asarray(start, 'd'), np.asarray(end, 'd')
    length = float(np.linalg.norm(b - a))
    along = (b - a) / max(length, 1e-12)
    side = np.cross(np.asarray(up, 'd'), along)
    if np.linalg.norm(side) < 1e-9:
        side = np.cross((1.0, 0.0, 0.0), along)
    side /= np.linalg.norm(side)
    third = np.cross(along, side)
    rotation = np.stack([side, third, along], axis=1)
    geometry = box((width, depth, length), radius, repeat)
    return transformed(geometry, _rigid(rotation, (a + b) / 2.0))


def bezier(points: Points, count: int = 16) -> np.ndarray:
    """``count`` points along the Bezier curve of any order through the control ``points``."""
    control = np.asarray(points, 'd')
    t = np.linspace(0.0, 1.0, count)[:, None]
    layers = [control[i][None, :] * np.ones((count, 1)) for i in range(len(control))]
    while len(layers) > 1:
        layers = [layers[i] * (1 - t) + layers[i + 1] * t for i in range(len(layers) - 1)]
    return np.asarray(layers[0])


def catenary(start: Point, end: Point, sag: float, count: int = 20) -> np.ndarray:
    """``count`` points of a hanging wire from ``start`` to ``end`` that droops ``sag`` metres below the chord at its middle (a parabola, the same to a fraction of a percent for the sags a span has)."""
    a, b = np.asarray(start, 'd'), np.asarray(end, 'd')
    t = np.linspace(0.0, 1.0, count)[:, None]
    return np.asarray(a + (b - a) * t - np.array([0.0, 1.0, 0.0]) * 4.0 * sag * t * (1.0 - t))


def from_mesh(mesh: Any, repeat: float = 1.0) -> Geometry:
    """:class:`Geometry` from an ``opengl_extrusions`` mesh, its texture coordinates in metres over ``repeat``."""
    primitive = mesh.primitives[0]
    positions = primitive.positions.astype('d')
    normals = primitive.normals.astype('d') if primitive.normals is not None else _smooth_normals(positions, primitive.indices)
    if primitive.texcoords is not None:
        uv = primitive.texcoords.astype('d') / float(repeat)
        uv[:, 1] = -uv[:, 1]
    else:
        uv = planar(positions, normals, repeat)
    indices = np.ascontiguousarray(primitive.indices, np.uint32)
    return Geometry(positions.astype('f'), normals.astype('f'), uv.astype('f'),
                    tangents_from_uv(positions, normals, uv, indices), indices)


def tube(path: Points, radius: Sequence[float] | float | np.ndarray, sides: int = 8, repeat: float = 1.0,
         caps: bool = True, join: str = 'angle') -> Geometry:
    """A tube along a path of 3D points, swept with :func:`opengl_extrusions.extrude`.

    ``radius`` is one number or one for each path point, which tapers the tube.  The texture runs along the tube in
    metres over ``repeat``.
    """
    from opengl_extrusions import circle, extrude  # noqa: PLC0415 only the assets that sweep need it
    points = np.asarray(path, 'd')
    scale: Any = np.asarray(radius, 'd')
    if scale.ndim == 0:
        scale = float(scale)
    mesh = extrude(circle(radius=1.0, sides=sides), points, scale=scale, frames='rmf', caps=caps, join=join,
                   texture='arc_length')
    return from_mesh(mesh, repeat)


def extruded(outline: Sequence[tuple[float, float]], depth: float, repeat: float = 1.0, holes: Sequence[Any] = (),
             centred: bool = True) -> Geometry:
    """A flat outline (counter-clockwise (x, y) points, holes clockwise) pushed ``depth`` metres along z, capped, its front at +z/2.

    The outline is tessellated by :mod:`opengl_extrusions`, so it may be concave.
    """
    from opengl_extrusions import extrude  # noqa: PLC0415 only the assets that extrude need it
    contour: Any = [np.asarray(outline, 'd')] + [np.asarray(h, 'd') for h in holes] if holes else np.asarray(outline, 'd')
    z0, z1 = (-depth / 2.0, depth / 2.0) if centred else (0.0, depth)
    mesh = extrude(contour, [(0.0, 0.0, z0), (0.0, 0.0, z1)], caps=True, normals='facet', texture='arc_length')
    geometry = from_mesh(mesh, repeat)
    return geometry


def card_strip(points: np.ndarray, widths: np.ndarray, normal_hint: Sequence[float] = (0.0, 0.0, 1.0),
               across: int = 1, curve: float = 0.0, uv_rect: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)) -> Geometry:
    """A ribbon along a path of points, ``widths`` wide at each, for a leaf or blade; texture coordinates 0 to 1 over its width and length.

    ``across`` is the divisions of the width; ``curve`` bows the ribbon's edges down by that many metres per metre of
    half width for a leaf that folds along its midrib.  The ribbon faces ``normal_hint`` as nearly as its path allows.
    """
    pts = np.asarray(points, 'd')
    hint = np.asarray(normal_hint, 'd')
    tangent = np.gradient(pts, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-12)
    side = np.cross(tangent, hint)
    length = np.linalg.norm(side, axis=1, keepdims=True)
    side = np.where(length < 1e-6, np.cross(tangent, np.array([1.0, 0.0, 0.0])), side)
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-12)
    face = np.cross(side, tangent)
    face /= np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-12)
    steps = len(pts)
    ts = np.linspace(-1.0, 1.0, across * 2 + 1)
    rows = []
    for i in range(steps):
        row = []
        for t in ts:
            offset = side[i] * widths[i] * 0.5 * t - face[i] * curve * widths[i] * 0.5 * abs(t)
            row.append(pts[i] + offset)
        rows.append(row)
    grid = np.asarray(rows)
    positions = grid.reshape(-1, 3)
    v = np.linspace(0.0, 1.0, steps)
    u = (ts + 1.0) / 2.0
    uu, vv = np.meshgrid(u, v)
    u0, v0, u1, v1 = uv_rect
    texcoords = np.stack([u0 + uu * (u1 - u0), v1 - vv * (v1 - v0)], axis=-1).reshape(-1, 2)
    normals = np.cross(np.gradient(grid, axis=1), np.gradient(grid, axis=0)).reshape(-1, 3)
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    flip = np.sum(normals * np.repeat(face, len(ts), axis=0), axis=1).mean() < 0
    if flip:
        normals = -normals
    index = np.arange(steps * len(ts)).reshape(steps, len(ts))
    quads = np.stack([index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]], axis=-1).reshape(-1, 4)
    triangles = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]).reshape(-1)
    triangles = _oriented(positions, normals, triangles)
    return Geometry(positions.astype('f'), normals.astype('f'), texcoords.astype('f'),
                    tangents_from_uv(positions, normals, texcoords, triangles), triangles)


# --- assembly --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class LightSpec:
    """A light a template makes anew for each instance: ``kind`` is a basenodes class name, ``fields`` its fields."""

    kind: str
    fields: dict[str, Any]
    #: A name the scene can find the light by (``'headlamp.left'``).
    name: str = ''


class Asset(basenodes.Transform):
    """A group the showcase scene places, origin on the ground at the middle of the footprint, front toward -Z.

    ``lights`` are the light nodes it carries, ``named`` every named sub-assembly (``car.wheels`` are the
    four wheel transforms of a car), ``bounds`` the corners of its box in its own space, ``triangles`` its
    triangle count and ``material_names`` the registry names of the materials it is drawn with, for marking
    some of them wettable or not.  ``model`` is the ``CharacterModel`` of an asset that is a skinned figure, else None;
    ``activity`` is what that figure is doing (``'stand'``, ``'walk'``, ``'sit'``, ``'cycle'`` ...), which a scene's
    :class:`~OpenGLContext.bin.showcase.cast.Cast` animates it by, and ``figure`` the name of its roster entry.
    """

    lights: list[Any]
    named: dict[str, Any]
    bounds: tuple[np.ndarray, np.ndarray]
    triangles: int
    material_names: frozenset[str]
    wheels: list[Any]
    model: Any
    activity: str
    figure: str

    def __init__(self, **fields: Any) -> None:
        super().__init__(**fields)
        self.lights = []
        self.named = {}
        self.wheels = []
        self.model = None
        self.activity = ''
        self.figure = ''
        self.bounds = (np.zeros(3), np.zeros(3))
        self.triangles = 0
        self.material_names = frozenset()

    @property
    def size(self) -> np.ndarray:
        """The extent of the asset's box along x, y and z."""
        return np.asarray(self.bounds[1] - self.bounds[0])


@dataclass
class _Part:
    name: str
    translation: tuple[float, float, float]
    rotation: tuple[float, float, float, float]
    meshes: list[tuple[str, PBRMesh]]
    children: list['_Part']
    lights: list[LightSpec]


class Template:
    """The meshes of one kind of asset, made once; :meth:`instance` makes the nodes."""

    def __init__(self, root: _Part, bounds: tuple[np.ndarray, np.ndarray], triangles: int,
                 materials: frozenset[str], wheel_names: Sequence[str] = ()) -> None:
        self._root = root
        self.bounds = bounds
        self.triangles = triangles
        self.materials = materials
        self.wheel_names = tuple(wheel_names)

    def instance(self, translation: Point = (0.0, 0.0, 0.0),
                 rotation: Point = (0.0, 1.0, 0.0, 0.0), light_scale: float = 1.0,
                 **light_changes: Any) -> Asset:
        """A new asset sharing this template's meshes.  Lights are new nodes; ``light_scale`` multiplies each one's intensity."""
        from OpenGLContext.bin.showcase.assets import materials  # noqa: PLC0415 materials import this module
        asset = Asset(translation=tuple(translation), rotation=tuple(rotation))
        asset.bounds = self.bounds
        asset.triangles = self.triangles
        asset.material_names = self.materials
        self._fill(asset, self._root, asset, materials, light_scale)
        asset.wheels = [asset.named[name] for name in self.wheel_names if name in asset.named]
        return asset

    def _fill(self, asset: Asset, part: _Part, holder: Any, materials: Any, light_scale: float) -> None:
        for material_name, mesh in part.meshes:
            holder.children.append(basenodes.Shape(geometry=mesh, appearance=materials.appearance(material_name)))
        for spec in part.lights:
            fields = dict(spec.fields)
            fields['intensity'] = float(fields.get('intensity', 1.0)) * light_scale
            light = getattr(basenodes, spec.kind)(**fields)
            holder.children.append(light)
            asset.lights.append(light)
            if spec.name:
                asset.named[spec.name] = light
        for child in part.children:
            moved = basenodes.Transform(translation=child.translation, rotation=child.rotation)
            holder.children.append(moved)
            asset.named[child.name] = moved
            self._fill(asset, child, moved, materials, light_scale)


class Builder:
    """Collects geometry by material into a part, and sub-parts that can be moved; :meth:`template` finishes it."""

    def __init__(self, name: str = 'asset', translation: Point = (0.0, 0.0, 0.0),
                 rotation: Point = (0.0, 1.0, 0.0, 0.0), parent: Optional['Builder'] = None) -> None:
        self.name = name
        self.translation = tuple(float(v) for v in translation)
        self.rotation = tuple(float(v) for v in rotation)
        self.parent = parent
        self._geometry: dict[str, list[Geometry]] = {}
        self._children: list[Builder] = []
        self._lights: list[LightSpec] = []
        self.wheel_names: list[str] = []

    def add(self, material: str, *geometry: Geometry | Iterable[Geometry] | None,
            matrix: Optional[np.ndarray] = None) -> Builder:
        """Add geometry wearing the registry material ``material``, moved by ``matrix`` where one is given."""
        merged = combine(*geometry)
        if len(merged.indices) == 0:
            return self
        if matrix is not None:
            merged = transformed(merged, matrix)
        self._geometry.setdefault(material, []).append(merged)
        return self

    def child(self, name: str, translation: Point = (0.0, 0.0, 0.0),
              rotation: Point = (0.0, 1.0, 0.0, 0.0)) -> Builder:
        """A part with its own transform, whose geometry is in its own space; the way to a wheel that turns."""
        part = Builder(name, translation, rotation, parent=self)
        self._children.append(part)
        return part

    def light(self, kind: str, name: str = '', **fields: Any) -> Builder:
        """Add a light of ``kind`` (``'SpotLight'``, ``'PointLight'``) with ``fields``, in this part's space."""
        self._lights.append(LightSpec(kind, fields, name))
        return self

    def template(self) -> Template:
        """The finished template: one static mesh for each material of each part."""
        lows: list[np.ndarray] = []
        highs: list[np.ndarray] = []
        names: set[str] = set()
        count = [0]

        def finish(builder: Builder, matrix: np.ndarray) -> _Part:
            meshes = []
            for material, pieces in builder._geometry.items():
                geometry = merge(pieces)
                mesh = _mesh(geometry, material)
                meshes.append((material, mesh))
                names.add(material)
                count[0] += len(geometry.indices) // 3
                corners = geometry.positions.astype('d') @ matrix[:3, :3].T + matrix[:3, 3]
                lows.append(corners.min(axis=0))
                highs.append(corners.max(axis=0))
            children = [finish(c, matrix @ trs(c.translation, c.rotation)) for c in builder._children]
            return _Part(builder.name, (builder.translation[0], builder.translation[1], builder.translation[2]),
                         (builder.rotation[0], builder.rotation[1], builder.rotation[2], builder.rotation[3]), meshes, children, list(builder._lights))

        root = finish(self, np.eye(4))
        low = np.min(lows, axis=0) if lows else np.zeros(3)
        high = np.max(highs, axis=0) if highs else np.zeros(3)
        return Template(root, (low, high), count[0], frozenset(names), self.wheel_names)


def _mesh(geometry: Geometry, material: str) -> PBRMesh:
    from OpenGLContext.bin.showcase.assets import materials  # noqa: PLC0415 materials import this module
    mesh = PBRMesh(positions=geometry.positions, normals=geometry.normals, texcoords=geometry.texcoords,
                   tangents=geometry.tangents, indices=geometry.indices, solid=materials.is_solid(material), unique=True)
    # An opaque mesh is kept in the Vulkan pass's static store (docs/vulkan.rst#vulkan-static-store); instances share the one node, so it is
    # `unique` and the pass does not hash its arrays to find the copies.
    mesh.static = not materials.is_blended(material)
    return mesh


_TEMPLATES: dict[Any, Template] = {}


def cached(key: Any, make: Callable[[], Builder]) -> Template:
    """The template under ``key``, made by ``make()`` the first time and kept, so every instance of a kind shares its meshes."""
    template = _TEMPLATES.get(key)
    if template is None:
        template = _TEMPLATES[key] = make().template()
    return template
