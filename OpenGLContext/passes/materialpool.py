"""The material blocks of a context, in the pages of one pool, read by an index

A material's factors are one record of ``blocks.MATERIAL_WORDS`` words, which the lit
program reads from the uniform block at binding point 1 as element ``materialIndex`` of
an array of :data:`~OpenGLContext.render.blocks.MAX_INSTANCE_MATERIALS` records. Each
material holds a :class:`Slot`, a record of a :class:`Page`, and a draw binds the page
and sets the index in place of binding a buffer of the material's own. A run of shapes
with materials of their own binds one page for every ``capacity`` materials.

A page keeps its records as a NumPy array beside the GL buffer. A record is written
into the array where its material was packed or edited, and the next use of the page
uploads the span of records written since the last upload in one ``glBufferSubData``.
A material's slot is given back when the material is collected or the context lost, and
the next material to need one takes the lowest free record, so the pool grows to the
most materials alive at once and no further.
"""
from __future__ import annotations

import heapq
import logging
from collections.abc import Callable, Hashable
from typing import Any, Optional

import numpy as np

from OpenGLContext import contextresources, renderoptions
from OpenGLContext.render import blocks, resources
from OpenGLContext.render.device import BufferHint, BufferUsage

__all__ = ['MATERIAL_SLOTS', 'MaterialPool', 'Page', 'Slot', 'pool_for_context', 'pooled_now', 'pooling', 'slot_of']

log = logging.getLogger(__name__)


def pooling(source: Any) -> bool:
    """Whether materials are drawn from the pool: the definition's ``materialPool``, else ``OPENGLCONTEXT_MATERIAL_POOL``"""
    return renderoptions.flag(source, 'materialPool', renderoptions.env_flag_once('OPENGLCONTEXT_MATERIAL_POOL', False))


def pooled_now(source: Any) -> bool:
    """:func:`pooling` for a draw: the answer a pass holds for the frame (``poolingNow``), else asked afresh"""
    held = getattr(source, 'poolingNow', None)
    return pooling(source) if held is None else bool(held)


class Page:
    """One uniform buffer of ``capacity`` material records, and the copy of them held for uploading

    ``last_upload`` is the ``(first, end)`` records the latest :meth:`upload` wrote.
    """

    __slots__ = ('buffer', 'data', 'dirty', 'index', 'last_upload', 'stride')

    def __init__(self, index: int, capacity: int, words: int) -> None:
        self.index = index
        self.data = np.zeros((capacity, words), dtype=np.float32)
        self.stride = words * 4
        self.buffer = resources.create_buffer(BufferUsage.UNIFORM, size=self.data.nbytes, hint=BufferHint.DYNAMIC)
        #: The records ``[first, end)`` written and not yet uploaded, or None.
        self.dirty: Optional[tuple[int, int]] = None
        self.last_upload: Optional[tuple[int, int]] = None

    def write(self, index: int, record: np.ndarray) -> None:
        """Put ``record`` in slot ``index``, to be uploaded by the next :meth:`upload`"""
        self.data[index] = record
        span = self.dirty
        self.dirty = (index, index + 1) if span is None else (min(span[0], index), max(span[1], index + 1))

    def upload(self) -> None:
        """Write the records changed since the last upload to the buffer, in one call; nothing where none changed"""
        span = self.dirty
        if span is None:
            return
        first, end = span
        self.buffer.write(self.data[first:end], first * self.stride)
        self.last_upload = span
        self.dirty = None

    def bind(self, binding: int) -> None:
        """Upload what changed and bind the page at uniform binding ``binding``"""
        self.upload()
        self.buffer.bind_base(binding)

    def delete(self) -> None:
        """Delete the page's buffer"""
        self.buffer.delete()


