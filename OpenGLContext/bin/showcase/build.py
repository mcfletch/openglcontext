"""Geometry and placement the showcase's builders share: tubes, swept profiles, tori, and a Kit that merges pieces into few shapes.

Every shape the scene makes is a static ``PBRMesh``, which the Vulkan pass keeps in its pooled store and draws with a handful of
calls however many there are.  A :class:`Kit` gathers the pieces of one building or one sign by material, in world space, and
makes one shape of each material.  No GL.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['Kit', 'bar', 'profile_grid', 'dome', 'pyramid', 'screen', 'disc', 'grid_surface', 'profile_strip', 'ring', 'static_shape', 'torus_tread', 'tube', 'turned', 'placed_at']

Vec = Sequence[float] | np.ndarray
#: The emissive colour, in linear radiance, from which a shape is a light.
EMISSIVE_LIGHT = 3.0


def _t(point: Vec) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in point)
    return (x, y, z)


def static_shape(geometry: Geometry, material: Any, *, cast_shadow: bool = True, name: str | None = None, alpha: str = 'OPAQUE', cutoff: float = 0.5,
                 solid: bool = True, colors: np.ndarray | None = None) -> Any:
    """A ``Shape`` of ``geometry`` in ``material`` that the pass pools: a static, unique mesh (nothing else repeats it, so the pass keys it by
    node and does not hash its arrays), at the origin of its parent.

    ``alpha`` is the appearance's alpha mode; ``'MASK'`` cuts the shape out where the material's base colour is under ``cutoff`` in alpha.
    A ``solid`` false mesh is drawn from both sides, as a card is.  ``colors`` are a colour for each vertex (RGB or RGBA, linear), which multiplies the material's base colour."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    look = basenodes.Appearance(material=material)
    if alpha != 'OPAQUE':
        look.alphaMode = alpha
        if alpha == 'MASK':
            look.alphaCutoff = cutoff
    mesh = PBRMesh(positions=geometry.positions, normals=geometry.normals, texcoords=geometry.texcoords, tangents=geometry.tangents,
                   indices=geometry.indices, appearance=look, unique=True, solid=solid, colors=colors)
    mesh.static = True
    shape = basenodes.Shape(geometry=mesh, appearance=look)
    if not cast_shadow:
        shape.castShadow = False
    if name:
        shape.DEF = name
    return shape


def turned(geometry: Geometry, yaw: float = 0.0, at: Vec = (0.0, 0.0, 0.0), roll: float = 0.0, pitch: float = 0.0) -> Geometry:
    """``geometry`` turned by ``yaw`` about y, then ``pitch`` about x and ``roll`` about z, and moved to ``at``."""
    out = geometry
    if roll:
        out = surfaces.placed(out, (0, 0, 0), (0.0, 0.0, 1.0, roll))
    if pitch:
        out = surfaces.placed(out, (0, 0, 0), (1.0, 0.0, 0.0, pitch))
    if yaw:
        out = surfaces.placed(out, (0, 0, 0), (0.0, 1.0, 0.0, yaw))
    return surfaces.moved(out, _t(at))


def placed_at(geometry: Geometry, at: Vec, yaw: float = 0.0) -> Geometry:
    """``geometry`` turned about y and moved to ``at``, as :func:`~OpenGLContext.scenegraph.surfaces.placed` would."""
    return surfaces.placed(geometry, _t(at), (0.0, 1.0, 0.0, yaw))


def tube(a: Vec, b: Vec, radius: float, sides: int = 8, repeat: float = 1.0) -> Geometry:
    """An open tube from point ``a`` to point ``b``."""
    start, end = np.asarray(a, 'f8'), np.asarray(b, 'f8')
    direction = end - start
    length = float(np.linalg.norm(direction))
    if length < 1e-9:
        raise ValueError('a tube needs two different points')
    unit = direction / length
    axis = np.cross([0.0, 1.0, 0.0], unit)
    sine = float(np.linalg.norm(axis))
    angle = math.atan2(sine, float(unit[1]))
    if sine < 1e-9:
        axis = np.array([1.0, 0.0, 0.0])
    pipe = surfaces.cylinder(radius, length, sides, repeat=repeat)
    return surfaces.placed(pipe, (start + end) / 2.0, (*[float(v) for v in axis], angle))


