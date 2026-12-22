"""Buildings as geometry with depth: walls with window openings, reveals, sills, frames and a lit room behind each window.  NumPy only, no GL.

A :class:`FacadeKit` collects the pieces of many buildings by role (:data:`ROLES`), in world space, so that one shape of each role carries
every building and the caller chooses the material of each.  :meth:`FacadeKit.add_face` builds one rectangular face of a building: the wall
as quads round the window openings, the opening's four reveals, a sill, the frame, and either a pane of glass (a dark window) or a room
behind the opening (a lit one).  A room is a box of five quads, 3 to 5 metres deep by default, whose walls wear a cell of a
:class:`~OpenGLContext.scenegraph.interiors.RoomAtlas`, so each window is its own room, and the parallax between the frame, the back wall
and the side walls is the geometry's own.  :meth:`~FacadeKit.add_slabs` puts the floors' edges on a face, :meth:`~FacadeKit.add_balconies` and
:meth:`~FacadeKit.add_fire_escape` stand on it, and :meth:`~FacadeKit.add_roof` makes the parapet and the plant of a roof.

A face's ``detail`` says how much of that to build: 2 is everything above, 1 leaves out the frames and gives a lit window's room its back wall
alone, 0 is the wall with a flat picture of the room in each opening and no reveals or sills, and -1 is one wall quad with a quad for each window
in front of it.  The same ``rng`` makes the same building, and a face takes the same draws from it at every detail, so the windows that are lit
at one detail are the ones that are lit at the others.  :func:`replay` hands a building's builder the same stream once for each detail it is built at.

Texture coordinates of the wall roles are in repeats of ``tile`` metres, measured on the wall's own plane, so a wall material tiles at
one scale whatever the face's size.  The geometry is flat shaded: every quad has its own four vertices.
"""
from __future__ import annotations

import copy
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property

import numpy as np

from OpenGLContext.scenegraph.interiors import RoomAtlas
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['FLAT_LIFT', 'FacadeKit', 'Face', 'QuadBatch', 'ROLES', 'WindowStyle', 'replay']

#: What the kit's pieces are, each a shape of its own material: the wall, the floor slabs and sills (concrete), the reveals (the wall's
#: own material or a plaster), the frames and glazing bars (metal), the glass of a dark window, the rooms behind a lit one (the emissive atlas),
#: the roof's membrane, the plant and parapets on it, and rails, ladders and stairs (metal).
ROLES: tuple[str, ...] = ('wall', 'slab', 'reveal', 'frame', 'glass', 'room', 'roof', 'plant', 'metal')

#: How far in front of the wall, in metres, the windows of a flat face (detail -1) stand.
FLAT_LIFT = 0.05
_UP = np.array([0.0, 1.0, 0.0])
_QUAD_ORDER = np.array([0, 1, 2, 0, 2, 3])
_QUAD_FLIPPED = np.array([0, 2, 1, 0, 3, 2])


def replay(rng: np.random.Generator, count: int) -> Iterator[np.random.Generator]:
    """``count`` generators, each in the state ``rng`` is in when the call begins, for building one building ``count`` times at different details.

    Once every generator has been taken and used, ``rng`` is left in the state the last was left in: a builder that takes the same draws at each
    detail leaves the stream where one build of it would, so what is built after it is the same whatever the number of details.
    """
    state = copy.deepcopy(rng.bit_generator.state)
    last = None
    for _ in range(count):
        last = np.random.Generator(type(rng.bit_generator)())
        last.bit_generator.state = copy.deepcopy(state)
        yield last
    if last is not None:
        rng.bit_generator.state = last.bit_generator.state


class QuadBatch:
    """Quads gathered to make one :class:`~OpenGLContext.scenegraph.surfaces.Geometry`.

    A quad is four corners in order round its edge, the unit normal it faces and the texture coordinate of each corner.  The triangles are
    wound to face the normal given, whichever way round the corners were.
    """

    def __init__(self) -> None:
        self._corners: list[np.ndarray] = []
        self._uvs: list[np.ndarray] = []
        self._normals: list[np.ndarray] = []

    def __len__(self) -> int:
        return sum(len(c) for c in self._corners)

    def add(self, corners: np.ndarray, uvs: np.ndarray, normals: np.ndarray) -> None:
        """Add ``N`` quads: ``corners`` of shape ``(N, 4, 3)``, ``uvs`` ``(N, 4, 2)`` and ``normals`` ``(N, 3)``."""
        corners = np.asarray(corners, 'f8').reshape(-1, 4, 3)
        if len(corners) == 0:
            return
        count = len(corners)
        self._corners.append(corners)
        self._uvs.append(np.broadcast_to(np.asarray(uvs, 'f8'), (count, 4, 2)).copy())
        self._normals.append(np.broadcast_to(np.asarray(normals, 'f8'), (count, 3)).copy())

    def geometry(self) -> Geometry | None:
        """The batch as a mesh, or None where it holds no quad."""
        if not self._corners:
            return None
        corners = np.concatenate(self._corners)
        uvs = np.concatenate(self._uvs)
        normals = np.concatenate(self._normals)
        count = len(corners)
        flip = np.einsum('ij,ij->i', np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), normals) < 0.0
        indices = (np.where(flip[:, None], _QUAD_FLIPPED[None, :], _QUAD_ORDER[None, :]) + (np.arange(count) * 4)[:, None]).reshape(-1)
        return Geometry(corners.reshape(-1, 3).astype('f4'), np.repeat(normals, 4, axis=0).astype('f4'), uvs.reshape(-1, 2).astype('f4'),
                        _tangents(corners, uvs, normals), indices.astype(np.uint32))


