"""Static meshes held in shared buffers, so a run of them is drawn with one call.

A mesh a pass draws on its own has a vertex array and buffers of its own, and
each draw is a call: a streamed world's tiles are a few dozen meshes each, and
the draws of a frame are the tiles in view times that. A mesh that never changes
(:attr:`PBRMesh.static <OpenGLContext.scenegraph.pbrmesh.PBRMesh.static>`) is
kept instead in a :class:`MeshPool`: a few large buffers, one vertex array each,
with every such mesh a range of them. Meshes of one pool draw through one
vertex array, so the draws a pass makes one after another with the same state
(:class:`DrawQueue`) go to the backend as one multi-draw call
(:func:`OpenGLContext.render.draws.multi_draw_elements`).

:class:`RangeAllocator` and :class:`DrawQueue` hold no GL.
"""
from __future__ import annotations

import bisect
import threading
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from OpenGLContext.render import draws, resources
from OpenGLContext.render.device import (
    BufferHint, BufferUsage, IndexFormat, PrimitiveTopology, VertexAttribute, VertexFormat, VertexLayout,
)

__all__ = ['DrawQueue', 'MeshPool', 'PoolSet', 'PoolSlot', 'RangeAllocator', 'multi_draw_arguments']

#: Vertices and indices a pool's buffers hold before another is made. A mesh larger than
#: this is drawn on its own.
VERTEX_CAPACITY = 4 * 1024 * 1024
INDEX_CAPACITY = 12 * 1024 * 1024

#: Bytes in an index.
INDEX_BYTES = 4

