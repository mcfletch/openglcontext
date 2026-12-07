"""A full-screen draw on a device: the building block of the screen-space passes.

A :class:`ScreenPass` is one fragment entry of a Slang module (:mod:`OpenGLContext.render.slang`) that reads a list of textures and a block
of numbers and writes one or more textures of one size. Its module includes ``shaders/slang/_fullscreen.slang``, whose ``screen_vertex``
covers the target with one triangle.
The textures are read texel by texel (``Load``), so a colour input binds as an unfilterable float texture and a depth input as
a depth texture; an input that is sampled binds as a filterable one beside the pass's sampler.
"""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Pipeline, Sampler, SamplerBinding,
    ShaderStages, Texture, TextureBinding, TextureFormat,
)
from OpenGLContext.render.state import PipelineState

__all__ = ['COLOUR', 'DEPTH', 'SAMPLED', 'ScreenPass']

#: What an input is read as: a colour texel by texel, a depth texel by texel, or a colour by the pass's sampler.
COLOUR = BindingKind.TEXTURE_UNFILTERABLE
DEPTH = BindingKind.DEPTH_TEXTURE
SAMPLED = BindingKind.TEXTURE

#: The bind groups a pass keeps for the textures it was last given.
_KEPT_GROUPS = 8
#: The uniform blocks a pass takes turns writing, a frame at a time: one more than the frames a device keeps in flight.
_BLOCKS = 3


def _NO_FRAME() -> None:
    """The frame of a pass that has not run."""
    return None


class ScreenPass:
    """One full-screen draw: ``entry`` of the Slang module ``module`` over ``inputs`` into textures of ``formats``.

    The uniform block is group 0, binding 0; the inputs are group 1 from binding 0 in the order given, and the sampler where one
    is asked for follows them. ``further`` is the layout of a group 2 the caller binds (:meth:`group`), for what is not a
    texture of this kind. The block is written when the pass is run, so a pass is run once a frame.
    """

    def __init__(self, device: Device, module: str, entry: str, formats: Sequence[TextureFormat], inputs: Sequence[BindingKind],
                 block_bytes: int, filter: Optional[str] = None, further: Sequence[BindingLayout] = ()) -> None:
        self._device = device
        group = tuple(BindingLayout(index, kind, ShaderStages.FRAGMENT) for index, kind in enumerate(inputs))
        self._sampler: Optional[Sampler] = None
        if filter is not None:
            group += (BindingLayout(len(inputs), BindingKind.SAMPLER, ShaderStages.FRAGMENT),)
            self._sampler = device.create_sampler(filter=filter, wrap='clamp')
        self._sampler_index = len(inputs)
        self._pipeline: Pipeline = device.create_pipeline(pipelines.description(
            PipelineState(), program=slang.module_program(device, module, vertex='screen_vertex', fragment=entry),
            bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),), group,
                         *((tuple(further),) if further else ())),
            color_format=formats[0], extra_color_formats=tuple(formats[1:])))
        self._block_bytes = block_bytes
        # A block is written into a buffer of a frame that has run, which takes no copy through a staging buffer: the runs take turns.
        self._blocks: list[tuple[Buffer, BindGroup]] = []
        for _ in range(_BLOCKS):
            buffer = device.create_buffer(BufferUsage.UNIFORM, size=block_bytes)
            self._blocks.append((buffer, device.create_bind_group(self._pipeline, 0, [BufferBinding(0, buffer, size=block_bytes)])))
        self._turn = 0
        #: The frame the last run was recorded in: the runs of one frame write one block.
        self._frame: Any = _NO_FRAME
        self._groups: dict[tuple[Texture, ...], BindGroup] = {}

    def group(self, entries: Sequence[Any]) -> BindGroup:
        """The bind group of ``entries`` for the pass's ``further`` layout."""
        return self._device.create_bind_group(self._pipeline, 2, entries)

    def run(self, frame: Frame, outputs: Sequence[Texture], block: bytes, inputs: Sequence[Texture],
            clear: Sequence[float] = (0.0, 0.0, 0.0, 1.0), further: Optional[BindGroup] = None) -> None:
        """Record the draw into ``frame``: ``block`` is the uniform block, ``outputs`` are cleared to ``clear`` and then drawn over.

        A pass run again in one frame writes the block it wrote, so the draws of the frame read the last.
        """
        assert len(block) == self._block_bytes, 'the block is %d bytes' % self._block_bytes
        if self._frame() is not frame:
            self._frame, self._turn = weakref.ref(frame), (self._turn + 1) % _BLOCKS
        buffer, block_group = self._blocks[self._turn]
        buffer.write(block)
        key = tuple(inputs)
        images = self._groups.get(key)
        if images is None:
            if len(self._groups) >= _KEPT_GROUPS:
                self._groups.clear()
            entries: list[BufferBinding | TextureBinding | SamplerBinding] = [
                TextureBinding(index, texture) for index, texture in enumerate(inputs)]
            if self._sampler is not None:
                entries.append(SamplerBinding(self._sampler_index, self._sampler))
            images = self._groups[key] = self._device.create_bind_group(self._pipeline, 1, entries)
        with begin_pass(frame, outputs[0], None, clear=clear, extra_colors=tuple(outputs[1:])) as encoder:
            encoder.set_pipeline(self._pipeline)
            encoder.set_bind_group(0, block_group)
            encoder.set_bind_group(1, images)
            if further is not None:
                encoder.set_bind_group(2, further)
            encoder.draw(3)

    def release(self) -> None:
        """Forget the bind groups, which hold the textures they were made for."""
        self._groups.clear()
