"""The arithmetic of baking lightmaps, with no GL: charts, packing, texels, direct light, cube weights.

:func:`~OpenGLContext.passes.lightmapcapture.bake_lightmaps` bakes a scene's static shapes into
:class:`~OpenGLContext.scenegraph.lightmap.Lightmap` nodes. The work divides into what needs the
renderer (the radiance seen from a point, in :mod:`~OpenGLContext.passes.lightmapcapture`) and this
module's:

Layout
    :func:`generate_layout` gives a shape without a second texture coordinate set one. Triangles
    that face within :data:`MAX_CHART_ANGLE` of the first one of a chart, and touch it, join the
    chart; each chart is projected flat onto its mean plane, turned to the angle that gives it the
    smallest bounding rectangle, scaled to ``texels_per_unit`` and packed by :func:`pack_rectangles`.
    Vertices on the boundary of two charts are split. Limits: a chart is one rectangle of texels
    with no rotation in the atlas, so a long thin chart wastes the space beside it and an atlas
    typically holds 55 to 75 per cent of its texels' worth of surface; a chart is flat, so a curved
    surface that turns by more than :data:`MAX_CHART_ANGLE` is cut into more charts; texel density
    is the same everywhere, and a chart that distorts under projection (an angle between its
    normals and its mean of up to :data:`MAX_CHART_ANGLE`) stretches its texels by up to
    ``1 / cos(MAX_CHART_ANGLE)``.

Texels
    :func:`texel_samples` gives the world position and the normal of every texel a triangle covers
    in the layout; a triangle smaller than a texel is given the texel its middle falls in.
    :func:`dilate` fills the texels no triangle covers from their neighbours, so a bilinear read at
    the edge of a chart does not blend in black.

Direct light
    :func:`direct_irradiance` works out what the scene's punctual lights (:class:`BakeLight`) give a
    texel, shadowed by the scene's triangles. A directional light's rays are parallel, and
    :func:`directional_blocked` bins the triangles in a grid across the light and tests each ray
    against the triangles over its cell; :func:`point_blocked` does the same for a point or spot
    light, in a grid over each face of a cube around the light. :func:`segment_blocked` tests every
    ray against every triangle and is what both are checked against.

Indirect light
    A radiance cube captured at a point is reduced to six irradiances, one for each axis direction
    (the *ambient cube*, :func:`ambient_cube`), from which the light on any normal is read
    (:func:`cube_irradiance`) and the irradiance vector (what :func:`fit_directional` reads the dominant
    direction from) is the difference of opposite pairs. :func:`interpolate_samples` spreads
    the cubes captured at a coarse lattice of texels over the texels of a chart.

All irradiances are in the engine's units, :math:`E = \\frac{1}{\\pi}\\int L \\cos\\theta\\, d\\omega`,
which is what a surface of albedo 1 returns: a uniform environment of radiance 1 is 1.

Model
    :func:`fit_directional` reduces the irradiance a texel receives to the directional lightmap's
    three terms. The direction is the irradiance vector's, weighted by luminance; the directional
    colour is the vector's component along it; and the ambient is what remains at the surface's own
    normal, so a surface drawn without a normal map reproduces the irradiance exactly. The light
    a normal map tilts the surface to is the model's: exact where one light dominates, and for
    sky light over a wall the model overestimates a normal tilted toward the sky by a third.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from OpenGLContext.passes.mirrorprobe import FACE_TABLE

__all__ = [
    'MAX_CHART_ANGLE', 'BakeLight', 'Layout', 'Texels', 'ambient_cube', 'ambient_cube_weights',
    'cube_directions', 'cube_irradiance', 'cube_solid_angles', 'dilate', 'direct_irradiance',
    'buried_points', 'directional_blocked', 'drop_samples', 'fit_directional', 'generate_layout', 'interpolate_samples',
    'pack_rectangles', 'point_blocked', 'rim_texels', 'sample_lattice', 'segment_blocked', 'texel_samples',
    'uv_islands',
]

#: The angle, in radians, a triangle's normal may differ from its chart's first triangle's.
MAX_CHART_ANGLE = np.radians(45.0)

#: What the luminance of an irradiance vector's colours weighs each colour by (Rec. 709).
LUMINANCE = np.array([0.2126, 0.7152, 0.0722])

#: Where the light comes from at a texel that has none to say: straight up.
UP = np.array([0.0, 1.0, 0.0])

_EPSILON = 1e-9


# --- layout ------------------------------------------------------------------------------

@dataclass
class Layout:
    """Texture coordinates for a mesh: which vertices it needs, where they go and how big the atlas is."""

    #: For each vertex of the layout, the vertex of the original mesh it copies.
    source: np.ndarray
    #: ``(V, 2)`` coordinates in the atlas, 0 to 1, row 0 at coordinate 0.
    uv: np.ndarray
    #: ``(T, 3)`` triangle corners into the layout's vertices.
    triangles: np.ndarray
    #: Texels on a side of the square atlas.
    size: int
    #: The chart each triangle is in.
    chart: np.ndarray
    #: Texels to a unit of length the charts were scaled to; below the one asked for where the
    #: charts did not fit the atlas at it.
    texels_per_unit: float
    #: The share of the atlas the charts' rectangles fill.
    fill: float = 0.0


def _weld(positions: np.ndarray, tolerance: float) -> np.ndarray:
    """An id for each position, shared by positions within ``tolerance`` of each other's grid cell."""
    keys = np.round(positions / tolerance).astype(np.int64)
    _, ids = np.unique(keys, axis=0, return_inverse=True)
    return np.asarray(ids).reshape(-1)


