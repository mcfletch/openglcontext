"""What the rays of a frame meet, on a device with ray queries.

:class:`FrameRays` holds one :class:`~OpenGLContext.render.rays.RayScene` of a
frame's meshes, which traced shadows (:mod:`~OpenGLContext.passes.device.rayshadows`)
and traced reflections (:mod:`~OpenGLContext.passes.device.rayreflections`) share.
Each placement's mask says which rays meet it: :data:`CASTS` a mesh that casts a
shadow, :data:`DARK_CASTS` one that casts a shadow of the light of a glowing shape
(every caster but the glowing shapes themselves), :data:`SEEN` one that reflections
show and that occludes ambient light.  A placement that is seen carries
the number of its hit record: the material factors, the places of its maps in a
table of textures, and where its vertices and indices start in two buffers
(``shaders/slang/_rt_scene_hit.slang``'s ``HitRecord``).

The buffers and the table are made with room to spare, so that what arrives in a
streamed world is written after what they hold.  A record keeps its number, and a
mesh its place, until a buffer or the table is full; it is then made again with
what the frame places.

It names no graphics API; the device builds what rays traverse.
"""
from __future__ import annotations

import collections
import itertools
import logging
import weakref
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from typing import Any, NamedTuple, Optional, cast

import numpy as np

from OpenGLContext.passes import rayjoin
from OpenGLContext.passes.device import readahead, framescene
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Sampler, SamplerBinding, ShaderStages,
    Texture, TextureTableBinding,
)
from OpenGLContext.render.rays import (
    JoinedRayGeometry,
    PosedRayGeometry,
    RayBlock,
    RayColumns,
    RayGeometry,
    RayPlacement,
)
from OpenGLContext.scenegraph.meshpool import RangeAllocator

log = logging.getLogger(__name__)

__all__ = [
    'CASTS', 'DARK_CASTS', 'GLASS', 'HIT_TEXTURES', 'INDEX_ROOM', 'RECORD_BYTES', 'RECORD_ROOM', 'RECORD_SPARE', 'SEEN',
    'TESTED', 'THINNED_CASTS', 'THINNED_DARK_CASTS', 'THINNED_SEEN', 'VERTEX_FLOATS', 'VERTEX_ROOM',
    'AlphaCounts', 'Fixed', 'FixedParts', 'FrameRays', 'HitMaterial', 'Moved', 'MovedEntry', 'alpha_layout',
    'coverage_of', 'cutoff_of', 'count_alpha', 'hit_record', 'hit_vertices', 'maps_of', 'note_alpha', 'thinned',
    'transmission_word',
]

#: The bit of a placement's mask, and of a ray's, for meshes that cast shadows.
CASTS = 1
#: The bit for meshes that reflections show and traced occlusion meets.
SEEN = 2
#: The bit of a placement whose material is alpha-masked: its triangles are candidates for a ray, which commits those
#: its texture's alpha keeps. No ray's mask has it.
TESTED = 4
#: The bits that the rays which are samples of an estimate (the bounce light, occlusion, the reflections of rough
#: surfaces and the soft shadows of sampled lights) are traced with, for what they see and what casts: every placement
#: has them where it has :data:`SEEN` and :data:`CASTS`, except a masked mesh that is placed beside a thinned copy of
#: itself (:func:`thinned`), whose copy alone has them.
THINNED_SEEN = 8
THINNED_CASTS = 16
#: The bits of a caster that does not glow, which the shadow rays toward the lights made from glowing shapes
#: (``lights.emissive``) are traced with in place of :data:`CASTS` and :data:`THINNED_CASTS` (``light_casts`` of
#: ``shaders/slang/_frame.slang``): a glowing shape does not shadow its own light, and every other caster shadows it
#: however near the light it is.  A caster is given to :meth:`FrameRays.update` as glowing by a fourth item, True.
DARK_CASTS = 32
THINNED_DARK_CASTS = 64
#: The bit of a placement of glass, with the record of its material, for the rays that follow light through it
#: (``shaders/slang/_lit_glass.slang``); no other ray's mask has it.
GLASS = 128
#: The share of its triangles a thinned copy keeps from, to and under which a mesh is placed whole and opaque, and is
#: left out.
_WHOLE_ABOVE, _GONE_BELOW = 0.97, 0.02
#: The texels of a picture a coverage is counted over at most, along each side.
_COVERAGE_SIDE = 256
#: The seconds a frame spends making the structures of new geometry: the rest are made in the frames after it, and rays
#: miss them until then.
BUILD_SECONDS = 0.003
#: The same for the frames before the pass has drawn all that it was first given
#: (:data:`~OpenGLContext.passes.device.framedraws.LOADING_SECONDS`): a loading phase builds in slices of this many
#: seconds.
LOADING_BUILD_SECONDS = 0.05

#: The vertices of meshes new to the hit buffers that a frame takes in, and at least one mesh: the rest come in the
#: frames after it.
NEW_VERTICES = 120_000

#: The textures a frame's hit records read from, the first of them white: ``HIT_TEXTURES`` of _rt_scene_hit.slang.
HIT_TEXTURES = 1024
#: The floats of a vertex a hit reads: position, normal, first coordinates, colour, second coordinates.
VERTEX_FLOATS = 14
#: The bytes of a ``HitRecord``: three vectors of factors, three of integers and two rows of a transform for each map.
RECORD_BYTES = 12 * 16
#: The vertices, indices and records the buffers hold at least; a buffer is made for half as much again as it is given.
VERTEX_ROOM, INDEX_ROOM, RECORD_ROOM = 1 << 16, 3 << 16, 1 << 8
#: The records a buffer is made for, for each one it is given: the rest is room for the meshes that arrive and for the
#: copies of the records of meshes that are joined (:meth:`_HitRecords.run`).
RECORD_SPARE = 2
#: How many calls to :meth:`_HitMeshes.place` a mesh may go unplaced before its room in the hit buffers is given to
#: meshes that arrive.
STALE = 90
#: The bytes of hit vertices kept in memory for meshes whose room was given up.  A mesh that is placed again (a level of
#: detail, a tile that comes back into view) is written from them; making the vertices of one again takes about 0.2 ms.
SPARE_BYTES = 64 << 20
#: The maps a hit samples, as their places in :data:`~OpenGLContext.passes.device.framescene.MAP_CHANNELS`.
_MAPS = (0, 1, 4)
#: Where the rows of the texture transforms and the material's flag bits (``Mapping.x3d.x``) are in a ``Mapping`` block.
_ROWS_AT, _FLAGS_AT = 16, 288
#: Where the glass of a ``Mapping`` block starts: the transmission, the index of refraction, the thickness and the
#: dispersion, then the attenuation colour and its distance.
_GLASS_AT = 144
#: Where the translucency of a ``Mapping`` block starts: the tint, then the factor of
#: KHR_materials_diffuse_transmission.
_TRANSLUCENCY_AT = 272
#: The flag of glTF's specular-glossiness workflow.
_SPECULAR_GLOSSINESS = 512
#: The flag of a material the weather does not wet (``pbrpass.DRY_BIT``).
_DRY = 2048


class HitMaterial(NamedTuple):
    """What a ray that meets a draw reads of it: the material half of its object block, its ``Mapping`` block and its
    maps.

    ``mapping`` is None for a draw with none, whose maps are read at the first coordinate set, and ``zone`` the place
    in the frame's table of zone states of the environment layers that reach the draw, 0 for none.  The lights the
    draw is outside the scope of are in the tail.  ``glass`` is whether the draw is glass, which only the rays that
    follow light through glass meet (:data:`GLASS`).
    """

    tail: bytes
    mapping: Optional[bytes]
    resources: Any
    zone: int = 0
    glass: bool = False


def maps_of(material: HitMaterial) -> list[Optional[Texture]]:
    """The base colour, metallic-roughness and emissive textures ``material`` samples, None for each it has not."""
    bound = int(np.frombuffer(material.tail, np.float32, 1, 2 * 16 + 8)[0] + 0.5)
    if material.resources is None:
        return [None] * len(_MAPS)
    return [material.resources.textures[channel] if bound & (1 << channel) else None for channel in _MAPS]