def _tangents(corners: np.ndarray, uvs: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """The tangent of each corner, ``(4N, 4)``: along increasing u, with the handedness that makes the bitangent point toward row 0 of the map."""
    e1, e2 = corners[:, 1] - corners[:, 0], corners[:, 3] - corners[:, 0]
    du1, dv1 = uvs[:, 1, 0] - uvs[:, 0, 0], uvs[:, 1, 1] - uvs[:, 0, 1]
    du2, dv2 = uvs[:, 3, 0] - uvs[:, 0, 0], uvs[:, 3, 1] - uvs[:, 0, 1]
    det = du1 * dv2 - du2 * dv1
    safe = np.abs(det) > 1e-12
    scale = np.where(safe, 1.0 / np.where(safe, det, 1.0), 0.0)[:, None]
    along_u = np.where(safe[:, None], (e1 * dv2[:, None] - e2 * dv1[:, None]) * scale, e1)
    along_v = np.where(safe[:, None], (e2 * du1[:, None] - e1 * du2[:, None]) * scale, e2)
    along_u = along_u - normals * np.einsum('ij,ij->i', along_u, normals)[:, None]
    length = np.linalg.norm(along_u, axis=1, keepdims=True)
    along_u = np.where(length > 1e-12, along_u / np.maximum(length, 1e-12), e1 / np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-12))
    handed = np.where(np.einsum('ij,ij->i', np.cross(normals, along_u), -along_v) >= 0.0, 1.0, -1.0)
    out = np.concatenate([along_u, handed[:, None]], axis=1)
    return np.repeat(out, 4, axis=0).astype('f4')


@dataclass(frozen=True)
class Face:
    """A rectangular face of a building, standing on ``base`` metres up, from the plan point ``a`` to ``b`` and facing outward.

    Looking at the face from outside, ``a`` is on the left and ``b`` on the right.  The face is ``floors`` storeys of ``floor_height`` metres.
    """

    a: tuple[float, float]
    b: tuple[float, float]
    floors: int
    floor_height: float = 3.4
    base: float = 0.0

    @property
    def width(self) -> float:
        """The face's length along the ground."""
        return math.hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])

    @property
    def height(self) -> float:
        """The face's height from its base to its top."""
        return self.floors * self.floor_height

    @cached_property
    def across(self) -> np.ndarray:
        """The unit vector along the face, from ``a`` toward ``b``."""
        d = np.array([self.b[0] - self.a[0], 0.0, self.b[1] - self.a[1]])
        return np.asarray(d / max(np.linalg.norm(d), 1e-12))

    @cached_property
    def outward(self) -> np.ndarray:
        """The unit normal of the face, pointing out of the building."""
        return np.asarray(np.cross(self.across, _UP))

    def at(self, u: np.ndarray | float, v: np.ndarray | float, w: np.ndarray | float = 0.0) -> np.ndarray:
        """The world points ``(..., 3)`` at ``u`` metres along the face, ``v`` metres up from its base and ``w`` metres out from it."""
        u, v, w = np.broadcast_arrays(np.asarray(u, 'f8'), np.asarray(v, 'f8'), np.asarray(w, 'f8'))
        origin = np.array([self.a[0], self.base, self.a[1]])
        return np.asarray(origin + u[..., None] * self.across + v[..., None] * _UP + w[..., None] * self.outward)


@dataclass(frozen=True)
class WindowStyle:
    """How a face's windows are laid out, all lengths in metres.

    ``pitch`` is the width of a bay and a window is centred in each; a window is ``width`` by ``height`` with its sill ``sill`` above the floor,
    set back ``reveal`` from the wall.  A room behind it is ``depth`` deep (the low and high ends, chosen for each room).  ``lit`` is the share of
    the windows of a lit floor that show a room, and ``lit_floors`` the share of the floors that are lit.  ``blank`` is the share of the
    columns with no window, ``narrow`` the share that have a narrower one.  ``frame`` is the width of the frame's bars and ``tile`` the length that
    the wall's texture repeats over.
    """

    pitch: float = 3.4
    width: float = 1.9
    height: float = 1.7
    sill: float = 0.9
    reveal: float = 0.22
    depth: tuple[float, float] = (3.0, 5.0)
    lit: float = 0.85
    lit_floors: float = 0.55
    dim: float = 0.08
    blank: float = 0.0
    narrow: float = 0.2
    frame: float = 0.06
    tile: float = 4.0
    slab: float = 0.26
    slab_out: float = 0.05


