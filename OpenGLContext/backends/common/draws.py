"""Draws on a GL-family API, over one binding.

Desktop OpenGL and OpenGL ES issue draws with the same calls under the same names, and differ in
which of them exist: ES 3.0 has no multi-draw call, no first instance and no base vertex, which
ES 3.2 adds in part.  :class:`DrawKit` holds the draw verbs of one API for the binding the
backend passes it (``OpenGL.GL`` or ``OpenGL.GLES3``), so the logic is written once and neither
backend imports the other.  This module imports no graphics API.

A verb the API cannot do is made from ones it can where the result is the same (several draws in
place of a multi-draw call) and raises :class:`~OpenGLContext.render.device.DeviceUnavailable`
where it is not (a first instance on ES, an indirect draw without the capability).  The
capabilities are read from the binding once for each context, the first time one is asked for.

The protocols are in :mod:`OpenGLContext.render.draws`.
"""
from __future__ import annotations

import ctypes
from collections.abc import Sequence
from typing import Any, Callable, Optional

import numpy as np

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.draws import IntRows
from OpenGLContext.render.device import (
    DeviceUnavailable, IndexFormat, PrimitiveTopology, VertexAttribute, VertexLayout, VertexStep,
)

__all__ = ['DrawKit', 'Mesh']

#: The binding's name for each topology.
_TOPOLOGY_NAMES = {
    PrimitiveTopology.POINT_LIST: 'GL_POINTS',
    PrimitiveTopology.LINE_LIST: 'GL_LINES',
    PrimitiveTopology.LINE_STRIP: 'GL_LINE_STRIP',
    PrimitiveTopology.LINE_LOOP: 'GL_LINE_LOOP',
    PrimitiveTopology.TRIANGLE_LIST: 'GL_TRIANGLES',
    PrimitiveTopology.TRIANGLE_STRIP: 'GL_TRIANGLE_STRIP',
    PrimitiveTopology.TRIANGLE_FAN: 'GL_TRIANGLE_FAN',
    PrimitiveTopology.PATCH_LIST: 'GL_PATCHES',
}

#: The binding's name for the type of each index format.
_INDEX_NAMES = {
    IndexFormat.UINT16: 'GL_UNSIGNED_SHORT',
    IndexFormat.UINT32: 'GL_UNSIGNED_INT',
}


#: The bytes of one indirect command, of arrays and of an indexed draw.
_COMMAND_BYTES = {False: 16, True: 20}


