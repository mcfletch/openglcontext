"""What the rays of a frame meet, on a device with ray queries.

:class:`FrameRays` holds one :class:`~OpenGLContext.render.device.RayScene` of a
frame's meshes, which traced shadows (:mod:`~OpenGLContext.passes.webgpurayshadows`)
and traced reflections (:mod:`~OpenGLContext.passes.webgpurayreflections`) share.
Each placement's mask says which rays meet it: :data:`CASTS` a mesh that casts a
shadow, :data:`SEEN` one that reflections show and that occludes ambient light.  A placement that is seen carries
the number of its hit record: the material factors, the places of its maps in a
table of textures, and where its vertices and indices start in two buffers
(``shaders/slang/rt_reflect.slang``'s ``HitRecord``).

It names no graphics API; the device builds what rays traverse.
"""
from __future__ import annotations

import logging
import weakref
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.render.device import Buffer, BufferUsage, Device, RayGeometry, RayPlacement, Texture

log = logging.getLogger(__name__)

__all__ = [
    'CASTS', 'HIT_TEXTURES', 'RECORD_BYTES', 'SEEN', 'VERTEX_FLOATS', 'FrameRays', 'HitMaterial', 'hit_record',
    'hit_vertices', 'maps_of',
]

#: The bit of a placement's mask, and of a ray's, for meshes that cast shadows.
CASTS = 1
#: The bit for meshes that reflections show and traced occlusion meets.
SEEN = 2
#: The textures a frame's hit records read from, the first of them white: ``HIT_TEXTURES`` of rt_reflect.slang.
HIT_TEXTURES = 1024
#: The floats of a vertex a hit reads: position, normal, first coordinates, colour, second coordinates.
VERTEX_FLOATS = 14
#: The bytes of a ``HitRecord``: three vectors of factors, three of integers and two rows of a transform for each map.
RECORD_BYTES = 12 * 16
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


