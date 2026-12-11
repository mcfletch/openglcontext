"""The grid of lights a traced reflection's hit finds its lights in: for each cell of a grid about a view's lights, the lights that can reach it.

A hit is lit by a choice among the view's lights, weighed one by one (``shaders/slang/_rt_scene_hit.slang``).  In a view of
:data:`GRID_FROM` lights or more, :class:`LightGrid` records a compute pass (``shaders/slang/light_grid.slang``) that marks in each cell the
lights whose range or radius reaches it, and the hit weighs the lights of its cell alone.  A light that is left out gives the hit nothing and
the others are met in the order they have in the light buffer, so the choice is the same.  A light with neither a range nor a radius is in
every cell.  It names no graphics API.
"""
from __future__ import annotations

import math
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device, Frame, Pipeline, ShaderStages,
)

try:
    import opengl_render_core as _native
except ImportError:
    _native = None
#: The native loop (``native/render_core``), None where it is not installed or ``OPENGLCONTEXT_NATIVE`` is ``off``; one built before ``light_grid_shape`` sizes no grid.
NATIVE: Any = None if renderoptions.env_text('OPENGLCONTEXT_NATIVE').strip().lower() == 'off' else _native

__all__ = ['CELLS', 'GRID_FROM', 'HEADER_WORDS', 'GridShape', 'LightGrid', 'header_of', 'shape_of']

#: The cells a grid has at most, and the most along one axis.
CELLS = 4096
MOST_ALONG = 64
#: A view of fewer lights than this has no grid, and a hit in it weighs every light.
GRID_FROM = 64
#: The words of the buffer before the cells' masks (``_light_grid.slang``).
HEADER_WORDS = 12
# the columns of a light's row (webgpuscene.LightRecord.pack)
_KIND, _RADIUS, _POSITION, _RANGE = 0, 2, slice(8, 11), 19
_OFF, _DIRECTIONAL = 0, 1
_GROUP = (BindingLayout(0, BindingKind.STORAGE, ShaderStages.COMPUTE), BindingLayout(1, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE))


class GridShape(NamedTuple):
    """Where a grid is in eye space: its corner, the size of a cell and the cells along each axis."""

    origin: tuple[float, float, float]
    cell: tuple[float, float, float]
    dims: tuple[int, int, int]


def shape_of(rows: np.ndarray) -> Optional[GridShape]:
    """The grid for the lights of ``rows`` (:func:`~OpenGLContext.passes.webgpulights.rows_of`); None where none of them ends.

    The grid spans the positions of the lights that a range or a radius ends, with cells as near cubes as :data:`CELLS` of them allow.
    """
    sized = getattr(NATIVE, 'light_grid_shape', None)
    if sized is not None and rows.dtype == np.float32 and rows.flags.c_contiguous:
        found = sized(rows, _KIND, _RADIUS, _POSITION.start, _RANGE, _OFF, _DIRECTIONAL, CELLS, MOST_ALONG)
        return None if found is None else GridShape(*(tuple(each) for each in found))
    kind = rows[:, _KIND]
    ends = (kind != _OFF) & (kind != _DIRECTIONAL) & ((rows[:, _RANGE] > 0.0) | (rows[:, _RADIUS] > 0.0))
    centres = rows[ends][:, _POSITION].astype(np.float64)
    centres = centres[np.isfinite(centres).all(axis=1)]
    if not len(centres):
        return None
    low = centres.min(axis=0)
    extent = np.maximum(centres.max(axis=0) - low, 1.0)
    edge = float(np.prod(extent) / CELLS) ** (1.0 / 3.0)
    dims = np.clip(extent / edge, 1, MOST_ALONG).astype(np.int64)
    while int(np.prod(dims)) > CELLS:
        dims[np.argmax(dims)] -= 1
    cell = extent / dims
    return GridShape((float(low[0]), float(low[1]), float(low[2])), (float(cell[0]), float(cell[1]), float(cell[2])),
                     (int(dims[0]), int(dims[1]), int(dims[2])))


def header_of(shape: Optional[GridShape], count: int, first: int) -> bytes:
    """The words before the masks of a grid of ``shape`` over ``count`` lights that start at light ``first`` of the buffer; no grid where ``shape`` is None."""
    words = np.zeros(HEADER_WORDS, np.uint32)
    if shape is not None:
        words[0:3] = np.array(shape.origin, np.float32).view(np.uint32)
        words[3] = (count + 31) // 32
        words[4:7] = (1.0 / np.array(shape.cell, np.float32)).astype(np.float32).view(np.uint32)
        words[7] = count
        words[8:11] = shape.dims
        words[11] = first
    return words.tobytes()


class LightGrid:
    """The grid of one view's lights, made again each frame."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pipeline: Optional[Pipeline] = None
        self._buffer: Optional[Buffer] = None
        #: The header the buffer holds.
        self._header = b''
        self._group: Optional[tuple[tuple[Buffer, Buffer], BindGroup]] = None

    def _sized(self, words: int) -> Buffer:
        """The grid's buffer, with room for ``words`` words."""
        if self._buffer is None or self._buffer.size < 4 * words:
            self._buffer = self._device.create_buffer(BufferUsage.STORAGE, size=4 * words)
            # a new buffer holds zeros, the header of no grid
            self._header = bytes(4 * HEADER_WORDS)
        return self._buffer

    def run(self, frame: Frame, lights: Buffer, rows: Optional[np.ndarray], first: int) -> Buffer:
        """Record the pass for the view whose lights are ``rows``, from light ``first`` of the buffer ``lights``; the grid's buffer.

        A view of fewer than :data:`GRID_FROM` lights, or whose lights all go on without end, records no pass: the buffer says it holds no grid.
        The header is written when it changes, and the buffer has room for :data:`CELLS` cells, so it is made again only for more lights.
        """
        count = 0 if rows is None else len(rows)
        shape = shape_of(rows) if rows is not None and count >= GRID_FROM else None
        words = (count + 31) // 32
        buffer = self._sized(HEADER_WORDS + (1 if shape is None else CELLS * words))
        header = header_of(shape, count, first)
        if header != self._header:
            buffer.write(header)
            self._header = header
        if shape is None:
            return buffer
        masks = math.prod(shape.dims) * words
        if self._pipeline is None:
            self._pipeline = self._device.create_compute_pipeline(ComputePipelineDescription(
                slang.module_program(self._device, 'light_grid', compute='build_grid'), (_GROUP,)))
        if self._group is None or self._group[0] != (lights, buffer):
            self._group = ((lights, buffer), self._device.create_bind_group(self._pipeline, 0, [BufferBinding(0, lights), BufferBinding(1, buffer)]))
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(self._pipeline)
            encoder.set_bind_group(0, self._group[1])
            encoder.dispatch((masks + 63) // 64, 1, 1)
        return buffer

    def release(self) -> None:
        """Forget the buffer and the bind group."""
        self._buffer = None
        self._group = None
