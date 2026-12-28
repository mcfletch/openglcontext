"""What a device frame is made from, worked out with no device.

The scene's shapes and lights, the camera's matrices in WebGPU's clip space, the
interleaved vertices and the uniform blocks are plain arrays and bytes here, so
they can be checked against the GL pass's own rules without a device.  The pass
that draws them is :mod:`OpenGLContext.passes.device.devicepass`.

Matrices follow the engine's row-vector convention.  A matrix is uploaded in C
order, which WGSL reads as its transpose, the column-vector matrix: ``m * v`` in
the shader is ``v @ M`` here.
"""
from __future__ import annotations

import collections
import functools
import itertools
import operator
import threading
import weakref
from collections.abc import Callable, Iterable, Iterator, Sequence, Sized
from dataclasses import dataclass, field, fields, replace
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.move import navigationinfo
from OpenGLContext.passes.device import layerplan, materialextensions, weatherblock
from OpenGLContext.passes.drawrecords import DrawRecords
from OpenGLContext.render.device import MipmapMode, VertexAttribute, VertexFormat, VertexLayout, VertexStep, WrapMode
from OpenGLContext.scenegraph import meshdata, texturemapping, unattached
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.scenegraph.layering import Placed
from OpenGLContext.scenegraph.textureprojector import is_projector
from vrml import field as vrmlfield
from vrml import olist
from vrml.vrml97 import nodetypes
from vrml.x3d import nodes as x3dnodes

__all__ = [
    'BACKGROUND_LAYOUT', 'FRAME_BYTES', 'LAYER_LIGHTS', 'LIGHT_BYTES', 'LIGHT_INFO_OFFSET', 'LampTable', 'LightRecord',
    'NO_TILES', 'OBJECT_BYTES', 'PROJECTORS_OFFSET',
    'VERTEX_FLOATS', 'WEATHER_OFFSET',
    'VERTEX_LAYOUT', 'Walked', 'has_headlight', 'light_records', 'matrix_bytes', 'KEPT_INVERSES', 'inverse_of',
    'normal_matrix_bytes', 'pack_frame', 'pack_object', 'scene_ambient', 'texture_texels',
    'vertex_data', 'walk', 'device_clip', 'background_mesh', 'fog_parameters',
    'strip_triangles', 'without_translation', 'line_vertices', 'point_vertices',
    'point_size_of', 'point_block', 'SPRITE_VERTEX_LAYOUT', 'SPRITE_EXTRAS_LAYOUT', 'mesh_stream_arrays',
    'with_point_size', 'solid_colour', 'pack_point_object', 'POINT_LAYOUT',
    'pack_depth_object', 'pack_layer_frame', 'object_tail', 'scoped_tail', 'with_pick_id', 'object_heads', 'point_tail',
    'EXTRAS_LAYOUT', 'LIGHTMAP_DIRECTIONAL', 'MAPPING_BYTES', 'MAP_BITS', 'MAP_CHANNELS', 'SamplerState', 'map_bits',
    'mapping_bytes', 'mip_chain', 'sampler_state', 'vertex_extras', 'wants_extras',
    'CASTER_BYTES', 'caster_groups', 'caster_views', 'content_key', 'mirrored', 'object_head_rows', 'placed_block_runs',
    'placed_blocks', 'turned_front_face',
    'FACE_INDICES', 'FACE_LAYOUT', 'SKYBOX_INDICES', 'SKYBOX_LAYOUT', 'SKYBOX_POSITIONS', 'face_vertices',
    'half_panorama', 'panorama_tail', 'SceneWalk', 'StructureWatch', 'box_corners', 'cube_face_clip', 'world_corners',
    'world_corners_of', 'box_weights',
    'NO_GLASS', 'pack_glass', 'frame_area', 'with_light_info',
]

#: Lights the block of a layer node (particles, terrain, vegetation, volumes) holds; the node is given the strongest of
#: a frame's. The lit surface reads its lights from a buffer that holds as many as the scene has
#: (:mod:`~OpenGLContext.passes.device.lighttiles`).
LAYER_LIGHTS = 8

#: Position, normal, texture coordinates and colour of a vertex, in floats.
VERTEX_FLOATS = 12

VERTEX_LAYOUT = VertexLayout(
    stride=VERTEX_FLOATS * 4,
    attributes=(
        VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
        VertexAttribute(VertexFormat.FLOAT32X3, 12, 1),
        VertexAttribute(VertexFormat.FLOAT32X2, 24, 2),
        VertexAttribute(VertexFormat.FLOAT32X4, 32, 3),
    ),
)

#: A background's vertex: position and colour.
BACKGROUND_LAYOUT = VertexLayout(
    stride=24,
    attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0), VertexAttribute(VertexFormat.FLOAT32X3, 12, 1)),
)

#: A point's or line's vertex: position and colour, one per point for an instanced quad.
POINT_LAYOUT = VertexLayout(
    stride=24,
    attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0), VertexAttribute(VertexFormat.FLOAT32X3, 12, 1)),
    step=VertexStep.INSTANCE,
)

#: A mesh's second vertex buffer: the tangent (xyz, then the handedness), the second texture coordinate set, a 3D
#: texture's coordinates (s, t, r, q) and the depth of a FogCoordinate, bound for a draw whose material has a normal map
#: or reads TEXCOORD_1 or a texture layer reads the geometry's 3D coordinates, or whose geometry has a FogCoordinate.
EXTRAS_LAYOUT = VertexLayout(
    stride=44,
    attributes=(VertexAttribute(VertexFormat.FLOAT32X4, 0, 4), VertexAttribute(VertexFormat.FLOAT32X2, 16, 5),
                VertexAttribute(VertexFormat.FLOAT32X4, 24, 6), VertexAttribute(VertexFormat.FLOAT32, 40, 9)),
)

#: A mesh's two vertex buffers as the points of a ``PBRMesh`` read them: a vertex to each instance, which is a square.
SPRITE_VERTEX_LAYOUT = replace(VERTEX_LAYOUT, step=VertexStep.INSTANCE)
SPRITE_EXTRAS_LAYOUT = replace(EXTRAS_LAYOUT, step=VertexStep.INSTANCE)

#: The material maps a lit draw reads, in the order the shader numbers them (``CH_*`` in pbr.frag).
MAP_CHANNELS = ('baseColor', 'metallicRoughness', 'normal', 'occlusion', 'emissive', 'lightmap')
#: The bit of ``Object.params.z`` that says a map is bound: the GL pass's ``materialTextures`` bits.
MAP_BITS = {channel: 1 << index for index, channel in enumerate(MAP_CHANNELS)}
#: The bit after the maps': the lightmap is a directional one, its two images beside each other in one texture
#: (:mod:`~OpenGLContext.passes.lightmapcoding`).
LIGHTMAP_DIRECTIONAL = 1 << len(MAP_CHANNELS)

#: The size of a ``PBRMesh``'s points: :func:`point_block`'s two rows.
POINT_BYTES = 2 * 16
#: The coordinate codes, the texture transforms, the glass, the material extensions, the texture layers and the point
#: size of a draw: the shader's ``Mapping``.
MAPPING_BYTES = 16 + 8 * 16 + 2 * 16 + materialextensions.EXTENSION_BYTES + layerplan.LAYER_BYTES + POINT_BYTES

#: Two matrices and five vectors: the shader's ``Object``.  The last vector is the draw's scope: x, the lights that
#: do not light it (:func:`scoped_tail`).
OBJECT_BYTES = 2 * 64 + 5 * 16
#: The part of it the two matrices fill.
_HEAD_BYTES = 2 * 64
#: One light as the shader's ``Light`` holds it.
LIGHT_BYTES = 6 * 16
_ROW = LIGHT_BYTES // 4
#: The projection, the fill and display vectors, where the view's lights are in the light buffer (``light_info``), the
#: projectors, the view's rectangle and the weather: ``Frame``.
FRAME_BYTES = 64 + 5 * 16 + 64 + 16 + 16 + layerplan.PROJECTOR_BYTES + 3 * 16 + weatherblock.WEATHER_BYTES + 3 * 16
#: Where ``Frame.light_info`` starts: after the projection, the five vectors, the matrix and the ``x3d`` vector.
LIGHT_INFO_OFFSET = 64 + 5 * 16 + 64 + 16
#: Where ``Frame``'s projectors start, after ``light_info``.
PROJECTORS_OFFSET = LIGHT_INFO_OFFSET + 16
#: Where ``Frame``'s weather starts: after the projectors, the view's rectangle, the target and the fill.
WEATHER_OFFSET = PROJECTORS_OFFSET + layerplan.PROJECTOR_BYTES + 3 * 16
#: ``light_info.y`` of a view whose pixels read every light of its list in turn, with no tile lists.
NO_TILES = 0xFFFFFFFF


def device_clip(projection: Any) -> np.ndarray:
    """``projection`` with its depth range turned from OpenGL's -1..1 to WebGPU's 0..1.

    Both are row-vector matrices.  The result's clip z is ``(z + w) / 2``;
    x, y and w are the projection's own.
    """
    convert = np.eye(4)
    convert[2, 2] = 0.5
    convert[3, 2] = 0.5
    return np.asarray(np.asarray(projection, dtype=np.float64) @ convert)


def indirect_records(parts: Sequence[np.ndarray], firsts: Sequence[int]) -> tuple[bytes, list[int]]:
    """The records of indirect draws, as upload bytes, and where each draw's are in them.

    ``parts`` are the ``(n, 5)`` uint32 records of each draw, whose last word ``firsts`` (the draw's first instance) is
    added to.  A draw's records are followed by the same in the reverse order, for the draws made back to front; the
    draw's records start at its offset and the reversed ones ``len(records) * 20`` bytes on from that.
    """
    if not parts:
        return b'', []
    sizes = np.fromiter(map(len, parts), np.int64, len(parts))
    layout = _record_layout(sizes)
    rows = np.concatenate(parts)
    rows[:, 4] += np.repeat(np.asarray(firsts, dtype=np.uint32), sizes)
    packed = np.empty((2 * len(rows), 5), np.uint32)
    packed[layout.forward] = rows
    packed[layout.backward] = rows
    return packed.tobytes(), list(layout.offsets)


class _RecordLayout(NamedTuple):
    """Where each draw's records go in the table: the rows of the records in order and in reverse, and the byte offset
    of each draw.
    """

    forward: np.ndarray
    backward: np.ndarray
    offsets: tuple[int, ...]


_LAYOUTS: dict[bytes, _RecordLayout] = {}
KEPT_LAYOUTS = 8


def _record_layout(sizes: np.ndarray) -> _RecordLayout:
    """The :class:`_RecordLayout` of draws with ``sizes`` records, kept: a frame has the draws of the frame before."""
    key = sizes.tobytes()
    found = _LAYOUTS.get(key)
    if found is None:
        starts = np.cumsum(sizes) - sizes
        start, size = np.repeat(starts, sizes), np.repeat(sizes, sizes)
        row = np.arange(int(sizes.sum()))
        found = _RecordLayout(row + start, 2 * start + 2 * size - 1 - row + start,
                              tuple((2 * RECORD_BYTES * starts).tolist()))
        found.forward.flags.writeable = found.backward.flags.writeable = False
        if len(_LAYOUTS) >= KEPT_LAYOUTS:
            del _LAYOUTS[next(iter(_LAYOUTS))]
        _LAYOUTS[key] = found
    return found


#: The bytes of one indirect draw record: five words.
RECORD_BYTES = 20


def matrix_bytes(matrix: Any) -> bytes:
    """A row-vector matrix as the float32 bytes WGSL reads as its column-vector transpose."""
    return np.ascontiguousarray(matrix, dtype=np.float32).tobytes()


#: The most inverses :func:`inverse_of` keeps: a frame asks for those of a few cameras and projections.
KEPT_INVERSES = 64
_INVERSES: dict[tuple[str, tuple[int, ...], bytes], np.ndarray] = {}


def inverse_of(matrix: Any) -> np.ndarray:
    """The inverse of ``matrix``, read-only, kept for the next caller that asks for the same one.

    The passes of a frame each invert its camera and its projection; the first to ask works one out, and the others are
    answered by the matrix's bytes.  ``numpy.linalg.LinAlgError`` where it has none.
    """
    asked = np.asarray(matrix)
    key = (asked.dtype.char, asked.shape, asked.tobytes())
    found = _INVERSES.get(key)
    if found is None:
        found = np.linalg.inv(asked)
        found.flags.writeable = False
        if len(_INVERSES) >= KEPT_INVERSES:
            _INVERSES.clear()
        _INVERSES[key] = found
    return found


def normal_matrix_bytes(model_view: Any) -> bytes:
    """The matrix that carries normals through ``model_view``, padded to 4x4, as upload bytes.

    The matrix is the shared draw record's (:class:`~OpenGLContext.passes.drawrecords.DrawRecords`): the
    inverse-transpose of the upper-left 3x3 in the row-vector convention, which a column-vector shader multiplies
    normals by, and that 3x3 itself where it is singular.
    """
    rows = _normal_rows(DrawRecords.of_stack(np.asarray(model_view)[None]).normal)
    return bytes(rows[0].tobytes())


def _normal_rows(normals: np.ndarray) -> np.ndarray:
    """``(n, 3, 3)`` normal matrices as ``(n, 16)`` float32 rows of a 4x4, the last row and column those of the
    identity.
    """
    padded = np.zeros((len(normals), 4, 4), np.float32)
    padded[:, :3, :3] = normals
    padded[:, 3, 3] = 1.0
    return padded.reshape(-1, 16)


