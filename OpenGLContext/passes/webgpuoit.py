"""Order-independent transparency on WebGPU: the targets of weighted blended surfaces and their composite.

:mod:`OpenGLContext.passes.oit` describes the method for GL.  A run of transparent surfaces is drawn
into two float targets, depth-tested against the frame's opaque depth: the first adds each fragment's
colour times its opacity ``a`` and its weight ``w`` and keeps the product of ``1 - a`` in its alpha, the
second adds ``a * w``.  The composite lays ``(1 - product) * sum(c a w) / sum(a w)`` over the frame.  The
weight is ``fragment_weighted`` of ``shaders/pbr_lit.wgsl`` and the composite ``shaders/oit.wgsl``.
"""
from __future__ import annotations

import os
from typing import Optional

from OpenGLContext.passes.shadersource import SHADER_DIR
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.render.state import PipelineState
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BlendFactor, BlendOperation, BlendState, ShaderStages, TextureFormat, TextureUsage,
)
from OpenGLContext.renderapi import rhi

__all__ = ['ACCUMULATED_FORMAT', 'ACCUMULATE_BLEND', 'COMPOSE_BLEND', 'Targets', 'WEIGHT_FORMAT', 'runs_of']

#: The first target holds the weighted colour and the coverage; the second the sum of the weights.
ACCUMULATED_FORMAT = TextureFormat.RGBA16_FLOAT
WEIGHT_FORMAT = TextureFormat.R16_FLOAT
#: A fragment adds its colour and weight, and takes the product of what its opacity lets through in alpha.
ACCUMULATE_BLEND = BlendState(BlendFactor.ONE, BlendFactor.ONE, BlendOperation.ADD, BlendFactor.ZERO, BlendFactor.ONE_MINUS_SRC_ALPHA)
#: The composite is premultiplied: its colour is already times its coverage.
COMPOSE_BLEND = BlendState(BlendFactor.ONE, BlendFactor.ONE_MINUS_SRC_ALPHA, BlendOperation.ADD, BlendFactor.ONE, BlendFactor.ONE_MINUS_SRC_ALPHA)
#: What the targets start as: nothing added, and all of the light let through.
CLEAR = (0.0, 0.0, 0.0, 1.0)

_SHADER: Optional[str] = None


def shader_source() -> str:
    """The WGSL of the composite, read once."""
    global _SHADER
    if _SHADER is None:
        with open(os.path.join(SHADER_DIR, 'oit.wgsl'), encoding='utf-8') as handle:
            _SHADER = handle.read()
    return _SHADER


def runs_of(weighted: list[bool]) -> list[tuple[bool, int, int]]:
    """``(weighted, first, end)`` for each run of equal flags in ``weighted``, in order.

    The transparent draws, farthest first, as the runs the GL pass draws: a run of weighted draws goes
    through the targets and a run of draws that blend in order (text) is drawn over the frame, so a
    surface behind the text is still drawn behind it.
    """
    runs: list[tuple[bool, int, int]] = []
    for index, flag in enumerate(weighted):
        if runs and runs[-1][0] == flag:
            runs[-1] = (flag, runs[-1][1], index + 1)
        else:
            runs.append((flag, index, index + 1))
    return runs


class Targets:
    """The two targets of a frame's size and the composite over the frame's colour target."""

    GROUP = (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.TEXTURE, ShaderStages.FRAGMENT))

    def __init__(self, device: rhi.Device, width: int, height: int) -> None:
        usage = (TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
                 | TextureUsage.COPY_DST)
        self.device = device
        self.size = (width, height)
        self.accumulated = device.create_texture(width, height, ACCUMULATED_FORMAT, usage)
        self.weights = device.create_texture(width, height, WEIGHT_FORMAT, usage)
        self._pipelines: dict[TextureFormat, rhi.Pipeline] = {}
        self._group: Optional[rhi.BindGroup] = None

    def pipeline(self, color_format: TextureFormat) -> rhi.Pipeline:
        """The composite into a colour target of ``color_format``."""
        if color_format not in self._pipelines:
            self._pipelines[color_format] = self.device.create_pipeline(pipelines.description(
                PipelineState(blend=COMPOSE_BLEND), shader=shader_source(), vertex_entry='screen_vertex', fragment_entry='compose_fragment',
                bind_groups=(self.GROUP,), color_format=color_format))
        return self._pipelines[color_format]

    def compose(self, frame: rhi.Frame, color: rhi.Texture, layer: int = 0) -> None:
        """Lay the targets over ``color``, or over its layer ``layer`` (a face of a cube), which keeps what it holds."""
        pipeline = self.pipeline(color.format)
        if self._group is None:
            self._group = self.device.create_bind_group(pipeline, 0, [
                rhi.TextureBinding(0, self.accumulated), rhi.TextureBinding(1, self.weights)])
        with frame.render_pass(color, None, clear=None, color_layer=layer) as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self._group)
            encoder.draw(3)
