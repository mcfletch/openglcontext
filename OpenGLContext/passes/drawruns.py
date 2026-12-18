"""Runs of opaque draws made with one multi-draw call, each shape reading its matrices from a record

A frame's opaque shapes are mostly meshes that no other shape repeats, each with a modelview of its own, so
a draw for each costs a vertex array bind, three uniform writes and a call. Meshes that never change live in
a pool (:mod:`OpenGLContext.scenegraph.meshpool`) behind one vertex array. A *run* is neighbouring shapes
that the lit program is set up for in the same way (the uniforms of one :class:`~OpenGLContext.passes.shapedraw.DrawState`,
the maps on their units, the page of the material pool, the cull state and the pool); the whole run is drawn
with ``glMultiDrawElementsBaseVertex``, and the vertex shader finds each draw's matrices and material in a
record, by ``gl_DrawID``, in a texel buffer (:class:`DrawRecordBuffer`) written once for the frame.

This module holds what has no GL: which rows form a run (:func:`form_runs`), the arguments of the call
(:func:`run_arguments`) and the records (:func:`pack_draw_records`); and the buffer the records are read from.
:meth:`~OpenGLContext.passes.shapedraw.ShapeDrawMixin.draw_run` makes the draw.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Hashable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureKind

__all__ = ['DRAW_RECORD_UNIT', 'DrawRecordBuffer', 'MOST_DRAWS', 'RECORD_TEXELS', 'draw_runs_supported', 'form_runs',
           'pack_draw_records', 'run_arguments', 'run_key']

log = logging.getLogger(__name__)

#: The texture unit the vertex shader reads the records from: above the instance motion buffer's and the listed lights'.
DRAW_RECORD_UNIT = 42

#: RGBA32F texels in one record: the modelview, the modelview a frame ago, and the material's index in the first component of the last.
RECORD_TEXELS = 9

#: Floats in a record, and bytes.
RECORD_FLOATS = RECORD_TEXELS * 4
RECORD_BYTES = RECORD_FLOATS * 4

#: The most draws one call is given.
MOST_DRAWS = 2048

#: A float32 holds integers exactly up to this, which bounds the material index a record carries.
_EXACT = 1 << 24

#: The extension whose ``gl_DrawID`` tells the vertex shader which draw of the call it is.
DRAW_PARAMETERS = 'GL_ARB_shader_draw_parameters'


def draw_runs_supported() -> bool:
    """Whether this driver can draw runs: ``gl_DrawID`` in the vertex shader, base vertices in a multi-draw, and a texture unit for the records"""
    caps = RenderCapabilities.detect()
    combined = caps.limit('max_combined_texture_units')
    return bool(caps.has_extension(DRAW_PARAMETERS) and caps.has('multi_draw') and caps.has('base_vertex')
                and combined is not None and combined > DRAW_RECORD_UNIT)


def run_key(row: Any) -> Optional[Hashable]:
    """What the neighbours of ``row`` must share to be drawn with it in one call; None for a row that is drawn alone

    A row is a mesh in a pool, planned for the lit program with no draw of its own to make.
    """
    if row is None or row.own is not None:
        return None
    piece = row.piece
    slot = getattr(piece, 'slot', None)
    if slot is None:
        return None
    binds = tuple((unit, id(texture)) for unit, texture in row.fit.binds)
    return (id(row.state), binds, id(row.variant), id(slot.pool), bool(piece.solid), bool(row.negative), id(row.page))


def form_runs(rows: Sequence[Any], key_of: Callable[[Any], Optional[Hashable]] = run_key, apart: Optional[Sequence[Hashable]] = None,
              allowed: Optional[Sequence[bool]] = None, most: int = MOST_DRAWS) -> list[tuple[int, int]]:
    """The ``(start, stop)`` of each run of two or more neighbouring ``rows`` that ``key_of`` gives one key

    ``apart`` is a value for each row that must also be equal within a run, the zones that reach the shape;
    a row ``allowed`` says False is drawn alone. A run is cut at ``most`` draws.
    """
    runs: list[tuple[int, int]] = []
    start: Optional[int] = None
    held: Any = None
    count = len(rows)
    for at in range(count):
        key = key_of(rows[at]) if allowed is None or allowed[at] else None
        if key is not None and apart is not None:
            key = (key, apart[at])
        if start is not None and key is not None and key == held and at - start < most:
            continue
        if start is not None and at - start > 1:
            runs.append((start, at))
        start, held = (None, None) if key is None else (at, key)
    if start is not None and count - start > 1:
        runs.append((start, count))
    return runs


def run_arguments(rows: Sequence[Any]) -> tuple[list[int], list[int], list[int]]:
    """The index counts, first indices and base vertices of the multi-draw of ``rows``, each a mesh in one pool"""
    slots = [row.piece.slot for row in rows]
    return ([slot.index_count for slot in slots], [slot.first_index for slot in slots], [slot.base_vertex for slot in slots])


def pack_draw_records(modelview: np.ndarray, previous: Optional[np.ndarray], materials: Sequence[int]) -> np.ndarray:
    """One record for each of ``n`` draws: the ``(n, 4, 4)`` modelviews, those a frame ago (the same where None) and the materials' indices

    ``(n, RECORD_FLOATS)`` float32. The matrices are as the lit program's uniforms take them, row by row.
    """
    count = len(modelview)
    packed = np.zeros((count, RECORD_FLOATS), dtype=np.float32)
    if count:
        packed[:, 0:16] = np.asarray(modelview, dtype=np.float32).reshape(count, 16)
        packed[:, 16:32] = packed[:, 0:16] if previous is None else np.asarray(previous, dtype=np.float32).reshape(count, 16)
        indices = np.asarray(materials, dtype=np.int64)
        if indices.min() < 0 or indices.max() >= _EXACT:
            raise ValueError('a material index outside 0..%d cannot be carried in a record' % (_EXACT - 1))
        packed[:, 32] = indices
    return packed


class DrawRecordBuffer:
    """A growable texel buffer of draw records, filled once each frame and left bound to :data:`DRAW_RECORD_UNIT`"""

    def __init__(self, limit_texels: Optional[int] = None) -> None:
        texels = limit_texels if limit_texels is not None else RenderCapabilities.detect().limit('max_texture_buffer_size', 65536)
        #: The most records the buffer holds: what the driver lets a texel buffer address.
        self.limit = max(int(texels or 65536) // RECORD_TEXELS, 1)
        self.capacity = min(1024, self.limit)
        self._frame: Any = None
        self._written: Optional[np.ndarray] = None
        self._buffer = resources.create_buffer(BufferUsage.TEXEL, self.capacity * RECORD_BYTES, hint=BufferHint.DYNAMIC)
        self._texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
        self._texture.bind(DRAW_RECORD_UNIT)
        self._texture.attach_buffer(self._buffer, TextureFormat.RGBA32_FLOAT)
        resources.select_texture_unit(0)

    def write(self, frame: Any, records: np.ndarray) -> bool:
        """Replace the buffer's records with ``records``; whether they fit

        The first write of a frame goes to new storage, so a draw of the frame before that has not finished keeps what it reads.
        A write of the records the buffer already holds writes nothing.
        """
        count = len(records)
        if count > self.limit:
            return False
        held = self._written
        if frame == self._frame and held is not None and held.shape == records.shape and np.array_equal(held, records):
            return True
        grown = count > self.capacity
        if grown:
            self.capacity = min(max(self.capacity * 2, count), self.limit)
        if frame != self._frame or grown:
            self._buffer.replace(size=self.capacity * RECORD_BYTES)
        self._frame = frame
        self._buffer.write(np.ascontiguousarray(records, dtype=np.float32), 0)
        self._written = records
        return True

    def release(self) -> None:
        """Delete the buffer and its texture. Needs the owning context current."""
        for held in (self._texture, self._buffer):
            try:
                held.delete()
            except Exception as err:  # noqa: BLE001 a release goes on to the object after a failed one
                log.debug('Deleting the draw record buffer failed: %s', err)