class DrawKit:
    """The draw verbs of one GL-family binding.

    ``api`` is the binding module.  The topology and index tables are resolved against it once,
    here.  ``resources`` is the backend's :class:`~OpenGLContext.backends.common.resources.ResourceKit`,
    which :meth:`create_mesh` makes vertex arrays through.
    """

    def __init__(self, api: Any, resources: Any) -> None:
        self.api = api
        self.resources = resources
        self.modes = {topology: int(getattr(api, name)) for topology, name in _TOPOLOGY_NAMES.items()
                      if hasattr(api, name)}
        self.index_types = {fmt: int(getattr(api, name)) for fmt, name in _INDEX_NAMES.items()}
        #: Each index format's binding type and size, which a draw reads in one lookup.
        self._indices = {fmt: (self.index_types[fmt], fmt.size) for fmt in _INDEX_NAMES}

    # -- what the binding has -----------------------------------------------------------------
    def has(self, name: str) -> bool:
        """Whether the binding's entry point ``name`` exists and the current context offers it; asked once per context"""
        table = render_backend.memo(self)
        if table is None:
            return self._offered(name)
        found = table.get(name)
        if found is None:
            found = table[name] = self._offered(name)
        return bool(found)

    def _offered(self, name: str) -> bool:
        function = getattr(self.api, name, None)
        try:
            return function is not None and bool(function)
        except Exception:  # noqa: BLE001 a binding that cannot say is taken not to have the call
            return False

    def _mode(self, topology: PrimitiveTopology) -> int:
        try:
            return self.modes[topology]
        except KeyError:
            raise DeviceUnavailable('this API has no %s topology' % (topology.value,)) from None

    # -- draws --------------------------------------------------------------------------------
    def draw_arrays(self, topology: PrimitiveTopology, count: int, first: int = 0, instances: int = 1,
                    first_instance: int = 0) -> None:
        """Draw ``count`` vertices from ``first``, ``instances`` times"""
        mode = self.modes.get(topology)
        if mode is None:
            mode = self._mode(topology)
        api = self.api
        if instances == 1 and not first_instance:
            api.glDrawArrays(mode, first, count)
        elif first_instance:
            if not self.has('glDrawArraysInstancedBaseInstance'):
                raise DeviceUnavailable('a first instance needs desktop OpenGL 4.2')
            api.glDrawArraysInstancedBaseInstance(mode, first, count, instances, first_instance)
        else:
            api.glDrawArraysInstanced(mode, first, count, instances)

    def draw_elements(self, topology: PrimitiveTopology, count: int, format: IndexFormat = IndexFormat.UINT32,
                      first_index: int = 0, instances: int = 1, base_vertex: int = 0,
                      first_instance: int = 0) -> None:
        """Draw ``count`` indices of the bound index buffer from index ``first_index``, ``instances`` times"""
        mode = self.modes.get(topology)
        if mode is None:
            mode = self._mode(topology)
        itype, size = self._indices[format]
        where = ctypes.c_void_p(first_index * size) if first_index else None
        api = self.api
        if instances == 1 and not base_vertex and not first_instance:
            api.glDrawElements(mode, count, itype, where)
        elif first_instance:
            if base_vertex:
                if not self.has('glDrawElementsInstancedBaseVertexBaseInstance'):
                    raise DeviceUnavailable('a first instance needs desktop OpenGL 4.2')
                api.glDrawElementsInstancedBaseVertexBaseInstance(
                    mode, count, itype, where, instances, base_vertex, first_instance)
            else:
                if not self.has('glDrawElementsInstancedBaseInstance'):
                    raise DeviceUnavailable('a first instance needs desktop OpenGL 4.2')
                api.glDrawElementsInstancedBaseInstance(mode, count, itype, where, instances, first_instance)
        elif base_vertex:
            if not self.has('glDrawElementsBaseVertex'):
                raise DeviceUnavailable('a base vertex needs the base_vertex capability')
            if instances == 1:
                api.glDrawElementsBaseVertex(mode, count, itype, where, base_vertex)
            else:
                api.glDrawElementsInstancedBaseVertex(mode, count, itype, where, instances, base_vertex)
        else:
            api.glDrawElementsInstanced(mode, count, itype, where, instances)

    def draw_elements_from(self, topology: PrimitiveTopology, indices: Any, instances: int = 1) -> None:
        """Draw 32-bit ``indices`` held in client memory, ``instances`` times; the compatibility profile's form"""
        if not self.resources.fixed_function:
            raise DeviceUnavailable('indices in client memory need desktop OpenGL')
        indices = np.ascontiguousarray(indices, dtype=np.uint32)
        mode, itype = self._mode(topology), self.index_types[IndexFormat.UINT32]
        if instances == 1:
            self.api.glDrawElements(mode, indices.size, itype, indices)
        else:
            self.api.glDrawElementsInstanced(mode, indices.size, itype, indices, instances)

    def multi_draw_arrays(self, topology: PrimitiveTopology, firsts: IntRows, counts: IntRows) -> None:
        """Draw ``counts[i]`` vertices from ``firsts[i]`` for each ``i``"""
        mode = self._mode(topology)
        if len(firsts) != len(counts):
            raise ValueError('multi_draw_arrays has %d firsts and %d counts' % (len(firsts), len(counts)))
        if self.has('glMultiDrawArrays') and len(counts) > 1:
            self.api.glMultiDrawArrays(
                mode, np.asarray(firsts, dtype=np.int32), np.asarray(counts, dtype=np.int32), len(counts))
            return
        draw = self.api.glDrawArrays
        for first, count in zip(firsts, counts, strict=True):
            draw(mode, first, count)

    def multi_draw_elements(self, topology: PrimitiveTopology, counts: Sequence[int], first_indices: Sequence[int],
                            format: IndexFormat = IndexFormat.UINT32,
                            base_vertices: Optional[Sequence[int]] = None) -> None:
        """Draw ``counts[i]`` indices from index ``first_indices[i]`` with base vertex ``base_vertices[i]``, for each ``i``"""
        if len(first_indices) != len(counts) or (base_vertices is not None and len(base_vertices) != len(counts)):
            raise ValueError('multi_draw_elements has %d counts, %d first indices and %s base vertices'
                             % (len(counts), len(first_indices), None if base_vertices is None else len(base_vertices)))
        mode = self._mode(topology)
        itype = self.index_types[format]
        if len(counts) > 1:
            offsets = np.asarray(first_indices, dtype=np.int64) * format.size
            if base_vertices is not None and self.has('glMultiDrawElementsBaseVertex'):
                self.api.glMultiDrawElementsBaseVertex(
                    mode, np.asarray(counts, dtype=np.int32), itype, _pointers(offsets), len(counts),
                    np.asarray(base_vertices, dtype=np.int32))
                return
            if base_vertices is None and self.has('glMultiDrawElements'):
                self.api.glMultiDrawElements(
                    mode, np.asarray(counts, dtype=np.int32), itype, _pointers(offsets), len(counts))
                return
        for at, (count, first) in enumerate(zip(counts, first_indices, strict=True)):
            self.draw_elements(topology, count, format, first, 1, 0 if base_vertices is None else base_vertices[at])

    def draw_indirect(self, topology: PrimitiveTopology, offset: int = 0, indexed: Optional[IndexFormat] = None,
                      buffer: Any = None) -> None:
        """Draw with the arguments in the indirect buffer at byte ``offset``"""
        mode = self._mode(topology)
        if not self.has('glDrawArraysIndirect'):
            raise DeviceUnavailable('an indirect draw needs the indirect_draw capability')
        if buffer is not None:
            buffer.bind()
        where = ctypes.c_void_p(offset)
        if indexed is None:
            self.api.glDrawArraysIndirect(mode, where)
        else:
            self.api.glDrawElementsIndirect(mode, self.index_types[indexed], where)

    def multi_draw_indirect(self, topology: PrimitiveTopology, count: int, offset: int = 0,
                            indexed: Optional[IndexFormat] = None, buffer: Any = None, stride: int = 0) -> None:
        """Make ``count`` draws from the commands in the indirect buffer, the first at byte ``offset``"""
        mode = self._mode(topology)
        if not self.has('glDrawArraysIndirect'):
            raise DeviceUnavailable('an indirect draw needs the indirect_draw capability')
        if count <= 0:
            return
        if buffer is not None:
            buffer.bind()
        packed = _COMMAND_BYTES[indexed is not None]
        call = 'glMultiDrawArraysIndirect' if indexed is None else 'glMultiDrawElementsIndirect'
        if count > 1 and self.has(call):
            where = ctypes.c_void_p(offset)
            if indexed is None:
                self.api.glMultiDrawArraysIndirect(mode, where, count, stride)
            else:
                self.api.glMultiDrawElementsIndirect(mode, self.index_types[indexed], where, count, stride)
            return
        for number in range(count):
            self.draw_indirect(topology, offset + number * (stride or packed), indexed)

    # -- meshes -------------------------------------------------------------------------------
    def create_mesh(self, topology: PrimitiveTopology, vertex_buffers: Sequence[tuple[Any, VertexLayout]],
                    count: int, index_buffer: Any = None, index_format: IndexFormat = IndexFormat.UINT32) -> Mesh:
        """A :class:`Mesh` feeding the shader inputs of each layout from its buffer, indexed where there is an ``index_buffer``"""
        self._mode(topology)
        vao = self.resources.create_vertex_array()
        for buffer, layout in vertex_buffers:
            vao.layout(buffer, layout)
        if index_buffer is not None:
            vao.set_index_buffer(index_buffer)
        vao.unbind()
        return Mesh(self, vao, topology, vertex_buffers, count, None if index_buffer is None else index_format)


