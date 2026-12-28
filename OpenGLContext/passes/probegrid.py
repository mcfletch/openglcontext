"""The arithmetic of a light-probe grid: spherical harmonics, layout, weights, visibility, schedule.

A grid of probes lights the things that move. Each probe holds the light arriving at its point as
nine spherical-harmonic coefficients of RGB (bands 0 to 2, 27 numbers), already convolved with the
cosine lobe, so a probe answers ``E(n) / pi`` for a surface normal ``n`` in one dot product with the
nine basis values. Each probe may also hold a visibility record: the mean distance and the mean
squared distance to the nearest surface in every direction, folded onto an 8 x 8 octahedral tile
(Majercik et al., "Dynamic Diffuse Global Illumination with Ray-Traced Irradiance Fields", JCGT
2019). A receiver blends the probes around it by position, and a Chebyshev bound on that record
takes a probe on the far side of a wall out of the blend.

This module has no GL. ``shaders/_probegrid_inc.glsl`` is the same arithmetic for the shaders, and
``tests/unit/passes/test_probegrid_glsl.py`` holds the two together.

* :func:`project_cube` turns a captured cube of radiance into coefficients, weighting each texel by
  the solid angle it covers exactly; :func:`irradiance_coefficients` convolves them with the cosine
  lobe (Ramamoorthi and Hanrahan, "An Efficient Representation for Irradiance Environment Maps",
  SIGGRAPH 2001); :func:`evaluate` reads the irradiance for a normal.
* :class:`ProbeLayout` places the probes in a box and finds the probes around a point: eight
  with trilinear weights, or four with tetrahedral ones.
* :func:`project_visibility`, :func:`visibility_tile` and :func:`visibility_lookup` make and read the
  distance records; :func:`chebyshev_visibility` is the weight they give a probe.
* :func:`sample_irradiance` is the whole lookup, the reference the shader is held to.
* :class:`ProbeSchedule` says which probes to capture in a frame.
"""
from __future__ import annotations

import functools
import math
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import lightmapbake, normalcoding
from OpenGLContext.scenegraph import imagebasedlight

__all__ = [
    'BAND_FACTORS', 'DEFAULT_BIAS', 'DC_SCALE', 'MODES', 'TILE', 'TILE_INTERIOR',
    'LUMINANCE', 'ProbeLayout', 'ProbeSchedule',
    'bake_capture', 'buried_probes', 'chebyshev_visibility', 'cube_directions', 'evaluate', 'irradiance_coefficients',
    'project_cube',
    'depth_to_distance', 'project_visibility', 'sample_irradiance', 'sh_basis', 'sh_volume',
    'specular_normalisation', 'texel_solid_angles', 'visibility_atlas', 'visibility_lookup', 'visibility_tile',
    'visibility_weights',
]

#: Texels on a side of a probe's visibility tile, the one-texel border included.
TILE = 8

#: Texels on a side of the octahedral map inside the border.
TILE_INTERIOR = TILE - 2

#: The cosine lobe's weight on each coefficient, divided by pi: bands 0, 1 and 2 are
#: ``pi``, ``2 pi / 3`` and ``pi / 4`` (Ramamoorthi and Hanrahan).
BAND_FACTORS = np.array([1.0, 2.0 / 3.0, 2.0 / 3.0, 2.0 / 3.0, 0.25, 0.25, 0.25, 0.25, 0.25])

#: The first coefficient of a radiance that is one everywhere: ``sqrt(4 pi)``.
DC_SCALE = math.sqrt(4.0 * math.pi)

#: How far a receiver is moved along its normal before it looks the grid up, in the grid's units.
DEFAULT_BIAS = 0.2

#: How much each of red, green and blue counts toward a colour's luminance (Rec. 709).
LUMINANCE = np.array([0.2126, 0.7152, 0.0722])

#: The ways to blend probes: eight trilinear, or four tetrahedral.
MODES = ('trilinear', 'tetrahedral')

#: The exponent of the cosine a visibility texel gathers distances with.
_VISIBILITY_POWER = 50.0

#: The least weight a probe keeps after its visibility test, so a receiver every probe is hidden
#: from still blends them by position rather than dividing by nothing.
_WEIGHT_FLOOR = 1e-6

