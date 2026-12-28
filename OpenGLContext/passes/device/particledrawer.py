"""Particle systems on a render device: ``ParticleEmitter`` and X3D's ``ParticleSystem``.

The node simulates as it does on GL, from its draw (``ParticleEmitter._advance``, ``ParticleSystem.advance``), and each
frame its living particles are rows of a pool (``ParticlePool.instances``) that one instanced draw shows: a quad strip
for a sprite or a quad, a line, or a quad of a point's pixels for a point, since WebGPU has no point size.
``shaders/slang/particles.slang`` is ``particle.vert`` and ``particle.frag``: the size over the particle's life, its
colour between two ends, a texture or a soft dot or a flat colour, frames of a texture, a texture transform, and the
alpha cutoff.  An additive or alpha-blended system is depth tested and writes no depth, and is ordered farthest first
with the blended shapes; an opaque one writes depth.  A GEOMETRY system is drawn by its copies of the geometry and not
here.

A system whose material is lit by X3D's rules is shaded by X3D's Phong equation under the frame's lights, as
``_phong_inc.glsl`` does.  The ClipPlanes that reach the system (``NodeFrame.clips``, up to 8) are in the block in eye
space, and the vertex stage gives each vertex its distance from each, which the fragment stage discards by where it is
negative, as GL's clip distances do.
"""
from __future__ import annotations

import itertools
import operator
from collections.abc import Callable, Hashable
from types import SimpleNamespace
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import clipscope
from OpenGLContext.passes.device import nodedrawers, framescene, staticstore, changewatch
from OpenGLContext.passes.drawrecords import DrawRecords
from OpenGLContext.passes.device.nodedrawers import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode, DepthState,
    Device, Pipeline, RenderPassEncoder, SamplerBinding, ShaderStages, TextureBinding, TextureFormat, TextureUsage,
    VertexAttribute, VertexFormat, VertexLayout, VertexStep,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph.instancedgl import rgba_image
from OpenGLContext.scenegraph.particles import (
    CORNERS, DRAWS, FAR_INTERVAL, FAR_PIXELS, WIDE_LINE, BLENDED_CUTOFF, MAX_FRAMES, OPAQUE_CUTOFF, SHAPES,
    ParticleLook, blend_factors, screen_radius, sprite_source)
from OpenGLContext.scenegraph.particlesim import INSTANCE_FLOATS
from OpenGLContext.scenegraph.particleswarm import Swarm, Swarms

__all__ = ['EmitterSaid', 'HeldSwarms', 'ParticleDrawer']

#: The bytes of ``Particles`` in ``particles.slang``: three matrices, twelve vectors, the clip planes (a count and
#: eight), the frames and the lights.
PARTICLE_BYTES = 3 * 64 + 12 * 16 + (1 + clipscope.MAX_PLANES) * 16 + MAX_FRAMES * 4 * 16 + framescene.LAYER_LIGHTS * 96
_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
)
_CORNER_LAYOUT = VertexLayout(8, (VertexAttribute(VertexFormat.FLOAT32X2, 0, 0),))
_ROW_LAYOUT = VertexLayout(INSTANCE_FLOATS * 4, (
    VertexAttribute(VertexFormat.FLOAT32X4, 0, 1), VertexAttribute(VertexFormat.FLOAT32X4, 16, 2),
    VertexAttribute(VertexFormat.FLOAT32X4, 32, 3), VertexAttribute(VertexFormat.FLOAT32X3, 48, 4)),
    step=VertexStep.INSTANCE)


_PHASES = itertools.cycle(range(FAR_INTERVAL))


class HeldSwarms:
    """The layer nodes of a frame with the emitters gathered into swarms, kept while the nodes, their paths and the
    fields of the emitters are as they were.

    :meth:`~OpenGLContext.scenegraph.particleswarm.Swarms.gather_nodes` reads every emitter's look key and every node's
    place on each call.  The emitters are watched by a :class:`~OpenGLContext.passes.device.changewatch.Stamp`, so a
    frame in which none had a field set and the list of ``(shape, path, node)`` entries holds the same objects returns
    the last answer.
    """

    def __init__(self, changes: changewatch.Changes) -> None:
        self._stamp = changes.stamp()
        self._held: Optional[tuple[list[tuple[Any, Any, Any]], int, list[tuple[Any, Any, Any]]]] = None

    def clear(self) -> None:
        """Let go of the entries held, for a frame that has no layer nodes."""
        self._held = None
        self._stamp.forget()

    def gather(self, swarms: Swarms, entries: list[tuple[Any, Any, Any]],
               scope: Optional[Callable[[Any], Hashable]] = None) -> list[tuple[Any, Any, Any]]:
        """``entries`` with the emitters of each swarm of ``swarms`` replaced by the swarm.

        ``scope`` is :meth:`~OpenGLContext.scenegraph.particleswarm.Swarms.form`'s.  The clip planes that reach a path
        are not watched, so a frame with a scope gathers anew and is not held.
        """
        if scope is not None:
            self._held = None
            return swarms.gather_nodes(entries, scope)
        held = self._held
        chain = itertools.chain.from_iterable
        if held is not None and held[1] == self._stamp.count and len(held[0]) == len(entries) and all(
                map(operator.is_, chain(held[0]), chain(entries))):
            swarms.again(entry[2] for entry in held[2] if isinstance(entry[2], Swarm))
            return held[2]
        self._stamp.forget()
        self._stamp.watch(entry[2] for entry in entries if hasattr(entry[2], 'swarmKey'))
        found = swarms.gather_nodes(entries)
        self._held = (list(entries), self._stamp.count, found)
        return found