def bar(a: Vec, b: Vec, width: float, depth: float | None = None, repeat: float = 1.0) -> Geometry:
    """A rectangular bar from ``a`` to ``b`` of ``width`` across and ``depth`` (a square one without): a box along the line.

    The bar's flat faces are turned about the line so that its depth faces up where the line is horizontal.
    """
    start, end = np.asarray(a, 'f8'), np.asarray(b, 'f8')
    length = float(np.linalg.norm(end - start))
    box = surfaces.block((width, length, width if depth is None else depth), repeat)
    direction = (end - start) / length
    axis = np.cross([0.0, 1.0, 0.0], direction)
    sine = float(np.linalg.norm(axis))
    angle = math.atan2(sine, float(direction[1]))
    if sine < 1e-9:
        axis = np.array([1.0, 0.0, 0.0])
    return surfaces.placed(box, (start + end) / 2.0, (*[float(v) for v in axis], angle))


def screen(width: float, height: float, at: Vec = (0.0, 0.0, 0.0), yaw: float = 0.0) -> Geometry:
    """A ``width`` by ``height`` rectangle facing +z whose texture runs once across it, row 0 of the picture at the top: a display, a sign face
    or a window onto a picture."""
    hw, hh = width / 2.0, height / 2.0
    flat = Geometry(np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], 'f'), np.tile(np.array([0.0, 0.0, 1.0], 'f'), (4, 1)),
                    np.array([[0, 1], [1, 1], [1, 0], [0, 0]], 'f'), np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (4, 1)),
                    np.array([0, 1, 2, 0, 2, 3], np.uint32))
    return surfaces.placed(flat, _t(at), (0.0, 1.0, 0.0, yaw))


def pyramid(width: float, depth: float, height: float, at: Vec = (0.0, 0.0, 0.0)) -> Geometry:
    """A four-sided roof of a ``width`` by ``depth`` base and ``height``, its base on ``at``, flat-shaded."""
    hw, hd = width / 2.0, depth / 2.0
    corners = [(-hw, 0.0, -hd), (hw, 0.0, -hd), (hw, 0.0, hd), (-hw, 0.0, hd)]
    apex = (0.0, height, 0.0)
    positions: list[Any] = []
    normals: list[Any] = []
    uvs: list[Any] = []
    tangents: list[Any] = []
    indices: list[int] = []
    for i in range(4):
        a, b = np.array(corners[i]), np.array(corners[(i + 1) % 4])
        n = np.cross(np.array(apex) - a, b - a)
        n = n / np.linalg.norm(n)
        if n[1] < 0.0:
            n = -n
        base = len(positions)
        positions += [a, b, apex]
        normals += [n, n, n]
        uvs += [[0, 0], [1, 0], [0.5, 1]]
        d = (b - a) / np.linalg.norm(b - a)
        tangents += [[d[0], d[1], d[2], 1.0]] * 3
        tri = [base, base + 1, base + 2]
        if np.dot(np.cross(b - a, np.array(apex) - a), n) < 0.0:
            tri = tri[::-1]
        indices += tri
    return surfaces.moved(Geometry(np.asarray(positions, 'f'), np.asarray(normals, 'f'), np.asarray(uvs, 'f'), np.asarray(tangents, 'f'),
                                   np.asarray(indices, np.uint32)), _t(at))


def dome(radius: float, sides: int = 14, at: Vec = (0.0, 0.0, 0.0), flatten: float = 0.45) -> Geometry:
    """The upper half of a sphere of ``radius``, squashed to ``flatten`` of its height: an umbrella's canopy, open below."""
    whole = surfaces.sphere(radius, sides)
    keep = whole.positions[:, 1] >= -1e-4
    remap = -np.ones(len(whole.positions), int)
    remap[keep] = np.arange(int(keep.sum()))
    tri = whole.indices.reshape(-1, 3)
    valid = keep[tri].all(axis=1)
    positions = whole.positions[keep].copy()
    positions[:, 1] *= flatten
    return surfaces.moved(Geometry(positions, whole.normals[keep], whole.texcoords[keep], whole.tangents[keep], remap[tri[valid]].ravel().astype(np.uint32)), _t(at))


def disc(radius: float, sides: int = 24, at: Vec = (0, 0, 0), facing: str = 'z', repeat: float = 1.0, flip: bool = False) -> Geometry:
    """A flat disc of ``radius`` at ``at``, facing +z, +y or +x (-z, -y, -x with ``flip``)."""
    angles = np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False)
    rim = np.stack([np.cos(angles) * radius, np.sin(angles) * radius, np.zeros(sides)], axis=-1)
    positions = np.vstack([[0.0, 0.0, 0.0], rim])
    count = len(positions)
    texcoords = np.column_stack([positions[:, 0], -positions[:, 1]]) / repeat
    indices = [v for i in range(sides) for v in (0, 1 + i, 1 + (i + 1) % sides)]
    flat = Geometry(positions.astype('f'), np.tile(np.array([0.0, 0.0, 1.0], 'f'), (count, 1)), texcoords.astype('f'),
                    np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (count, 1)), np.asarray(indices, np.uint32))
    if flip:
        flat = flat._replace(normals=-flat.normals, indices=np.asarray(indices, np.uint32).reshape(-1, 3)[:, ::-1].ravel())
    if facing == 'y':
        flat = surfaces.placed(flat, (0, 0, 0), (1.0, 0.0, 0.0, -math.pi / 2))
    elif facing == 'x':
        flat = surfaces.placed(flat, (0, 0, 0), (0.0, 1.0, 0.0, math.pi / 2))
    return surfaces.moved(flat, _t(at))