def vertex_data(arrays: Any) -> tuple[bytes, int, np.ndarray]:
    """``arrays`` (:class:`ComposedArrays`) as interleaved vertices and 32-bit corner indices.

    Each vertex is position, normal, texture coordinates (zero where there are
    none) and colour (opaque white where there is none; RGB gets alpha 1).
    Returns the vertex bytes, the vertex count and the indices.
    """
    positions = np.asarray(arrays.attributes['POSITION'], dtype=np.float32).reshape(-1, 3)
    count = len(positions)
    rows = np.zeros((count, VERTEX_FLOATS), dtype=np.float32)
    rows[:, 0:3] = positions
    rows[:, 3:6] = np.asarray(arrays.attributes['NORMAL'], dtype=np.float32).reshape(-1, 3)
    uv = arrays.attributes.get('TEXCOORD_0')
    if uv is not None:
        rows[:, 6:8] = np.asarray(uv, dtype=np.float32).reshape(count, 2)
    rows[:, 8:12] = 1.0
    colours = arrays.attributes.get('COLOR_0')
    if colours is not None:
        colours = np.asarray(colours, dtype=np.float32).reshape(count, -1)
        rows[:, 8:8 + colours.shape[1]] = colours
    if arrays.indices is None:
        indices = np.arange((count // 3) * 3, dtype=np.uint32)
    else:
        indices = np.ascontiguousarray(arrays.indices, dtype=np.uint32).ravel()
    return rows.tobytes(), count, indices


def object_tail(factors: dict, alpha: float, maps: int, vertex_colours: bool,
                lightmap_strength: float = 0.0, alpha_cutoff: float = 0.0) -> bytes:
    """The part of an ``Object`` block that is the material: colour, emissive, metallic, roughness, switches.

    ``factors`` is :func:`OpenGLContext.passes.pbrpass._material_factors`'s
    answer for the shape's material; ``alpha`` is its opacity.  ``maps`` is the
    mask of :data:`MAP_BITS` the draw samples (``True`` is the base colour map
    alone), ``lightmap_strength`` the factor the lightmap is read with.  The
    occlusion strength and normal scale are the factors'.  A fragment whose alpha is
    under ``alpha_cutoff`` is discarded, which is glTF's ``MASK`` alpha mode; 0 discards none.
    """
    base = tuple(float(v) for v in factors['base_color'][:3]) + (float(alpha),)
    strength = float(factors.get('emissive_strength', 1.0))
    emissive = tuple(float(v) * strength for v in factors['emissive'][:3]) + (float(lightmap_strength),)
    params = (float(factors['metallic']), float(factors['roughness']),
              float(int(maps)), 1.0 if vertex_colours else 0.0)
    flags = (1.0 if factors.get('unlit') else 0.0, float(factors.get('occlusion', 1.0)),
             float(factors.get('normal_scale', 1.0)), float(alpha_cutoff))
    return np.array([base, emissive, params, flags, (0.0, 0.0, 0.0, 0.0)], dtype=np.float32).tobytes()


def with_pick_id(block: bytes, ident: int) -> bytes:
    """An ``Object`` block of a line or point draw with ``ident`` as the id the pick target is written with."""
    return block[:-16] + np.array([0.0, float(ident), 0.0, 0.0], dtype=np.float32).tobytes()


def scoped_tail(tail: bytes, lights_off: int, environment_off: bool = False) -> bytes:
    """``tail`` with the lights a draw is outside the scope of: bit ``i`` set means light ``i`` does not light it.

    ``environment_off`` says the draw is outside the group of an EnvironmentLight whose ``global`` is false,
    and so is lit by no environment.
    """
    if not lights_off and not environment_off:
        return tail
    return tail[:-16] + np.array([float(lights_off), 0.0, 1.0 if environment_off else 0.0, 0.0],
                                 dtype=np.float32).tobytes()


#: A Background side's vertex: its corner on the cube and the corner of its image.
FACE_LAYOUT = VertexLayout(
    stride=20,
    attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0), VertexAttribute(VertexFormat.FLOAT32X2, 12, 1)),
)
#: The two triangles of a side's quad.
FACE_INDICES = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)

#: A panorama's cube: positions only, which are also the directions the panorama is read in.
SKYBOX_LAYOUT = VertexLayout(stride=12, attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),))
SKYBOX_POSITIONS = np.array(
    [(-1, 1, 1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, -1), (-1, -1, -1), (1, -1, -1), (1, 1, -1)],
    dtype=np.float32)
SKYBOX_INDICES = np.array(
    [3, 2, 1, 3, 1, 0, 0, 1, 5, 0, 5, 4, 7, 6, 2, 7, 2, 3, 4, 5, 6, 4, 6, 7, 4, 7, 3, 4, 3, 0, 1, 2, 6, 1, 6, 5],
    dtype=np.uint32)


def face_vertices(side: str, layout: str = 'X3D') -> bytes:
    """A Background side's four vertices (:data:`FACE_LAYOUT`), its image in ``layout`` (``X3D`` or ``CUBEMAP``).

    The corners and texture coordinates are those the GL pass draws the side with
    (:func:`~OpenGLContext.scenegraph.cubebackground.face_quad`); the indices are :data:`FACE_INDICES`.
    """
    from OpenGLContext.scenegraph.cubebackground import face_quad  # noqa: PLC0415 the background module imports GL

    positions, texcoords = face_quad(side, layout)
    return np.concatenate([positions, texcoords], axis=1).astype(np.float32).tobytes()


def half_panorama(radiance: Any) -> np.ndarray:
    """An ``(h, w, 3)`` panorama of linear radiance as ``(h, w, 4)`` half floats, opaque, clamped to what a half holds.
    """
    rows = np.asarray(radiance, dtype=np.float32)
    limit = float(np.finfo(np.float16).max)
    out = np.ones(rows.shape[:2] + (4,), dtype=np.float16)
    out[..., :3] = np.clip(rows[..., :3], -limit, limit)
    return out


def panorama_tail(exposure: float) -> bytes:
    """The material half of a panorama's ``Object`` block: its exposure, where the shader reads it."""
    rows = np.zeros((5, 4), dtype=np.float32)
    rows[2, 0] = float(exposure)
    return rows.tobytes()


def content_key(geometry: Any, arrays: Any) -> Optional[tuple]:
    """A value two geometries share when their triangles are the same, so their shapes draw from one mesh; None where no
    other has them.

    A geometry that answers ``instanceContentKey()`` (a box of a size, a sphere of a
    radius) is named by that answer and its vertex count.  One whose ``unique`` is true
    has no key and its arrays are not read.  Any other is named by a digest of
    its arrays, which the render pass makes when a shape is prepared and not again until
    one of its fields is set.
    """
    count = len(arrays.attributes['POSITION'])
    explicit = getattr(geometry, 'instanceContentKey', None)
    if callable(explicit):
        key = explicit()
        if key is not None:
            return ('key', key, count)
    if getattr(geometry, 'unique', False):
        return None
    import hashlib  # noqa: PLC0415 kept with its use

    digest = hashlib.blake2b(digest_size=16)
    for name in sorted(arrays.attributes):
        digest.update(name.encode('ascii'))
        digest.update(np.ascontiguousarray(arrays.attributes[name]).tobytes())
    if arrays.indices is not None:
        digest.update(np.ascontiguousarray(arrays.indices, dtype=np.uint32).tobytes())
    return ('arrays', digest.hexdigest())


def placed_blocks(model_view: Any, placements: Any, tail: bytes) -> bytes:
    """The ``Object`` blocks of one shape drawn at each of ``placements``, joined: a block for each placement.

    A placement is a local matrix in the row-vector convention, so it is applied before the shape's own
    ``model_view``.  ``tail`` is the shape's material half, the same for every placement.
    """
    return placed_block_runs([model_view], [placements], [tail])[0]


def placed_block_runs(model_views: Sequence[Any], placements: Sequence[Any], tails: Sequence[bytes]) -> list[bytes]:
    """The blocks :func:`placed_blocks` makes of each shape, for many shapes in one piece of arithmetic."""
    if not model_views:
        return []
    placed = [np.asarray(one, dtype=np.float64).reshape(-1, 4, 4) for one in placements]
    counts = np.array([len(one) for one in placed])
    views = np.asarray(model_views, dtype=np.float64).reshape(-1, 4, 4)
    stack = np.matmul(np.concatenate(placed), np.repeat(views, counts, axis=0))
    blocks = np.empty((len(stack), OBJECT_BYTES), np.uint8)
    blocks[:, :_HEAD_BYTES] = object_head_rows(stack).view(np.uint8)
    blocks[:, _HEAD_BYTES:] = np.repeat(np.frombuffer(b''.join(tails), np.uint8).reshape(len(placed), -1), counts,
                                        axis=0)
    ends = np.cumsum(counts).tolist()
    return [blocks[start:end].tobytes() for start, end in zip([0, *ends], ends, strict=False)]


#: A shadow caster's record in an instanced draw: its model-view in the light's view, then a vector whose first float is
#: the first joint of its range of the palette plus one (0 for a caster that is not posed).
CASTER_BYTES = 80


def caster_views(worlds: Iterable[Any], view: Any, joints: Optional[Iterable[float]] = None) -> bytes:
    """The record of each of ``worlds`` in a light's ``view`` as upload bytes: its model-view and, for a posed caster,
    its joint.

    ``joints`` is each caster's scope value (``jointpalette.joint_scope``: the first joint plus one, 0 for none); None
    for no caster posed.
    """
    stack = np.matmul(np.asarray(list(worlds), dtype=np.float64).reshape(-1, 4, 4),
                      np.asarray(view, dtype=np.float64))
    records = np.zeros((len(stack), 20), dtype=np.float32)
    records[:, :16] = stack.reshape(-1, 16)
    if joints is not None:
        records[:, 16] = np.asarray(list(joints), dtype=np.float32)
    return records.tobytes()


def caster_groups(casters: Sequence[Any], minimum: int) -> tuple[list[tuple[Any, list[Any]]], list[Any]]:
    """The shadow casters that draw from one mesh, and the ones that draw by themselves.

    A caster has a ``mesh`` and a ``placements`` (an array of matrices, or None for one draw).  A mesh
    drawn ``minimum`` times or more, counting each placement, is a group: its mesh and its casters in
    order.  A caster that stands for placements is always in a group, since a draw of one block would
    draw it once.  Every other caster is a single, in its order.
    """
    by_mesh: dict[Any, list[Any]] = {}
    for caster in casters:
        by_mesh.setdefault(caster.mesh, []).append(caster)
    groups, singles = [], []
    for mesh, members in by_mesh.items():
        drawn = sum(1 if m.placements is None else len(m.placements) for m in members)
        if drawn >= minimum or any(m.placements is not None for m in members):
            groups.append((mesh, members))
        else:
            singles.extend(members)
    order = {caster: index for index, caster in enumerate(casters)}
    singles.sort(key=order.__getitem__)
    return groups, singles


def box_corners(positions: Any) -> np.ndarray:
    """The eight corners of the box that holds ``positions``, as ``(8, 3)``."""
    points = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    low, high = points.min(axis=0), points.max(axis=0)
    return np.array([(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])


def world_corners(local: Any, worlds: Any) -> np.ndarray:
    """``local`` corners, ``(8, 3)`` for all or ``(n, 8, 3)`` one box each, placed by ``(n, 4, 4)`` ``worlds``, as ``(n,
    8, 3)``.
    """
    matrices = np.asarray(worlds, dtype=np.float64).reshape(-1, 4, 4)
    return np.asarray(np.matmul(np.asarray(local, dtype=np.float64), matrices[:, :3, :3]) + matrices[:, 3:4, :3])


def world_corners_of(parts: Sequence[tuple[Any, Any]]) -> list[np.ndarray]:
    """:func:`world_corners` of each ``(local, worlds)`` of ``parts``, the boxes of every part placed in one stack."""
    if not parts:
        return []
    counts = [len(np.asarray(worlds).reshape(-1, 4, 4)) for _local, worlds in parts]
    stacked = world_corners(
        np.concatenate([np.broadcast_to(np.asarray(local, dtype=np.float64), (count, 8, 3))
                        for (local, _worlds), count in zip(parts, counts, strict=True)]),
        np.concatenate([np.asarray(worlds, dtype=np.float64).reshape(-1, 4, 4) for _local, worlds in parts]))
    return list(np.split(stacked, np.cumsum(counts)[:-1]))


def cube_face_clip(projection: Any) -> np.ndarray:
    """A cube face's ``projection`` in WebGPU's clip space, drawn so row 0 of the face is what GL's row 0 holds.

    A cube map is read by direction with t counted from the first row of a face.  GL's first row is the
    bottom of its picture and WebGPU's the top, so the picture is turned over in y as well as taken to WebGPU's
    depth range.
    """
    flip = np.diag([1.0, -1.0, 1.0, 1.0])
    return np.asarray(device_clip(projection) @ flip)


def mirrored(model_views: Any) -> np.ndarray:
    """Which of the ``(n, 4, 4)`` model-views mirror what they place: a negative determinant in the upper 3 by 3."""
    stack = np.asarray(model_views, dtype=np.float64).reshape(-1, 4, 4)
    # The determinant of the three rows, as the triple product a . (b x c); a stack of them is a few array operations
    # where numpy's det is a loop of factorisations.
    a, b, c = stack[:, 0, :3], stack[:, 1, :3], stack[:, 2, :3]
    determinant = (a[:, 0] * (b[:, 1] * c[:, 2] - b[:, 2] * c[:, 1]) + a[:, 1] * (b[:, 2] * c[:, 0] - b[:, 0] * c[:, 2])
                   + a[:, 2] * (b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0]))
    return np.asarray(determinant < 0.0)


