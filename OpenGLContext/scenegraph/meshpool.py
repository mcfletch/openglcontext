"""Static meshes held in shared buffers, so a run of them is drawn with one call.

A mesh a pass draws on its own has a vertex array and buffers of its own, and
each draw is a call: a streamed world's tiles are a few dozen meshes each, and
the draws of a frame are the tiles in view times that. A mesh that never changes
(:attr:`PBRMesh.static <OpenGLContext.scenegraph.pbrmesh.PBRMesh.static>`) is
kept instead in a :class:`MeshPool`: a few large buffers, one vertex array each,
with every such mesh a range of them. Meshes of one pool draw through one
vertex array, so the draws a pass makes one after another with the same state
(:class:`DrawQueue`) go to GL as one ``glMultiDrawElementsBaseVertex`` call.

:class:`RangeAllocator` and :class:`DrawQueue` hold no GL.
"""
from __future__ import annotations

import bisect
import ctypes
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

__all__ = ['DrawQueue', 'MeshPool', 'PoolSet', 'PoolSlot', 'RangeAllocator', 'multi_draw_arguments']

#: Vertices and indices a pool's buffers hold before another is made. A mesh larger than
#: this is drawn on its own.
VERTEX_CAPACITY = 4 * 1024 * 1024
INDEX_CAPACITY = 12 * 1024 * 1024

#: Bytes in an index.
INDEX_BYTES = 4


class RangeAllocator:
    """First-fit allocation of ranges of ``capacity`` units, with ranges that touch joined when they are freed"""

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self._starts: list[int] = [0]
        self._sizes: list[int] = [capacity]

    @property
    def free(self) -> int:
        """Units not allocated"""
        return sum(self._sizes)

    def allocate(self, size: int) -> Optional[int]:
        """The start of a free range of ``size`` units, now taken; None where there is none that long"""
        if size <= 0:
            raise ValueError('a range has at least one unit, not %r' % (size,))
        for i, available in enumerate(self._sizes):
            if available >= size:
                start = self._starts[i]
                if available == size:
                    del self._starts[i], self._sizes[i]
                else:
                    self._starts[i] += size
                    self._sizes[i] -= size
                return start
        return None

    def release(self, start: int, size: int) -> None:
        """Give back the range of ``size`` units from ``start``"""
        i = bisect.bisect_left(self._starts, start)
        if i > 0 and self._starts[i - 1] + self._sizes[i - 1] > start:
            raise ValueError('the range at %d overlaps a free one' % (start,))
        if i < len(self._starts) and start + size > self._starts[i]:
            raise ValueError('the range at %d overlaps a free one' % (start,))
        self._starts.insert(i, start)
        self._sizes.insert(i, size)
        if i + 1 < len(self._starts) and self._starts[i] + self._sizes[i] == self._starts[i + 1]:
            self._sizes[i] += self._sizes[i + 1]
            del self._starts[i + 1], self._sizes[i + 1]
        if i > 0 and self._starts[i - 1] + self._sizes[i - 1] == self._starts[i]:
            self._sizes[i - 1] += self._sizes[i]
            del self._starts[i], self._sizes[i]


@dataclass(eq=False)
class PoolSlot:
    """Where a mesh is in a pool: the vertices from ``base_vertex``, the indices from ``first_index``"""

    pool: 'MeshPool'
    base_vertex: int
    vertex_count: int
    first_index: int
    index_count: int
    released: bool = False

    @property
    def byte_offset(self) -> int:
        """Where the indices start in the index buffer, bytes"""
        return self.first_index * INDEX_BYTES

    def release(self) -> None:
        """Give the ranges back; the mesh is no longer drawn through the pool"""
        if not self.released:
            self.released = True
            self.pool.release(self)