#: The probe diffuse luminance below which a reflection is not normalised.
_NORMALISATION_FLOOR = 1e-4

#: The weight a probe facing away from the surface's normal keeps, before the wrap shading.
_WRAP_FLOOR = 0.2

_SH_0 = 0.5 / math.sqrt(math.pi)
_SH_1 = math.sqrt(3.0 / (4.0 * math.pi))
_SH_2A = 0.5 * math.sqrt(15.0 / math.pi)
_SH_2B = 0.25 * math.sqrt(5.0 / math.pi)
_SH_2C = 0.25 * math.sqrt(15.0 / math.pi)


def sh_basis(directions: np.ndarray) -> np.ndarray:
    """The nine real spherical-harmonic functions at each unit direction: ``(..., 3)`` to ``(..., 9)``.

    Ordered 1, y, z, x, xy, yz, 3 z^2 - 1, xz, x^2 - y^2, as :mod:`~OpenGLContext.scenegraph.imagebasedlight` orders
    them.
    """
    d = np.asarray(directions, dtype='d')
    x, y, z = d[..., 0], d[..., 1], d[..., 2]
    basis: np.ndarray = np.stack([
        np.full_like(x, _SH_0), _SH_1 * y, _SH_1 * z, _SH_1 * x,
        _SH_2A * x * y, _SH_2A * y * z, _SH_2B * (3.0 * z * z - 1.0), _SH_2A * x * z, _SH_2C * (x * x - y * y),
    ], axis=-1)
    return basis


def texel_solid_angles(size: int) -> np.ndarray:
    """The solid angle in steradians each texel of a ``size`` by ``size`` cube face covers, exactly.

    The same for every face. The six faces' angles sum to ``4 pi``, which a weighting by the
    texel-centre's differential (``1 / (1 + u^2 + v^2)^1.5``) misses by a fraction of a per cent.
    """
    edges = np.linspace(-1.0, 1.0, int(size) + 1)
    u, v = np.meshgrid(edges, edges)
    # the area of the sphere under a corner patch of the cube face (Manne's formula)
    area = np.arctan2(u * v, np.sqrt(u * u + v * v + 1.0))
    angles: np.ndarray = area[1:, 1:] - area[:-1, 1:] - area[1:, :-1] + area[:-1, :-1]
    return angles


@functools.lru_cache(maxsize=8)
def cube_directions(size: int) -> np.ndarray:
    """The unit direction at the centre of each texel of a cube, ``(6, size, size, 3)``, faces in GL order.

    The array is shared by every call with the size and is read-only.
    """
    found = np.stack([imagebasedlight.face_directions(face, int(size)) for face in range(6)])
    found.setflags(write=False)
    return found


class _CaptureTables(NamedTuple):
    """What a capture of one size is projected with: nothing in it depends on the capture's texels."""

    #: Each texel's nine spherical-harmonic basis values times its solid angle, ``(6 N N, 9)``.
    basis: np.ndarray


@functools.lru_cache(maxsize=4)
def _capture_tables(size: int) -> _CaptureTables:
    """The tables a cube ``size`` texels on a side is projected with, made once for the size."""
    directions = cube_directions(size).reshape(-1, 3)
    angles = np.broadcast_to(texel_solid_angles(size), (6, size, size)).reshape(-1)
    basis = sh_basis(directions) * angles[:, None]
    basis.setflags(write=False)
    return _CaptureTables(basis)


def project_cube(faces: np.ndarray) -> np.ndarray:
    """Nine RGB spherical-harmonic coefficients of the radiance a cube of ``(6, N, N, 3)`` texels holds.

    Each texel counts for the solid angle it covers. The result is the radiance's own expansion;
    :func:`irradiance_coefficients` is what a probe stores.
    """
    values = np.asarray(faces, dtype='d')[..., :3]
    # einsum and not a matrix product: a product this large is split across BLAS threads, which then spin for a tenth of
    # a second after it and keep every core busy for as long as captures keep arriving.
    found: np.ndarray = np.einsum('ni,nj->ij', _capture_tables(values.shape[1]).basis, values.reshape(-1, 3),
                                  optimize=False)
    return found


