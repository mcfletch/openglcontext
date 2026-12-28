"""Instanced vegetation on a render device: tree meshes (``InstancedMeshLOD``), grass clumps (``InstancedClumps``) and
cards (``InstancedBillboards``).

Each node holds its instances as rows of six floats (x, y, z, yaw, scale, shade).  The set is uploaded once, when it is
staged, as a storage buffer, and every draw of it first runs a compute pass (``shaders/slang/vegetation_cull.slang``)
that keeps the instances whose box reaches into the view and the disc, packing them into a buffer of their own and
counting them in an indirect draw command, which the render pass draws from.  A node is drawn more than once a frame
(each part of the frame, each shadow map), and every draw has a visible buffer and a command of its own, so one draw's
rows are not another's.  A node whose ``cull`` is False draws the whole set from the staged buffer without the pass.

``shaders/slang/vegetation.slang`` is ``veg_mesh``, ``veg_clump`` and ``veg_billboard`` of the GL layers, with the
dithered cross-fades between levels of detail counted from the lower left of the target as ``gl_FragCoord`` is.  Only
the near meshes cast shadows, as they do on GL: the same vertices placed by the light and the cutout of the atlas.  The
meshes and the clumps write the G-buffer the screen-space passes read (the ``*_fragment_gbuffer`` entries); the cards do
not.

See ``docs/vegetation.rst#vegetation-rays``.
"""
from __future__ import annotations

import struct
from types import SimpleNamespace
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import gbuffertargets, nodedrawers, framescene
from OpenGLContext.passes.device import rayrecords
from OpenGLContext.passes.device.nodedrawers import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, RayProxies, UniformRing
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, ComputePassEncoder,
    ComputePipelineDescription, CullMode, DepthState, Device, FrontFace, Pipeline, RenderPassEncoder, SamplerBinding,
    ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage, VertexAttribute, VertexFormat,
    VertexLayout, VertexStep,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph.cutout import bleed_colour
from OpenGLContext.scenegraph.instancedgl import INSTANCE_FLOATS, rgba_image
from OpenGLContext.scenegraph.vegetation.base import LOD_FAR, LOD_NEAR

__all__ = ['BillboardDrawer', 'ClumpDrawer', 'MeshDrawer']

#: The bytes of ``Veg`` in ``vegetation.slang``: two matrices, eight vectors and the display.
VEG_BYTES = 2 * 64 + 8 * 16 + nodedrawers.DISPLAY_BYTES
#: The bytes of ``Cull`` in ``vegetation_cull.slang``: eight planes and four vectors.
CULL_BYTES = 8 * 16 + 3 * 16
MAX_PLANES = 8
#: The bytes of an indirect draw command: five 32-bit words.
COMMAND_BYTES = 20
#: How much larger than the set a visible buffer is made, so that a set that grows by a scatter does not make a new
#: buffer each time.
HEADROOM = 1.5
GROUP = 64
_NO_ROWS = np.zeros((0, INSTANCE_FLOATS), np.float32)

_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
)
_CULL_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.COMPUTE, dynamic=True),
    BindingLayout(1, BindingKind.STORAGE, ShaderStages.COMPUTE),
    BindingLayout(2, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),
    BindingLayout(3, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),
)
#: One instance: its place and yaw, its scale and its shade.
_ROW_LAYOUT = VertexLayout(INSTANCE_FLOATS * 4, (
    VertexAttribute(VertexFormat.FLOAT32X4, 0, 3), VertexAttribute(VertexFormat.FLOAT32, 16, 4),
    VertexAttribute(VertexFormat.FLOAT32, 20, 5)), step=VertexStep.INSTANCE)
_CARD_ROW_LAYOUT = VertexLayout(INSTANCE_FLOATS * 4, (
    VertexAttribute(VertexFormat.FLOAT32X4, 0, 2), VertexAttribute(VertexFormat.FLOAT32, 16, 3),
    VertexAttribute(VertexFormat.FLOAT32, 20, 4)), step=VertexStep.INSTANCE)
