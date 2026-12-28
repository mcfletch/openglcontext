"""Splat-textured ground on a render device: ``SplatTerrain`` and the ``GroundPatch`` meshes of a streamed world.

The draw is ``shaders/slang/terrain.slang``, which follows ``terrain_splat.frag``: up to four detail materials blended
by the control map over world XZ, a normal perturbed by the detail normals, the baked sun term and the sky and ground
ambient, then the display and fog of the frame (``_layer_display.slang``).  The ground casts into the shadow maps with
its mesh alone, and writes the G-buffer the screen-space passes read (``terrain_fragment_gbuffer``).

A :class:`GroundShading` is one world's ground, so the textures made from it (the colour and normal layers as
array textures with their mip levels, the control map and the baked light) and the pipelines are shared by every
patch drawn with it (:class:`SharedResources`); each patch has its own vertex and index buffer.
"""
from __future__ import annotations

from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import gbuffertargets, nodedrawers, framescene
from OpenGLContext.passes.device.nodedrawers import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode, DepthState,
    Device, FrontFace, Pipeline, RenderPassEncoder, SamplerBinding, ShaderStages, Texture, TextureBinding,
    TextureFormat, TextureUsage, VertexAttribute, VertexFormat, VertexLayout,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph.instancedgl import rgba_image
from OpenGLContext.scenegraph.terrain import ground

__all__ = ['TerrainDrawer']

#: The bytes of ``Terrain`` in ``terrain.slang``: four matrices, six vectors and the display.
TERRAIN_BYTES = 4 * 64 + 6 * 16 + nodedrawers.DISPLAY_BYTES
#: The bytes of ``GroundDepth``: the clip matrix.
DEPTH_BYTES = 64

