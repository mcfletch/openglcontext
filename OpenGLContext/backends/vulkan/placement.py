"""Which memory a buffer is placed in.

A device with memory of its own (a discrete GPU) reads device-local memory at the speed of its VRAM and
host-visible memory across the bus, so what a shader reads every frame (vertices, storage buffers, acceleration
structures and their scratch) belongs in device-local memory, written through a staging buffer, and only what the
host writes once and the GPU reads once (staging) or the GPU writes and the host reads (read-back) in host-visible
memory.  A device that shares its memory with the host (an integrated GPU, a software rasteriser) has one kind of
memory for both and every buffer is placed in the host-visible, coherent type as it always was.

:func:`kind_of` says what a buffer is for and :func:`choose` which memory type of a device holds that kind.  Both are
pure: the Vulkan constants are the specification's values, so a memory layout of any device can be made by hand and
tested.  A layout made by hand can also stand in for the device's own (:class:`Backing`), so that a machine whose memory is shared with the host
runs the placements of a discrete card.
"""
from __future__ import annotations

import enum
from collections.abc import Iterable
from typing import Any, NamedTuple, Optional

from OpenGLContext.render.device import BufferHint, BufferUsage

__all__ = ['DEVICE_LOCAL', 'DISCRETE_RESIZABLE', 'DISCRETE_WINDOW', 'HOST_CACHED', 'HOST_COHERENT', 'HOST_VISIBLE', 'LAYOUTS', 'Backing', 'MemoryLayout',
           'MemoryType', 'PLACEMENTS', 'Kind', 'STREAM_HEAP_MINIMUM', 'choose', 'kind_of', 'system_memory']

# VkMemoryPropertyFlagBits
DEVICE_LOCAL = 0x1
HOST_VISIBLE = 0x2
HOST_COHERENT = 0x4
HOST_CACHED = 0x8

#: The values of the device's ``placement`` setting: whether it has memory of its own is read from its type, ``discrete`` and ``unified`` say so.
PLACEMENTS = ('auto', 'discrete', 'unified')

#: The smallest heap of device-local, host-visible memory a stream buffer is placed in.  The window the host sees of the VRAM of a
#: device without resizable BAR is 256 MiB, which a few blocks of 64 MiB fill; with it the window is the whole of the VRAM.
STREAM_HEAP_MINIMUM = 1 << 30


class Kind(enum.Enum):
    """What a buffer's memory is for."""

    #: Host-visible and coherent: the buffer is read and written by the host and the GPU alike (a device with one kind of memory).
    HOST = 'host'
    #: Device-local: read by the GPU and written through staging.
    DEVICE = 'device'
    #: Device-local and host-visible where the host sees the whole of the VRAM, device-local otherwise: rewritten every frame.
    STREAM = 'stream'
    #: Host memory the GPU reads once: the source of a copy.
    STAGING = 'staging'
    #: Host memory the host reads: the target of a copy.
    READBACK = 'readback'

    @property
    def mapped(self) -> bool:
        """Whether the host reads and writes a buffer of this kind in place; a :attr:`DEVICE` buffer is written and read through a copy."""
        return self is not Kind.DEVICE


class MemoryType(NamedTuple):
    """One memory type: its ``VkMemoryPropertyFlags`` and the index of its heap."""

    flags: int
    heap: int


class MemoryLayout(NamedTuple):
    """The memory types of a device, and the size of each heap."""

    types: tuple[MemoryType, ...]
    heaps: tuple[int, ...]

    @classmethod
    def of(cls, properties: Any) -> MemoryLayout:
        """The layout a ``VkPhysicalDeviceMemoryProperties`` describes."""
        types, heaps = properties.memoryTypes, properties.memoryHeaps
        return cls(
            tuple(MemoryType(int(types[index].propertyFlags), int(types[index].heapIndex)) for index in range(int(properties.memoryTypeCount))),
            tuple(int(heaps[index].size) for index in range(int(properties.memoryHeapCount))))


_GIB = 1 << 30
_HOST = HOST_VISIBLE | HOST_COHERENT

#: A discrete GPU without resizable BAR, as the driver lists it: system memory types, the VRAM, and a 256 MiB window of the VRAM the host reaches.
DISCRETE_WINDOW = MemoryLayout(
    (MemoryType(0, 1), MemoryType(DEVICE_LOCAL, 0), MemoryType(DEVICE_LOCAL, 0), MemoryType(_HOST, 1), MemoryType(_HOST | HOST_CACHED, 1),
     MemoryType(DEVICE_LOCAL | _HOST, 2)),
    (8 * _GIB, 32 * _GIB, 256 << 20))

#: The same card with resizable BAR: the window of the VRAM is the VRAM.
DISCRETE_RESIZABLE = MemoryLayout(DISCRETE_WINDOW.types, (8 * _GIB, 32 * _GIB, 8 * _GIB))

#: The layouts that ``OPENGLCONTEXT_VULKAN_MEMORY`` names.
LAYOUTS = {'window': DISCRETE_WINDOW, 'resizable': DISCRETE_RESIZABLE}