_MESH_LAYOUT = VertexLayout(32, (
    VertexAttribute(VertexFormat.FLOAT32X3, 0, 0), VertexAttribute(VertexFormat.FLOAT32X3, 12, 1),
    VertexAttribute(VertexFormat.FLOAT32X2, 24, 2)))
_CARD_LAYOUT = VertexLayout(20, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
                                 VertexAttribute(VertexFormat.FLOAT32X2, 12, 1)))
_SHADOW_DEPTH = DepthState(True, CompareFunction.LESS, shadowmath.SHADOW_POLYGON_OFFSET_UNITS,
                           shadowmath.SHADOW_POLYGON_OFFSET_FACTOR)

#: Where each kind of draw has its vertex and fragment stages.
_ENTRIES = {
    'mesh': ('mesh_vertex', 'mesh_fragment', 'mesh'), 'clump': ('mesh_vertex', 'clump_fragment', 'mesh'),
    'card': ('card_vertex', 'card_fragment', 'card'), 'depth': ('mesh_depth_vertex', 'mesh_depth_fragment', 'mesh'),
}
#: The light the layers are lit by, as the GL nodes set it.
MESH_SUN_COLOR = (1.25, 1.18, 1.02)
CARD_SUN_COLOR = (1.3, 1.22, 1.05)
SKY_AMBIENT = (0.5, 0.58, 0.66)
GROUND_AMBIENT = (0.14, 0.16, 0.11)
UP_WORLD = np.array([0.0, 1.0, 0.0])


class _Culler:
    """The cull's pipeline and uniform blocks, which every set on a device shares."""

    def __init__(self, device: Device) -> None:
        self.device = device
        self.pipeline = device.create_compute_pipeline(
            ComputePipelineDescription(
                slang.module_program(device, 'vegetation_cull', compute='cull_rows'), (_CULL_GROUP,)
            )
        )
        self.ring = UniformRing(device, CULL_BYTES)

    def block(self, frame: NodeFrame, viewed: bool, disc: Optional[tuple[float, float, float]],
              extent: tuple[float, float, float],
              count: int, commands: int) -> bytes:
        """The ``Cull`` block of a pass over ``count`` rows, which keeps those in the view of ``frame`` where
        ``viewed``.
        """
        used, held = frame.shared('vegetation cull planes',
                                  lambda: _cull_planes(frame.frustum_planes())) if viewed else _NO_PLANES
        return held + _CULL_VALUES.pack(used, count, commands, 0, *(disc if disc is not None else (0.0, 0.0, -1.0)),
                                        0.0, *extent, 0.0)


def _cull_planes(planes: np.ndarray) -> tuple[int, bytes]:
    """How many of ``planes`` a ``Cull`` block holds, and the bytes of its plane array."""
    used = min(len(planes), MAX_PLANES)
    held = np.zeros((MAX_PLANES, 4), np.float32)
    held[:used] = planes[:used]
    return used, held.tobytes()


_NO_PLANES = (0, bytes(MAX_PLANES * 16))
#: The ``Cull`` block after its planes: the counts, the disc and the extent.
_CULL_VALUES = struct.Struct('=4I8f')


class _Slot:
    """One draw's rows kept by the cull, and the command that counts them."""

    def __init__(self, device: Device, capacity: int, fresh: np.ndarray) -> None:
        self.visible = device.create_buffer(BufferUsage.VERTEX | BufferUsage.STORAGE,
                                            size=max(capacity, INSTANCE_FLOATS * 4))
        self.command = device.create_buffer(BufferUsage.STORAGE | BufferUsage.INDIRECT | BufferUsage.COPY_SRC,
                                            data=fresh)
        self.groups: dict[Any, BindGroup] = {}


