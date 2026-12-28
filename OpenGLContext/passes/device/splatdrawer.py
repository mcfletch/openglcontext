"""Gaussian splats on a render device: X3D's ``GaussianSplats``, sorted and blended.

The splats are packed once (:meth:`~OpenGLContext.scenegraph.gaussiansplats.GaussianSplats.splats`) and kept on the
device as two storage buffers of ``vec4``: three texels of geometry a splat and the spherical-harmonic coefficients, as
half floats widened to 32 bits as a GL texel fetch widens them.  Each draw is one instanced strip of four vertices, an
instance a splat, in a back-to-front order the node keeps for the view
(:class:`~OpenGLContext.scenegraph.splatmath.DepthOrder`, sorted again when the camera has moved far enough):
``shaders/slang/splats.slang`` projects the covariance to a screen-space ellipse, reads the colour along the view
direction and blends premultiplied colour over the frame, depth tested and not written.  A shadow map's draw keeps the
cores of the splats (opacity of one half) in the splats' own order.

Each draw of a frame has an order buffer of its own, so the draws of one frame that are sorted for different views do
not overwrite each other. A node whose ``pointerEvents`` is true is picked on its cores (``splat_pick_fragment``) as GL
picks it.  Where bloom is on the colour is written as the linear light the composite displays as it (``ld_untoned``, as
the GL vertex stage does).
"""
from __future__ import annotations

import itertools
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import nodedrawers, framescene
from OpenGLContext.passes.device.nodedrawers import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode, DepthState,
    Device, Pipeline, PrimitiveTopology, RenderPassEncoder, ShaderStages, VertexAttribute, VertexFormat,
    VertexLayout, VertexStep,
)
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph import splatmath
from OpenGLContext.scenegraph.gaussiansplats import PREMULTIPLIED, SORT_TOLERANCE

__all__ = ['SplatDrawer']

#: The bytes of ``Splats`` in ``splats.slang``: three matrices, two vectors and the display.
SPLAT_BYTES = 3 * 64 + 2 * 16 + nodedrawers.DISPLAY_BYTES
_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.STORAGE, ShaderStages.VERTEX),
    BindingLayout(2, BindingKind.STORAGE, ShaderStages.VERTEX),
)
_ORDER_LAYOUT = VertexLayout(4, (VertexAttribute(VertexFormat.UINT32, 0, 0),), step=VertexStep.INSTANCE)
_SHADOW_DEPTH = DepthState(True, CompareFunction.LESS, shadowmath.SHADOW_POLYGON_OFFSET_UNITS,
                           shadowmath.SHADOW_POLYGON_OFFSET_FACTOR)
#: Where the pick's id goes in the block: the third float of ``viewport``.
_ID_OFFSET = 3 * 64 + 8
#: The order buffers a node keeps, each for the view that last used it; a frame that draws more views makes another.
_ORDER_SLOTS = 4
_CLOCK = itertools.count()


class _Order:
    """One draw's instance order: a buffer of splat indices and the sort that made it."""

    def __init__(self, device: Device, count: int) -> None:
        self.buffer = device.create_buffer(BufferUsage.VERTEX | BufferUsage.COPY_SRC, size=max(4 * count, 4))
        self.keeper = splatmath.DepthOrder(SORT_TOLERANCE)
        #: The frame that last drew from it, and when (the order of use the oldest is recycled by).
        self.frame = -1
        self.used = -1