class EmitterSaid:
    """What a ``ParticleEmitter`` says of itself at each step, kept while what it is made from is as it was.

    The pose (where the emitter is, and which way it throws) is made from the world matrix of its path, which is one
    object while the path stays where it is, and from its ``direction``.  The look (what its particles are drawn as) is
    made from the emitter's fields: a :class:`~OpenGLContext.passes.device.changewatch.Stamp` counts the sets of any of
    them, and a field edited in place without being set is not seen.
    """

    def __init__(self, emitter: Any, changes: changewatch.Changes) -> None:
        self._emitter = emitter
        self._stamp = changes.stamp()
        self._stamp.watch([emitter])
        self._posed: Optional[tuple[Any, tuple, tuple[np.ndarray, Optional[np.ndarray]]]] = None
        self._looked: Optional[tuple[int, ParticleLook]] = None

    def pose(self, path: Any) -> tuple[np.ndarray, Optional[np.ndarray]]:
        """The emitter's origin and direction in the frame its particles live in, for the system at the end of ``path``.
        """
        emitter = self._emitter
        matrix = path.transformMatrix() if emitter.worldSpace else None
        direction = () if matrix is None else tuple(emitter.direction)
        held = self._posed
        if held is None or held[0] is not matrix or held[1] != direction:
            held = self._posed = (matrix, direction, emitter._pose(SimpleNamespace(renderPath=path)))
        return held[2]

    def look(self) -> ParticleLook:
        """The emitter's :class:`ParticleLook`."""
        held = self._looked
        if held is None or held[0] != self._stamp.count:
            held = self._looked = (self._stamp.count, self._emitter.look())
        return held[1]


class _Picture:
    """A particle texture on the device with its mip levels, and the sampler that reads it."""

    def __init__(self, device: Device, texels: np.ndarray, sampler: framescene.SamplerState) -> None:
        height, width = texels.shape[:2]
        levels = max(width, height).bit_length() if sampler.mips else 1
        self.texture = device.create_texture(width, height, TextureFormat.RGBA8_UNORM,
                                             TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                             mip_levels=levels)
        nodedrawers.write_pictures(device, self.texture, [texels], levels)
        self.sampler = device.create_sampler(
            filter=sampler.filter, wrap=sampler.wrap_s, wrap_t=sampler.wrap_t, min_filter=sampler.min_filter,
            mipmap=sampler.mipmap,
            mip_levels=None if sampler.mips else 1)