class _Rows:
    """A staged set of rows on the device, and the slots its draws of one frame use."""

    def __init__(self, drawer: NodeDrawer, rows: np.ndarray, extent: tuple[float, float, float],
                 parts: list[tuple[int, bool]]) -> None:
        self.device = drawer.device
        self.culler = cast(_Culler, drawer.shared.found(self.device, lambda: _Culler(drawer.device)))
        self.count = len(rows)
        self.extent = extent
        self.parts = parts
        flat = np.ascontiguousarray(rows, np.float32).reshape(-1, INSTANCE_FLOATS)
        #: The most bytes of rows the buffers hold.
        self.capacity = int(len(flat) * HEADROOM) * INSTANCE_FLOATS * 4
        self.source = self.device.create_buffer(BufferUsage.STORAGE | BufferUsage.VERTEX, size=self.capacity)
        self.source.write(flat)
        #: The command of a draw as it starts: each part's vertex or index count, and no instances.
        self.fresh = np.zeros((len(parts), 5), np.uint32)
        self.fresh[:, 0] = [count for count, _indexed in parts]
        self._slots: list[_Slot] = []
        self._used = 0
        self._serial = -1

    def restage(self, rows: np.ndarray, extent: tuple[float, float, float]) -> bool:
        """Take another set in the buffers of this one; False, and nothing done, where it does not fit them."""
        flat = np.ascontiguousarray(rows, np.float32).reshape(-1, INSTANCE_FLOATS)
        if flat.nbytes > self.capacity:
            return False
        if len(flat):
            self.source.write(flat)
        self.count = len(flat)
        self.extent = extent
        return True

    def slot(self, serial: int) -> _Slot:
        """The next slot of the frame ``serial``; the slots are used again by the next frame."""
        if serial != self._serial:
            self._serial, self._used = serial, 0
        if self._used == len(self._slots):
            self._slots.append(_Slot(self.device, self.capacity, self.fresh))
        slot = self._slots[self._used]
        self._used += 1
        return slot

    def cull(self, slot: _Slot, frame: NodeFrame, viewed: bool, disc: Optional[tuple[float, float, float]]) -> Any:
        """The compute work that fills ``slot`` with the rows in view: a function of the frame's compute pass."""
        slot.command.write(self.fresh)
        self.culler.ring.begin(frame.serial)
        buffer, offset = self.culler.ring.add(self.culler.block(frame, viewed, disc, self.extent, self.count,
                                                                len(self.parts)))
        key = (buffer, self.source)
        group = slot.groups.get(key)
        if group is None:
            group = slot.groups[key] = self.device.create_bind_group(self.culler.pipeline, 0, [
                BufferBinding(0, buffer, size=CULL_BYTES), BufferBinding(1, self.source),
                BufferBinding(2, slot.visible), BufferBinding(3, slot.command)])
        groups = (self.count + GROUP - 1) // GROUP
        pipeline = self.culler.pipeline

        def dispatch(encoder: ComputePassEncoder) -> None:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, group, offsets=(offset,))
            encoder.dispatch(groups)

        return dispatch


def _staged(held: Optional[_Rows], drawer: NodeDrawer, rows: np.ndarray, extent: tuple[float, float, float],
            parts: list[tuple[int, bool]]) -> Optional[_Rows]:
    """``rows`` on the device: in the buffers of ``held``, the set they replace, where they fit, and None for the first
    set with none.
    """
    if held is not None and held.restage(rows, extent):
        return held
    return _Rows(drawer, rows, extent, parts) if len(rows) else None


class _Texture:
    """A vegetation picture on the device: an sRGB texture with its mip levels, and the sampler that repeats it or
    clamps it to its edges.

    Its transparent pixels are coloured (:mod:`~OpenGLContext.scenegraph.cutout`), as on OpenGL.
    """

    def __init__(self, device: Device, source: Any, wrap: str = 'repeat') -> None:
        texels = np.ascontiguousarray(np.asarray(bleed_colour(rgba_image(source))), dtype=np.uint8)
        height, width = texels.shape[:2]
        levels = max(width, height).bit_length()
        self.texture = device.create_texture(width, height, TextureFormat.RGBA8_SRGB,
                                             TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                             mip_levels=levels)
        nodedrawers.write_pictures(device, self.texture, [texels], levels)
        self.sampler = device.create_sampler(filter='linear', wrap=wrap, mipmap='linear')