def turned_front_face(front_face: str, mirrors: bool) -> str:
    """The winding a draw's triangles have once placed: reversed where the placement ``mirrors``."""
    if not mirrors:
        return front_face
    return 'cw' if front_face == 'ccw' else 'ccw'


def map_bits(channels: Iterable[str]) -> int:
    """The mask of :data:`MAP_BITS` for the material ``channels`` a draw has a texture for."""
    mask = 0
    for channel in channels:
        mask |= MAP_BITS.get(channel, 0)
    return mask


def pack_glass(transmission: float = 0.0, ior: float = 1.5, thickness: float = 0.0, dispersion: float = 0.0,
               attenuation_color: Sequence[float] = (1.0, 1.0, 1.0), attenuation_distance: float = 0.0) -> bytes:
    """The glass half of a ``Mapping`` block.

    The transmission factor (0 for a draw that transmits nothing), the index of refraction,
    the volume's thickness in the draw's own units and the dispersion, then the volume's
    attenuation colour and its distance, 0 for no absorption.  The defaults are a surface of
    glTF's index, 1.5, that transmits nothing.
    """
    return np.array([(transmission, ior, thickness, dispersion),
                     (*(float(c) for c in attenuation_color[:3]), attenuation_distance)],
                    dtype=np.float32).tobytes()


#: The glass of a draw that transmits nothing.
NO_GLASS = pack_glass()


def mapping_bytes(mapping: Any, glass: bytes = NO_GLASS, extension: bytes = materialextensions.NO_EXTENSION,
                  layers: bytes = layerplan.NO_LAYERS) -> bytes:
    """A draw's ``Mapping`` block from its :class:`~OpenGLContext.scenegraph.texturemapping.TextureMapping`, glass,
    extensions and texture layers.

    The four code words hold five bits for each channel, six channels a word (the coordinate set, then the transform
    slot), as ``pbr.frag``'s ``uvFor`` reads them; then come the transforms' rows, the glass of :func:`pack_glass`, the
    extension block of :func:`~OpenGLContext.passes.device.materialextensions.pack_extension` and the layer fields of
    :func:`~OpenGLContext.passes.device.layerplan.plan_layers`.  The point size at the end is zero, which
    :func:`with_point_size` sets for a draw of points.
    """
    head = np.array(mapping.codes, dtype=np.uint32).tobytes()
    block = (
        head + np.asarray(mapping.rows, dtype=np.float32).tobytes() + glass + extension + layers + bytes(POINT_BYTES)
    )
    assert len(block) == MAPPING_BYTES
    return block


def with_point_size(mapping: bytes, size: Any) -> bytes:
    """The ``Mapping`` block ``mapping`` of a draw of points of ``size``, a
    :class:`~OpenGLContext.scenegraph.drawproperties.PointSize`.
    """
    return mapping[:-POINT_BYTES] + point_block(size)


def wants_extras(maps: int, mapping: Any, tangents: bool = False, layers: bool = False) -> bool:
    """Whether a draw reads a tangent, a second coordinate set or a 3D texture's coordinates.

    A normal map does, a channel on TEXCOORD_1 does, and so do the ``tangents`` the material's extensions ask for
    and a texture layer that reads the geometry's second or 3D coordinates (``layers``).
    """
    if tangents or layers or maps & MAP_BITS['normal']:
        return True
    return any(((word >> (5 * index)) & 3) == 1
               for word in mapping.codes for index in range(texturemapping.PER_WORD))


def vertex_extras(arrays: Any, fog_depths: Optional[np.ndarray] = None, estimate: bool = True) -> bytes:
    """The tangent, second coordinate set, 3D coordinates and fog depth of every vertex of ``arrays``, for
    :data:`EXTRAS_LAYOUT`.

    The tangent is the geometry's own, or Lengyel's estimate from the first coordinate set and the normals where it has
    none and ``estimate`` is true, which is what the GL mesh of a procedural geometry does; zero where there are no
    coordinates or ``estimate`` is false (a ``PBRMesh`` made without tangents, which GL draws without its normal map),
    which switches normal mapping off for the vertex.  The second coordinate set is zero where the geometry has none.
    The fog depth is ``fog_depths``, one for each vertex, and zero where there are none.
    """
    positions = np.asarray(arrays.attributes['POSITION'], dtype=np.float32).reshape(-1, 3)
    count = len(positions)
    rows = np.zeros((count, 11), dtype=np.float32)
    tangents = arrays.attributes.get('TANGENT')
    first = arrays.attributes.get('TEXCOORD_0')
    if tangents is None and first is not None and estimate:
        from OpenGLContext.loaders.gltf.meshes import estimate_tangents  # noqa: PLC0415 the loader package imports GL

        tangents = estimate_tangents(positions, np.asarray(arrays.attributes['NORMAL'],
                                                           dtype=np.float32).reshape(-1, 3),
                                     np.asarray(first, dtype=np.float32).reshape(count, 2), arrays.indices)
    if tangents is not None:
        rows[:, 0:4] = np.asarray(tangents, dtype=np.float32).reshape(count, 4)
    second = arrays.attributes.get('TEXCOORD_1')
    if second is not None:
        rows[:, 4:6] = np.asarray(second, dtype=np.float32).reshape(count, 2)
    volume = arrays.attributes.get('TEXCOORD_3D')
    if volume is not None:
        rows[:, 6:10] = np.asarray(volume, dtype=np.float32).reshape(count, 4)
    if fog_depths is not None:
        rows[:, 10] = np.asarray(fog_depths, dtype=np.float32).reshape(count)
    return rows.tobytes()


def rgba_of(pixels: np.ndarray) -> np.ndarray:
    """``pixels`` of one to four channels as ``(height, width, 4)`` uint8, a texture's channels as GL reads them.

    One channel is luminance and two are luminance with alpha; a missing alpha is opaque.
    """
    array = np.asarray(pixels, dtype=np.uint8)
    if array.ndim == 2:
        array = array[..., None]
    channels = array.shape[-1]
    out = np.empty(array.shape[:-1] + (4,), dtype=np.uint8)
    if channels in (1, 2):
        out[..., 0:3] = array[..., 0:1]
        out[..., 3] = array[..., 1] if channels == 2 else 255
    else:
        out[..., 0:3] = array[..., 0:3]
        out[..., 3] = array[..., 3] if channels == 4 else 255
    return out


