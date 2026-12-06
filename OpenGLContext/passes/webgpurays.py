"""What the rays of a frame meet, on a device with ray queries.

:class:`FrameRays` holds one :class:`~OpenGLContext.render.device.RayScene` of a
frame's meshes, which traced shadows (:mod:`~OpenGLContext.passes.webgpurayshadows`)
and traced reflections (:mod:`~OpenGLContext.passes.webgpurayreflections`) share.
Each placement's mask says which rays meet it: :data:`CASTS` a mesh that casts a
shadow, :data:`SEEN` one that reflections show and that occludes ambient light.  A placement that is seen carries
the number of its hit record: the material factors, the places of its maps in a
table of textures, and where its vertices and indices start in two buffers
(``shaders/slang/rt_reflect.slang``'s ``HitRecord``).

The buffers and the table are made with room to spare, so that what arrives in a
streamed world is written after what they hold.  A record keeps its number, and a
mesh its place, until a buffer or the table is full; it is then made again with
what the frame places.

It names no graphics API; the device builds what rays traverse.
"""
from __future__ import annotations

import logging
import weakref
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.render.device import Buffer, BufferUsage, Device, RayGeometry, RayPlacement, Texture

log = logging.getLogger(__name__)

__all__ = [
    'CASTS', 'HIT_TEXTURES', 'INDEX_ROOM', 'RECORD_BYTES', 'RECORD_ROOM', 'SEEN', 'VERTEX_FLOATS', 'VERTEX_ROOM',
    'Fixed', 'FrameRays', 'HitMaterial', 'hit_record', 'hit_vertices', 'maps_of',
]

#: The bit of a placement's mask, and of a ray's, for meshes that cast shadows.
CASTS = 1
#: The bit for meshes that reflections show and traced occlusion meets.
SEEN = 2
#: The seconds a frame spends making the structures of new geometry: the rest are made in the frames after it, and rays miss them until then.
BUILD_SECONDS = 0.003

#: The textures a frame's hit records read from, the first of them white: ``HIT_TEXTURES`` of rt_reflect.slang.
HIT_TEXTURES = 1024
#: The floats of a vertex a hit reads: position, normal, first coordinates, colour, second coordinates.
VERTEX_FLOATS = 14
#: The bytes of a ``HitRecord``: three vectors of factors, three of integers and two rows of a transform for each map.
RECORD_BYTES = 12 * 16
#: The vertices, indices and records the buffers hold at least; a buffer is made for twice what it is given.
VERTEX_ROOM, INDEX_ROOM, RECORD_ROOM = 1 << 16, 3 << 16, 1 << 8
#: The maps a hit samples, as their places in :data:`~OpenGLContext.passes.webgpuscene.MAP_CHANNELS`.
_MAPS = (0, 1, 4)
#: Where the rows of the texture transforms and the material's flag bits (``Mapping.x3d.x``) are in a ``Mapping`` block.
_ROWS_AT, _FLAGS_AT = 16, 288
#: The flag of glTF's specular-glossiness workflow.
_SPECULAR_GLOSSINESS = 512


class HitMaterial(NamedTuple):
    """What a ray that meets a draw reads of it: the material half of its object block, its ``Mapping`` block and its maps.

    ``mapping`` is None for a draw with none, whose maps are read at the first coordinate set, and ``zone`` the place
    in the frame's table of zone states of the environment layers that reach the draw, 0 for none.  The lights the
    draw is outside the scope of are in the tail.
    """

    tail: bytes
    mapping: Optional[bytes]
    resources: Any
    zone: int = 0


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