class _Mesh:
    """Triangles on the device: vertex data of one layout and its indices, where it has them."""

    def __init__(self, device: Device, vertices: np.ndarray, indices: Optional[np.ndarray]) -> None:
        self.vertices = device.create_buffer(BufferUsage.VERTEX, data=np.ascontiguousarray(vertices, np.float32))
        self.indices = (
            None
            if indices is None
            else device.create_buffer(BufferUsage.INDEX, data=np.ascontiguousarray(indices, np.uint32))
        )
        self.count = len(vertices) if indices is None else len(indices)


class _Maps:
    """The textures of a proxy's material, in the places of a draw's resources (the base colour map the first)."""

    __slots__ = ('textures',)

    def __init__(self, base: Texture) -> None:
        self.textures: list[Optional[Texture]] = [base, None, None, None, None, None]


class _Proxy:
    """The triangles of a tree's part as the ray scene holds them: the arrays a
    :class:`~OpenGLContext.passes.device.rayrecords.FrameRays` reads, and the material rays read of them.
    """

    __slots__ = ('__weakref__', 'arrays', 'hit_rows', 'material')

    #: The alpha under which a ray passes through a tree's texture: the cutout of the layer's own shaders.
    CUTOFF = 0.33

    def __init__(self, parts: tuple[np.ndarray, ...], picture: '_Texture') -> None:
        position, normal, uv, index = parts
        self.arrays = SimpleNamespace(attributes={'POSITION': position, 'NORMAL': normal, 'TEXCOORD_0': uv},
                                      indices=np.asarray(index, np.uint32))
        self.hit_rows = None
        factors = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0), 'metallic': 0.0, 'roughness': 0.9}
        tail = framescene.object_tail(factors, 1.0, 1, False, alpha_cutoff=self.CUTOFF)
        self.material = rayrecords.HitMaterial(tail, None, _Maps(picture.texture))


def instance_worlds(rows: np.ndarray, path: np.ndarray) -> np.ndarray:
    """The row-vector world matrices of the instances ``rows`` (x, y, z, yaw, scale, shade) of a node reached by the
    matrix ``path``.

    An instance is turned about +Y by its yaw, scaled and moved to its base point, as ``instance_place`` of
    ``vegetation.slang`` does.
    """
    rows = np.asarray(rows, np.float64).reshape(-1, INSTANCE_FLOATS)
    cos, sin, scale = np.cos(rows[:, 3]), np.sin(rows[:, 3]), rows[:, 4]
    placed = np.zeros((len(rows), 4, 4), np.float64)
    placed[:, 0, 0], placed[:, 0, 2] = cos * scale, -sin * scale
    placed[:, 1, 1] = scale
    placed[:, 2, 0], placed[:, 2, 2] = sin * scale, cos * scale
    placed[:, 3, :3] = rows[:, :3]
    placed[:, 3, 3] = 1.0
    world: np.ndarray = placed @ np.asarray(path, np.float64)
    return world


def view_values(frame: NodeFrame, model_view: np.ndarray, clip: np.ndarray, sun: Optional[np.ndarray],
                sun_color: tuple[float, float, float]) -> tuple[float, bytes, np.ndarray, bytes]:
    """What every layer at one place under one sun reads of a view: the eye-space z of its origin, and the ``Veg`` block
    as its matrices, its eight vectors (the last three for :meth:`_Layer.constants` to fill) and the display."""
    rotation = np.asarray(model_view)[:3, :3].T
    up = rotation @ UP_WORLD
    rows = np.zeros((8, 4), np.float32)
    if sun is not None:
        eye = rotation @ sun
        rows[0, :3] = eye / np.linalg.norm(eye)
    rows[1, :3] = sun_color
    rows[2, :3] = SKY_AMBIENT
    rows[3, :3] = GROUND_AMBIENT
    rows[4, :3] = up / np.linalg.norm(up)
    rows[6] = (0.0, LOD_NEAR, LOD_FAR, frame.window_height)
    return (float(model_view[3, 2]), framescene.matrix_bytes(model_view) + framescene.matrix_bytes(clip), rows,
            nodedrawers.display_block(frame))