class DrawQueue:
    """Draws of meshes in one pool, held until they are made together

    ``flush`` is called with the pool and the slots queued, and makes them as one call. A draw into another pool,
    or into the same pool as another primitive, flushes what is held first.
    """

    def __init__(self, flush: Callable[[Any, Sequence[PoolSlot], int], None]) -> None:
        self._flush = flush
        self.pool: Optional[MeshPool] = None
        self.primitive = 0
        self.slots: list[PoolSlot] = []

    def __len__(self) -> int:
        return len(self.slots)

    def add(self, slot: PoolSlot, primitive: int) -> None:
        """Queue a draw of ``slot``'s mesh"""
        if self.slots and (slot.pool is not self.pool or primitive != self.primitive):
            self.flush()
        self.pool = slot.pool
        self.primitive = primitive
        self.slots.append(slot)

    def flush(self) -> int:
        """Make the queued draws; how many there were"""
        slots, self.slots = self.slots, []
        if slots:
            assert self.pool is not None
            self._flush(self.pool, slots, self.primitive)
        return len(slots)


class MeshPool:
    """A vertex array and the buffers behind it, holding many meshes' vertices and indices

    ``layout`` is the attributes the buffers hold, ``(name, location, size)`` in floats each; a mesh with other
    attributes goes in another pool. The buffers are made, with the context current, by the first mesh put in.
    """

    def __init__(self, layout: tuple[tuple[str, int, int], ...], *, vertices: int = VERTEX_CAPACITY,
                 indices: int = INDEX_CAPACITY) -> None:
        self.layout = layout
        self.vertex_capacity = vertices
        self.index_capacity = indices
        self.vertex_ranges = RangeAllocator(vertices)
        self.index_ranges = RangeAllocator(indices)
        self.vao = 0
        self.buffers: dict[str, int] = {}
        self.index_buffer = 0

    def __repr__(self) -> str:
        return 'MeshPool(%d of %d vertices, %d of %d indices)' % (
            self.vertex_capacity - self.vertex_ranges.free, self.vertex_capacity,
            self.index_capacity - self.index_ranges.free, self.index_capacity)

    def add(self, arrays: dict[str, np.ndarray], indices: np.ndarray) -> Optional[PoolSlot]:
        """Put a mesh in, with the context current: its attribute ``arrays`` by name and its ``indices``

        None where the pool has no room for it.
        """
        count = len(next(iter(arrays.values())))
        base = self.vertex_ranges.allocate(count)
        if base is None:
            return None
        first = self.index_ranges.allocate(len(indices))
        if first is None:
            self.vertex_ranges.release(base, count)
            return None
        if not self.vao:
            self._make()
        from OpenGL.GL import (
            GL_ARRAY_BUFFER, GL_ELEMENT_ARRAY_BUFFER, glBindBuffer, glBindVertexArray, glBufferSubData,
        )
        glBindVertexArray(self.vao)
        for name, _location, size in self.layout:
            data = np.ascontiguousarray(arrays[name], dtype=np.float32)
            glBindBuffer(GL_ARRAY_BUFFER, self.buffers[name])
            glBufferSubData(GL_ARRAY_BUFFER, base * size * 4, data.nbytes, data)
        data = np.ascontiguousarray(indices, dtype=np.uint32)
        glBufferSubData(GL_ELEMENT_ARRAY_BUFFER, first * INDEX_BYTES, data.nbytes, data)
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        return PoolSlot(self, base, count, first, len(indices))

    def _make(self) -> None:
        from OpenGL.GL import (
            GL_ARRAY_BUFFER, GL_DYNAMIC_DRAW, GL_ELEMENT_ARRAY_BUFFER, GL_FALSE, GL_FLOAT, glBindBuffer,
            glBindVertexArray, glBufferData, glEnableVertexAttribArray, glGenBuffers, glGenVertexArrays,
            glVertexAttribPointer,
        )
        self.vao = int(glGenVertexArrays(1))
        glBindVertexArray(self.vao)
        for name, location, size in self.layout:
            buffer = int(glGenBuffers(1))
            self.buffers[name] = buffer
            glBindBuffer(GL_ARRAY_BUFFER, buffer)
            glBufferData(GL_ARRAY_BUFFER, self.vertex_capacity * size * 4, None, GL_DYNAMIC_DRAW)
            glEnableVertexAttribArray(location)
            glVertexAttribPointer(location, size, GL_FLOAT, GL_FALSE, 0, None)
        self.index_buffer = int(glGenBuffers(1))
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, self.index_buffer)
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, self.index_capacity * INDEX_BYTES, None, GL_DYNAMIC_DRAW)
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)

    def draw(self, slots: Sequence[PoolSlot], primitive: int, copies: int = 0) -> None:
        """Draw ``slots``' meshes in one call, with the context current; each ``copies`` times where that is more than 0"""
        from OpenGL.GL import (
            GL_UNSIGNED_INT, glBindVertexArray, glDrawElementsInstancedBaseVertex, glMultiDrawElementsBaseVertex,
        )
        glBindVertexArray(self.vao)
        if copies:
            for slot in slots:
                glDrawElementsInstancedBaseVertex(primitive, slot.index_count, GL_UNSIGNED_INT,
                                                  ctypes.c_void_p(slot.byte_offset), copies, slot.base_vertex)
        else:
            counts, offsets, bases = multi_draw_arguments(slots)
            glMultiDrawElementsBaseVertex(primitive, counts, GL_UNSIGNED_INT, offsets, len(slots), bases)
        glBindVertexArray(0)

    def release(self, slot: PoolSlot) -> None:
        """Give back a slot's ranges; no GL"""
        self.vertex_ranges.release(slot.base_vertex, slot.vertex_count)
        self.index_ranges.release(slot.first_index, slot.index_count)

    def delete(self) -> None:
        """Delete the buffers and the vertex array, with the context current"""
        from OpenGL.GL import glDeleteBuffers, glDeleteVertexArrays
        if self.vao:
            glDeleteVertexArrays(1, np.array([self.vao], np.uint32))
            names = np.array([*self.buffers.values(), self.index_buffer], np.uint32)
            glDeleteBuffers(len(names), names)
            self.vao = 0
            self.buffers = {}