class FacadeKit:
    """The pieces of many buildings by role, and the methods that build them.  ``atlas`` is the :class:`~OpenGLContext.scenegraph.interiors.RoomAtlas`
    whose cells the rooms wear; the caller gives the image to the material of the ``room`` role."""

    def __init__(self, atlas: RoomAtlas) -> None:
        self.atlas = atlas
        self.batches: dict[str, QuadBatch] = {role: QuadBatch() for role in ROLES}

    def geometries(self) -> dict[str, Geometry]:
        """The geometry of each role that holds a quad."""
        found = {role: batch.geometry() for role, batch in self.batches.items()}
        return {role: geometry for role, geometry in found.items() if geometry is not None}

    def quads(self, role: str) -> int:
        """How many quads ``role`` holds."""
        return len(self.batches[role])

    # -- a face --------------------------------------------------------------------
    def add_face(self, face: Face, style: WindowStyle, rng: np.random.Generator, detail: int = 2, *, ground: bool = True) -> np.ndarray:
        """Build ``face``; the ``(floors, columns)`` array of which windows are lit rooms (False where dark or absent).

        ``detail`` is 2 to -1 (the module's description); the draws taken from ``rng`` are the same at each.

        ``ground`` is False for a face whose lowest storey is not to have windows (a wall against another building, a shopfront made apart).
        """
        floors = face.floors
        columns = max(1, int(face.width // style.pitch))
        pitch = face.width / columns
        centre = (np.arange(columns) + 0.5) * pitch
        scale = np.where(rng.random(columns) < style.narrow, 0.65, 1.0)
        half = np.minimum(style.width * scale, pitch * 0.9) / 2.0
        present = rng.random(columns) >= style.blank
        first = 0 if ground else 1
        rows = np.arange(first, floors)
        if len(rows) == 0 or not present.any():
            self._wall_plain(face, style)
            return np.zeros((floors, columns), bool)
        u0, u1 = (centre - half)[present], (centre + half)[present]
        bay0, bay1 = (centre - pitch / 2.0)[present], (centre + pitch / 2.0)[present]
        count = len(u0)
        v0 = (rows * face.floor_height + style.sill)[:, None] * np.ones(count)
        v1 = v0 + style.height
        window_u0, window_u1 = np.broadcast_to(u0, v0.shape), np.broadcast_to(u1, v0.shape)
        if detail < 0:
            self._wall_plain(face, style)
        else:
            self._wall(face, style, u0, u1, rows, first)
        if detail >= 1:
            self._reveals(face, style, window_u0, window_u1, v0, v1)
            self._sills(face, style, window_u0, window_u1, v0)

        lit_floor = rng.random(floors) < style.lit_floors
        chance = np.where(lit_floor, style.lit, style.dim)[rows][:, None] * np.ones(count)
        lit = rng.random(v0.shape) < chance
        room_depth = style.depth[0] + (style.depth[1] - style.depth[0]) * rng.random(v0.shape)
        variant = rng.integers(0, self.atlas.variants, v0.shape)
        glazing = style.reveal if detail >= 1 else -FLAT_LIFT if detail < 0 else 0.0
        if detail >= 2:
            self._frames(face, style, window_u0, window_u1, v0, v1)
        dark = ~lit
        self._glass(face, window_u0[dark], window_u1[dark], v0[dark], v1[dark], glazing)
        if detail >= 2:
            self._rooms(face, style, bay0, bay1, rows, lit, room_depth, variant, glazing)
        elif detail == 1:
            self._backs(face, window_u0, window_u1, v0, v1, lit, room_depth, variant, glazing, close=False)
        else:
            self._backs(face, window_u0, window_u1, v0, v1, lit, room_depth, variant, glazing, close=True)
        result = np.zeros((floors, columns), bool)
        flat = np.zeros((len(rows), columns), bool)
        flat[:, present] = lit
        result[first:] = flat
        return result

    def _quads(self, role: str, face: Face, u: np.ndarray, v: np.ndarray, w: np.ndarray, normal: np.ndarray, uv: np.ndarray) -> None:
        self.batches[role].add(face.at(u, v, w), uv, normal)

    def _wall_uv(self, face: Face, u: np.ndarray, v: np.ndarray, tile: float) -> np.ndarray:
        return np.stack([u / tile, -(v + face.base) / tile], axis=-1)

    def _flat_rects(self, role: str, face: Face, tile: float, u0: np.ndarray, v0: np.ndarray, u1: np.ndarray, v1: np.ndarray, w: float = 0.0,
                    normal: np.ndarray | None = None, *, sideways: bool = False) -> None:
        """Rectangles (arrays of any one shape) in the plane ``w`` out from the face, facing outward, textured by the metre.

        With ``sideways`` the arrays are ``(w0, v0, w1, v1)`` ranges of a rectangle standing across the face at the distance ``w`` along it."""
        u0, v0, u1, v1 = (np.asarray(a, 'f8').reshape(-1) for a in (u0, v0, u1, v1))
        keep = (u1 - u0 > 1e-4) & (v1 - v0 > 1e-4)
        u0, v0, u1, v1 = u0[keep], v0[keep], u1[keep], v1[keep]
        if len(u0) == 0:
            return
        along = np.stack([u0, u1, u1, u0], axis=1)
        v = np.stack([v0, v0, v1, v1], axis=1)
        out = face.outward if normal is None else normal
        if sideways:
            self._quads(role, face, np.full(along.shape, w), v, along, np.broadcast_to(out, (len(u0), 3)), self._wall_uv(face, along, v, tile))
            return
        self._quads(role, face, along, v, np.full(along.shape, w), np.broadcast_to(out, (len(u0), 3)), self._wall_uv(face, along, v, tile))

    def _wall_plain(self, face: Face, style: WindowStyle) -> None:
        self._flat_rects('wall', face, style.tile, np.array([0.0]), np.array([0.0]), np.array([face.width]), np.array([face.height]))

    def _wall(self, face: Face, style: WindowStyle, u0: np.ndarray, u1: np.ndarray, rows: np.ndarray, first: int) -> None:
        """The wall round the openings: per storey a band below the sills, a band above the heads and the piers between and beside the windows."""
        fh = face.floor_height
        width = face.width
        edges0 = np.concatenate([[0.0], u1])
        edges1 = np.concatenate([u0, [width]])
        # the piers of each storey, between the windows
        floor_v = rows * fh
        pier_u0 = np.broadcast_to(edges0[None, :], (len(rows), len(edges0)))
        pier_u1 = np.broadcast_to(edges1[None, :], (len(rows), len(edges0)))
        pier_v0 = np.broadcast_to((floor_v + style.sill)[:, None], pier_u0.shape)
        pier_v1 = pier_v0 + style.height
        self._flat_rects('wall', face, style.tile, pier_u0, pier_v0, pier_u1, pier_v1)
        # below the sills and above the heads of the storeys with windows, and the whole of a storey that has none
        self._flat_rects('wall', face, style.tile, np.zeros(len(rows)), floor_v, np.full(len(rows), width), floor_v + style.sill)
        self._flat_rects('wall', face, style.tile, np.zeros(len(rows)), floor_v + style.sill + style.height, np.full(len(rows), width), floor_v + fh)
        if first:
            self._flat_rects('wall', face, style.tile, np.array([0.0]), np.array([0.0]), np.array([width]), np.array([first * fh]))

    def _reveals(self, face: Face, style: WindowStyle, u0: np.ndarray, u1: np.ndarray, v0: np.ndarray, v1: np.ndarray) -> None:
        """The four sides of each opening, from the wall's plane back to the glass."""
        d = style.reveal
        u0, u1, v0, v1 = (a.reshape(-1) for a in (u0, u1, v0, v1))
        n = len(u0)
        zero, back = np.zeros(n), np.full(n, -d)
        tile = style.tile
        # (corner u, corner v, corner w) for the left, right, bottom and top reveal and the normal each faces
        sides = (
            (np.stack([u0, u0, u0, u0], 1), np.stack([v0, v0, v1, v1], 1), np.stack([zero, back, back, zero], 1), face.across),
            (np.stack([u1, u1, u1, u1], 1), np.stack([v0, v0, v1, v1], 1), np.stack([back, zero, zero, back], 1), -face.across),
            (np.stack([u0, u1, u1, u0], 1), np.stack([v0, v0, v0, v0], 1), np.stack([zero, zero, back, back], 1), _UP),
            (np.stack([u0, u1, u1, u0], 1), np.stack([v1, v1, v1, v1], 1), np.stack([back, back, zero, zero], 1), -_UP))
        for number, (u, v, w, normal) in enumerate(sides):
            # the side reveals are textured by their depth across and height down, the top and bottom by their width across and depth down
            uv = np.stack([-w / tile, -v / tile], axis=-1) if number < 2 else np.stack([u / tile, -w / tile], axis=-1)
            self._quads('reveal', face, u, v, w, np.broadcast_to(normal, (n, 3)), uv)

    def _sills(self, face: Face, style: WindowStyle, u0: np.ndarray, u1: np.ndarray, v0: np.ndarray) -> None:
        """A sill under each window: a flat top a little proud of the wall and its front."""
        u0, u1, v0 = (a.reshape(-1) for a in (u0, u1, v0))
        n = len(u0)
        a, b = u0 - 0.05, u1 + 0.05
        out, thick = 0.09, 0.06
        top_u = np.stack([a, b, b, a], 1)
        top_v = np.stack([v0, v0, v0, v0], 1)
        top_w = np.stack([np.zeros(n), np.zeros(n), np.full(n, out), np.full(n, out)], 1)
        uv_top = np.stack([top_u / style.tile, -top_w / style.tile], axis=-1)
        self._quads('slab', face, top_u, top_v, top_w, np.broadcast_to(_UP, (n, 3)), uv_top)
        front_u = np.stack([a, b, b, a], 1)
        front_v = np.stack([v0 - thick, v0 - thick, v0, v0], 1)
        front_w = np.full(front_u.shape, out)
        uv_front = np.stack([front_u / style.tile, -front_v / style.tile], axis=-1)
        self._quads('slab', face, front_u, front_v, front_w, np.broadcast_to(face.outward, (n, 3)), uv_front)

    def _frames(self, face: Face, style: WindowStyle, u0: np.ndarray, u1: np.ndarray, v0: np.ndarray, v1: np.ndarray) -> None:
        """A frame of four bars round the glazing and a mullion up the middle of a wide window, just in front of the glass."""
        d = style.reveal - 0.012
        f = style.frame
        u0, u1, v0, v1 = (a.reshape(-1) for a in (u0, u1, v0, v1))
        mid = (u0 + u1) / 2.0
        wide = (u1 - u0) > 1.3
        bars = [(u0, v0, u0 + f, v1), (u1 - f, v0, u1, v1), (u0 + f, v0, u1 - f, v0 + f), (u0 + f, v1 - f, u1 - f, v1)]
        bars.append((mid[wide] - f / 2.0, v0[wide] + f, mid[wide] + f / 2.0, v1[wide] - f))
        bars.append((u0 + f, v0 + (v1 - v0) * 0.72, u1 - f, v0 + (v1 - v0) * 0.72 + f * 0.8))
        for a0, b0, a1, b1 in bars:
            self._flat_rects('frame', face, style.tile, a0, b0, a1, b1, w=-d)

    def _glass(self, face: Face, u0: np.ndarray, u1: np.ndarray, v0: np.ndarray, v1: np.ndarray, d: float) -> None:
        self._flat_rects('glass', face, 1.0, u0, v0, u1, v1, w=-d)

    def _cell_uv(self, variant: np.ndarray, part: str, u: np.ndarray, v: np.ndarray) -> np.ndarray:
        """Texture coordinates of ``part`` of each room ``variant`` at the fractions ``u`` and ``v`` across it (``v`` 0 at the bottom): ``(N, 4, 2)``."""
        a, b, c, d = self.atlas.uv(variant, part)
        a, b, c, d = (np.asarray(x)[:, None] for x in (a, b, c, d))
        return np.stack([a + (c - a) * u, d - (d - b) * v], axis=-1)

    def _backs(self, face: Face, u0: np.ndarray, u1: np.ndarray, v0: np.ndarray, v1: np.ndarray, lit: np.ndarray, room_depth: np.ndarray, variant: np.ndarray,
               reveal: float, *, close: bool) -> None:
        """The back wall of each lit room alone; with ``close`` it is the picture in the opening itself, at the glass."""
        sel = lit.reshape(-1)
        n = int(sel.sum())
        if n == 0:
            return
        a, b, c, d = (x.reshape(-1)[sel] for x in (u0, u1, v0, v1))
        w = np.full(n, -reveal) if close else -room_depth.reshape(-1)[sel]
        u = np.stack([a, b, b, a], 1)
        v = np.stack([c, c, d, d], 1)
        ww = np.repeat(w[:, None], 4, axis=1)
        uv = self._cell_uv(variant.reshape(-1)[sel], 'back', np.array([[0.0, 1.0, 1.0, 0.0]]), np.array([[0.0, 0.0, 1.0, 1.0]]))
        self._quads('room', face, u, v, ww, np.broadcast_to(face.outward, (n, 3)), uv)

    def _rooms(self, face: Face, style: WindowStyle, bay0: np.ndarray, bay1: np.ndarray, rows: np.ndarray, lit: np.ndarray, room_depth: np.ndarray,
               variant: np.ndarray, reveal: float) -> None:
        """A box behind each lit window: back wall, two side walls, floor and ceiling, from the bay's width and the storey's height."""
        sel = lit.reshape(-1)
        n = int(sel.sum())
        if n == 0:
            return
        a = np.broadcast_to(bay0[None, :], lit.shape).reshape(-1)[sel]
        b = np.broadcast_to(bay1[None, :], lit.shape).reshape(-1)[sel]
        floor = (np.broadcast_to(rows[:, None], lit.shape) * face.floor_height).reshape(-1)[sel]
        ceiling = floor + face.floor_height - style.slab
        depth = room_depth.reshape(-1)[sel]
        kind = variant.reshape(-1)[sel]
        front = np.full(n, -reveal)
        # back wall: faces out
        u = np.stack([a, b, b, a], 1)
        v = np.stack([floor, floor, ceiling, ceiling], 1)
        w = np.repeat((-depth)[:, None], 4, axis=1)
        out = face.outward
        self._quads('room', face, u, v, w, np.broadcast_to(out, (n, 3)),
                    self._cell_uv(kind, 'back', np.array([[0.0, 1.0, 1.0, 0.0]]), np.array([[0.0, 0.0, 1.0, 1.0]])))
        # side walls: the picture runs from the window end (left in the cell) to the back
        along = np.array([[0.0, 1.0, 1.0, 0.0]])
        height = np.array([[0.0, 0.0, 1.0, 1.0]])
        for x, normal in ((a, face.across), (b, -face.across)):
            u = np.stack([x, x, x, x], 1)
            v = np.stack([floor, floor, ceiling, ceiling], 1)
            w = np.stack([front, -depth, -depth, front], 1)
            self._quads('room', face, u, v, w, np.broadcast_to(normal, (n, 3)), self._cell_uv(kind, 'side', along, height))
        # floor and ceiling
        for y, normal, part in ((floor, _UP, 'floor'), (ceiling, -_UP, 'ceiling')):
            u = np.stack([a, a, b, b], 1)
            v = np.stack([y, y, y, y], 1)
            w = np.stack([front, -depth, -depth, front], 1)
            self._quads('room', face, u, v, w, np.broadcast_to(normal, (n, 3)), self._cell_uv(kind, part, along, height))

    # -- what stands on a face -----------------------------------------------------------
    def add_wall(self, face: Face, style: WindowStyle) -> None:
        """``face`` as a plain wall with no openings."""
        self._wall_plain(face, style)

    def add_slabs(self, face: Face, style: WindowStyle, every: int = 1, *, front_only: bool = False) -> None:
        """The edge of every ``every``-th floor as a band across the face, a little proud of the wall, and a coping at the top.

        ``front_only`` builds each band's front alone, without its top and underside, for a face seen from far off."""
        steps = np.unique(np.append(np.arange(0, face.floors + 1, every), face.floors))
        count = len(steps)
        y = steps * face.floor_height
        half = style.slab / 2.0
        out = style.slab_out
        width = face.width
        low = y - half
        high = y + half
        mid_u = np.array([[0.0, width, width, 0.0]]) * np.ones((count, 1))
        front_v = np.stack([low, low, high, high], 1)
        front_w = np.full(front_v.shape, out)
        uv_front = np.stack([mid_u / style.tile, -front_v / style.tile], axis=-1)
        self._quads('slab', face, mid_u, front_v, front_w, np.broadcast_to(face.outward, (count, 3)), uv_front)
        if front_only:
            return
        top_v = np.stack([high] * 4, 1)
        top_w = np.stack([np.zeros(count), np.zeros(count), np.full(count, out), np.full(count, out)], 1)
        self._quads('slab', face, mid_u, top_v, top_w, np.broadcast_to(_UP, (count, 3)), np.stack([mid_u / style.tile, -top_w / style.tile], axis=-1))
        bottom_v = np.stack([low] * 4, 1)
        bottom_w = np.stack([np.full(count, out), np.full(count, out), np.zeros(count), np.zeros(count)], 1)
        self._quads('slab', face, mid_u, bottom_v, bottom_w, np.broadcast_to(-_UP, (count, 3)), np.stack([mid_u / style.tile, -bottom_w / style.tile], axis=-1))

    def add_balconies(self, face: Face, style: WindowStyle, rng: np.random.Generator, share: float = 0.2, depth: float = 1.2) -> int:
        """Balconies on some bays of ``face`` above its lowest storey: a slab, a top rail and a front of upright bars.  Returns how many."""
        columns = max(1, int(face.width // style.pitch))
        pitch = face.width / columns
        made = 0
        for floor in range(1, face.floors):
            for column in range(columns):
                if rng.random() >= share:
                    continue
                u0, u1 = column * pitch + 0.2, (column + 1) * pitch - 0.2
                y = floor * face.floor_height
                self.box(face, u0, y - 0.12, 0.0, u1, y, depth, 'slab', style.tile)
                self.box(face, u0, y + 0.95, depth - 0.05, u1, y + 1.0, depth, 'metal', 1.0)
                posts = np.linspace(u0 + 0.05, u1 - 0.05, max(3, int((u1 - u0) / 0.25)))
                self._flat_rects('metal', face, 1.0, posts - 0.012, np.full(len(posts), y), posts + 0.012, np.full(len(posts), y + 0.95), w=depth)
                for x in (u0, u1):
                    self._flat_rects('metal', face, 1.0, np.array([0.0]), np.array([y]), np.array([depth]), np.array([y + 0.95]), w=x,
                                     normal=face.across if x == u1 else -face.across, sideways=True)
                made += 1
        return made

    def add_fire_escape(self, face: Face, u: float, style: WindowStyle, width: float = 1.8) -> None:
        """A zig-zag fire escape up ``face`` at ``u`` metres along it: a landing at each floor, a flight between them and rails."""
        reach = 1.0
        x0, x1 = u - width / 2.0, u + width / 2.0
        for floor in range(1, face.floors + 1):
            y = floor * face.floor_height
            self.box(face, x0, y - 0.05, 0.0, x1, y, reach, 'metal', 1.0)
            self.box(face, x0, y + 0.95, reach - 0.04, x1, y + 1.0, reach, 'metal', 1.0)
            bars = np.linspace(x0 + 0.05, x1 - 0.05, 9)
            self._flat_rects('metal', face, 1.0, bars - 0.012, np.full(len(bars), y), bars + 0.012, np.full(len(bars), y + 0.95), w=reach)
            if floor < face.floors:
                # a flight from this landing to the next, walked along the face: a sloped tread seen from above and below
                rise = face.floor_height
                a, b = (x0, x1) if floor % 2 else (x1, x0)
                us = np.array([[a, a, b, b]])
                vs = np.array([[y, y, y + rise, y + rise]])
                ws = np.array([[reach - 0.5, reach, reach, reach - 0.5]])
                treads = np.array([[[0, 0], [1, 0], [1, 1], [0, 1]]], 'f8')
                for normal in (_UP, -_UP):
                    self.batches['metal'].add(face.at(us, vs, ws), treads, normal[None, :])

    # -- boxes -----------------------------------------------------------------------------
    def box(self, face: Face, u0: float, v0: float, w0: float, u1: float, v1: float, w1: float, role: str, tile: float = 4.0, *,
            open_top: bool = False, back: bool = False) -> None:
        """A box in the face's frame from ``(u0, v0, w0)`` to ``(u1, v1, w1)``: five sides, with no bottom, or no top where ``open_top``.
        ``back`` adds the side facing the wall it stands against, for a box seen from both sides of its own front."""
        self.batches[role].add(*_box_quads(face, (u0, v0, w0), (u1, v1, w1), tile, open_top=open_top, back=back))

    # -- roofs -------------------------------------------------------------------------------
    def add_roof(self, centre: tuple[float, float], size: tuple[float, float], y: float, rng: np.random.Generator, *, parapet: float = 1.0,
                 plant: float = 1.0, tile: float = 4.0, detail: int = 2) -> None:
        """The roof of a rectangular building: its membrane, a parapet round it and plant on it, from the plan ``centre`` and ``size`` (x, z).

        ``parapet`` scales the wall's height (0 for none) and ``plant`` the amount of plant: boxes of air handling, a stair or lift penthouse, a
        water tank on a stand, vents and an antenna mast.  Heights are metres above the roof surface ``y``.  At ``detail`` -1 the parapet is the
        outward faces of its four walls and the plant leaves out its vents and the thin parts of its boxes, tanks and masts; the draws taken from ``rng`` are the same at every detail.
        """
        cx, cz = centre
        w, d = size
        roof = _facing_up(cx, cz, w, d, y, tile)
        self.batches['roof'].add(*roof)
        flat = detail < 0
        if parapet > 0.0:
            height, thick = 0.9 * parapet, 0.35
            for fa in (Face((cx - w / 2.0, cz + d / 2.0), (cx + w / 2.0, cz + d / 2.0), 1, height, y), Face((cx + w / 2.0, cz - d / 2.0), (cx - w / 2.0, cz - d / 2.0), 1, height, y),
                       Face((cx + w / 2.0, cz + d / 2.0), (cx + w / 2.0, cz - d / 2.0), 1, height, y), Face((cx - w / 2.0, cz - d / 2.0), (cx - w / 2.0, cz + d / 2.0), 1, height, y)):
                if flat:
                    self.batches['wall'].add(*_flat_quad(fa, fa.width, height, tile))
                else:
                    self.box(fa, 0.0, 0.0, -thick, fa.width, height, 0.0, 'wall', tile, back=True)
        count = int(round(plant * (1 + rng.integers(2, 6) * min(1.0, w * d / 300.0))))
        for _ in range(count):
            kind = rng.random()
            x = cx + (rng.random() - 0.5) * max(w - 3.0, 0.5)
            z = cz + (rng.random() - 0.5) * max(d - 3.0, 0.5)
            if kind < 0.45:
                sx, sy, sz = 1.2 + 1.8 * rng.random(), 0.8 + 0.9 * rng.random(), 1.0 + 1.5 * rng.random()
                self._world_box(x, y, z, sx, sy, sz, 'plant')
                if not flat:
                    self._world_box(x, y + sy, z, sx * 0.6, 0.08, sz * 0.6, 'metal')
            elif kind < 0.62:
                sy = 2.4 + 0.8 * rng.random()
                self._world_box(x, y, z, 2.2 + 1.5 * rng.random(), sy, 2.0 + 1.5 * rng.random(), 'wall')
            elif kind < 0.8:
                radius, height = 1.0 + 0.5 * rng.random(), 1.8 + 0.8 * rng.random()
                if not flat:
                    for lx in (-0.7, 0.7):
                        for lz in (-0.7, 0.7):
                            self._world_box(x + lx, y, z + lz, 0.1, 1.8, 0.1, 'metal')
                self._prism(x, y + 1.8, z, radius, height, 10 if not flat else 6, 'plant')
            elif kind < 0.92:
                vent = 0.18 + 0.1 * rng.random(), 0.8 + 0.8 * rng.random()
                if not flat:
                    self._prism(x, y, z, vent[0], vent[1], 8, 'metal')
            else:
                height = 5.0 + 6.0 * rng.random()
                self._world_box(x, y, z, 0.1, height, 0.1, 'metal')
                if not flat:
                    self._world_box(x, y + height * 0.8, z, 0.9, 0.05, 0.05, 'metal')

    def _world_box(self, x: float, y: float, z: float, sx: float, sy: float, sz: float, role: str) -> None:
        """An axis-aligned box standing on ``y`` centred on ``x, z``: five sides."""
        face = Face((x - sx / 2.0, z + sz / 2.0), (x + sx / 2.0, z + sz / 2.0), 1, sy, y)
        for fa in (face, Face((x + sx / 2.0, z - sz / 2.0), (x - sx / 2.0, z - sz / 2.0), 1, sy, y),
                   Face((x + sx / 2.0, z + sz / 2.0), (x + sx / 2.0, z - sz / 2.0), 1, sy, y), Face((x - sx / 2.0, z - sz / 2.0), (x - sx / 2.0, z + sz / 2.0), 1, sy, y)):
            self.batches[role].add(*_flat_quad(fa, fa.width, sy))
        self.batches[role].add(*_facing_up(x, z, sx, sz, y + sy, 2.0))

    def _prism(self, x: float, y: float, z: float, radius: float, height: float, sides: int, role: str) -> None:
        """A closed prism standing on ``y``: ``sides`` quads and a cap."""
        angles = np.arange(sides + 1) * 2.0 * math.pi / sides
        px, pz = x + radius * np.cos(angles), z + radius * np.sin(angles)
        corners = np.stack([np.stack([px[:-1], np.full(sides, y), pz[:-1]], 1), np.stack([px[1:], np.full(sides, y), pz[1:]], 1),
                            np.stack([px[1:], np.full(sides, y + height), pz[1:]], 1), np.stack([px[:-1], np.full(sides, y + height), pz[:-1]], 1)], axis=1)
        mid = (angles[:-1] + angles[1:]) / 2.0
        normals = np.stack([np.cos(mid), np.zeros(sides), np.sin(mid)], 1)
        uvs = np.stack([np.stack([np.arange(sides) / sides, np.full(sides, 0.0)], 1), np.stack([(np.arange(sides) + 1) / sides, np.full(sides, 0.0)], 1),
                        np.stack([(np.arange(sides) + 1) / sides, np.full(sides, 1.0)], 1), np.stack([np.arange(sides) / sides, np.full(sides, 1.0)], 1)], axis=1)
        self.batches[role].add(corners, uvs, normals)
        cap = np.stack([np.stack([px[k], y + height, pz[k]]) for k in (0, sides // 4, sides // 2, 3 * sides // 4)])[None]
        self.batches[role].add(cap, np.array([[[0, 0], [1, 0], [1, 1], [0, 1]]], 'f8'), np.array([[0.0, 1.0, 0.0]]))


def _flat_quad(face: Face, width: float, height: float, tile: float = 4.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    u = np.array([[0.0, width, width, 0.0]])
    v = np.array([[0.0, 0.0, height, height]])
    corners = face.at(u, v, np.zeros_like(u))
    return corners, np.stack([u / tile, -v / tile], axis=-1), face.outward[None, :]


def _facing_up(x: float, z: float, width: float, depth: float, y: float, tile: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    corners = np.array([[[x - width / 2.0, y, z + depth / 2.0], [x + width / 2.0, y, z + depth / 2.0], [x + width / 2.0, y, z - depth / 2.0], [x - width / 2.0, y, z - depth / 2.0]]])
    uvs = np.stack([corners[..., 0] / tile, corners[..., 2] / tile], axis=-1)
    return corners, uvs, np.array([[0.0, 1.0, 0.0]])


def _box_quads(face: Face, low: Sequence[float], high: Sequence[float], tile: float, *, open_top: bool = False, back: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The quads of a box in a face's frame: front, top, the two ends and the back where it is not against the wall, as ``(corners, uvs, normals)``."""
    (u0, v0, w0), (u1, v1, w1) = low, high
    out, across = face.outward, face.across
    sides = [
        ([u0, u1, u1, u0], [v0, v0, v1, v1], [w1, w1, w1, w1], out, 'front'),
        ([u0, u0, u0, u0], [v0, v0, v1, v1], [w0, w1, w1, w0], -across, 'left'),
        ([u1, u1, u1, u1], [v0, v0, v1, v1], [w1, w0, w0, w1], across, 'right')]
    if not open_top:
        sides.append(([u0, u1, u1, u0], [v1, v1, v1, v1], [w0, w0, w1, w1], _UP, 'top'))
    sides.append(([u0, u1, u1, u0], [v0, v0, v0, v0], [w1, w1, w0, w0], -_UP, 'bottom'))
    if back:
        sides.append(([u0, u1, u1, u0], [v0, v0, v1, v1], [w0, w0, w0, w0], -out, 'back'))
    corners = np.array([face.at(np.array(u), np.array(v), np.array(w)) for u, v, w, _n, _k in sides])
    normals = np.array([n for *_x, n, _k in sides])
    uvs = np.array([np.stack([np.array(u) / tile, -np.array(v) / tile], axis=-1) for u, v, _w, _n, _k in sides])
    return corners, uvs, normals