class _Layer(NodeDrawer):
    """What the three vegetation nodes share: the uniform block, the pipelines and the draw of a set through the cull.
    """

    casts = False
    #: Which stages draw the node: a key of ``_ENTRIES``.
    kind = 'mesh'
    sun_color = MESH_SUN_COLOR
    #: Whether the node's draws write the G-buffer: the cards of a billboard layer do not.
    gbuffer = True

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self.ring = UniformRing(device, VEG_BYTES)
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: dict[tuple, BindGroup] = {}

    # -- what a subclass says ------------------------------------------------------
    def sets(self) -> list[tuple[_Rows, list[tuple[_Mesh, _Texture]]]]:
        """Each staged set with the meshes drawn from it, one for each part of its command, with the picture each wears.
        """
        raise NotImplementedError

    def constants(self, block: np.ndarray) -> None:
        """Write the node's own values into the ``card``, ``levels`` and ``fades`` rows of ``block`` (a ``(3, 4)``
        array).
        """

    # -- the block and the pipelines ---------------------------------------------------
    def veg_block(self, head: bytes, rows: np.ndarray, tail: bytes) -> bytes:
        """The ``Veg`` block: what :func:`view_values` made for the view, with the node's own values in its rows."""
        own = rows.copy()
        self.constants(own[5:8])
        return head + own.tobytes() + tail

    def pipeline(self, target: NodeTarget, kind: str, front_face: str) -> Pipeline:
        key = (kind, target.color_format, target.depth_format, front_face, target.gbuffer)
        found = self._pipelines.get(key)
        if found is None:
            vertex, fragment, geometry = _ENTRIES[kind]
            if target.gbuffer:
                fragment += '_gbuffer'
            layouts = ((_CARD_LAYOUT, _CARD_ROW_LAYOUT) if geometry == 'card' else (_MESH_LAYOUT, _ROW_LAYOUT))
            if target.shadow:
                state = PipelineState(depth=_SHADOW_DEPTH)
            else:
                state = PipelineState(cull=CullMode.NONE, front_face=FrontFace(front_face),
                                      depth=gbuffertargets.DEPTH if target.gbuffer
                                      else DepthState(True, CompareFunction.LESS))
            found = self._pipelines[key] = self.device.create_pipeline(pipelines.description(
                state, program=slang.module_program(self.device, 'vegetation', vertex=vertex, fragment=fragment),
                vertex_layouts=layouts,
                bind_groups=(_GROUP,), color_format=target.color_format, depth_format=target.depth_format,
                extra_color_formats=target.extra_formats))
        return found

    def group(self, pipeline: Pipeline, buffer: Buffer, picture: _Texture) -> BindGroup:
        key = (pipeline, buffer, picture)
        found = self._groups.get(key)
        if found is None:
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, [
                BufferBinding(0, buffer, size=VEG_BYTES), TextureBinding(1, picture.texture),
                SamplerBinding(2, picture.sampler)])
        return found

    # -- the draws ---------------------------------------------------------------------
    def disc(self) -> Optional[tuple[float, float, float]]:
        held = getattr(self.node, 'disc', None)
        return None if held is None else (float(held[0]), float(held[1]), float(held[2]))

    def planned(self, frame: NodeFrame, path: Any, view: np.ndarray, clip: np.ndarray, shadow: bool) -> list[NodeDraw]:
        if not getattr(self.node, 'drawn', True):
            return []
        sets = self.sets()
        if not sets:
            return []
        matrix, sun = np.asarray(path.transformMatrix(), dtype=np.float64), getattr(self.node, 'sun', None)
        # The layers of a scene are mostly at one place under one sun, so what a view makes of those is worked out for
        # them together.
        name = ('vegetation view', matrix.tobytes(), view.tobytes(), clip.tobytes(),
                None if sun is None else np.asarray(sun).tobytes(), self.sun_color)
        depth, head, vectors, tail = frame.shared(
            name, lambda: view_values(frame, matrix @ view, clip, sun, self.sun_color)
        )
        self.ring.begin(frame.serial)
        buffer, offset = self.ring.add(self.veg_block(head, vectors, tail))
        front = framescene.turned_front_face('ccw', frame.mirrored)
        culls = bool(getattr(self.node, 'cull', True))
        disc = self.disc() if culls else None
        draws = []
        for rows, meshes in sets:
            if not rows.count:
                continue
            slot = rows.slot(frame.serial) if culls else None
            compute = rows.cull(slot, frame, not shadow, disc) if slot is not None else None
            draws.append(NodeDraw(self.recorder(rows, meshes, slot, buffer, offset, front, shadow), depth,
                                  compute=compute,
                                  gbuffer=self.gbuffer and not shadow))
        return draws

    def recorder(self, rows: _Rows, meshes: list[tuple[_Mesh, _Texture]], slot: Optional[_Slot], buffer: Buffer,
                 offset: int,
                 front: str, shadow: bool) -> Any:
        kind = 'depth' if shadow else self.kind

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = self.pipeline(target, kind, front)
            encoder.set_pipeline(pipeline)
            instances = slot.visible if slot is not None else rows.source
            for part, (mesh, picture) in enumerate(meshes):
                encoder.set_bind_group(0, self.group(pipeline, buffer, picture), offsets=(offset,))
                encoder.set_vertex_buffer(0, mesh.vertices)
                encoder.set_vertex_buffer(1, instances)
                if mesh.indices is not None:
                    encoder.set_index_buffer(mesh.indices)
                if slot is not None:
                    encoder.draw_indirect(slot.command, part * COMMAND_BYTES, mesh.indices is not None)
                elif mesh.indices is not None:
                    encoder.draw_indexed(mesh.count, rows.count)
                else:
                    encoder.draw(mesh.count, rows.count)

        return record

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        return self.planned(frame, path, frame.model_view, frame.clip, False)

    def shadow_draws(self, frame: NodeFrame, path: Any, view: np.ndarray, clip: np.ndarray,
                     size: int) -> list[NodeDraw]:
        return self.planned(frame, path, view, clip, True)

    def shadow_key(self, path: Any) -> tuple[tuple, tuple]:
        node = self.node
        return ((path.transformMatrix(),),
                (getattr(node, 'generation', 0), bool(getattr(node, 'drawn', True)), bool(getattr(node, 'cull', True)),
                 self.disc()))