class SplatDrawer(NodeDrawer):
    """Draws a ``GaussianSplats`` node."""

    casts = True

    def __init__(self, device: Device, node: Any, shared: nodedrawers.SharedResources) -> None:
        super().__init__(device, node, shared)
        self.ring = UniformRing(device, SPLAT_BYTES)
        self._generation = -1
        self._count = 0
        self._geometry: Optional[Buffer] = None
        self._harmonics: Optional[Buffer] = None
        self._harmonic_texels = 0
        self._degree = 0
        self._orders: list[_Order] = []
        self._unordered: Optional[Buffer] = None
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: dict[tuple, BindGroup] = {}

    # -- the set ---------------------------------------------------------------------------
    def upload(self) -> Optional[splatmath.SplatSet]:
        """The packed set, on the device; None where the node has no splats to draw."""
        packed = self.node.splats()
        if not packed.count:
            return None
        if self._generation != self.node.generation:
            self._generation = self.node.generation
            self._harmonic_texels = packed.harmonic_rows().shape[1] // 4
            limit = int(self.device.storage_limit // 16)
            self._count = min(packed.count, limit // 3, limit // max(self._harmonic_texels, 1))
            geometry = np.ascontiguousarray(packed.geometry_rows()[:self._count], np.float32)
            harmonics = np.ascontiguousarray(packed.harmonic_rows()[:self._count].astype(np.float16).astype(np.float32))
            self._geometry = self.device.create_buffer(BufferUsage.STORAGE, data=geometry)
            self._harmonics = self.device.create_buffer(BufferUsage.STORAGE, data=harmonics)
            self._degree = packed.degree
            self._orders = []
            self._unordered = self.device.create_buffer(
                BufferUsage.VERTEX, data=np.arange(self._count, dtype=np.uint32)
            )
            self._groups = {}
        return cast(splatmath.SplatSet, packed)

    def order(self, packed: splatmath.SplatSet, modelview: np.ndarray, perspective: bool, frame: NodeFrame) -> _Order:
        """The order buffer whose sort is still good for the view, or the least recently used one not drawn from yet
        this frame, sorted again.
        """
        generation = (self.node.generation, self._count)
        for held in self._orders:
            if held.frame != frame.serial and held.keeper.holds(modelview, generation, perspective):
                held.frame, held.used = frame.serial, next(_CLOCK)
                return held
        free = [held for held in self._orders if held.frame != frame.serial]
        if len(self._orders) < _ORDER_SLOTS or not free:
            chosen = _Order(self.device, self._count)
            self._orders.append(chosen)
        else:
            chosen = min(free, key=lambda held: held.used)
        order, _sorted = chosen.keeper.update(packed.centres[:self._count], modelview, generation, perspective)
        if len(order):
            chosen.buffer.write(np.ascontiguousarray(order, np.uint32))
        chosen.frame, chosen.used = frame.serial, next(_CLOCK)
        return chosen

    # -- pipelines ---------------------------------------------------------------------------
    def pipeline(self, target: NodeTarget) -> Pipeline:
        key = (target.color_format, target.depth_format, target.shadow, target.pick)
        found = self._pipelines.get(key)
        if found is None:
            if target.pick:
                # The cores into the id and depth targets, nearest kept by the pick's depth buffer.
                state = PipelineState(topology=PrimitiveTopology.TRIANGLE_STRIP, cull=CullMode.NONE,
                                      depth=DepthState(True, CompareFunction.LESS_EQUAL))
                found = self.device.create_pipeline(pipelines.description(
                    state, program=slang.module_program(self.device, 'splats', vertex='splat_depth_vertex',
                                                        fragment='splat_pick_fragment'),
                    vertex_layouts=(_ORDER_LAYOUT,), bind_groups=(_GROUP,), color_format=target.color_format,
                    depth_format=target.depth_format, extra_color_formats=target.extra_formats))
            elif target.shadow:
                state = PipelineState(topology=PrimitiveTopology.TRIANGLE_STRIP, cull=CullMode.NONE,
                                      depth=_SHADOW_DEPTH)
                found = self.device.create_pipeline(pipelines.description(
                    state, program=slang.module_program(self.device, 'splats', vertex='splat_depth_vertex',
                                                        fragment='splat_depth_fragment'),
                    vertex_layouts=(_ORDER_LAYOUT,), bind_groups=(_GROUP,), color_format=None,
                    depth_format=target.depth_format))
            else:
                state = PipelineState(topology=PrimitiveTopology.TRIANGLE_STRIP, cull=CullMode.NONE,
                                      blend=PREMULTIPLIED,
                                      depth=DepthState(False, CompareFunction.LESS))
                found = self.device.create_pipeline(pipelines.description(
                    state, program=slang.module_program(self.device, 'splats', vertex='splat_vertex',
                                                        fragment='splat_fragment'),
                    vertex_layouts=(_ORDER_LAYOUT,), bind_groups=(_GROUP,), color_format=target.color_format,
                    depth_format=target.depth_format))
            self._pipelines[key] = found
        return found

    def group(self, pipeline: Pipeline, buffer: Buffer) -> BindGroup:
        key = (pipeline, buffer)
        found = self._groups.get(key)
        if found is None:
            assert self._geometry is not None and self._harmonics is not None
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, [
                BufferBinding(0, buffer, size=SPLAT_BYTES), BufferBinding(1, self._geometry),
                BufferBinding(2, self._harmonics)])
        return found

    # -- the draws -----------------------------------------------------------------------------
    def block(self, frame: NodeFrame, modelview: np.ndarray, clip: np.ndarray, viewport: tuple[float, float],
              flags: tuple[float, float]) -> bytes:
        turn = np.eye(4)
        turn[:3, :3] = splatmath.turn_of(np.asarray(modelview)[:3, :3].T)
        shading = np.array([self._degree, self._harmonic_texels, flags[0], flags[1]], np.float32)
        return (framescene.matrix_bytes(modelview) + framescene.matrix_bytes(clip) + framescene.matrix_bytes(turn)
                + np.array([viewport[0], viewport[1], 0.0, 0.0], np.float32).tobytes() + shading.tobytes()
                + nodedrawers.display_block(frame))

    def planned(self, frame: NodeFrame, path: Any, view: np.ndarray, clip: np.ndarray, projection: np.ndarray,
                size: Optional[int]) -> list[NodeDraw]:
        node = self.node
        if not getattr(node, 'drawn', True) or node.drawsNothing():
            return []
        packed = self.upload()
        if packed is None or not self._count:
            return []
        modelview = np.asarray(path.transformMatrix(), dtype=np.float64) @ view
        shadow = size is not None
        if shadow:
            instances = cast(Buffer, self._unordered)
            viewport = (float(size or 0), float(size or 0))
        else:
            instances = self.order(packed, modelview, bool(projection[3, 3] == 0.0), frame).buffer
            viewport = (float(frame.size[0]), float(frame.size[1]))
        self.ring.begin(frame.serial)
        buffer, offset = self.ring.add(self.block(
            frame, modelview, clip, viewport,
            (1.0 if node.colorSpace == 'LIN_REC709_DISPLAY' else 0.0, 1.0 if frame.hdr and not shadow else 0.0)))
        count = self._count

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = self.pipeline(target)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self.group(pipeline, buffer), offsets=(offset,))
            encoder.set_vertex_buffer(0, cast(Buffer, self._unordered) if target.pick else instances)
            encoder.draw(4, count)

        def pick(encoder: RenderPassEncoder, target: NodeTarget, ident: int) -> None:
            buffer.write(np.array([ident], np.float32).tobytes(), offset + _ID_OFFSET)
            record(encoder, target)

        return [NodeDraw(record, float(modelview[3, 2]), blended=not shadow,
                         pick=None if shadow or not node.pickable else pick)]

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        return self.planned(frame, path, frame.model_view, frame.clip, frame.projection, None)

    def shadow_key(self, path: Any) -> tuple[tuple, tuple]:
        return ((path.transformMatrix(),), (self.node.generation, bool(getattr(self.node, 'drawn', True))))

    def shadow_draws(self, frame: NodeFrame, path: Any, view: np.ndarray, clip: np.ndarray,
                     size: int) -> list[NodeDraw]:
        # A shadow map's projection is read for its focal lengths and kind: the clip form has x, y and w of the
        # projection.
        return self.planned(frame, path, view, clip, clip, size)