class PoolSet:
    """A context's pools, one or more for each layout"""

    def __init__(self, *, vertices: int = VERTEX_CAPACITY, indices: int = INDEX_CAPACITY) -> None:
        self.vertices = vertices
        self.indices = indices
        self.pools: dict[tuple[tuple[str, int, int], ...], list[MeshPool]] = {}

    def add(self, layout: tuple[tuple[str, int, int], ...], arrays: dict[str, np.ndarray],
            indices: np.ndarray) -> Optional[PoolSlot]:
        """Put a mesh in a pool of ``layout``, making one where none has room; None where the mesh is too large for any"""
        count = len(next(iter(arrays.values())))
        if count > self.vertices or len(indices) > self.indices:
            return None
        pools = self.pools.setdefault(layout, [])
        for pool in pools:
            slot = pool.add(arrays, indices)
            if slot is not None:
                return slot
        pool = MeshPool(layout, vertices=self.vertices, indices=self.indices)
        pools.append(pool)
        return pool.add(arrays, indices)

    def delete(self) -> None:
        """Delete every pool's buffers, with the context current"""
        for pools in self.pools.values():
            for pool in pools:
                pool.delete()
        self.pools = {}


def multi_draw_arguments(slots: Sequence[PoolSlot]) -> tuple[np.ndarray, Any, np.ndarray]:
    """The ``count``, ``indices`` and ``basevertex`` arrays of ``glMultiDrawElementsBaseVertex`` for ``slots``"""
    counts = np.fromiter((s.index_count for s in slots), dtype=np.int32, count=len(slots))
    offsets = (ctypes.c_void_p * len(slots))(*(s.byte_offset for s in slots))
    bases = np.fromiter((s.base_vertex for s in slots), dtype=np.int32, count=len(slots))
    return counts, offsets, bases