class BillboardDrawer(_Layer):
    """Draws ``InstancedBillboards``: upright cards that face the camera."""

    kind = 'card'
    sun_color = CARD_SUN_COLOR
    gbuffer = False

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self._held: Optional[tuple] = None
        self._set: Optional[_Rows] = None
        quad = np.array([(-0.5, 0, 0, 0, 1), (0.5, 0, 0, 1, 1), (0.5, 1, 0, 1, 0), (-0.5, 0, 0, 0, 1),
                         (0.5, 1, 0, 1, 0), (-0.5, 1, 0, 0, 0)], np.float32)
        self._mesh = _Mesh(device, quad, None)
        self._picture = _Texture(device, node.texture, 'clamp')
        node.culledOnGPU = True

    def sets(self) -> list[tuple[_Rows, list[tuple[_Mesh, _Texture]]]]:
        node = self.node
        key = (node.pos, node.yaws, node.scales, node.shades, node.width)
        if self._held is None or any(a is not b for a, b in zip(self._held, key, strict=True)):
            self._held = key
            self._set = _staged(self._set, self, node._instance_rows(), (0.5 * node.width, 1.0, 0.0), [(6, False)])
        return [] if self._set is None or not self._set.count else [(self._set, [(self._mesh, self._picture)])]

    def constants(self, block: np.ndarray) -> None:
        node = self.node
        block[0] = (node.width, 1.0 if node.near_fade else 0.0, node.far_fade, node.near_cut)
        block[1, 0] = node.sun_level


