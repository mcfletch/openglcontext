"""Which lights shade each 2 by 2 pixels of a view, chosen once for the block after the prepass.

A pixel that more lights reach than the definition's ``lights.sampleFrom`` is shaded by a selection of them
(``shaders/slang/_light_select.slang``): the strongest few that have no ray of their own, a few chosen among the rest by
their strength, each standing for its share of the rest, and the rest's irradiance as diffuse light.
 :class:`LightSelect` records the compute pass (``shaders/slang/light_select.slang``) that makes each block's record, a
run of :data:`RECORD_WORDS` words of a storage buffer that the lit surface and the sampled shadow pass read.  The
block's strengths come from its corner pixel with the triangle's normal and no material, so the pass is made once for
four pixels however many lights the tile lists hold.

:func:`blocks_of` and :func:`record_offset` are the arithmetic of the record's place; the words are named in
``shaders/slang/_select_records.slang``.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device,
    Frame, Pipeline,
    ShaderStages, Texture, TextureBinding,
)

__all__ = ['GROUP_SIZE', 'RECORD_BYTES', 'RECORD_WORDS', 'SELECT_PICKS', 'SELECT_TOP', 'Alternation', 'LightSelect',
           'blocks_of', 'record_offset']

#: The words of a block's record, and its bytes.
RECORD_WORDS = 48
RECORD_BYTES = 4 * RECORD_WORDS
#: The lights a block's record names to be shaded as they are, and those chosen among the rest (``SELECT_TOP`` and
#: ``SELECT_PICKS`` of ``_light_select.slang``).
SELECT_TOP = 8
SELECT_PICKS = 4
#: The blocks across and down a work group of the pass covers.
GROUP_SIZE = 8
#: The bytes of the pass's ``SelectView`` block: a matrix and a vector.
_VIEW_BYTES = 64 + 16
#: The bytes of the ray block's first vector, which the pass reads the lights with a ray of their own from.
_CASTING_BYTES = 16
_COMPUTE = ShaderStages.COMPUTE
_VIEW = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE), BindingLayout(1, BindingKind.STORAGE_READ_WRITE, _COMPUTE))
_LIGHTS = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE), BindingLayout(1, BindingKind.UNIFORM, _COMPUTE),
           BindingLayout(2, BindingKind.STORAGE, _COMPUTE), BindingLayout(3, BindingKind.STORAGE, _COMPUTE))
_DEPTH = (BindingLayout(0, BindingKind.DEPTH_TEXTURE, _COMPUTE),)


def blocks_of(size: tuple[int, int]) -> tuple[int, int]:
    """The blocks across and down of a view of ``size`` pixels: one for each 2 by 2 of them."""
    return (max(1, (size[0] + 1) // 2), max(1, (size[1] + 1) // 2))


def record_offset(column: int, row: int, across: int) -> int:
    """The index in the record buffer of the first word of block ``(column, row)`` of a view ``across`` blocks wide,
    rows from the top.
    """
    return (row * across + column) * RECORD_WORDS


class Alternation:
    """Which blocks of a view each frame chooses lights for with ``lights.sampleShare`` 2: one half of a checkerboard
    and then the other, while the records are made of the same thing, the blocks passed over keeping the record the
    frame before made."""

    def __init__(self) -> None:
        self._filled: Optional[tuple[Any, ...]] = None
        self._half = 0

    def next(self, share: int, filling: tuple[Any, ...]) -> int:
        """What this frame chooses for: 0 every block, 1 or 2 that half of them.  ``filling`` is what the records are
        made of: the buffer, the view's size and the number of lights, whose indices a record holds.  Where it is not
        the last frame's, every block is chosen."""
        same = filling == self._filled
        self._filled = filling
        if share < 2 or not same:
            self._half = 0
            return 0
        self._half = 2 if self._half == 1 else 1
        return self._half