class FrameRays:
    """The ray scene of one device's frames, and the records and buffers a hit is shaded from."""

    def __init__(self, device: Device, white: Optional[Texture] = None) -> None:
        self.device = device
        self.scene = device.create_ray_scene()
        #: Counts the changes of the scene, the buffers and the table, so that a bind group naming them is made again.
        self.serial = 0
        self._white = white
        self._geometry: weakref.WeakKeyDictionary[Any, RayGeometry] = weakref.WeakKeyDictionary()
        self._vertices: weakref.WeakKeyDictionary[Any, np.ndarray] = weakref.WeakKeyDictionary()
        self._starts: dict[Any, tuple[int, int]] = {}
        #: The materials the records were written for, and each record by what it was made from.
        self._wanted: Optional[tuple[tuple[Any, ...], ...]] = None
        self._made: dict[tuple[Any, ...], bytes] = {}
        self._record_bytes = b''
        #: The geometry, matrix, mask and data of each placement of the scene as it was last set.
        self._placed: Optional[list[tuple[RayGeometry, bytes, int, int]]] = None
        #: The hit records, the vertices and indices they read, and the textures, once a frame with materials is placed.
        self.records: Optional[Buffer] = None
        self.vertices: Optional[Buffer] = None
        self.indices: Optional[Buffer] = None
        self.textures: tuple[Texture, ...] = ()
        #: Whether the last frame had more textures than the table holds.
        self.overflowed = False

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
               seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[HitMaterial]]]] = None) -> None:
        """Place a frame's meshes: ``(mesh, world)`` ``casters``, and ``(mesh, world, material)`` that reflections show and occlude.

        A ``material`` of None places a mesh that occludes and has no record, for a frame that traces no reflections.

        A mesh that is both at one place is placed once.  ``seen`` None places the casters alone and writes no
        records.  A frame that places what the frame before placed builds nothing.
        """
        placed: dict[tuple[RayGeometry, bytes], list[int]] = {}
        for mesh, world in casters:
            geometry = self.geometry(mesh)
            if geometry is not None:
                placed.setdefault((geometry, np.asarray(world, np.float32).tobytes()), [CASTS, 0])
        materials: dict[tuple[Any, ...], int] = {}
        for mesh, world, material in seen or ():
            geometry = self.geometry(mesh)
            if geometry is None:
                continue
            number = 0 if material is None else materials.setdefault((mesh, *material), len(materials))
            entry = placed.setdefault((geometry, np.asarray(world, np.float32).tobytes()), [0, 0])
            if not entry[0] & SEEN:
                entry[0] |= SEEN
                entry[1] = number
        changed = False
        if seen is not None:
            wanted = tuple(materials)
            if wanted != self._wanted:
                changed = self._write_records(wanted)
                self._wanted = wanted
        placements = [(geometry, world, mask, data) for (geometry, world), (mask, data) in placed.items()]
        if placements != self._placed:
            changed = self.scene.set([RayPlacement(geometry, np.frombuffer(world, np.float32).reshape(4, 4), data=data, mask=mask)
                                      for geometry, world, mask, data in placements]) or changed
            self._placed = placements
        if changed:
            self.serial += 1

    def _write_records(self, wanted: tuple[tuple[Any, ...], ...]) -> bool:
        """The records, vertex and index buffers and texture table of ``wanted``, ``(mesh, *material)`` each; True where any of them was made anew."""
        assert self._white is not None, 'a table of textures starts with a white one'
        changed = self._write_meshes(tuple(dict.fromkeys(entry[0] for entry in wanted)))
        table: dict[Texture, int] = {self._white: 0}
        overflowed = False
        records = []
        made: dict[tuple[Any, ...], bytes] = {}
        for entry in wanted:
            mesh, material = entry[0], HitMaterial(*entry[1:])
            places = {}
            for number, texture in enumerate(maps_of(material)):
                if texture is None:
                    continue
                if texture not in table and len(table) >= HIT_TEXTURES:
                    overflowed = True
                    continue
                places[number] = table.setdefault(texture, len(table))
            key = (entry, self._starts[mesh], tuple(places.items()))
            record = self._made.get(key)
            if record is None:
                record = hit_record(material, *self._starts[mesh], places)
            made[key] = record
            records.append(record)
        self._made = made
        if overflowed and not self.overflowed:
            log.warning('reflections read %d textures; the maps of a frame beyond them are left out', HIT_TEXTURES)
        self.overflowed = overflowed
        textures = tuple(table)
        if textures != self.textures:
            self.textures, changed = textures, True
        packed = b''.join(records) or bytes(RECORD_BYTES)
        if packed != self._record_bytes:
            self.records = self.device.create_buffer(BufferUsage.STORAGE, data=packed)
            self._record_bytes, changed = packed, True
        return changed

    def _write_meshes(self, meshes: tuple[Any, ...]) -> bool:
        """The vertex and index buffers of ``meshes`` end to end; True where they were made anew."""
        if self.vertices is not None and all(mesh in self._starts for mesh in meshes):
            return False
        starts: dict[Any, tuple[int, int]] = {}
        vertices, indices = [np.zeros((0, VERTEX_FLOATS), np.float32)], [np.zeros(0, np.uint32)]
        vertex_count = index_count = 0
        for mesh in meshes:
            rows = self._vertices.get(mesh)
            if rows is None:
                rows = self._vertices[mesh] = hit_vertices(mesh.arrays)
            geometry = self.geometry(mesh)
            assert geometry is not None
            starts[mesh] = (vertex_count, index_count)
            vertices.append(rows)
            indices.append(geometry.indices.ravel())
            vertex_count += len(rows)
            index_count += geometry.indices.size
        self._starts = starts
        packed_vertices = np.concatenate(vertices).tobytes() or bytes(4 * VERTEX_FLOATS)
        packed_indices = np.concatenate(indices).tobytes() or bytes(12)
        self.vertices = self.device.create_buffer(BufferUsage.STORAGE, data=packed_vertices)
        self.indices = self.device.create_buffer(BufferUsage.STORAGE, data=packed_indices)
        # The records name places in these buffers.
        self._record_bytes = b''
        return True
