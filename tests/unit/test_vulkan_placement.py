"""Which memory type holds each kind of buffer, from the memory layouts of an integrated and two discrete devices (no device)."""
import pytest

from OpenGLContext.backends.vulkan.placement import (
    DEVICE_LOCAL, HOST_CACHED, HOST_COHERENT, HOST_VISIBLE, Kind, MemoryLayout, MemoryType, choose, kind_of)
from OpenGLContext.render.device import BufferHint, BufferUsage

GIB = 1 << 30
HOST = HOST_VISIBLE | HOST_COHERENT
EVERY = 0xFFFFFFFF

#: An integrated GPU (a Radeon APU under RADV): a heap in system memory with the host-visible types first, and a device-local window of it.
INTEGRATED = MemoryLayout(
    (MemoryType(HOST, 1), MemoryType(HOST | HOST_CACHED, 1), MemoryType(DEVICE_LOCAL, 0), MemoryType(DEVICE_LOCAL | HOST, 0)),
    (4 * GIB, 28 * GIB))

#: A discrete GPU without resizable BAR (an RTX 3060 Ti as the driver lists it): the system memory types come before the 256 MiB window of the VRAM.
DISCRETE = MemoryLayout(
    (MemoryType(0, 1), MemoryType(DEVICE_LOCAL, 0), MemoryType(DEVICE_LOCAL, 0), MemoryType(HOST, 1), MemoryType(HOST | HOST_CACHED, 1),
     MemoryType(DEVICE_LOCAL | HOST, 2)),
    (8 * GIB, 32 * GIB, 256 << 20))

#: The same card with resizable BAR: the window of the VRAM is the VRAM.
RESIZABLE = MemoryLayout(DISCRETE.types[:5] + (MemoryType(DEVICE_LOCAL | HOST, 2),), (8 * GIB, 32 * GIB, 8 * GIB))


def flags_of(layout, index):
    return layout.types[index].flags


def test_a_device_that_shares_its_memory_places_every_buffer_in_the_first_host_visible_coherent_type():
    assert choose(INTEGRATED, EVERY, Kind.HOST) == 0
    assert choose(DISCRETE, EVERY, Kind.HOST) == 3


def test_a_device_that_shares_its_memory_places_every_usage_as_host():
    for usage in (BufferUsage.VERTEX, BufferUsage.STORAGE, BufferUsage.COPY_SRC, BufferUsage.COPY_DST, BufferUsage.UNIFORM):
        assert kind_of(usage, None, False) is Kind.HOST


@pytest.mark.parametrize('usage', [BufferUsage.VERTEX, BufferUsage.INDEX | BufferUsage.COPY_DST, BufferUsage.STORAGE, BufferUsage.STORAGE | BufferUsage.INDIRECT])
def test_what_a_shader_reads_is_device_local_on_a_discrete_device(usage):
    kind = kind_of(usage, None, True)
    assert kind is Kind.DEVICE and not kind.mapped
    for layout in (DISCRETE, RESIZABLE):
        found = choose(layout, EVERY, kind)
        assert flags_of(layout, found) & DEVICE_LOCAL and not flags_of(layout, found) & HOST_VISIBLE


def test_staging_is_host_memory_and_not_the_window_of_the_vram():
    kind = kind_of(BufferUsage.COPY_SRC, None, True)
    assert kind is Kind.STAGING and kind.mapped
    for layout in (DISCRETE, RESIZABLE):
        found = choose(layout, EVERY, kind)
        assert flags_of(layout, found) & HOST == HOST and not flags_of(layout, found) & DEVICE_LOCAL


def test_a_read_back_is_cached_host_memory_where_the_device_has_it():
    kind = kind_of(BufferUsage.COPY_DST, None, True)
    assert kind is Kind.READBACK
    assert choose(DISCRETE, EVERY, kind) == 4
    assert kind_of(BufferUsage.STORAGE, BufferHint.READBACK, True) is Kind.READBACK


def test_a_read_back_takes_uncached_host_memory_where_there_is_no_cached_type():
    layout = MemoryLayout(DISCRETE.types[:4], DISCRETE.heaps)
    assert choose(layout, EVERY, Kind.READBACK) == 3


def test_a_stream_buffer_is_in_the_window_of_the_vram_only_where_that_is_the_vram():
    kind = kind_of(BufferUsage.UNIFORM, None, True)
    assert kind is Kind.STREAM
    assert choose(RESIZABLE, EVERY, kind) == 5
    assert flags_of(DISCRETE, choose(DISCRETE, EVERY, kind)) & HOST_VISIBLE == 0
    assert kind_of(BufferUsage.STORAGE, BufferHint.STREAM, True) is Kind.STREAM
    assert kind_of(BufferUsage.UNIFORM, BufferHint.STATIC, True) is Kind.DEVICE


def test_a_buffer_takes_the_next_best_type_where_the_best_is_not_among_those_it_can_be_bound_to():
    only_system = 1 << 3
    assert choose(DISCRETE, only_system, Kind.DEVICE) == 3
    assert choose(DISCRETE, 1 << 2, Kind.DEVICE) == 2


def test_no_type_with_the_flags_is_an_error():
    with pytest.raises(LookupError):
        choose(MemoryLayout((MemoryType(DEVICE_LOCAL, 0),), (GIB,)), EVERY, Kind.STAGING)
    with pytest.raises(LookupError):
        choose(DISCRETE, EVERY, Kind.HOST, flags=HOST_CACHED | DEVICE_LOCAL)
    assert choose(DISCRETE, EVERY, Kind.HOST, flags=DEVICE_LOCAL) == 1
