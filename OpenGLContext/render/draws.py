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
its own.  ``multi_draw_arrays``, ``multi_draw_elements`` and ``multi_draw_indirect`` make several draws of one
topology in one call where the API has such a call and in a loop where it has not.  An argument the API cannot honour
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
    'multi_draw_indirect',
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
    """The draw calls of a GL-family backend, which draws the vertex inputs and index buffer that are bound.

    Threading and context: every method runs on the thread that has the API's context current.  The caller binds
    a program (``use_program``), a vertex array and its buffers first; a draw with a vertex array the API requires
    and none bound raises :attr:`~OpenGLContext.render.backend.GLFamilyBackend.api_error` on desktop OpenGL core
    contexts.  ``count`` is vertices, or indices for an indexed draw.

    Errors: an argument the API cannot honour raises :class:`~OpenGLContext.render.device.DeviceUnavailable` before any call is
    made.  A mismatch between the lengths of the sequences a multi-draw takes raises ``ValueError``.  Every other refusal
    is the API's own error.  The capabilities a draw needs (``base_vertex``, ``indirect_draw``, the first instance) are
    read from the current context the first time one is asked for.

    The backend guarantees that a verb it cannot do in one call is made from several draws with the same result.
    """

    def draw_arrays(self, topology: PrimitiveTopology, count: int, first: int = 0, instances: int = 1,
                    first_instance: int = 0) -> None:
        """Draw ``count`` vertices of the bound vertex inputs from ``first``, ``instances`` times.

        ``first_instance`` is where a shader's instance index starts.  A non-zero one needs desktop OpenGL 4.2 and raises
        :class:`~OpenGLContext.render.device.DeviceUnavailable` on OpenGL ES.
        """

    def draw_elements(self, topology: PrimitiveTopology, count: int, format: IndexFormat = IndexFormat.UINT32,
                      first_index: int = 0, instances: int = 1, base_vertex: int = 0,
                      first_instance: int = 0) -> None:
        """Draw ``count`` indices of the bound index buffer from index ``first_index``, ``instances`` times.

        ``format`` is the type of the indices in the buffer, and the caller keeps it in step with the buffer.
        ``base_vertex`` is added to each index and needs the ``base_vertex`` capability where it is not 0;
        :class:`~OpenGLContext.render.device.DeviceUnavailable` where the context lacks the call.
        ``first_instance`` is as for :meth:`draw_arrays`.
        """

    def draw_elements_from(self, topology: PrimitiveTopology, indices: Any, instances: int = 1) -> None:
        """Draw the 32-bit ``indices``, an array in client memory, ``instances`` times.

        This is the compatibility profile's form: it raises :class:`~OpenGLContext.render.device.DeviceUnavailable` on
        OpenGL ES, and the API's error in a desktop core context.
        """

    def multi_draw_arrays(self, topology: PrimitiveTopology, firsts: IntRows, counts: IntRows) -> None:
        """Draw ``counts[i]`` vertices from ``firsts[i]`` for each ``i``.

        One call where the API has one and the lists are longer than one; otherwise one draw each.  ``ValueError`` where the
        two have different lengths; empty lists draw nothing.
        """

    def multi_draw_elements(self, topology: PrimitiveTopology, counts: Sequence[int], first_indices: Sequence[int],
                            format: IndexFormat = IndexFormat.UINT32,
                            base_vertices: Optional[Sequence[int]] = None) -> None:
        """Draw ``counts[i]`` indices from index ``first_indices[i]``, each with its ``base_vertices[i]`` (none where that is None).

        One call where the API has one and the lists are longer than one; otherwise one draw each, which needs the
        ``base_vertex`` capability where a base vertex is not 0.  ``ValueError`` where the lengths differ.
        """

    def draw_indirect(self, topology: PrimitiveTopology, offset: int = 0, indexed: Optional[IndexFormat] = None,
                      buffer: Any = None) -> None:
        """Draw with the arguments held in an indirect buffer at byte ``offset``.

        ``indexed`` is the index format of an indexed draw and None for a draw of arrays.  ``buffer`` is bound as the indirect
        buffer first where it is given; otherwise the one bound is read.  Needs the ``indirect_draw`` capability, and
        :class:`~OpenGLContext.render.device.DeviceUnavailable` otherwise.
        """

    def multi_draw_indirect(self, topology: PrimitiveTopology, count: int, offset: int = 0,
                            indexed: Optional[IndexFormat] = None, buffer: Any = None, stride: int = 0) -> None:
        """Make ``count`` draws from the commands in an indirect buffer, the first at byte ``offset``, each ``stride`` bytes after the one before.

        A command is the arguments of :meth:`draw_indirect`: 4 words (count, instances, first vertex, first instance) of
        arrays, 5 (count, instances, first index, base vertex, first instance) of an ``indexed`` draw.  A ``stride`` of 0
        means the commands are packed.  One call where the API has one; otherwise a draw each.  Needs the ``indirect_draw``
        capability, and :class:`~OpenGLContext.render.device.DeviceUnavailable` otherwise.
        """

    def create_mesh(self, topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]],
                    count: int, index_buffer: Any = None, index_format: IndexFormat = IndexFormat.UINT32) -> MeshObject:
        """A mesh feeding the shader inputs of each ``(buffer, layout)`` pair from its buffer, indexed where there is an ``index_buffer``.

        ``count`` is the vertices drawn, or the indices of an indexed mesh, and ``index_format`` is the type of those indices.  The
        mesh makes a vertex array in the current context, so it is drawn only there.  :class:`~OpenGLContext.render.device.DeviceUnavailable`
        where the API has no such topology.  The buffers stay the caller's.
        """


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


def multi_draw_indirect(topology: PrimitiveTopology, count: int, offset: int = 0, indexed: Optional[IndexFormat] = None,
                        buffer: Any = None, stride: int = 0) -> None:
    """Make ``count`` draws from the commands of an indirect buffer, in one call where the API has one.

    The first command is at byte ``offset`` and each is ``stride`` bytes after the one before (0 for commands packed
    together); ``buffer`` is bound as the indirect buffer first where it is given.  Needs the ``indirect_draw`` capability.
    """
    _backend().multi_draw_indirect(topology, count, offset, indexed, buffer, stride)


def create_mesh(topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]], count: int,
                index_buffer: Any = None, index_format: IndexFormat = IndexFormat.UINT32) -> MeshObject:
    """A mesh on the current backend: ``vertex_buffers`` are ``(buffer, layout)`` pairs, ``count`` the vertices drawn.

    With an ``index_buffer`` the mesh is indexed and ``count`` is its indices.
    """
    return _backend().create_mesh(topology, vertex_buffers, count, index_buffer, index_format)