class Backing:
    """The memory types of a device standing behind the types of a layout made by hand.

    A layout of a discrete card on a device that shares its memory says what a buffer is placed in; the memory is still the device's.  Each
    type of the layout is allocated from a type of the device that the host reaches as the layout's type says it does, and is mapped only where
    the layout's type is host-visible.  A type the layout does not offer the host is backed by memory the host could reach and is left unmapped.
    """

    def __init__(self, layout: MemoryLayout, real: MemoryLayout) -> None:
        self.layout = layout
        self.real = real
        self._candidates = tuple(self._backing_of(each) for each in layout.types)

    def _backing_of(self, wanted: MemoryType) -> tuple[int, ...]:
        """The indices of the real types that can stand for ``wanted``, those that are device-local as it is first."""
        needed = wanted.flags & (HOST_VISIBLE | HOST_COHERENT)
        fits = [index for index, each in enumerate(self.real.types) if each.flags & needed == needed]
        return tuple(sorted(fits, key=lambda index: (self.real.types[index].flags ^ wanted.flags) & DEVICE_LOCAL))

    def bits(self, real_bits: int) -> int:
        """The bits of the layout's types that a resource whose ``VkMemoryRequirements`` allow ``real_bits`` can be bound to."""
        return sum(1 << index for index in range(len(self.layout.types)) if self.type_for(index, real_bits) is not None)

    def type_for(self, index: int, real_bits: int) -> Optional[int]:
        """The index of the real type that backs type ``index`` of the layout for a resource allowed ``real_bits``; None where there is none."""
        return next((each for each in self._candidates[index] if real_bits & (1 << each)), None)


def _only(usage: BufferUsage, allowed: BufferUsage) -> bool:
    """Whether ``usage`` names something and nothing outside ``allowed``."""
    return bool(usage) and not usage & ~allowed


def kind_of(usage: BufferUsage, hint: Optional[BufferHint], discrete: bool) -> Kind:
    """The kind of memory a buffer of ``usage`` is placed in.

    ``hint`` says how often the contents change where the caller knows.  Without one, a uniform buffer is rewritten every frame and
    nothing else is guessed to be.  A device that shares its memory with the host places every buffer in :attr:`Kind.HOST`.
    """
    if not discrete:
        return Kind.HOST
    if hint is BufferHint.READBACK or _only(usage, BufferUsage.COPY_DST | BufferUsage.PIXEL_PACK):
        return Kind.READBACK
    if _only(usage, BufferUsage.COPY_SRC | BufferUsage.PIXEL_UNPACK):
        return Kind.STAGING
    if hint in (BufferHint.STREAM, BufferHint.DYNAMIC) or (hint is None and usage & BufferUsage.UNIFORM):
        return Kind.STREAM
    return Kind.DEVICE


def _first(layout: MemoryLayout, bits: int, wanted: int, unwanted: int = 0, heap_minimum: int = 0) -> Optional[int]:
    for index, each in enumerate(layout.types):
        if (bits & (1 << index) and each.flags & wanted == wanted and not each.flags & unwanted
                and layout.heaps[each.heap] >= heap_minimum):
            return index
    return None


def _preferences(kind: Kind) -> Iterable[tuple[int, int, int]]:
    """``(wanted, unwanted, smallest heap)`` of the memory types a kind is placed in, best first."""
    host = HOST_VISIBLE | HOST_COHERENT
    if kind is Kind.DEVICE or kind is Kind.STREAM:
        if kind is Kind.STREAM:
            yield DEVICE_LOCAL | host, 0, STREAM_HEAP_MINIMUM
        yield DEVICE_LOCAL, HOST_VISIBLE, 0
        yield DEVICE_LOCAL, 0, 0
    elif kind is Kind.STAGING:
        yield host, DEVICE_LOCAL, 0
    elif kind is Kind.READBACK:
        yield host | HOST_CACHED, DEVICE_LOCAL, 0
        yield host, DEVICE_LOCAL, 0
    yield host, 0, 0


def choose(layout: MemoryLayout, bits: int, kind: Kind, flags: Optional[int] = None) -> int:
    """The index of the memory type, among those ``bits`` allows, that holds a buffer of ``kind``.

    ``flags`` replaces the preferences of ``kind`` with one set of required properties (an image's).  :class:`LookupError` where no type has them.
    """
    if flags is not None:
        found = _first(layout, bits, flags)
        if found is None:
            raise LookupError('no memory type with the flags 0x%x' % (flags,))
        return found
    for wanted, unwanted, minimum in _preferences(kind):
        found = _first(layout, bits, wanted, unwanted, minimum)
        if found is not None:
            return found
    raise LookupError('no memory type holds a buffer placed as %s' % (kind.value,))


def system_memory(layout: MemoryLayout, bits: int, mapped: bool) -> Optional[int]:
    """The index of the memory type, among those ``bits`` allows, that is not device-local, for a resource the VRAM has no room for.

    None where there is none, as on a device that shares its memory.  ``mapped`` asks for one the host reads and writes in place.
    """
    return _first(layout, bits, HOST_VISIBLE | HOST_COHERENT if mapped else 0, DEVICE_LOCAL)
