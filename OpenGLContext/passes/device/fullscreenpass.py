"""A pass over every texel of a target: the building block of the screen-space and ray passes.

A :class:`ScreenPass` is one fragment entry of a Slang module (:mod:`OpenGLContext.render.slang`) that reads a list of
textures and a block of numbers and writes one or more textures of one size. Its module includes
``shaders/slang/_fullscreen.slang``, whose ``screen_vertex`` covers the target with one triangle.

A :class:`ComputeScreenPass` is the same with a compute entry, which writes the textures itself, a thread a texel in
groups of :data:`GROUP_SIZE` by :data:`GROUP_SIZE` (``shaders/slang/_screen_compute.slang``).  The passes that trace
rays are these: RADV keeps the traversal stack of a compute shader's ray query in the group's shared memory, which
traces the same rays in less time than a fragment shader's.

The textures are read texel by texel (``Load``), so a colour input binds as an unfilterable float texture and a depth
input as a depth texture; an input that is sampled binds as a filterable one beside the pass's sampler.
"""
from __future__ import annotations

import dataclasses
import weakref
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext.backends.common import pipelines
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device,
    Frame, Pipeline,
    Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat,
)
from OpenGLContext.render.state import PipelineState

__all__ = ['COLOUR', 'DEPTH', 'GROUP_SIZE', 'SAMPLED', 'ComputeScreenPass', 'ScreenPass']

#: What an input is read as: a colour texel by texel, a depth texel by texel, or a colour by the pass's sampler.
COLOUR = BindingKind.TEXTURE_UNFILTERABLE
DEPTH = BindingKind.DEPTH_TEXTURE
SAMPLED = BindingKind.TEXTURE

#: The texels across and down a thread group of a :class:`ComputeScreenPass` (``SCREEN_THREADS`` of
#: ``_screen_compute.slang``).
GROUP_SIZE = 8

#: The bind groups a pass keeps for the textures it was last given.
_KEPT_GROUPS = 8
#: The uniform blocks a pass takes turns writing, a frame at a time: one more than the frames a device keeps in flight.
_BLOCKS = 3


def _NO_FRAME() -> None:
    """The frame of a pass that has not run."""
    return None


class _Pass:
    """What :class:`ScreenPass` and :class:`ComputeScreenPass` share: the uniform blocks taken in turn and the inputs'
    bind groups.
    """

    _pipeline: Pipeline

    def __init__(self, device: Device, inputs: Sequence[BindingKind], block_bytes: int, filter: Optional[str],
                 stages: ShaderStages) -> None:
        self._device = device
        self._input_layout = tuple(BindingLayout(index, kind, stages) for index, kind in enumerate(inputs))
        self._sampler: Optional[Sampler] = None
        if filter is not None:
            self._input_layout += (BindingLayout(len(inputs), BindingKind.SAMPLER, stages),)
            self._sampler = device.create_sampler(filter=filter, wrap='clamp')
        self._sampler_index = len(inputs)
        self._block_bytes = block_bytes
        # A block is written into a buffer of a frame that has run, which takes no copy through a staging buffer: the
        # runs take turns.
        self._buffers = [device.create_buffer(BufferUsage.UNIFORM, size=block_bytes) for _ in range(_BLOCKS)]
        self._turn = 0
        #: The frame the last run was recorded in: the runs of one frame write one block.
        self._frame: Any = _NO_FRAME
        self._groups: dict[tuple[Texture, ...], BindGroup] = {}

    def group(self, entries: Sequence[Any]) -> BindGroup:
        """The bind group of ``entries`` for the pass's ``further`` layout."""
        return self._device.create_bind_group(self._pipeline, 2, entries)

    def _write_block(self, frame: Frame, block: bytes) -> int:
        """Write ``block`` into this frame's uniform buffer; which of the buffers that is."""
        assert len(block) == self._block_bytes, 'the block is %d bytes' % self._block_bytes
        if self._frame() is not frame:
            self._frame, self._turn = weakref.ref(frame), (self._turn + 1) % _BLOCKS
        self._buffers[self._turn].write(block)
        return self._turn

    def _inputs(self, inputs: Sequence[Texture]) -> BindGroup:
        """The bind group of the textures the pass reads, group 1."""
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
        return images

    def release(self) -> None:
        """Forget the bind groups, which hold the textures they were made for."""
        self._groups.clear()