def _face_normals(positions: np.ndarray, triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a, b, c = (positions[triangles[:, k]] for k in range(3))
    cross = np.cross(b - a, c - a)
    area = 0.5 * np.linalg.norm(cross, axis=1)
    unit = cross / np.maximum(2.0 * area, _EPSILON)[:, None]
    return unit, area


def _charts(positions: np.ndarray, triangles: np.ndarray, welded: np.ndarray,
            max_angle: float) -> np.ndarray:
    """The chart of each triangle: a flood across shared edges from the first triangle left, within ``max_angle`` of it.
    """
    count = len(triangles)
    normals, _ = _face_normals(positions, triangles)
    edges: dict[tuple[int, int], list[int]] = {}
    for t in range(count):
        ids = welded[triangles[t]]
        for k in range(3):
            a, b = int(ids[k]), int(ids[(k + 1) % 3])
            edges.setdefault((min(a, b), max(a, b)), []).append(t)
    neighbours: list[list[int]] = [[] for _ in range(count)]
    for pair in edges.values():
        for t in pair:
            neighbours[t].extend(o for o in pair if o != t)
    chart = np.full(count, -1, dtype=np.int64)
    least = np.cos(max_angle)
    flat = np.linalg.norm(normals, axis=1) < 0.5          # triangles with no area, which join a neighbour's chart
    made = 0
    for seed in range(count):
        if chart[seed] >= 0 or flat[seed]:
            continue
        chart[seed] = made
        stack = [seed]
        while stack:
            t = stack.pop()
            for other in neighbours[t]:
                if chart[other] < 0 and not flat[other] and float(np.dot(normals[other], normals[seed])) >= least:
                    chart[other] = made
                    stack.append(other)
        made += 1
    changed = True
    while changed:
        changed = False
        for index in np.nonzero(chart < 0)[0]:
            near = [chart[o] for o in neighbours[index] if chart[o] >= 0]
            if near:
                chart[index] = near[0]
                changed = True
    for index in np.nonzero(chart < 0)[0]:
        chart[index] = made
        made += 1
    return chart


def uv_islands(triangles: np.ndarray) -> np.ndarray:
    """The island of each triangle of a mesh that carries its own texture coordinates: triangles that share a vertex are
    in one.

    A mesh whose coordinates have seams has a vertex for each side of one, so its islands are the
    pieces its coordinates lay out apart.
    """
    triangles = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    parent = np.arange(len(triangles))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = int(parent[i])
        return i

    owner: dict[int, int] = {}
    for t, corners in enumerate(triangles):
        for vertex in corners:
            first = owner.setdefault(int(vertex), t)
            if first != t:
                parent[find(t)] = find(first)
    roots = np.array([find(t) for t in range(len(triangles))])
    return np.asarray(np.unique(roots, return_inverse=True)[1]).reshape(-1)


def _basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    helper = np.array([0.0, 1.0, 0.0]) if abs(normal[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(helper, normal)
    u /= np.linalg.norm(u)
    return u, np.cross(normal, u)


def _flat(points: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """``points`` projected on the plane of ``normal`` and turned to the angle of the smallest bounding rectangle."""
    u, v = _basis(normal)
    plane = np.stack([points @ u, points @ v], axis=1)
    best, best_area = plane, float('inf')
    for degrees in range(0, 90, 6):
        angle = np.radians(degrees)
        c, s = np.cos(angle), np.sin(angle)
        turned = plane @ np.array([[c, -s], [s, c]])
        extent = turned.max(axis=0) - turned.min(axis=0)
        area = float(extent[0] * extent[1])
        if area < best_area - 1e-12:
            best, best_area = turned, area
    return best


def pack_rectangles(sizes: np.ndarray, side: int) -> Optional[np.ndarray]:
    """Offsets ``(x, y)`` that put rectangles of ``sizes`` (``(N, 2)`` texels, width then height) in a ``side`` square
    without overlap, or None.

    Shelf packing: the rectangles tallest first, each placed at the left end of the lowest shelf
    it fits and a new shelf above the last where none does.
    """
    sizes = np.asarray(sizes, dtype=np.int64).reshape(-1, 2)
    offsets = np.zeros((len(sizes), 2), dtype=np.int64)
    shelf_y = 0
    shelf_height = 0
    shelf_x = 0
    for index in np.argsort(-sizes[:, 1], kind='stable'):
        width, height = (int(v) for v in sizes[index])
        if width > side or height > side:
            return None
        if shelf_x + width > side:
            shelf_y += shelf_height
            shelf_x = 0
            shelf_height = 0
        if shelf_y + height > side:
            return None
        offsets[index] = (shelf_x, shelf_y)
        shelf_x += width
        shelf_height = max(shelf_height, height)
    return offsets


def generate_layout(positions: np.ndarray, normals: np.ndarray, triangles: np.ndarray,
                    texels_per_unit: float = 16.0, max_size: int = 1024, padding: int = 2,
                    max_angle: float = MAX_CHART_ANGLE) -> Layout:
    """A second set of texture coordinates for the mesh of ``positions`` and ``triangles``: charts packed in an atlas.

    ``positions`` are ``(V, 3)`` in the units the density is asked in (the world's, for a bake),
    ``triangles`` ``(T, 3)``. ``texels_per_unit`` is the texels to a unit of length, lowered by
    a tenth at a time until the charts fit a square of at most ``max_size`` texels (a power of two);
    ``padding`` is the texels left round each chart, which :func:`dilate` fills. Raises ValueError
    where the mesh has no triangles or no chart fits at the density's lowest, a hundredth of the
    one asked.
    """
    positions = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    triangles = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    if not len(triangles):
        raise ValueError('a mesh with no triangles has no layout')
    extent = float(np.ptp(positions, axis=0).max()) or 1.0
    welded = _weld(positions, 1e-6 * extent)
    chart = _charts(positions, triangles, welded, max_angle)
    face_normals, area = _face_normals(positions, triangles)
    projected = []
    for index in range(int(chart.max()) + 1):
        members = triangles[chart == index]
        mean = (face_normals[chart == index] * area[chart == index, None]).sum(axis=0)
        length = float(np.linalg.norm(mean))
        if length > _EPSILON:
            mean = mean / length
        else:
            mean = UP     # a chart of triangles with no area: nothing to cover, only vertices to place
        used = np.unique(members.ravel())
        flat = _flat(positions[used], mean)
        projected.append((used, flat - flat.min(axis=0), flat.max(axis=0) - flat.min(axis=0)))
    density = float(texels_per_unit)
    floor = density / 100.0
    while True:
        sizes = np.array([np.ceil(extent_ * density).astype(np.int64) + 1 + 2 * padding
                          for _, _, extent_ in projected]).reshape(-1, 2)
        side = 1
        while side * side < int((sizes[:, 0] * sizes[:, 1]).sum()) or side < int(sizes.max()):
            side *= 2
        placed = None
        while side <= max_size:
            placed = pack_rectangles(sizes, side)
            if placed is not None:
                break
            side *= 2
        if placed is not None:
            break
        density *= 0.9
        if density < floor:
            raise ValueError('the charts of the mesh do not fit %d texels at %.3g texels to a unit'
                             % (max_size, floor))
    source: list[int] = []
    uv: list[np.ndarray] = []
    remap: dict[tuple[int, int], int] = {}
    corners = np.zeros_like(triangles)
    for index, (used, local, _) in enumerate(projected):
        place = placed[index] + padding
        coordinates = (place + 0.5 + local * density) / side
        for vertex, coordinate in zip(used, coordinates):
            remap[(index, int(vertex))] = len(source)
            source.append(int(vertex))
            uv.append(coordinate)
    for t in range(len(triangles)):
        for k in range(3):
            corners[t, k] = remap[(int(chart[t]), int(triangles[t, k]))]
    filled = float((sizes[:, 0] * sizes[:, 1]).sum()) / float(side * side)
    return Layout(np.asarray(source, dtype=np.int64), np.asarray(uv, dtype=np.float64), corners, int(side),
                  chart, density, filled)


# --- texels -------------------------------------------------------------------------------

@dataclass
class Texels:
    """The texels a layout's triangles cover, each with the surface point it holds the light of."""

    #: ``(N, 2)`` integer column and row of each texel in the atlas.
    pixel: np.ndarray
    #: ``(N, 3)`` position of the texel's middle on its triangle.
    position: np.ndarray
    #: ``(N, 3)`` unit normal of the surface there, interpolated from the vertices'.
    normal: np.ndarray
    #: The triangle each texel is on.
    triangle: np.ndarray
    #: Texels on a side of the atlas.
    size: int
    #: ``(size, size)`` which texels some triangle covers.
    mask: np.ndarray = field(default_factory=lambda: np.zeros((0, 0), dtype=bool))


def texel_samples(uv: np.ndarray, triangles: np.ndarray, positions: np.ndarray,
                  normals: np.ndarray, size: int) -> Texels:
    """The texels of a ``size`` square atlas that ``triangles`` of the layout ``uv`` cover.

    ``uv``, ``positions`` and ``normals`` are one row per vertex, ``triangles`` index them. A texel
    is covered by the first triangle whose area holds its middle.
    """
    uv = np.asarray(uv, dtype=np.float64)
    positions = np.asarray(positions, dtype=np.float64)
    normals = np.asarray(normals, dtype=np.float64)
    triangles = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    owner = np.full((size, size), -1, dtype=np.int64)
    weights = np.zeros((size, size, 3))
    for t, corners in enumerate(triangles):
        a, b, c = uv[corners] * size - 0.5
        low = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)).astype(int), 0)
        high = np.minimum(np.ceil(np.maximum(np.maximum(a, b), c)).astype(int), size - 1)
        columns, rows = np.meshgrid(np.arange(low[0], high[0] + 1), np.arange(low[1], high[1] + 1))
        points = np.stack([columns.ravel(), rows.ravel()], axis=1).astype(np.float64)
        denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(denominator) < _EPSILON:
            continue
        w0 = ((b[1] - c[1]) * (points[:, 0] - c[0]) + (c[0] - b[0]) * (points[:, 1] - c[1])) / denominator
        w1 = ((c[1] - a[1]) * (points[:, 0] - c[0]) + (a[0] - c[0]) * (points[:, 1] - c[1])) / denominator
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        free = owner[points[:, 1].astype(int), points[:, 0].astype(int)] < 0
        keep = inside & free
        if not keep.any():
            # no texel middle is inside: the triangle takes the texel its own middle falls in, if it is free
            column = int(np.clip(round((a[0] + b[0] + c[0]) / 3), 0, size - 1))
            row = int(np.clip(round((a[1] + b[1] + c[1]) / 3), 0, size - 1))
            if owner[row, column] < 0:
                owner[row, column] = t
                weights[row, column] = (1 / 3, 1 / 3, 1 / 3)
            continue
        rows_ = points[keep, 1].astype(int)
        columns_ = points[keep, 0].astype(int)
        owner[rows_, columns_] = t
        weights[rows_, columns_] = np.stack([w0[keep], w1[keep], w2[keep]], axis=1)
    mask = owner >= 0
    covered_rows, covered_columns = np.nonzero(mask)
    triangle = owner[covered_rows, covered_columns]
    w = weights[covered_rows, covered_columns]
    corner = triangles[triangle]
    position = np.einsum('nk,nkj->nj', w, positions[corner])
    normal = np.einsum('nk,nkj->nj', w, normals[corner])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = normal / np.maximum(length, _EPSILON)
    return Texels(np.stack([covered_columns, covered_rows], axis=1), position, normal, triangle, int(size), mask)


def dilate(image: np.ndarray, mask: np.ndarray, iterations: int = 4) -> tuple[np.ndarray, np.ndarray]:
    """``image`` ``(H, W, C)`` with the texels outside ``mask`` filled from the covered ones beside them, and the mask
    grown to match.

    Each of ``iterations`` fills the texels with a covered neighbour (the four sides and the corners)
    with the mean of those.
    """
    out = np.array(image, dtype=np.float64)
    valid = np.array(mask, dtype=bool)
    for _ in range(int(iterations)):
        total = np.zeros_like(out)
        count = np.zeros(valid.shape)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                shifted_valid = np.roll(np.roll(valid, dy, axis=0), dx, axis=1)
                shifted = np.roll(np.roll(out * valid[..., None], dy, axis=0), dx, axis=1)
                # a roll wraps: drop what wrapped
                if dy > 0:
                    shifted_valid[:dy] = False
                if dy < 0:
                    shifted_valid[dy:] = False
                if dx > 0:
                    shifted_valid[:, :dx] = False
                if dx < 0:
                    shifted_valid[:, dx:] = False
                total += shifted * shifted_valid[..., None]
                count += shifted_valid
        fill = (~valid) & (count > 0)
        out[fill] = total[fill] / count[fill][:, None]
        valid = valid | fill
    return out, valid


# --- direct light -------------------------------------------------------------------------

@dataclass
class BakeLight:
    """A punctual light as the lit pass reads it, in the world.

    ``color`` is the light's colour times its intensity. ``direction`` is where a directional or
    spot light points. ``attenuation`` is (constant, linear, quadratic) and ``floor`` the least it
    is divided by (1 for the lights of X3D, nearly 0 for glTF's); ``radius`` (0 for none) is the
    distance nothing is lit past, ``range`` (0 for none) glTF's falloff window. ``beam_width`` and
    ``cutoff`` are a spot's inner and outer half angles in radians.
    """

    kind: str
    color: tuple[float, float, float]
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    direction: tuple[float, float, float] = (0.0, -1.0, 0.0)
    attenuation: tuple[float, float, float] = (1.0, 0.0, 0.0)
    floor: float = 1.0
    radius: float = 0.0
    range: float = 0.0
    beam_width: float = 1.570796
    cutoff: float = 0.785398


def _hits(origin: np.ndarray, extent: np.ndarray, v0: np.ndarray, edge1: np.ndarray,
          edge2: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(N, T)`` booleans and distances: segment ``n``, from ``origin[n]`` along ``extent[n]``, crosses triangle ``t``,
    at the share ``t`` of its length.

    ``origin`` and ``extent`` are ``(N, 3)``; ``v0``, ``edge1`` and ``edge2`` are ``(T, 3)`` and each
    triangle is solid from both sides. A crossing within a millionth of a segment's length of its far
    end, or a billionth of its start, does not count.
    """
    d = extent[:, None, :]
    pvec = np.cross(d, edge2[None])
    det = np.einsum('ntj,tj->nt', pvec, edge1)
    valid = np.abs(det) > 1e-14
    inverse = 1.0 / np.where(valid, det, 1.0)
    tvec = origin[:, None, :] - v0[None]
    u = np.einsum('ntj,ntj->nt', tvec, pvec) * inverse
    qvec = np.cross(tvec, edge1[None])
    v = np.einsum('ntj,ntj->nt', d, qvec) * inverse
    t = np.einsum('tj,ntj->nt', edge2, qvec) * inverse
    crossing: np.ndarray = valid & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9) & (t < 1 - 1e-6)
    return crossing, t


def _crossings(origin: np.ndarray, extent: np.ndarray, v0: np.ndarray, edge1: np.ndarray,
               edge2: np.ndarray) -> np.ndarray:
    """``(N, T)`` booleans: segment ``n``, from ``origin[n]`` along ``extent[n]``, crosses triangle ``t`` (see
    :func:`_hits`).
    """
    return _hits(origin, extent, v0, edge1, edge2)[0]


def segment_blocked(origins: np.ndarray, targets: np.ndarray, triangles: np.ndarray,
                    chunk: int = 1 << 20) -> np.ndarray:
    """Which of the segments ``origins[i]`` to ``targets[i]`` a triangle crosses, as ``(N,)`` booleans.

    ``triangles`` is ``(T, 3, 3)`` and each is solid from both sides. A crossing within a millionth of a segment's
    length of its far end, or a billionth of its start, does not count. Every segment is tested against every triangle,
    in blocks of about ``chunk`` pairs.
    """
    origins = np.asarray(origins, dtype=np.float64).reshape(-1, 3)
    targets = np.asarray(targets, dtype=np.float64).reshape(-1, 3)
    triangles = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 3)
    blocked = np.zeros(len(origins), dtype=bool)
    if not len(triangles) or not len(origins):
        return blocked
    v0 = triangles[:, 0]
    edge1 = triangles[:, 1] - v0
    edge2 = triangles[:, 2] - v0
    step = max(1, chunk // len(triangles))
    for start in range(0, len(origins), step):
        stop = start + step
        blocked[start:stop] = _crossings(origins[start:stop], targets[start:stop] - origins[start:stop],
                                         v0, edge1, edge2).any(axis=1)
    return blocked


#: Triangles a cell of the grids of :func:`directional_blocked` and :func:`point_blocked` holds, on average.
CELL_LOAD = 8
#: The most cells along a side of those grids.
MAX_GRID = 512


def _binned_blocked(low: np.ndarray, high: np.ndarray, members: np.ndarray, points: np.ndarray,
                    rays: np.ndarray, test: Callable[[np.ndarray, np.ndarray], np.ndarray],
                    bounds: tuple[np.ndarray, np.ndarray], count: int) -> np.ndarray:
    """``(count,)`` booleans: whether ``test(rays, triangles)`` holds for each ray against the triangles over its cell.

    Triangle ``members[i]`` covers the box ``low[i]`` to ``high[i]`` of a plane; ray ``rays[j]`` sits at
    ``points[j]`` of it. The plane, inside ``bounds``, is cut into a grid sized to the triangles, and a ray is
    tested against the triangles whose boxes cover its cell. ``test(rays, triangles)`` answers, for those ray
    indices and triangle indices, whether each ray is blocked by any of the triangles.
    """
    blocked = np.zeros(count, dtype=bool)
    if not len(members) or not len(rays):
        return blocked
    origin, top = bounds
    side = int(np.clip(np.sqrt(len(members) / CELL_LOAD), 1, MAX_GRID))
    size = np.maximum((top - origin) / side, 1e-12)

    def cells(at: np.ndarray) -> np.ndarray:
        cell: np.ndarray = np.clip(((at - origin) / size).astype(np.int64), 0, side - 1)
        return cell

    first, last = cells(low), cells(high)
    spans = last - first + 1
    pairs = spans[:, 0] * spans[:, 1]
    owner = np.repeat(np.arange(len(members)), pairs)
    within = np.arange(len(owner)) - np.repeat(np.cumsum(pairs) - pairs, pairs)
    cell = (first[owner, 0] + within % spans[owner, 0]) * side + first[owner, 1] + within // spans[owner, 0]
    order = np.argsort(cell, kind='stable')
    listed = members[owner[order]]
    triangle_edges = np.searchsorted(cell[order], np.arange(side * side + 1))
    where = cells(points)
    ray_cell = where[:, 0] * side + where[:, 1]
    arranged = np.argsort(ray_cell, kind='stable')
    ray_edges = np.searchsorted(ray_cell[arranged], np.arange(side * side + 1))
    for index in np.nonzero((np.diff(triangle_edges) > 0) & (np.diff(ray_edges) > 0))[0]:
        mine = arranged[ray_edges[index]:ray_edges[index + 1]]
        blocked[rays[mine]] = test(rays[mine], listed[triangle_edges[index]:triangle_edges[index + 1]])
    return blocked


def _tester(origins: np.ndarray, extents: np.ndarray, triangles: np.ndarray,
            chunk: int) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """The ``test`` of :func:`_binned_blocked` for segments ``origins[i]`` along ``extents[i]`` and ``triangles``."""
    v0 = triangles[:, 0]
    edge1 = triangles[:, 1] - v0
    edge2 = triangles[:, 2] - v0

    def test(rays: np.ndarray, near: np.ndarray) -> np.ndarray:
        answer = np.zeros(len(rays), dtype=bool)
        step = max(1, chunk // len(near))
        for begin in range(0, len(rays), step):
            part = rays[begin:begin + step]
            answer[begin:begin + step] = _crossings(origins[part], extents[part],
                                                    v0[near], edge1[near], edge2[near]).any(axis=1)
        return answer
    return test


def directional_blocked(origins: np.ndarray, toward: np.ndarray, triangles: np.ndarray, reach: float,
                        chunk: int = 1 << 18) -> np.ndarray:
    """Which of the segments from ``origins[i]`` ``reach`` along ``toward`` a triangle crosses, as ``(N,)`` booleans.

    The answers are :func:`segment_blocked`'s for the segments ``origins`` to ``origins + toward *
    reach``. The segments are parallel, so each one sees a triangle only where the triangle's
    outline, projected along ``toward``, covers the segment's start. The triangles are binned by the
    cells of a grid across ``toward`` that their projected boxes cover, and a segment is tested
    against the triangles of its own cell alone, in blocks of about ``chunk`` pairs.
    """
    origins = np.asarray(origins, dtype=np.float64).reshape(-1, 3)
    triangles = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 3)
    if not len(triangles) or not len(origins):
        return np.zeros(len(origins), dtype=bool)
    toward = np.asarray(toward, dtype=np.float64)
    toward = toward / np.linalg.norm(toward)
    u, w = _basis(toward)
    across = np.stack([u, w], axis=1)
    flat = triangles @ across
    start = origins @ across
    bounds = (np.minimum(flat.min(axis=(0, 1)), start.min(axis=0)),
              np.maximum(flat.max(axis=(0, 1)), start.max(axis=0)))
    extents = np.broadcast_to(toward * reach, origins.shape)
    return _binned_blocked(flat.min(axis=1), flat.max(axis=1), np.arange(len(triangles)), start,
                           np.arange(len(origins)), _tester(origins, extents, triangles, chunk), bounds,
                           len(origins))


def _meets_back_face(origins: np.ndarray, extents: np.ndarray, triangles: np.ndarray, facing: np.ndarray,
                     chunk: int) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """The ``test`` of :func:`_binned_blocked` for whether the first triangle segment ``origins[i]`` along
    ``extents[i]`` crosses is seen from behind.

    ``facing[t]`` is the side of triangle ``t`` that is its front, a unit vector; a segment going along it meets the
    back.
    """
    v0 = triangles[:, 0]
    edge1 = triangles[:, 1] - v0
    edge2 = triangles[:, 2] - v0

    def test(rays: np.ndarray, near: np.ndarray) -> np.ndarray:
        answer = np.zeros(len(rays), dtype=bool)
        step = max(1, chunk // len(near))
        for begin in range(0, len(rays), step):
            part = rays[begin:begin + step]
            crossing, along = _hits(origins[part], extents[part], v0[near], edge1[near], edge2[near])
            first = np.argmin(np.where(crossing, along, np.inf), axis=1)
            found = crossing[np.arange(len(part)), first]
            behind = np.einsum('nj,nj->n', extents[part], facing[near][first]) > 0.0
            answer[begin:begin + step] = found & behind
        return answer
    return test


#: The unit a ray direction is rounded to in :func:`buried_points`, so that rays share a grid of triangles: about 5
#: degrees.
DIRECTION_STEP = 0.09


def buried_points(points: np.ndarray, normals: np.ndarray, triangles: np.ndarray, facing: np.ndarray,
                  reach: float, bias: float = 1e-3, chunk: int = 1 << 18) -> np.ndarray:
    """Which of ``points``, each facing along its ``normals``, lie inside a solid: the first triangle a ray from just in
    front of the point meets is seen from behind.

    ``triangles`` is ``(T, 3, 3)`` and ``facing`` ``(T, 3)`` the unit direction each one's front looks along, which is
    the way its lighting is computed and not necessarily its winding. A ray runs ``reach`` from ``bias`` in front of
    the point. A texel under a box standing on a floor meets the box's top from underneath; a texel of the visible
    floor meets the ceiling's lit side. Rays are grouped by their direction rounded to :data:`DIRECTION_STEP`, which
    a flat chart has one of, and each group is tested against a grid of the triangles.
    """
    points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    normals = np.asarray(normals, dtype=np.float64).reshape(-1, 3)
    triangles = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 3)
    facing = np.asarray(facing, dtype=np.float64).reshape(-1, 3)
    buried = np.zeros(len(points), dtype=bool)
    if not len(triangles) or not len(points):
        return buried
    rounded = np.round(normals / DIRECTION_STEP)
    groups, group_of = np.unique(rounded, axis=0, return_inverse=True)
    for index, key in enumerate(groups):
        length = np.linalg.norm(key)
        if length == 0.0:
            continue
        toward = key / length
        members = np.nonzero(group_of.ravel() == index)[0]
        origins = points[members] + normals[members] * bias
        along = np.broadcast_to(toward * reach, origins.shape)
        across = np.stack(_basis(toward), axis=1)
        flat = triangles @ across
        start = origins @ across
        bounds = (np.minimum(flat.min(axis=(0, 1)), start.min(axis=0)),
                  np.maximum(flat.max(axis=(0, 1)), start.max(axis=0)))
        buried[members] = _binned_blocked(
            flat.min(axis=1), flat.max(axis=1), np.arange(len(triangles)), start, np.arange(len(origins)),
            _meets_back_face(origins, along, triangles, facing, chunk), bounds, len(origins))
    return buried


def point_blocked(origins: np.ndarray, light: np.ndarray, triangles: np.ndarray,
                  chunk: int = 1 << 18) -> np.ndarray:
    """Which of the segments from ``origins[i]`` to the point ``light`` a triangle crosses, as ``(N,)`` booleans.

    The answers are :func:`segment_blocked`'s for ``origins`` to ``light``. Every segment is a line
    of sight from the light, so it sees a triangle only where the triangle's outline, as the light sees it,
    covers the direction to the segment's start. The directions fall on the six faces of a cube
    around the light, and on each face the triangles are binned by the cells of a grid over the
    face that their projected boxes cover; a triangle that reaches behind the face's plane through the light is
    kept in every cell of the face. A segment is tested against the triangles of its own cell alone, in blocks
    of about ``chunk`` pairs.
    """
    origins = np.asarray(origins, dtype=np.float64).reshape(-1, 3)
    light = np.asarray(light, dtype=np.float64).reshape(3)
    triangles = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 3)
    blocked = np.zeros(len(origins), dtype=bool)
    if not len(triangles) or not len(origins):
        return blocked
    extents = light - origins
    test = _tester(origins, extents, triangles, chunk)
    seen = origins - light
    relative = triangles - light
    major = np.argmax(np.abs(seen), axis=1)
    toward_face = np.take_along_axis(seen, major[:, None], axis=1)[:, 0] > 0
    unit = np.array([-1.0, 1.0])
    for axis in range(3):
        across = [a for a in range(3) if a != axis]
        for sign in unit:
            on_face = np.nonzero((major == axis) & (toward_face == (sign > 0)))[0]
            if not len(on_face):
                continue
            depth = relative[:, :, axis] * sign
            ahead = depth > 0.0
            reaching = ahead.any(axis=1)
            whole = reaching & ~ahead.all(axis=1)
            members = np.nonzero(reaching)[0]
            projected = relative[members][:, :, across] / np.where(ahead[members], depth[members], 1.0)[:, :, None]
            low = np.where(ahead[members][:, :, None], projected, np.inf).min(axis=1)
            high = np.where(ahead[members][:, :, None], projected, -np.inf).max(axis=1)
            low[whole[members]] = -1.0
            high[whole[members]] = 1.0
            point = seen[on_face][:, across] / np.maximum(np.abs(seen[on_face][:, axis]), 1e-12)[:, None]
            reach = (point.min(axis=0), point.max(axis=0))
            overlapping = (high >= reach[0]).all(axis=1) & (low <= reach[1]).all(axis=1)
            blocked |= _binned_blocked(np.clip(low[overlapping], *reach), np.clip(high[overlapping], *reach),
                                       members[overlapping], point, on_face, test, reach, len(origins))
    return blocked


def direct_irradiance(points: np.ndarray, normals: np.ndarray, lights: list[BakeLight],
                      triangles: Optional[np.ndarray] = None, bias: float = 1e-3,
                      reach: float = 1e4) -> tuple[np.ndarray, np.ndarray]:
    """What the ``lights`` give the surface points: the irradiance on each normal and each point's irradiance vector.

    Returns ``(irradiance, vector)``: ``(N, 3)`` colours, and ``(N, 3, 3)`` with ``vector[n, colour, axis]``
    the sum over lights of the light's colour times its attenuation times that axis of its direction
    toward the light (the irradiance on a normal ``n`` less the irradiance on ``-n`` is ``n . vector``).
    Light a triangle of ``triangles`` stands in the way of (a segment from ``bias`` above the point to
    the light, or ``reach`` away for a directional light) does not count, which is how the surface
    shades itself from a light behind it; a light in its plane reaches the vector, as the lit pass's
    normal-mapped surfaces take such light on a normal tilted toward it. The attenuation is the lit
    pass's, window and cone included.
    """
    points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    normals = np.asarray(normals, dtype=np.float64).reshape(-1, 3)
    count = len(points)
    irradiance = np.zeros((count, 3))
    vector = np.zeros((count, 3, 3))
    origins = points + normals * bias
    for light in lights:
        colour = np.asarray(light.color, dtype=np.float64)
        if light.kind == 'directional':
            aim = np.asarray(light.direction, dtype=np.float64)
            toward = np.tile(-aim / np.linalg.norm(aim), (count, 1))
            weight = np.ones(count)
            far = origins + toward * reach
        else:
            offset = np.asarray(light.position, dtype=np.float64) - points
            distance = np.linalg.norm(offset, axis=1)
            toward = offset / np.maximum(distance, 1e-4)[:, None]
            a = light.attenuation
            weight = 1.0 / np.maximum(a[0] + a[1] * distance + a[2] * distance ** 2, max(light.floor, 1e-4))
            if light.range > 0.0:
                weight = weight * np.clip(1.0 - (distance / light.range) ** 4, 0.0, 1.0)
            if light.radius > 0.0:
                weight = np.where(distance > light.radius, 0.0, weight)
            if light.kind == 'spot':
                aim = np.asarray(light.direction, dtype=np.float64)
                aim = aim / np.linalg.norm(aim)
                cos_a = -(toward @ aim)
                outer = np.cos(light.cutoff)
                inner = np.cos(light.beam_width)
                ramp = np.clip((cos_a - outer) / max(inner - outer, 1e-4), 0.0, 1.0)
                weight = weight * ramp * ramp
            far = np.tile(np.asarray(light.position, dtype=np.float64), (count, 1))
        facing = np.einsum('nj,nj->n', normals, toward)
        lit = weight > 0.0
        if triangles is not None and lit.any():
            index = np.nonzero(lit)[0]
            if light.kind == 'directional':
                lit[index] = ~directional_blocked(origins[index], toward[0], triangles, reach)
            else:
                lit[index] = ~point_blocked(origins[index], far[0], triangles)
        weight = np.where(lit, weight, 0.0) / np.pi
        radiance = weight[:, None] * colour[None, :]
        irradiance += radiance * np.maximum(facing, 0.0)[:, None]
        vector += radiance[:, :, None] * toward[:, None, :]
    return irradiance, vector


# --- indirect light: the radiance cube ----------------------------------------------------

def cube_directions(size: int) -> np.ndarray:
    """The unit direction of each texel's middle of a radiance cube of ``size`` texels a face: ``(6, size, size, 3)``.

    Faces are in GL's order (+X, -X, +Y, -Y, +Z, -Z), indexed ``[face, row, column]`` as
    :func:`~OpenGLContext.passes.mirrorprobe.cube_lookup` reads them.
    """
    s = ((np.arange(size) + 0.5) / size) * 2.0 - 1.0
    columns, rows = np.meshgrid(s, s)
    out = np.zeros((6, size, size, 3))
    for face, (major, major_sign, s_axis, s_sign, t_axis, t_sign) in enumerate(FACE_TABLE):
        out[face, ..., major] = major_sign
        out[face, ..., s_axis] = s_sign * columns
        out[face, ..., t_axis] = t_sign * rows
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def cube_solid_angles(size: int) -> np.ndarray:
    """The solid angle of each texel of a cube ``size`` texels a face, in steradians: ``(6, size, size)``; they sum to 4
    pi.
    """
    s = ((np.arange(size) + 0.5) / size) * 2.0 - 1.0
    columns, rows = np.meshgrid(s, s)
    one = (2.0 / size) ** 2 / (1.0 + columns ** 2 + rows ** 2) ** 1.5
    return np.tile(one, (6, 1, 1))


def ambient_cube_weights(size: int) -> np.ndarray:
    """The weights that reduce a radiance cube to its ambient cube: ``(6, 6 * size * size)``.

    Row ``i`` is ``max(axis_i . direction, 0) * solid_angle / pi`` for the axes +X, -X, +Y, -Y, +Z,
    -Z, so the product with a cube's radiances is the engine's irradiance on a surface facing that way.
    """
    directions = cube_directions(size).reshape(-1, 3)
    solid = cube_solid_angles(size).reshape(-1)
    axes = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], dtype=np.float64)
    return np.asarray(np.maximum(axes @ directions.T, 0.0) * solid[None, :] / np.pi)


def ambient_cube(faces: np.ndarray, weights: Optional[np.ndarray] = None) -> np.ndarray:
    """The ambient cube of a radiance cube ``faces`` ``(6, S, S, 3)``: ``(6, 3)`` irradiance facing +X, -X, +Y, -Y, +Z,
    -Z.
    """
    faces = np.asarray(faces, dtype=np.float64)
    if weights is None:
        weights = ambient_cube_weights(faces.shape[1])
    return np.asarray(weights @ faces.reshape(-1, 3))


def cube_irradiance(cube: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """The irradiance on ``normal`` (``(..., 3)`` unit vectors) from ambient cubes ``cube`` (``(..., 6, 3)``).

    Each axis contributes its facing side's irradiance weighted by the square of the normal's
    component along it.
    """
    n = np.asarray(normal, dtype=np.float64)
    c = np.asarray(cube, dtype=np.float64)
    out = np.zeros(np.broadcast_shapes(c.shape[:-2], n.shape[:-1]) + (3,))
    for axis in range(3):
        side = np.where((n[..., axis] < 0.0)[..., None], c[..., 2 * axis + 1, :], c[..., 2 * axis, :])
        out += (n[..., axis] ** 2)[..., None] * side
    return out


def cube_vector(cube: np.ndarray) -> np.ndarray:
    """The irradiance vector of ambient cubes ``(..., 6, 3)``: ``(..., 3 colours, 3 axes)``, each the difference of
    opposite faces.
    """
    c = np.asarray(cube, dtype=np.float64)
    return np.stack([c[..., 0, :] - c[..., 1, :], c[..., 2, :] - c[..., 3, :], c[..., 4, :] - c[..., 5, :]], axis=-1)


# --- samples ------------------------------------------------------------------------------

def sample_lattice(texels: Texels, chart: np.ndarray, step: int) -> np.ndarray:
    """The indices into ``texels`` of the samples a bake captures at: every ``step``-th texel of each chart's rectangle,
    and at least one a chart.

    ``chart`` is the chart of each texel. A lattice point that no texel of the chart sits on takes
    the covered texel nearest it, and a chart the lattice misses entirely its covered texel nearest
    its middle.
    """
    pixel = texels.pixel
    chosen: list[int] = []
    for index in np.unique(chart):
        members = np.nonzero(chart == index)[0]
        where = pixel[members]
        origin = where.min(axis=0)
        lattice = ((where - origin) % step == 0).all(axis=1)
        picked = members[lattice]
        if not len(picked):
            middle = where.mean(axis=0)
            picked = members[[int(np.argmin(np.linalg.norm(where - middle, axis=1)))]]
        chosen.extend(int(i) for i in picked)
    return np.asarray(chosen, dtype=np.int64)


def rim_texels(pixel: np.ndarray, chart: np.ndarray) -> np.ndarray:
    """``(N,)`` booleans: the texel at ``pixel`` of ``chart`` has a side-neighbour that its chart does not cover.

    A rim texel's middle is on the chart's edge, which lies in the plane of the surface beside it (the wall a floor
    meets), and a cube captured there looks out through that surface to what is behind it.
    """
    pixel = np.asarray(pixel, dtype=np.int64).reshape(-1, 2)
    chart = np.asarray(chart, dtype=np.int64)
    side = int(pixel.max()) + 3 if len(pixel) else 1
    held = np.sort((chart * side + pixel[:, 1] + 1) * side + pixel[:, 0] + 1)
    rim = np.zeros(len(pixel), dtype=bool)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        asked = (chart * side + pixel[:, 1] + dy + 1) * side + pixel[:, 0] + dx + 1
        at = np.minimum(np.searchsorted(held, asked), len(held) - 1)
        rim |= held[at] != asked
    return rim


def drop_samples(chosen: np.ndarray, chart: np.ndarray, dropped: np.ndarray) -> np.ndarray:
    """``chosen``, the sample indices of :func:`sample_lattice`, less those that are ``dropped``, except that a chart
    keeps its samples where every one is dropped.

    ``chart`` and ``dropped`` are the chart and the verdict for each of ``chosen``: texels :func:`buried_points` finds
    inside a solid, whose capture sees the room through the solid's open faces, and :func:`rim_texels`, whose capture
    looks out through the neighbouring surface. The texels beside a dropped one take the light of the samples around
    them.
    """
    chosen = np.asarray(chosen, dtype=np.int64)
    keep = ~np.asarray(dropped, dtype=bool)
    for index in np.unique(chart):
        mine = chart == index
        if not keep[mine].any():
            keep[mine] = True
    kept: np.ndarray = chosen[keep]
    return kept


#: Texel-by-sample distances held at once by :func:`interpolate_samples`: 4 million, about 32 MB.
DISTANCE_BLOCK = 4_000_000


def interpolate_samples(sample_pixel: np.ndarray, sample_chart: np.ndarray, values: np.ndarray,
                        pixel: np.ndarray, chart: np.ndarray, nearest: int = 4) -> np.ndarray:
    """``values`` captured at the samples spread over texels, each texel the mean of the ``nearest`` samples of its
    chart weighted by the inverse square of their distance.

    ``values`` is ``(S, ...)``; the answer is ``(N, ...)`` for the ``N`` texels at ``pixel`` in
    ``chart``. A texel on a sample takes its value.
    """
    values = np.asarray(values, dtype=np.float64)
    out = np.zeros((len(pixel),) + values.shape[1:])
    for index in np.unique(chart):
        texels = np.nonzero(chart == index)[0]
        samples = np.nonzero(sample_chart == index)[0]
        if not len(samples):
            raise ValueError('chart %d has no sample' % int(index))
        count = min(int(nearest), len(samples))
        where = sample_pixel[samples][None, :, :]
        # The texels are taken a block at a time: all of them against all the samples of a large chart is
        # texels times samples distances, tens of gigabytes for a chart of a million texels.
        block = max(1, DISTANCE_BLOCK // len(samples))
        for start in range(0, len(texels), block):
            part = texels[start:start + block]
            distance = np.linalg.norm(pixel[part][:, None, :] - where, axis=2)
            order = np.argpartition(distance, count - 1, axis=1)[:, :count] if count < len(samples) \
                else np.broadcast_to(np.arange(count), (len(part), count))
            near = np.take_along_axis(distance, order, axis=1)
            weight = 1.0 / (near ** 2 + 1e-6)
            weight /= weight.sum(axis=1, keepdims=True)
            out[part] = np.einsum('nk,nk...->n...', weight, values[samples[order]])
    return out


# --- the model ---------------------------------------------------------------------------

def fit_directional(vector: np.ndarray, irradiance: np.ndarray,
                    normals: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The directional lightmap's terms of the light a texel receives, as ``(ambient, direction, directional)``.

    ``vector`` is ``(N, 3 colours, 3 axes)`` the irradiance vector, ``irradiance`` ``(N, 3)`` the
    irradiance on the surface's own ``normals`` ``(N, 3)``. The direction is the luminance-weighted
    vector, normalised (straight up, with no directional light, where it is zero); the directional
    colour is each colour's vector along it, never below zero; the ambient is the irradiance on the
    normal less the directional term there, never below zero.
    """
    vector = np.asarray(vector, dtype=np.float64)
    irradiance = np.asarray(irradiance, dtype=np.float64)
    normals = np.asarray(normals, dtype=np.float64)
    weighted = np.einsum('c,nca->na', LUMINANCE, vector)
    length = np.linalg.norm(weighted, axis=1, keepdims=True)
    strong = length[:, 0] > 1e-9
    direction = np.where(strong[:, None], weighted / np.maximum(length, 1e-9), UP[None, :])
    directional = np.where(strong[:, None], np.maximum(np.einsum('nca,na->nc', vector, direction), 0.0), 0.0)
    cosine = np.maximum(np.einsum('na,na->n', normals, direction), 0.0)
    ambient = np.maximum(irradiance - directional * cosine[:, None], 0.0)
    return ambient, direction, directional
