"""Instanced-geometry support: group render records and draw them in one call.

Large scenes are dominated by the O(N) per-object draw loop (``Shape.Render``).
When many shapes share one geometry (a sphere field, repeated glTF parts, a
scatter of props), they can be collapsed into a single ``glDrawElementsInstanced``
with per-instance data (model matrix, object id, and -- later -- a material index
into a material array). This module owns:

  * the grouping engine (headless, pure): decide which records batch together;
  * GL capability detection: pick the conditional draw path the driver supports.

The grouping is format-neutral, so VRML ``USE``/``DEF`` sharing, glTF shared-mesh
nodes, and ``EXT_mesh_gpu_instancing`` all feed the same batcher.
"""
from __future__ import annotations

import logging
import operator
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from typing import Any, Optional, cast
import numpy as np
import ctypes

from OpenGLContext import renderoptions
from OpenGLContext.passes import shapestate
from OpenGLContext.render import draws, resources
from OpenGLContext.render.compat import Face
from OpenGLContext.render import state as render_state
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    BufferHint, BufferUsage, CullMode, FrontFace, PrimitiveTopology, VertexAttribute, VertexFormat, VertexLayout, VertexStep,
)
from OpenGLContext.scenegraph import vertexsemantics
from OpenGLContext.scenegraph.geometryarrays import FLOAT_ROWS
from OpenGLContext.scenegraph import coordinatedeform, drawproperties, rendermodes
from OpenGLContext.scenegraph.physicalmaterial import appearance_alpha
from OpenGLContext.scenegraph.texturemapping import texture_mapping

log = logging.getLogger(__name__)

__all__ = (
    'Batchers',
    'Classifier',
    'GroupMemo',
    'GroupingBackoff',
    'InstanceGroup',
    'geometry_instance_key',
    'geometry_texture_key',
    'geometry_content_key',
    'geometry_content_instance_key',
    'instance_collapse_is_enabled',
    'build_mesh_gpu',
    'group_material_table',
    'build_instance_groups',
    'record_placements',
    'record_rows',
    'instance_counts',
    'instance_matrices',
    'instance_joint_bases',
    'group_has_sets',
    'member_joint_bases',
    'per_instance',
    'morton_order',
    'Cluster',
    'build_clusters',
    'cluster_cull',
    'max_materials_per_ubo',
    'GLCapabilities',
    'detect_capabilities',
    'INSTANCE_ATTR_LOC',
    'INSTANCE_OBJECT_ID_LOC',
    'INSTANCE_MATERIAL_LOC',
    'INSTANCE_JOINT_BASE_LOC',
    'pack_instance_buffer',
    'draw_instanced_mesh',
)

#: The ``(key, instanceable)`` pair an instance grouping is made with: the
#: batch key of a shape (None for one that cannot batch), and whether it can be
#: drawn instanced at all.
Batchers = tuple[Callable[[Any], Any], Callable[[Any], bool]]

#: One call that answers both: the ``(key, instanceable)`` of a shape.
Classifier = Callable[[Any], tuple[Any, bool]]

# Per-instance attribute locations, from the engine-wide table in
# OpenGLContext.scenegraph.vertexsemantics; a mat4 occupies four consecutive
# locations from the first.
INSTANCE_ATTR_LOC = vertexsemantics.INSTANCE_MODELVIEW
INSTANCE_OBJECT_ID_LOC = vertexsemantics.INSTANCE_OBJECT_ID
INSTANCE_MATERIAL_LOC = vertexsemantics.INSTANCE_MATERIAL
#: Where a skinned instance's joint matrices start in the context's palette.
INSTANCE_JOINT_BASE_LOC = vertexsemantics.INSTANCE_JOINT_BASE

# std140 MaterialBlock stride in bytes (mirrors pbrpass.MATERIAL_UBO stride); used
# to size a per-instance material array against the driver's UBO limit.
MATERIAL_STRIDE_BYTES = 176