class ParticleDrawer(NodeDrawer):
    """Draws a system's living particles in one instanced draw.

    A node with a ``worldSphere`` is neither stepped nor drawn while that sphere is outside the view, and one small on
    screen is stepped every :data:`FAR_INTERVAL` frames, its particles drawn where the last step left them in between. A
    node with a ``nearestSphere`` (a swarm of emitters) is measured by that sphere: it is small where even its nearest
    emitter is.
    """

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self.ring = UniformRing(device, PARTICLE_BYTES)
        self.corners = device.create_buffer(BufferUsage.VERTEX, data=CORNERS)
        self._rows: Optional[Buffer] = None
        self._capacity = 0
        self._uploaded = -1
        self._count = 0
        #: The look and texture of the last step, and the frame it was made in; None before one that left particles.
        self._last: Optional[tuple[ParticleLook, Any]] = None
        self._stepped_at = 0
        #: Frames a system's first step is counted back, so that systems first drawn together are not stepped on the
        #: same frames.
        self._phase = next(_PHASES)
        #: Steps made so far, and the sphere last measured with the world matrix and step count it was measured at; it
        #: holds while neither changes.
        self._steps = 0
        self._sphere: Optional[tuple[Any, tuple[int, int], np.ndarray, float]] = None
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: dict[tuple, BindGroup] = {}
        self._held: Any = None
        self._picture: Optional[_Picture] = None
        #: The look-bound bytes of the block and what they were made from.
        self._parts: Optional[tuple[tuple, tuple[bytes, bytes, bytes, bytes]]] = None
        #: The look, the size and the count of lights ``_parts`` was last checked against, which a look that is the same
        #: object needs no key for.
        self._parts_of: Optional[tuple[ParticleLook, tuple[int, int], int]] = None
        self._blank: Optional[_Picture] = None
        #: What the node says each step, kept; only an emitter's pose and look are made from what can be watched.
        self._said = (
            EmitterSaid(node, shared.changes) if hasattr(node, '_advance') and shared.changes is not None else None
        )

    # -- what the two kinds of node say ------------------------------------------------
    def stepped(self, frame: NodeFrame, path: Any) -> tuple[Optional[np.ndarray], ParticleLook, np.ndarray, Any]:
        """The system's rows, its look, the view its particles are placed by, and the texture node or path (None for
        none), after a step.
        """
        node = self.node
        if hasattr(node, '_advance'):
            said = self._said
            origin, direction = said.pose(path) if said else node._pose(SimpleNamespace(renderPath=path))
            world = node._worldMatrix(SimpleNamespace(renderPath=path)) if node.worldSpace else None
            node._advance(origin, direction, world)
            self._steps += 1
            look = said.look() if said else node.look()
            if not node.pool.live:
                return None, look, frame.model_view, None
            ramp = node.colorRampAt()
            rows = node.pool.instances(colors=ramp.at(node.pool.life_fraction()) if ramp else None)
            view = (
                frame.model_view
                if node.worldSpace
                else np.asarray(path.transformMatrix(), np.float64) @ frame.model_view
            )
            return rows, look, view, node.texture or None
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
        """The device texture of the system's texture: a path or picture the emitter names, or the texture node of X3D's
        system.
        """
        if source is None:
            if self._blank is None:
                self._blank = _Picture(self.device, np.full((1, 1, 4), 255, np.uint8), framescene.sampler_state(None))
            return self._blank
        image = source if isinstance(source, str) else getattr(source, 'image', None)
        if self._picture is None or self._held is not image:
            self._held = image
            if isinstance(source, str):
                texels = np.ascontiguousarray(np.asarray(rgba_image(sprite_source(source))), dtype=np.uint8)
                state = framescene.SamplerState('linear', 'linear', 'linear', 'clamp', 'clamp', True)
            else:
                found = framescene.texture_texels(source)
                if found is None:
                    return self.picture(None)
                texels, state = found, framescene.sampler_state(source, (found.shape[1], found.shape[0]))
            self._picture = _Picture(self.device, texels, state)
        return self._picture

    # -- the block and the pipeline --------------------------------------------------------
    @staticmethod
    def clip_rows(frame: NodeFrame, path: Any) -> np.ndarray:
        """The count of ClipPlanes that reach ``path`` and the planes in eye space, as 9 rows of 4: the pass's planes
        placed by the inverse of the camera, as the GL system's are.
        """
        rows = np.zeros((1 + clipscope.MAX_PLANES, 4), np.float32)
        if frame.clips and path is not None:
            planes = frame.clips.object_planes(path, np.linalg.inv(np.asarray(frame.model_view, np.float64)))
            rows[0, 0] = len(planes)
            rows[1:1 + len(planes)] = planes
        return rows

    @staticmethod
    def look_key(look: ParticleLook, size: tuple[int, int], lights: int) -> tuple:
        """What the look-bound part of the block is made from: the look's values (``frames`` by content), the size of
        the part and the count of lights.
        """
        frames = None if look.frames is None else (look.frames.shape, look.frames.tobytes())
        return (look.shape, look.size, look.size_range, look.start_color, look.end_color, look.round, frames,
                look.blending,
                look.point_size, look.point_attenuation, look.line_width, look.texture_matrix, look.lit, look.material,
                size, lights)

    @staticmethod
    def look_parts(look: ParticleLook, size: tuple[int, int], lights: int) -> tuple[bytes, bytes, bytes, bytes]:
        """The block's rows of the look without a texture and with one, its lit rows and the frames of its texture, as
        bytes.
        """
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
        rows[7] = (max(size[0], 1), max(size[1], 1), float(look.line_width),
                   OPAQUE_CUTOFF if factors is None else BLENDED_CUTOFF)
        rows[8] = (shape, count, 0.0, 1.0 if look.round else 0.0)
        plain = rows.tobytes()
        rows[8, 2] = 1.0
        held = np.zeros((MAX_FRAMES * 4, 4), np.float32)
        if count:
            held[:count * 4, :2] = np.asarray(frames, np.float32)[:count].reshape(-1, 2)
        lit = np.zeros((3, 4), np.float32)
        lit[0, :3] = look.material[:3]
        lit[1, :3] = look.material[3:6]
        lit[2] = (look.material[6], look.material[7], 1.0 if look.lit else 0.0, lights)
        return plain, rows.tobytes(), lit.tobytes(), held.tobytes()

    def block(self, frame: NodeFrame, look: ParticleLook, view: np.ndarray, textured: bool, path: Any = None) -> bytes:
        """The system's ``Particles`` block.

        The look's rows are kept while the look, the part's size and the count of lights stay as they were; the part's
        lights, its clip matrix and the matrices of a view the frame's systems share (the camera, for one that simulates
        in world space) are made once for the frame.
        """
        lights = frame.shared(
            'particle-lights',
            lambda: b''.join(record.pack() for record in list(frame.lights)[: framescene.LAYER_LIGHTS]).ljust(
                framescene.LAYER_LIGHTS * 96, b'\0'
            ),
        )
        used = min(len(frame.lights), framescene.LAYER_LIGHTS)
        made = self._parts_of
        if made is None or made[0] is not look or made[1] != frame.size or made[2] != used:
            key = self.look_key(look, frame.size, used)
            if self._parts is None or self._parts[0] != key:
                self._parts = (key, self.look_parts(look, frame.size, used))
            self._parts_of = (look, frame.size, used)
        plain, textures, lit, held = cast(tuple, self._parts)[1]
        rows = textures if textured else plain
        clip = frame.shared('particle-clip', lambda: framescene.matrix_bytes(frame.clip))
        if view is frame.model_view:
            matrices = frame.shared('particle-view', lambda: (framescene.matrix_bytes(view), self.normal_bytes(view)))
        else:
            matrices = (framescene.matrix_bytes(view), self.normal_bytes(view))
        if frame.clips and path is not None:
            clips = self.clip_rows(frame, path).tobytes()
        else:
            clips = frame.shared('particle-no-clips', lambda: self.clip_rows(frame, None).tobytes())
        block: bytes = matrices[0] + clip + rows + matrices[1] + lit + clips + held + lights
        return block

    @staticmethod
    def normal_bytes(view: np.ndarray) -> bytes:
        """The normal matrix of ``view`` as the block holds it, a 4 by 4 with the 3 by 3 inside."""
        normal = np.eye(4)
        normal[:3, :3] = DrawRecords.of_stack(np.asarray(view)[None]).normal[0]
        return framescene.matrix_bytes(normal)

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
                state, program=slang.module_program(self.device, 'particles', vertex='particle_vertex',
                                                    fragment='particle_fragment'),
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
    def screen_radius(self, frame: NodeFrame, path: Any) -> Optional[float]:
        """The radius on screen, in pixels, of the sphere the system stays in: 0 where it is outside the view, and None
        for a system with no such sphere."""
        sphere = getattr(self.node, 'worldSphere', None)
        if sphere is None:
            return None
        matrix = path.transformMatrix()
        # a step moves the particles, and a change the node counts (a burst) places new ones without one
        moved = (self._steps, getattr(self.node, '_sets', 0))
        held = self._sphere
        if held is not None and held[0] is matrix and held[1] == moved:
            centre, radius = held[2], held[3]
        else:
            centre, radius = sphere(matrix)
            self._sphere = (matrix, moved, centre, radius)
        model_view, planes = frame.shared('particle-view-volume', lambda: self.view_volume(frame))
        if np.any(planes[:, :3] @ centre + planes[:, 3] < -radius):
            return 0.0
        near = getattr(self.node, 'nearestSphere', None)
        if near is not None:
            centre, radius = near(model_view)
        return screen_radius(centre, radius, model_view, frame.projection, frame.size[1])

    @staticmethod
    def view_volume(frame: NodeFrame) -> tuple[np.ndarray, np.ndarray]:
        """The camera and the planes of what it shows: what a system's sphere is measured against."""
        model_view = np.asarray(frame.model_view, np.float64)
        return model_view, staticstore.frustum_planes(model_view, frame.projection)

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        if not getattr(self.node, 'drawn', True):
            return []
        pixels = self.screen_radius(frame, path)
        if pixels == 0.0:
            return []
        if (
            pixels is not None
            and pixels < FAR_PIXELS
            and self._last is not None
            and frame.serial - self._stepped_at < FAR_INTERVAL
        ):
            look, source = self._last
            view = (
                frame.model_view
                if getattr(self.node, 'worldSpace', False)
                else np.asarray(path.transformMatrix(), np.float64) @ frame.model_view
            )
        else:
            rows, look, view, source = self.stepped(frame, path)
            if rows is None or not len(rows):
                self._last = None
                return []
            self.upload(frame, rows)
            fresh = self._last is None
            self._last, self._stepped_at = (look, source), frame.serial - (self._phase if fresh else 0)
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
