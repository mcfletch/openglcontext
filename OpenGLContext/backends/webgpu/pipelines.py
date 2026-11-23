"""WebGPU pipeline descriptions made from the shared pipeline state.

A pass names the fixed-function state of a draw as a :class:`~OpenGLContext.render.state.PipelineState`,
the value every backend's pass uses, and :func:`description` turns it with the shader, vertex layouts
and attachment formats into the :class:`~OpenGLContext.renderapi.rhi.PipelineDescription` the device
makes a pipeline from.  The device's description has no colour write mask or stencil state yet, so a state that
asks for either raises :class:`~OpenGLContext.render.device.DeviceUnavailable`.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Optional

from OpenGLContext.render.device import BlendState, CompareFunction, DepthState, DeviceUnavailable, PrimitiveTopology
from OpenGLContext.render.state import ColorMask, PipelineState
from OpenGLContext.renderapi import rhi

__all__ = ['OVERWRITE_DEPTH', 'blend_of', 'depth_of', 'description']

#: What WebGPU's primitive state has: GL's line loop, triangle fan and patches are not among them.
_TOPOLOGIES = frozenset((
    PrimitiveTopology.POINT_LIST, PrimitiveTopology.LINE_LIST, PrimitiveTopology.LINE_STRIP,
    PrimitiveTopology.TRIANGLE_LIST, PrimitiveTopology.TRIANGLE_STRIP))

#: A full-screen draw that writes its own depth wherever it covers: a fill or a depth reset.
OVERWRITE_DEPTH = PipelineState(depth=DepthState(True, CompareFunction.ALWAYS))


def blend_of(blend: BlendState) -> rhi.BlendState:
    """The device's blend of ``blend``; its colour and alpha channels use one operation, so ``DeviceUnavailable`` for two."""
    if blend.alpha_operation is not blend.operation:
        raise DeviceUnavailable('the WebGPU device blends colour and alpha with one operation')
    return rhi.BlendState(blend.source.value, blend.destination.value, blend.operation.value,
                          blend.alpha_source.value, blend.alpha_destination.value)


def depth_of(depth: Optional[DepthState]) -> rhi.DepthState:
    """The device's depth state of ``depth``: no test and no writes for None, the bias as whole steps of the format."""
    if depth is None:
        return rhi.DepthState(write=False, compare='always')
    return rhi.DepthState(depth.write, depth.compare.value, int(depth.bias), depth.slope_bias)


def description(
    state: PipelineState, *, shader: str, vertex_entry: str, fragment_entry: Optional[str],
    vertex_layouts: Sequence[rhi.VertexLayout] = (), bind_groups: Sequence[Sequence[rhi.BindingLayout]] = (),
    color_format: Optional[str] = 'rgba8unorm', depth_format: Optional[str] = None,
    extra_color_formats: Sequence[str] = (), constants: Optional[Mapping[str, float]] = None, label: str = '',
) -> rhi.PipelineDescription:
    """The pipeline of ``state`` with the entry points of ``shader``, drawing into the formats given.

    ``color_format`` None is a depth-only pass.  A state with a depth test and no ``depth_format`` has
    no depth buffer to test against, and the device ignores it.
    """
    if state.topology not in _TOPOLOGIES:
        raise DeviceUnavailable('WebGPU has no %s topology' % (state.topology.value,))
    if state.color_mask is not ColorMask.ALL or state.attachment_masks:
        raise DeviceUnavailable('the WebGPU device writes every colour channel')
    if state.stencil is not None:
        raise DeviceUnavailable('the WebGPU device has no stencil state')
    return rhi.PipelineDescription(
        shader=shader, vertex_entry=vertex_entry, fragment_entry=fragment_entry, vertex_layouts=vertex_layouts,
        bind_groups=bind_groups, topology=state.topology.value, cull=state.cull.value, front_face=state.front_face.value,
        blend=None if state.blend is None else blend_of(state.blend), depth=depth_of(state.depth),
        color_format=color_format, depth_format=depth_format, extra_color_formats=extra_color_formats,
        constants=constants or {}, label=label)