class LightSelect:
    """The compute pass that makes a view's records, and the buffer it writes them to.

    Its pipelines for every block and for each half of them are all made with it, so a change of ``lights.sampleShare``
    compiles nothing.
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        #: The pipelines that choose for every block (0) and for each half of them (1 and 2).
        self._pipelines = tuple(self._compiled(half) for half in range(3))
        self._alternation = Alternation()
        self._view = device.create_buffer(BufferUsage.UNIFORM, _VIEW_BYTES)
        self._records: Optional[Buffer] = None
        self._groups: dict[tuple[Any, ...], BindGroup] = {}
        #: Counts the times the record buffer was replaced, which a bind group made of the old one needs to know.
        self.serial = 0

    @property
    def records(self) -> Optional[Buffer]:
        """The records of the last view, None before one."""
        return self._records

    def _compiled(self, half: int) -> Pipeline:
        return self._device.create_compute_pipeline(ComputePipelineDescription(
            slang.module_program(self._device, 'light_select', compute='select_lights'), (_VIEW, _LIGHTS, _DEPTH),
            {'HALF': float(half)} if half else {}))

    def run(self, frame: Frame, depth: Texture, projection: np.ndarray, frame_block: bytes, casting: Buffer,
            frame_buffer: Buffer,
            lights: Buffer, tiles: Buffer, share: int = 1, count: int = 0) -> Buffer:
        """Record the pass over the prepass's ``depth``; the buffer of the view's records.

        ``projection`` is the row-vector projection the frame is drawn with, ``frame_block`` the view's ``Frame`` block,
        written into ``frame_buffer``, ``casting`` the ray block of the frame
        (:class:`~OpenGLContext.passes.device.rayshadows.RayShadows`) and ``lights`` and ``tiles`` the frame's light
        buffer and tile buffer.  With a ``share`` of 2 the frame chooses for half the blocks, where :class:`Alternation`
        allows it of a view of ``count`` lights.
        """
        size = (depth.width, depth.height)
        across, down = blocks_of(size)
        needed = across * down * RECORD_BYTES
        if self._records is None or self._records.size < needed:
            self._records = self._device.create_buffer(BufferUsage.STORAGE, needed)
            self._groups.clear()
            self.serial += 1
        frame_buffer.write(frame_block)
        block = (framescene.matrix_bytes(framescene.inverse_of(np.asarray(projection, dtype=np.float64)))
                 + np.array([1.0 / size[0], 1.0 / size[1], across, down], np.float32).tobytes())
        self._view.write(block)
        half = self._alternation.next(share, (self.serial, across, down, count))
        pipeline = self._pipelines[half]
        key = (self.serial, half, casting, frame_buffer, lights, tiles, depth)
        found = self._groups.get(key)
        if found is None:
            if len(self._groups) > 8:
                self._groups.clear()
            found = self._groups[key] = self._device.create_bind_group(pipeline, 0, [
                BufferBinding(0, self._view, size=_VIEW_BYTES), BufferBinding(1, self._records)])
            self._groups[key + ('lights',)] = self._device.create_bind_group(pipeline, 1, [
                BufferBinding(0, casting, size=_CASTING_BYTES),
                BufferBinding(1, frame_buffer, size=framescene.FRAME_BYTES),
                BufferBinding(2, lights), BufferBinding(3, tiles)])
            self._groups[key + ('depth',)] = self._device.create_bind_group(pipeline, 2, [TextureBinding(0, depth)])
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, found)
            encoder.set_bind_group(1, self._groups[key + ('lights',)])
            encoder.set_bind_group(2, self._groups[key + ('depth',)])
            threads = (across + 1) // 2 if half else across
            encoder.dispatch((threads + GROUP_SIZE - 1) // GROUP_SIZE, (down + GROUP_SIZE - 1) // GROUP_SIZE, 1)
        return self._records

    def release(self) -> None:
        """Forget the bind groups, which hold the buffers and textures they were made for."""
        self._groups.clear()