#: The vertex format of an attribute of 1 to 4 floats.
_FLOAT_FORMATS = {
    1: VertexFormat.FLOAT32, 2: VertexFormat.FLOAT32X2, 3: VertexFormat.FLOAT32X3, 4: VertexFormat.FLOAT32X4,
}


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

    def grow(self, capacity: int) -> None:
        """Make ``capacity`` units the whole, the added units free and joined to a free range that ends at the old end"""
        if capacity < self.capacity:
            raise ValueError('an allocator of %d units cannot shrink to %d' % (self.capacity, capacity))
        old, self.capacity = self.capacity, capacity
        if capacity > old:
            self.release(old, capacity - old)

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
    #: Set by the pool, under its lock, once the ranges are back in the allocators.
    freed: bool = False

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

    :meth:`reserve` and :meth:`release` may be called from any thread, a collector's included. A release is queued and
    the ranges are returned by whichever call next holds the pool's lock; a release that finds the lock held leaves
    its slot to the holder's next call, so a finalizer that runs inside :meth:`reserve` never waits on the thread it
    interrupted.
    """

    def __init__(self, layout: tuple[tuple[str, int, int], ...], *, vertices: int = VERTEX_CAPACITY,
                 indices: int = INDEX_CAPACITY) -> None:
        self.layout = layout
        self.vertex_capacity = vertices
        self.index_capacity = indices
        self.vertex_ranges = RangeAllocator(vertices)
        self.index_ranges = RangeAllocator(indices)
        self._lock = threading.Lock()
        self._returned: deque[PoolSlot] = deque()
        self.vao: Optional[resources.VertexArrayObject] = None
        self.buffers: dict[str, resources.BufferObject] = {}
        self.index_buffer: Optional[resources.BufferObject] = None

    def __repr__(self) -> str:
        return 'MeshPool(%d of %d vertices, %d of %d indices)' % (
            self.vertex_capacity - self.vertex_ranges.free, self.vertex_capacity,
            self.index_capacity - self.index_ranges.free, self.index_capacity)

    def add(self, arrays: dict[str, np.ndarray], indices: np.ndarray) -> Optional[PoolSlot]:
        """Put a mesh in, with the context current: its attribute ``arrays`` by name and its ``indices``

        None where the pool has no room for it.
        """
        count = len(next(iter(arrays.values())))
        slot = self.reserve(count, len(indices))
        if slot is None:
            return None
        base, first = slot.base_vertex, slot.first_index
        if self.vao is None:
            self._make()
        assert self.index_buffer is not None
        for name, _location, size in self.layout:
            data = np.ascontiguousarray(arrays[name], dtype=np.float32)
            self.buffers[name].write(data, base * size * 4)
        self.index_buffer.write(np.ascontiguousarray(indices, dtype=np.uint32), first * INDEX_BYTES)
        return slot

    def reserve(self, vertex_count: int, index_count: int) -> Optional[PoolSlot]:
        """A slot of ``vertex_count`` vertices and ``index_count`` indices, with no GL; None where the pool has no room"""
        with self._lock:
            self._take_back()
            base = self.vertex_ranges.allocate(vertex_count)
            if base is None:
                return None
            first = self.index_ranges.allocate(index_count)
            if first is None:
                self.vertex_ranges.release(base, vertex_count)
                return None
            return PoolSlot(self, base, vertex_count, first, index_count)

    def _make(self) -> None:
        self.vao = resources.create_vertex_array()
        for name, location, size in self.layout:
            buffer = resources.create_buffer(
                BufferUsage.VERTEX, self.vertex_capacity * size * 4, hint=BufferHint.DYNAMIC)
            self.buffers[name] = buffer
            self.vao.attribute(location, buffer, _FLOAT_FORMATS[size])
        self.index_buffer = resources.create_buffer(
            BufferUsage.INDEX, self.index_capacity * INDEX_BYTES, hint=BufferHint.DYNAMIC)
        self.vao.set_index_buffer(self.index_buffer)
        self.vao.unbind()

    def vertex_inputs(self) -> list[tuple[resources.BufferObject, VertexLayout]]:
        """The pool's vertex buffers with the layout of each, for a mesh that reads them beside inputs of its own

        An instanced run (:mod:`~OpenGLContext.passes.instanceruns`) draws the pool's meshes with per-instance
        attributes the pool's own vertex array has no place for. Empty until the first mesh is put in.
        """
        return [(self.buffers[name], VertexLayout(size * 4, (VertexAttribute(_FLOAT_FORMATS[size], 0, location),)))
                for name, location, size in self.layout if name in self.buffers]

    def draw(self, slots: Sequence[PoolSlot], primitive: int, copies: int = 0) -> None:
        """Draw ``slots``' meshes in one call, with the context current; each ``copies`` times where that is more than 0

        ``primitive`` is a primitive mode as glTF numbers them.
        """
        assert self.vao is not None
        topology = PrimitiveTopology.from_mode(primitive)
        self.vao.bind()
        try:
            if copies:
                for slot in slots:
                    draws.draw_elements(topology, slot.index_count, IndexFormat.UINT32, slot.first_index,
                                        copies, slot.base_vertex)
            else:
                counts, firsts, bases = multi_draw_arguments(slots)
                draws.multi_draw_elements(topology, counts, firsts, IndexFormat.UINT32, bases)
        finally:
            self.vao.unbind()

    def release(self, slot: PoolSlot) -> None:
        """Give back a slot's ranges; no GL, from any thread"""
        self._returned.append(slot)
        if self._lock.acquire(blocking=False):
            try:
                self._take_back()
            finally:
                self._lock.release()

    def _take_back(self) -> None:
        """Return the queued slots' ranges to the allocators; the caller holds the lock"""
        while True:
            try:
                slot = self._returned.popleft()
            except IndexError:
                return
            if not slot.freed:
                slot.freed = True
                self.vertex_ranges.release(slot.base_vertex, slot.vertex_count)
                self.index_ranges.release(slot.first_index, slot.index_count)

    def delete(self) -> None:
        """Delete the buffers and the vertex array, with the context current"""
        if self.vao is not None:
            assert self.index_buffer is not None
            self.vao.delete()
            for buffer in (*self.buffers.values(), self.index_buffer):
                buffer.delete()
            self.vao = None
            self.buffers = {}
            self.index_buffer = None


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


def multi_draw_arguments(slots: Sequence[PoolSlot]) -> tuple[list[int], list[int], list[int]]:
    """The index counts, first indices and base vertices of the multi-draw that draws ``slots``"""
    return ([s.index_count for s in slots], [s.first_index for s in slots], [s.base_vertex for s in slots])