def _coordinates(mapping: Optional[bytes], channel: int) -> tuple[int, np.ndarray]:
    """The coordinate set map ``channel`` reads and the two rows applied to it."""
    rows = np.array([(1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0)], np.float32)
    if mapping is None:
        return 0, rows
    word = int(np.frombuffer(mapping, np.uint32, 1, 4 * (channel // 6))[0])
    code = (word >> (5 * (channel % 6))) & 31
    slot = code >> 2
    if slot:
        rows = np.frombuffer(mapping, np.float32, 8, _ROWS_AT + (2 * slot - 2) * 16).reshape(2, 4)
    return int(code & 3 == 1), rows


def cutoff_of(material: HitMaterial, mapped: bool = True) -> float:
    """The alpha cutoff a ray applies to the texel's alpha times the vertex's, for a material that is alpha-masked
    (glTF's ``MASK``); 0 for one that is opaque to rays.

    The raster pass keeps a pixel whose alpha, the base colour factor's times the map's and the vertex colour's where
    the material has them, is at least the cutoff.  A ray reads the map's and the vertex colour's, so the cutoff it
    applies is the material's over the factor's: above 1 where the factor is under the cutoff and nothing is kept.  A
    material with a cutoff whose alpha is one number everywhere, a factor at least the cutoff with no map and no vertex
    colours, is opaque. ``mapped`` False takes the base colour map to be one the ray cannot read (it has no place in the
    table of textures), so that its alpha is 1.
    """
    tail = np.frombuffer(material.tail, np.float32, 20).reshape(5, 4)
    cutoff, factor = float(tail[3, 3]), float(tail[0, 3])
    if not cutoff > 0.0:
        return 0.0
    if (not mapped or maps_of(material)[0] is None) and not tail[2, 3] > 0.5 and factor >= cutoff:
        return 0.0
    return min(cutoff / factor, 2.0) if factor > 0.0 else 2.0


def transmission_word(mapping: Optional[bytes]) -> int:
    """The diffuse transmission of a ``Mapping`` block as a word of a hit record: the factor in the top byte and the
    tint's red, green and blue below it; 0 for a material with none.
    """
    if mapping is None:
        return 0
    tint, factor = (
        np.frombuffer(mapping, np.float32, 3, _TRANSLUCENCY_AT),
        float(np.frombuffer(mapping, np.float32, 1, _TRANSLUCENCY_AT + 12)[0]),
    )
    if not factor > 0.0:
        return 0
    red, green, blue = (int(round(min(max(float(v), 0.0), 1.0) * 255.0)) for v in tint)
    return int(round(min(factor, 1.0) * 255.0)) << 24 | red << 16 | green << 8 | blue


def glass_rows(mapping: Optional[bytes]) -> np.ndarray:
    """What a ray inside glass of the ``Mapping`` block ``mapping`` needs of it, as two rows of a hit record: the light
    absorbed to a world unit in red, green and blue and the index of refraction, then in the last place 1 for glass with
    a volume and 2 for a thin wall, one whose material's thickness is 0."""
    rows = np.zeros((2, 4), np.float32)
    rows[0, 3], rows[1, 3] = 1.5, 2.0
    if mapping is not None:
        _transmission, ior, thickness, _dispersion, red, green, blue, distance = np.frombuffer(
            mapping, np.float32, 8, _GLASS_AT
        )
        rows[0, 3] = max(float(ior), 1.0)
        if thickness <= 0.0:
            return rows
        rows[1, 3] = 1.0
        if distance > 0.0:
            rows[0, :3] = -np.log(np.clip((red, green, blue), 1e-4, 1.0)) / distance
    return rows


def _flags_of(mapping: Optional[bytes]) -> int:
    """The material's flag bits of a ``Mapping`` block, 0 for a draw with none."""
    if mapping is None:
        return 0
    return int(np.frombuffer(mapping, np.float32, 1, _FLAGS_AT)[0] + 0.5)


_ALPHAS: weakref.WeakKeyDictionary[Texture, np.ndarray] = weakref.WeakKeyDictionary()


class AlphaCounts(NamedTuple):
    """The alpha of a picture, counted: how many of its sampled texels have each alpha, None where every one is opaque.
    """

    counts: Optional[np.ndarray]


def count_alpha(picture: np.ndarray) -> AlphaCounts:
    """The alpha of the RGBA ``picture``, counted over at most 256 by 256 of its texels; a picture of another kind is
    counted as opaque.
    """
    if picture.ndim != 3 or picture.shape[2] != 4 or picture.dtype != np.uint8:
        return AlphaCounts(None)
    step = max(1, min(picture.shape[0], picture.shape[1]) // _COVERAGE_SIDE)
    alpha = picture[::step, ::step, 3]
    if int(alpha.min()) < 255:
        return AlphaCounts(np.bincount(alpha.ravel(), minlength=256))
    return AlphaCounts(None)


def note_alpha(texture: Texture, picture: np.ndarray, counted: Optional[AlphaCounts] = None) -> None:
    """Remember how many texels of the RGBA ``picture`` uploaded as ``texture`` have each alpha (:func:`count_alpha`, or
    ``counted`` where it was done ahead), where any is not opaque.
    """
    counts = (counted if counted is not None else count_alpha(picture)).counts
    if counts is not None:
        _ALPHAS[texture] = counts


def coverage_of(material: HitMaterial) -> Optional[float]:
    """The share of the texels of ``material``'s base colour map that its alpha cutoff keeps, None where the map's alpha
    was not counted (:func:`note_alpha`).
    """
    texture = maps_of(material)[0]
    counts = None if texture is None else _ALPHAS.get(texture)
    if counts is None:
        return None
    # a texel keeps where its alpha, in 255ths, is at least the cutoff, in 254ths (_ray_alpha.slang)
    cutoff = cutoff_of(material)
    if cutoff > 1.0:
        return 0.0
    first = int(np.ceil(int(round(cutoff * 254.0)) * 255.0 / 254.0 - 1e-9))
    return float(counts[first:].sum()) / float(counts.sum())


def thinned(geometry: RayGeometry, share: float) -> RayGeometry:
    """``geometry`` with the triangles of a share ``share`` of its cards kept: a card is a pair of triangles, kept or
    dropped together by a number hashed from its place.

    A dropped triangle is left in place with all its corners at one vertex, which no ray meets, so that the triangles
    are numbered as they were and a hit reads the same record and vertices.
    """
    cards = np.arange(len(geometry.indices), dtype=np.uint64) // 2
    chance = ((cards * np.uint64(2654435761)) & np.uint64(0xFFFFFFFF)).astype(np.float64) / 4294967296.0
    kept = chance < share
    indices = np.where(kept[:, None], geometry.indices, geometry.indices[:, :1])
    return RayGeometry(geometry.positions, indices)


def hit_record(material: HitMaterial, first_vertex: int, first_index: int, places: Mapping[int, int]) -> bytes:
    """The ``HitRecord`` of ``material`` on a mesh whose vertices and indices start where given.

    ``places`` gives the table's place of the texture in each map, by the map's number (0 base colour,
    1 metallic-roughness, 2 emissive); a map with no place is not sampled.
    """
    base, emissive, params, flags, scope = np.frombuffer(material.tail, np.float32, 20).reshape(5, 4)
    factors = np.zeros((3, 4), np.float32)
    factors[0, :3] = base[:3]
    factors[0, 3] = 1.0 if _flags_of(material.mapping) & _DRY else 0.0
    factors[1, :3] = emissive[:3]
    factors[1, 3] = params[0]
    factors[2] = (params[1], 1.0 if flags[0] > 0.5 else 0.0, params[3], 1.0 if scope[2] > 0.5 else 0.0)
    if _flags_of(material.mapping) & _SPECULAR_GLOSSINESS:
        # No metal, and a roughness of 1 less the glossiness.
        factors[1, 3], factors[2, 0] = 0.0, 1.0 - params[1]
    words = np.zeros((3, 4), np.uint32)
    words[1] = (first_vertex, first_index, material.zone, int(scope[0] + 0.5))
    rows = np.zeros((6, 4), np.float32)
    for number, channel in enumerate(_MAPS):
        words[0, number] = places[number] + 1 if number in places else 0
        words[2, number], rows[2 * number:2 * number + 2] = _coordinates(material.mapping, channel)
    words[0, 3] = transmission_word(material.mapping)
    cutoff = cutoff_of(material, 0 in places)
    if cutoff > 0.0:
        # a cutoff over 1 keeps nothing: 255 in 254ths is over the largest alpha
        words[2, 3] = 1 + (255 if cutoff > 1.0 else int(round(cutoff * 254.0)))
    if material.glass:
        # In place of the transform of an emissive map, which no ray reads of glass.
        words[0, 2] = 0
        rows[4:6] = glass_rows(material.mapping)
    return factors.tobytes() + words.tobytes() + rows.tobytes()


def hit_vertices(arrays: Any, packed_data: Optional[tuple[bytes, int, np.ndarray]] = None) -> np.ndarray:
    """``arrays`` (:class:`ComposedArrays`) as the ``(n, 14)`` floats a hit interpolates, from their packed vertices
    where those are at hand.

    The floats are those of :func:`~OpenGLContext.passes.device.framescene.vertex_data` (position, normal, texture
    coordinates, colour) and the second texture coordinates.
    """
    if packed_data is not None:
        packed, count, _indices = packed_data
        rows = np.zeros((count, VERTEX_FLOATS), np.float32)
        rows[:, :12] = np.frombuffer(packed, np.float32).reshape(count, -1)
    else:
        attributes = arrays.attributes
        positions = np.asarray(attributes['POSITION'], dtype=np.float32).reshape(-1, 3)
        count = len(positions)
        rows = np.empty((count, VERTEX_FLOATS), np.float32)
        rows[:, 0:3] = positions
        rows[:, 3:6] = np.asarray(attributes['NORMAL'], dtype=np.float32).reshape(-1, 3)
        uv = attributes.get('TEXCOORD_0')
        rows[:, 6:8] = 0.0 if uv is None else np.asarray(uv, dtype=np.float32).reshape(count, 2)
        rows[:, 8:12] = 1.0
        colours = attributes.get('COLOR_0')
        if colours is not None:
            colours = np.asarray(colours, dtype=np.float32).reshape(count, -1)
            rows[:, 8:8 + colours.shape[1]] = colours
        rows[:, 12:14] = 0.0
    second = arrays.attributes.get('TEXCOORD_1')
    if second is not None:
        rows[:, 12:14] = np.asarray(second, np.float32).reshape(count, 2)
    return rows


class _HitMeshes:
    """The vertices and indices of the meshes hit records name, in two buffers whose ranges a mesh gives back when it is
    collected.

    Where what arrives does not fit the ranges that are free, the room of the meshes not placed for :data:`STALE` calls
    is given back first.  Where the free ranges together are still too small for it, the buffers are made larger, at
    least twice as large, and what they hold is copied into them where it was: no mesh moves.  Where the free ranges
    together hold it and none is long enough, which is also so of the buffer that was not made larger, the buffers are
    made again with every mesh held side by side, which moves them all.  A scene whose meshes come and go within what it
    holds never makes them again.

    A buffer is made no larger than a shader of the device can be given
    (:attr:`~OpenGLContext.render.device.Device.storage_limit`): :meth:`has_room` says whether a mesh fits what is left.
    """

    def __init__(self, device: Device) -> None:
        self.device = device
        self.vertices: Optional[Buffer] = None
        self.indices: Optional[Buffer] = None
        #: Where the vertices and the indices of each mesh held start.
        self.starts: weakref.WeakKeyDictionary[Any, tuple[int, int]] = weakref.WeakKeyDictionary()
        self._vertex_ranges = RangeAllocator(1)
        self._index_ranges = RangeAllocator(1)
        #: Set where :meth:`place` made the buffers larger, which the owner clears once it has bound the new ones.
        self.grown = False
        #: The call of :meth:`place` each mesh was last placed in, and the calls made.
        self._last: weakref.WeakKeyDictionary[Any, int] = weakref.WeakKeyDictionary()
        self._calls = 0
        #: The calls that give each mesh's ranges back, which are made when the mesh is collected or its room is taken.
        self._releases: weakref.WeakKeyDictionary[Any, list[weakref.finalize]] = weakref.WeakKeyDictionary()
        #: The meshes whose room was taken since the owner last looked, which it forgets the records of.
        self.evicted: list[Any] = []
        #: Counts the changes of what the buffers hold and where.
        self.version = 0
        #: The vertices and indices of the meshes let in since the last call of :meth:`place`.
        self._let_in = (0, 0)
        #: Set where a mesh did not fit, which has the next call give back the room of the meshes no longer placed.
        self._full = False

    @property
    def most(self) -> tuple[int, int]:
        """The most vertices and indices the buffers hold."""
        limit = int(self.device.storage_limit)
        return limit // (4 * VERTEX_FLOATS), limit // 4

    def has_room(self, vertices: int, indices: int) -> bool:
        """Whether a mesh of ``vertices`` and ``indices`` fits the largest buffers the device takes, beside what is held
        and what this has let in since the last call of :meth:`place`.
        """
        wanted = (self._vertex_ranges.capacity - self._vertex_ranges.free + self._let_in[0] + vertices,
                  self._index_ranges.capacity - self._index_ranges.free + self._let_in[1] + indices)
        if self.vertices is None:
            wanted = (self._let_in[0] + vertices, self._let_in[1] + indices)
        if wanted[0] > self.most[0] or wanted[1] > self.most[1]:
            self._full = True
            return False
        self._let_in = (self._let_in[0] + vertices, self._let_in[1] + indices)
        return True

    def place(self, meshes: Sequence[Any], read: Callable[[Any], tuple[np.ndarray, np.ndarray]],
              also: Optional[Iterable[Any]] = None) -> bool:
        """Hold ``meshes``, whose hit vertices and indices ``read`` gives; True where the buffers were made again with
        the meshes moved.

        ``also`` names the meshes the frame places that ``meshes`` leaves out, which are not given up where room is
        taken.
        """
        self._calls += 1
        self._let_in = (0, 0)
        for mesh in meshes:
            self._last[mesh] = self._calls
        if self._full and also is not None:
            for mesh in also:
                self._last[mesh] = self._calls
        if self._full:
            self._full = False
            self._evict(self._calls - STALE)
        new = [mesh for mesh in meshes if mesh not in self.starts]
        if self.vertices is not None and not new:
            return False
        found = [read(mesh) for mesh in new]
        if self.vertices is not None and self._take(new, found):
            return False
        if self.vertices is not None and also is not None:
            for mesh in also:
                self._last[mesh] = self._calls
        if self.vertices is not None and self._evict(self._calls - STALE) and self._take(new, found):
            return False
        vertices, indices = sum(len(rows) for rows, _corners in found), sum(corners.size for _rows, corners in found)
        if self.vertices is not None and (self._vertex_ranges.free < vertices or self._index_ranges.free < indices):
            self._grow(vertices, indices)
            if self._take(new, found):
                return False
        held = list(self.starts)
        every = [*held, *new]
        found = [read(mesh) for mesh in every]
        vertices, indices = sum(len(rows) for rows, _corners in found), sum(corners.size for _rows, corners in found)
        vertex_room = max(VERTEX_ROOM, vertices + vertices // 2, self._vertex_ranges.capacity if held else 0)
        index_room = max(INDEX_ROOM, indices + indices // 2, self._index_ranges.capacity if held else 0)
        vertex_room, index_room = min(vertex_room, self.most[0]), min(index_room, self.most[1])
        self.vertices = self.device.create_buffer(BufferUsage.STORAGE, vertex_room * 4 * VERTEX_FLOATS)
        self.indices = self.device.create_buffer(BufferUsage.STORAGE, index_room * 4)
        self.version += 1
        for each in held:
            for release in self._releases.pop(each, ()):
                release.detach()
        self.starts = weakref.WeakKeyDictionary()
        self._vertex_ranges, self._index_ranges = RangeAllocator(vertex_room), RangeAllocator(index_room)
        taken = self._take(every, found)
        assert taken, 'has_room lets in no more than the largest buffers hold'
        return True

    def _evict(self, before: int) -> bool:
        """Give back the room of the meshes last placed before call ``before``; True where there were any."""
        stale = [mesh for mesh in self.starts if self._last.get(mesh, 0) < before]
        self.version += bool(stale)
        for mesh in stale:
            for release in self._releases.pop(mesh, ()):
                release()
            del self.starts[mesh]
            self.evicted.append(mesh)
        return bool(stale)

    def _grow(self, vertices: int, indices: int) -> None:
        """Make each buffer that cannot hold ``vertices`` or ``indices`` more at least twice as large, or as large as
        the device takes, keeping what it holds where it is.
        """
        assert self.vertices is not None and self.indices is not None
        self.version += 1
        if self._vertex_ranges.free < vertices:
            room = self._vertex_ranges.capacity
            room = min(room + max(room, vertices), self.most[0])
            self.vertices = self._enlarged(self.vertices, room * 4 * VERTEX_FLOATS)
            self._vertex_ranges.grow(room)
        if self._index_ranges.free < indices:
            room = self._index_ranges.capacity
            room = min(room + max(room, indices), self.most[1])
            self.indices = self._enlarged(self.indices, room * 4)
            self._index_ranges.grow(room)
        self.grown = True

    def _enlarged(self, old: Buffer, size: int) -> Buffer:
        """A buffer of ``size`` bytes that begins with what ``old`` holds."""
        enlarge = getattr(self.device, 'enlarge_buffer', None)
        if enlarge is not None:
            return cast('Buffer', enlarge(old, size))
        made = self.device.create_buffer(BufferUsage.STORAGE, size)
        made.write(np.frombuffer(old.read(old.size), np.uint8))  # type: ignore[attr-defined]  # a device that cannot enlarge one reads it back
        return made

    def _take(self, meshes: Sequence[Any], found: Sequence[tuple[np.ndarray, np.ndarray]]) -> bool:
        """Give each of ``meshes`` a range of the buffers and write it there; False, with nothing taken, where they do
        not all fit.
        """
        assert self.vertices is not None and self.indices is not None
        taken: list[tuple[int, int, int, int]] = []
        for rows, corners in found:
            first = self._vertex_ranges.allocate(len(rows)) if len(rows) else 0
            second = self._index_ranges.allocate(corners.size) if corners.size and first is not None else 0
            if first is None or second is None:
                if first is not None and len(rows):
                    self._vertex_ranges.release(first, len(rows))
                for vertex, count, index, indices in taken:
                    self._vertex_ranges.release(vertex, count)
                    self._index_ranges.release(index, indices)
                return False
            taken.append((first, len(rows), second, corners.size))
        self.version += bool(meshes)
        for mesh, (rows, corners), (vertex, count, index, indices) in zip(meshes, found, taken, strict=True):
            self.starts[mesh] = (vertex, index)
            self._last.setdefault(mesh, self._calls)
            releases = self._releases[mesh] = []
            if count:
                releases.append(weakref.finalize(mesh, self._vertex_ranges.release, vertex, count))
            if indices:
                releases.append(weakref.finalize(mesh, self._index_ranges.release, index, indices))
            self.vertices.write(rows, vertex * 4 * VERTEX_FLOATS)
            self.indices.write(corners.ravel(), index * 4)
        return True


def _forget(owner: 'weakref.ref[_HitRecords]', generation: int, keys: list[tuple[Any, ...]]) -> None:
    """Give back the records of a mesh that has been collected."""
    held = owner()
    if held is not None and held.generation == generation:
        held.forget(keys)


class _HitRecords:
    """The numbers of the hit records of ``(mesh, *material)`` and the places of the textures they read, each kept while
    its mesh is.

    A record or a place that a mesh gave back is the next one given, so the buffer and the table of textures stay as
    made while the meshes that are drawn come and go within what they hold.
    """

    def __init__(self, white: Texture) -> None:
        self.white = white
        self.generation = 0
        #: Counts the changes of the records held.
        self.version = 0
        #: Set where the textures of the table changed, which the owner clears once it has made them known.
        self.dirty = True
        self.reset()

    def reset(self) -> None:
        """Hold nothing: every record is made again."""
        self.generation += 1
        self.version += 1
        self._slots: dict[tuple[Any, ...], int] = {}
        self._places_of: dict[int, tuple[int, ...]] = {}
        #: The bytes of the record in each slot, and the first slot of each run of copies by the slots it copies.
        self._bytes: dict[int, bytes] = {}
        self._runs: dict[tuple[int, ...], int] = {}
        self._table: dict[Texture, int] = {self.white: 0}
        self._holders: dict[int, int] = {}
        #: The texture of each place of the table, the white one where none.
        self.by_place: list[Texture] = [self.white]
        self._free_places: list[int] = []
        self._free_slots: list[int] = []
        self._next = 0
        self._keys_of: weakref.WeakKeyDictionary[Any, list[tuple[Any, ...]]] = weakref.WeakKeyDictionary()
        self.dirty = True

    @staticmethod
    def _key(entry: tuple[Any, ...]) -> tuple[Any, ...]:
        return (weakref.ref(entry[0]), *entry[1:])

    def slot(self, entry: tuple[Any, ...]) -> int:
        """The number of the record of ``entry``, ``(mesh, *material)``."""
        return self._slots[self._key(entry)]

    def holds(self, entry: tuple[Any, ...]) -> bool:
        return self._key(entry) in self._slots

    def fits(self, entries: Sequence[tuple[Any, ...]], room: int) -> bool:
        """Whether records for ``entries`` and the textures they read fit ``room`` records and the table."""
        if len(entries) > len(self._free_slots) + room - self._next:
            return False
        fresh = {texture for entry in entries for texture in maps_of(HitMaterial(*entry[1:]))
                 if texture is not None and texture not in self._table}
        return len(fresh) <= HIT_TEXTURES - len(self._table)

    def add(self, entry: tuple[Any, ...], starts: tuple[int, int]) -> tuple[int, bytes, bool]:
        """Hold ``entry`` and answer its record's number, its bytes and whether a map was left out for want of room in
        the table.
        """
        mesh, material = entry[0], HitMaterial(*entry[1:])
        places: dict[int, int] = {}
        over = False
        for number, texture in enumerate(maps_of(material)):
            if texture is None:
                continue
            place = self._table.get(texture)
            if place is None:
                if self._free_places:
                    place = self._free_places.pop()
                elif len(self.by_place) < HIT_TEXTURES:
                    place = len(self.by_place)
                    self.by_place.append(texture)
                else:
                    over = True
                    continue
                self._table[texture] = place
                self.by_place[place] = texture
                self.dirty = True
            places[number] = place
        self.version += 1
        slot = self._free_slots.pop() if self._free_slots else self._next
        if slot == self._next:
            self._next += 1
        key = self._key(entry)
        self._slots[key] = slot
        held = tuple(set(places.values()))
        self._places_of[slot] = held
        for place in held:
            self._holders[place] = self._holders.get(place, 0) + 1
        keys = self._keys_of.get(mesh)
        if keys is None:
            keys = self._keys_of[mesh] = []
            weakref.finalize(mesh, _forget, weakref.ref(self), self.generation, keys)
        keys.append(key)
        record = self._bytes[slot] = hit_record(material, *starts, places)
        return slot, record, over

    def run(self, slots: tuple[int, ...], room: int) -> tuple[Optional[int], bytes]:
        """The number of the first of consecutive records that are copies of those in ``slots``, and the bytes to write
        there where they are new.

        A shader reads the record of a part of joined geometry as the placement's first record plus the part's number.
        The number is None where ``room`` records have none left for the run.  A run is kept while every record it
        copies is.
        """
        found = self._runs.get(slots)
        if found is not None:
            return found, b''
        if self._next + len(slots) > room:
            return None, b''
        found = self._runs[slots] = self._next
        self._next += len(slots)
        return found, b''.join(self._bytes[slot] for slot in slots)

    def forget_mesh(self, mesh: Any) -> None:
        """Give back the records of ``mesh``, which is no longer where they say."""
        keys = self._keys_of.pop(mesh, None)
        if keys:
            self.forget(keys)

    def forget(self, keys: Sequence[tuple[Any, ...]]) -> None:
        """Give back the records of ``keys``, the runs that copy them and the places of the textures nothing else reads.
        """
        gone: set[int] = set()
        for key in keys:
            slot = self._slots.pop(key, None)
            if slot is None:
                continue
            self.version += 1
            gone.add(slot)
            self._bytes.pop(slot, None)
            self._free_slots.append(slot)
            for place in self._places_of.pop(slot, ()):
                left = self._holders[place] - 1
                if left:
                    self._holders[place] = left
                    continue
                del self._holders[place]
                del self._table[self.by_place[place]]
                self.by_place[place] = self.white
                self._free_places.append(place)
                self.dirty = True
        if gone:
            for slots in [slots for slots in self._runs if not gone.isdisjoint(slots)]:
                first = self._runs.pop(slots)
                self._free_slots.extend(range(first, first + len(slots)))


def alpha_layout(first: int, stage: ShaderStages = ShaderStages.FRAGMENT) -> tuple[BindingLayout, ...]:
    """The five bindings a pipeline that traces rays reads alpha-masked materials through (``_ray_alpha.slang``),
    numbered from ``first``: the hit records, the vertices, the indices, the table of textures and its sampler.
    """
    return (
        BindingLayout(first, BindingKind.STORAGE, stage),
        BindingLayout(first + 1, BindingKind.STORAGE, stage),
        BindingLayout(first + 2, BindingKind.STORAGE, stage),
        BindingLayout(first + 3, BindingKind.TEXTURE_TABLE, stage, count=HIT_TEXTURES),
        BindingLayout(first + 4, BindingKind.SAMPLER, stage),
    )


#: A caster as :meth:`FrameRays.update` takes it: ``(mesh, world)``, ``(mesh, world, material)`` or ``(mesh, world,
#: material, glows)``, where ``glows`` says that the shape is made into lights (``lights.emissive``) and leaves
#: :data:`DARK_CASTS` off it.
Caster = (
    tuple[Any, np.ndarray]
    | tuple[Any, np.ndarray, Optional[HitMaterial]]
    | tuple[Any, np.ndarray, Optional[HitMaterial], bool]
)
#: A placement reflections show, ``(mesh, world, material)``.
Shown = tuple[Any, np.ndarray, Optional[HitMaterial]]


class FixedParts(NamedTuple):
    """Fixed placements as parts, each named by a hashable key that names the same placements for as long as it is
    given.

    ``casters`` and ``seen`` answer what one part places, given its key, as :meth:`FrameRays.update` takes those
    arguments.
    """

    keys: Sequence[Hashable]
    casters: Callable[[Hashable], Iterable[Caster]]
    seen: Callable[[Hashable], Iterable[Shown]]


class Fixed:
    """Placements that are the same while their ``token`` is, which a frame hands over without making them.

    ``casters`` and ``seen`` make what :meth:`FrameRays.update` takes under those names; they are called only where the
    token is not the one the scene last placed.  ``parts``, where given, answers the same placements as
    :class:`FixedParts`: a frame whose token is another then asks for the parts whose keys it has not placed and lets go
    of those whose keys are gone, so that the work of shapes arriving and leaving is in proportion to how many do.
    """

    __slots__ = ('casters', 'parts', 'seen', 'token')

    def __init__(self, token: Any, casters: Callable[[], Iterable[Caster]], seen: Callable[[], Iterable[Shown]],
                 parts: Optional[Callable[[], FixedParts]] = None) -> None:
        self.token = token
        self.casters = casters
        self.seen = seen
        self.parts = parts

    @classmethod
    def in_parts(cls, token: Any, parts: Callable[[], FixedParts]) -> Fixed:
        """The placements of ``parts``, the same while ``token`` is."""
        def casters() -> Iterable[Caster]:
            found = parts()
            return itertools.chain.from_iterable(map(found.casters, found.keys))

        def seen() -> Iterable[Shown]:
            found = parts()
            return itertools.chain.from_iterable(map(found.seen, found.keys))

        return cls(token, casters, seen, parts)


class MovedEntry(NamedTuple):
    """A mesh whose place changes from frame to frame: whether it is a caster, the material of its alpha test where it
    is a caster that has one, and the material reflections show it with (None where only occlusion meets it); ``glows``
    says that the caster is made into lights, as the fourth item of a :data:`Caster` does.

    ``posed`` is the geometry of a mesh the device poses (a skinned figure's
    :class:`~OpenGLContext.render.rays.PosedRayGeometry`), placed in place of the mesh's own triangles: a caster that
    reflections do not show, its record where it is masked naming the mesh's triangles.
    """

    mesh: Any
    cast: bool
    cast_material: Optional['HitMaterial']
    seen_material: Optional['HitMaterial']
    posed: Optional[PosedRayGeometry] = None
    glows: bool = False
    #: Whether rays that are not shadows meet the mesh: false for a blended one, which reflections and occlusion pass
    #: by.
    seen: bool = True


class Moved:
    """Placements that move every frame while what they are stays: ``entries`` and the order they are in are the same
    while ``token`` is.

    ``entries`` lists the :class:`MovedEntry` of each, called only where the token is not the one the scene last placed
    them for, and ``places`` answers each entry's row-vector 4x4 world matrix as an ``(n, 4, 4)`` array, once a frame.
    Nothing is made for an entry in a frame that moves it.
    """

    __slots__ = ('entries', 'places', 'token')

    def __init__(self, token: Any, entries: Callable[[], Sequence[MovedEntry]],
                 places: Callable[[], np.ndarray]) -> None:
        self.token = token
        self.entries = entries
        self.places = places


class _MovedSet:
    """What :class:`FrameRays` made of a :class:`Moved` for its token: what each entry places, the records it wants, and
    the columns made over the records.
    """

    __slots__ = ('columns', 'count', 'follow', 'groups', 'items', 'key', 'lead', 'owners', 'state', 'wanted')

    def __init__(self, key: Any, items: list[tuple[int, RayGeometry, int, Optional[tuple[Any, ...]]]],
                 wanted: dict[tuple[Any, ...], None]) -> None:
        self.key = key
        #: ``(entry, geometry, mask, record's entry)`` of each placement an entry makes.
        self.items = items
        self.wanted = wanted
        self.count = 0
        self.columns: Optional[RayColumns] = None
        #: The entry each column's row is the place of, and the state of the records and meshes the columns were made
        #: at.
        self.owners = np.zeros(0, dtype=np.intp)
        self.state: Optional[tuple[int, int, int]] = None
        #: The entries of each group of rows joined into one, with the geometry of each, and for every row but the first
        #: of a group the entry it is the place of (``follow``) beside the one the group is placed by (``lead``).
        self.groups: list[tuple[tuple[RayGeometry, ...], list[int]]] = []
        self.follow = np.zeros(0, dtype=np.intp)
        self.lead = np.zeros(0, dtype=np.intp)


#: The place of a placement that is not placed yet, and as the bytes a placement is named by.
_UNPLACED = np.eye(4, dtype=np.float32)
_UNPLACED_BYTES = _UNPLACED.tobytes()


class _SpareRows:
    """The hit vertices of meshes that are not in the hit buffers, up to :data:`SPARE_BYTES` of them, the oldest dropped
    first.

    A mesh's vertices are dropped with the mesh.
    """

    def __init__(self) -> None:
        self._rows: dict[weakref.ref, np.ndarray] = {}
        #: The bytes held.
        self.bytes = 0

    def keep(self, mesh: Any, rows: np.ndarray) -> None:
        """Hold ``rows`` as the hit vertices of ``mesh``."""
        key = weakref.ref(mesh, self._drop)
        self._drop(key)
        self._rows[key] = rows
        self.bytes += rows.nbytes
        while self.bytes > SPARE_BYTES:
            self._drop(next(iter(self._rows)))

    def take(self, mesh: Any) -> Optional[np.ndarray]:
        """The hit vertices held for ``mesh``, which are then no longer held; None where there are none."""
        return self._drop(weakref.ref(mesh))

    def _drop(self, key: weakref.ref) -> Optional[np.ndarray]:
        rows = self._rows.pop(key, None)
        if rows is not None:
            self.bytes -= rows.nbytes
        return rows


#: A placement's geometry and its world matrix as bytes, which a frame places once, and what a frame gathers of it: its
#: mask and the record it names.
PlaceKey = tuple[RayGeometry, bytes]
Gathered = tuple[int, Optional[tuple[Any, ...]]]


class _Part:
    """What one part of a :class:`FixedParts` placed when it was gathered, and the records it wanted."""

    __slots__ = ('placed', 'wanted')

    def __init__(self, placed: dict[PlaceKey, Gathered], wanted: dict[tuple[Any, ...], None]) -> None:
        self.placed = placed
        self.wanted = wanted


class _Batch:
    """The placements that arrived in one frame, which are joined among themselves
    (:mod:`~OpenGLContext.passes.rayjoin`) under the set ``name``.
    """

    __slots__ = ('groups', 'keys', 'name', 'waiting')

    def __init__(self, name: str) -> None:
        self.name = name
        self.keys: dict[PlaceKey, None] = {}
        #: Each group joined: its placement and the rows it stands for.
        self.groups: dict[RayPlacement, list[RayPlacement]] = {}
        #: Whether a group of the batch was left out of the last join for want of its structure.
        self.waiting = False


class _Rows:
    """What a frame placed of one place key: its mask and data, and its placements, which have a hit record where
    ``recorded``.
    """

    __slots__ = ('data', 'mask', 'placements', 'recorded')

    def __init__(self, mask: int, data: int, placements: list[RayPlacement], recorded: bool) -> None:
        self.mask = mask
        self.data = data
        self.placements = placements
        self.recorded = recorded


class _HeldParts:
    """The fixed placements a :class:`FrameRays` gathered from :class:`FixedParts`, and the block it made of them.

    Each part is gathered by itself, and a place key that more than one part places is gathered again from those parts
    together, in the order of their keys, so that what is placed is what one gathering of every part places.  The block
    is made from its parent by the place keys that changed (:meth:`~OpenGLContext.render.rays.RayBlock.extended`); the
    placements that arrive together are joined among themselves.
    """

    def __init__(self, shown: bool) -> None:
        self.shown = shown
        self.parts: dict[Hashable, _Part] = {}
        #: The parts that place each place key, in the order they were gathered, and what is placed of each.
        self.owners: dict[PlaceKey, list[Hashable]] = {}
        self.placed: dict[PlaceKey, Gathered] = {}
        #: The records wanted, each with how many parts want it, and the records each place key gathered from several
        #: parts wants.
        self.wanted: dict[tuple[Any, ...], None] = {}
        self._counts: dict[tuple[Any, ...], int] = {}
        self.joint: dict[PlaceKey, tuple[tuple[Any, ...], ...]] = {}
        #: The parts gathered while the frame left something out for want of room, which the next frame gathers again.
        self.again: dict[Hashable, None] = {}
        #: The place keys whose placements the block does not have as they are now.
        self.changed: dict[PlaceKey, None] = {}
        #: The block, the records it was made against, and the version of the joins it was last joined at.
        self.block: Optional[RayBlock] = None
        self.records: tuple[Any, int] = (None, 0)
        self.joins_version = 0
        self.rows: dict[PlaceKey, _Rows] = {}
        self.now: dict[PlaceKey, tuple[int, int]] = {}
        self.batch_of: dict[PlaceKey, _Batch] = {}
        self.batches: dict[str, _Batch] = {}
        #: The group placement each joined row is part of, and the placements the block holds.
        self.grouped: dict[RayPlacement, RayPlacement] = {}
        self.out: dict[RayPlacement, None] = {}
        #: The placements the block gains and loses as it is made again.
        self._came: dict[RayPlacement, None] = {}
        self._gone: dict[RayPlacement, None] = {}

    def want(self, records: Iterable[tuple[Any, ...]], fresh: dict[tuple[Any, ...], None]) -> None:
        """Count ``records`` as wanted once more; those not wanted before go to ``fresh`` too."""
        counts = self._counts
        for record in records:
            count = counts.get(record, 0)
            if not count:
                self.wanted[record] = fresh[record] = None
            counts[record] = count + 1

    def unwant(self, records: Iterable[tuple[Any, ...]]) -> None:
        """Count ``records`` as wanted once less."""
        counts = self._counts
        for record in records:
            count = counts[record] - 1
            if count:
                counts[record] = count
            else:
                del counts[record], self.wanted[record]

    def take(self, key: Hashable, part: _Part, fresh: dict[tuple[Any, ...], None]) -> None:
        """Hold ``part`` under ``key``."""
        self.parts[key] = part
        for place in part.placed:
            self.owners.setdefault(place, []).append(key)
            self.changed[place] = None
        self.want(part.wanted, fresh)

    def drop(self, key: Hashable) -> None:
        """Let go of the part of ``key``."""
        part = self.parts.pop(key)
        for place in part.placed:
            owners = self.owners[place]
            owners.remove(key)
            if not owners:
                del self.owners[place]
            self.changed[place] = None
        self.unwant(part.wanted)

    def emit(self, placement: RayPlacement) -> None:
        """Put ``placement`` in the block."""
        self.out[placement] = None
        if placement in self._gone:
            del self._gone[placement]
        else:
            self._came[placement] = None

    def retract(self, placement: RayPlacement) -> None:
        """Take ``placement`` out of the block."""
        del self.out[placement]
        if placement in self._came:
            del self._came[placement]
        else:
            self._gone[placement] = None

    def extended(self) -> RayBlock:
        """The block of the placements put in it, made from the block before by what came and went."""
        came, gone = list(self._came), list(self._gone)
        self._came, self._gone = {}, {}
        if self.block is None:
            self.block = RayBlock(list(self.out))
        elif came or gone:
            self.block = self.block.extended(came, gone)
        return self.block

    def ungroup(self, batch: _Batch, group: RayPlacement) -> list[RayPlacement]:
        """Take the group placement ``group`` of ``batch`` out of the block and put its rows back in it; its rows."""
        members = batch.groups.pop(group)
        self.retract(group)
        for member in members:
            del self.grouped[member]
            self.emit(member)
        return members


class FrameRays:
    """The ray scene of one device's frames, and the records and buffers a hit is shaded from."""

    def __init__(self, device: Device, white: Optional[Texture] = None, alpha_tests: bool = True,
                 alpha_thinned: bool = False,
                 joined: bool = True) -> None:
        self.device = device
        #: Whether a mesh whose material is alpha masked is alpha tested by the rays that meet it (:data:`TESTED`);
        #: False places it as an opaque mesh.
        self.alpha_tests = alpha_tests
        #: Whether a masked mesh is placed beside a copy of it that keeps the share of its triangles the picture's alpha
        #: keeps, which the rays that are samples of an estimate meet in place of it (:data:`THINNED_SEEN`).
        self.alpha_thinned = alpha_thinned
        #: The material block, resources and share of its picture each masked material of a geometry keeps, and its
        #: thinned copies by the share they keep in 64ths.
        self._coverage: weakref.WeakKeyDictionary[RayGeometry, list[tuple[bytes, Any, float]]] = (
            weakref.WeakKeyDictionary()
        )
        self._thinned: weakref.WeakKeyDictionary[RayGeometry, dict[int, RayGeometry]] = weakref.WeakKeyDictionary()
        self.scene = device.create_ray_scene()
        self.scene.build_seconds = BUILD_SECONDS
        #: Which of the fixed and the moving placements are traced as the parts of one structure; None where each is
        #: traced by itself.
        self._joins = rayjoin.RayJoins(self.scene) if joined else None
        #: The records of the runs that found no room, which the next records written make.
        self._short = 0
        #: Counts the changes of the scene's structure, the buffers and the table, so that a bind group naming them is
        #: made again, and every change of what the scene holds, which a filter of what rays met starts its frames again
        #: by.
        self.serial = 0
        self.version = 0
        self._scene_version = 0
        self._white = white
        #: What the alpha bindings are made of before any record is written, and the sampler that reads the textures.
        self._nothing: Optional[Buffer] = None
        self._sampler: Optional[Sampler] = None
        self._geometry: weakref.WeakKeyDictionary[Any, RayGeometry] = weakref.WeakKeyDictionary()
        #: The hit vertices of the meshes in the hit buffers, and of those whose room was given up.
        self._vertices: weakref.WeakKeyDictionary[Any, np.ndarray] = weakref.WeakKeyDictionary()
        self._spare = _SpareRows()
        self._meshes = _HitMeshes(device)
        self._held: Optional[_HitRecords] = None
        #: The vertices of the meshes a frame takes in as new, the meshes it took in, and how many it left for the
        #: frames after it.
        self._arrived = 0
        self._arrivals: weakref.WeakSet[Any] = weakref.WeakSet()
        self.waiting = 0
        #: Whether a mesh was left out because the largest buffers the device takes are full, which is logged once.
        self.full = False
        #: Whether the scene has had every structure made once: the first load, which builds in
        #: :data:`LOADING_BUILD_SECONDS` slices, is over.  Geometry that arrives afterwards (a world that streams in) is
        #: built in :data:`BUILD_SECONDS` slices, so a frame stays short while tiles keep coming.
        self.drained = False
        #: The mask and data of each placement of the scene as it was last set, by its geometry and matrix.
        self._placed: Optional[dict[tuple[RayGeometry, bytes], tuple[int, int]]] = None
        self._placements: dict[tuple[RayGeometry, bytes, int, int], RayPlacement] = {}
        #: The block the fixed placements were made into, with the fixed placements and the state of the records it was
        #: made at, and the block the scene was last set with.
        self._block: Optional[tuple[dict, tuple[int, int, int], RayBlock, dict]] = None
        self._placed_block: Optional[RayBlock] = None
        self._placed_own: Optional[dict] = None
        #: The placements of the last :class:`Fixed` given: its token, whether it was placed with materials, and what it
        #: placed and wanted.
        self._fixed: Optional[tuple[Any, bool, dict, dict]] = None
        #: What was gathered and placed of the parts of the last :class:`Fixed` given in parts, and the numbers of the
        #: sets its batches are joined in.
        self._parts: Optional[_HeldParts] = None
        self._batch_numbers = itertools.count()
        #: What the last :class:`Moved` was made into, the columns and version the scene was last set with, and the
        #: records wanted by it and the fixed placements together.
        self._moved: Optional[_MovedSet] = None
        #: What each moving entry placed when the last :class:`Moved` was made into a set, by the entry and whether
        #: reflections see it: a set made again for a token that adds or drops a few entries asks only those of the
        #: rest. What each row of the moving set was placed as at the origin, by its geometry, mask, record number and
        #: record, from the set before: the rows of a set made again that the last had are not placed again.
        self._unplaced: dict[tuple[Any, ...], list[RayPlacement]] = {}
        #: Whether copies are thinned and how many shares of pictures are noted, which the placements depend on besides
        #: their rows.
        self._unplaced_state: tuple[Any, ...] = ()
        #: Counts the shares of geometries' pictures noted, which a thinned copy of a placement is made from.
        self._coverage_version = 0
        #: Counts the times a material's share was asked for before its picture's alpha was counted: what was gathered
        #: then is gathered again.
        self._coverage_unknown = 0
        self._moved_items: dict[tuple[MovedEntry, bool], tuple[tuple[tuple[RayGeometry, int, Optional[tuple[Any, ...]]],
                                                                     ...], tuple[tuple[Any, ...], ...]]] = {}
        self._placed_moving: Optional[tuple[RayColumns, int]] = None
        self._base: Optional[tuple[dict, dict, dict]] = None
        #: Where the records and meshes stood when a frame last settled on its fixed placements, and what it added to
        #: them.
        self._steady: Optional[tuple[tuple[int, int, int], dict]] = None
        #: The hit records and the textures they read, once a frame with materials is placed.
        self.records: Optional[Buffer] = None
        self.textures: tuple[Texture, ...] = ()
        #: Whether the last records written had more textures than the table holds.
        self.overflowed = False

    @property
    def vertices(self) -> Optional[Buffer]:
        """The hit vertices the records name."""
        return self._meshes.vertices

    @property
    def indices(self) -> Optional[Buffer]:
        """The indices the records name."""
        return self._meshes.indices

    def alpha_bindings(self, first: int) -> list[Any]:
        """The bindings of :func:`alpha_layout` from ``first``: the hit records and buffers and the table of textures,
        empty ones where the frame has written none.
        """
        assert self._white is not None, 'a table of textures starts with a white one'
        if self._nothing is None:
            self._nothing = self.device.create_buffer(BufferUsage.STORAGE, 2 * RECORD_BYTES)
            self._sampler = self.device.create_sampler(filter='linear', wrap='repeat')
        assert self._sampler is not None
        return [BufferBinding(first, self.records or self._nothing),
                BufferBinding(first + 1, self.vertices or self._nothing),
                BufferBinding(first + 2, self.indices or self._nothing),
                TextureTableBinding(first + 3, self.textures or (self._white,)),
                SamplerBinding(first + 4, self._sampler)]

    def geometry(self, mesh: Any) -> Optional[RayGeometry]:
        """The triangles rays meet of the pass's mesh ``mesh``, the same object while the mesh is; None where it has
        none.
        """
        found = self._geometry.get(mesh)
        if found is None:
            arrays = mesh.arrays
            if arrays is None:
                return None
            positions = np.asarray(arrays.attributes['POSITION'], dtype=np.float32)
            indices = arrays.indices
            if indices is None:
                indices = np.arange(len(positions) - len(positions) % 3, dtype=np.uint32)
            if len(indices) < 3:
                return None
            found = self._geometry[mesh] = RayGeometry(positions, np.asarray(indices, dtype=np.uint32))
        return found

    def loading(self, loading: bool, unbounded: bool = False) -> None:
        """Give the scene the time to make structures of a loading phase (:data:`LOADING_BUILD_SECONDS`) where
        ``loading`` or until every structure has been made once (:attr:`drained`), and of a frame otherwise
        (:data:`BUILD_SECONDS`).

        ``unbounded`` gives it all the time it takes, for a frame that is read back.
        """
        if unbounded:
            self.scene.build_seconds = None
        else:
            self.scene.build_seconds = LOADING_BUILD_SECONDS if loading or not self.drained else BUILD_SECONDS

    def update(self, casters: Iterable[Caster],
               seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[HitMaterial]]]] = None,
               fixed: Optional[Fixed] = None, moving: Optional[Moved] = None,
               refit: tuple[Sequence[PosedRayGeometry], Sequence[PosedRayGeometry]] = ((), ())) -> None:
        """Place a frame's meshes: ``(mesh, world)`` ``casters``, and ``(mesh, world, material)`` that reflections show
        and occlude.

        A caster may be ``(mesh, world, material)`` too: where the material is alpha-masked (:func:`cutoff_of`), the
        mesh is placed with the record of its material, so that a ray meets only the triangles' pixels the alpha test
        keeps (:data:`TESTED`).  A mesh with no room in the hit buffers yet is placed as a caster that is opaque.

        A ``material`` of None places a mesh that occludes and has no record, for a frame that traces no reflections.

        A mesh that is both at one place is placed once.  ``seen`` None places the casters alone and writes no records.
        A frame that places what the frame before placed, in whatever order, builds nothing.  ``fixed`` places the same
        in the same way, from placements made once for as long as its token is the same.  ``moving`` places the entries
        of a :class:`Moved` (a caster of each, and where ``seen`` is not None what reflections show of it) from columns
        made once for as long as its token is the same, so that a frame in which they move writes their places from an
        array.

        ``refit`` is ``(refitted, rebuilt)``: the posed geometries of ``moving`` whose positions a compute pass wrote
        for this frame, whose structures are made again over them (:meth:`~OpenGLContext.render.rays.RayScene.refit`)
        and the scene with them.

        Meshes of ``fixed``, and of ``moving``, placed at one transform with one mask are traced as the parts of one
        structure (:mod:`~OpenGLContext.passes.rayjoin`).  The structure is made in the frames after the one that first
        places them, which traces each by itself.
        """
        self.scene.compact()
        if fixed is None or fixed.parts is None:
            self._drop_parts()
        if self._joins is not None:
            if fixed is None:
                self._joins.drop('fixed')
            if moving is None:
                self._joins.drop('moving')
            # Once every placement has a structure of its own: what is joined is traced one by one until then.
            if not self.waiting and not self.scene.pending:
                self._joins.prepare()
        refitting = bool(refit[0] or refit[1])
        if refitting:
            self.scene.refit(*refit)
        self._arrived = 0
        self.waiting = 0
        fixed_placed: dict = {}
        fixed_wanted: dict = {}
        steady = False
        #: The records the fixed placements want that they did not before, where only the parts that arrived were
        #: gathered.
        fresh_parts: Optional[dict[tuple[Any, ...], None]] = None
        if fixed is not None:
            held = self._fixed
            if held is None or held[0] != fixed.token or held[1] != (seen is not None):
                self._steady = None
                if fixed.parts is not None:
                    fresh_parts = self._gather_parts(fixed.parts(), seen is not None)
                    parts = self._parts
                    assert parts is not None
                    fixed_placed, fixed_wanted, self._base = parts.placed, parts.wanted, None
                    # A part left out for want of room is gathered again by the next frame, whose token is then never
                    # this one.
                    self._fixed = (fixed.token if not parts.again else object(), seen is not None, fixed_placed,
                                   fixed_wanted)
                else:
                    self._gather(fixed.casters(), fixed.seen() if seen is not None else None, fixed_placed,
                                 fixed_wanted)
                    self._fixed = (fixed.token, seen is not None, fixed_placed, fixed_wanted)
                    if self.waiting:
                        # What was left out is asked for again by the next frame, not kept out until the token moves.
                        self._fixed = None
            else:
                fixed_placed, fixed_wanted = held[2], held[3]
                steady = self._steady is not None and self._steady[0] == self._state()
        moved: Optional[_MovedSet] = None
        if moving is not None:
            moved, fresh = self._moved_set(moving, seen is not None)
            if fresh:
                # Its records are not made yet: they are written with the frame's own, as a frame with no fixed
                # placements settled writes them.
                steady, self._steady = False, None
                fresh_parts = None
        base_wanted = fixed_wanted if moved is None or not moved.wanted else self._merged(fixed_wanted, moved.wanted)
        own_placed: dict[tuple[RayGeometry, bytes], tuple[int, Optional[tuple[Any, ...]]]] = {}
        own_wanted: dict[tuple[Any, ...], None] = {}
        self._gather(casters, seen, own_placed, own_wanted)
        records_wanted = seen is not None or bool(own_wanted) or bool(base_wanted)
        if steady:
            # The same fixed placements with the same records where they were: only what the frame adds to them is
            # looked at.
            assert self._steady is not None
            changed = records_wanted and self._write_records(own_wanted, base_wanted)
            columns, moving_changed = self._moved_columns(moving, moved)
            if (not changed and self._steady[0] == self._state() and own_placed == self._steady[1]
                and not self.scene.pending and not self.waiting
                    and not moving_changed and not refitting):
                return
        elif fresh_parts is not None:
            # The parts that arrived want the records that are new; the rest were written by the frames before.
            changed = records_wanted and self._write_records({**fresh_parts, **own_wanted}, base_wanted)
            columns, moving_changed = self._moved_columns(moving, moved)
        else:
            changed = records_wanted and self._write_records({**base_wanted, **own_wanted})
            columns, moving_changed = self._moved_columns(moving, moved)
        stamp = None if columns is None else (columns, columns.version)
        # The records and buffers the placements are made against: a frame whose scene changes (a shape that moves)
        # leaves them as they were.
        recorded = changed
        slot = None if self._held is None else self._held.slot
        if fixed is not None and fixed.parts is not None:
            found = self._parts_block(slot) if fixed_placed else None
        else:
            found = (
                self._block_of(fixed_placed, slot) if fixed is not None and fixed_placed and not self.waiting else None
            )
        if found is not None and not any(key in fixed_placed for key in own_placed):
            # What the frame adds is placed beside the block the fixed placements were made into once: the cost is the
            # frame's own.
            block, now_fixed = found
            now_own = {key: (mask, 0 if entry is None or slot is None else slot(entry))
                       for key, (mask, entry) in own_placed.items()}
            if (
                now_own != self._placed_own
                or self.scene.pending
                or self._placed_block is not block
                or moving_changed
                or refitting
            ):
                self._placements = self._placements_of(now_own, own_placed)
                changed = self._set(list(self._placements.values()), block, columns) or changed
                self._placed, self._placed_own, self._placed_block, self._placed_moving = (
                    {**now_fixed, **now_own},
                    now_own,
                    block,
                    stamp,
                )
        else:
            self._placed_block = self._placed_own = None
            # A mesh that is both at one place is placed once: a caster that is placed already is left, and what is seen
            # adds its bit and its record.
            placed = dict(fixed_placed)
            for key, (mask, entry) in own_placed.items():
                if mask & CASTS:
                    placed.setdefault(key, (mask & (CASTS | DARK_CASTS | TESTED), entry if mask & TESTED else None))
                if mask & SEEN:
                    held_mask = placed.get(key, (0, None))[0]
                    if not held_mask & SEEN:
                        placed[key] = (held_mask | SEEN | (mask & TESTED), entry)
                elif mask & GLASS:
                    placed[key] = (placed.get(key, (0, None))[0] | GLASS, entry)
            now = {key: (mask, 0 if entry is None or slot is None else slot(entry))
                   for key, (mask, entry) in placed.items()}
            if now != self._placed or self.scene.pending or moving_changed or refitting:
                self._placements = self._placements_of(now, placed)
                changed = self._set(list(self._placements.values()), None, columns) or changed
                self._placed, self._placed_moving = now, stamp
        if changed:
            self.serial += 1
        if changed or self.scene.version != self._scene_version:
            self.version += 1
            self._scene_version = self.scene.version
        self.drained = self.drained or not self.scene.pending
        self._steady = (
            (self._state(), own_placed)
            if fixed is not None and self._fixed is not None and not recorded and not self.waiting
            else None
        )

    def _set(self, placements: list[RayPlacement], block: Optional[RayBlock], columns: Optional[RayColumns]) -> bool:
        """Set the scene with ``placements`` beside ``block`` and ``columns`` where there are any."""
        if columns is not None:
            return self.scene.set(placements, block, columns)
        return self.scene.set(placements) if block is None else self.scene.set(placements, block)

    def _merged(self, fixed_wanted: dict, moved_wanted: dict) -> dict:
        """The records the fixed placements and the moving ones want together, made again where either is another."""
        held = self._base
        if held is None or held[0] is not fixed_wanted or held[1] is not moved_wanted:
            held = self._base = (fixed_wanted, moved_wanted, {**fixed_wanted, **moved_wanted})
        return held[2]

    def _moved_set(self, moving: Moved, seen: bool) -> tuple[_MovedSet, bool]:
        """What ``moving`` places, made again where its token is another or what was left out for want of room is asked
        for; and whether it was made now.
        """
        key = (moving.token, seen)
        held = self._moved
        if held is not None and held.key == key:
            return held, False
        before = self.waiting
        items: list[tuple[int, RayGeometry, int, Optional[tuple[Any, ...]]]] = []
        wanted: dict[tuple[Any, ...], None] = {}
        placed: dict[tuple[RayGeometry, bytes], tuple[int, Optional[tuple[Any, ...]]]] = {}
        entries = moving.entries()
        earlier = self._moved_items
        found_now: dict[tuple[MovedEntry, bool], Any] = {}
        for index, entry in enumerate(entries):
            if entry.posed is not None:
                items.append((index, entry.posed, *self._posed_caster(entry, wanted)))
                continue
            gathered = found_now.get((entry, seen))
            if gathered is None:
                gathered = earlier.get((entry, seen))
                if gathered is not None:
                    found_now[entry, seen] = gathered
            if gathered is None:
                asked = (self.waiting, self._coverage_unknown)
                placed.clear()
                needs: dict[tuple[Any, ...], None] = {}
                casters: list[Caster] = [(entry.mesh, _UNPLACED, entry.cast_material,
                                          entry.glows)] if entry.cast else []
                shown = [(entry.mesh, _UNPLACED, entry.seen_material)] if seen and entry.seen else None
                self._gather(casters, shown, placed, needs)
                gathered = (tuple((geometry, mask, record) for (geometry, _world), (mask, record) in placed.items()),
                            tuple(needs))
                # What was left out for want of room, or placed before its picture's alpha was counted, is asked for
                # again by the next frame, not kept.
                if (self.waiting, self._coverage_unknown) == asked:
                    found_now[entry, seen] = gathered
            items.extend((index, geometry, mask, record) for geometry, mask, record in gathered[0])
            wanted.update(dict.fromkeys(gathered[1]))
        made = _MovedSet(key, items, wanted)
        made.count = len(entries)
        # What was left out is asked for again by the next frame, not kept out until the token moves.
        self._moved = made if self.waiting == before else None
        self._moved_items = found_now
        return made, True

    def _posed_caster(
        self, entry: MovedEntry, wanted: dict[tuple[Any, ...], None]
    ) -> tuple[int, Optional[tuple[Any, ...]]]:
        """The mask of the posed caster ``entry`` and the record of its alpha test, which ``wanted`` gains, where its
        material is masked and its mesh is admitted.
        """
        material = entry.cast_material
        posed = entry.posed
        assert posed is not None
        if (
            self.alpha_tests
            and material is not None
            and cutoff_of(material) > 0.0
            and self._admitted(entry.mesh, posed)
        ):
            record = (entry.mesh, *material)
            wanted[record] = None
            return CASTS | DARK_CASTS | TESTED, record
        return CASTS | DARK_CASTS, None

    def _moved_columns(self, moving: Optional[Moved], made: Optional[_MovedSet]) -> tuple[Optional[RayColumns], bool]:
        """The columns of the moving placements with their places of this frame written, and whether the scene was last
        set with other columns or other places.
        """
        if moving is None or made is None or not made.items:
            return None, self._placed_moving is not None
        places = np.asarray(moving.places(), dtype=np.float64).reshape(-1, 4, 4)
        if len(places) != made.count:
            raise ValueError('%d entries moving and %d places' % (made.count, len(places)))
        if made.columns is not None and not np.array_equal(places[made.follow], places[made.lead]):
            self._part_ways(made, places)
        state = self._state()
        if made.columns is None or made.state != state:
            self._make_columns(made, places)
            made.state = state
        columns = made.columns
        assert columns is not None
        columns.place(places[made.owners])
        return columns, self._placed_moving != (columns, columns.version)

    def _make_columns(self, made: _MovedSet, places: np.ndarray) -> None:
        """The columns of what ``made`` places, with the rows that are at one of ``places`` and have one mask joined
        where their structure is made.
        """
        slot = None if self._held is None else self._held.slot
        rows: list[RayPlacement] = []
        owners: list[int] = []
        recorded: list[bool] = []
        state = (self.alpha_thinned, self._coverage_version)
        earlier = self._unplaced if state == self._unplaced_state else {}
        placed: dict[tuple[Any, ...], list[RayPlacement]] = {}
        for index, geometry, mask, record in made.items:
            number = 0 if record is None or slot is None else slot(record)
            name = (geometry, mask, number, record)
            found = placed.get(name)
            if found is None:
                found = earlier.get(name)
                if found is None:
                    found = self._placements_at(geometry, _UNPLACED_BYTES, mask, number, record)
                placed[name] = found
            rows.extend(found)
            owners.extend([index] * len(found))
            recorded.extend([record is not None and slot is not None] * len(found))
        self._unplaced, self._unplaced_state = placed, state
        made.groups = []
        follow: list[int] = []
        lead: list[int] = []
        if self._joins is not None:
            keys = [(places[owner].tobytes(), each.mask, each.masked, has)
                    for each, owner, has in zip(rows, owners, recorded, strict=True)]
            taken: set[int] = set()
            for members, placement in self._joined('moving', rows, keys, recorded):
                parts = cast(JoinedRayGeometry, placement.geometry).parts
                made.groups.append((parts, [owners[row] for row in members]))
                follow.extend(owners[row] for row in members[1:])
                lead.extend([owners[members[0]]] * (len(members) - 1))
                taken.update(members)
                rows.append(placement)
                owners.append(owners[members[0]])
            kept = [row for row in range(len(rows)) if row not in taken]
            rows, owners = [rows[row] for row in kept], [owners[row] for row in kept]
        made.follow, made.lead = np.asarray(follow, dtype=np.intp), np.asarray(lead, dtype=np.intp)
        made.owners = np.asarray(owners, dtype=np.intp)
        made.columns = RayColumns([each.geometry for each in rows], [each.mask for each in rows],
                                  [each.data for each in rows], [each.masked for each in rows])

    def _part_ways(self, made: _MovedSet, places: np.ndarray) -> None:
        """Take apart the groups of ``made`` whose rows are no longer at one place: those that left the others are not
        joined again.
        """
        assert self._joins is not None
        for parts, owners in made.groups:
            held = [places[owner].tobytes() for owner in owners]
            most = collections.Counter(held).most_common(1)[0][0]
            self._joins.part_ways(part for part, place in zip(parts, held, strict=True) if place != most)
        made.columns = None

    def _joined(self, name: str, placements: Sequence[RayPlacement], keys: Sequence[tuple[Any, ...]],
                recorded: Sequence[bool]) -> list[tuple[list[int], RayPlacement]]:
        """``(rows, placement)`` of each group of ``placements`` that one placement of joined geometry stands for.

        The ``placements`` have one geometry each.  ``keys`` names what the rows of a group have in common, and
        ``recorded`` says which have a hit record: the placement of a group that has them names the first of a run of
        copies of them.
        """
        assert self._joins is not None
        found = []
        for rows, geometry in self._joins.join(name, [cast(RayGeometry, each.geometry) for each in placements], keys):
            first = placements[rows[0]]
            data: Optional[int] = 0
            if recorded[rows[0]]:
                data = self._run_of(tuple(placements[row].data for row in rows))
            if data is not None:
                found.append((rows, RayPlacement(geometry, first.transform, data=data, mask=first.mask,
                                                 masked=first.masked)))
        return found

    def _run_of(self, slots: tuple[int, ...]) -> Optional[int]:
        """The number of the first of consecutive records copying those in ``slots``; None where the buffer has no room,
        which the next records written make.
        """
        held, records = self._held, self.records
        assert held is not None and records is not None
        first, made = held.run(slots, records.size // RECORD_BYTES)
        if first is None:
            self._short += len(slots)
        elif made:
            records.write(made, first * RECORD_BYTES)
        return first

    def _placements_of(self, now: dict[tuple[RayGeometry, bytes], tuple[int, int]], placed: dict
                       ) -> dict[tuple[RayGeometry, bytes, int, int], RayPlacement]:
        """The placements of ``now``, whose records are the entries of ``placed``, made again only where the geometry,
        place, mask or data is not one the last call made.
        """
        made = {}
        for (geometry, world), (mask, data) in now.items():
            for each in self._placements_at(geometry, world, mask, data, placed[geometry, world][1]):
                name = (cast(RayGeometry, each.geometry), world, each.mask, data)
                made[name] = self._placements.get(name) or each
        return made

    def _placements_at(self, geometry: RayGeometry, world: bytes, mask: int, data: int,
                       entry: Optional[tuple[Any, ...]] = None) -> list[RayPlacement]:
        """What the scene places for ``geometry`` at ``world`` with ``mask`` and ``data``: the placement itself, and
        where it is masked and thinned its thinned copy.

        ``entry`` is the record of the material the placement is shaded with, ``(mesh, *material)``, whose share of the
        picture the copy keeps.

        The rays that are samples of an estimate meet what has :data:`THINNED_SEEN`, :data:`THINNED_CASTS` and
        :data:`THINNED_DARK_CASTS`: what has :data:`SEEN`, :data:`CASTS` and :data:`DARK_CASTS`, but a masked mesh that
        has a copy, which has them alone, and is opaque.
        """
        matrix = np.frombuffer(world, np.float32).reshape(4, 4)
        estimate = ((THINNED_SEEN if mask & SEEN else 0) | (THINNED_CASTS if mask & CASTS else 0)
                    | (THINNED_DARK_CASTS if mask & DARK_CASTS else 0))
        # A posed geometry has no thinned copy: a copy is triangles at rest.
        if mask & TESTED and self.alpha_thinned and not isinstance(geometry, PosedRayGeometry):
            share = self._coverage_of(geometry, entry)
            if share is not None:
                found = [RayPlacement(geometry, matrix, data=data, mask=mask, masked=True)]
                if share > _WHOLE_ABOVE:
                    found.append(RayPlacement(geometry, matrix, data=data, mask=estimate))
                elif share >= _GONE_BELOW:
                    found.append(RayPlacement(self._thin(geometry, share), matrix, data=data, mask=estimate))
                return found
        return [RayPlacement(geometry, matrix, data=data, mask=mask | estimate, masked=bool(mask & TESTED))]

    def _thin(self, geometry: RayGeometry, share: float) -> RayGeometry:
        """The copy of ``geometry`` that keeps ``share`` of it, to 64ths, which is made once and lives while
        ``geometry`` does.
        """
        copies = self._thinned.setdefault(geometry, {})
        kept = int(round(share * 64.0))
        found = copies.get(kept)
        if found is None:
            found = copies[kept] = thinned(geometry, kept / 64.0)
        return found

    def _block_of(self, fixed_placed: dict, slot: Optional[Callable[[tuple[Any, ...]], int]]) -> tuple[RayBlock, dict]:
        """The block of the fixed placements and what each is placed as, made again where they or the records they name
        are not those it was made of.
        """
        held = self._block
        if held is not None and held[0] is fixed_placed and held[1] == self._state():
            return held[2], held[3]
        now = {key: (mask, 0 if entry is None or slot is None else slot(entry))
               for key, (mask, entry) in fixed_placed.items()}
        placements: list[RayPlacement] = []
        recorded: list[bool] = []
        for (geometry, world), (mask, data) in now.items():
            entry = fixed_placed[geometry, world][1]
            found = self._placements_at(geometry, world, mask, data, entry)
            placements.extend(found)
            recorded.extend([entry is not None and slot is not None] * len(found))
        if self._joins is not None:
            keys = [(each.transform.tobytes(), each.mask, each.masked, has)
                    for each, has in zip(placements, recorded, strict=True)]
            joined = self._joined('fixed', placements, keys, recorded)
            taken = {row for rows, _placement in joined for row in rows}
            placements = [each for row, each in enumerate(placements)
                          if row not in taken] + [placement for _rows, placement in joined]
        made = RayBlock(placements)
        self._block = (fixed_placed, self._state(), made, now)
        return made, now

    def _gather_parts(self, found: FixedParts, shown: bool) -> Optional[dict[tuple[Any, ...], None]]:
        """Gather the parts of ``found`` not gathered yet and those left out for want of room, and let go of the parts
        gone: the records wanted that were not before, or None where every part was gathered."""
        held = self._parts
        whole = held is None or held.shown != shown
        again: list[Hashable] = []
        if held is None or whole:
            self._drop_parts()
            held = self._parts = _HeldParts(shown)
            added: Iterable[Hashable] = found.keys
        else:
            present = set(found.keys)
            for key in held.parts.keys() - present:
                held.drop(key)
            again = [key for key in held.again if key in present]
            new = present - held.parts.keys()
            added = [key for key in found.keys if key in new] if new else ()
        held.again = {}
        fresh: dict[tuple[Any, ...], None] = {}
        # The parts left out before are gathered again in their order until one is left out again: those after it wait,
        # as they were, for the room of a later frame.
        for number, key in enumerate(again):
            before = self.waiting
            held.drop(key)
            self._gather_part(held, found, key, fresh)
            if self.waiting != before:
                held.again.update(dict.fromkeys(again[number + 1:]))
                break
        for key in added:
            self._gather_part(held, found, key, fresh)
        self._settle_places(held, found, fresh)
        return None if whole else fresh

    def _gather_part(self, held: _HeldParts, found: FixedParts, key: Hashable,
                     fresh: dict[tuple[Any, ...], None]) -> None:
        """Gather the part ``key`` of ``found`` into ``held``, noting it to be gathered again where the frame left
        something of it out.
        """
        before = self.waiting
        placed: dict[PlaceKey, Gathered] = {}
        wanted: dict[tuple[Any, ...], None] = {}
        self._gather(found.casters(key), found.seen(key) if held.shown else None, placed, wanted)
        held.take(key, _Part(placed, wanted), fresh)
        if self.waiting != before:
            held.again[key] = None

    def _settle_places(self, held: _HeldParts, found: FixedParts, fresh: dict[tuple[Any, ...], None]) -> None:
        """What is placed of each place key that changed: the gathering of the one part that places it, or of every part
        that does, together.
        """
        position: Optional[dict[Hashable, int]] = None
        for place in held.changed:
            joint = held.joint.pop(place, None)
            if joint:
                held.unwant(joint)
            owners = held.owners.get(place)
            if owners is None:
                held.placed.pop(place, None)
            elif len(owners) == 1:
                held.placed[place] = held.parts[owners[0]].placed[place]
            else:
                if position is None:
                    position = {key: number for number, key in enumerate(found.keys)}
                ordered = sorted(owners, key=position.__getitem__)
                placed: dict[PlaceKey, Gathered] = {}
                wanted: dict[tuple[Any, ...], None] = {}
                self._gather(itertools.chain.from_iterable(map(found.casters, ordered)),
                             itertools.chain.from_iterable(map(found.seen, ordered)) if held.shown else None, placed,
                             wanted)
                # The parts place it together as each placed it by itself: a mesh admitted to the hit buffers stays
                # admitted in the frame.
                held.placed[place] = placed[place]
                held.joint[place] = records = tuple(wanted)
                held.want(records, fresh)

    def _drop_parts(self) -> None:
        """Forget the parts gathered, and the sets their batches were joined in."""
        held, self._parts = self._parts, None
        if held is not None and self._joins is not None:
            for name in held.batches:
                self._joins.drop(name)

    def _parts_block(
        self, slot: Optional[Callable[[tuple[Any, ...]], int]]
    ) -> tuple[RayBlock, dict[PlaceKey, tuple[int, int]]]:
        """The block of the parts gathered and what each place key is placed as: made from the block before by the place
        keys that changed, and whole where the records were made again, which numbers them anew."""
        held = self._parts
        assert held is not None
        records = (self._held, 0 if self._held is None else self._held.generation)
        if held.block is None or held.records[0] is not records[0] or held.records[1] != records[1]:
            self._place_parts_whole(held, slot)
        else:
            self._place_parts_changed(held, slot)
        held.records = records
        if self._joins is not None:
            held.joins_version = self._joins.version
        return held.extended(), held.now

    def _place_parts_whole(self, held: _HeldParts, slot: Optional[Callable[[tuple[Any, ...]], int]]) -> None:
        """Make every placement of ``held`` into one batch, its block made whole."""
        old = list(held.batches)
        held.rows, held.now, held.batch_of, held.batches, held.grouped, held.out, held.block = (
            {},
            {},
            {},
            {},
            {},
            {},
            None,
        )
        held.changed = {}
        batch = self._new_batch(held)
        for place in held.placed:
            self._add_rows(held, batch, place, slot)
        # Joined before the sets of the old batches are dropped, so that the joined geometries they had are found again.
        self._join_batch(held, batch)
        if self._joins is not None:
            for name in old:
                self._joins.drop(name)
        held.extended()

    def _place_parts_changed(self, held: _HeldParts, slot: Optional[Callable[[tuple[Any, ...]], int]]) -> None:
        """Make the placements of the place keys that changed, in a batch of their own, and join again the batches whose
        structures were made since.
        """
        batch: Optional[_Batch] = None
        for place in held.changed:
            rows = held.rows.get(place)
            if rows is not None:
                gathered = held.placed.get(place)
                if gathered is not None and (rows.mask, rows.data, rows.recorded) == self._placed_as(gathered, slot):
                    continue
                self._remove_rows(held, place)
            if place in held.placed:
                if batch is None:
                    batch = self._new_batch(held)
                self._add_rows(held, batch, place, slot)
        held.changed = {}
        if self._joins is not None and self._joins.version != held.joins_version:
            for each in [each for each in held.batches.values() if each.waiting and each is not batch]:
                self._join_batch(held, each)
        if batch is not None:
            self._join_batch(held, batch)

    def _new_batch(self, held: _HeldParts) -> _Batch:
        """A batch of ``held`` with a set of joins of its own."""
        made = _Batch('fixed %d' % (next(self._batch_numbers),))
        held.batches[made.name] = made
        return made

    def _add_rows(self, held: _HeldParts, batch: _Batch, place: PlaceKey,
                  slot: Optional[Callable[[tuple[Any, ...]], int]]) -> None:
        """Make the placements of ``place`` in ``batch`` and put them in the block."""
        gathered = held.placed[place]
        mask, data, recorded = self._placed_as(gathered, slot)
        placements = self._placements_at(place[0], place[1], mask, data, gathered[1])
        held.rows[place] = _Rows(mask, data, placements, recorded)
        held.now[place] = (mask, data)
        held.batch_of[place] = batch
        batch.keys[place] = None
        for each in placements:
            held.emit(each)

    @staticmethod
    def _placed_as(gathered: Gathered, slot: Optional[Callable[[tuple[Any, ...]], int]]) -> tuple[int, int, bool]:
        """The mask a placement gathered as ``gathered`` is placed with, the number of its record, and whether it names
        one.
        """
        mask, entry = gathered
        if entry is None or slot is None:
            return mask, 0, False
        return mask, slot(entry), True

    def _remove_rows(self, held: _HeldParts, place: PlaceKey) -> None:
        """Take the placements of ``place`` out of the block; a group one of them is joined in is placed as its other
        rows, one by one.
        """
        rows = held.rows.pop(place)
        del held.now[place]
        batch = held.batch_of.pop(place)
        del batch.keys[place]
        for each in rows.placements:
            group = held.grouped.get(each)
            if group is not None:
                held.ungroup(batch, group)
                if self._joins is not None:
                    self._joins.release(batch.name, cast(JoinedRayGeometry, group.geometry))
            held.retract(each)
        if not batch.keys:
            del held.batches[batch.name]
            if self._joins is not None:
                self._joins.drop(batch.name)

    def _join_batch(self, held: _HeldParts, batch: _Batch) -> None:
        """Join the placements of ``batch`` that are at one transform with one mask, as far as their structures are
        made.
        """
        if self._joins is None:
            return
        for group in list(batch.groups):
            held.ungroup(batch, group)
        placements: list[RayPlacement] = []
        recorded: list[bool] = []
        for place in batch.keys:
            rows = held.rows[place]
            placements.extend(rows.placements)
            recorded.extend([rows.recorded] * len(rows.placements))
        keys = [(place.transform.tobytes(), place.mask, place.masked, has)
                for place, has in zip(placements, recorded, strict=True)]
        for members, placement in self._joined(batch.name, placements, keys, recorded):
            rows_of = batch.groups[placement] = [placements[row] for row in members]
            for row in rows_of:
                held.retract(row)
                held.grouped[row] = placement
            held.emit(placement)
        batch.waiting = self._joins.waiting(batch.name)

    def _state(self) -> tuple[int, int, int]:
        """What counts the changes of the records, of the meshes in the buffers and of the structures of joined
        geometry, which a frame's placements are made from.
        """
        return (0 if self._held is None else self._held.version, self._meshes.version,
                0 if self._joins is None else self._joins.version)

    def _gather(self, casters: Iterable[Caster],
                seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[HitMaterial]]]],
                placed: dict[tuple[RayGeometry, bytes], tuple[int, Optional[tuple[Any, ...]]]],
                wanted: dict[tuple[Any, ...], None]) -> None:
        """Add the places of ``casters`` and ``seen`` to ``placed`` and the materials of ``seen`` to ``wanted``."""
        # The records of casters whose alpha test is traced, which a seen placement of the same mesh and place takes the
        # place of.
        tested: dict[tuple[RayGeometry, bytes], tuple[Any, ...]] = {}
        for caster in casters:
            mesh, world = caster[0], caster[1]
            geometry = self.geometry(mesh)
            if geometry is None:
                continue
            key = (geometry, np.asarray(world, np.float32).tobytes())
            material = caster[2] if len(caster) > 2 else None
            casts = CASTS if len(caster) > 3 and caster[3] else CASTS | DARK_CASTS
            if (
                self.alpha_tests
                and material is not None
                and cutoff_of(material) > 0.0
                and self._admitted(mesh, geometry)
            ):
                tested[key] = entry = (mesh, *material)
                self._note_coverage(geometry, material)
                placed.setdefault(key, (casts | TESTED, entry))
            else:
                placed.setdefault(key, (casts, None))
        for mesh, world, material in seen or ():
            geometry = self.geometry(mesh)
            if geometry is None:
                continue
            if material is not None and not self._admitted(mesh, geometry):
                continue
            record: Optional[tuple[Any, ...]] = None
            if material is not None:
                record = (mesh, *material)
                wanted[record] = None
            key = (geometry, np.asarray(world, np.float32).tobytes())
            mask, found = placed.get(key, (0, None))
            if material is not None and material.glass:
                placed[key] = (mask | GLASS, record)
            elif not mask & SEEN:
                if record is None and mask & TESTED:
                    record = found
                else:
                    tested.pop(key, None)
                    if self.alpha_tests and material is not None and cutoff_of(material) > 0.0:
                        self._note_coverage(geometry, material)
                        mask |= TESTED
                placed[key] = (mask | SEEN, record)
        for entry in tested.values():
            wanted[entry] = None

    def _note_coverage(self, geometry: RayGeometry, material: HitMaterial) -> None:
        """Remember the share of the picture of ``material`` that the geometry's alpha test keeps, which a thinned copy
        of it keeps of its triangles.
        """
        if not self.alpha_thinned:
            return
        found = self._coverage.get(geometry)
        if found is not None and any(tail == material.tail and resources is material.resources
                                     for tail, resources, _share in found):
            return
        share = coverage_of(material)
        if share is None:
            self._coverage_unknown += 1
            return
        self._coverage.setdefault(geometry, []).append((material.tail, material.resources, share))
        self._coverage_version += 1

    def _coverage_of(self, geometry: RayGeometry, entry: Optional[tuple[Any, ...]]) -> Optional[float]:
        """The share of its picture that the masked material of ``entry`` keeps, noted for ``geometry``; None where none
        was.
        """
        if entry is None:
            return None
        material = HitMaterial(*entry[1:])
        for tail, resources, share in self._coverage.get(geometry, ()):
            if tail == material.tail and resources is material.resources:
                return share
        return None

    def _admitted(self, mesh: Any, geometry: RayGeometry) -> bool:
        """Whether reflections may show ``mesh`` this frame: it is in the hit buffers, or the frame has taken in few
        enough new vertices and the buffers have room for it.
        """
        if mesh in self._meshes.starts or mesh in self._arrivals:
            return True
        if self._arrived and self._arrived + len(geometry.positions) > NEW_VERTICES:
            self.waiting += 1
            return False
        if not self._meshes.has_room(len(geometry.positions), int(np.size(geometry.indices))):
            if not self.full:
                self.full = True
                log.warning('reflections read %d vertices or %d indices at most on this device; '
                            'the meshes beyond them are left out', *self._meshes.most)
            return False
        self._arrived += len(geometry.positions)
        self._arrivals.add(mesh)
        return True

    def _read(self, mesh: Any) -> tuple[np.ndarray, np.ndarray]:
        """The hit vertices of ``mesh`` and its indices."""
        rows = self._vertices.get(mesh)
        if rows is None:
            rows = self._spare.take(mesh)
            if rows is None:
                rows = getattr(mesh, 'hit_rows', None)
                if rows is None:
                    rows = hit_vertices(mesh.arrays)
                else:
                    mesh.hit_rows = None
            self._vertices[mesh] = rows
        geometry = self.geometry(mesh)
        assert geometry is not None
        return rows, np.asarray(geometry.indices, dtype=np.uint32)

    def _write_records(self, wanted: Mapping[tuple[Any, ...], None],
                       base: Optional[Mapping[tuple[Any, ...], None]] = None) -> bool:
        """Hold a record for each of ``wanted``, ``(mesh, *material)``; True where a buffer or the table of textures
        changed.

        ``base`` is what the frame wants besides, which an earlier call held records for; it is read only where every
        record is made again.
        """
        assert self._white is not None, 'a table of textures starts with a white one'
        held = self._held
        if held is None:
            held = self._held = _HitRecords(self._white)
            # The meshes made ready from here on have their hit vertices made ready with them: a frame that traces
            # shadows alone reads none.
            readahead.hit_rows_wanted = True
        meshes = tuple(dict.fromkeys(entry[0] for entry in wanted))
        moved = self._meshes.place(meshes, self._read, None if not base else (entry[0] for entry in base))
        grown, self._meshes.grown = self._meshes.grown, False
        for gone in self._meshes.evicted:
            held.forget_mesh(gone)
            rows = self._vertices.pop(gone, None)
            if rows is not None:
                self._spare.keep(gone, rows)
            self._arrivals.discard(gone)
        self._meshes.evicted.clear()
        new = [entry for entry in wanted if not held.holds(entry)]
        room = 0 if self.records is None else self.records.size // RECORD_BYTES
        short, self._short = self._short, 0
        anew = moved or self.records is None or bool(short) or not held.fits(new, room)
        if not anew and not new and not held.dirty:
            return grown
        changed = moved or grown
        if anew:
            # Every record again, of what this frame places alone.
            held.reset()
            new = list(dict.fromkeys((*base, *wanted))) if base else list(wanted)
            if self.records is None or short or len(new) > room:
                size = max(RECORD_ROOM, RECORD_SPARE * len(new), room + 2 * short if short else 0)
                self.records = self.device.create_buffer(BufferUsage.STORAGE, size * RECORD_BYTES)
                changed = True
        overflowed = False
        made: list[tuple[int, bytes]] = []
        for entry in new:
            slot, record, over = held.add(entry, self._meshes.starts[entry[0]])
            overflowed = overflowed or over
            made.append((slot, record))
        if made:
            assert self.records is not None
            made.sort()
            start, block = made[0][0], bytearray(made[0][1])
            for slot, record in made[1:]:
                if slot * RECORD_BYTES == start * RECORD_BYTES + len(block):
                    block += record
                    continue
                self.records.write(bytes(block), start * RECORD_BYTES)
                start, block = slot, bytearray(record)
            self.records.write(bytes(block), start * RECORD_BYTES)
        if overflowed and not self.overflowed:
            log.warning('reflections read %d textures; the maps of a frame beyond them are left out', HIT_TEXTURES)
        self.overflowed = overflowed or (self.overflowed and not anew)
        if held.dirty:
            held.dirty = False
            self.textures = tuple(held.by_place)
            changed = True
        return changed
