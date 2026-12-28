"""X3D volume rendering on a render device: ``VolumeData``, ``SegmentedVolumeData`` and ``IsoSurfaceVolumeData``.

A volume is drawn as the back faces of its box, with no depth test, and each fragment marches its ray through the voxels
(``shaders/volume.wgsl``, generated for the node's plan by :mod:`~OpenGLContext.passes.volumewgsl` from the same
:class:`~OpenGLContext.scenegraph.volumestyles.Plan` that ``volume.frag`` is made from).  A ray stops at the first
opaque surface, which it reads from the frame's own depth buffer: the volume is drawn in a pass that holds that buffer
read-only (:attr:`~OpenGLContext.passes.device.nodedrawers.NodeDraw.reads_depth`), so the buffer is bound as a depth
texture and nothing is copied.  Volumes blend with the other transparent draws, farthest first.

The voxels and each texture a style reads are 3D ``rgba8unorm`` textures kept for as long as the pixels they were made
from are the node's; a transfer table is one slice deep when it is 2D.  The block of one draw is the plan's values
(:func:`~OpenGLContext.passes.volumewgsl.block_layout`, packed as std140 packs them), the frame's display and fog, and
the lights of the frame that reach the volume.
"""
from __future__ import annotations

import weakref
from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import volumemath, volumewgsl
from OpenGLContext.passes.device import nodedrawers, framescene
from OpenGLContext.passes.device.nodedrawers import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode, DepthState,
    Device, FrontFace, Pipeline, RenderPassEncoder, Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding,
    TextureFormat, TextureUsage, VertexAttribute, VertexFormat, VertexLayout,
)
from OpenGLContext.render.state import BLEND_ALPHA, PipelineState
from OpenGLContext.render.uniforms import UniformValues
from OpenGLContext.scenegraph import volumestyles

__all__ = ['VolumeDrawer']

_BOX_LAYOUT = VertexLayout(12, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),))
#: The bytes after a plan's members: the display, the lights' count and mask, and the lights.
_TAIL_BYTES = nodedrawers.DISPLAY_BYTES + 16 + volumemath.MAX_LIGHTS * volumewgsl.LIGHT_BYTES
#: The plans a drawer keeps programs for.
_PROGRAMS_KEPT = 4
_ONE = np.array([1], np.uint32).tobytes()