def ring(inner: float, outer: float, sides: int = 32, at: Vec = (0, 0, 0), repeat: float = 1.0) -> Geometry:
    """A flat annulus facing +z."""
    angles = np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False)
    c, s = np.cos(angles), np.sin(angles)
    positions = np.vstack([np.column_stack([c * inner, s * inner, np.zeros(sides)]), np.column_stack([c * outer, s * outer, np.zeros(sides)])])
    count = len(positions)
    indices = []
    for i in range(sides):
        j = (i + 1) % sides
        indices += [i, sides + i, sides + j, i, sides + j, j]
    flat = Geometry(positions.astype('f'), np.tile(np.array([0.0, 0.0, 1.0], 'f'), (count, 1)),
                    (np.column_stack([positions[:, 0], -positions[:, 1]]) / repeat).astype('f'),
                    np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (count, 1)), np.asarray(indices, np.uint32))
    return surfaces.moved(flat, _t(at))


def profile_strip(profile: Sequence[tuple[float, float]], x0: float, x1: float, z: float = 0.0, *, repeat: tuple[float, float] = (1.0, 1.0),
                  origin: tuple[float, float] = (0.0, 0.0), closed_up: bool = True) -> Geometry:
    """A cross-section swept along x from ``x0`` to ``x1``: ``profile`` is (depth, height) points, depth along +z from ``z``.

    The surface faces up and out of the section's slope.  Texture coordinates are the metre along the strip and across the
    profile (the length of the line through its points) divided by ``repeat``, from ``origin``; a strip laid down a road is a
    kerb, a gutter and a crowned carriageway with no seam between them.  The profile runs from the lower depth to the greater.
    """
    pts = np.asarray(profile, 'f8')
    segments = len(pts) - 1
    run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    positions: list[list[float]] = []
    normals: list[np.ndarray] = []
    texcoords: list[list[float]] = []
    tangents: list[list[float]] = []
    indices: list[int] = []
    length = x1 - x0
    for i in range(segments):
        d = pts[i + 1] - pts[i]
        n = np.array([0.0, d[0], -d[1]])   # the segment's direction (dz, dy) turned a quarter
        norm = np.linalg.norm(n)
        n = n / norm if norm else np.array([0.0, 1.0, 0.0])
        if n[1] < 0.0:
            n = -n
        base = len(positions)
        for xx, u in ((x0, 0.0), (x1, length)):
            for k in (i, i + 1):
                positions.append([xx, pts[k, 1], z + pts[k, 0]])
                normals.append(n)
                texcoords.append([(u + origin[0]) / repeat[0], (run[k] + origin[1]) / repeat[1]])
                tangents.append([1.0, 0.0, 0.0, 1.0])
        # vertices: 0 = (x0, k=i), 1 = (x0, k=i+1), 2 = (x1, k=i), 3 = (x1, k=i+1)
        quad = [0, 2, 1, 1, 2, 3]
        tri = [base + q for q in quad]
        indices += tri
    pos = np.asarray(positions, 'f')
    idx = np.asarray(indices, np.uint32).reshape(-1, 3)
    # wind each triangle so that its geometric normal faces the stored normal
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    facing = np.cross(b - a, c - a)
    want = np.asarray(normals, 'f')[idx[:, 0]]
    flip = np.sum(facing * want, axis=1) < 0.0
    idx[flip] = idx[flip][:, ::-1]
    return Geometry(pos, np.asarray(normals, 'f'), np.asarray(texcoords, 'f'), np.asarray(tangents, 'f'), idx.ravel())


