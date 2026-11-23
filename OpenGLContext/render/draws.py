"""Draws: what the engine asks of the current backend to put primitives on the target.

A draw names a topology, a count and the part of the bound vertex inputs it reads.  The inputs
are bound before the draw: a :class:`MeshObject` holds a vertex layout, its buffers, an index
buffer and a topology, bound once as a vertex array on a GL-family backend and as vertex buffers
on WebGPU, and ``mesh.draw()`` is the one call that draws it.  Code that has bound its own inputs
(a vertex array held elsewhere, a screen-filling triangle with none) calls the module-level
functions, which take the topology at each draw as the GL family does.

The verbs are the ones :class:`~OpenGLContext.render.device.RenderPassEncoder` has, in the GL
family's order of arguments: ``draw_arrays`` is its ``draw``, ``draw_elements`` its ``draw_indexed``
(``first_index``, ``base_vertex`` and ``first_instance`` have the same meaning) and ``draw_indirect``
its own.  ``multi_draw_arrays`` and ``multi_draw_elements`` make several draws of one topology in one
call where the API has such a call and in a loop where it has not.  An argument the API cannot honour
(a base vertex without the ``base_vertex`` capability, an indirect draw without ``indirect_draw``,
a first instance on ES) raises :class:`~OpenGLContext.render.device.DeviceUnavailable`, except
where a mesh can do it another way: a mesh re-points its vertex inputs for a base vertex.

Topologies and index formats are the enums of :mod:`OpenGLContext.render.device`.  This module
imports no graphics API.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Callable, Optional, Protocol, Union

import numpy as np

from OpenGLContext.render.device import IndexFormat, PrimitiveTopology, VertexLayout

__all__ = [
    'DrawBackend',
    'IntRows',
    'MeshObject',
    'create_mesh',
    'draw_arrays',
    'draw_elements',
    'draw_elements_from',
    'draw_indirect',
    'multi_draw_arrays',
    'multi_draw_elements',
]

#: The first vertices and the counts of the ranges of a multi-draw: integers in a sequence or an array.
IntRows = Union[Sequence[int], np.ndarray]


class MeshObject(Protocol):
    """A mesh of a GL-family backend: its vertex array, topology and counts, bound and drawn together.

    ``count`` is the vertices, or the indices where the mesh is indexed.
    """

    topology: PrimitiveTopology
    index_format: Optional[IndexFormat]
    count: int

    @property
    def id(self) -> int:
        """The vertex array's name."""

    def draw(self, instances: int = 1, first: int = 0, count: Optional[int] = None, base_vertex: int = 0,
             first_instance: int = 0, keep_bound: bool = False) -> None:
        """Bind the mesh, draw ``count`` of its vertices or indices from ``first``, ``instances`` times, and bind none.

        ``count`` is all of them from ``first`` where it is None.  ``base_vertex`` is added to each
        index, and ``first_instance`` is where a shader's instance index starts.  With ``keep_bound`` the vertex
        array is left bound for the draws that follow.
        """

    def bind(self) -> None:
        """Bind the mesh's vertex array."""

    def unbind(self) -> None:
        """Bind no vertex array."""

    def set_instance_divisor(self, divisor: int) -> None:
        """Advance every per-instance input once every ``divisor`` instances; a shared draw of several views uses this."""

    def delete(self) -> None:
        """Delete the vertex array; the buffers are the owner's."""


class DrawBackend(Protocol):
    """The draw calls of a GL-family backend, which draws the vertex inputs and index buffer that are bound."""

    def draw_arrays(self, topology: PrimitiveTopology, count: int, first: int = 0, instances: int = 1,
                    first_instance: int = 0) -> None: ...

    def draw_elements(self, topology: PrimitiveTopology, count: int, format: IndexFormat = IndexFormat.UINT32,
                      first_index: int = 0, instances: int = 1, base_vertex: int = 0,
                      first_instance: int = 0) -> None: ...

    def draw_elements_from(self, topology: PrimitiveTopology, indices: Any, instances: int = 1) -> None: ...

    def multi_draw_arrays(self, topology: PrimitiveTopology, firsts: IntRows, counts: IntRows) -> None: ...

    def multi_draw_elements(self, topology: PrimitiveTopology, counts: Sequence[int], first_indices: Sequence[int],
                            format: IndexFormat = IndexFormat.UINT32,
                            base_vertices: Optional[Sequence[int]] = None) -> None: ...

    def draw_indirect(self, topology: PrimitiveTopology, offset: int = 0, indexed: Optional[IndexFormat] = None,
                      buffer: Any = None) -> None: ...

    def create_mesh(self, topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]],
                    count: int, index_buffer: Any = None, index_format: IndexFormat = IndexFormat.UINT32) -> MeshObject: ...