def max_materials_per_ubo(block_size_bytes: int,
                          stride: int = MATERIAL_STRIDE_BYTES) -> int:
    """How many materials fit in one uniform block of ``block_size_bytes``.

    A group whose distinct-material count exceeds this must be chunked into
    several instanced draws (GL 3.3 UBOs cap at GL_MAX_UNIFORM_BLOCK_SIZE, 16 KB
    guaranteed). At least 1, so a caller can always make progress.
    """
    return max(1, int(block_size_bytes) // int(stride))


def instance_collapse_is_enabled() -> bool:
    """Whether to collapse distinct-node but identical-content geometry into one
    instanced draw (``OPENGLCONTEXT_INSTANCE_COLLAPSE``, default on; read once).

    On: batch by geometry CONTENT (a cached per-mesh hash), so glTF repeated
    meshes and re-authored primitives instance even when they are separate nodes.
    Off: batch only by shared geometry-node identity (USE/DEF), avoiding the
    one-time content hash on scenes of all-unique meshes.
    """
    return renderoptions.env_flag_once('OPENGLCONTEXT_INSTANCE_COLLAPSE', True)


def styled(appearance: Any) -> bool:
    """Whether `appearance` draws its lines or polygons by an X3D LineProperties
    or FillProperties other than the default

    A styled shape is drawn by its own geometry, not in an instanced group:
    the style is a uniform of the program that draws it.
    """
    if not appearance:
        return False
    return (not drawproperties.line_style(getattr(appearance, 'lineProperties', None)).plain
            or not drawproperties.fill_style(getattr(appearance, 'fillProperties', None)).plain)


def drawn_alone(appearance: Any) -> bool:
    """Whether a shape of `appearance` is drawn by itself rather than in an instanced group

    A styled one (:func:`styled`), one bringing a program of its own (an
    X3D shader, the engine's `Shader`): the instanced draw is the pass's
    program; and one with a BlendMode or DepthMode, whose state is set
    around its own draw (:mod:`~OpenGLContext.scenegraph.rendermodes`).
    """
    return (styled(appearance) or bool(getattr(appearance, 'bringsProgram', False))
            or rendermodes.has_modes(appearance))


def geometry_instance_key(shape: Any) -> Optional[tuple]:
    """Instance-batch key for a render path, or None if it has no geometry.

    None too for a geometry whose coordinates are deformed as it is drawn
    (:mod:`~OpenGLContext.scenegraph.coordinatedeform`): each is posed alone.

    Two records share a batch when they share geometry AND a compatible
    appearance. Identity (``id(...)``) captures the common cases cheaply: VRML
    ``USE``/``DEF`` and glTF shared-mesh nodes reuse one geometry object, and
    loaders share one material/texture instance across the parts that use it.

    The material factors themselves are allowed to differ per instance once the
    material-array path lands (Stage 2); until then, batching on material
    identity keeps every instance in a group visually identical, which is the
    common duplicated-geometry case.
    """
    geometry = getattr(shape, 'geometry', None)
    if geometry is None or coordinatedeform.deformer_for(geometry) is not None:
        return None
    if getattr(geometry, 'fogCoord', None):
        return None     # its fog depths are set for its own draw
    appearance = getattr(shape, 'appearance', None)
    if drawn_alone(appearance):
        return None
    material = getattr(appearance, 'material', None) if appearance is not None else None
    texture = getattr(appearance, 'texture', None) if appearance is not None else None
    return (id(geometry), id(material), id(texture))


def _material_texture_ids(material: Any) -> tuple:
    """Identity tuple of the textures a material references (empty if none).

    Two materials with the same textures (or both untextured) can share one
    instanced draw and differ only by factors -- textures cannot vary per instance
    in GL 3.3 (no bindless), so a differing texture set must split the group.
    """
    if material is None:
        return ()
    # A PhysicalMaterial's ``textures`` maps each channel to its texture node;
    # empty means untextured, which is the common instanceable case. Sorted so
    # the key is order-independent.
    textures = getattr(material, 'textures', None)
    if isinstance(textures, Mapping):
        return tuple((channel, id(tex)) for channel, tex in sorted(textures.items())
                     if tex is not None)
    # Fallback for other material types: scan common single-texture attributes,
    # skipping methods (e.g. PhysicalMaterial.texture is a lookup method, not a node)
    # and unset channels, which are None or the NULL node.
    ids: list = []
    for attr in ('baseColorTexture', 'metallicRoughnessTexture', 'normalTexture',
                 'occlusionTexture', 'emissiveTexture'):
        tex = getattr(material, attr, None)
        if tex and not callable(tex):
            ids.append((attr, id(tex)))
    return tuple(ids)


def _pass_signature(appearance: Any, geometry: Any = None) -> tuple:
    """Properties that are pass-level uniforms, not per-instance UBO factors.

    The appearance's alpha mode and cutoff, its texture coordinates and
    transforms on this geometry, the material's transmission and
    transparency (which decide the pass a shape draws in), and an octahedral
    impostor's views are uniforms of the draw, so none of them can vary
    within one instanced draw: two shapes must agree on them to batch. A
    missing appearance or material gives a constant signature, so such shapes
    still group together.
    """
    material = getattr(appearance, 'material', None) if appearance is not None else None
    alpha_mode, cutoff = appearance_alpha(appearance)
    transmission = float(getattr(material, 'transmission', 0.0) or 0.0) > 0.0
    transparency = float(getattr(material, 'transparency', 0.0) or 0.0) > 0.0
    views = int(getattr(material, 'octahedralViews', 0) or 0)
    hemi = bool(getattr(material, 'octahedralHemi', True)) if views else True
    return (alpha_mode, round(cutoff, 6), transmission, transparency, views, hemi,
            texture_mapping(appearance, geometry).key)


def geometry_texture_key(shape: Any) -> Optional[tuple]:
    """Stage 2 batch key: geometry + texture set + pass signature, IGNORING
    material identity.

    Groups shapes that share geometry, textures and pass-level properties but
    differ by material FACTORS (colour, metallic, roughness) into one instanced
    draw; each instance then indexes its own material in the group's material
    array. Returns None when there is no geometry, or a deformed one.
    """
    geometry = getattr(shape, 'geometry', None)
    if geometry is None or coordinatedeform.deformer_for(geometry) is not None:
        return None
    if getattr(geometry, 'fogCoord', None):
        return None     # its fog depths are set for its own draw
    appearance = getattr(shape, 'appearance', None)
    if drawn_alone(appearance):
        return None
    material = getattr(appearance, 'material', None) if appearance is not None else None
    texture = getattr(appearance, 'texture', None) if appearance is not None else None
    tex_key = _material_texture_ids(material)
    if not tex_key and texture is not None:
        tex_key = (('appearance_texture', id(texture)),)
    return (id(geometry), tex_key, _pass_signature(appearance, geometry))


#: The arrays of a mesh a content id is hashed from, in the order they are hashed.
_CONTENT_ARRAYS = ('positions', 'normals', 'texcoords', 'tangents', 'colors', 'indices')

#: The kinds of geometry whose ``instanceContentKey`` has raised, which are each reported once.
_REPORTED_KEYS: set[type] = set()


def _content_stamp(geometry: Any) -> tuple[Any, ...]:
    """What a content id of ``geometry`` is made from: its deformation count, and the arrays themselves

    Replacing an array, or writing a simulation's positions into it
    (``deform_version``), changes the stamp, and the next key is hashed afresh. An array
    edited in place by some other code is not seen.
    """
    return (getattr(geometry, 'deform_version', 0), *(getattr(geometry, name, None) for name in _CONTENT_ARRAYS))


def _same_stamp(held: tuple[Any, ...], now: tuple[Any, ...]) -> bool:
    return held[0] == now[0] and all(before is after for before, after in zip(held[1:], now[1:], strict=True))


def _geometry_content_id(geometry: Any) -> Any:
    """A content signature for a mesh: two nodes with identical geometry get the
    same id, so distinct-but-identical geometry can batch (a sphere field of many
    same-radius Sphere nodes, glTF repeated meshes, a primitive authored several
    times). Returns None for geometry with no content signature (falls back to
    node identity).

    A geometry can supply a cheap explicit signature via ``instanceContentKey()``
    (e.g. Sphere -> ('Sphere', radius)); otherwise a mesh with vertex arrays is
    hashed and the hash kept on the mesh with the stamp of what it was made from
    (:func:`_content_stamp`), until an array is replaced or the mesh is deformed.
    A geometry with ``unique`` true has no signature: no other node repeats it, so
    its arrays are not read to look for a copy.
    """
    explicit = getattr(geometry, 'instanceContentKey', None)
    if callable(explicit):
        try:
            key = explicit()
            if key is not None:
                return key
        except Exception as err:  # noqa: BLE001 a geometry's own method; the shape batches by node instead
            kind = type(geometry)
            if kind not in _REPORTED_KEYS:
                _REPORTED_KEYS.add(kind)
                log.warning('%s.instanceContentKey raised %s: %s', kind.__name__, type(err).__name__, err)
    if getattr(geometry, 'unique', False):
        return None
    stamp = _content_stamp(geometry)
    cached = getattr(geometry, '_instance_content_id', None)
    if cached is not None:
        held = getattr(geometry, '_instance_content_stamp', None)
        if held is None or _same_stamp(held, stamp):
            return cached
    if stamp[1] is None:
        return None
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    for name, arr in zip(_CONTENT_ARRAYS, stamp[1:], strict=True):
        if arr is not None:
            h.update(name.encode('ascii'))
            h.update(np.ascontiguousarray(arr).tobytes())
    cid = h.hexdigest()
    try:
        geometry._instance_content_id = cid
        geometry._instance_content_stamp = stamp
    except (AttributeError, TypeError):    # a geometry with __slots__ holds neither
        pass
    return cid


def geometry_content_key(shape: Any) -> Optional[tuple]:
    """Stage 3 batch key: geometry CONTENT + texture set + pass signature.

    Like :func:`geometry_texture_key` but keys geometry by content hash instead of
    node identity, so two distinct nodes with identical vertex data collapse into
    one instanced draw. Falls back to node identity for geometry without vertex
    arrays. Returns None when there is no geometry, or a deformed one.
    """
    geometry = getattr(shape, 'geometry', None)
    if geometry is None or coordinatedeform.deformer_for(geometry) is not None:
        return None
    content = _geometry_content_id(geometry)
    if content is None:
        content = id(geometry)
    appearance = getattr(shape, 'appearance', None)
    if drawn_alone(appearance):
        return None
    material = getattr(appearance, 'material', None) if appearance is not None else None
    texture = getattr(appearance, 'texture', None) if appearance is not None else None
    tex_key = _material_texture_ids(material)
    if not tex_key and texture is not None:
        tex_key = (('appearance_texture', id(texture)),)
    return (content, tex_key, _pass_signature(appearance, geometry))


def geometry_content_instance_key(shape: Any) -> Optional[tuple]:
    """Content-based key that ALSO splits on material identity.

    For passes that bind a single material per instanced group (the VRML97 lit
    path -- per-instance material factors are PBR-only), so a sphere field batches
    per (geometry-content, material): same-radius atoms sharing one Material node
    collapse into one draw, differently-coloured atoms into their own. Returns None
    when there is no geometry, or a deformed one.
    """
    geometry = getattr(shape, 'geometry', None)
    if geometry is None or coordinatedeform.deformer_for(geometry) is not None:
        return None
    content = _geometry_content_id(geometry)
    if content is None:
        content = id(geometry)
    appearance = getattr(shape, 'appearance', None)
    if drawn_alone(appearance):
        return None
    material = getattr(appearance, 'material', None) if appearance is not None else None
    texture = getattr(appearance, 'texture', None) if appearance is not None else None
    return (content, id(material), id(texture))


def build_mesh_gpu(mode: Any, node: Any, positions: Any, normals: Any = None,
                   texcoords: Any = None, indices: Any = None,
                   cache_key: str = 'instance_gpu',
                   depend_fields: tuple = (), colors: Any = None,
                   depends: Iterable[tuple[Any, Any]] = ()) -> Any:
    """Build (and cache on the context) a PBRMesh-style ``_MeshGPU`` from raw arrays.

    Lets any geometry become instanceable by handing over its expanded vertex
    arrays in the shader's attribute layout (separate VBOs at locations
    texcoord=0, normal=1, position=2); the same ``_MeshGPU`` + ``draw_instanced_mesh``
    path then serves Box, Sphere and PBRMesh alike. ``colors`` are per-vertex
    RGB or RGBA. Cached per node, and rebuilt when a ``depend_fields`` field of
    the node changes (Box.size, Sphere.radius) or a field of another node that
    ``depends`` names as a ``(node, field)`` pair (an IndexedFaceSet's
    Coordinate.point).
    """
    gpu = mode.cache.getData(node, key=cache_key)
    if gpu is not None:
        return gpu
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh, _MeshGPU

    class _ArrayMesh(object):
        __slots__ = ('positions', 'normals', 'texcoords', 'texcoords1',
                     'tangents', 'colors', 'indices')
        positions: np.ndarray
        normals: Optional[np.ndarray]
        texcoords: Optional[np.ndarray]
        texcoords1: Optional[np.ndarray]
        tangents: Optional[np.ndarray]
        colors: Optional[np.ndarray]
        indices: Optional[np.ndarray]

    m = _ArrayMesh()
    m.positions = np.ascontiguousarray(positions, dtype=np.float32)
    m.normals = None if normals is None else np.ascontiguousarray(normals, dtype=np.float32)
    m.texcoords = None if texcoords is None else np.ascontiguousarray(texcoords, dtype=np.float32)
    m.texcoords1 = None      # quadric/IFS geometry has no second UV set
    m.tangents = None
    m.colors = PBRMesh._rgba(colors)
    m.indices = None if indices is None else np.ascontiguousarray(indices, dtype=np.uint32).ravel()
    gpu = _MeshGPU(m, pending_deletes=PBRMesh._pending_delete_queue(mode))
    holder = mode.cache.holder(node, gpu, key=cache_key)
    for f in depend_fields:
        try:
            holder.depend(node, f)
        except Exception:
            pass
    for other, f in depends:
        holder.depend(other, f)
    return gpu


def pipeline_cache(mode: Any) -> Any:
    """The pipeline state cache that ``mode``, a pass or a stand-in for one, draws through.

    The context's own, :func:`OpenGLContext.render.state.cache`, found once per frame by the shader
    program and kept on it.
    """
    held = getattr(getattr(mode, 'shader_program', None), 'pipeline', None)
    return held if held is not None else render_state.cache()


def set_cull_state(mode: Any, enabled: bool, front_face: FrontFace) -> None:
    """Set face culling and winding for the next draw, if they are not already.

    The cache of what the context has belongs to the context (:mod:`OpenGLContext.render.state`),
    and a geometry node that sets a particular winding or culling reaches it through this.  An
    assembly draws hundreds of same-state shapes in a row, and a state already in force makes no call.
    """
    # A shape drawing one side of a two-sided surface at a time names the side
    # it culls in ``mode.culledFaces``.
    culled = getattr(mode, 'culledFaces', None)
    if culled is None:
        culled = CullMode.BACK
    else:
        enabled = True
    pipeline_cache(mode).set_cull(culled if enabled else CullMode.NONE, front_face)


def forget_cull_state(mode: Any) -> None:
    """Drop the cache's record of the state, after something else has set it.

    A pass that changes the state outside the cache (the shadow depth pass disables culling and
    puts the caller's state back through its own calls) leaves the record describing the context
    as it was mid-pass, and the next draw would find the record agreeing with what it sets and
    skip a call the context needed.
    """
    pipeline_cache(mode).forget()


def reset_cull_state(mode: Any) -> None:
    """Put culling and winding back to the defaults after a geometry loop.

    Called once per pass, so a mesh's clockwise winding or disabled culling never leaks into the
    next pass or frame.
    """
    pipeline_cache(mode).set_cull(CullMode.BACK, FrontFace.CCW)


def group_material_table(group: Any) -> tuple[list, list]:
    """Distinct materials of a group + a per-member index into that table.

    Returns (materials, indices): ``materials`` lists the group's distinct
    materials, each member's being what
    :func:`~OpenGLContext.passes.pbrpass.drawn_material` answers for its
    appearance and geometry, in first-seen order; ``indices[i]`` is member i's slot in that
    list. This is what the material-array UBO is packed from and what the
    per-instance material-index attribute carries.

    **Distinct in what it says, not in which object says it.** A crowd built
    from one document carries a material object per figure, all of them
    identical; treating those as different materials would fill the table with
    copies of one entry and split the batch into a draw per seventy-three
    figures. Two materials with the same packed factors *and* the same textures
    are one slot -- and the group key has already settled that a group's
    textures agree.

    The table is kept on the group while no shape state has changed
    (:func:`~OpenGLContext.passes.shapestate.generation`) and no material
    block has been packed again, which is how a group the frames before it
    made again from the same shapes finds its table made.
    """
    from OpenGLContext.passes import pbrpass
    stamp = (pbrpass.material_repacks(), shapestate.generation())
    held = group.table
    if held is not None and held[0] == stamp:
        table: tuple[list, list] = held[1]
        return table
    materials: list = []
    slot: dict = {}
    indices: list = []
    for rec in group.members:
        material = pbrpass.drawn_material(getattr(rec[5], 'appearance', None),
                                          getattr(rec[5], 'geometry', None))
        k = _material_content_key(material)
        if k not in slot:
            slot[k] = len(materials)
            materials.append(material)
        indices.append(slot[k])
    group.table = (stamp, (materials, indices))
    return materials, indices


def _material_content_key(material: Any) -> Any:
    """What a material says, as a hashable value; its identity if it cannot say."""
    if material is None:
        return None
    try:
        from OpenGLContext.passes.pbrpass import pack_material_block
        return pack_material_block(material).tobytes()
    except Exception:       # pragma: no cover - a material the packer cannot read
        return id(material)


def morton_order(positions: Any) -> list:
    """Indices that sort ``positions`` (Nx3) by 3D Morton (Z-order) code.

    Morton codes interleave the bits of the quantized x/y/z coordinates, so points
    that are close in space get codes that are close in value: sorting by the code
    lays spatially-near instances next to each other, which is what lets
    :func:`build_clusters` cut the field into compact, contiguous clusters. The
    quantization is to a 10-bit grid (1024^3) over the field's bounding box --
    plenty for grouping; it does not affect rendered positions.
    """
    pts = np.asarray(positions, dtype='f')
    n = len(pts)
    if n <= 1:
        return list(range(n))
    lo = pts.min(axis=0)
    span = pts.max(axis=0) - lo
    span[span == 0] = 1.0
    q = np.clip(((pts - lo) / span * 1023.0).astype(np.uint64), 0, 1023)

    def _spread(v: np.ndarray) -> np.ndarray:
        # Spread 10 low bits of v so there are two zero bits between each.
        v = v & 0x3FF
        v = (v | (v << 16)) & 0x030000FF
        v = (v | (v << 8)) & 0x0300F00F
        v = (v | (v << 4)) & 0x030C30C3
        v = (v | (v << 2)) & 0x09249249
        return cast('np.ndarray', v)

    codes = _spread(q[:, 0]) | (_spread(q[:, 1]) << 1) | (_spread(q[:, 2]) << 2)
    return list(np.argsort(codes, kind='stable'))


class Cluster:
    """A contiguous run of spatially-near instances with a combined world AABB.

    ``indices`` are positions into the caller's instance list; ``aabb_min`` /
    ``aabb_max`` bound those instances' world translations, so one frustum test on
    the AABB can accept or reject the whole run.
    """

    __slots__ = ('indices', 'aabb_min', 'aabb_max')

    def __init__(self, indices: list, aabb_min: np.ndarray,
                 aabb_max: np.ndarray) -> None:
        self.indices = indices
        self.aabb_min = aabb_min
        self.aabb_max = aabb_max


def build_clusters(positions: Any, cluster_size: int = 64) -> list[Cluster]:
    """Partition instance ``positions`` (Nx3) into Morton-ordered clusters.

    Each cluster holds up to ``cluster_size`` spatially-adjacent instances and its
    world-space AABB. Returns a list of :class:`Cluster`. Clustering is the
    build-time half of cluster culling; the per-frame half tests each cluster's
    AABB against the frustum (see :func:`cluster_cull`).
    """
    pts = np.asarray(positions, dtype='f')
    order = morton_order(pts)
    clusters: list[Cluster] = []
    for start in range(0, len(order), cluster_size):
        idx = order[start:start + cluster_size]
        block = pts[idx]
        clusters.append(Cluster(list(idx), block.min(axis=0), block.max(axis=0)))
    return clusters


def cluster_cull(records: list, positions: Any, cluster_visible: Callable,
                 instance_visible: Callable, cluster_size: int = 64) -> list:
    """Return the visible subset of ``records`` using cluster pre-culling.

    ``positions`` are the records' world translations (Nx3). Instances are grouped
    into spatial clusters; for each cluster, ``cluster_visible(aabb_min, aabb_max)``
    is tested once. A cluster that is wholly outside the frustum culls all its
    members with no per-instance work -- the win for scenes where whole regions are
    off-screen. For a cluster that might be visible, each member falls back to the
    exact ``instance_visible(record)`` test, so the result is identical to testing
    every instance directly, just cheaper. Order of the surviving records is
    preserved.
    """
    clusters = build_clusters(positions, cluster_size=cluster_size)
    keep = [False] * len(records)
    for c in clusters:
        if not cluster_visible(c.aabb_min, c.aabb_max):
            continue
        for i in c.indices:
            if instance_visible(records[i]):
                keep[i] = True
    return [rec for i, rec in enumerate(records) if keep[i]]


class GroupingBackoff:
    """When to look for shapes to batch: every frame, until the looking keeps finding none

    Finding the shapes that share a geometry costs a key per shape per frame,
    and a scene of unique shapes (a streamed world's merged tiles) never gains
    from it. After ``idle`` frames in a row that found no group it looks one
    frame in ``interval``, and the first look that finds a group puts it back
    to every frame. A group that appears in such a scene is drawn instanced
    within ``interval`` frames; until then its shapes draw singly.
    """

    __slots__ = ('idle', 'interval', '_quiet', '_skipped')

    def __init__(self, idle: int = 30, interval: int = 16) -> None:
        self.idle = idle
        self.interval = interval
        self._quiet = 0
        self._skipped = 0

    def due(self) -> bool:
        """Whether this frame looks for groups"""
        if self._quiet < self.idle:
            return True
        self._skipped += 1
        if self._skipped < self.interval:
            return False
        self._skipped = 0
        return True

    def found(self, grouped: bool) -> None:
        """Record whether a look found a group"""
        if grouped:
            self._quiet = 0
            self._skipped = 0
        elif self._quiet < self.idle:
            self._quiet += 1


class InstanceGroup:
    """A set of render records that draw together as one instanced call.

    Attributes:

    - ``key`` - the shared instance key (see ``geometry_instance_key``).
    - ``geometry`` - the shared geometry node (drawn once, instanced N times).
    - ``appearance`` - a representative appearance (material/texture) for the
      group.
    - ``members`` - the render records, in scene order. One instance each,
      except for a record standing for a whole placement set (see
      :func:`record_placements`), which is as many as it holds.

    ``len(group)`` is the number of *instances* -- what the draw costs and what
    the batch threshold is about -- which is not the number of members when a
    placement set is among them.
    """

    __slots__ = ('key', 'geometry', 'appearance', 'members', 'needs', 'packed', 'rows', 'run', 'sets', 'stack', 'table', 'master', 'world')

    def __init__(self, key: Any, geometry: Any, appearance: Any,
                 members: list) -> None:
        self.key = key
        self.geometry = geometry
        self.appearance = appearance
        self.members = members
        #: The members' modelviews as one ``(N,4,4)`` array, where the pass that made the group held them stacked; else None.
        self.stack: Optional[np.ndarray] = None
        #: What :func:`group_material_table` answered and what it was worked out against.
        self.table: Optional[tuple[Any, tuple[list, list]]] = None
        #: The material blocks of ``table``'s materials packed into one array, with the stamp of the table.
        self.packed: Optional[tuple[Any, Any]] = None
        #: The optional parts of the lit program its members need, and the
        #: :func:`~OpenGLContext.passes.shapestate.generation` they were worked out at.
        self.needs: Optional[tuple[int, frozenset[str]]] = None
        #: The :func:`~OpenGLContext.passes.shapestate.generation` the rest was worked out at, what of the group decides which
        #: neighbours it is drawn with in one call (:mod:`~OpenGLContext.passes.instanceruns`), and the mesh's place in its pool.
        self.run: Optional[tuple[int, Optional[Hashable], Any]] = None
        #: The world matrices of the members stacked, which a shadow pass places them from in each cascade.
        self.world: Optional[np.ndarray] = None
        #: For a group cut from another's (:meth:`subset`), that group and the rows of its members this one holds.
        self.master: Optional[InstanceGroup] = None
        self.rows: Optional[np.ndarray] = None
        #: Whether a member stands for a set of placements; None until :func:`group_has_sets` is asked.
        self.sets: Optional[bool] = None

    def subset(self, rows: Sequence[int]) -> 'InstanceGroup':
        """The group of the members at ``rows``, which draws what those members would as a group of their own."""
        cut = InstanceGroup(self.key, self.geometry, self.appearance, [self.members[row] for row in rows])
        cut.master, cut.rows = self, np.asarray(rows, dtype=np.intp)
        return cut

    def __len__(self) -> int:
        return sum(instance_counts(self.members))

    def __repr__(self) -> str:
        return 'InstanceGroup(%d instances of %r)' % (len(self), self.geometry)


def record_placements(record: tuple, visible: Optional[dict] = None) -> Optional[Any]:
    """The ``(N,4,4)`` local matrices a record draws at, or ``None`` for one.

    A record whose shape is an
    :class:`~OpenGLContext.scenegraph.instancedshape.InstancedShape` stands for
    every placement that shape holds; every other record stands for itself.

    ``visible`` is a caller's per-record answer to "which of them can be seen
    from *here*": keyed by ``id`` of the record's path, which is a list, each
    entry the path and its visible placements -- see
    :meth:`~OpenGLContext.scenegraph.instancedshape.InstancedShape.visiblePlacements`.
    It belongs to the caller and not to the shape because a shadow pass culls
    against a light while the colour pass culls against the camera; a pass that
    offers none gets the whole set, which is what the depth pass wants.
    """
    if visible is not None:
        found = visible.get(id(record[4]))
        if found is not None and found[0] is record[4]:
            return found[1]
    placements = getattr(record[5], 'instancePlacements', None)
    return placements() if placements is not None else None


def record_rows(record: tuple, visible: Optional[dict] = None) -> Optional[np.ndarray]:
    """Which rows of the record's own placements ``visible`` keeps, or ``None`` for all of them.

    The rows are what tie a placement kept in this frame to the same placement in the frame before.
    """
    if visible is not None:
        found = visible.get(id(record[4]))
        if found is not None and found[0] is record[4] and len(found) > 2:
            rows: np.ndarray = found[2]
            return rows
    return None


_STANDS_FOR_SETS: dict[type, bool] = {}


def stand_for_sets(records: Sequence[tuple]) -> bool:
    """Whether any of ``records`` is of a kind that stands for a set of placements

    :func:`record_placements` answers none for a record whose node has no
    ``instancePlacements``, whatever a caller's ``visible`` table says, so a
    run of ordinary shapes is told by the node classes it holds.
    """
    for kind in {type(record[5]) for record in records}:
        found = _STANDS_FOR_SETS.get(kind)
        if found is None:
            found = _STANDS_FOR_SETS[kind] = hasattr(kind, 'instancePlacements')
        if found:
            return True
    return False


def instance_counts(records: list[tuple],
                    visible: Optional[dict] = None) -> list[int]:
    """How many instances each record draws, in order."""
    if not stand_for_sets(records):
        return [1] * len(records)
    return [1 if (p := record_placements(r, visible)) is None else len(p)
            for r in records]


def per_instance(values: list[Any], counts: list[int]) -> list[Any]:
    """One entry per instance from one entry per record.

    A record that stands for many placements gives its pick id and its material
    to all of them: they are one node, so they are one object to pick and one
    material to shade with.
    """
    if len(counts) == counts.count(1):
        return list(values)
    out: list[Any] = []
    for value, count in zip(values, counts, strict=True):
        out.extend([value] * count)
    return out


def instance_matrices(records: list[tuple], index: int = 1,
                      after: Any = None,
                      visible: Optional[dict] = None,
                      stack: Optional[np.ndarray] = None,
                      placed: Optional[np.ndarray] = None,
                      within: Optional[Sequence[Optional[np.ndarray]]] = None) -> np.ndarray:
    """Every instance's matrix for a set of records, as an ``(N,4,4)`` f32 array.

    ``index`` picks which of the record's own matrices to place within -- 1 for
    the modelview the colour pass draws with, 2 for the world transform the
    depth pass starts from. ``after`` multiplies on the right of the result,
    which is how the depth pass reaches light space. A record carrying
    placements contributes one matrix per placement, each placed inside its
    record's own; every other record contributes its own. ``stack`` is the records'
    matrices of ``index`` 1 as one array, where the caller holds them, and is read in
    place of stacking the records'. ``placed`` is one matrix per record to place the
    instances within in place of the records' own, which is how the modelviews of the
    frame before are put through the placements of the frame being drawn. ``within``
    is, for each record, the whole set of placements it had in the frame before, or
    ``None``; those placements, the rows ``visible`` keeps of them, are placed in
    place of the record's current ones, so a placement that moved within its node is
    placed where it was. A set whose size is not the current one is not used.
    """
    if not records:
        out = np.zeros((0, 4, 4), dtype='f')
    elif not stand_for_sets(records):
        if placed is not None:
            out = np.asarray(placed, dtype='f')
        else:
            out = stack if stack is not None and index == 1 and len(stack) == len(records) else np.array(
                [record[index] for record in records], dtype='f')
    else:
        rows: list[np.ndarray] = []
        for number, record in enumerate(records):
            matrix = np.asarray(record[index] if placed is None else placed[number], dtype='f')
            placements = record_placements(record, visible)
            if placements is not None and within is not None and within[number] is not None:
                placements = _placements_before(record, placements, within[number], visible)
            rows.append(matrix[None, :, :] if placements is None
                        else np.matmul(placements, matrix))
        out = np.concatenate(rows, axis=0)
    if after is not None:
        out = np.matmul(out, np.asarray(after, dtype='f'))
    return out


def _placements_before(record: tuple, placements: np.ndarray, before: Any,
                       visible: Optional[dict]) -> np.ndarray:
    """The placements of a frame ago that ``placements``, the ones kept now, were in that frame."""
    rows = record_rows(record, visible)
    if rows is not None:
        if len(before) <= int(rows.max(initial=-1)):
            return placements
        found: np.ndarray = before[rows]
        return found
    return np.asarray(before) if len(before) == len(placements) else placements


def group_has_sets(group: InstanceGroup) -> bool:
    """Whether any member of ``group`` stands for a set of placements, which is told once for the group."""
    found = group.sets
    if found is None:
        found = group.sets = stand_for_sets(group.members)
    return found


def group_world(group: InstanceGroup) -> np.ndarray:
    """The world matrices of a group's instances as an ``(N,4,4)`` array, made once for the group.

    A group cut from another's takes its rows of the other's, which lasts while the casters stand still.
    """
    world = group.world
    if world is None:
        master = group.master
        if master is not None and group.rows is not None and not group_has_sets(master):
            world = group_world(master)[group.rows]
        else:
            world = instance_matrices(group.members, index=2)
        group.world = world
    return world


def instance_joint_bases(mode: Any, group: Any) -> Optional[dict[Any, int]]:
    """Where each member of a skinned group reads its joints, by geometry.

    None where the group is not skinned, or where a figure has no palette range
    to read -- and the caller then draws the batch unskinned, which is the rest
    pose, rather than pointing every instance at one figure's joints.

    Also what puts each figure's matrices into the palette: a per-shape draw
    does that on its way past and a batch has no per-shape draw to do it on.
    The whole batch is written in one call, and a figure whose matrices are
    already there contributes nothing to it.

    Both the colour pass and the shadow depth pass draw a batch, so both come
    through here; a pass that keeps the frame's claims (``jointClaims``) claims each
    figure once for them all, and another claims for the group.
    """
    if getattr(group.geometry, 'skin_joints', None) is None:
        return None
    claims = getattr(mode, 'jointClaims', None)
    if claims is not None:
        return claims().bases_of(mode, group)  # type: ignore[no-any-return] # the pass's claims are untyped here
    from OpenGLContext.scenegraph.skinning import palette_for
    bases: dict[Any, int] = {}
    pending: list = []
    for record in group.members:
        geometry = record[5].geometry
        claimed = geometry.skin_claim(mode)
        if claimed is None:
            return None
        base, matrices = claimed
        bases[geometry] = base
        if matrices is not None:
            pending.append((base, matrices))
    if pending:
        palette = palette_for(mode)
        if palette is not None:
            palette.write_runs(pending)
    return bases


def member_joint_bases(bases: dict[Any, int], records: list[tuple],
                       counts: list[int]) -> list[int]:
    """The joint base of every instance ``records`` draws, in draw order.

    ``counts`` is what :func:`instance_counts` said of the same records, so a
    record standing for a placement set hands its figure's joints to each of
    its placements.
    """
    return per_instance([bases[r[5].geometry] for r in records], counts)


def _winding_sign(mv: Any) -> int:
    """Sign of a modelview's upper-3x3 determinant (-1 flips triangle winding).

    A direct 3x3 solve (not LAPACK), tolerant of a numpy array or a nested list.
    """
    a = mv.tolist() if hasattr(mv, 'tolist') else mv
    try:
        d = (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
             - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
             + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    except (TypeError, IndexError):
        return 1
    return -1 if d < 0 else 1


def winding_signs(modelviews: Any) -> list[int]:
    """:func:`_winding_sign` of each of ``modelviews``, worked out together.

    One determinant expression over the stacked upper 3x3s. ``modelviews`` is a list of
    matrices or an ``(N,4,4)`` array, which is read without stacking. A list that does
    not stack into 4x4s is answered one matrix at a time.
    """
    if not len(modelviews):
        return []
    try:
        a = np.asarray(modelviews, dtype='d')
    except (TypeError, ValueError):
        a = None
    if a is None or a.ndim != 3 or a.shape[1] < 3 or a.shape[2] < 3:
        return [_winding_sign(mv) for mv in modelviews]
    d = (a[:, 0, 0] * (a[:, 1, 1] * a[:, 2, 2] - a[:, 1, 2] * a[:, 2, 1])
         - a[:, 0, 1] * (a[:, 1, 0] * a[:, 2, 2] - a[:, 1, 2] * a[:, 2, 0])
         + a[:, 0, 2] * (a[:, 1, 0] * a[:, 2, 1] - a[:, 1, 1] * a[:, 2, 0]))
    signs: list[int] = np.where(d < 0, -1, 1).tolist()
    return signs


def _state_or_none(shape: Any) -> Any:
    """The state of a shape, and None for a neutral node, which has none to change"""
    return shapestate.state_of(shape) if shapestate.has_state(shape) else None


class GroupMemo:
    """A grouping of render records, kept for the frames that follow while nothing it was made from changes

    A scene that is not being edited draws the same shapes in the same order
    from frame to frame, with new matrices. The records of a frame are new
    tuples, so what is kept is the layout: which positions of the list each
    group takes, and the group objects themselves, which carry what is worked
    out about a group once (:func:`group_material_table`). A grouping made again
    is one whose shapes, the batching state they were classified under
    (:func:`~OpenGLContext.passes.shapestate.generation`), the instance
    minimum, the winding of each record and the scope each record has
    (``apart``) are all as they were.
    """

    __slots__ = ('answered', 'apart', 'arrangement', 'generation', 'groups', 'minimum', 'shapes', 'signs', 'singles', 'states')

    def __init__(self) -> None:
        self.shapes: Optional[list[Any]] = None
        #: The state of each shape (:func:`~OpenGLContext.passes.shapestate.state_of`) the grouping was made from.
        self.states: list[Any] = []
        self.generation = -1
        self.minimum = 0
        self.signs: Optional[list[int]] = None
        self.apart: Any = None
        self.groups: list[tuple[InstanceGroup, list[int]]] = []
        self.singles: list[int] = []
        #: Whether the held grouping is the one the last :meth:`matches` or :func:`build_instance_groups` answered.
        self.answered = False
        #: The order the held groups and singles are drawn in, with what it was made under (:meth:`arrange`).
        self.arrangement: Optional[tuple[Hashable, Any, list[int], list[int]]] = None

    def matches(self, shapes: Sequence[Any], minimum: int, signs: list[int], apart: Any) -> bool:
        """Whether a grouping of ``shapes`` made now is the one held"""
        self.answered = False
        held = self.shapes
        if not (held is not None and self.minimum == minimum and len(held) == len(shapes)
                and all(map(operator.is_, held, shapes)) and self.signs == signs and self.apart == apart):
            return False
        generation = shapestate.generation()
        if generation != self.generation:
            # Some state moved; it matters here only if it is the state of one of these shapes.
            if not all(map(operator.is_, self.states, map(_state_or_none, shapes))):
                return False
            self.generation = generation
        self.answered = True
        return True

    def arranged(self, key: Hashable) -> Optional[tuple[Any, list[int], list[int]]]:
        """The ``(seen, group order, single order)`` made under ``key`` for the grouping just answered, or None

        The orders are positions in the groups and singles :meth:`groups_of` answered; ``seen`` is
        what the order was made under besides ``key``, for the caller to restore.
        """
        held = self.arrangement
        if not self.answered or held is None or held[0] != key:
            return None
        return held[1], held[2], held[3]

    def arrange(self, key: Hashable, seen: Any, groups: Sequence[int], singles: Sequence[int]) -> None:
        """Keep the order the groups and singles were drawn in, for the frames that answer this grouping again"""
        if self.answered:
            self.arrangement = (key, seen, list(groups), list(singles))

    def groups_of(self, records: list[tuple], stack: Optional[np.ndarray] = None
                  ) -> tuple[list[InstanceGroup], list[tuple]]:
        """The held groups and singles, over ``records``, the held shapes' records of this frame

        ``stack`` is the records' modelviews as one array; each group takes the rows of its members.
        """
        made = []
        for group, indices in self.groups:
            group.members = [records[i] for i in indices]
            group.stack = None if stack is None else stack[indices]
            group.world = None
            made.append(group)
        return made, [records[i] for i in self.singles]


def build_instance_groups(
    records: list[tuple],
    min_instances: int = 2,
    key: Callable = geometry_instance_key,
    instanceable: Optional[Callable] = None,
    apart: Optional[Callable[[tuple], Any]] = None,
    classify: Optional[Classifier] = None,
    memo: Optional[GroupMemo] = None,
    prepared: Optional[tuple[list[Any], list[int], Optional[np.ndarray]]] = None,
) -> tuple[list[InstanceGroup], list[tuple]]:
    """Partition render records into instanced groups and leftover singles.

    Args:
        records: (sortKey, mvmatrix, tmatrix, bvolume, path, node) tuples -- the opaque
            render set. Order is preserved: groups appear in first-seen order and
            each group's members keep scene order.
        min_instances: a batch needs at least this many members to be worth an
            instanced draw (instancing has fixed per-batch setup cost); smaller
            batches fall through to singles.
        key: the record's node -> hashable key (or None to never batch that
            record).
        instanceable: predicate(node) -> bool; records whose geometry cannot be
            drawn instanced are always singles. Defaults to "everything with a
            key is instanceable".
        apart: record -> hashable, or None; records it answers differently for
            are never in one group (the lights a record is outside the scope
            of, which one draw cannot vary).
        classify: node -> (key, instanceable) in one call, in place of ``key`` and
            ``instanceable`` (a pass's :meth:`~OpenGLContext.passes._flat.FlatPass.classifier`).
        memo: where the grouping is kept; a later call over the same shapes
            and the same shape states answers it without grouping again.
        prepared: the records' nodes, their windings and their modelviews stacked, where
            the caller holds them for these records.

    Returns:
        (groups, singles). Every input record appears exactly once across the two.
    """
    shapes, signs, stack = prepared if prepared is not None else (
        [record[5] for record in records], winding_signs([record[1] for record in records]), None)
    keyed = None if apart is None else [apart(record) for record in records]
    if memo is not None and memo.matches(shapes, min_instances, signs, keyed):
        return memo.groups_of(records, stack)

    buckets: "dict[Any, list[int]]" = {}
    singles: list[int] = []
    # A batched scene is many records over few distinct shapes -- a baked forest
    # is one Shape placed a few dozen times per tile -- and the key and the
    # instanceable test read nothing but the shape. Ask each of them once. The
    # memo lasts only this call, so nothing here has to reason about when a
    # material changed.
    asked: "dict[int, tuple[Any, bool]]" = {}
    # A batch is drawn with ONE front-face winding, so instances of opposite
    # modelview determinant (mirror / negative scale) cannot share a group --
    # the negatively-scaled ones would mis-cull and light inside-out
    # (NegativeScaleTest). Fold the winding sign into the bucket key so each
    # group is uniform, and _drawInstanceGroup's per-group _apply_draw_state
    # (from members[0]) then sets the correct winding for all of it.
    for index, shape in enumerate(shapes):
        answer = asked.get(id(shape))
        if answer is None:
            if classify is not None:
                answer = classify(shape)
            else:
                k = key(shape)
                answer = (k, k is not None
                          and (instanceable is None or bool(instanceable(shape))))
            asked[id(shape)] = answer
        k, batchable = answer
        if not batchable:
            singles.append(index)
            continue
        k = (k, signs[index]) if keyed is None else (k, signs[index], keyed[index])
        found = buckets.get(k)
        if found is None:
            buckets[k] = found = []
        found.append(index)

    made: list[tuple[InstanceGroup, list[int]]] = []
    for k, indices in buckets.items():
        members = [records[i] for i in indices]
        # The threshold is about the draws, not the nodes: one node holding a
        # placement set is already a batch worth making.
        shape = shapes[indices[0]]
        # A line set says for itself when the instanced line program cannot
        # draw it.  It is asked here so that its draws keep the place in the
        # frame a batch too small to make one has.
        singly = getattr(shape.geometry, 'drawnSingly', None)
        if (sum(instance_counts(members)) < min_instances
                or (singly is not None and singly(getattr(shape, 'appearance', None)))):
            singles.extend(indices)
            continue
        made.append((InstanceGroup(
            key=k,
            geometry=shape.geometry,
            appearance=getattr(shape, 'appearance', None),
            members=members,
        ), indices))
    if memo is not None and all(shapestate.has_state(shape) or shapestate.neutral(shape) for shape in shapes):
        memo.shapes, memo.minimum, memo.signs, memo.apart = shapes, min_instances, signs, keyed
        memo.states = [_state_or_none(shape) for shape in shapes]
        memo.groups, memo.singles = made, singles
        memo.generation = shapestate.generation()
        memo.arrangement, memo.answered = None, True
    for group, indices in made:
        group.stack = None if stack is None else stack[indices]
    return [group for group, _indices in made], [records[i] for i in singles]


# --------------------------------------------------------------------------- #
# GL capability detection: pick the conditional draw path the driver supports.  #
# --------------------------------------------------------------------------- #

class GLCapabilities(object):
    """What the current GL context can do for instancing.

    Baseline instancing (``glDrawElementsInstanced`` + ``glVertexAttribDivisor``)
    is core since GL 3.1, so it is assumed present. The remaining flags gate
    optional faster paths:

    - ``ssbo`` - GL 4.3 shader-storage buffers: an unbounded per-instance
      material array (no UBO 16 KB cap).
    - ``multi_draw_indirect`` - GL 4.3: draw many groups in one call.
    - ``bindless_texture`` - ARB_bindless_texture: per-instance *textures*, so
      instances can differ by texture set, not only by material factors, which
      is per-instance appearance without a program switch.
    """

    __slots__ = ('version', 'max_uniform_block_size', 'ssbo',
                 'multi_draw_indirect', 'bindless_texture', 'extensions')

    def __init__(self, version: tuple = (3, 3),
                 max_uniform_block_size: int = 16384,
                 ssbo: bool = False, multi_draw_indirect: bool = False,
                 bindless_texture: bool = False,
                 extensions: Any = ()) -> None:
        self.version = version
        self.max_uniform_block_size = max_uniform_block_size
        self.ssbo = ssbo
        self.multi_draw_indirect = multi_draw_indirect
        self.bindless_texture = bindless_texture
        self.extensions = frozenset(extensions)

    def max_materials(self) -> int:
        """Per-instance material array capacity via a UBO (UBO-path chunk size)."""
        return max_materials_per_ubo(self.max_uniform_block_size)

    def __repr__(self) -> str:
        return ('GLCapabilities(version=%r ubo=%d ssbo=%r mdi=%r bindless=%r)'
                % (self.version, self.max_uniform_block_size, self.ssbo,
                   self.multi_draw_indirect, self.bindless_texture))


_CAPS_CACHE: Optional[GLCapabilities] = None


def detect_capabilities(force: bool = False) -> GLCapabilities:
    """Query the current GL context once and cache the result.

    Requires a current context. Any failure degrades to the safe 3.3 baseline
    rather than raising, so a quirky driver never breaks rendering.
    """
    global _CAPS_CACHE
    if _CAPS_CACHE is not None and not force:
        return _CAPS_CACHE
    device = RenderCapabilities.detect(force=force)
    caps = GLCapabilities(
        version=device.version,
        max_uniform_block_size=int(device.limit('max_uniform_block_size', 16384) or 16384),
        ssbo=device.has('storage_buffers'),
        multi_draw_indirect=device.has('multi_draw_indirect'),
        bindless_texture=device.has_extension('GL_ARB_bindless_texture'),
        extensions=device.extensions,
    )
    _CAPS_CACHE = caps
    return caps


# --------------------------------------------------------------------------- #
# GL instanced draw for a PBRMesh's cached VAO + a per-instance data buffer.    #
# --------------------------------------------------------------------------- #

_INSTANCE_DTYPE: Optional[np.dtype] = None


def _instance_dtype() -> np.dtype:
    """One instance: mat4 modelview (16 f32), object id, material index, joint base.

    The joint base is where this instance's joint matrices begin in the
    context's palette, which is what lets a whole crowd of skinned figures --
    each in a pose of its own -- be drawn by one call.
    """
    global _INSTANCE_DTYPE
    if _INSTANCE_DTYPE is None:
        _INSTANCE_DTYPE = np.dtype([('mv', '<f4', 16), ('oid', '<u4'),
                                    ('mat', '<u4'), ('joint', '<u4')])
    return _INSTANCE_DTYPE


def pack_instance_buffer(modelviews: Any, object_ids: Any,
                         material_indices: Any = None,
                         joint_bases: Any = None) -> np.ndarray:
    """Pack per-instance modelviews + object ids + material indices.

    The modelview is stored row-major (as OpenGLContext keeps it); read straight
    into the vertex shader's four mat4 columns it reproduces the GL matrix the
    uniform path uploads with GL_FALSE (see pbr.vert). ``material_indices`` default
    to 0 (single-material group). Returns a numpy structured array whose
    ``.itemsize`` is the vertex-attribute stride.
    """
    n = len(modelviews)
    arr = np.empty(n, dtype=_instance_dtype())
    # One reshape of the whole (N,4,4) / list-of-(4,4) batch into (N,16) rather
    # than a per-instance ravel loop (the depth pass packs a fresh buffer per
    # cascade, so this ran on every group every frame).
    if n:
        arr['mv'][:] = np.asarray(modelviews, dtype='<f4').reshape(n, 16)
    arr['oid'][:] = np.asarray(object_ids, dtype='<u4')
    if material_indices is None:
        arr['mat'][:] = 0
    else:
        arr['mat'][:] = np.asarray(material_indices, dtype='<u4')
    if joint_bases is None:
        arr['joint'][:] = 0
    else:
        arr['joint'][:] = np.asarray(joint_bases, dtype='<u4')
    return arr


#: The per-instance inputs of an instanced draw, in the order :func:`_instance_dtype` packs them: the
#: modelview as four columns, then the object id, the material index and the joint base.
INSTANCE_LAYOUT = VertexLayout(76, tuple(
    VertexAttribute(VertexFormat.FLOAT32X4, column * 16, INSTANCE_ATTR_LOC + column) for column in range(4)
) + (
    VertexAttribute(VertexFormat.UINT32, 64, INSTANCE_OBJECT_ID_LOC),
    VertexAttribute(VertexFormat.UINT32, 68, INSTANCE_MATERIAL_LOC),
    VertexAttribute(VertexFormat.UINT32, 72, INSTANCE_JOINT_BASE_LOC),
), VertexStep.INSTANCE)


def _build_instance_mesh(gpu: Any, arr: np.ndarray) -> Any:
    """Build the persistent instanced-draw mesh and instance buffer for ``gpu`` once.

    The mesh's vertex array records the mesh's static attribute buffers (position, normal, texcoord,
    tangent, colour), its element buffer, and the per-instance attributes (:data:`INSTANCE_LAYOUT`)
    reading a persistent buffer seeded with ``arr``. Kept on the gpu object so every later frame is
    just: bind, re-upload the instance buffer, draw, with no vertex array or buffer made or deleted.
    ``gpu._instance_vao`` is the vertex array's name, which the mesh's release and finaliser delete;
    the mesh is ``gpu._instance_mesh``.
    """
    assert INSTANCE_LAYOUT.stride == arr.dtype.itemsize
    instances = resources.create_buffer(BufferUsage.VERTEX, data=arr, hint=BufferHint.DYNAMIC)
    static = [(buffer, VertexLayout(FLOAT_ROWS[size].size, (VertexAttribute(FLOAT_ROWS[size], 0, loc),)))
              for buffer, loc, size in gpu.attr_layout]
    mesh = draws.create_mesh(
        PrimitiveTopology.from_mode(int(getattr(gpu, 'draw_mode', 4))), static + [(instances, INSTANCE_LAYOUT)],
        gpu.count, gpu.idx_vbo if gpu.indexed else None)
    gpu._instance_vao = mesh.id
    gpu._instance_mesh = mesh
    gpu._instance_vbo = instances
    # The divisor the attributes above were given, recorded with the vertex array it is state
    # of: a vertex array rebuilt after a release starts from this, whatever the one before it
    # was last set to.
    gpu._instance_divisor = 1
    return mesh


def carries_colours(gpu: Any) -> bool:
    """Whether an instanced mesh (``instanceGPU``'s answer) has per-vertex colours"""
    location = vertexsemantics.location('COLOR_0')
    return gpu is not None and any(
        loc == location for _buffer, loc, _size in gpu.attr_layout)


def draw_instanced_mesh(gpu: Any, modelviews: Any, object_ids: Any,
                        material_indices: Any = None,
                        joint_bases: Any = None, copies: int = 0) -> int:
    """Draw ``gpu`` (a PBRMesh ``_MeshGPU``) once per instance in one call.

    Uses a mesh and per-instance buffer cached on ``gpu`` (built once by
    :func:`_build_instance_mesh`, reused every frame): the per-instance data is
    re-uploaded into the persistent buffer and the draw is issued, with no vertex array or
    buffer churn. The instance modelviews are eye-space (view*model), so they change whenever
    the camera moves; the buffer is filled only when what is packed differs from
    what it holds, which in a still frame it does not. Returns the count drawn.

    ``copies`` draws every instance that many times over, for a shared draw of
    the ``vertex`` multi-view strategy: the per-instance attributes advance
    once per ``copies`` instances, so each instance's data serves all of its
    copies, and the vertex stage routes copy ``i`` to a view.
    """
    n = len(modelviews)
    if n == 0:
        return 0
    arr = pack_instance_buffer(modelviews, object_ids, material_indices,
                               joint_bases=joint_bases)
    mesh = getattr(gpu, '_instance_mesh', None) if getattr(gpu, '_instance_vao', None) else None
    if mesh is None:
        mesh = _build_instance_mesh(gpu, arr)
    else:
        held = getattr(gpu, '_instance_uploaded', None)
        if held is None or held.shape != arr.shape or not np.array_equal(held, arr):
            gpu._instance_vbo.replace(arr)   # new storage in the persistent buffer the mesh reads
    gpu._instance_uploaded = arr
    divisor = max(int(copies), 1)
    if getattr(gpu, '_instance_divisor', 1) != divisor:
        # The divisor is state of the vertex array, so it is set only when it changes.
        mesh.set_instance_divisor(divisor)
        gpu._instance_divisor = divisor
    mesh.draw(n * divisor)
    return n