_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(4, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(5, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
    BindingLayout(6, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
)
_DEPTH_GROUP = (BindingLayout(7, BindingKind.UNIFORM, ShaderStages.VERTEX, dynamic=True),)
#: A ground vertex: its position and normal.
_LAYOUT = VertexLayout(24, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
                            VertexAttribute(VertexFormat.FLOAT32X3, 12, 1)))
#: The depth pass's polygon offset, the shadow maps' own.
_SHADOW_DEPTH = DepthState(True, CompareFunction.LESS, shadowmath.SHADOW_POLYGON_OFFSET_UNITS,
                           shadowmath.SHADOW_POLYGON_OFFSET_FACTOR)


def _array_texture(device: Device, images: list[np.ndarray]) -> Texture:
    """The pictures as the layers of one array texture, each with its mip levels."""
    size = images[0].shape[0]
    levels = size.bit_length()
    made = device.create_texture(size, size, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                 layers=len(images), mip_levels=levels)
    nodedrawers.write_pictures(device, made, images, levels)
    return made


class _Ground:
    """What the patches of one :class:`GroundShading` share on a device: its textures, samplers, pipelines and uniform
    blocks.

    The shading is the weak key these are kept under
    (:class:`~OpenGLContext.passes.device.nodedrawers.SharedResources`), so nothing here refers to it.
    """

    def __init__(self, device: Device, shading: ground.GroundShading) -> None:
        self.device = device
        self.colors = _array_texture(device, ground.layer_images('color', shading.layers, shading.material_fn))
        self.normals = _array_texture(device, ground.layer_images('normal', shading.layers, shading.material_fn))
        control = np.ascontiguousarray(np.asarray(rgba_image(shading.control)), dtype=np.uint8)
        self.control = self._picture(control, TextureFormat.RGBA8_UNORM)
        lit = ground.shading_texels(shading.shading)
        self.sun = self._picture(lit[..., None], TextureFormat.R8_UNORM)
        self.layer_sampler = device.create_sampler(filter='linear', wrap='repeat', mipmap='linear')
        self.map_sampler = device.create_sampler(filter='linear', wrap='clamp', mip_levels=1)
        self.ring = UniformRing(device, TERRAIN_BYTES)
        self.depth_ring = UniformRing(device, DEPTH_BYTES)
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: dict[tuple, BindGroup] = {}

    def _picture(self, texels: np.ndarray, format: TextureFormat) -> Texture:
        height, width = texels.shape[:2]
        made = self.device.create_texture(width, height, format, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        made.write(texels)
        return made

    def pipeline(self, target: NodeTarget, front_face: str) -> Pipeline:
        """The ground's pipeline for a pass of ``target``'s formats, or its depth pipeline for a shadow map's."""
        key = (target.color_format, target.depth_format, front_face if not target.shadow else None, target.shadow,
               target.gbuffer)
        found = self._pipelines.get(key)
        if found is None:
            if target.shadow:
                state = PipelineState(depth=_SHADOW_DEPTH)
                found = self.device.create_pipeline(pipelines.description(
                    state, program=slang.module_program(self.device, 'terrain', vertex='terrain_depth_vertex'),
                    vertex_layouts=(_LAYOUT,), bind_groups=(_DEPTH_GROUP,), color_format=None,
                    depth_format=target.depth_format))
            else:
                state = PipelineState(cull=CullMode.BACK, front_face=FrontFace(front_face),
                                      depth=gbuffertargets.DEPTH if target.gbuffer
                                      else DepthState(True, CompareFunction.LESS))
                found = self.device.create_pipeline(pipelines.description(
                    state, program=slang.module_program(
                        self.device, 'terrain', vertex='terrain_vertex',
                        fragment='terrain_fragment_gbuffer' if target.gbuffer else 'terrain_fragment'),
                    vertex_layouts=(_LAYOUT,), bind_groups=(_GROUP,), color_format=target.color_format,
                    depth_format=target.depth_format, extra_color_formats=target.extra_formats))
            self._pipelines[key] = found
        return found

    def group(self, pipeline: Pipeline, buffer: Buffer, shadow: bool) -> BindGroup:
        """The bind group of the ground's textures and ``buffer``, made once for a pipeline and a buffer."""
        key = (pipeline, buffer)
        found = self._groups.get(key)
        if found is None:
            if shadow:
                entries: list[Any] = [BufferBinding(7, buffer, size=DEPTH_BYTES)]
            else:
                entries = [
                    BufferBinding(0, buffer, size=TERRAIN_BYTES), TextureBinding(1, self.colors),
                    TextureBinding(2, self.normals), TextureBinding(3, self.control), TextureBinding(4, self.sun),
                    SamplerBinding(5, self.layer_sampler), SamplerBinding(6, self.map_sampler)]
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, entries)
        return found


class _Mesh:
    """One patch's triangles on the device."""

    def __init__(self, device: Device, patch: ground.GroundPatch) -> None:
        self.vertices = device.create_buffer(BufferUsage.VERTEX, data=patch.vertices)
        self.indices = device.create_buffer(BufferUsage.INDEX, data=patch.indices)
        self.count = len(patch.indices)
        self.source = (patch.vertices, patch.indices)


class TerrainDrawer(NodeDrawer):
    """Draws a ``SplatTerrain``, or a ``GroundPatch`` of a streamed world's tile."""

    casts = True

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self._mesh: Optional[_Mesh] = None

    def patch(self) -> Optional[ground.GroundPatch]:
        """The mesh to draw, or None where the node is switched off or has no triangles."""
        node = self.node
        if hasattr(node, '_release_replaced'):
            node._release_replaced()
        if not getattr(node, 'drawn', True):
            return None
        found = node.patch if hasattr(node, 'patch') else node
        return found if len(found.indices) else None

    def _mesh_of(self, patch: ground.GroundPatch) -> _Mesh:
        mesh = self._mesh
        if mesh is None or mesh.source[0] is not patch.vertices or mesh.source[1] is not patch.indices:
            mesh = self._mesh = _Mesh(self.device, patch)
        return mesh

    def _ground(self, patch: ground.GroundPatch) -> _Ground:
        return cast(_Ground, self.shared.found(patch.shading, lambda: _Ground(self.device, patch.shading)))

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        patch = self.patch()
        if patch is None:
            return []
        shared = self._ground(patch)
        mesh = self._mesh_of(patch)
        shading = patch.shading
        world = np.asarray(path.transformMatrix(), dtype=np.float64)
        model_view = world @ frame.model_view
        sun = np.asarray(model_view)[:3, :3].T @ shading.sun
        sun = sun / np.linalg.norm(sun)
        rows = np.zeros((6, 4), np.float32)
        rows[0, :3] = sun
        rows[1, :3] = ground.SUN_COLOR
        rows[2, :3] = ground.SKY_COLOR
        rows[3, :3] = ground.GROUND_AMBIENT
        rows[4] = (*shading.world_min, *shading.world_size)
        rows[5] = (len(shading.layers), ground.DETAIL_SCALE, ground.MACRO_SCALE, ground.NORMAL_STRENGTH)
        normal = np.eye(4)
        normal[:3, :3] = np.asarray(model_view)[:3, :3]
        shared.ring.begin(frame.serial)
        buffer, offset = shared.ring.add(
            framescene.matrix_bytes(patch.model) + framescene.matrix_bytes(model_view)
            + framescene.matrix_bytes(frame.clip)
            + framescene.matrix_bytes(normal) + rows.tobytes() + nodedrawers.display_block(frame))
        front = nodedrawers.front_face_of(model_view, frame)
        depth = float(model_view[3, 2])

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = shared.pipeline(target, front)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, shared.group(pipeline, buffer, False), offsets=(offset,))
            encoder.set_vertex_buffer(0, mesh.vertices)
            encoder.set_index_buffer(mesh.indices)
            encoder.draw_indexed(mesh.count)

        return [NodeDraw(record, depth, gbuffer=True)]

    def shadow_key(self, path: Any) -> tuple[tuple, tuple]:
        patch = self.patch()
        return ((path.transformMatrix(), *((None, None) if patch is None else (patch.vertices, patch.indices))), ())

    def shadow_draws(self, frame: NodeFrame, path: Any, view: np.ndarray, clip: np.ndarray,
                     size: int) -> list[NodeDraw]:
        patch = self.patch()
        if patch is None:
            return []
        shared = self._ground(patch)
        mesh = self._mesh_of(patch)
        placed = np.asarray(path.transformMatrix(), dtype=np.float64) @ view
        shared.depth_ring.begin(frame.serial)
        buffer, offset = shared.depth_ring.add(self._depth_block(clip, placed))

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = shared.pipeline(target, 'ccw')
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, shared.group(pipeline, buffer, True), offsets=(offset,))
            encoder.set_vertex_buffer(0, mesh.vertices)
            encoder.set_index_buffer(mesh.indices)
            encoder.draw_indexed(mesh.count)

        return [NodeDraw(record)]

    @staticmethod
    def _depth_block(clip: np.ndarray, placed: np.ndarray) -> bytes:
        """The matrix of a shadow map's draw: the mesh placed in the light's view and projected."""
        return framescene.matrix_bytes(placed @ np.asarray(clip, dtype=np.float64))
