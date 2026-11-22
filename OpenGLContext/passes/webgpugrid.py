"""The grid of a view on WebGPU: :class:`~OpenGLContext.multiview.grid.Grid`, ruled to each view of a window of several.

The lines are the node's own (:meth:`~OpenGLContext.multiview.grid.Grid.linesFor` and ``vertices``: world-space segments with a colour at each end,
the heavy lines in their own), worked out for the view of the part being drawn, and drawn as one list of lines under the part's camera, depth tested
and written, in the order of the opaque shapes.  ``shaders/grid.wgsl`` fogs and displays their colours as the GL line program does.  A frame with no
view, or a view whose style asks for no grid, draws nothing.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.passes import webgpunodes, webgpuscene
from OpenGLContext.passes.shadersource import wgsl_source
from OpenGLContext.passes.webgpunodes import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render.device import CompareFunction, DepthState, PrimitiveTopology
from OpenGLContext.render.state import PipelineState
from OpenGLContext.renderapi import rhi

__all__ = ['GridDrawer']

#: The bytes of ``GridBlock`` in ``grid.wgsl``: the model-view, the clip matrix and the display.
GRID_BYTES = 2 * 64 + webgpunodes.DISPLAY_BYTES
_GROUP = (rhi.BindingLayout(0, 'uniform', 'both', dynamic=True),)
#: A vertex: a position and a colour.
_LAYOUT = rhi.VertexLayout(24, (rhi.VertexAttribute('float32x3', 0, 0), rhi.VertexAttribute('float32x3', 12, 1)))
#: The fog of a frame whose scene binds none: the lines are not hazed.
_NO_FOG = (0, 0.0, (0.0, 0.0, 0.0))

_SHADER: Optional[str] = None


def shader_source() -> str:
    """The WGSL of the grid, read once."""
    global _SHADER
    if _SHADER is None:
        _SHADER = wgsl_source('layer_display.wgsl', 'grid.wgsl')
    return _SHADER


class GridDrawer(NodeDrawer):
    """Draws a ``Grid`` node in the views whose style asks for one."""

    def __init__(self, device: rhi.Device, node: Any, shared: webgpunodes.SharedResources) -> None:
        super().__init__(device, node, shared)
        self.ring = UniformRing(device, GRID_BYTES)
        self.vertices = webgpunodes.VertexRing(device)
        self._pipelines: dict[tuple, rhi.Pipeline] = {}
        self._groups: dict[tuple, rhi.BindGroup] = {}

    def pipeline(self, target: NodeTarget) -> rhi.Pipeline:
        key = (target.color_format, target.depth_format)
        found = self._pipelines.get(key)
        if found is None:
            state = PipelineState(topology=PrimitiveTopology.LINE_LIST, depth=DepthState(True, CompareFunction.LESS))
            found = self._pipelines[key] = self.device.create_pipeline(pipelines.description(
                state, shader=shader_source(), vertex_entry='grid_vertex', fragment_entry='grid_fragment', vertex_layouts=(_LAYOUT,),
                bind_groups=(_GROUP,), color_format=target.color_format, depth_format=target.depth_format))
        return found

    def group(self, pipeline: rhi.Pipeline, buffer: rhi.Buffer) -> rhi.BindGroup:
        key = (pipeline, buffer)
        found = self._groups.get(key)
        if found is None:
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, [rhi.BufferBinding(0, buffer, size=GRID_BYTES)])
        return found

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        found = self.node.linesFor(frame.view)
        if found is None or not found.segments:
            return []
        rows = self.node.vertices(found)
        buffer, first = self.vertices.add(frame.serial, rows)
        shown = webgpunodes.NodeFrame(**{**frame.__dict__, 'fog': frame.fog if frame.fog_bound else _NO_FOG})
        self.ring.begin(frame.serial)
        block, offset = self.ring.add(webgpuscene.matrix_bytes(frame.model_view) + webgpuscene.matrix_bytes(frame.clip) + webgpunodes.display_block(shown))
        count = len(rows)

        def record(encoder: rhi.RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = self.pipeline(target)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self.group(pipeline, block), offsets=(offset,))
            encoder.set_vertex_buffer(0, buffer)
            encoder.draw(count, 1, 0, first_vertex=first)

        return [NodeDraw(record, 0.0)]