def _pointers(offsets: np.ndarray) -> Any:
    """The byte offsets of a multi-draw as the array of pointers its binding takes"""
    return (ctypes.c_void_p * len(offsets))(*[int(each) for each in offsets])


class Mesh:
    """A vertex array with the topology and counts that draw it: bound and drawn in one call.

    The vertex inputs of every layout in ``vertex_buffers`` and the index buffer are bound to the
    vertex array when the mesh is made.  ``count`` is the vertices, or the indices where the mesh is
    indexed (``index_format`` is then the format of its indices, and None otherwise).
    """

    __slots__ = ('_base_vertex', '_bind', '_kit', '_mode', '_unbind', 'count', 'index_format', 'topology', 'vao',
                 'vertex_buffers')

    def __init__(self, kit: DrawKit, vao: Any, topology: PrimitiveTopology,
                 vertex_buffers: Sequence[tuple[Any, VertexLayout]], count: int,
                 index_format: Optional[IndexFormat]) -> None:
        self._kit = kit
        self.vao = vao
        self._bind: Callable[[], None] = vao.bind
        self._unbind: Callable[[], None] = vao.unbind
        self._mode = kit._mode(topology)  # noqa: SLF001 the kit and its mesh are one module's two halves
        #: Whether the context the vertex array belongs to has a base-vertex draw, once a draw has asked.
        self._base_vertex: Optional[bool] = None
        self.topology = topology
        self.vertex_buffers = tuple(vertex_buffers)
        self.count = int(count)
        self.index_format = index_format

    def __repr__(self) -> str:
        return '<Mesh %s %d %s>' % (self.topology.value, self.count, 'indexed' if self.index_format else 'arrays')

    @property
    def id(self) -> int:
        """The vertex array's name"""
        return int(self.vao.id)

    def bind(self) -> None:
        """Bind the mesh's vertex array."""
        self._bind()

    def unbind(self) -> None:
        """Bind no vertex array."""
        self._unbind()

    def draw(self, instances: int = 1, first: int = 0, count: Optional[int] = None, base_vertex: int = 0,
             first_instance: int = 0, keep_bound: bool = False) -> None:
        """Bind, draw ``count`` vertices or indices from ``first``, ``instances`` times, and bind none"""
        kit = self._kit
        use = self.count - first if count is None else count
        self._bind()
        try:
            if self.index_format is None:
                kit.draw_arrays(self.topology, use, first, instances, first_instance)
            elif base_vertex and not self._can_offset_vertices():
                self._draw_after_moving_inputs(use, first, instances, base_vertex, first_instance)
            else:
                kit.draw_elements(self.topology, use, self.index_format, first, instances, base_vertex, first_instance)
        finally:
            if not keep_bound:
                self._unbind()

    def _can_offset_vertices(self) -> bool:
        """Whether a draw of this mesh can add a base vertex: the vertex array's context has the call, asked once."""
        supported = self._base_vertex
        if supported is None:
            supported = self._base_vertex = self._kit.has('glDrawElementsBaseVertex')
        return supported

    def _draw_after_moving_inputs(self, count: int, first: int, instances: int, base_vertex: int,
                                  first_instance: int) -> None:
        """Draw with a base vertex by pointing every per-vertex input ``base_vertex`` entries further in, and point them back

        Where the API has no base-vertex draw, an index that is to read vertex ``base + i`` reads
        vertex ``i`` of buffers that start ``base`` entries later.
        """
        assert self.index_format is not None
        kit = self._kit
        self._shift(base_vertex)
        try:
            kit.draw_elements(self.topology, count, self.index_format, first, instances, 0, first_instance)
        finally:
            self._shift(0)

    def _shift(self, entries: int) -> None:
        """Point each per-vertex input ``entries`` vertices into its buffer"""
        for buffer, layout in self.vertex_buffers:
            if layout.step is VertexStep.INSTANCE:
                continue
            shifted = VertexLayout(layout.stride, tuple(
                VertexAttribute(attribute.format, attribute.offset, attribute.location)
                for attribute in layout.attributes), layout.step)
            self.vao.layout(buffer, shifted, base_offset=entries * layout.stride)

    def set_instance_divisor(self, divisor: int) -> None:
        """Advance every per-instance input once every ``divisor`` instances, in place of every instance

        A shared draw of several views draws each instance once per view, and an input that advances
        once per ``divisor`` instances serves all of an instance's copies.
        """
        for _buffer, layout in self.vertex_buffers:
            if layout.step is VertexStep.INSTANCE:
                for attribute in layout.attributes:
                    self.vao.set_divisor(attribute.location, divisor)

    def delete(self) -> None:
        """Delete the vertex array; the buffers are the owner's."""
        self.vao.delete()
        self.vertex_buffers = ()

