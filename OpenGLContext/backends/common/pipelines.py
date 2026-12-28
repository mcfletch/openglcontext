"""Pipeline descriptions of a render device, made from the shared pipeline state.

A pass names the fixed-function state of a draw as a :class:`~OpenGLContext.render.state.PipelineState`,
the value every backend's pass uses, and :func:`description` turns it with the shader, vertex layouts
and attachment formats into the :class:`~OpenGLContext.render.device.PipelineDescription` the device
makes a pipeline from.  The device has no colour write mask or stencil state, so a state that
asks for either raises :class:`~OpenGLContext.render.device.DeviceUnavailable`.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Optional

from OpenGLContext.render.device import (
    BindingLayout, CompareFunction, DepthState, DeviceUnavailable, PipelineDescription, PrimitiveTopology, Program, SourceProgram,
    TextureFormat, VertexLayout,
)
from OpenGLContext.render.state import ColorMask, PipelineState

__all__ = ['OVERWRITE_DEPTH', 'description']

#: What a device's pipeline draws: GL's line loop, triangle fan and patches are not among them.
_TOPOLOGIES = frozenset((
    PrimitiveTopology.POINT_LIST, PrimitiveTopology.LINE_LIST, PrimitiveTopology.LINE_STRIP,
    PrimitiveTopology.TRIANGLE_LIST, PrimitiveTopology.TRIANGLE_STRIP))

#: A full-screen draw that writes its own depth wherever it covers: a fill or a depth reset.
OVERWRITE_DEPTH = PipelineState(depth=DepthState(True, CompareFunction.ALWAYS))


def description(
    state: PipelineState, *, shader: str = '', vertex_entry: str = '', fragment_entry: Optional[str] = None,
    program: Optional[Program] = None,
    vertex_layouts: Sequence[VertexLayout] = (), bind_groups: Sequence[Sequence[BindingLayout]] = (),
    color_format: Optional[TextureFormat] = TextureFormat.RGBA8_UNORM, depth_format: Optional[TextureFormat] = None,
    extra_color_formats: Sequence[TextureFormat] = (), constants: Optional[Mapping[str, float]] = None, label: str = '',
) -> PipelineDescription:
    """The pipeline of ``state`` with ``program``, or the entry points of the WGSL ``shader``, drawing into the formats given.

    ``color_format`` None is a depth-only pass.  A state with a depth test and no ``depth_format`` has
    no depth buffer to test against, and the device ignores it; a pass with a depth buffer and a state with no depth test
    neither tests nor writes it.
    """
    if state.topology not in _TOPOLOGIES:
        raise DeviceUnavailable('a render device has no %s topology' % (state.topology.value,))
    if state.color_mask is not ColorMask.ALL or state.attachment_masks:
        raise DeviceUnavailable('a render device writes every colour channel')
    if state.stencil is not None:
        raise DeviceUnavailable('a render device has no stencil state')
    if depth_format is None and state.depth is not None:
        state = state.but(depth=None)
    made = state.pipeline(
        program if program is not None else SourceProgram.of(shader, vertex_entry, fragment_entry, label=label),
        vertex_layouts, bind_groups,
        () if color_format is None else (color_format, *extra_color_formats), depth_format)
    return dataclasses.replace(made, constants=dict(constants)) if constants else made