_current_gl: Optional[Callable[[], Any]] = None


def _backend() -> DrawBackend:
    """The current GL-family backend; the backend module names this one in its protocol, so it is found at the first draw"""
    global _current_gl
    if _current_gl is None:
        from OpenGLContext.render import backend as render_backend  # noqa: PLC0415 as above
        _current_gl = render_backend.current_gl
    backend: DrawBackend = _current_gl()
    return backend


def draw_arrays(topology: PrimitiveTopology, count: int, first: int = 0, instances: int = 1,
                first_instance: int = 0) -> None:
    """Draw ``count`` vertices of the bound vertex inputs from ``first``, ``instances`` times.

    ``first_instance`` is where a shader's instance index starts; non-zero needs desktop GL.
    """
    _backend().draw_arrays(topology, count, first, instances, first_instance)


def draw_elements(topology: PrimitiveTopology, count: int, format: IndexFormat = IndexFormat.UINT32,
                  first_index: int = 0, instances: int = 1, base_vertex: int = 0, first_instance: int = 0) -> None:
    """Draw ``count`` indices of the bound index buffer from index ``first_index``, ``instances`` times.

    ``base_vertex`` is added to each index before it reads a vertex and needs the ``base_vertex``
    capability where it is not 0.
    """
    _backend().draw_elements(topology, count, format, first_index, instances, base_vertex, first_instance)


def draw_elements_from(topology: PrimitiveTopology, indices: Any, instances: int = 1) -> None:
    """Draw the 32-bit ``indices``, an array in client memory, ``instances`` times; the compatibility profile's form, desktop GL only."""
    _backend().draw_elements_from(topology, indices, instances)


def multi_draw_arrays(topology: PrimitiveTopology, firsts: IntRows, counts: IntRows) -> None:
    """Draw ``counts[i]`` vertices from ``firsts[i]`` for each ``i``, in one call where the API has one."""
    _backend().multi_draw_arrays(topology, firsts, counts)


def multi_draw_elements(topology: PrimitiveTopology, counts: Sequence[int], first_indices: Sequence[int],
                        format: IndexFormat = IndexFormat.UINT32,
                        base_vertices: Optional[Sequence[int]] = None) -> None:
    """Draw ``counts[i]`` indices from index ``first_indices[i]``, each with its ``base_vertices[i]``, in one call where the API has one."""
    _backend().multi_draw_elements(topology, counts, first_indices, format, base_vertices)


def draw_indirect(topology: PrimitiveTopology, offset: int = 0, indexed: Optional[IndexFormat] = None,
                  buffer: Any = None) -> None:
    """Draw with the arguments held in an indirect buffer at byte ``offset``; ``indexed`` is the index format of an indexed draw.

    ``buffer`` is bound as the indirect buffer first where it is given; otherwise the one bound
    is read.  Needs the ``indirect_draw`` capability.
    """
    _backend().draw_indirect(topology, offset, indexed, buffer)


def create_mesh(topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]], count: int,
                index_buffer: Any = None, index_format: IndexFormat = IndexFormat.UINT32) -> MeshObject:
    """A mesh on the current backend: ``vertex_buffers`` are ``(buffer, layout)`` pairs, ``count`` the vertices drawn.

    With an ``index_buffer`` the mesh is indexed and ``count`` is its indices.
    """
    return _backend().create_mesh(topology, vertex_buffers, count, index_buffer, index_format)


