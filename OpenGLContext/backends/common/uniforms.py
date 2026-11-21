"""The parts of uniform buffers that need no graphics API, shared by every backend.

:mod:`OpenGLContext.render.uniforms` describes the buffers.  A backend makes the buffer
and binds it; the arithmetic of where a record lies and what the driver must agree on
is here.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from OpenGLContext.render.device import UniformBlockLayout

__all__ = ['RingCursor', 'block_name', 'check_block_size', 'record_stride']


def record_stride(size: int, records: int, alignment: int) -> int:
    """The bytes from one record of a block of ``size`` bytes to the next.

    A buffer bound by range starts each record at a multiple of the driver's offset
    ``alignment``.  A buffer of one record needs no padding.
    """
    if records == 1:
        return size
    return -(-size // alignment) * alignment


class RingCursor:
    """The next record of a ring of ``records``, and whether taking it wrapped to record 0."""

    __slots__ = ('records', 'next_index')

    def __init__(self, records: int) -> None:
        if records < 1:
            raise ValueError('a ring has 1 record or more, not %d' % (records,))
        self.records = records
        self.next_index = 0

    def take(self) -> tuple[int, bool]:
        """``(index, wrapped)``: the record to write, and whether the ring started again to give it."""
        wrapped = self.next_index >= self.records
        if wrapped:
            self.next_index = 0
        index = self.next_index
        self.next_index = index + 1
        return index, wrapped


def check_block_size(name: str, driver_size: int, layout: UniformBlockLayout) -> None:
    """``RuntimeError`` unless the size the driver gives the block ``name`` is the layout's.

    The driver sizes a block from its GLSL declaration, so a difference is a declaration
    whose members or their order are not the layout's.
    """
    if driver_size != layout.size:
        raise RuntimeError(
            'the shader block %s is %d bytes in the driver and %d in its layout; the GLSL '
            'declaration and the UniformField list must give the same members in the same order'
            % (name, driver_size, layout.size))


def block_name(answer: Any) -> str:
    """The name PyOpenGL's ``glGetActiveUniformBlockName`` answered, as text.

    The binding answers a ``(length, characters)`` pair, the characters as a signed byte
    array ending in a zero byte; other versions answer the text.
    """
    if isinstance(answer, (list, tuple)):
        answer = answer[-1]
    if isinstance(answer, np.ndarray):
        answer = answer.astype(np.uint8).tobytes()
    if isinstance(answer, bytes):
        answer = answer.split(b'\0', 1)[0].decode('ascii')
    return str(answer)