def profile_grid(profile: Sequence[tuple[float, float]], x0: float, x1: float, z: float = 0.0, *, repeat: float = 1.0, step: float = 1.0, across: float = 0.6,
                 origin: float | None = None) -> Geometry:
    """A cross-section swept along x like :func:`profile_strip`, cut into squares of about ``step`` metres along x and ``across`` metres along the profile, for a surface
    whose vertices carry colours.  Texture coordinates are the metre along x from ``origin`` (``x0`` where none) and along the profile from its first point, divided by ``repeat``."""
    pts = np.asarray(profile, 'f8')
    knots = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        count = max(1, int(round(float(np.linalg.norm(b - a)) / across)))
        knots += [a + (b - a) * (k / count) for k in range(1, count + 1)]
    line = np.asarray(knots)
    run = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    xs = np.linspace(x0, x1, max(2, int(round((x1 - x0) / step)) + 1))
    gx, gr = np.meshgrid(xs, np.arange(len(line)), indexing='ij')
    gz = z + line[gr, 0]
    gy = line[gr, 1]
    slope = np.gradient(line, axis=0)
    normal = np.stack([np.zeros(len(line)), slope[:, 0], -slope[:, 1]], axis=1)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    normal[normal[:, 1] < 0.0] *= -1.0
    normals = np.broadcast_to(normal[None, :, :], gx.shape + (3,))
    positions = np.stack([gx, gy, gz], axis=-1).reshape(-1, 3)
    texcoords = np.stack([(gx - (x0 if origin is None else origin)) / repeat, run[gr] / repeat], axis=-1).reshape(-1, 2)
    columns = len(line)
    indices = []
    for i in range(len(xs) - 1):
        for j in range(columns - 1):
            a = i * columns + j
            b = (i + 1) * columns + j
            indices += [a, a + 1, b, b, a + 1, b + 1]
    tri = np.asarray(indices, np.uint32).reshape(-1, 3)
    p = positions.astype('f')
    wound = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    flip = wound[:, 1] < 0.0
    tri[flip] = tri[flip][:, ::-1]
    return Geometry(p, normals.reshape(-1, 3).astype('f'), texcoords.astype('f'), np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (len(p), 1)), tri.reshape(-1))