class ScreenPass(_Pass):
    """One full-screen draw: ``entry`` of the Slang module ``module`` over ``inputs`` into textures of ``formats``.

    The uniform block is group 0, binding 0; the inputs are group 1 from binding 0 in the order given, and the sampler
    where one is asked for follows them. ``further`` is the layout of a group 2 the caller binds (:meth:`group`), for
    what is not a texture of this kind. The block is written when the pass is run, so a pass is run once a frame.
    """

    def __init__(self, device: Device, module: str, entry: str, formats: Sequence[TextureFormat],
                 inputs: Sequence[BindingKind],
                 block_bytes: int, filter: Optional[str] = None, further: Sequence[BindingLayout] = ()) -> None:
        super().__init__(device, inputs, block_bytes, filter, ShaderStages.FRAGMENT)
        self._pipeline = device.create_pipeline(pipelines.description(
            PipelineState(), program=slang.module_program(device, module, vertex='screen_vertex', fragment=entry),
            bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),), self._input_layout,
                         *((tuple(further),) if further else ())),
            color_format=formats[0], extra_color_formats=tuple(formats[1:])))
        self._blocks: list[tuple[Buffer, BindGroup]] = [
            (buffer, device.create_bind_group(self._pipeline, 0, [BufferBinding(0, buffer, size=block_bytes)]))
            for buffer in self._buffers]

    def run(self, frame: Frame, outputs: Sequence[Texture], block: bytes, inputs: Sequence[Texture],
            clear: Sequence[float] = (0.0, 0.0, 0.0, 1.0), further: Optional[BindGroup] = None) -> None:
        """Record the draw into ``frame``: ``block`` is the uniform block, ``outputs`` are cleared to ``clear`` and then
        drawn over.

        A pass run again in one frame writes the block it wrote, so the draws of the frame read the last.
        """
        block_group = self._blocks[self._write_block(frame, block)][1]
        images = self._inputs(inputs)
        with begin_pass(frame, outputs[0], None, clear=clear, extra_colors=tuple(outputs[1:])) as encoder:
            encoder.set_pipeline(self._pipeline)
            encoder.set_bind_group(0, block_group)
            encoder.set_bind_group(1, images)
            if further is not None:
                encoder.set_bind_group(2, further)
            encoder.draw(3)


class ComputeScreenPass(_Pass):
    """``entry`` of the Slang module ``module``, a compute shader, run once for each texel of the ``outputs`` textures
    it writes.

    The uniform block is group 0, binding 0 and the textures written are bindings 1 on of the same group, each of
    :attr:`~OpenGLContext.render.device.TextureUsage.STORAGE`; the inputs and ``further`` are groups 1 and 2, as
    :class:`ScreenPass` has them, visible to the compute stage whatever ``further`` says.  Every texel of the outputs is
    the shader's to write: nothing is cleared.  Compute passes are a Vulkan device's.
    """

    def __init__(self, device: Device, module: str, entry: str, outputs: int, inputs: Sequence[BindingKind],
                 block_bytes: int, filter: Optional[str] = None, further: Sequence[BindingLayout] = ()) -> None:
        super().__init__(device, inputs, block_bytes, filter, ShaderStages.COMPUTE)
        first = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.COMPUTE),
                 *(BindingLayout(1 + number, BindingKind.STORAGE_TEXTURE, ShaderStages.COMPUTE)
                   for number in range(outputs)))
        compute = tuple(dataclasses.replace(slot, visibility=ShaderStages.COMPUTE) for slot in further)
        self._pipeline = device.create_compute_pipeline(ComputePipelineDescription(
            slang.module_program(device, module, compute=entry),
            (first, self._input_layout, *((compute,) if compute else ()))))
        self._targets: dict[tuple[Any, ...], BindGroup] = {}

    def run(self, frame: Frame, outputs: Sequence[Texture], block: bytes, inputs: Sequence[Texture],
            further: Optional[BindGroup] = None, threads: Optional[tuple[int, int]] = None) -> None:
        """Record the dispatch into ``frame``: ``block`` is the uniform block, and ``outputs``, of one size, are
        written.

        ``threads`` is the threads across and down, one a texel of the outputs where it is None; an entry that writes
        several texels a thread is run with fewer.  A pass run again in one frame writes the block it wrote, so the
        dispatches of the frame read the last.
        """
        turn = self._write_block(frame, block)
        key = (turn, *outputs)
        targets = self._targets.get(key)
        if targets is None:
            if len(self._targets) >= _KEPT_GROUPS:
                self._targets.clear()
            targets = self._targets[key] = self._device.create_bind_group(self._pipeline, 0, [
                BufferBinding(0, self._buffers[turn], size=self._block_bytes),
                *(TextureBinding(1 + number, texture) for number, texture in enumerate(outputs))])
        images = self._inputs(inputs)
        with frame.compute_pass(writes=outputs) as encoder:
            encoder.set_pipeline(self._pipeline)
            encoder.set_bind_group(0, targets)
            encoder.set_bind_group(1, images)
            if further is not None:
                encoder.set_bind_group(2, further)
            across, down = threads if threads is not None else (outputs[0].width, outputs[0].height)
            encoder.dispatch((across + GROUP_SIZE - 1) // GROUP_SIZE, (down + GROUP_SIZE - 1) // GROUP_SIZE, 1)

    def release(self) -> None:
        super().release()
        self._targets.clear()
