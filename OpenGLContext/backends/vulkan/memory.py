"""Device memory shared among resources: large blocks, and the ranges of them each resource holds.

A driver limits how many allocations a device has, and each one is costly, so
:class:`MemoryPool` allocates blocks and hands out ranges of them.  It is given
the calls that allocate and free a block and names no graphics API; a ``key``
says what memory a block is (its type, and whether it holds buffers or images,
which are kept apart so that no granularity rule applies between them).
"""
from __future__ import annotations

import bisect
from collections.abc import Callable, Hashable
from typing import Any, NamedTuple, Optional

__all__ = ['BLOCK_SIZE', 'Allocation', 'MemoryPool', 'Ranges']

#: The size of a shared block; a resource of more than half of it has a block of its own.
BLOCK_SIZE = 64 * 1024 * 1024


class Ranges:
    """The free ranges of a block of ``size`` bytes."""

    def __init__(self, size: int) -> None:
        self.size = size
        #: ``(offset, size)`` of each free range, by offset.
        self._free: list[tuple[int, int]] = [(0, size)]
        #: The length of the longest free range, None until it is next asked for; a request longer than it is refused with no scan.
        self._longest: Optional[int] = size

    @property
    def empty(self) -> bool:
        """Whether nothing is taken."""
        return self._free == [(0, self.size)]

    def take(self, size: int, alignment: int) -> Optional[int]:
        """The offset of ``size`` bytes at a multiple of ``alignment``, from the first free range with room; None where there is none."""
        if self._longest is None:
            self._longest = max((length for _offset, length in self._free), default=0)
        if size > self._longest:
            return None
        for index, (offset, length) in enumerate(self._free):
            start = (offset + alignment - 1) // alignment * alignment
            after = start + size
            if after > offset + length:
                continue
            left = [(offset, start - offset)] if start > offset else []
            right = [(after, offset + length - after)] if offset + length > after else []
            self._free[index:index + 1] = left + right
            if length == self._longest:
                self._longest = None
            return start
        return None

    def give(self, offset: int, size: int) -> None:
        """Free the ``size`` bytes at ``offset``, joining them to the free ranges beside them."""
        index = bisect.bisect_left(self._free, (offset, 0))
        before = self._free[index - 1] if index else None
        after = self._free[index] if index < len(self._free) else None
        if (before is not None and before[0] + before[1] > offset) or (after is not None and after[0] < offset + size):
            raise ValueError('part of the %d bytes at %d is free already' % (size, offset))
        start, length, first, last = offset, size, index, index
        if before is not None and before[0] + before[1] == offset:
            start, length, first = before[0], length + before[1], index - 1
        if after is not None and after[0] == offset + size:
            length, last = length + after[1], index + 1
        self._free[first:last] = [(start, length)]
        if self._longest is not None:
            self._longest = max(self._longest, length)


class _Block:
    def __init__(self, handle: Any, size: int, shared: bool) -> None:
        self.handle = handle
        self.ranges = Ranges(size)
        self.shared = shared


class Allocation(NamedTuple):
    """``size`` bytes at ``offset`` of the block ``handle`` of the memory ``key``."""

    key: Hashable
    handle: Any
    offset: int
    size: int


class MemoryPool:
    """Blocks of each kind of memory, and the allocations made from them.

    ``allocate_block(key, size)`` makes a block and ``free_block(handle)`` frees one.  One empty
    shared block of a kind is kept, so that a resource made and destroyed each frame allocates once.
    """

    def __init__(self, allocate_block: Callable[[Any, int], Any], free_block: Callable[[Any], None],
                 block_size: int = BLOCK_SIZE) -> None:
        self._allocate_block = allocate_block
        self._free_block = free_block
        self.block_size = block_size
        self._blocks: dict[Hashable, list[_Block]] = {}

    @property
    def blocks(self) -> int:
        """How many blocks are allocated."""
        return sum(len(blocks) for blocks in self._blocks.values())

    def allocate(self, key: Hashable, size: int, alignment: int) -> Allocation:
        """``size`` bytes of the memory ``key`` at a multiple of ``alignment``."""
        blocks = self._blocks.setdefault(key, [])
        shared = size <= self.block_size // 2
        if shared:
            for block in blocks:
                if block.shared:
                    at = block.ranges.take(size, alignment)
                    if at is not None:
                        return Allocation(key, block.handle, at, size)
        length = self.block_size if shared else size
        block = _Block(self._allocate_block(key, length), length, shared)
        blocks.append(block)
        at = block.ranges.take(size, alignment)
        assert at is not None, 'a new block has room for what it was made for'
        return Allocation(key, block.handle, at, size)

    def release(self, allocation: Allocation) -> None:
        """Give back an allocation; a block left empty is freed unless it is the one kept."""
        blocks = self._blocks[allocation.key]
        block = next(each for each in blocks if each.handle == allocation.handle)
        block.ranges.give(allocation.offset, allocation.size)
        if not block.ranges.empty:
            return
        if block.shared and not any(each is not block and each.shared and each.ranges.empty for each in blocks):
            return
        blocks.remove(block)
        self._free_block(block.handle)

    def close(self) -> None:
        """Free every block."""
        for blocks in self._blocks.values():
            for block in blocks:
                self._free_block(block.handle)
        self._blocks.clear()