class Slot:
    """One record of a page, held by the material whose block it carries"""

    __slots__ = ('index', 'page', 'pool')

    def __init__(self, pool: Optional['MaterialPool'], page: Page, index: int) -> None:
        self.pool = pool
        self.page = page
        self.index = index

    def write(self, record: np.ndarray) -> None:
        """Put the material's packed block in the record"""
        self.page.write(self.index, record)

    def release(self) -> None:
        """Give the record back to the pool; releasing it again does nothing"""
        pool, self.pool = self.pool, None
        if pool is not None:
            pool.give_back(self)


class MaterialPool:
    """The pages of one GL context's material records

    A page holds ``capacity`` records of ``words`` 4-byte words, the size of the array the
    lit program declares. Slots are taken lowest first, so the records in use fill the
    first pages and a page emptied by deletions is the last to be needed again.
    """

    def __init__(self, capacity: int = blocks.MAX_INSTANCE_MATERIALS, words: int = blocks.MATERIAL_WORDS) -> None:
        self.capacity = capacity
        self.words = words
        self.pages: list[Page] = []
        #: ``(page, record)`` of every record that no material holds, as a heap.
        self._free: list[tuple[int, int]] = []
        #: How many records materials hold.
        self.used = 0

    def acquire(self) -> Slot:
        """A record no material holds, in a page made for it where every page is full"""
        if not self._free:
            page = Page(len(self.pages), self.capacity, self.words)
            self.pages.append(page)
            self._free.extend((page.index, record) for record in range(self.capacity))
            heapq.heapify(self._free)
        page_at, record = heapq.heappop(self._free)
        self.used += 1
        return Slot(self, self.pages[page_at], record)

    def give_back(self, slot: Slot) -> None:
        """Make ``slot``'s record free for the next material"""
        self.used -= 1
        heapq.heappush(self._free, (slot.page.index, slot.index))

    def flush(self) -> None:
        """Upload every page that has records written and not yet uploaded"""
        for page in self.pages:
            page.upload()

    def delete(self) -> None:
        """Delete every page's buffer; the slots held are released into a pool with no pages"""
        for page in self.pages:
            page.delete()
        self.pages.clear()
        self._free.clear()
        self.used = 0


#: The pool of each context, made at its first material.
_POOLS: dict[Optional[contextresources.ContextKey], MaterialPool] = {}


def pool_for_context() -> MaterialPool:
    """The pool of the context that is current"""
    key = contextresources.context_key()
    found = _POOLS.get(key)
    if found is None:
        found = _POOLS[key] = MaterialPool()
    return found


def _context_lost() -> None:
    """Delete the pages of the context going away, which is current where it can be deleted from"""
    found = _POOLS.pop(contextresources.context_key(), None)
    if found is not None and contextresources.deletable():
        found.delete()


contextresources.on_context_lost(_context_lost)


def _release(slot: Slot) -> None:
    slot.release()


#: Each material's slot in each context, as ``{'slot': (slot, version)}``: given back when the material is collected or the context lost.
MATERIAL_SLOTS = contextresources.ContextNames('_materialSlots', _release, names=lambda entry: (entry[0],))


def slot_of(owner: Any, version: Hashable, pack: Callable[[], np.ndarray]) -> Slot:
    """The slot of ``owner``'s block in the current context, written again where ``version`` is not what it was written at

    ``pack()`` answers the block as a record of words. An owner that cannot hold an attribute has no slot, and a TypeError.
    """
    entries = MATERIAL_SLOTS.entries(owner)
    if entries is None:
        raise TypeError('%r cannot hold a material block' % (owner,))
    held = entries.get('slot')
    if held is None:
        slot = pool_for_context().acquire()
        slot.write(pack())
        entries['slot'] = (slot, version)
        return slot
    slot = held[0]
    if held[1] != version:
        slot.write(pack())
        entries['slot'] = (slot, version)
    return slot  # type: ignore[no-any-return] # the entry's first item is the slot


def stale(owner: Any) -> None:
    """Have ``owner``'s record written again, in every context that holds one, at its next :func:`slot_of`"""
    for entries in MATERIAL_SLOTS.in_every_context(owner):
        if 'slot' in entries:
            entries['slot'] = (entries['slot'][0], None)
