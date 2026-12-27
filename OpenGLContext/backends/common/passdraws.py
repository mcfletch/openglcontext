"""Draws recorded into a device's render pass, which the WebGPU and Vulkan backends share; see :mod:`OpenGLContext.render.draws`.

A draw is a command in a pass whose pipeline has already fixed the topology, so the verbs
here take a pass to record into where the GL family's take none, and a topology that is checked
against the ones the device interface draws in a pass: ``LINE_LOOP``, ``TRIANGLE_FAN`` and ``PATCH_LIST`` raise
:class:`~OpenGLContext.render.device.DeviceUnavailable`.  A mesh holds its vertex buffers and
index buffer and binds them to the pass at each draw; its layouts (:meth:`Mesh.layouts`) are what
the pipeline that draws it is made with.  Base vertex and first instance are core WebGPU.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext.render.device import (
    DeviceUnavailable, IndexFormat, PrimitiveTopology, VertexLayout,
)
from OpenGLContext.render.draws import IntRows

__all__ = ['Mesh', 'PassDraws']

_UNAVAILABLE = (PrimitiveTopology.LINE_LOOP, PrimitiveTopology.TRIANGLE_FAN, PrimitiveTopology.PATCH_LIST)


def _check(topology: PrimitiveTopology) -> None:
    if topology in _UNAVAILABLE:
        raise DeviceUnavailable('a device render pass draws no %s topology' % (topology.value,))


class PassDraws:
    """The draw verbs of :class:`~OpenGLContext.render.draws.DrawBackend`, recorded into the render pass ``encoder``."""

    def __init__(self, encoder: Any) -> None:
        self.encoder = encoder

    def draw_arrays(self, topology: PrimitiveTopology, count: int, first: int = 0, instances: int = 1,
                    first_instance: int = 0) -> None:
        _check(topology)
        self.encoder.draw(count, instances, first_instance, first_vertex=first)

    def draw_elements(self, topology: PrimitiveTopology, count: int, format: IndexFormat = IndexFormat.UINT32,
                      first_index: int = 0, instances: int = 1, base_vertex: int = 0,
                      first_instance: int = 0) -> None:
        _check(topology)
        self.encoder.draw_indexed(count, instances, first_instance, first_index=first_index, base_vertex=base_vertex)

    def multi_draw_arrays(self, topology: PrimitiveTopology, firsts: IntRows, counts: IntRows) -> None:
        """Draw each range; WebGPU records one command a range"""
        if len(firsts) != len(counts):
            raise ValueError('multi_draw_arrays has %d firsts and %d counts' % (len(firsts), len(counts)))
        for first, count in zip(firsts, counts, strict=True):
            self.draw_arrays(topology, count, first)

    def multi_draw_elements(self, topology: PrimitiveTopology, counts: Sequence[int], first_indices: Sequence[int],
                            format: IndexFormat = IndexFormat.UINT32,
                            base_vertices: Optional[Sequence[int]] = None) -> None:
        """Draw each range with its base vertex; WebGPU records one command a range"""
        if len(first_indices) != len(counts) or (base_vertices is not None and len(base_vertices) != len(counts)):
            raise ValueError('multi_draw_elements has %d counts, %d first indices and %s base vertices'
                             % (len(counts), len(first_indices), None if base_vertices is None else len(base_vertices)))
        for at, (count, first) in enumerate(zip(counts, first_indices, strict=True)):
            self.draw_elements(topology, count, format, first, 1, 0 if base_vertices is None else base_vertices[at])

    def draw_indirect(self, topology: PrimitiveTopology, offset: int = 0, indexed: Optional[IndexFormat] = None,
                      buffer: Any = None) -> None:
        """Draw with the arguments in ``buffer`` (a buffer made with the ``INDIRECT`` usage) at byte ``offset``"""
        _check(topology)
        if buffer is None:
            raise ValueError('an indirect draw of a device render pass names its buffer')
        self.encoder.draw_indirect(buffer, offset, indexed is not None)

    def multi_draw_indirect(self, topology: PrimitiveTopology, count: int, offset: int = 0,
                            indexed: Optional[IndexFormat] = None, buffer: Any = None, stride: int = 0) -> None:
        """Draw each command of ``buffer``; WebGPU records one command a draw"""
        packed = 20 if indexed is not None else 16
        for number in range(count):
            self.draw_indirect(topology, offset + number * (stride or packed), indexed, buffer)

    def create_mesh(self, topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]],
                    count: int, index_buffer: Any = None, index_format: IndexFormat = IndexFormat.UINT32) -> Mesh:
        """A :class:`Mesh` of the buffers and layouts, drawn into this pass"""
        _check(topology)
        return Mesh(self, topology, vertex_buffers, count, index_buffer, index_format)


class Mesh:
    """Vertex buffers, an index buffer and a topology, bound to a pass and drawn in one call.

    ``vertex_buffers`` are ``(buffer, layout)`` pairs, the buffers made by the device;
    the buffer of slot ``n`` is the ``n``-th pair's.  ``count`` is the vertices, or the indices
    where there is an ``index_buffer``.
    """

    def __init__(self, draws: PassDraws, topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]],
                 count: int, index_buffer: Any, index_format: IndexFormat) -> None:
        self._draws = draws
        self.topology = topology
        self.vertex_buffers = tuple(vertex_buffers)
        self.index_buffer = index_buffer
        self.index_format: Optional[IndexFormat] = None if index_buffer is None else index_format
        self.count = int(count)

    def layouts(self) -> tuple[VertexLayout, ...]:
        """The layouts of the vertex buffers in slot order, which the pipeline that draws the mesh is made with"""
        return tuple(layout for _buffer, layout in self.vertex_buffers)

    def bind(self) -> None:
        """Bind the buffers to the pass"""
        encoder = self._draws.encoder
        for slot, (buffer, _layout) in enumerate(self.vertex_buffers):
            encoder.set_vertex_buffer(slot, buffer)
        if self.index_buffer is not None:
            assert self.index_format is not None
            encoder.set_index_buffer(self.index_buffer, self.index_format)

    def draw(self, instances: int = 1, first: int = 0, count: Optional[int] = None, base_vertex: int = 0,
             first_instance: int = 0, keep_bound: bool = False) -> None:
        """Bind the buffers and draw ``count`` vertices or indices from ``first``, ``instances`` times"""
        use = self.count - first if count is None else count
        self.bind()
        if self.index_format is None:
            self._draws.draw_arrays(self.topology, use, first, instances, first_instance)
        else:
            self._draws.draw_elements(self.topology, use, self.index_format, first, instances, base_vertex,
                                      first_instance)