class ClumpDrawer(_Layer):
    """Draws ``InstancedClumps``: grass-clump meshes."""

    kind = 'clump'

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self._held: Any = None
        self._set: Optional[_Rows] = None
        self._mesh = _Mesh(device, np.concatenate([node.P, node.N, node.UV], 1), node.idx)
        P = node.P
        #: How far the mesh reaches sideways, up and down from its base.
        self._extent = ((float(np.hypot(P[:, 0], P[:, 2]).max()), max(float(P[:, 1].max()), 0.0),
                         max(-float(P[:, 1].min()), 0.0))
                        if len(P) else (0.0, 0.0, 0.0))
        self._picture = _Texture(device, node.texture_src)

    def sets(self) -> list[tuple[_Rows, list[tuple[_Mesh, _Texture]]]]:
        node = self.node
        if node._rows is not self._held:
            self._held = node._rows
            self._set = _staged(self._set, self, node._rows, self._extent, [(len(node.idx), True)])
        return [] if self._set is None or not self._set.count else [(self._set, [(self._mesh, self._picture)])]

    def constants(self, block: np.ndarray) -> None:
        node = self.node
        block[2] = (node.fade_start, node.fade_end, node.cut_start, node.cut_end)


class MeshDrawer(_Layer):
    """Draws ``InstancedMeshLOD``: the trees near the camera, as an opaque part and a foliage part for each species."""

    kind = 'mesh'
    casts = True

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self._generation = -1
        self._species: list[tuple[list[tuple[_Mesh, _Texture]], Optional[_Rows]]] = []
        #: What rays meet of each species' parts, and the rows of the near set they are placed at.
        self._proxies: list[list[_Proxy]] = []
        self._near: dict[int, np.ndarray] = {}
        self._proxied: Optional[tuple[tuple[int, bytes], RayProxies]] = None
        pictures: dict[str, _Texture] = {}
        for entry in node.species:
            parts = []
            proxies = []
            for (position, normal, uv, index), path in node.species_parts(entry):
                if path not in pictures:
                    pictures[path] = _Texture(device, path)
                parts.append((_Mesh(device, np.concatenate([position, normal, uv], 1), index.astype(np.uint32)),
                              pictures[path]))
                proxies.append(_Proxy((position, normal, uv, index), pictures[path]))
            self._species.append((parts, None))
            self._proxies.append(proxies)

    def sets(self) -> list[tuple[_Rows, list[tuple[_Mesh, _Texture]]]]:
        from OpenGLContext.scenegraph.vegetation.nearmesh import CROWN_RISE, CROWN_SPREAD

        node = self.node
        if node.generation != self._generation:
            staged = node.staged
            if staged is not None:
                self._generation = node.generation
                self._near = dict(staged)
                self._species = [
                    (parts, _staged(held, self, staged.get(number, _NO_ROWS), (CROWN_SPREAD, CROWN_RISE, 0.0),
                                    [(mesh.count, True) for mesh, _picture in parts]))
                    for number, (parts, held) in enumerate(self._species)]
        return [(rows, parts) for parts, rows in self._species if rows is not None and rows.count]

    def constants(self, block: np.ndarray) -> None:
        pass

    def ray_proxies(self, path: Any) -> Optional[RayProxies]:
        """The trees of the near set as meshes of the ray scene: each species' parts at each row, the same meshes the
        node draws.

        What the ray scene holds changes with the near set, which the node stages as the camera moves, and with the
        matrix the node is reached by.
        """
        self.sets()
        matrix = np.asarray(path.transformMatrix(), np.float64)
        key = (self._generation, matrix.tobytes())
        if self._proxied is None or self._proxied[0] != key:
            near, proxies = self._near, self._proxies

            def items() -> list[tuple[Any, np.ndarray, Any]]:
                found: list[tuple[Any, np.ndarray, Any]] = []
                for number, rows in near.items():
                    if not len(rows):
                        continue
                    worlds = instance_worlds(rows, matrix).astype(np.float32)
                    for proxy in proxies[number]:
                        found.extend((proxy, world, proxy.material) for world in worlds)
                return found

            self._proxied = (key, RayProxies((self._generation, matrix.tobytes()), items))
        return self._proxied[1]