def grid_surface(x0: float, x1: float, z0: float, z1: float, height: Callable[[float, float], float], *, step: float = 0.5, repeat: tuple[float, float] = (1.0, 1.0),
                 mirror_u: bool = False) -> Geometry:
    """A surface over the rectangle ``x0..x1`` by ``z0..z1`` at ``height(x, z)``, facing up, cut into squares of about ``step`` metres.

    Texture coordinates are the metre from the corner divided by ``repeat``; ``mirror_u`` reads the texture from the other side
    along x.  Normals come from the height function, so a gentle dish shades as one.
    """
    nx = max(1, int(round((x1 - x0) / step)))
    nz = max(1, int(round((z1 - z0) / step)))
    xs = np.linspace(x0, x1, nx + 1)
    zs = np.linspace(z0, z1, nz + 1)
    gx, gz = np.meshgrid(xs, zs, indexing='ij')
    y = np.vectorize(height)(gx, gz)
    eps = 0.05
    dydx = (np.vectorize(height)(gx + eps, gz) - np.vectorize(height)(gx - eps, gz)) / (2.0 * eps)
    dydz = (np.vectorize(height)(gx, gz + eps) - np.vectorize(height)(gx, gz - eps)) / (2.0 * eps)
    normals = np.stack([-dydx, np.ones_like(y), -dydz], axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    u = (gx - x0) / repeat[0]
    if mirror_u:
        u = (x1 - x0) / repeat[0] - u
    v = (gz - z0) / repeat[1]
    cols = nz + 1
    indices = []
    for i in range(nx):
        for j in range(nz):
            a = i * cols + j
            b = (i + 1) * cols + j
            indices += [a, a + 1, b, b, a + 1, b + 1]
    tangent = np.zeros(y.shape + (4,), 'f')
    tangent[..., 0] = -1.0 if mirror_u else 1.0
    tangent[..., 3] = 1.0
    return Geometry(np.stack([gx, y, gz], axis=-1).reshape(-1, 3).astype('f'), normals.reshape(-1, 3).astype('f'),
                    np.stack([u, v], axis=-1).reshape(-1, 2).astype('f'), tangent.reshape(-1, 4), np.asarray(indices, np.uint32))


def torus_tread(major: float, minor: float, *, around: int = 96, section: int = 28, width: float = 1.0, blocks: int = 24,
                groove: float = 0.12, shoulder: float = 0.5) -> Geometry:
    """A tyre standing in the xy plane, axis along z, of ring radius ``major`` and section radius ``minor``.

    ``width`` is the tread's width as a share of the section's diameter.  The tread is cut into ``blocks`` blocks round the tyre
    by grooves ``groove`` deep (as a share of the section) slanting across it, with a plain rib in the middle, and the sidewalls
    are smooth.  Texture u runs round the tyre (0 to 1) and v across the section from one bead to the other (0 to 1), so a
    texture painted in that space reads on the sidewalls as lettering that follows the ring.
    """
    theta = np.linspace(0.0, 2.0 * math.pi, around + 1)                      # round the ring
    phi = np.linspace(-math.pi, math.pi, section + 1)                         # round the section; 0 is the tread
    th, ph = np.meshgrid(theta, phi, indexing='ij')
    # tread cut: grooves on the part of the section that is the tread, slanting with the section's position
    half = width * math.pi / 2.0
    on_tread = np.clip(1.0 - np.abs(ph) / half, 0.0, 1.0)
    slant = th * blocks + np.sign(ph) * 2.2 * ph
    cut = (0.5 + 0.5 * np.cos(slant)) ** 6
    centre_rib = np.exp(-(ph / 0.14) ** 2)
    depth = groove * minor * cut * np.clip(on_tread * 3.0, 0.0, 1.0) * (1.0 - centre_rib)
    # the section is rounder at the shoulder than a circle, and flattened at the tread
    radius = minor * (1.0 - 0.1 * np.exp(-(ph / 0.9) ** 2)) - depth
    ring_r = major + radius * np.cos(ph)
    x = ring_r * np.cos(th)
    y = ring_r * np.sin(th)
    z = radius * np.sin(ph) * 0.92
    positions = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    uv = np.stack([th / (2.0 * math.pi), (ph + math.pi) / (2.0 * math.pi)], axis=-1).reshape(-1, 2)
    cols = section + 1
    indices = []
    for i in range(around):
        for j in range(section):
            a = i * cols + j
            b = a + 1
            c = (i + 1) * cols + j
            d = c + 1
            indices += [a, c, b, b, c, d]
    geometry = _with_normals(positions.astype('f'), np.asarray(indices, np.uint32), uv.astype('f'))
    return geometry


def _with_normals(positions: np.ndarray, indices: np.ndarray, uv: np.ndarray) -> Geometry:
    """A mesh with area-weighted vertex normals and tangents along u; the outward side is the one facing away from the mean."""
    tri = indices.reshape(-1, 3)
    a, b, c = positions[tri[:, 0]], positions[tri[:, 1]], positions[tri[:, 2]]
    face = np.cross(b - a, c - a)
    normals = np.zeros_like(positions)
    for k in range(3):
        np.add.at(normals, tri[:, k], face)
    length = np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    normals = normals / length
    # point the triangles outward of the centroid
    centroid = positions.mean(axis=0)
    if np.mean(np.sum(normals * (positions - centroid), axis=1)) < 0.0:
        tri = tri[:, ::-1]
        normals = -normals
    du = np.zeros_like(positions)
    np.add.at(du, tri[:, 0], b - a)
    du = du - normals * np.sum(du * normals, axis=1, keepdims=True)
    du = du / np.maximum(np.linalg.norm(du, axis=1, keepdims=True), 1e-12)
    tangents = np.column_stack([du, np.ones(len(positions))])
    return Geometry(positions, normals.astype('f'), uv, tangents.astype('f'), tri.ravel().astype(np.uint32))


class Kit:
    """Pieces gathered by material and made into one static shape each.

    ``add(material, geometry)`` takes geometry already in world space; :meth:`shapes` answers the shapes, one for each material
    in the order the materials were first used.  A material is the node itself; two pieces of one material are one draw.
    """

    def __init__(self) -> None:
        self._parts: list[tuple[Any, list[Geometry]]] = []

    def add(self, material: Any, *geometries: Geometry) -> None:
        """Gather ``geometries``.  A glowing material's pieces added by one call are a shape of their own, so that each is a light
        (``emissiveLights`` lights the box of a shape); other materials' pieces are merged with those of the same material."""
        if not self._glows(material):
            for held, parts in self._parts:
                if held is material:
                    parts.extend(geometries)
                    return
        self._parts.append((material, list(geometries)))

    @staticmethod
    def _glows(material: Any) -> bool:
        strength = getattr(material, 'emissiveStrength', 0.0)
        colour = getattr(material, 'emissiveColor', (0.0, 0.0, 0.0))
        return float(max(colour)) * float(strength) >= EMISSIVE_LIGHT

    def count(self) -> int:
        """The number of pieces gathered."""
        return sum(len(parts) for _, parts in self._parts)

    def shapes(self, *, cast_shadow: bool = True) -> list[Any]:
        """One static shape of each material's pieces."""
        return [static_shape(surfaces.merge(parts), material, cast_shadow=cast_shadow) for material, parts in self._parts if parts]
