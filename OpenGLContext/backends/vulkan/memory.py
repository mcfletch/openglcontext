"""Device memory shared among resources: large blocks, and the ranges of them each resource holds.

A driver limits how many allocations a device has, and each one is costly, so
:class:`MemoryPool` allocates blocks and hands out ranges of them.  It is given
the calls that allocate and free a block and names no graphics API; a ``key``
says what memory a block is (its type, and whether it holds buffers or images,
which are kept apart so that no granularity rule applies between them).
"""
from __future__ import annotations

from collections.abc import Callable, Hashable
from typing import Any, NamedTuple, Optional

import numpy as np

__all__ = ['BLOCK_SIZE', 'Allocation', 'MemoryPool', 'Ranges']

#: The size of a shared block once a kind of memory has grown to it; a resource of more than half of it has a block of its own.
BLOCK_SIZE = 64 * 1024 * 1024


class Ranges:
    """The free ranges of a block of ``size`` bytes.

    The ranges are two arrays, the offset and the length of each in order of offset, so that finding the first with room for a request is
    one pass of NumPy over them however many alignment gaps and freed buffers have left.
    """

    def __init__(self, size: int) -> None:
        self.size = size
        self._offsets = np.array([0], np.int64)
        self._lengths = np.array([size], np.int64)
        #: The length of the longest free range, None until it is next asked for; a request longer than it is refused with no scan.
        self._longest: Optional[int] = size

    @property
    def empty(self) -> bool:
        """Whether nothing is taken."""
        return len(self._offsets) == 1 and int(self._offsets[0]) == 0 and int(self._lengths[0]) == self.size

    @property
    def free(self) -> int:
        """The bytes of every free range together."""
        return int(self._lengths.sum())

    def take(self, size: int, alignment: int) -> Optional[int]:
        """The offset of ``size`` bytes at a multiple of ``alignment``, from the first free range with room; None where there is none."""
        offsets, lengths = self._offsets, self._lengths
        if self._longest is None:
            self._longest = int(lengths.max(initial=0))
        if size > self._longest:
            return None
        starts = (offsets + (alignment - 1)) // alignment * alignment
        fits = starts + size <= offsets + lengths
        index = int(fits.argmax())
        if not fits[index]:
            return None
        offset, length, start = int(offsets[index]), int(lengths[index]), int(starts[index])
        after = start + size
        keep_offsets, keep_lengths = [], []
        if start > offset:
            keep_offsets.append(offset)
            keep_lengths.append(start - offset)
        if offset + length > after:
            keep_offsets.append(after)
            keep_lengths.append(offset + length - after)
        self._offsets = np.concatenate([offsets[:index], np.array(keep_offsets, np.int64), offsets[index + 1:]])
        self._lengths = np.concatenate([lengths[:index], np.array(keep_lengths, np.int64), lengths[index + 1:]])
        if length == self._longest:
            self._longest = None
        return start

    def give(self, offset: int, size: int) -> None:
        """Free the ``size`` bytes at ``offset``, joining them to the free ranges beside them."""
        offsets, lengths = self._offsets, self._lengths
        index = int(np.searchsorted(offsets, offset, side='left'))
        before = (int(offsets[index - 1]), int(lengths[index - 1])) if index else None
        after = (int(offsets[index]), int(lengths[index])) if index < len(offsets) else None
        if (before is not None and before[0] + before[1] > offset) or (after is not None and after[0] < offset + size):
            raise ValueError('part of the %d bytes at %d is free already' % (size, offset))
        start, length, first, last = offset, size, index, index
        if before is not None and before[0] + before[1] == offset:
            start, length, first = before[0], length + before[1], index - 1
        if after is not None and after[0] == offset + size:
            length, last = length + after[1], index + 1
        self._offsets = np.concatenate([offsets[:first], np.array([start], np.int64), offsets[last:]])
        self._lengths = np.concatenate([lengths[:first], np.array([length], np.int64), lengths[last:]])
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

    The first shared block of a kind is ``first_block_size`` (a sixteenth of ``block_size`` unless given), and each one
    made after it twice the one before, up to ``block_size``: a program with a few small resources of a kind holds a few
    megabytes for them, and one with many reaches full blocks after a few.
    """

    def __init__(self, allocate_block: Callable[[Any, int], Any], free_block: Callable[[Any], None],
                 block_size: int = BLOCK_SIZE, first_block_size: Optional[int] = None) -> None:
        self._allocate_block = allocate_block
        self._free_block = free_block
        self.block_size = block_size
        self.first_block_size = min(block_size, first_block_size or max(1, block_size // 16))
        self._blocks: dict[Hashable, list[_Block]] = {}
        #: The size of the newest shared block of each kind.
        self._grown: dict[Hashable, int] = {}

    @property
    def blocks(self) -> int:
        """How many blocks are allocated."""
        return sum(len(blocks) for blocks in self._blocks.values())

    def held(self) -> tuple[int, int]:
        """The bytes of every block, and how many of those no resource has."""
        blocks = [block for kind in self._blocks.values() for block in kind]
        return sum(block.ranges.size for block in blocks), sum(block.ranges.free for block in blocks)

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
        length = self._next_shared(key, size) if shared else size
        block = _Block(self._allocate_block(key, length), length, shared)
        if shared:
            self._grown[key] = length
        blocks.append(block)
        at = block.ranges.take(size, alignment)
        assert at is not None, 'a new block has room for what it was made for'
        return Allocation(key, block.handle, at, size)

    def _next_shared(self, key: Hashable, size: int) -> int:
        """The size of the next shared block of ``key``, which holds ``size`` bytes: twice the one before, up to :attr:`block_size`."""
        before = self._grown.get(key)
        length = self.first_block_size if before is None else min(self.block_size, 2 * before)
        while length < size:
            length = min(self.block_size, 2 * length)
        return length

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

    def trim(self) -> None:
        """Free the empty blocks that are kept for the next resource of their kind."""
        for blocks in self._blocks.values():
            for block in [each for each in blocks if each.ranges.empty]:
                blocks.remove(block)
                self._free_block(block.handle)

    def close(self) -> None:
        """Free every block."""
        for blocks in self._blocks.values():
            for block in blocks:
                self._free_block(block.handle)
        self._blocks.clear()
        self._grown.clear()