def irradiance_coefficients(radiance: np.ndarray) -> np.ndarray:
    """``radiance`` coefficients convolved with the cosine lobe and divided by pi: what a probe stores.

    :func:`evaluate` of the result is ``E(n) / pi``, the figure a surface multiplies by its albedo.
    """
    scaled: np.ndarray = np.asarray(radiance, dtype='d') * BAND_FACTORS[:, None]
    return scaled


def evaluate(coefficients: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """The stored irradiance at each normal, from one probe ``(9, 3)`` or one probe a normal ``(N, 9, 3)``.

    Truncating to three bands rings below zero beside a bright patch, so the answer is clamped at zero.
    """
    basis = sh_basis(normals)
    c = np.asarray(coefficients, dtype='d')
    found = np.einsum('...i,ic->...c', basis, c) if c.ndim == 2 else np.einsum('...i,...ic->...c', basis, c)
    clamped: np.ndarray = np.maximum(found, 0.0)
    return clamped


class ProbeLayout:
    """Where a box's probes are, and which of them a point is blended from.

    ``center`` and ``size`` are the box in the world; ``counts`` is how many probes lie along each
    axis. The probes sit on the box's faces, ``size / (count - 1)`` apart, and an axis with one probe
    puts it at the centre. Probe ``(i, j, k)`` is number ``i + nx * (j + ny * k)``. ``margin`` is how
    far in metres past the box the grid still lights fully, before its coverage fades.
    """

    def __init__(self, center: Sequence[float], size: Sequence[float], counts: Sequence[int],
                 margin: float = 0.0) -> None:
        self.margin = float(margin)
        if not (math.isfinite(self.margin) and self.margin >= 0.0):
            raise ValueError('a probe grid\'s margin is a distance of 0 or more, not %r' % (margin,))
        self.counts = (int(counts[0]), int(counts[1]), int(counts[2]))
        if min(self.counts) < 1:
            raise ValueError('a probe grid has at least one probe along each axis, not %r' % (tuple(counts),))
        self.center = np.asarray(center, dtype='d')
        self.size = np.asarray(size, dtype='d')
        if self.size.shape != (3,) or self.center.shape != (3,) or not np.all(self.size >= 0.0):
            raise ValueError('a probe grid has a centre and a size of three numbers, the size not negative: %r, %r'
                             % (tuple(center), tuple(size)))
        counts_array = np.array(self.counts, dtype='d')
        multiple = counts_array > 1
        self.spacing = np.where(multiple, self.size / np.maximum(counts_array - 1.0, 1.0), 0.0)
        #: The position of probe 0, and of the last probe.
        self.minimum = np.where(multiple, self.center - 0.5 * self.size, self.center)
        self.maximum = self.minimum + self.spacing * (counts_array - 1.0)

    @property
    def count(self) -> int:
        """How many probes the grid has."""
        return self.counts[0] * self.counts[1] * self.counts[2]

    @property
    def box_minimum(self) -> np.ndarray:
        """The corner of the box the grid covers with the least coordinates: the probes' box and the margin."""
        return np.asarray(self.center - 0.5 * self.size - self.margin)

    @property
    def box_maximum(self) -> np.ndarray:
        """The corner of the box the grid covers with the greatest coordinates: the probes' box and the margin."""
        return np.asarray(self.center + 0.5 * self.size + self.margin)

    @property
    def fade(self) -> float:
        """How far outside the box the grid's coverage runs out: one probe spacing, or half the box for a single probe.
        """
        widest = float(self.spacing.max())
        return widest if widest > 0.0 else max(0.5 * float(self.size.max()), 1e-3)

    def coverage(self, points: np.ndarray) -> np.ndarray:
        """How far the grid lights each point: one inside the box, easing to nought over :attr:`fade` outside it."""
        p = np.atleast_2d(np.asarray(points, dtype='d'))
        outside = np.maximum(np.maximum(self.box_minimum - p, p - self.box_maximum), 0.0)
        t = np.clip(np.linalg.norm(outside, axis=1) / self.fade, 0.0, 1.0)
        return np.asarray(1.0 - t * t * (3.0 - 2.0 * t))

    def index(self, i: int, j: int, k: int) -> int:
        """The number of probe ``(i, j, k)``."""
        return int(i) + self.counts[0] * (int(j) + self.counts[1] * int(k))

    def positions(self) -> np.ndarray:
        """Every probe's position, ``(count, 3)``, in probe order."""
        nx, ny, nz = self.counts
        z, y, x = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing='ij')
        cells = np.stack([x, y, z], axis=-1).reshape(-1, 3)
        return np.asarray(self.minimum + cells * self.spacing)

    def _cells(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The probe cell each point is in and where in it, clamped to the box: ``(P, 3)`` integers and fractions."""
        p = np.atleast_2d(np.asarray(points, dtype='d'))
        counts = np.array(self.counts)
        with np.errstate(divide='ignore', invalid='ignore'):
            g = np.where(self.spacing > 0.0, (p - self.minimum) / np.where(self.spacing > 0.0, self.spacing, 1.0), 0.0)
        g = np.clip(g, 0.0, counts - 1.0)
        base = np.clip(np.floor(g).astype(int), 0, np.maximum(counts - 2, 0))
        return base, g - base

    def _flat(self, cells: np.ndarray) -> np.ndarray:
        nx, ny, _nz = self.counts
        flat: np.ndarray = cells[..., 0] + nx * (cells[..., 1] + ny * cells[..., 2])
        return flat

    def trilinear(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The eight probes around each point and their weights: ``(P, 8)`` indices, ``(P, 8)`` weights.

        Corner ``c`` is the base probe plus ``(c & 1, c >> 1 & 1, c >> 2 & 1)`` cells. A point outside the box takes the
        boundary probes alone.
        """
        base, f = self._cells(points)
        step = (np.array(self.counts) > 1).astype(int)
        indices = []
        weights = []
        for corner in range(8):
            bits = np.array([corner & 1, corner >> 1 & 1, corner >> 2 & 1])
            indices.append(self._flat(base + bits * step))
            weights.append(np.prod(np.where(bits == 1, f, 1.0 - f), axis=1))
        return np.stack(indices, axis=1), np.stack(weights, axis=1)

    def tetrahedral(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The four probes of the tetrahedron around each point and their weights: ``(P, 4)`` and ``(P, 4)``.

        The cell is cut into six tetrahedra along the cube's diagonal; the point's is the path from the
        base corner along its axes in order of falling fraction, to the opposite corner.
        """
        base, f = self._cells(points)
        step = (np.array(self.counts) > 1).astype(int)
        rows = np.arange(len(base))
        order = np.argsort(-f, axis=1, kind='stable')
        fractions = np.take_along_axis(f, order, axis=1)
        corner = base.copy()
        indices = [self._flat(corner)]
        for rank in range(2):
            corner = corner.copy()
            corner[rows, order[:, rank]] += step[order[:, rank]]
            indices.append(self._flat(corner))
        indices.append(self._flat(base + step))
        weights = np.stack([1.0 - fractions[:, 0], fractions[:, 0] - fractions[:, 1],
                            fractions[:, 1] - fractions[:, 2], fractions[:, 2]], axis=1)
        return np.stack(indices, axis=1), weights


def chebyshev_visibility(distance: np.ndarray, mean: np.ndarray, mean_squared: np.ndarray) -> np.ndarray:
    """The share of a probe a receiver at ``distance`` from it can see, by Chebyshev's inequality.

    ``mean`` and ``mean_squared`` are the probe's record in the direction of the receiver. A receiver
    no farther than the mean distance is fully visible; beyond it the bound is
    ``variance / (variance + (distance - mean)^2)``, which is nought for a wall of no spread.
    """
    d = np.asarray(distance, dtype='d')
    m = np.asarray(mean, dtype='d')
    variance = np.abs(np.asarray(mean_squared, dtype='d') - m * m)
    gap = np.maximum(d - m, 0.0)
    denominator = variance + gap * gap
    with np.errstate(divide='ignore', invalid='ignore'):
        bound = np.where(denominator > 0.0, variance / np.where(denominator > 0.0, denominator, 1.0), 1.0)
    visible: np.ndarray = np.where(d <= m, 1.0, bound)
    return visible


def _tile_directions() -> np.ndarray:
    """The unit direction at the centre of each interior texel of a visibility tile, ``(6, 6, 3)`` by ``[row, column]``.
    """
    centres = (np.arange(TILE_INTERIOR) + 0.5) / TILE_INTERIOR * 2.0 - 1.0
    x, y = np.meshgrid(centres, centres)
    return np.asarray(normalcoding.decode(np.stack([x, y], axis=-1).reshape(-1, 2))).reshape(
        TILE_INTERIOR, TILE_INTERIOR, 3
    )


@functools.lru_cache(maxsize=8)
def visibility_weights(size: int) -> np.ndarray:
    """The weight of each texel of a cube of ``size`` texels a face in each texel of a visibility record, ``(36, 6 *
    size * size)``.

    Solid angle times the cosine to the power 50 between the texel's direction and the record texel's; made once for
    a size, and not writable, since every probe of that size shares it.
    """
    directions = cube_directions(size).reshape(-1, 3)
    angles = np.broadcast_to(texel_solid_angles(size), (6, size, size)).reshape(-1)
    tile = _tile_directions().reshape(-1, 3)
    weights: np.ndarray = np.maximum(tile @ directions.T, 0.0) ** _VISIBILITY_POWER * angles
    weights /= weights.sum(axis=1, keepdims=True)
    weights.flags.writeable = False
    return weights


def project_visibility(distances: np.ndarray) -> np.ndarray:
    """A probe's visibility record from the distance to the nearest surface along each texel of a cube.

    ``distances`` is ``(6, N, N)``. Returns ``(6, 6, 2)`` by ``[row, column]``: each octahedral texel
    holds the mean distance and the mean squared distance of the cube's texels around its direction,
    weighted by solid angle and by the cosine to the power 50 (:func:`visibility_weights`).
    """
    values = np.asarray(distances, dtype='d')
    flat = values.reshape(-1)
    weights = visibility_weights(values.shape[1])
    # einsum and not a matrix product, as in project_cube: a product of this size is split across BLAS threads
    mean = np.einsum('ij,j->i', weights, flat, optimize=False)
    second = np.einsum('ij,j->i', weights, flat * flat, optimize=False)
    return np.stack([mean, second], axis=-1).reshape(TILE_INTERIOR, TILE_INTERIOR, 2)


def visibility_tile(interior: np.ndarray) -> np.ndarray:
    """An 8 x 8 tile from the 6 x 6 ``[row, column]`` record: a border one texel wide around it.

    The border holds the texels across the octahedron's fold, so a bilinear read at the edge of the
    map blends the directions that are neighbours on the sphere.
    """
    inner = np.asarray(interior, dtype='d')
    n = TILE_INTERIOR
    if inner.shape[:2] != (n, n):
        raise ValueError('a visibility record is %d by %d texels, not %r' % (n, n, inner.shape[:2]))
    tile = np.zeros((TILE, TILE) + inner.shape[2:])
    tile[1:-1, 1:-1] = inner
    tile[1:-1, 0] = inner[::-1, 0]
    tile[1:-1, -1] = inner[::-1, -1]
    tile[0, 1:-1] = inner[0, ::-1]
    tile[-1, 1:-1] = inner[-1, ::-1]
    tile[0, 0] = inner[-1, -1]
    tile[-1, -1] = inner[0, 0]
    tile[0, -1] = inner[-1, 0]
    tile[-1, 0] = inner[0, -1]
    return tile


def visibility_lookup(tiles: np.ndarray, directions: np.ndarray) -> np.ndarray:
    """A visibility record read bilinearly in each direction: ``(..., 2)`` for ``(..., 3)`` directions.

    ``tiles`` is one 8 x 8 tile for every direction, or one tile a direction.
    """
    d = np.asarray(directions, dtype='d')
    lead = d.shape[:-1]
    flat = d.reshape(-1, 3)
    table = np.broadcast_to(np.asarray(tiles, dtype='d'), lead + (TILE, TILE, 2)).reshape(-1, TILE, TILE, 2)
    code = np.asarray(normalcoding.encode(flat))
    # texel coordinates of the code in the tile: the interior spans pixels 1 to 7
    p = 1.0 + (code * 0.5 + 0.5) * TILE_INTERIOR - 0.5
    low = np.floor(p).astype(int)
    f = p - low
    rows = np.arange(len(flat))
    found = np.zeros((len(flat), 2))
    for dy in (0, 1):
        for dx in (0, 1):
            column = np.clip(low[:, 0] + dx, 0, TILE - 1)
            row = np.clip(low[:, 1] + dy, 0, TILE - 1)
            weight = (f[:, 0] if dx else 1.0 - f[:, 0]) * (f[:, 1] if dy else 1.0 - f[:, 1])
            found += weight[:, None] * table[rows, row, column]
    return found.reshape(lead + (2,))


def sample_irradiance(layout: ProbeLayout, coefficients: np.ndarray, visibility: Optional[np.ndarray],
                      points: np.ndarray, normals: np.ndarray, mode: str = 'trilinear',
                      bias: float = DEFAULT_BIAS) -> np.ndarray:
    """The grid's ``E(n) / pi`` at each point for a surface facing each normal: ``(P, 3)``.

    ``coefficients`` are the probes' stored irradiance, ``(count, 9, 3)``; ``visibility`` their 8 x 8
    tiles, ``(count, 8, 8, 2)``, or None for a blend by position alone. The point is first moved
    ``bias`` along its normal. Each probe around it is weighted by its position, by how far it
    faces the normal (the wrap weight, ``((cos + 1) / 2)^2 + 0.2``), and by the cube of its
    Chebyshev visibility; the answer is the weighted mean.
    """
    if mode not in MODES:
        raise ValueError('the blend mode is one of %r, not %r' % (MODES, mode))
    n = np.atleast_2d(np.asarray(normals, dtype='d'))
    biased = np.atleast_2d(np.asarray(points, dtype='d')) + n * float(bias)
    indices, spatial = layout.trilinear(biased) if mode == 'trilinear' else layout.tetrahedral(biased)
    to_receiver = biased[:, None, :] - layout.positions()[indices]
    distance = np.linalg.norm(to_receiver, axis=-1)
    direction = np.where(distance[..., None] > 1e-9, to_receiver / np.maximum(distance[..., None], 1e-9),
                         np.array([0.0, 0.0, 1.0]))
    facing = np.einsum('pkc,pc->pk', -direction, n)
    weights = spatial * (((facing + 1.0) * 0.5) ** 2 + _WRAP_FLOOR)
    if visibility is not None:
        record = visibility_lookup(np.asarray(visibility)[indices], direction)
        seen = chebyshev_visibility(distance, record[..., 0], record[..., 1])
        weights = weights * np.maximum(seen ** 3, _WEIGHT_FLOOR)
    stored = np.asarray(coefficients, dtype='d')
    total = np.zeros((len(n), 3))
    for k in range(indices.shape[1]):
        total += weights[:, k:k + 1] * evaluate(stored[indices[:, k]], n)
    answer: np.ndarray = total / weights.sum(axis=1, keepdims=True)
    return answer


def depth_to_distance(depths: np.ndarray, near: float, far: float, cap: Optional[float] = None) -> np.ndarray:
    """Distances along each texel's ray from the 0 to 1 window depths of a 90 degree capture, ``(6, N, N)``.

    ``near`` and ``far`` are the planes the capture's perspective projection was made with. The depth
    along the view is turned into the distance by the length of the texel's ray through a unit square at
    that depth. A texel nothing was drawn at (depth 1) and any distance beyond ``cap`` are ``cap``.
    """
    d = np.asarray(depths, dtype='d')
    size = d.shape[-1]
    ndc = 2.0 * d - 1.0
    along_view = 2.0 * far * near / ((far + near) - ndc * (far - near))
    t = (np.arange(size) + 0.5) / size * 2.0 - 1.0
    u, v = np.meshgrid(t, t)
    distance = along_view * np.sqrt(1.0 + u * u + v * v)
    if cap is not None:
        distance = np.where(d >= 1.0, float(cap), np.minimum(distance, float(cap)))
    return np.asarray(distance)


def bake_capture(radiance: np.ndarray, distances: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """One probe from a capture: ``(coefficients (9, 3), tile (8, 8, 2))``.

    ``radiance`` is the cube's ``(6, N, N, 3)`` linear radiance and ``distances`` the ``(6, N, N)`` distance to what
    each texel shows. The coefficients are what :func:`evaluate` reads and the tile what
    :func:`visibility_lookup` reads.
    """
    colours = np.asarray(radiance, dtype='d')
    metres = np.asarray(distances, dtype='d')
    if colours.shape[:3] != metres.shape:
        raise ValueError('a capture has radiance of shape (6, N, N, 3) and distances of shape (6, N, N), not %r and %r'
                         % (colours.shape, metres.shape))
    return (irradiance_coefficients(project_cube(colours)),
            visibility_tile(project_visibility(metres)))


def specular_normalisation(grid_along: np.ndarray, probe_along: np.ndarray, coverage: Any = 1.0,
                           direct: Optional[np.ndarray] = None) -> np.ndarray:
    """The factor a probe's reflection is scaled by where a grid knows the light along the reflected ray, RGB.

    The ratio of the grid's light from that direction to the probe's own, channel by channel, held between 0 and
    1, eased in by ``coverage``: a floor in a closed room stops reflecting the sky its probe was captured under,
    and takes the colour of what is there. A channel the probe holds no light in is left as it is. ``direct`` is
    the light the point and spot lights give the point, as E / pi like the grid's: the probes do not see those
    lights, and a room lit by them (the glowing shapes of ``lights.emissive`` among them) is as bright as the
    light they give. ``grid_along``, ``probe_along`` and ``direct`` are ``(..., 3)``.
    """
    grid = np.asarray(grid_along, dtype='d')
    if direct is not None:
        grid = grid + np.asarray(direct, dtype='d')
    probe = np.asarray(probe_along, dtype='d')
    ratio = np.where(probe > _NORMALISATION_FLOOR, np.clip(grid / np.maximum(probe, _NORMALISATION_FLOOR), 0.0, 1.0),
                     1.0)
    return np.asarray(1.0 + np.asarray(coverage, dtype='d')[..., None] * (ratio - 1.0))


def sh_volume(layout: ProbeLayout, coefficients: np.ndarray) -> np.ndarray:
    """The probes' coefficients as the 3D texture the shader reads: half floats, ``(9 nz, ny, nx, 3)``.

    Probe ``(i, j, k)`` coefficient ``n`` is the texel at ``(i, j, 9 k + n)``.
    """
    nx, ny, nz = layout.counts
    grid = np.asarray(coefficients, dtype='d').reshape(nz, ny, nx, 9, 3)
    return grid.transpose(0, 3, 1, 2, 4).reshape(nz * 9, ny, nx, 3).astype('e')


def visibility_atlas(layout: ProbeLayout, tiles: np.ndarray) -> np.ndarray:
    """The probes' 8 x 8 tiles as the 2D texture the shader reads: half floats, ``(8 ny nz, 8 nx, 2)``.

    Probe ``(i, j, k)``'s tile starts at the texel ``(8 i, 8 (j + ny k))``.
    """
    nx, ny, nz = layout.counts
    grid = np.asarray(tiles, dtype='d').reshape(nz, ny, nx, TILE, TILE, 2)
    return grid.transpose(0, 1, 3, 2, 4, 5).reshape(nz * ny * TILE, nx * TILE, 2).astype('e')


class ProbeSchedule:
    """Which probes to capture in a frame, nearest to the camera and the dynamic lights first. No GL.

    Every probe is wanted at the start. :meth:`batch` answers the nearest ``per_frame`` wanted probes
    and counts them captured; :meth:`request` and :meth:`request_near` want some again (a light
    moved, a door opened); with ``max_age`` a probe not captured for that many batches is wanted
    again by itself, which keeps a world with moving things refreshed a few probes at a time.
    """

    def __init__(self, positions: np.ndarray, per_frame: int, max_age: Optional[int] = None) -> None:
        if int(per_frame) < 1:
            raise ValueError('a frame captures at least one probe, not %r' % (per_frame,))
        self.positions = np.asarray(positions, dtype='d').reshape(-1, 3)
        self.per_frame = int(per_frame)
        self.max_age = None if max_age is None else max(1, int(max_age))
        count = len(self.positions)
        self._dirty = np.ones(count, dtype=bool)
        self._age = np.zeros(count, dtype=np.int64)

    def __len__(self) -> int:
        return len(self.positions)

    def _wanted(self) -> np.ndarray:
        wanted: np.ndarray = self._dirty.copy()
        if self.max_age is not None:
            wanted |= self._age >= self.max_age
        return wanted

    @property
    def pending(self) -> int:
        """How many probes want a capture now."""
        return int(self._wanted().sum())

    def request(self, indices: Optional[Iterable[int]] = None) -> None:
        """Want the probes ``indices`` captured again, or every probe."""
        if indices is None:
            self._dirty[:] = True
            return
        for index in indices:
            self._dirty[int(index)] = True

    def request_near(self, point: Sequence[float], radius: float) -> None:
        """Want every probe within ``radius`` of ``point`` captured again."""
        if not len(self.positions):
            return
        near = np.linalg.norm(self.positions - np.asarray(point, dtype='d'), axis=1) <= float(radius)
        self._dirty |= near

    def captured(self, indices: Iterable[int]) -> None:
        """Count the probes ``indices`` captured, as a batch counts the ones it answers."""
        for index in indices:
            self._dirty[int(index)] = False
            self._age[int(index)] = 0

    def batch(self, camera: Sequence[float], lights: Sequence[Sequence[float]] = (),
              limit: Optional[int] = None) -> list[int]:
        """The probes to capture this frame, nearest first, and the frame counted.

        Nearness is the distance to the camera or to the nearest of ``lights``, whichever is less;
        equal distances go to the lower index; probes wanted by :meth:`request` and probes not yet captured
        come before those only due again by their age. No more than ``per_frame`` are answered, or ``limit``
        where that is fewer, and each is counted captured.
        """
        self._age += 1
        count = self.per_frame if limit is None else max(1, min(self.per_frame, int(limit)))
        wanted = np.flatnonzero(self._wanted())
        if not len(wanted):
            return []
        sources = np.atleast_2d(np.asarray([camera, *lights], dtype='d'))
        points = self.positions[wanted]
        nearest = np.min(np.linalg.norm(points[:, None, :] - sources[None, :, :], axis=2), axis=1)
        # A probe asked for (never captured, or a light moved by it) comes before one that is only due again by its age.
        asked = ~self._dirty[wanted]
        chosen = wanted[np.lexsort((wanted, nearest, asked))[:count]]
        self._dirty[chosen] = False
        self._age[chosen] = 0
        return [int(i) for i in chosen]


#: The directions :func:`buried_probes` casts from each probe: the six axes and the eight diagonals.
BURIAL_DIRECTIONS = np.array([d for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
                             + [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], dtype='d')
BURIAL_DIRECTIONS /= np.linalg.norm(BURIAL_DIRECTIONS, axis=1, keepdims=True)

#: The share of :data:`BURIAL_DIRECTIONS` whose first surface is seen from behind that makes a probe buried.
BURIED_SHARE = 0.5


def buried_probes(positions: np.ndarray, triangles: np.ndarray, facing: np.ndarray, reach: float) -> np.ndarray:
    """Which of the probes at ``positions`` ``(P, 3)`` stand inside a solid: ``(P,)`` booleans.

    A ray is cast from each probe along each of :data:`BURIAL_DIRECTIONS`, out to ``reach``; a probe is buried where at
    least :data:`BURIED_SHARE` of them meet the back of a triangle first. ``triangles`` ``(T, 3, 3)`` and ``facing``
    ``(T, 3)`` are the scene's, as :func:`~OpenGLContext.passes.lightmapcapture.scene_solids` makes them. The capture of
    a probe inside a wall sees the world behind the wall through the wall's culled back faces, and the surfaces beside
    the wall would take that light. A triangle with a ``facing`` of nought is never met from behind.
    """
    points = np.asarray(positions, dtype='d').reshape(-1, 3)
    if not len(points) or not len(triangles):
        return np.zeros(len(points), dtype=bool)
    count = len(BURIAL_DIRECTIONS)
    behind = lightmapbake.buried_points(np.repeat(points, count, axis=0), np.tile(BURIAL_DIRECTIONS, (len(points), 1)),
                                        triangles, facing, float(reach), bias=0.0)
    found: np.ndarray = behind.reshape(len(points), count).mean(axis=1) >= BURIED_SHARE
    return found