def hit_record(material: HitMaterial, first_vertex: int, first_index: int, places: Mapping[int, int]) -> bytes:
    """The ``HitRecord`` of ``material`` on a mesh whose vertices and indices start where given.

    ``places`` gives the table's place of the texture in each map, by the map's number (0 base colour,
    1 metallic-roughness, 2 emissive); a map with no place is not sampled.
    """
    base, emissive, params, flags, scope = np.frombuffer(material.tail, np.float32, 20).reshape(5, 4)
    factors = np.zeros((3, 4), np.float32)
    factors[0, :3] = base[:3]
    factors[1, :3] = emissive[:3]
    factors[1, 3] = params[0]
    factors[2] = (params[1], 1.0 if flags[0] > 0.5 else 0.0, params[3], 1.0 if scope[2] > 0.5 else 0.0)
    if material.mapping is not None and int(np.frombuffer(material.mapping, np.float32, 1, _FLAGS_AT)[0] + 0.5) & _SPECULAR_GLOSSINESS:
        # No metal, and a roughness of 1 less the glossiness.
        factors[1, 3], factors[2, 0] = 0.0, 1.0 - params[1]
    words = np.zeros((3, 4), np.uint32)
    words[1] = (first_vertex, first_index, material.zone, int(scope[0] + 0.5))
    rows = np.zeros((6, 4), np.float32)
    for number, channel in enumerate(_MAPS):
        words[0, number] = places[number] + 1 if number in places else 0
        words[2, number], rows[2 * number:2 * number + 2] = _coordinates(material.mapping, channel)
    return factors.tobytes() + words.tobytes() + rows.tobytes()


def hit_vertices(arrays: Any) -> np.ndarray:
    """``arrays`` (:class:`ComposedArrays`) as the ``(n, 14)`` floats a hit interpolates."""
    packed, count, _indices = webgpuscene.vertex_data(arrays)
    rows = np.zeros((count, VERTEX_FLOATS), np.float32)
    rows[:, :12] = np.frombuffer(packed, np.float32).reshape(count, -1)
    second = arrays.attributes.get('TEXCOORD_1')
    if second is not None:
        rows[:, 12:14] = np.asarray(second, np.float32).reshape(count, 2)
    return rows


class _HitMeshes:
    """The vertices and indices of the meshes hit records name, end to end in two buffers."""

    def __init__(self, device: Device) -> None:
        self.device = device
        self.vertices: Optional[Buffer] = None
        self.indices: Optional[Buffer] = None
        #: Where the vertices and the indices of each mesh held start.
        self.starts: weakref.WeakKeyDictionary[Any, tuple[int, int]] = weakref.WeakKeyDictionary()
        self._used = (0, 0)

    def place(self, meshes: Sequence[Any], read: Callable[[Any], tuple[np.ndarray, np.ndarray]]) -> bool:
        """Hold ``meshes``, whose hit vertices and indices ``read`` gives; True where the buffers were made anew, which moves every mesh."""
        new = [mesh for mesh in meshes if mesh not in self.starts]
        if self.vertices is not None and not new:
            return False
        found = [read(mesh) for mesh in new]
        if self.vertices is not None and self.indices is not None:
            vertex_count = self._used[0] + sum(len(rows) for rows, _corners in found)
            index_count = self._used[1] + sum(corners.size for _rows, corners in found)
            if vertex_count * 4 * VERTEX_FLOATS <= self.vertices.size and index_count * 4 <= self.indices.size:
                self._write(new, found)
                return False
        found = [read(mesh) for mesh in meshes]
        vertex_count = sum(len(rows) for rows, _corners in found)
        index_count = sum(corners.size for _rows, corners in found)
        self.vertices = self.device.create_buffer(BufferUsage.STORAGE, max(VERTEX_ROOM, 2 * vertex_count) * 4 * VERTEX_FLOATS)
        self.indices = self.device.create_buffer(BufferUsage.STORAGE, max(INDEX_ROOM, 2 * index_count) * 4)
        self.starts, self._used = weakref.WeakKeyDictionary(), (0, 0)
        self._write(meshes, found)
        return True

    def _write(self, meshes: Sequence[Any], found: Sequence[tuple[np.ndarray, np.ndarray]]) -> None:
        if not meshes:
            return
        assert self.vertices is not None and self.indices is not None
        vertex_count, index_count = self._used
        for mesh, (rows, corners) in zip(meshes, found, strict=True):
            self.starts[mesh] = (vertex_count, index_count)
            vertex_count += len(rows)
            index_count += corners.size
        self.vertices.write(np.concatenate([rows for rows, _corners in found]), self._used[0] * 4 * VERTEX_FLOATS)
        self.indices.write(np.concatenate([corners.ravel() for _rows, corners in found]), self._used[1] * 4)
        self._used = (vertex_count, index_count)


