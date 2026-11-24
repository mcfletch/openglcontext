"""Particle systems on WebGPU: ``ParticleEmitter`` and X3D's ``ParticleSystem``.

The node simulates as it does on GL, from its draw (``ParticleEmitter._advance``, ``ParticleSystem.advance``), and each frame
its living particles are rows of a pool (``ParticlePool.instances``) that one instanced draw shows: a quad strip for a sprite or a
quad, a line, or a quad of a point's pixels for a point, since WebGPU has no point size.  ``shaders/particles.wgsl`` is
``particle.vert`` and ``particle.frag``: the size over the particle's life, its colour between two ends, a texture or a soft dot or a flat
colour, frames of a texture, a texture transform, and the alpha cutoff.  An additive or alpha-blended system is depth tested and writes
no depth, and is ordered farthest first with the blended shapes; an opaque one writes depth.  A GEOMETRY system is drawn by its copies of
the geometry and not here.

A system whose material is lit by X3D's rules is shaded by X3D's Phong equation under the frame's lights, as ``_phong_inc.glsl`` does.  The ClipPlanes that reach
the system (``NodeFrame.clips``, up to 8) are in the block in eye space, and the vertex stage gives each vertex its distance from each, which the fragment stage discards by where it is
negative, as GL's clip distances do.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.passes import clipscope, webgpunodes, webgpuscene
from OpenGLContext.passes.drawrecords import DrawRecords
from OpenGLContext.passes.shadersource import wgsl_source
from OpenGLContext.passes.webgpunodes import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode, DepthState,
    Device, Pipeline, RenderPassEncoder, SamplerBinding, ShaderStages, TextureBinding, TextureFormat, TextureUsage,
    VertexAttribute, VertexFormat, VertexLayout, VertexStep,
)
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph.instancedgl import rgba_image
from OpenGLContext.scenegraph.particles import (
    CORNERS, DRAWS, WIDE_LINE, BLENDED_CUTOFF, MAX_FRAMES, OPAQUE_CUTOFF, SHAPES, ParticleLook, blend_factors)
from OpenGLContext.scenegraph.particlesim import INSTANCE_FLOATS

__all__ = ['ParticleDrawer']

#: The bytes of ``Particles`` in ``particles.wgsl``: three matrices, twelve vectors, the clip planes (a count and eight), the frames and the lights.
PARTICLE_BYTES = 3 * 64 + 12 * 16 + (1 + clipscope.MAX_PLANES) * 16 + MAX_FRAMES * 4 * 16 + webgpuscene.MAX_LIGHTS * 96
_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
)
_CORNER_LAYOUT = VertexLayout(8, (VertexAttribute(VertexFormat.FLOAT32X2, 0, 0),))
_ROW_LAYOUT = VertexLayout(INSTANCE_FLOATS * 4, (
    VertexAttribute(VertexFormat.FLOAT32X4, 0, 1), VertexAttribute(VertexFormat.FLOAT32X4, 16, 2),
    VertexAttribute(VertexFormat.FLOAT32X4, 32, 3), VertexAttribute(VertexFormat.FLOAT32X3, 48, 4)), step=VertexStep.INSTANCE)

_SHADER: Optional[str] = None


def shader_source() -> str:
    """The WGSL of the particles, read once."""
    global _SHADER
    if _SHADER is None:
        _SHADER = wgsl_source('particles.wgsl')
    return _SHADER


class _Picture:
    """A particle texture on the device with its mip levels, and the sampler that reads it."""

    def __init__(self, device: Device, texels: np.ndarray, sampler: webgpuscene.SamplerState) -> None:
        height, width = texels.shape[:2]
        levels = webgpuscene.mip_chain(texels) if sampler.mips else [texels]
        self.texture = device.create_texture(width, height, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                             mip_levels=len(levels))
        for level, data in enumerate(levels):
            self.texture.write(data, level=level)
        self.sampler = device.create_sampler(
            filter=sampler.filter, wrap=sampler.wrap_s, wrap_t=sampler.wrap_t, min_filter=sampler.min_filter, mipmap=sampler.mipmap,
            mip_levels=None if sampler.mips else 1)


class ParticleDrawer(NodeDrawer):
    """Draws a system's living particles in one instanced draw."""

    def __init__(self, device: Device, node: Any, shared: webgpunodes.SharedResources) -> None:
        super().__init__(device, node, shared)
        self.ring = UniformRing(device, PARTICLE_BYTES)
        self.corners = device.create_buffer(BufferUsage.VERTEX, data=CORNERS)
        self._rows: Optional[Buffer] = None
        self._capacity = 0
        self._uploaded = -1
        self._count = 0
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: dict[tuple, BindGroup] = {}
        self._held: Any = None
        self._picture: Optional[_Picture] = None
        self._blank: Optional[_Picture] = None

    # -- what the two kinds of node say ------------------------------------------------
    def stepped(self, frame: NodeFrame, path: Any) -> tuple[Optional[np.ndarray], ParticleLook, np.ndarray, Any]:
        """The system's rows, its look, the view its particles are placed by, and the texture node or path (None for none), after a step."""
        node = self.node
        if hasattr(node, '_advance'):
            mode = SimpleNamespace(renderPath=path)
            origin, direction = node._pose(mode)
            world = node._worldMatrix(mode) if node.worldSpace else None
            node._advance(origin, direction, world)
            if not node.pool.live:
                return None, node.look(), frame.model_view, None
            ramp = node.colorRampAt()
            rows = node.pool.instances(colors=ramp.at(node.pool.life_fraction()) if ramp else None)
            view = frame.model_view if node.worldSpace else np.asarray(path.transformMatrix(), np.float64) @ frame.model_view
            return rows, node.look(), view, node.texture or None
        from OpenGLContext.events import systemtime

        node.advance(systemtime.systemTime())
        if not node.particleCount:
            return None, node.look(None), frame.model_view, None
        rows = node.pool.instances(colors=node.particleColors(), frames=node.particleFrames())
        texture = getattr(node.appearance, 'texture', None) if node.appearance else None
        multi = getattr(texture, 'texture', None)
        if multi is not None and not hasattr(texture, 'image'):
            texture = multi[0] if len(multi) else None
        return rows, node.look(None), np.asarray(path.transformMatrix(), np.float64) @ frame.model_view, texture or None

    def picture(self, source: Any) -> _Picture:
        """The device texture of the system's texture: a path or picture the emitter names, or the texture node of X3D's system."""
        if source is None:
            if self._blank is None:
                self._blank = _Picture(self.device, np.full((1, 1, 4), 255, np.uint8), webgpuscene.sampler_state(None))
            return self._blank
        image = source if isinstance(source, str) else getattr(source, 'image', None)
        if self._picture is None or self._held is not image:
            self._held = image
            if isinstance(source, str):
                texels = np.ascontiguousarray(np.asarray(rgba_image(source)), dtype=np.uint8)
                state = webgpuscene.SamplerState('linear', 'linear', 'linear', 'clamp', 'clamp', True)
            else:
                found = webgpuscene.texture_texels(source)
                if found is None:
                    return self.picture(None)
                texels, state = found, webgpuscene.sampler_state(source, (found.shape[1], found.shape[0]))
            self._picture = _Picture(self.device, texels, state)
        return self._picture

    # -- the block and the pipeline --------------------------------------------------------
    @staticmethod
    def clip_rows(frame: NodeFrame, path: Any) -> np.ndarray:
        """The count of ClipPlanes that reach ``path`` and the planes in eye space, as 9 rows of 4: the pass's planes placed by the inverse of the camera, as the GL system's are."""
        rows = np.zeros((1 + clipscope.MAX_PLANES, 4), np.float32)
        if frame.clips and path is not None:
            planes = frame.clips.object_planes(path, np.linalg.inv(np.asarray(frame.model_view, np.float64)))
            rows[0, 0] = len(planes)
            rows[1:1 + len(planes)] = planes
        return rows

    def block(self, frame: NodeFrame, look: ParticleLook, view: np.ndarray, textured: bool, path: Any = None) -> bytes:
        shape = SHAPES.get(look.shape, 0)
        frames = look.frames if shape in (0, 1) else None
        count = 0 if frames is None else min(len(frames), MAX_FRAMES)
        factors = blend_factors(look.blending)
        rows = np.zeros((9, 4), np.float32)
        rows[0, :3] = look.point_size
        rows[1, :3] = look.point_attenuation
        rows[2, :3] = look.texture_matrix[:3]
        rows[3, :3] = look.texture_matrix[3:6]
        rows[4] = look.start_color
        rows[5] = look.end_color
        rows[6] = (*look.size, *look.size_range)
        rows[7] = (max(frame.size[0], 1), max(frame.size[1], 1), float(look.line_width), OPAQUE_CUTOFF if factors is None else BLENDED_CUTOFF)
        rows[8] = (shape, count, 1.0 if textured else 0.0, 1.0 if look.round else 0.0)
        held = np.zeros((MAX_FRAMES * 4, 4), np.float32)
        if count:
            held[:count * 4, :2] = np.asarray(frames, np.float32)[:count].reshape(-1, 2)
        normal = np.eye(4)
        normal[:3, :3] = DrawRecords.of_stack(np.asarray(view)[None]).normal[0]
        lit = np.zeros((3, 4), np.float32)
        lit[0, :3] = look.material[:3]
        lit[1, :3] = look.material[3:6]
        records = list(frame.lights)[:webgpuscene.MAX_LIGHTS]
        lit[2] = (look.material[6], look.material[7], 1.0 if look.lit else 0.0, len(records))
        lights = b''.join(record.pack() for record in records).ljust(webgpuscene.MAX_LIGHTS * 96, b'\0')
        return (webgpuscene.matrix_bytes(view) + webgpuscene.matrix_bytes(frame.clip) + rows.tobytes()
                + webgpuscene.matrix_bytes(normal) + lit.tobytes() + self.clip_rows(frame, path).tobytes() + held.tobytes() + lights)

    def pipeline(self, target: NodeTarget, shape: int, wide: bool, blend_name: str) -> Pipeline:
        factors = blend_factors(blend_name)
        key = (target.color_format, target.depth_format, shape, wide, blend_name)
        found = self._pipelines.get(key)
        if found is None:
            from OpenGLContext.render.device import PrimitiveTopology

            primitive = WIDE_LINE[0] if wide else DRAWS[shape][0]
            if shape == 3:
                primitive = PrimitiveTopology.TRIANGLE_STRIP
            state = PipelineState(topology=primitive, cull=CullMode.NONE, blend=factors,
                                  depth=DepthState(factors is None, CompareFunction.LESS))
            found = self._pipelines[key] = self.device.create_pipeline(pipelines.description(
                state, shader=shader_source(), vertex_entry='particle_vertex', fragment_entry='particle_fragment',
                vertex_layouts=(_CORNER_LAYOUT, _ROW_LAYOUT), bind_groups=(_GROUP,), color_format=target.color_format,
                depth_format=target.depth_format))
        return found

    def group(self, pipeline: Pipeline, buffer: Buffer, picture: _Picture) -> BindGroup:
        key = (pipeline, buffer, picture)
        found = self._groups.get(key)
        if found is None:
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, [
                BufferBinding(0, buffer, size=PARTICLE_BYTES), TextureBinding(1, picture.texture),
                SamplerBinding(2, picture.sampler)])
        return found

    def upload(self, frame: NodeFrame, rows: np.ndarray) -> None:
        """The frame's rows in the instance buffer, written by the first draw of the frame."""
        if frame.serial == self._uploaded and self._rows is not None:
            return
        self._uploaded = frame.serial
        flat = np.ascontiguousarray(rows, np.float32).reshape(-1, INSTANCE_FLOATS)
        self._count = len(flat)
        if self._rows is None or self._capacity < flat.nbytes:
            self._capacity = max(int(flat.nbytes * 1.5), INSTANCE_FLOATS * 4 * 64)
            self._rows = self.device.create_buffer(BufferUsage.VERTEX, size=self._capacity)
        self._rows.write(flat)

    # -- the draw --------------------------------------------------------------------------
    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        if not getattr(self.node, 'drawn', True):
            return []
        rows, look, view, source = self.stepped(frame, path)
        if rows is None or not len(rows):
            return []
        self.upload(frame, rows)
        picture = self.picture(source)
        textured = source is not None and picture is not self._blank
        self.ring.begin(frame.serial)
        buffer, offset = self.ring.add(self.block(frame, look, view, textured, path))
        shape = SHAPES.get(look.shape, 0)
        wide = shape == 2 and look.line_width > 1.0
        if shape == 3:
            first, vertices = 0, 4
        else:
            _primitive, first, vertices = WIDE_LINE if wide else DRAWS[shape]
        count = self._count
        instances = cast(Buffer, self._rows)
        blended = blend_factors(look.blending) is not None

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = self.pipeline(target, shape, wide, look.blending)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self.group(pipeline, buffer, picture), offsets=(offset,))
            encoder.set_vertex_buffer(0, self.corners)
            encoder.set_vertex_buffer(1, instances)
            encoder.draw(vertices, count, 0, first_vertex=first)

        return [NodeDraw(record, float(np.asarray(view)[3, 2]), blended=blended)]