class _Program:
    """What one plan signature draws with: its layout, its module, the ring of its blocks and its pipelines."""

    def __init__(self, device: Device, plan: volumestyles.Plan) -> None:
        self.layout = volumewgsl.block_layout(plan)
        self.values = UniformValues(self.layout)
        #: Whether the march reads the frame's depth to stop at opaque surfaces, which a device that cannot read a depth
        #: texture texel by texel does not.
        self.scene_depth = device.depth_texel_reads
        self.shader = volumewgsl.source(plan, self.scene_depth)
        self.ring = UniformRing(device, self.layout.size + _TAIL_BYTES)
        self.group = (
            BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
            BindingLayout(1, BindingKind.TEXTURE_3D, ShaderStages.FRAGMENT),
            BindingLayout(2, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
            *((BindingLayout(3, BindingKind.DEPTH_TEXTURE, ShaderStages.FRAGMENT),) if self.scene_depth else ()),
            *(BindingLayout(binding, kind, ShaderStages.FRAGMENT)
              for _name, texture, sampler in volumewgsl.texture_bindings(plan)
              for binding, kind in ((texture, BindingKind.TEXTURE_3D), (sampler, BindingKind.SAMPLER))))
        self.bindings = volumewgsl.texture_bindings(plan)
        self.pipelines: dict[tuple, Pipeline] = {}

    def pipeline(self, device: Device, target: NodeTarget, front_face: str) -> Pipeline:
        key = (target.color_format, target.depth_format, front_face, target.pick)
        found = self.pipelines.get(key)
        if found is None:
            # The back faces of the box: the march finds the box and the opaque surfaces itself, and the camera may be
            # inside the box.
            if target.pick:
                # The id and the depth of the first half opaque sample, which is also the pick's depth buffer value.
                state = PipelineState(cull=CullMode.FRONT, front_face=FrontFace(front_face),
                                      depth=DepthState(True, CompareFunction.LESS_EQUAL))
                entry = 'volume_pick_fragment'
            else:
                state = PipelineState(cull=CullMode.FRONT, front_face=FrontFace(front_face), blend=BLEND_ALPHA)
                entry = 'volume_fragment'
            found = self.pipelines[key] = device.create_pipeline(pipelines.description(
                state, shader=self.shader, vertex_entry='volume_vertex', fragment_entry=entry,
                vertex_layouts=(_BOX_LAYOUT,), bind_groups=(self.group,), color_format=target.color_format,
                depth_format=target.depth_format, extra_color_formats=target.extra_formats))
        return found


class _Held:
    """A texture on the device and the sampler that reads it, made from ``source`` and kept while the node's pixels are
    it.
    """

    def __init__(self, source: Any, texture: Texture, sampler: Sampler) -> None:
        self.source = source
        self.texture = texture
        self.sampler = sampler


class VolumeDrawer(NodeDrawer):
    """Draws a volume data node."""

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self._box = device.create_buffer(BufferUsage.VERTEX, data=volumemath.CUBE)
        self._programs: dict[tuple, _Program] = {}
        self._held: 'weakref.WeakKeyDictionary[Any, _Held]' = weakref.WeakKeyDictionary()
        self._groups: dict[tuple, BindGroup] = {}
        self._table_sampler: Optional[Sampler] = None
        self._no_depth: Optional[Texture] = None

    # -- textures -----------------------------------------------------------------------------
    def volume(self, texture: Any) -> Optional[_Held]:
        """The 3D texture of a volume texture node (its voxels, a segment or normal volume), or None before the node has
        pixels.
        """
        data = texture.volumeData()
        if data is None:
            return None
        held = self._held.get(texture)
        if held is None or held.source is not data:
            depth, height, width = data.shape[:3]
            state = framescene.sampler_state(texture, (width, height, depth))
            sampler = self.device.create_sampler(
                filter=state.filter, min_filter=state.filter, wrap=state.wrap_s, wrap_t=state.wrap_t,
                wrap_r=state.wrap_r or state.wrap_s)
            held = self._held[texture] = _Held(data, self.upload(data), sampler)
        return held

    def table(self, texture: Any) -> Optional[_Held]:
        """The 3D texture of a transfer function node, or None before it has pixels."""
        source = texture.volumeData() if hasattr(texture, 'volumeData') else getattr(texture, 'image', None)
        held = self._held.get(texture)
        if held is None or held.source is not source:
            pixels = volumestyles.transfer_table(texture)
            if pixels is None:
                return None
            if self._table_sampler is None:
                self._table_sampler = self.device.create_sampler(filter='linear', wrap='clamp')
            held = self._held[texture] = _Held(source, self.upload(pixels if pixels.ndim == 4 else pixels[None]),
                                               self._table_sampler)
        return held

    def upload(self, data: np.ndarray) -> Texture:
        """``(depth, height, width, channels)`` uint8 voxels as a 3D RGBA texture, a luminance volume as (L, L, L, 1).
        """
        rgba = np.stack([framescene.rgba_of(each) for each in data])
        depth, height, width = rgba.shape[:3]
        made = self.device.create_texture(width, height, TextureFormat.RGBA8_UNORM,
                                          TextureUsage.SAMPLED | TextureUsage.COPY_DST, depth=depth)
        for index in range(depth):
            made.write(rgba[index], layer=index)
        return made

    def stand_in(self) -> Texture:
        """A depth texture for a pass that does not hold the frame's depth, which the march does not read."""
        if self._no_depth is None:
            self._no_depth = self.device.create_texture(1, 1, TextureFormat.DEPTH24,
                                                        TextureUsage.SAMPLED | TextureUsage.RENDER)
        return self._no_depth

    def textures(self, plan: volumestyles.Plan) -> Optional[list[_Held]]:
        """The textures of the plan's slots in order, or None where one has no pixels yet."""
        found = []
        for slot in plan.textures:
            held = self.volume(slot.node) if slot.kind == 'volume' else self.table(slot.node)
            if held is None:
                return None
            found.append(held)
        return found

    # -- the draw -------------------------------------------------------------------------------
    def program(self, plan: volumestyles.Plan) -> _Program:
        found = self._programs.get(plan.signature)
        if found is None:
            if len(self._programs) >= _PROGRAMS_KEPT:
                self._programs.clear()
                self._groups.clear()
            found = self._programs[plan.signature] = _Program(self.device, plan)
        return found

    def block(self, program: _Program, plan: volumestyles.Plan, frame: NodeFrame, path: Any, model_view: np.ndarray,
              size: np.ndarray, voxels: tuple[int, int, int]) -> Optional[bytes]:
        """The bytes of one draw's block, or None where the camera or the volume's matrix cannot be inverted."""
        try:
            inverse = np.linalg.inv(model_view)
            unprojection = np.linalg.inv(frame.projection)
        except np.linalg.LinAlgError:
            return None
        values = program.values
        values.set('uClip', frame.clip)
        values.set('uTarget', [float(frame.size[0]), float(frame.window_height), 0.0, 0.0])
        values.set('uModelView', model_view)
        values.set('uProjection', frame.projection)
        values.set('uInverseModelView', inverse)
        values.set('uInverseProjection', unprojection)
        values.set('uDimensions', size)
        values.set('uVoxels', [float(each) for each in voxels])
        values.set('uViewport', [float(frame.origin[0]), float(frame.origin[1]), float(frame.size[0]),
                                 float(frame.size[1])])
        values.set('uHasSceneDepth', 0)
        values.set('uStep', volumemath.STEP)
        values.set('uMaxSteps', volumemath.MAX_STEPS)
        values.set('hdrOutput', int(frame.hdr))
        values.set('objectId', 0)
        values.set('uPickPass', 0)
        for name, value in plan.values().items():
            values.set(name, value)
        records = list(frame.lights)[:volumemath.MAX_LIGHTS] if plan.lights else []
        mask = int(frame.scopes.mask(path)) if frame.scopes is not None and records else 0
        lights = b''.join(record.pack() for record in records).ljust(volumemath.MAX_LIGHTS * volumewgsl.LIGHT_BYTES,
                                                                     b'\0')
        return (bytes(values.data) + nodedrawers.display_block(frame, scene_fog_only=True)
                + np.array([len(records), mask & 0xFFFFFFFF, 0, 0], np.uint32).tobytes() + lights)

    def group(self, program: _Program, pipeline: Pipeline, buffer: Buffer, voxels: _Held, depth: Texture,
              held: list[_Held]) -> BindGroup:
        key = (pipeline, buffer, voxels.texture, voxels.sampler, depth, *(each.texture for each in held),
               *(each.sampler for each in held))
        found = self._groups.get(key)
        if found is None:
            if len(self._groups) > 16:
                self._groups.clear()
            entries: list[Any] = [BufferBinding(0, buffer, size=program.layout.size + _TAIL_BYTES),
                                  TextureBinding(1, voxels.texture), SamplerBinding(2, voxels.sampler)]
            if program.scene_depth:
                entries.append(TextureBinding(3, depth))
            for (_name, texture, sampler), each in zip(program.bindings, held):
                entries.extend((TextureBinding(texture, each.texture), SamplerBinding(sampler, each.sampler)))
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, entries)
        return found

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        node = self.node
        if node.drawsNothing():
            return []
        plan = node.plan()
        if plan is None:
            return []
        voxels = self.volume(node.voxels)
        size = volumemath.box_size(tuple(node.dimensions))
        held = self.textures(plan)
        if voxels is None or size is None or held is None:
            return []
        model_view = np.asarray(path.transformMatrix(), dtype=np.float64) @ frame.model_view
        program = self.program(plan)
        depth, height, width = voxels.source.shape[:3]
        block = self.block(program, plan, frame, path, model_view, size, (width, height, depth))
        if block is None:
            return []
        program.ring.begin(frame.serial)
        buffer, offset = program.ring.add(block)
        flag = program.layout.offset('uHasSceneDepth')
        front = nodedrawers.front_face_of(model_view, frame)

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = program.pipeline(self.device, target, front)
            if target.depth is not None and program.scene_depth:
                # A pass that holds the frame's depth read-only, or the pick's, which samples it: the rays stop at the
                # opaque surfaces in it.
                buffer.write(_ONE, offset + flag)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self.group(program, pipeline, buffer, voxels, target.depth or self.stand_in(),
                                                 held), offsets=(offset,))
            encoder.set_vertex_buffer(0, self._box)
            encoder.draw(len(volumemath.CUBE))

        def pick(encoder: RenderPassEncoder, target: NodeTarget, ident: int) -> None:
            buffer.write(np.array([ident], np.uint32).tobytes(), offset + program.layout.offset('objectId'))
            record(encoder, target)

        return [NodeDraw(record, float(model_view[3, 2]), blended=True, reads_depth=True, pick=pick)]