class Fixed:
    """Placements that are the same while their ``token`` is, which a frame hands over without making them.

    ``casters`` and ``seen`` make what :meth:`FrameRays.update` takes under those names; they are called only where the
    token is not the one the scene last placed.
    """

    __slots__ = ('casters', 'seen', 'token')

    def __init__(self, token: Any, casters: Callable[[], Iterable[tuple[Any, np.ndarray]]],
                 seen: Callable[[], Iterable[tuple[Any, np.ndarray, Optional[HitMaterial]]]]) -> None:
        self.token = token
        self.casters = casters
        self.seen = seen


class FrameRays:
    """The ray scene of one device's frames, and the records and buffers a hit is shaded from."""

    def __init__(self, device: Device, white: Optional[Texture] = None) -> None:
        self.device = device
        self.scene = device.create_ray_scene()
        self.scene.build_seconds = BUILD_SECONDS
        #: Counts the changes of the scene, the buffers and the table, so that a bind group naming them is made again.
        self.serial = 0
        self._white = white
        self._geometry: weakref.WeakKeyDictionary[Any, RayGeometry] = weakref.WeakKeyDictionary()
        self._vertices: weakref.WeakKeyDictionary[Any, np.ndarray] = weakref.WeakKeyDictionary()
        self._meshes = _HitMeshes(device)
        #: The number of the record of each ``(mesh, *material)`` written, and the place of each texture in the table.
        self._slots: dict[tuple[Any, ...], int] = {}
        self._table: dict[Texture, int] = {}
        #: The mask and data of each placement of the scene as it was last set, by its geometry and matrix.
        self._placed: Optional[dict[tuple[RayGeometry, bytes], tuple[int, int]]] = None
        self._placements: dict[tuple[RayGeometry, bytes, int, int], RayPlacement] = {}
        #: The placements of the last :class:`Fixed` given: its token, whether it was placed with materials, and what it placed and wanted.
        self._fixed: Optional[tuple[Any, bool, dict, dict]] = None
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

    def geometry(self, mesh: Any) -> Optional[RayGeometry]:
        """The triangles rays meet of the pass's mesh ``mesh``, the same object while the mesh is; None where it has none."""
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

    def update(self, casters: Iterable[tuple[Any, np.ndarray]],
               seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[HitMaterial]]]] = None,
               fixed: Optional[Fixed] = None) -> None:
        """Place a frame's meshes: ``(mesh, world)`` ``casters``, and ``(mesh, world, material)`` that reflections show and occlude.

        A ``material`` of None places a mesh that occludes and has no record, for a frame that traces no reflections.

        A mesh that is both at one place is placed once.  ``seen`` None places the casters alone and writes no
        records.  A frame that places what the frame before placed, in whatever order, builds nothing.  ``fixed`` places
        the same in the same way, from placements made once for as long as its token is the same.
        """
        placed: dict[tuple[RayGeometry, bytes], tuple[int, Optional[tuple[Any, ...]]]] = {}
        wanted: dict[tuple[Any, ...], None] = {}
        if fixed is not None:
            held = self._fixed
            if held is None or held[0] != fixed.token or held[1] != (seen is not None):
                held_placed: dict = {}
                held_wanted: dict = {}
                self._gather(fixed.casters(), fixed.seen() if seen is not None else None, held_placed, held_wanted)
                held = self._fixed = (fixed.token, seen is not None, held_placed, held_wanted)
            placed.update(held[2])
            wanted.update(held[3])
        self._gather(casters, seen, placed, wanted)
        changed = seen is not None and self._write_records(wanted)
        now = {key: (mask, 0 if entry is None else self._slots[entry]) for key, (mask, entry) in placed.items()}
        if now != self._placed or self.scene.pending:
            made = {}
            for (geometry, world), (mask, data) in now.items():
                name = (geometry, world, mask, data)
                made[name] = self._placements.get(name) or RayPlacement(
                    geometry, np.frombuffer(world, np.float32).reshape(4, 4), data=data, mask=mask)
            self._placements = made
            changed = self.scene.set(list(made.values())) or changed
            self._placed = now
        if changed:
            self.serial += 1

    def _gather(self, casters: Iterable[tuple[Any, np.ndarray]],
                seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[HitMaterial]]]],
                placed: dict[tuple[RayGeometry, bytes], tuple[int, Optional[tuple[Any, ...]]]],
                wanted: dict[tuple[Any, ...], None]) -> None:
        """Add the places of ``casters`` and ``seen`` to ``placed`` and the materials of ``seen`` to ``wanted``."""
        for mesh, world in casters:
            geometry = self.geometry(mesh)
            if geometry is not None:
                placed.setdefault((geometry, np.asarray(world, np.float32).tobytes()), (CASTS, None))
        for mesh, world, material in seen or ():
            geometry = self.geometry(mesh)
            if geometry is None:
                continue
            entry = None
            if material is not None:
                entry = (mesh, *material)
                wanted[entry] = None
            key = (geometry, np.asarray(world, np.float32).tobytes())
            mask, _found = placed.get(key, (0, None))
            if not mask & SEEN:
                placed[key] = (mask | SEEN, entry)

    def _read(self, mesh: Any) -> tuple[np.ndarray, np.ndarray]:
        """The hit vertices of ``mesh`` and its indices."""
        rows = self._vertices.get(mesh)
        if rows is None:
            rows = self._vertices[mesh] = hit_vertices(mesh.arrays)
        geometry = self.geometry(mesh)
        assert geometry is not None
        return rows, np.asarray(geometry.indices, dtype=np.uint32)

    def _write_records(self, wanted: Mapping[tuple[Any, ...], None]) -> bool:
        """Hold a record for each of ``wanted``, ``(mesh, *material)``; True where a buffer or the table of textures was made anew."""
        assert self._white is not None, 'a table of textures starts with a white one'
        meshes = tuple(dict.fromkeys(entry[0] for entry in wanted))
        moved = self._meshes.place(meshes, self._read)
        new = [entry for entry in wanted if entry not in self._slots]
        room = 0 if self.records is None else self.records.size // RECORD_BYTES
        anew = (moved or self.records is None or len(self._slots) + len(new) > room
                or len(self._table) + len(self._new_textures(new)) > HIT_TEXTURES)
        if not anew and not new:
            return False
        changed = moved
        if anew:
            # Every record again, of what this frame places alone.
            self._slots, self._table, new = {}, {self._white: 0}, list(wanted)
            if self.records is None or len(new) > room:
                self.records = self.device.create_buffer(BufferUsage.STORAGE, max(RECORD_ROOM, 2 * len(new)) * RECORD_BYTES)
                changed = True
        first = len(self._slots)
        overflowed = False
        records = []
        for entry in new:
            mesh, material = entry[0], HitMaterial(*entry[1:])
            places = {}
            for number, texture in enumerate(maps_of(material)):
                if texture is None:
                    continue
                if texture not in self._table and len(self._table) >= HIT_TEXTURES:
                    overflowed = True
                    continue
                places[number] = self._table.setdefault(texture, len(self._table))
            self._slots[entry] = len(self._slots)
            records.append(hit_record(material, *self._meshes.starts[mesh], places))
        if records:
            assert self.records is not None
            self.records.write(b''.join(records), first * RECORD_BYTES)
        if overflowed and not self.overflowed:
            log.warning('reflections read %d textures; the maps of a frame beyond them are left out', HIT_TEXTURES)
        self.overflowed = overflowed or (self.overflowed and not anew)
        textures = tuple(self._table)
        if textures != self.textures:
            self.textures, changed = textures, True
        return changed

    def _new_textures(self, entries: Sequence[tuple[Any, ...]]) -> set[Texture]:
        """The textures ``entries`` read that the table has no place for yet."""
        return {texture for entry in entries for texture in maps_of(HitMaterial(*entry[1:]))
                if texture is not None and texture not in self._table}
