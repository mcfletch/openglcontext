"""Things standing in a world that something can run into.

A world has more in it than ground, road and trees: boulders on the verge, a
car that broke down, a fence, whatever a game puts in the way. What they have
in common is that they are *placed* -- a mesh and a body at one spot, neither of
which moves -- and that is the part an engine can own. :class:`Prop` is that:
what kind of thing it is, where it stands, which way it faces, and how much room
it takes up, so a viewer can draw it and a physics world can collide with it
without either having to look at the other's copy.

What each one *looks like* is art, and the toolkit ships none. The exception is
the kind a landscape supplies for free: :func:`rock_mesh` grows a boulder out of
a subdivided icosahedron and weathers it in its vertex colours, so a world can
be strewn with mossy stone without an asset pipeline.

Where a prop belongs is authoring, and lives in
``OpenGLContext_editor.bake.props``; standing them up in a physics world is
:mod:`OpenGLContext.physics.props`.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from collections.abc import Sequence
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.loaders.documentvalues import DocumentValues, JSONObject, require_text
from OpenGLContext.loaders.gltf.meshes import estimate_normals
from OpenGLContext.scenegraph import natural
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.appearance import Appearance

log = logging.getLogger(__name__)

__all__ = ['Prop', 'RockProfile', 'rock_mesh', 'rock_material', 'SHAPES',
           'props_table', 'props_from_table']

#: What a prop's ``radius`` and ``height`` describe, for the physics world that
#: has to stand a body up from them. See :class:`Prop`.
SHAPES = frozenset(('box', 'dome'))

#: Weathered granite at its lightest: grey, faintly warm, entirely rough, and
#: not a metal. Dark, because a boulder is -- a stone quoted at the reflectance
#: of a paving slab is the brightest thing in a landscape and reads as a
#: polystyrene prop. The per-vertex colours :func:`rock_mesh` writes take the
#: rest of the stone down from here.
ROCK_ALBEDO = (0.085, 0.082, 0.076)
ROCK_ROUGHNESS = 0.92

#: What moss leaves of the stone under it, per channel. Written as a multiplier
#: rather than a colour because vertex colours scale the material's base colour:
#: moss is darker than the rock it grows on, and much greener.
MOSS_TINT = (0.34, 0.92, 0.26)


@dataclass
class RockProfile:
    """The shape and weathering of a boulder.

    ``roughness`` is how far a vertex may move from the sphere it started as,
    as a fraction of the radius; ``facets`` how many times the icosahedron is
    subdivided. ``settled`` is how much of the bottom is pressed into the
    ground: a boulder that has been lying there for a few thousand years is not
    a ball resting on a point.

    ``scrapes`` is how many flat discs are pressed into the sphere before it is roughened,
    each flattening what lies under it and leaving the rest (see
    :func:`~OpenGLContext.scenegraph.natural.scrape`): a boulder of flat faces and edges
    where 0 leaves a lumpy ball.

    ``mottle`` is how far the stone's own colour varies over one boulder, as a
    fraction of it. ``moss`` is how thickly moss has taken hold where it grows,
    from bare stone at 0 to full cover at 1; where it grows comes off the rock's
    own shape, so a low figure is a wash of green over the same patches rather
    than a different pattern.
    """

    roughness: float = 0.32
    facets: int = 2
    settled: float = 0.34
    mottle: float = 0.34
    moss: float = 0.7
    scrapes: int = 8


def rock_material() -> PhysicalMaterial:
    """What a boulder is made of."""
    return PhysicalMaterial(baseColor=ROCK_ALBEDO, metallic=0.0,
                       roughness=ROCK_ROUGHNESS)


def rock_mesh(radius: float = 1.0, seed: int = 0,
              profile: Optional[RockProfile] = None,
              material: Optional[PhysicalMaterial] = None) -> PBRMesh:
    """A boulder of about ``radius`` metres, with its base at y=0.

    A subdivided icosahedron with every vertex pushed in or out by a smooth
    function of where it is, then squashed and lifted so it sits on the ground
    rather than floating over it. ``seed`` picks which boulder; the same seed
    is always the same rock, so a world re-bakes to itself.

    It comes weathered: the vertex colours mottle the stone and grow moss over
    what faces the weather, so one boulder is not one flat grey. They multiply
    whatever ``material`` carries as its base colour, so a caller supplying its
    own stone gets its own colour weathered rather than overruled.
    """
    profile = profile or RockProfile()
    points, faces = _icosphere(max(int(profile.facets), 0))
    if profile.scrapes > 0:
        points = natural.scrape(np.random.default_rng(seed), points, int(profile.scrapes))
    points = points * _lumps(points, seed, profile.roughness)
    points[:, 1] *= 1.0 - min(max(profile.settled, 0.0), 0.9)
    points *= float(radius)
    points[:, 1] -= float(points[:, 1].min())
    return _mesh(points, faces, seed, profile,
                 material if material is not None else rock_material())


@dataclass(frozen=True)
class Prop:
    """One placed thing: what it is, where it stands, and how much room it takes.

    ``position`` is where its base sits, ``yaw`` its rotation about the vertical
    in radians and ``scale`` a uniform multiplier on the prototype. ``radius``
    and ``height`` are what it occupies once placed, in metres -- the numbers a
    physics world needs to stand a body up without being handed the geometry,
    and the numbers a scatter needs to keep two of them out of each other.

    ``shape`` is what those numbers describe. A ``box`` is a thing that stops
    you: a boulder, a barrier, a broken-down car, where what matters is that
    there is no way through. A ``dome`` is a thing you go *over* -- a stone
    lying in the grass, which is part of the ground rather than an obstacle in
    it, and which a block the size of it turns into a kerb across the hillside.
    A dome's collider is a sphere of ``radius`` sunk until its top is at
    ``height``; where ``height`` is more than twice ``radius`` the sphere rests
    on the ground and stands ``2 * radius`` tall.
    """

    kind: str
    position: Any
    yaw: float = 0.0
    scale: float = 1.0
    radius: float = 0.5
    height: float = 1.0
    shape: str = 'box'

    def __post_init__(self) -> None:
        if self.shape not in SHAPES:
            raise ValueError(
                "a prop is a %s, not a %r"
                % (' or a '.join(sorted(SHAPES)), self.shape))

    def __repr__(self) -> str:
        return 'Prop(%s at %s)' % (
            self.kind, ', '.join('%.1f' % v for v in self.position))

    @classmethod
    def of(cls, mesh: PBRMesh, kind: str, position: Any, yaw: float = 0.0,
           scale: float = 1.0, shape: str = 'box') -> 'Prop':
        """A prop measured from the mesh it is drawn as.

        The radius is taken across the widest of the two horizontal axes rather
        than as the diagonal: a body that encloses the mesh's corners is a body
        wider than anything a player can see, and a car stopping short of thin
        air is worse than one clipping a rock.
        """
        points = np.asarray(mesh.positions, dtype='d')
        wide = max(float(np.ptp(points[:, 0])), float(np.ptp(points[:, 2])))
        return cls(kind=kind, position=tuple(float(v) for v in position),
                   yaw=float(yaw), scale=float(scale),
                   radius=wide / 2.0 * float(scale),
                   height=float(np.ptp(points[:, 1])) * float(scale),
                   shape=shape)

    def to_json(self) -> dict[str, Any]:
        """This prop as a baked world carries it."""
        return {'kind': self.kind,
                'at': [round(float(v), 3) for v in self.position],
                'yaw': round(float(self.yaw), 4),
                'scale': round(float(self.scale), 4),
                'radius': round(float(self.radius), 4),
                'height': round(float(self.height), 4),
                'shape': self.shape}

    @classmethod
    def from_json(cls, record: JSONObject) -> 'Prop':
        """A prop read back out of a baked world; one with no ``kind`` is a
        :class:`~OpenGLContext.loaders.documentvalues.DocumentError`."""
        values = DocumentValues(logger=log)
        return cls(kind=require_text(record.get('kind'), 'prop kind'),
                   position=values.vector(record.get('at'), (0.0, 0.0, 0.0), 'prop at'),
                   yaw=values.number(record.get('yaw'), 0.0, 'prop yaw'),
                   scale=values.number(record.get('scale'), 1.0, 'prop scale', minimum=0.0),
                   radius=values.number(record.get('radius'), 0.5, 'prop radius',
                                        minimum=0.0),
                   height=values.number(record.get('height'), 1.0, 'prop height',
                                        minimum=0.0),
                   shape=values.choice(record.get('shape'), 'box', 'prop shape',
                                       _SHAPE_ORDER))


#: The shapes in the order a props table numbers them.
_SHAPE_ORDER = ('box', 'dome')


def props_table(props: Sequence[Prop]) -> bytes:
    """``props`` as one compressed NumPy ``.npz`` file.

    For a world that carries more props than is reasonable to write as JSON --
    the loose stone on a hillside is tens of thousands -- and whose tileset
    ``extras`` every reader parses. One row per prop: ``positions`` (N, 3),
    ``yaws``, ``scales``, ``radii`` and ``heights`` as float32, ``kinds`` the
    names and ``kind`` each prop's index into them, ``shape`` its index into
    ``box``, ``dome``. :func:`props_from_table` reads it back.
    """
    import io
    kinds = sorted({one.kind for one in props})
    number = {name: index for index, name in enumerate(kinds)}
    buffer = io.BytesIO()
    np.savez_compressed(
        buffer,
        kinds=np.asarray(kinds, dtype='U'),
        kind=np.asarray([number[one.kind] for one in props], dtype='i4'),
        shape=np.asarray([_SHAPE_ORDER.index(one.shape) for one in props],
                         dtype='i1'),
        positions=np.asarray([one.position for one in props],
                             dtype='f4').reshape(-1, 3),
        yaws=np.asarray([one.yaw for one in props], dtype='f4'),
        scales=np.asarray([one.scale for one in props], dtype='f4'),
        radii=np.asarray([one.radius for one in props], dtype='f4'),
        heights=np.asarray([one.height for one in props], dtype='f4'))
    return buffer.getvalue()


def props_from_table(data: bytes) -> list[Prop]:
    """The props a :func:`props_table` holds.

    Raises ``ValueError`` for bytes that are not such a table, or whose
    columns disagree about how many props there are.
    """
    import io
    import zipfile
    try:
        with np.load(io.BytesIO(data), allow_pickle=False) as table:
            columns = {name: table[name] for name in (
                'kinds', 'kind', 'shape', 'positions', 'yaws', 'scales',
                'radii', 'heights')}
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        raise ValueError('not a props table: %s' % (error,)) from error
    count = len(columns['kind'])
    if (columns['positions'].shape != (count, 3)
            or any(len(columns[name]) != count for name in (
                'shape', 'yaws', 'scales', 'radii', 'heights'))):
        raise ValueError('a props table whose columns disagree about how many '
                         'props it holds')
    kinds = [str(name) for name in columns['kinds']]
    if count and (int(columns['kind'].max()) >= len(kinds)
                  or int(columns['kind'].min()) < 0
                  or not set(np.unique(columns['shape'])) <= set(range(len(_SHAPE_ORDER)))):
        raise ValueError('a props table naming a kind or shape it does not have')
    positions = columns['positions'].astype('d')
    return [Prop(kind=kinds[int(k)], position=tuple(float(v) for v in at),
                 yaw=float(yaw), scale=float(scale), radius=float(radius),
                 height=float(height), shape=_SHAPE_ORDER[int(shape)])
            for k, at, yaw, scale, radius, height, shape in zip(
                columns['kind'], positions, columns['yaws'], columns['scales'],
                columns['radii'], columns['heights'], columns['shape'])]


#: The twelve vertices of an icosahedron, and the twenty faces over them.
_PHI = (1.0 + math.sqrt(5.0)) / 2.0
_CORNERS = np.array([
    (-1, _PHI, 0), (1, _PHI, 0), (-1, -_PHI, 0), (1, -_PHI, 0),
    (0, -1, _PHI), (0, 1, _PHI), (0, -1, -_PHI), (0, 1, -_PHI),
    (_PHI, 0, -1), (_PHI, 0, 1), (-_PHI, 0, -1), (-_PHI, 0, 1)], dtype='d')
_FACES = np.array([
    (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
    (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
    (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
    (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)], dtype=np.int64)


def _icosphere(facets: int) -> tuple[np.ndarray, np.ndarray]:
    """A unit sphere as a subdivided icosahedron: even facets, no poles."""
    points = list(_CORNERS / np.linalg.norm(_CORNERS, axis=1, keepdims=True))
    faces = [(int(a), int(b), int(c)) for a, b, c in _FACES]
    for _round in range(facets):
        middles: dict[tuple[int, int], int] = {}
        split = []
        for a, b, c in faces:
            ab = _between(points, middles, a, b)
            bc = _between(points, middles, b, c)
            ca = _between(points, middles, c, a)
            split += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = split
    return np.asarray(points, dtype='d'), np.asarray(faces, dtype=np.uint32)


def _between(points: list, middles: dict[tuple[int, int], int],
             a: int, b: int) -> int:
    """The index of the point halfway along an edge, made once per edge.

    Kept by edge rather than per face, or the two faces sharing an edge each
    make their own copy of its midpoint and the sphere comes apart at every
    seam.
    """
    key = (min(a, b), max(a, b))
    if key not in middles:
        point = points[a] + points[b]
        points.append(point / np.linalg.norm(point))
        middles[key] = len(points) - 1
    return middles[key]


def _noise(directions: np.ndarray, seed: int, octaves: int = 3,
           frequency: float = 2.1) -> np.ndarray:
    """A smooth field over a direction, in (-1, 1).

    A sum of a few sinusoids in the direction itself: neighbouring points move
    together, so the result is lumps rather than speckle, and it depends on the
    direction alone, so the seams of the subdivision close.
    """
    rng = np.random.default_rng(seed)
    total = np.zeros(len(directions))
    weight = 0.0
    for octave in range(octaves):
        axis = rng.normal(size=3)
        axis /= np.linalg.norm(axis)
        phase = rng.random() * 2.0 * np.pi
        share = 0.55 ** octave
        total += np.sin(directions @ axis * (1.7 ** octave * frequency)
                        + phase) * share
        weight += share
    return total / max(weight, 1e-9)


def _lumps(points: np.ndarray, seed: int, roughness: float) -> np.ndarray:
    """A per-vertex multiplier on the radius, in (1-r, 1+r)."""
    return cast('np.ndarray', (1.0 + _noise(points, seed) * roughness)[:, None])


def _weathering(corners: np.ndarray, normals: np.ndarray, seed: int,
                profile: RockProfile) -> np.ndarray:
    """Per-vertex multipliers on the stone's colour: mottling, then moss.

    Mottling is a smooth field over the boulder, so one facet weathers lighter
    than the next without the whole rock going speckled. Moss is the same kind
    of field gated on where moss lives -- what faces up and takes the rain, and
    the damp foot of the rock, never an overhang -- so it arrives in patches
    over the crown and the shoulders with bare stone between them.
    """
    reach = max(float(corners[:, 1].max()), 1e-6)
    centre = np.array([0.0, reach / 2.0, 0.0])
    away = corners - centre
    away /= np.maximum(np.linalg.norm(away, axis=1, keepdims=True), 1e-9)

    lightness = 1.0 - _clamp(profile.mottle) * (
        0.5 - 0.5 * _noise(away, seed + 7919))

    foot = 1.0 - np.clip(corners[:, 1] / reach, 0.0, 1.0)
    weather = np.clip(normals[:, 1], 0.0, 1.0) * (0.7 + 0.5 * foot)
    patch = 0.5 + 0.5 * _noise(away, seed + 104729, octaves=2, frequency=3.4)
    cover = _clamp(profile.moss) * _smoothstep(0.12, 0.42, weather * patch)

    tint = np.asarray(MOSS_TINT, dtype='d')
    stone = (1.0 - cover)[:, None] + tint * cover[:, None]
    return np.ascontiguousarray(lightness[:, None] * stone, dtype='f')


def _clamp(value: float) -> float:
    """``value`` brought into [0, 1], where a share of something belongs."""
    return min(max(float(value), 0.0), 1.0)


def _smoothstep(low: float, high: float, value: np.ndarray) -> np.ndarray:
    """The usual smooth 0-to-1 ramp between two thresholds."""
    step = np.clip((value - low) / max(high - low, 1e-9), 0.0, 1.0)
    eased: np.ndarray = step * step * (3.0 - 2.0 * step)
    return eased


def _mesh(points: np.ndarray, faces: np.ndarray, seed: int,
          profile: RockProfile, material: PhysicalMaterial) -> PBRMesh:
    #: Flat-shaded: a boulder is facets, and smoothing them makes it a balloon.
    corners = np.ascontiguousarray(points[faces.ravel()], dtype='f')
    indices = np.arange(len(corners), dtype=np.uint32)
    normals = estimate_normals(corners, indices)
    return PBRMesh(positions=corners, normals=normals, indices=indices,
                   colors=_weathering(corners, normals, seed, profile),
                   appearance=Appearance(material=material))

