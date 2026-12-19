"""Which memory type holds each kind of buffer, from the memory layouts of an integrated and two discrete devices (no device)."""
import pytest

from OpenGLContext.backends.vulkan.placement import (
    DEVICE_LOCAL, DISCRETE_RESIZABLE, DISCRETE_WINDOW, HOST_CACHED, HOST_COHERENT, HOST_VISIBLE, LAYOUTS, Backing, Kind, MemoryLayout, MemoryType,
    choose, kind_of)
from OpenGLContext.render.device import BufferHint, BufferUsage

GIB = 1 << 30
HOST = HOST_VISIBLE | HOST_COHERENT
EVERY = 0xFFFFFFFF

#: An integrated GPU (a Radeon APU under RADV): a heap in system memory with the host-visible types first, and a device-local window of it.
INTEGRATED = MemoryLayout(
    (MemoryType(HOST, 1), MemoryType(HOST | HOST_CACHED, 1), MemoryType(DEVICE_LOCAL, 0), MemoryType(DEVICE_LOCAL | HOST, 0)),
    (4 * GIB, 28 * GIB))

#: A discrete GPU without resizable BAR, and the same card with it.
DISCRETE = DISCRETE_WINDOW
RESIZABLE = DISCRETE_RESIZABLE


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


def test_the_layouts_a_device_is_asked_to_place_by_are_named():
    assert LAYOUTS == {'window': DISCRETE_WINDOW, 'resizable': DISCRETE_RESIZABLE}


class TestBacking:
    """The types of a device that shares its memory standing behind the types of a discrete card's layout."""

    #: A software rasteriser: one type that is everything.
    LAVAPIPE = MemoryLayout((MemoryType(DEVICE_LOCAL | HOST | HOST_CACHED, 0),), (8 * GIB,))

    def test_every_type_of_a_layout_is_backed_on_a_device_with_one_type(self):
        backing = Backing(DISCRETE, self.LAVAPIPE)
        assert backing.bits(1) == 0b111111
        assert [backing.type_for(index, 1) for index in range(6)] == [0] * 6

    def test_a_type_the_host_reaches_is_backed_by_memory_it_reaches(self):
        backing = Backing(DISCRETE, INTEGRATED)
        for index, each in enumerate(DISCRETE.types):
            made = backing.type_for(index, EVERY)
            assert INTEGRATED.types[made].flags & each.flags & HOST == each.flags & HOST

    def test_device_local_memory_is_backed_by_device_local_memory_where_the_device_has_it(self):
        backing = Backing(DISCRETE, INTEGRATED)
        assert INTEGRATED.types[backing.type_for(1, EVERY)].flags & DEVICE_LOCAL
        assert not INTEGRATED.types[backing.type_for(3, EVERY)].flags & DEVICE_LOCAL

    def test_a_type_the_resource_cannot_be_bound_to_is_backed_by_another_it_can(self):
        backing = Backing(DISCRETE, INTEGRATED)
        only_device_local = 1 << 2
        made = backing.type_for(1, only_device_local)
        assert made == 2
        assert backing.type_for(3, only_device_local) is None
        assert backing.bits(only_device_local) & 0b1000 == 0

    def test_the_bits_a_layout_offers_follow_the_types_that_can_be_backed(self):
        backing = Backing(DISCRETE, INTEGRATED)
        assert backing.bits(0) == 0
        assert backing.bits(EVERY) == 0b111111