def blit_linear(texels: np.ndarray, side: int) -> np.ndarray:
    """``texels`` stretched to ``side`` by ``side`` texels, each read bilinearly at its centre and the edge texels
    repeated.

    This is what ``glBlitFramebuffer`` with ``GL_LINEAR`` does, which fills a texture projector's picture: the
    colours and the alpha are interpolated as they are stored, and nothing averages the texels a smaller picture skips.
    """
    source = np.asarray(texels, dtype=np.float32)
    height, width = source.shape[:2]

    def axis(count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        centre = (np.arange(side) + 0.5) * (count / side) - 0.5
        low = np.floor(centre).astype(np.int64)
        return np.clip(low, 0, count - 1), np.clip(low + 1, 0, count - 1), (centre - low).astype(np.float32)

    y0, y1, fy = axis(height)
    x0, x1, fx = axis(width)
    rows = source[y0] * (1.0 - fy)[:, None, None] + source[y1] * fy[:, None, None]
    out = rows[:, x0] * (1.0 - fx)[None, :, None] + rows[:, x1] * fx[None, :, None]
    stretched: np.ndarray = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    return stretched


def box_weights(size: int) -> np.ndarray:
    """The ``(max(size // 2, 1), size)`` matrix that averages a row of ``size`` texels down to half as many.

    Each output texel covers an equal share of the source row, so an even size averages
    pairs and an odd one gives its last output texel the extra texel.
    """
    half = max(size // 2, 1)
    reach = size / half
    weights = np.zeros((half, size))
    for index in range(half):
        low, high = index * reach, (index + 1) * reach
        for texel in range(int(low), min(int(np.ceil(high)), size)):
            weights[index, texel] = min(high, texel + 1) - max(low, texel)
    return weights / weights.sum(axis=1, keepdims=True)


def _halve(level: np.ndarray) -> np.ndarray:
    """One level of a chain: ``level`` averaged down to half its size on each side that is above one texel."""
    height, width = level.shape[:2]
    if (height == 1 or height % 2 == 0) and (width == 1 or width % 2 == 0):
        wide = level.astype(np.uint16)
        count = 1
        if height > 1:
            wide = wide[0::2] + wide[1::2]
            count *= 2
        if width > 1:
            wide = wide[:, 0::2] + wide[:, 1::2]
            count *= 2
        return ((wide + count // 2) // count).astype(np.uint8)
    return np.asarray(np.floor(_box_average(level.astype(np.float64)) + 0.5), dtype=np.uint8)


def _box_average(level: np.ndarray) -> np.ndarray:
    """A float ``(height, width, channels)`` picture averaged down to the size of the next level, in time linear in its
    texels.
    """
    return _halve_axis(_halve_axis(level, 0), 1)


def _halve_axis(level: np.ndarray, axis: int) -> np.ndarray:
    """``level`` averaged down along ``axis`` to the size of the next level, by the shares of :func:`box_weights`."""
    size = level.shape[axis]
    if size == 1:
        return level
    along = np.moveaxis(level, axis, 0)
    if size % 2 == 0:
        reduced = (along[0::2] + along[1::2]) * 0.5
    else:
        weights = box_weights(size)
        # The texels an output texel covers are a run; ``taps`` is the longest run, four at the most.
        taps = int((weights > 0).sum(axis=1).max())
        first = np.minimum((weights > 0).argmax(axis=1), size - taps)
        reduced = sum(
            weights[np.arange(len(weights)), first + tap].astype(level.dtype).reshape((-1,) + (1,) * (along.ndim - 1))
            * along[first + tap] for tap in range(taps))
    return np.asarray(np.moveaxis(reduced, 0, axis))


#: The light each stored sRGB value stands for, in [0, 1].
_SRGB_LIGHT = np.where(np.arange(256) <= 10, np.arange(256) / (255 * 12.92),
                       ((np.arange(256) / 255 + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _halve_srgb(level: np.ndarray) -> np.ndarray:
    """:func:`_halve` for a picture whose colour is stored as sRGB: the colour is averaged as light, the alpha as it is.
    """
    values = np.concatenate([_SRGB_LIGHT[level[..., :3]], level[..., 3:].astype(np.float32)], axis=-1)
    reduced = _box_average(values)
    light = reduced[..., :3]
    reduced[..., :3] = 255 * np.where(light <= 0.0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - 0.055)
    return np.asarray(np.floor(reduced + 0.5), dtype=np.uint8)


def mip_chain(texels: np.ndarray, srgb: bool = False) -> list[np.ndarray]:
    """``texels`` and the levels under it, each the box average of the one before, down to one texel.

    A level is ``max(size // 2, 1)`` texels on each side, the size a device texture's
    level has.  A side that is not even gives its last output texel three source
    texels; levels are rounded to the nearest 8-bit value.  ``srgb`` is for a texture of an sRGB format, whose colour is
    averaged as the light it stands for, as GL makes the levels of one.
    """
    halve = _halve_srgb if srgb else _halve
    levels = [np.ascontiguousarray(texels)]
    while max(levels[-1].shape[:2]) > 1:
        levels.append(halve(levels[-1]))
    return levels


class SamplerState(NamedTuple):
    """How a texture is sampled, in the terms of :meth:`~OpenGLContext.render.device.Device.create_sampler`."""

    filter: str
    min_filter: str
    mipmap: str
    wrap_s: str
    wrap_t: str
    #: Whether the minification filter reads mip levels.
    mips: bool
    #: The edge behaviour along the depth of a 3D texture; empty for a texture that has none.
    wrap_r: str = ''


_WRAP_NAMES = {WrapMode.REPEAT: 'repeat', WrapMode.MIRROR_REPEAT: 'mirror', WrapMode.CLAMP_TO_EDGE: 'clamp'}


def sampler_state(texture: Any, size: Optional[tuple[int, ...]] = None) -> SamplerState:
    """The filters and edge rules a texture node is sampled with: the GL sampler's own
    (:func:`~OpenGLContext.scenegraph.sampler.sampler_of`).

    A boundary mode of ``CLAMP_TO_BOUNDARY`` clamps to the edge, since the device has no border colour.
    A node that is not a texture, or None, repeats and filters linearly with mip levels.
    """
    if texture is None:
        return SamplerState('linear', 'linear', 'linear', 'repeat', 'repeat', True)
    from OpenGLContext.scenegraph.sampler import description_of, sampler_of  # noqa: PLC0415 kept with its use

    found = sampler_of(texture, size)
    description = description_of(found, border_clamp=False)
    mips = description.mipmap is not MipmapMode.NONE
    return SamplerState(
        description.mag_filter.value, description.min_filter.value,
        description.mipmap.value if mips else 'linear',
        _WRAP_NAMES[description.wrap_s], _WRAP_NAMES[description.wrap_t], mips,
        _WRAP_NAMES[description.wrap_r] if 'wrap_r' in found else '')


def object_head_rows(model_views: Any) -> np.ndarray:
    """The matrices of each ``(n, 4, 4)`` model-view in a stack, as ``(n, 32)`` float32: the model-view, then its normal
    matrix padded to 4 by 4.
    """
    records = DrawRecords.of_stack(model_views)
    return np.concatenate([records.modelview.reshape(-1, 16), _normal_rows(records.normal)], axis=1)


def object_heads(model_views: Any) -> list[bytes]:
    """The matrices of each ``(n, 4, 4)`` model-view in a stack: it and its normal matrix, as upload bytes.

    The same bytes :func:`matrix_bytes` and :func:`normal_matrix_bytes` make one
    at a time, from the stack's :class:`~OpenGLContext.passes.drawrecords.DrawRecords`.
    """
    packed = object_head_rows(model_views)
    return [packed[index].tobytes() for index in range(len(packed))]


def pack_object(model_view: Any, factors: dict, alpha: float, maps: int,
                vertex_colours: bool, lightmap_strength: float = 0.0, alpha_cutoff: float = 0.0) -> bytes:
    """One draw's ``Object`` block: its matrices, material factors and switches (see :func:`object_tail`)."""
    block = (matrix_bytes(model_view) + normal_matrix_bytes(model_view)
             + object_tail(factors, alpha, maps, vertex_colours, lightmap_strength, alpha_cutoff))
    assert len(block) == OBJECT_BYTES
    return block


@dataclass
class LightRecord:
    """One light as the shader's ``Light`` holds it, in eye space."""

    kind: int
    intensity: float = 1.0
    color: tuple[float, float, float] = (1.0, 1.0, 1.0)
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    direction: tuple[float, float, float] = (0.0, 0.0, -1.0)
    attenuation: tuple[float, float, float] = (1.0, 0.0, 0.0)
    radius: float = 0.0
    attenuation_floor: float = 1.0
    light_range: float = 0.0
    beam_width: float = 1.57
    cutoff_angle: float = 0.785
    #: X3D's ``ambientIntensity``: the share of the colour a light adds to a Material's ambient term.
    ambient: float = 0.0
    #: Whether the light's shadow is one ray a pixel toward a light chosen from those that reach the pixel, in place of
    #: a ray of its own.
    sampled: bool = False
    #: The radius of the sphere the light is emitted from, in eye-space units; a sampled shadow ray goes to a point of
    #: it.
    source_radius: float = 0.0
    #: Whether a point light lights only the side its direction faces, by the cosine to it, as a glowing panel does: the
    #: :data:`~OpenGLContext.passes.device.lighttiles.FACES` flag of the fourth float of the position.
    facing: bool = False
    #: Whether the light is made from a glowing shape, whose shadow rays meet the casters that do not glow: the
    #: :data:`~OpenGLContext.passes.device.lighttiles.GLOWS` flag of the fourth float of the position.
    glowing: bool = False

    @classmethod
    def from_row(cls, row: Any) -> 'LightRecord':
        """The record of a row of the light buffer (the floats :meth:`pack` writes)."""
        values = np.asarray(row, dtype=np.float64).reshape(6, 4)
        return cls(kind=int(values[0, 0]), intensity=float(values[0, 1]), radius=float(values[0, 2]),
                   attenuation_floor=float(values[0, 3]),
                   color=(float(values[1, 0]), float(values[1, 1]), float(values[1, 2])), ambient=float(values[1, 3]),
                   position=(float(values[2, 0]), float(values[2, 1]), float(values[2, 2])),
                   direction=(float(values[3, 0]), float(values[3, 1]), float(values[3, 2])),
                   attenuation=(float(values[4, 0]), float(values[4, 1]), float(values[4, 2])),
                   light_range=float(values[4, 3]),
                   beam_width=float(values[5, 0]), cutoff_angle=float(values[5, 1]), sampled=values[5, 2] > 0.5,
                   source_radius=float(values[5, 3]),
                   facing=bool(int(round(values[2, 3])) & 1), glowing=bool(int(round(values[2, 3])) & 2))

    def pack(self) -> bytes:
        rows = [
            (float(self.kind), self.intensity, self.radius, self.attenuation_floor),
            (*self.color, self.ambient),
            (*self.position, float(self.facing) + 2.0 * float(self.glowing)),
            (*self.direction, 0.0),
            (*self.attenuation, self.light_range),
            (self.beam_width, self.cutoff_angle, 1.0 if self.sampled else 0.0, self.source_radius),
        ]
        return np.array(rows, dtype=np.float32).tobytes()


class _LightRecorder:
    """Stands where the GL program stands for ``configure_light_from_node``: it keeps what it is told."""

    def __init__(self) -> None:
        self.records: list[LightRecord] = []
        #: The record each light the pass bound is, by the light's slot; a light that is off has none.
        self.slots: dict[int, int] = {}

    def set_light(self, index: int, light_type: str = 'directional', color: Any = (1.0, 1.0, 1.0),
                  position: Any = (0.0, 0.0, 1.0, 0.0), direction: Any = (0.0, 0.0, -1.0),
                  attenuation: Any = (1.0, 0.0, 0.0), intensity: float = 1.0,
                  beam_width: float = 1.57, cutoff_angle: float = 0.785, light_range: float = 0.0,
                  light_radius: float = 0.0, attenuation_floor: float = 1.0,
                  ambient_intensity: float = 0.0, facing: bool = False, program: Optional[int] = None) -> None:
        kind = {'off': 0, 'directional': 1, 'point': 2, 'spot': 3}.get(light_type, 0)
        if kind == 0:
            return
        if facing:
            # The record's facing light is a point light lit by the cosine to its direction.
            kind = 2
        self.slots[index] = len(self.records)
        self.records.append(LightRecord(
            kind=kind, intensity=float(intensity),
            color=tuple(float(v) for v in color[:3]),  # type: ignore[arg-type]  # three floats
            position=tuple(float(v) for v in position[:3]),  # type: ignore[arg-type]  # three floats
            direction=tuple(float(v) for v in direction[:3]),  # type: ignore[arg-type]  # three floats
            attenuation=tuple(float(v) for v in attenuation[:3]),  # type: ignore[arg-type]  # three floats
            radius=float(light_radius), attenuation_floor=float(attenuation_floor),
            light_range=float(light_range), beam_width=float(beam_width),
            cutoff_angle=float(cutoff_angle), ambient=float(ambient_intensity), facing=bool(facing)))


class LampTable:
    """The lights of a scene's lamps as rows of the light buffer, kept from frame to frame in the lamps' own
    coordinates.

    A lamp's row is made from its node when it is first seen and again after one of its fields is set (``token`` answers
    an object that changes then, :func:`~OpenGLContext.passes.device.shadowlayers.light_token`).  A frame carries all
    the rows into the eye space of its view with NumPy, so the work in Python a frame is a lookup for each lamp.  The
    rows are those :func:`light_records` makes from each lamp's model-view.

    Given ``changes`` (:class:`~OpenGLContext.passes.device.changewatch.Changes`), the table watches the lamps' paths: a
    frame in which none of their nodes was set or moved, over the same lamps, carries the rows and places made for the
    frame before and asks each lamp for nothing. The lamps are asked again every :attr:`REASK` frames.
    """

    REASK = 30

    def __init__(self, token: Callable[[Any], object], changes: Any = None) -> None:
        self._token = token
        self._kept: weakref.WeakKeyDictionary[Any, tuple[object, Optional[np.ndarray]]] = weakref.WeakKeyDictionary()
        self._changes = changes
        #: The lamps of the last frame with the rows, places and slots made of them, the changes' count then, and the
        #: frames it has answered.
        self._placed: Optional[tuple[list[tuple[Any, Any]], np.ndarray, np.ndarray, dict[int, int], int]] = None
        self._age = 0
        #: The ``(lamp's index, row)`` of the lamps of that frame under each node of their paths, made when a node of
        #: the scene first moves.
        self._below: Optional[dict[Any, list[tuple[int, int]]]] = None
        #: A count that moves when the rows are made again from the lamps' nodes: what is worked out from the lamps'
        #: fields and the rows' slots is the same while it is.
        self.epoch = 0
        #: A count that moves when a lamp's place changes: the rows are made again, or a transform above a lamp moved.
        self.placed_version = 0

    def _template(self, node: Any) -> Optional[np.ndarray]:
        """The row of ``node`` with its position, direction and radius in its own coordinates, None for a light that is
        off.
        """
        from OpenGLContext.passes.shaderpass import configure_light_from_node

        token = self._token(node)
        held = self._kept.get(node)
        if held is None or held[0] is not token:
            recorder = _LightRecorder()
            configure_light_from_node(recorder, 0, node, None)  # type: ignore[arg-type]  # the recorder stands in for the program
            row = np.frombuffer(recorder.records[0].pack(), dtype=np.float32) if recorder.records else None
            held = self._kept[node] = (token, row)
        return held[1]

    def forget_places(self) -> None:
        """Make the rows from the lamps again at the next :meth:`rows`, which watches their paths again."""
        self._placed = None

    def _same(self, lamps: Sequence[tuple[Any, Any]]) -> bool:
        """Whether nothing the rows of the last frame were made from has changed but where some lamps are: the lamps,
        their nodes and their paths.

        The places of the lamps under a transform that moved are made again, and no others.
        """
        held = self._placed
        changes = self._changes
        if held is None or changes is None:
            return False
        moved = changes.take_moved()
        if changes.generation != held[4] or self._age >= self.REASK or len(held[0]) != len(lamps):
            return False
        # A kept walk gives its frames the same pair objects, which are compared without being opened.
        if not (all(map(operator.is_, held[0], lamps))
                or all(a[0] is b[0] and a[1] is b[1] for a, b in zip(held[0], lamps, strict=True))):
            return False
        if moved:
            below = self._below
            if below is None:
                below = self._below = {}
                for index, row in held[3].items():
                    for node in lamps[index][1]:
                        below.setdefault(node, []).append((index, row))
            stale = {each for node in moved for each in below.get(node, ())}
            if stale:
                self.placed_version += 1
                worlds = held[2].copy()
                for index, row in stale:
                    worlds[row] = lamps[index][1].transformMatrix()
                self._placed = (held[0], held[1], worlds, held[3], held[4])
        self._age += 1
        return True

    def _make(self, lamps: Sequence[tuple[Any, Any]]) -> tuple[np.ndarray, np.ndarray, dict[int, int]]:
        """The templates of the lamps that are on, their world matrices, and the row each lamp's index names."""
        found: list[np.ndarray] = []
        worlds: list[Any] = []
        slots: dict[int, int] = {}
        for index, (node, path) in enumerate(lamps):
            template = self._template(node)
            if template is not None:
                slots[index] = len(found)
                found.append(template)
                worlds.append(path.transformMatrix())
        return (
            np.array(found, dtype=np.float32).reshape(-1, _ROW),
            np.asarray(worlds, dtype=np.float64).reshape(-1, 4, 4),
            slots,
        )

    def rows(self, lamps: Sequence[tuple[Any, Any]], headlight: bool,
             model_view: Any) -> tuple[np.ndarray, dict[int, int]]:
        """The rows of ``lamps``, ``(node, path)`` pairs, in the eye space of the row-vector ``model_view``, the
        headlight after them.

        The second answer maps a lamp's index to its row; a lamp that is off has none.
        """
        if self._same(lamps):
            held = self._placed
            assert held is not None
            base, worlds, slots = held[1], held[2], held[3]
        else:
            changes = self._changes
            if changes is not None:
                for _node, path in lamps:
                    changes.watch_path(path)
            base, worlds, slots = self._make(lamps)
            self.epoch += 1
            self.placed_version += 1
            if changes is not None:
                self._placed = (list(lamps), base, worlds, slots, changes.generation)
                self._age, self._below = 0, None
        rows = base.copy()
        if len(rows):
            view = np.asarray(model_view, dtype=np.float64)
            carried = np.matmul(worlds, view)
            kind = rows[:, 0]
            wide = rows.astype(np.float64)
            placed = (kind == 2.0) | (kind == 3.0)
            if placed.any():
                homogeneous = np.concatenate([wide[placed, 8:11], np.ones((int(placed.sum()), 1))], axis=1)
                rows[placed, 8:11] = np.einsum('ni,nij->nj', homogeneous, carried[placed])[:, :3]
            aimed = (kind == 1.0) | (kind == 3.0)
            if aimed.any():
                turned = np.einsum('ni,nij->nj', wide[aimed, 12:15], carried[aimed, :3, :3])
                length = np.sqrt((turned * turned).sum(axis=1, keepdims=True))
                rows[aimed, 12:15] = np.where(length > 0.0, turned / np.where(length > 0.0, length, 1.0), turned)
            scale = np.linalg.norm(carried[:, :3, :3], axis=2).max(axis=1)
            rows[:, 2] = np.where(wide[:, 2] > 0.0, wide[:, 2] * scale, 0.0)
        if headlight:
            rows = np.concatenate([rows, np.frombuffer(LightRecord(kind=1, color=(1.0, 1.0, 1.0),
                                                                   direction=(0.0, 0.0, -1.0)).pack(),
                                                                   dtype=np.float32)[None]])
        return rows, slots


def scene_ambient(context: Any, document: bool) -> tuple[float, float, float]:
    """The flat fill light a frame adds: the GL PBR pass's rule.

    None in a document, whose ambient light is each light's own, and none
    otherwise unless the context names one in ``gltf_scene_ambient``, a grey
    level or an RGB colour.  A value that is neither leaves the default.
    """
    none = (0.0, 0.0, 0.0)
    if document:
        return none
    named = getattr(context, 'gltf_scene_ambient', None)
    if named is None:
        return none
    try:
        values = np.asarray(named, dtype=np.float64).ravel()
    except (TypeError, ValueError):
        return none
    if len(values) == 1 or len(values) >= 3:
        colour = np.repeat(values[:1], 3) if len(values) == 1 else values[:3]
        if np.all(np.isfinite(colour)):
            return (float(colour[0]), float(colour[1]), float(colour[2]))
    return none


def has_headlight(lights: int, document: bool = False, navigation: Any = None, setting: str = 'auto') -> bool:
    """Whether a frame with ``lights`` scene lights adds the headlight: the GL pass's rule, with the context's
    ``headlight``.
    """
    return navigationinfo.headlight(navigation, lights, document, setting)


def light_records(lamps: Iterable[tuple[Any, Any, Any]], headlight: bool,
                  slots: Optional[dict[int, int]] = None) -> list[LightRecord]:
    """The lights of a frame, in eye space, from ``(node, path, matrix)`` triples.

    ``matrix`` is the light's model-view under the camera.  The GL pass's own
    :func:`~OpenGLContext.passes.shaderpass.configure_light_from_node` makes
    each, so a light means the same here.  Lights that are off are left out, and
    the headlight, a white directional light along the view, follows the rest.  ``slots``, where given, is
    filled with the record each light is, by its index among ``lamps``.
    """
    from OpenGLContext.passes.shaderpass import configure_light_from_node

    recorder = _LightRecorder()
    for index, (node, _path, matrix) in enumerate(lamps):
        configure_light_from_node(recorder, index, node, matrix)  # type: ignore[arg-type]  # the recorder stands in for the program
    records = recorder.records
    if slots is not None:
        slots.update(recorder.slots)
    if headlight:
        records.append(LightRecord(kind=1, color=(1.0, 1.0, 1.0), direction=(0.0, 0.0, -1.0)))
    return records


def pack_frame(clip: Any, lights: Sized, ambient: Sequence[float],
               exposure: float, tone_curve: int, linear: bool, document: bool = False,
               fog: Optional[tuple[int, float, Sequence[float]]] = None,
               viewport: Sequence[float] = (1.0, 1.0),
               ibl: tuple[int, float, float, float] = (0, 1.0, 1.0, 0.0), eye_to_world: Any = None,
               hdr: bool = False, x3d: Sequence[float] = (0.0, 0.0, 0.0, 0.0),
               projectors: bytes = layerplan.NO_PROJECTORS, view: Sequence[float] = (0.0, 0.0, 0.0, 0.0),
               target: Sequence[float] = (0.0, 0.0), fill: Sequence[float] = (0.0, 0.0, 0.0, 0.0),
               lod_bias: float = 0.0, more_lights: int = 0, weather: bytes = bytes(weatherblock.WEATHER_BYTES),
               environment_turn: Any = None, flipped: bool = False) -> bytes:
    """The frame's ``Frame`` block: projection, fill light, display settings, fog, the weather and the count of
    ``lights``, records or rows of the light buffer.

    ``document`` says the scene is drawn by X3D's rules, which tone-maps what a document gives as displayed colours (a
    background's).  ``fog`` is :func:`fog_parameters`'s answer; none is no fog.  ``viewport`` is the target's size in
    pixels, which a point's size in pixels is placed against.  ``ibl`` is the environment light's mode (0 off, 1 the
    analytic sky, 2 the prefiltered probe), its intensity, the studio fill of a non-metal and the highest mip level of
    the probe's specular map, and ``eye_to_world`` the inverse of the camera's view, which turns an eye-space direction
    into the sky's.  ``hdr`` draws linear colour for the bloom composite to tone-map.  ``x3d`` is 1 where every face is
    lit with its own normal, 1 where the colours X3D gives as displayed are lit in linear light, and 1 where a
    document's Material is lit without its textures and the result multiplied by its main texture (:func:`x3d_shading`).
    ``projectors`` is :func:`~OpenGLContext.passes.device.layerplan.pack_projectors`'s answer.  ``view`` is the
    rectangle of the target the frame is drawn into, ``(x, y, width, height)`` from its top left, and ``target`` the
    target's size, which a transmissive draw and the scatter buffer are read by; a ``view`` of zeros is the whole
    target.  ``fill`` is the colour the view is cleared to.  ``lod_bias`` is added to the mip level the material's maps
    are read at.  ``more_lights`` is how many lights the light buffer holds after ``lights``. ``weather`` is
    :func:`~OpenGLContext.passes.device.weatherblock.frame_block`'s answer.  ``environment_turn`` is the 3x3 turn (row
    vectors) from a world direction to the direction the environment is read in; None is none.  ``flipped`` says the
    view is drawn turned over in y (:func:`cube_face_clip`), so that the target's row 0 is what GL's row 0 holds.
    """
    mode, density, colour = fog if fog is not None else (0, 0.0, (0.0, 0.0, 0.0))
    head = np.array([
        (float(ambient[0]), float(ambient[1]), float(ambient[2]), 1.0 if document else 0.0),
        (float(exposure), float(tone_curve), 1.0 if linear else 0.0, float(len(lights) + more_lights)),
        (float(colour[0]), float(colour[1]), float(colour[2]), float(density)),
        (float(mode), float(viewport[0]), float(viewport[1]), 1.0 if hdr else 0.0),
        (float(ibl[0]), float(ibl[1]), float(ibl[2]), float(ibl[3])),
    ], dtype=np.float32).tobytes()
    head += matrix_bytes(np.eye(4) if eye_to_world is None else eye_to_world)
    head += np.array([tuple(float(v) for v in x3d)], dtype=np.float32).tobytes()
    light_info = np.array([(0, NO_TILES, 0, 0)], dtype=np.uint32).tobytes()
    area = frame_area(view, target)
    block = matrix_bytes(clip) + head + light_info + projectors + np.array(
        [area, (float(target[0]), float(target[1]), float(lod_bias), 1.0 if flipped else 0.0),
         tuple(float(v) for v in fill)], dtype=np.float32).tobytes() + weather
    turn = np.eye(3) if environment_turn is None else np.asarray(environment_turn, dtype=np.float64)
    block += np.column_stack([turn, np.zeros(3)]).astype(np.float32).tobytes()
    assert len(block) == FRAME_BYTES
    return block


def frame_area(view: Sequence[float], target: Sequence[float]) -> tuple[float, float, float, float]:
    """The rectangle a view is drawn into, ``(x, y, width, height)`` from the target's top left: ``view``, or the whole
    ``target`` where ``view`` is zeros.
    """
    area = (float(view[0]), float(view[1]), float(view[2]), float(view[3]))
    if not any(area):
        return (0.0, 0.0, float(target[0]), float(target[1]))
    return area


def with_light_info(block: bytes, first: int, tile_base: int = NO_TILES, grid_width: int = 0, seed: int = 0,
                    select_from: int = 0) -> bytes:
    """``block``, a frame's block, told where its lights are in the light buffer.

    ``first`` is the buffer's index of the view's first light, ``tile_base`` the index in the tile buffer of the view's
    tile lists (:data:`NO_TILES` for a view whose pixels read all its lights) and ``grid_width`` the tiles of a row of
    them.  ``seed`` is the number the choices among a pixel's lights (``_light_select.slang``) are varied by from frame
    to frame, and ``select_from`` the length of a pixel's list of lights past which it makes them (0 for never).  They
    share one word, the seed's 24 low bits and the length's 8 high.
    """
    info = np.array([(first, tile_base, grid_width, (min(select_from, 255) << 24) | (seed & 0xFFFFFF))],
                    dtype=np.uint32).tobytes()
    return block[:LIGHT_INFO_OFFSET] + info + block[LIGHT_INFO_OFFSET + 16:]


def x3d_shading(shading: str, color_space: str) -> tuple[float, float, float, float]:
    """The frame's ``x3d`` words for a ``shading`` (:data:`~OpenGLContext.passes.shading.SHADINGS`) and ``color_space``.

    ``flat`` lights each face with its own normal; every shading but ``phong`` lights a document's Material
    without its textures and multiplies the result by its main texture; the colour space ``linear`` lights
    the colours X3D gives as displayed in linear light.
    """
    return (1.0 if shading == 'flat' else 0.0, 1.0 if color_space == 'linear' else 0.0,
            0.0 if shading == 'phong' else 1.0, 0.0)


def solid_colour(shape: Any) -> tuple[float, float, float]:
    """The one colour a shape's lines or points are drawn in where they carry none: the GL pass's own."""
    from OpenGLContext import lighting
    from OpenGLContext.scenegraph.appearancecolor import appearance_solid_color

    colour = appearance_solid_color(getattr(shape, 'drawnAppearance', None) or shape.appearance or None,
                                    lighting.x3d_lit(shape.geometry))
    return (float(colour[0]), float(colour[1]), float(colour[2]))


def line_vertices(node: Any, solid: Sequence[float]) -> Optional[tuple[bytes, int]]:
    """An IndexedLineSet as line-list vertices, position then colour, and their count; None where it has none.

    Each polyline becomes a pair of vertices per segment, in the node's own
    colours or in ``solid`` where it has none.
    """
    positions, colours = node._expand_line_vertices()
    if not len(positions):
        return None
    if not (node.color and len(node.color.color)):
        colours = np.tile(np.asarray(solid, dtype=np.float32), (len(positions), 1))
    rows = np.concatenate([positions, colours], axis=1).astype(np.float32)
    return rows.tobytes(), len(rows)


def point_vertices(node: Any, solid: Sequence[float]) -> Optional[tuple[bytes, int]]:
    """A PointSet as one position and colour per point, and their count; None where it has none."""
    from OpenGLContext.scenegraph import coordinates

    if not node.coord:
        return None
    positions = np.asarray(coordinates.points(node.coord), dtype=np.float32).reshape(-1, 3)
    if not len(positions):
        return None
    colours = (np.asarray(node.pointColours(), dtype=np.float32).reshape(len(positions), -1)[:, :3]
               if node.hasPointColours()
               else np.tile(np.asarray(solid, dtype=np.float32), (len(positions), 1)))
    return np.concatenate([positions, colours], axis=1).astype(np.float32).tobytes(), len(positions)


def _stream_corners(mesh: Any) -> Optional[tuple[str, np.ndarray]]:
    """The vertex numbers of the points or line segments of a ``PBRMesh``, as ``('line' or 'point', numbers)``; None for
    any other mesh.
    """
    from OpenGLContext.scenegraph import pbrmesh

    positions = getattr(mesh, 'positions', None)
    if positions is None or not len(positions):
        return None
    corners = (np.arange(len(positions), dtype=np.int64) if mesh.indices is None
               else np.asarray(mesh.indices, dtype=np.int64).ravel())
    mode = mesh.draw_mode
    if mode == pbrmesh.POINTS:
        kind, chosen = 'point', corners
    elif mode in (pbrmesh.LINES, pbrmesh.LINE_STRIP, pbrmesh.LINE_LOOP):
        if mode == pbrmesh.LINES:
            pairs = corners[:len(corners) // 2 * 2].reshape(-1, 2)
        else:
            pairs = np.stack([corners[:-1], corners[1:]], axis=1) if len(corners) > 1 else np.zeros((0, 2), np.int64)
            if mode == pbrmesh.LINE_LOOP and len(corners) > 2:
                pairs = np.concatenate([pairs, [[corners[-1], corners[0]]]])
        kind, chosen = 'line', pairs.ravel()
    else:
        return None
    return (kind, chosen) if len(chosen) else None


def mesh_stream_arrays(mesh: Any) -> Optional[tuple[str, Any]]:
    """The lines or points of a ``PBRMesh`` (glTF's primitive modes) as ``('line' or 'point', arrays)``; None for a mesh
    of triangles or one with none.

    The arrays (:class:`ComposedArrays`) have a vertex for each point, or for each end of each segment, in the order
    they are drawn, with every attribute of the mesh; the indices count them.  A strip is a segment from each vertex to
    the next, and a loop closes it.
    """
    found = _stream_corners(mesh)
    if found is None:
        return None
    kind, chosen = found
    count = len(mesh.positions)

    def drawn(values: Any) -> Optional[np.ndarray]:
        return None if values is None or len(values) != count else np.asarray(values)[chosen]

    normals = drawn(mesh.normals)
    if normals is None:
        normals = np.tile(np.array((0.0, 0.0, 1.0), np.float32), (len(chosen), 1))
    arrays = meshdata.arrays(np.asarray(mesh.positions)[chosen], normals, drawn(mesh.texcoords), drawn(mesh.colors),
                             indices=np.arange(len(chosen), dtype=np.uint32), texcoords1=drawn(mesh.texcoords1),
                             tangents=drawn(mesh.tangents), texcoords3d=drawn(mesh.texcoords3d))
    return kind, arrays


def point_size_of(node: Any, properties: Any) -> Any:
    """The :class:`~OpenGLContext.scenegraph.drawproperties.PointSize` a point set draws at."""
    return node.pointSize(properties)


def point_block(size: Any) -> bytes:
    """A point draw's size rows for the object block: scale, minimum, maximum; then attenuation."""
    a, b, c = size.attenuation
    return np.array([(size.scale, size.minimum, size.maximum, 0.0), (a, b, c, 0.0)],
                    dtype=np.float32).tobytes()


def pack_depth_object(model_view: Any) -> bytes:
    """A shadow caster's ``Object`` block: its placement in the light's view and nothing else."""
    return matrix_bytes(model_view) + bytes(OBJECT_BYTES - 64)


def pack_layer_frame(clip: Any, size: int = 1) -> bytes:
    """The ``Frame`` block of a shadow map's pass: the light's projection, and the map's side in texels.

    A depth pass reads the projection; a point that casts a shadow is sized in texels of the map, which
    is the size where the lit pass has the target's pixels.
    """
    block = bytearray(matrix_bytes(clip) + bytes(FRAME_BYTES - 64))
    at = 64 + 3 * 16 + 4
    block[at:at + 8] = np.array([size, size], dtype=np.float32).tobytes()
    return bytes(block)


def point_tail(size: Any) -> bytes:
    """The material half of a point draw's ``Object`` block: the size rows where the shader reads them."""
    return bytes(16) + point_block(size) + bytes(32)


def pack_point_object(model_view: Any, size: Any) -> bytes:
    """A point draw's ``Object`` block: the matrices, with the size rows where the shader reads them."""
    block = matrix_bytes(model_view) + normal_matrix_bytes(model_view) + point_tail(size)
    assert len(block) == OBJECT_BYTES
    return block


def fog_parameters(path: Any) -> tuple[int, float, tuple[float, float, float]]:
    """``(mode, density, colour)`` of the Fog at the end of ``path``; mode 0 is no fog.

    The GL pass's own numbers: ``density`` is the reciprocal of the visibility
    range, scaled by the path's matrix.
    """
    from OpenGLContext.scenegraph import fog as fognode

    if path is None:
        return (fognode.FOG_NONE, 0.0, (0.6, 0.7, 0.85))
    return path[-1].fogParameters(path.transformMatrix())  # type: ignore[no-any-return]  # the node's own answer


def strip_triangles(count: int, offset: int = 0) -> np.ndarray:
    """Corner indices of the triangles of a strip of ``count`` vertices starting at ``offset``."""
    if count < 3:
        return np.zeros(0, dtype=np.uint32)
    first = np.arange(count - 2, dtype=np.uint32)
    odd = (first % 2).astype(bool)
    corners = np.stack([first, first + 1, first + 2], axis=1)
    corners[odd] = corners[odd][:, [1, 0, 2]]
    return (corners.ravel() + offset).astype(np.uint32)


def without_translation(matrix: Any) -> np.ndarray:
    """``matrix`` with its move removed, so what it places follows the camera's turn and not its position."""
    stripped = np.array(matrix, dtype=np.float64, copy=True)
    stripped[3, :3] = 0.0
    stripped[:3, 3] = 0.0
    return stripped


def background_mesh(node: Any) -> Optional[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """A gradient Background's sphere as ``(positions, colours, triangle indices)``; None where it has no colours.

    Built as the GL pass builds it: the node's own ``buildSphere`` for one
    segment, turned about the vertical to make the ring, each segment a triangle
    strip.
    """
    from OpenGLContext.scenegraph.spherebackground import SEGMENTS

    build = getattr(node, 'buildSphere', None)
    if build is None:
        return None
    colour_set = node.colorSet()
    if not len(colour_set):
        return None
    vertices, colours = build(colour_set)
    segments = int(SEGMENTS)
    positions, shades, corners = [], [], []
    for index in range(segments):
        angle = index * 2.0 * np.pi / segments
        cos_a, sin_a = np.cos(angle), np.sin(angle)
        turned = np.array(vertices, dtype=np.float32, copy=True)
        turned[:, 0] = vertices[:, 0] * cos_a - vertices[:, 2] * sin_a
        turned[:, 2] = vertices[:, 0] * sin_a + vertices[:, 2] * cos_a
        corners.append(strip_triangles(len(vertices), index * len(vertices)))
        positions.append(turned)
        shades.append(np.asarray(colours, dtype=np.float32))
    return (np.concatenate(positions).astype(np.float32),
            np.concatenate(shades).astype(np.float32),
            np.concatenate(corners).astype(np.uint32))


@dataclass
class Walked:
    """What a walk of the scene found: shapes, lights, backgrounds and fogs with their paths, and the cameras' paths."""

    shapes: list[tuple[Any, Any]] = field(default_factory=list)
    lights: list[tuple[Any, Any]] = field(default_factory=list)
    backgrounds: list[tuple[Any, Any]] = field(default_factory=list)
    #: The backgrounds of every layer, one of which lights the frame, where ``backgrounds`` are those of one layer;
    #: empty where they are the scene's.
    every_background: list[tuple[Any, Any]] = field(default_factory=list)
    fogs: list[tuple[Any, Any]] = field(default_factory=list)
    #: The paths of the Viewpoints and NavigationInfos, which bind as the GL pass binds them.
    viewpoints: list[Any] = field(default_factory=list)
    navigations: list[Any] = field(default_factory=list)
    #: The image-based lights the scene lights itself by: ImageBasedLight nodes, and the EnvironmentLights that have
    #: one.
    image_lights: list[tuple[Any, Any]] = field(default_factory=list)
    #: The texture projectors that are on, with their paths.
    projectors: list[tuple[Any, Any]] = field(default_factory=list)
    #: The paths of the scene's ``LayerSet`` nodes, of its ``Viewport`` nodes, and of the ``LayoutLayer``,
    #: ``LayoutGroup`` and ``ScreenGroup`` nodes that the pass places each frame.
    layer_sets: list[Any] = field(default_factory=list)
    viewports: list[Any] = field(default_factory=list)
    placed: list[Any] = field(default_factory=list)
    #: The paths of the scene's Billboards, ``LocalFog``s, ``ClipPlane``s and ``LightGrid``s, outermost first.
    billboards: list[Any] = field(default_factory=list)
    local_fogs: list[Any] = field(default_factory=list)
    clip_planes: list[Any] = field(default_factory=list)
    light_grids: list[Any] = field(default_factory=list)
    #: The paths of the scene's ``Zone`` nodes.
    zones: list[Any] = field(default_factory=list)
    #: The paths of the scene's ``LightProbeGrid`` nodes.
    probe_grids: list[Any] = field(default_factory=list)
    #: The paths of the scene's environmental sensors and pick sensors, which are told each frame what they sense.
    environment_sensors: list[Any] = field(default_factory=list)
    pick_sensors: list[Any] = field(default_factory=list)
    #: The paths of the scene's LOD nodes, whose levels a frame chooses before it gathers what to draw.
    levelled: list[Any] = field(default_factory=list)
    #: The paths of the scene's ``RayProxy`` nodes, whose shapes the ray scene holds and the frame does not draw.
    ray_proxies: list[Any] = field(default_factory=list)
    #: The layer nodes that are not geometry of a shape (a particle emitter) and have a WebGPU renderer, with their
    #: paths.
    layers: list[tuple[Any, Any]] = field(default_factory=list)


class _Selected(tuple):
    """The rendered children of a node that chooses them, which a walk made by parts walks as parts of their own
    (:func:`_selection`).
    """

    __slots__ = ()


def _children(nodes: Iterable[Any], parent: Any, kept: dict, fresh: dict, dynamic: list,
              split: bool) -> Iterator[tuple[Any, Any, Optional[Sequence[Any]]]]:
    """``(node, path, None)`` of every node under ``nodes``, parents before their children.

    With ``split``, a group whose children are walked one at a time (``walksByChild``) comes with those children as the
    third item and they are not gone into, and so does a node that chooses its rendered children (a LOD, a Switch), as a
    :class:`_Selected`.
    """
    for node in nodes:
        if isinstance(node, x3dnodes.X3DBoundedObject) and not node.visible:
            continue    # X3D's `visible` (KHR_node_visibility): the node and what is under it are out of the frame
        key = (id(parent), id(node))
        found = kept.get(key)
        # The entry holds its parent and node, so a key that is now another object's address is not taken for this one's
        if found is not None and found[0] is parent and found[1] is node:
            path = found[2]
        else:
            path = parent + node
        fresh[key] = (parent, node, path)
        rendered = getattr(node, 'renderedChildren', None)
        if rendered is None:
            yield node, path, None
            continue
        children = rendered()
        chooses = _chooses_children(type(node))
        if split and getattr(node, 'walksByChild', False):
            if chooses:
                dynamic.append((node, tuple(children)))
            yield node, path, children
        elif split and chooses:
            yield node, path, _Selected(children)
        else:
            if chooses:
                dynamic.append((node, tuple(children)))
            yield node, path, None
            yield from _children(children, path, kept, fresh, dynamic, split)


#: Sent when any node's X3D ``visible`` is set, which puts the node and what is under it in the walk or out of it.
VISIBLE_SIGNAL = ('set', x3dnodes.X3DBoundedObject.visible)

#: What a class of node is to a walk: the name of the list of :class:`Walked` it goes in, or None; made once for each
#: class that is walked.
_KINDS: dict[type, Optional[str]] = {}

#: Whether a class of node chooses its rendered children by more than its children field (a Switch, a LOD, an Inline).
_CHOOSERS: dict[type, bool] = {}

#: The lists of :class:`Walked` whose entries are ``(node, path)`` and not the path alone.
_WITH_NODE = frozenset({'backgrounds', 'fogs', 'image_lights', 'layers'})

_WALKED_LISTS = tuple(each.name for each in fields(Walked))

#: The field a class of node declares by a name, or None; made once for each class and name.
_FIELDS: dict[tuple[type, str], Any] = {}


def _field_of(cls: type, name: str) -> Any:
    """The scenegraph field ``cls`` declares as ``name``, whose being set sends a message; None where the attribute is
    anything else (a property).
    """
    key = (cls, name)
    if key not in _FIELDS:
        found = getattr(cls, name, None)
        _FIELDS[key] = found if isinstance(found, vrmlfield.Field) else None
    return _FIELDS[key]


def _copy(walked: Walked) -> Walked:
    """A :class:`Walked` with lists of its own, holding what those of ``walked`` hold."""
    return Walked(**{name: list(getattr(walked, name)) for name in _WALKED_LISTS})


class _Choices:
    """A count of the choices that Switch and LOD nodes announce, which a kept walk compares with the count it was last
    current at.

    The nodes that made the last ``kept`` announcements are remembered, so that a walk asks the nodes that announced
    since it was current and not all it holds.
    """

    def __init__(self, kept: int = 4096) -> None:
        self._count = 0
        self._connected = False
        # Ids, as a node that has gone may leave its id to one made later, which is then asked for nothing.
        self._senders: collections.deque[int] = collections.deque(maxlen=max(int(kept), 1))

    def count(self) -> int:
        """The announcements so far; they are listened for from the first ask."""
        if not self._connected:
            from pydispatch import dispatcher  # noqa: PLC0415 kept with its use

            from OpenGLContext.scenegraph.switch import SWITCH_CHANGE_SIGNAL  # noqa: PLC0415 kept with its use

            dispatcher.connect(self._announced, signal=SWITCH_CHANGE_SIGNAL)
            self._connected = True
        return self._count

    def since(self, count: int) -> Optional[set[int]]:
        """The ids of the nodes that announced after the announcement ``count``; None where more were announced than are
        remembered.
        """
        made = self._count - count
        if made > len(self._senders):
            return None
        return set(itertools.islice(self._senders, len(self._senders) - made, None))

    def _announced(self, sender: Any = None, **_named: Any) -> None:
        self._count += 1
        self._senders.append(id(sender))


_choices = _Choices()

#: Whether a class of node announces each change of what it renders.
_ANNOUNCERS: dict[type, bool] = {}


def _announces(cls: type) -> bool:
    """Whether a node of ``cls`` sends :data:`~OpenGLContext.scenegraph.switch.SWITCH_CHANGE_SIGNAL` where its rendered
    children change: a Switch and a LOD.
    """
    found = _ANNOUNCERS.get(cls)
    if found is None:
        from OpenGLContext.scenegraph import lod, switch  # noqa: PLC0415 kept with its use

        found = _ANNOUNCERS[cls] = issubclass(cls, (switch.Switch, lod.Levelled))
    return found


def _chooses_children(cls: type) -> bool:
    """Whether a node of ``cls`` has rendered children that its children field does not determine.

    A group's rendered children change with its children field, which sends a message.  A node that overrides
    ``renderedChildren`` may choose them by something else, so a kept walk asks it again each frame.
    """
    found = _CHOOSERS.get(cls)
    if found is None:
        from OpenGLContext.scenegraph import grouping  # noqa: PLC0415 kept with its use

        found = _CHOOSERS[cls] = getattr(cls, 'renderedChildren', None) is not grouping.Grouping.renderedChildren
    return found


def _kind_of(cls: type) -> Optional[str]:
    """The list of :class:`Walked` a node of ``cls`` goes in, from the first of these it is a kind of."""
    from OpenGLContext.scenegraph import billboard, lightgrid, lod, rayproxy
    from OpenGLContext.scenegraph import lightprobegrid
    from OpenGLContext.scenegraph import zone as zonenodes
    from OpenGLContext.scenegraph import fog as fognode

    for name, kind in (
            ('environment_sensors', x3dnodes.X3DEnvironmentalSensorNode),
            ('pick_sensors', x3dnodes.X3DPickSensorNode),
            ('levelled', lod.Levelled), ('ray_proxies', rayproxy.RayProxy), ('local_fogs', x3dnodes.LocalFog),
            ('clip_planes', x3dnodes.ClipPlane), ('light_grids', lightgrid.LightGrid),
            ('probe_grids', lightprobegrid.LightProbeGrid),
            ('billboards', billboard.Billboard), ('zones', zonenodes.Zone), ('layer_sets', x3dnodes.LayerSet),
            ('viewports', x3dnodes.X3DViewportNode), ('backgrounds', nodetypes.Background), ('fogs', fognode.Fog),
            ('viewpoints', nodetypes.Viewpoint), ('navigations', nodetypes.NavigationInfo),
            ('image_lights', ImageBasedLight),
            ('lights', nodetypes.Light)):
        if issubclass(cls, kind):
            return name
    from OpenGLContext.passes.device import nodedrawers

    return 'layers' if nodedrawers.drawer_class_of(cls) is not None else None


@dataclass
class _Structure:
    """What a walk of the scene found that only a change to the scene's structure changes."""

    #: The lists of :class:`Walked` that are not chosen by what the nodes say each frame.
    fixed: Walked
    #: Every node that may be a shape, a light, an environment light or a projector, in walk order, with its path and
    #: the list its kind puts it in (None for no list).
    candidates: list[tuple[Any, Any, Optional[str]]]
    #: Each node that chooses its rendered children, with the children it had.
    dynamic: list[tuple[Any, tuple]]
    #: The nodes that are bound to the context that draws them (a TimeSensor, a KeySensor), in walk order.
    bindable: list[Any] = field(default_factory=list)
    #: The fields of the candidates whose being set changes what the nodes say: the ``geometry`` of a shape and the
    #: ``on`` of a light.
    watched: set[Any] = field(default_factory=set)
    #: ``(node, name)`` of each candidate whose ``name`` is not such a field, which every frame asks.
    polled: list[tuple[Any, str]] = field(default_factory=list)
    #: The structures this one is made of end to end, where it was merged from several.
    parts: Sequence[_Structure] = ()
    #: What :func:`_chosen` made of the candidates and what it read of them to make it: which have a geometry and which
    #: lights are on (None where the lists were made from those of the parts), the lists, and the count of sets with the
    #: polled answers it was read at.
    chosen: Optional[tuple[Optional[list[bool]], Optional[list[Any]], Walked, Any]] = None
    #: The lists :func:`_resolve` answered last, with what :func:`_chosen` answered them from.
    resolved: Optional[tuple[Walked, Walked]] = None
    #: ``(node, path)`` of the node that chooses its rendered children where this is the walk of those children
    #: (:func:`_selection`).
    selecting: Optional[tuple[Any, Any]] = None
    #: ``(node, parent)`` this was walked from by :func:`_walk_part`, which walks it again where it cannot be made
    #: current in parts.
    origin: Optional[tuple[Any, Any]] = None
    #: The count of announced choices (:class:`_Choices`) at which the nodes of :attr:`dynamic` were found to choose
    #: what they have: the count before they were asked when the walk was made, and when they were last asked after
    #: that.
    checked: int = -1

    @functools.cached_property
    def nodes(self) -> list[Any]:
        """The node of each candidate, which a frame reads the geometry of."""
        return [node for node, _path, _name in self.candidates]

    @functools.cached_property
    def lights(self) -> list[Any]:
        """The candidates that are lights."""
        return [node for node, _path, name in self.candidates if name == 'lights']

    def current(self) -> bool:
        """Whether every node that chooses its children still chooses the ones it had.

        A Switch and a LOD announce the choice they change
        (:data:`~OpenGLContext.scenegraph.switch.SWITCH_CHANGE_SIGNAL`), so they are asked again only where one was
        announced since they were last found current; any other node is asked each time.
        """
        count = _choices.count()
        asked = self.unannounced
        if count != self.checked:
            announced = None if self.checked < 0 else _choices.since(self.checked)
            if announced is None:
                asked = self.dynamic
            else:
                announcing = self.announcing
                asked = [*asked, *(announcing[each] for each in announced if each in announcing)]
        for node, held in asked:
            now = node.renderedChildren()
            if len(now) != len(held) or not all(map(operator.is_, now, held)):
                return False
        self.checked = count
        return True

    @functools.cached_property
    def announcing(self) -> dict[int, tuple[Any, tuple]]:
        """The nodes of :attr:`dynamic` that announce their choice, by id."""
        return {id(node): (node, held) for node, held in self.dynamic if _announces(type(node))}

    @functools.cached_property
    def unannounced(self) -> list[tuple[Any, tuple]]:
        """The nodes of :attr:`dynamic` that do not announce their choice."""
        return [(node, held) for node, held in self.dynamic if not _announces(type(node))]

    def read(self, nodes: Sequence[Any], classes: Iterable[type], name: str) -> None:
        """Note that a frame reads ``name`` of the candidates ``nodes``, whose classes are among ``classes``: by the
        message a class's field sends, or by asking each node of a class that has no such field.  Looked up once a
        class, since a walk is made again as often as a world streams."""
        asked: set[type] = set()
        for cls in classes:
            found = _field_of(cls, name)
            if found is None:
                asked.add(cls)
            else:
                self.watched.add(found)
        if asked:
            self.polled.extend((node, name) for node in nodes if type(node) in asked)

    def said_by_nodes(self) -> tuple[list[bool], list[Any]]:
        """Which candidates have a geometry and which of the lights are on, asked of every one."""
        shown = list(map(bool, map(getattr, self.nodes, itertools.repeat('geometry'), itertools.repeat(None))))
        lit = list(map(getattr, self.lights, itertools.repeat('on'), itertools.repeat(False)))
        return shown, lit


class _Gathered:
    """What a walk has found in a run of nodes, from which it makes their :class:`_Structure`."""

    def __init__(self) -> None:
        self.fixed = Walked()
        self.candidates: list[tuple[Any, Any, Optional[str]]] = []
        self.bindable: list[Any] = []
        self.shapes: list[Any] = []
        self.lights: list[Any] = []
        #: The announcements made before the nodes were asked what they render, which what is made of them is current
        #: at.
        self.started = _choices.count()

    def add(self, found: Any, path: Any) -> None:
        """Take in one node of the walk."""
        if isinstance(found, Placed):
            self.fixed.placed.append(path)
        cls = type(found)
        kinds = _KINDS
        if cls not in kinds:
            kinds[cls] = _kind_of(cls)
        name = kinds[cls]
        if hasattr(found, 'bind'):
            self.bindable.append(found)
        # A candidate with no geometry attribute is a light, which has no ``geometry`` to be told of.  A list of
        # geometries is a holder's, such as a NurbsSet's, which is not drawn itself.
        if hasattr(found, 'geometry') and not isinstance(found.geometry, list):
            self.shapes.append(found)
            self.candidates.append((found, path, name))
            if name == 'lights':
                self.lights.append(found)
        elif name == 'lights':
            self.lights.append(found)
            self.candidates.append((found, path, name))
        elif name is not None:
            getattr(self.fixed, name).append((found, path) if name in _WITH_NODE else path)

    def structure(self, dynamic: list[tuple[Any, tuple]]) -> _Structure:
        made = _Structure(self.fixed, self.candidates, dynamic, self.bindable)
        made.checked = self.started
        made.read(self.shapes, set(map(type, self.shapes)), 'geometry')
        made.read(self.lights, set(map(type, self.lights)), 'on')
        return made


def _walk_part(node: Any, parent: Any, paths: dict, fresh: dict, subtrees: Optional[_Subtrees] = None) -> _Structure:
    """The walk of one ``node`` under the path ``parent``: what each node under it is, and its path.  ``paths`` are the
    last walk's, ``fresh`` receives this one's.  With ``subtrees``, the children of a group that is walked by child are
    taken from there, and the children a node chooses are parts of their own."""
    parts: list[_Structure] = []
    dynamic: list[tuple[Any, tuple]] = []
    gathered = _Gathered()
    for found, path, streamed in _children([node], parent, paths, fresh, dynamic, subtrees is not None):
        gathered.add(found, path)
        if streamed is not None:
            assert subtrees is not None
            # What was gathered so far comes before the children in the walk's order, and what follows them after.
            parts.append(gathered.structure([]))
            gathered = _Gathered()
            if isinstance(streamed, _Selected):
                parts.append(_selection(found, path, streamed, [_walk_part(child, path, paths, fresh, subtrees)
                                                                for child in streamed]))
            else:
                subtrees.groups += 1
                parts.extend(subtrees.walked(child, path, paths, fresh) for child in streamed)
    last = gathered.structure(dynamic)
    made = last if not parts else _merge([*_bunched(parts), last])
    made.origin = (node, parent)
    return made


#: The most parts a merged structure is made of where a walk has more: those are merged this many at a time, so that a
#: part walked again makes the lists of the bunch it is in and not of every part beside it.
BUNCH = 16


def _bunched(parts: list[_Structure]) -> list[_Structure]:
    """``parts`` in order, merged :data:`BUNCH` at a time until there are no more than that."""
    while len(parts) > BUNCH:
        parts = [_merge(parts[at:at + BUNCH]) for at in range(0, len(parts), BUNCH)]
    return parts


def _selection(node: Any, path: Any, children: Sequence[Any], kids: list[_Structure]) -> _Structure:
    """The walk of the ``children`` a ``node`` at ``path`` chose, ``kids`` being the walk of each: current while the
    node chooses them again and each is.
    """
    made = _merge(kids)
    made.dynamic.insert(0, (node, tuple(children)))
    made.selecting = (node, path)
    return made


def _renewed(structure: _Structure, paths: dict, fresh: dict, subtrees: Optional[_Subtrees]) -> Optional[_Structure]:
    """``structure`` made current: itself where it is, otherwise the parts of it that are not, walked again, and the
    others as they were.

    A node that chose other children has them walked and its other children are kept, so that a LOD choosing another
    level costs the walk of that level and not of the node that holds it.  None where a part that is not current cannot
    be walked alone and ``structure`` was not made by :func:`_walk_part`.
    """
    if structure.current():
        return structure
    if structure.selecting is not None:
        node, path = structure.selecting
        held = structure.dynamic[0][1]
        children = tuple(node.renderedChildren())
        kids = []
        for child in children:
            kept = next((kid for each, kid in zip(held, structure.parts, strict=True) if each is child), None)
            renewed = None if kept is None else _renewed(kept, paths, fresh, subtrees)
            kids.append(renewed if renewed is not None else _walk_part(child, path, paths, fresh, subtrees))
        return _selection(node, path, children, kids)
    if structure.parts:
        renewed_parts = []
        for part in structure.parts:
            made = _renewed(part, paths, fresh, subtrees)
            if made is None:
                break
            renewed_parts.append(made)
        else:
            joined = _merge(renewed_parts)
            joined.origin = structure.origin
            return joined
    if structure.origin is not None:
        node, parent = structure.origin
        return _walk_part(node, parent, paths, fresh, subtrees)
    return None


class _Subtree(NamedTuple):
    """The walk of one child of a group that is walked by child."""

    parent: Any
    node: Any
    part: _Structure
    #: The entries of the table of paths for the nodes under it.
    paths: dict


class _Subtrees:
    """The walks of the children of the scene's streaming groups, kept from one walk to the next.

    A kept one is answered while its group's path is the one it was walked under and every node in it that chooses its
    children still chooses the same.  A change to the structure anywhere but in a streaming group's own children
    forgets them all (:attr:`StructureWatch.elsewhere`), and one that holds a streaming group of its own is not kept,
    that group's changes not being counted there.
    """

    def __init__(self) -> None:
        self._held: dict[tuple[int, int], _Subtree] = {}
        self._asked: dict[tuple[int, int], _Subtree] = {}
        #: How many streaming groups the walks have gone into.
        self.groups = 0

    def walked(self, node: Any, parent: Any, paths: dict, fresh: dict) -> _Structure:
        """The walk of ``node``, a child of the streaming group at the path ``parent``."""
        key = (id(parent), id(node))
        found = self._held.get(key)
        own: dict = {}
        before = self.groups
        # The entry holds its parent and node, so a key that is now another object's address is not taken for this one's
        if found is not None and found.parent is parent and found.node is node:
            if found.part.current():
                fresh.update(found.paths)
                self._asked[key] = found
                return found.part
            own = dict(found.paths)
            part = _renewed(found.part, paths, own, self) or _walk_part(node, parent, paths, own, self)
        else:
            part = _walk_part(node, parent, paths, own, self)
        fresh.update(own)
        if self.groups == before:
            self._asked[key] = _Subtree(parent, node, part, own)
        return part

    def forget(self) -> None:
        """Walk every child again when it is next asked for."""
        self._held = {}

    def keep(self, whole: bool) -> None:
        """Hold what was asked for since the last call; ``whole`` where the walk was of the whole scene, so that nothing
        else is held.
        """
        if whole:
            self._held = self._asked
        else:
            self._held.update(self._asked)
        self._asked = {}


def _extend(walked: Walked, more: Walked) -> None:
    """Put what the lists of ``more`` hold at the end of those of ``walked``."""
    for name in _WALKED_LISTS:
        found = getattr(more, name)
        if found:
            getattr(walked, name).extend(found)


def _merge(parts: Sequence[_Structure]) -> _Structure:
    """The structure of the nodes whose walks are ``parts``, in their order."""
    fixed = Walked()
    for each in parts:
        _extend(fixed, each.fixed)
    joined = itertools.chain.from_iterable
    made = _Structure(fixed, list(joined(part.candidates for part in parts)),
                      list(joined(part.dynamic for part in parts)),
                      list(joined(part.bindable for part in parts)), set().union(*(part.watched for part in parts)),
                      list(joined(part.polled for part in parts)), tuple(parts))
    made.checked = min((part.checked for part in parts), default=_choices.count())
    return made


def _structure_parts(nodes: Iterable[Any], paths: dict, subtrees: Optional[_Subtrees] = None) -> list[_Structure]:
    """The walk of each of ``nodes``.  ``paths`` is the table of the last walk's paths, replaced by this one's."""
    from OpenGLContext.scenegraph import nodepath

    root = paths.get('root')
    if root is None:    # an empty path is false, so not `or`
        root = nodepath.NodePath([])
    fresh: dict = {'root': root}
    parts = [_walk_part(node, root, paths, fresh, subtrees) for node in nodes]
    if subtrees is not None:
        subtrees.keep(whole=True)
    paths.clear()
    paths.update(fresh)
    return parts


def _structure(nodes: Iterable[Any], paths: dict) -> _Structure:
    """The walk of ``nodes``: what each node is, and its path.  ``paths`` is the table of the last walk's paths,
    replaced by this one's.
    """
    return _merge(_structure_parts(nodes, paths))


def _asked(structure: _Structure, sets: Optional[int]) -> Any:
    """What says whether ``structure``'s lists are still the ones to answer: the count of sets, and what the candidates
    with no field that sends one answer now; None without a count."""
    if sets is None:
        return None
    return sets, [bool(getattr(node, name, None)) for node, name in structure.polled]


def _chosen(structure: _Structure, sets: Optional[int], at: Any) -> Walked:
    """The lists the candidates of ``structure`` make, as the nodes say they are now; those answered before where ``at``
    (:func:`_asked`) is what it was.  A structure made of parts makes them from its parts', so that a part that was
    walked before asks nothing of its nodes."""
    held = structure.chosen
    if held is not None and at is not None and held[3] == at:
        return held[2]
    if structure.parts and sets is not None:
        found = Walked()
        start = 0
        for part in structure.parts:
            # The answers of the candidates with no field are those of the parts in their order, which `at` holds
            end = start + len(part.polled)
            _extend(found, _chosen(part, sets, None if at is None else (at[0], at[1][start:end])))
            start = end
        structure.chosen = (None, None, found, at)
        return found
    shown, lit = structure.said_by_nodes()
    if held is not None and held[0] == shown and held[1] == lit:
        structure.chosen = (shown, lit, held[2], at)
        return held[2]
    found = Walked()
    for (node, path, name), has_geometry in zip(structure.candidates, shown, strict=True):
        if has_geometry:    # an empty field is NULL, which is false
            found.shapes.append((node, path))
            continue
        if name is None:
            continue
        if name != 'lights':
            getattr(found, name).append((node, path) if name in _WITH_NODE else path)
            continue
        if isinstance(node, x3dnodes.EnvironmentLight):
            found.image_lights.append((node, path))
        elif is_projector(node):
            if getattr(node, 'on', False):
                found.projectors.append((node, path))
        elif getattr(node, 'on', False):
            found.lights.append((node, path))
    structure.chosen = (shown, lit, found, at)
    return found


def _resolve(structure: _Structure, sets: Optional[int] = None) -> Walked:
    """The :class:`Walked` of a frame: the structure's lists, and the shapes and lights as the nodes say they are now.

    What the nodes say is which have a geometry and which lights are on.  ``sets`` is the count of the sets of the
    fields that say it (:attr:`StructureWatch.sets`): while it and the answers of the candidates that have no such field
    are what the last frame read, the lists are the last frame's and no other node is asked.  Without it every candidate
    is asked.  The lists are made again where an answer is another.
    """
    chosen = _chosen(structure, sets, _asked(structure, sets))
    held = structure.resolved
    if held is None or held[1] is not chosen:
        found = _copy(structure.fixed)
        _extend(found, chosen)
        held = structure.resolved = (found, chosen)
    return _copy(held[0])


def walk(nodes: Iterable[Any], paths: Optional[dict] = None) -> Walked:
    """The shapes with geometry and the lights under ``nodes``, walked as the render pass walks.

    ``paths`` is the table of the last walk's paths, which this one reuses where a node is
    under the same parent and leaves holding this walk's: a path that is kept answers its
    transform from the scenegraph's cache, where a new one works it out.

    A light that is not on and a texture projector are left out of ``lights``, as the GL pass leaves them out of its
    lamps; the projectors that are on are in ``projectors``.  An ImageBasedLight and an EnvironmentLight are not lamps:
    they are listed in ``image_lights`` for the environment probe.
    """
    return _resolve(_structure(nodes, paths if paths is not None else {}))


#: The messages a change to a group's list of children sends.
_CHILD_LIST_SIGNALS = (olist.OList.NEW_CHILD_EVT, olist.OList.DEL_CHILD_EVT)


class StructureWatch:
    """A count of the changes to the scene's structure: children added or removed, children replaced, a node shown or
    hidden.

    :attr:`elsewhere` counts those of them that are anything but a change to the children of a group walked by child
    (:attr:`~OpenGLContext.scenegraph.grouping.Grouping.walksByChild`).

    These are the messages the GL pass's observer of the scenegraph acts on, but for a Switch or LOD choosing, which
    :class:`SceneWalk` finds by asking each node that chooses.  :attr:`sets` counts apart the sets of the fields
    :meth:`follow` was given.  What a thread sends while it makes nodes no scene holds
    (:func:`~OpenGLContext.scenegraph.unattached.building`) is counted in neither.  Receivers are held weakly, so the
    watch disconnects as it is collected.
    """

    def __init__(self) -> None:
        from pydispatch import dispatcher  # noqa: PLC0415 kept with its use

        from OpenGLContext.scenegraph import switch  # noqa: PLC0415 kept with its use

        self.generation = 0
        self.elsewhere = 0
        #: How many times a followed field was set or deleted, on any node.
        self.sets = 0
        self._followed: set[Any] = set()
        for signal in (*_CHILD_LIST_SIGNALS, switch.CHILDREN_CHANGE_SIGNAL, VISIBLE_SIGNAL):
            dispatcher.connect(self.changed, signal=signal)

    def changed(self, signal: Any = None, sender: Any = None, **_named: Any) -> None:
        """Count a change to the structure."""
        if not unattached.is_building():
            self.generation += 1
            if not (signal in _CHILD_LIST_SIGNALS and getattr(sender, 'walksByChild', False)):
                self.elsewhere += 1

    def follow(self, watched: Iterable[Any]) -> None:
        """Count from now on in :attr:`sets` each set and deletion of the ``watched`` fields."""
        from pydispatch import dispatcher  # noqa: PLC0415 kept with its use

        for each in watched:
            if each not in self._followed:
                self._followed.add(each)
                dispatcher.connect(self.was_set, signal=('set', each))
                dispatcher.connect(self.was_set, signal=('del', each))
                self.sets += 1

    def was_set(self, **_named: Any) -> None:
        """Count a set of a followed field."""
        if not unattached.is_building():
            self.sets += 1


class SceneWalk:
    """The walk of a scene, made again only where something that shapes it has changed.

    A walk visits every node of the scene, a joint hierarchy's included.  A scene whose nodes are not being added,
    removed or shown or hidden has the same paths from frame to frame, so the walk is kept while the structure's changes
    (:class:`StructureWatch`) have not moved and the scene's own nodes are the ones it was made from.  A node that
    chooses its children by more than its children field (a Switch, a LOD) is asked each frame, and where it chose
    another child the walk of that child is made again (:func:`_renewed`) and the rest of the walk is kept.  Where the
    only changes are to the children of streaming groups
    (:attr:`~OpenGLContext.scenegraph.grouping.Grouping.walksByChild`), the children walked before are taken as they
    were walked (:class:`_Subtrees`).  Which of the kept paths are shapes with a geometry and lights that are on is read
    again after a ``geometry`` or ``on`` field was set (:meth:`StructureWatch.follow`).
    """

    def __init__(self) -> None:
        self._watch = StructureWatch()
        self._paths: dict = {}
        self._structure: Optional[_Structure] = None
        self._parts: list[_Structure] = []
        #: The numbers of the parts that hold a node that chooses its children, which are the only ones a frame asks
        #: whether they are current.
        self._choosing: list[int] = []
        self._nodes: tuple = ()
        self._generation = -1
        self._rebuilds = 0
        self._subtrees = _Subtrees()
        self._elsewhere = -1
        self._by_node: Optional[tuple[tuple[int, int], dict[Any, list[Any]]]] = None

    @property
    def generation(self) -> tuple[int, int]:
        """What counts the walk's structure: the changes to the scene's structure, and how many times the walk was made
        again, whole or in part.
        """
        return self._watch.generation, self._rebuilds

    @property
    def bindable(self) -> list[Any]:
        """The nodes of the last walk that are bound to the context that draws them."""
        return [] if self._structure is None else self._structure.bindable

    def node_paths(self) -> dict[Any, list[Any]]:
        """The paths the last walk's scene has to each of its nodes, held until the scene's structure changes."""
        held = self._by_node
        if held is None or held[0] != self.generation:
            found: dict[Any, list[Any]] = {}
            root = self._paths.get('root')
            if root is not None:
                for node, path, _streamed in _children(self._nodes, root, self._paths, {}, [], False):
                    found.setdefault(node, []).append(path)
            held = self._by_node = (self.generation, found)
        return held[1]

    def walked(self, nodes: Iterable[Any]) -> Walked:
        """The :class:`Walked` of ``nodes``, a set of lists of its own for the caller to change."""
        held = tuple(nodes)
        structure = self._structure
        if (structure is None or self._generation != self._watch.generation or len(held) != len(self._nodes)
                or not all(map(operator.is_, held, self._nodes))):
            # The generation is read first: a message the walk itself provokes is a change to walk again for.
            self._generation = self._watch.generation
            self._rebuilds += 1
            self._forget_what_changed()
            self._parts = _structure_parts(held, self._paths, self._subtrees)
            self._choosing = [number for number, part in enumerate(self._parts) if part.dynamic]
            structure = self._structure = _merge(self._parts)
            self._watch.follow(structure.watched)
            self._nodes = held
        else:
            stale = [number for number in self._choosing if not self._parts[number].current()]
            if stale:
                self._rebuilds += 1
                self._forget_what_changed()
                fresh: dict = {}
                for number in stale:
                    self._parts[number] = (_renewed(self._parts[number], self._paths, fresh, self._subtrees)
                                           or _walk_part(held[number], self._paths['root'], self._paths, fresh,
                                                         self._subtrees))
                self._subtrees.keep(whole=False)
                self._paths.update(fresh)
                self._choosing = [number for number, part in enumerate(self._parts) if part.dynamic]
                structure = self._structure = _merge(self._parts)
                self._watch.follow(structure.watched)
        return _resolve(structure, self._watch.sets)

    def _forget_what_changed(self) -> None:
        """Forget the kept children of the streaming groups where the structure changed in any way but in a streaming
        group's own children.
        """
        if self._elsewhere != self._watch.elsewhere:
            self._elsewhere = self._watch.elsewhere
            self._subtrees.forget()


def _decode(image: Any) -> None:
    """Read the pixels of a PIL picture that has only been opened, by one thread at a time.

    Two texture nodes may hold one picture, and a thread reading ahead of the frame and the frame itself may ask for it
    at once.
    """
    load = getattr(image, 'load', None)
    if load is not None:
        with image.__dict__.setdefault('_oglc_decoding', threading.Lock()):
            load()


def texture_texels(node: Any) -> Optional[np.ndarray]:
    """A texture node's image as ``(height, width, 4)`` uint8, bottom row first unless the node stores the top first.

    An ImageTexture holds a PIL picture once it has loaded, a PixelTexture
    an SFImage, and a Basis Universal texture a file read as its first level.
    None where the node has no pixels yet.
    """
    if node is None:
        return None
    image = getattr(node, 'image', None)
    if image is not None and not hasattr(image, 'convert') and hasattr(image, 'pil'):
        image = image.pil()     # a Basis Universal file: its first level, decoded
    if image is not None and hasattr(image, 'convert'):
        _decode(image)
        texels = np.asarray(image.convert('RGBA'), dtype=np.uint8)
        if not getattr(node, 'TOP_FIRST', False):
            texels = texels[::-1]
        return np.ascontiguousarray(texels)
    from OpenGLContext.scenegraph.imagetexture import sfimage_pixels

    if image is None or not len(image):
        return None
    decoded = sfimage_pixels(image, node)
    if decoded is None:
        return None
    components, width, height, data = decoded
    channels = np.frombuffer(data, dtype=np.uint8).reshape(height, width, components)
    out = np.empty((height, width, 4), dtype=np.uint8)
    if components in (1, 2):
        out[..., 0:3] = channels[..., 0:1]
    else:
        out[..., 0:3] = channels[..., 0:3]
    out[..., 3] = channels[..., components - 1] if components in (2, 4) else 255
    return out
