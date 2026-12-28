"""The table of textures the static store's draws read their maps from (``passes/device/maptables.py``)."""
import gc

import numpy as np
import pytest

from OpenGLContext.passes.device import maptables
from OpenGLContext.passes.device.maptables import MAP_TABLE_SIZE, ROW_BYTES, MapTable, with_row
from OpenGLContext.render.device import BufferBinding, TextureTableBinding


class Thing:
    """A texture, or what owns a row."""


class Buffer:
    def __init__(self, size):
        self.contents = bytearray(size)

    def write(self, data, offset=0):
        self.contents[offset:offset + len(data)] = data


class Group:
    def __init__(self, entries):
        self.entries = entries


class Device:
    """The calls a table makes of a device, kept."""

    def __init__(self):
        self.buffers, self.created, self.updates = [], [], []

    def create_buffer(self, usage, size):
        self.buffers.append(Buffer(size))
        return self.buffers[-1]

    def create_bind_group(self, pipeline, index, entries):
        self.created.append((pipeline, index, entries))
        return Group(entries)

    def update_texture_table(self, group, index, places):
        self.updates.append((index, dict(places)))
        return group


def rows_of(buffer):
    return np.frombuffer(bytes(buffer.contents), np.uint32).reshape(-1, ROW_BYTES // 4)


@pytest.fixture
def table():
    device = Device()
    return MapTable(device, white=Thing())


def maps(table, *named):
    """Six maps: ``named`` first and the table's white after."""
    return [*named, *([table.white] * (6 - len(named)))]


def test_a_row_names_the_place_of_each_of_its_maps(table):
    colour, normal = Thing(), Thing()
    owner = Thing()
    row = table.row_for(owner, [colour, table.white, normal, table.white, table.white, table.white])
    table.sync()
    places = rows_of(table.device.buffers[0])[row]
    assert places[0] != places[2] and 0 not in (places[0], places[2])
    assert list(places[[1, 3, 4, 5]]) == [0, 0, 0, 0]
    shown = table.group(None, 4).entries[0].textures
    assert shown[places[0]] is colour and shown[places[2]] is normal and shown[0] is table.white


def test_one_texture_has_one_place_however_many_rows_name_it(table):
    shared, one, other = Thing(), Thing(), Thing()
    first = table.row_for(one, maps(table, shared))
    second = table.row_for(other, maps(table, shared, Thing()))
    assert first != second
    assert table.places_used == 2
    assert table.row_for(other, maps(table, Thing())) == second


def test_the_places_and_row_of_collected_resources_are_given_back(table):
    owner, texture = Thing(), Thing()
    table.row_for(owner, maps(table, texture))
    table.sync()
    table.group(None, 4)
    assert table.places_used == 1 and table.rows_used == 1
    del owner
    gc.collect()
    assert table.places_used == 0 and table.rows_used == 0
    table.sync()
    [(index, places)] = table.device.updates
    assert index == 0 and list(places.values()) == [table.white]
    reused, newcomer = Thing(), Thing()
    assert table.row_for(newcomer, maps(table, reused)) == 0


def test_a_texture_held_by_two_rows_stays_until_both_are_collected(table):
    shared = Thing()
    first, second = Thing(), Thing()
    table.row_for(first, maps(table, shared))
    table.row_for(second, maps(table, shared))
    del first
    gc.collect()
    assert table.places_used == 1
    del second
    gc.collect()
    assert table.places_used == 0


def test_a_table_with_no_place_left_gives_no_row(table):
    keep = [Thing() for _ in range(MAP_TABLE_SIZE - 1)]
    owners = []
    for start in range(0, len(keep), 6):
        owners.append(Thing())
        assert table.row_for(owners[-1], maps(table, *keep[start:start + 6])) is not None
    assert table.row_for(Thing(), maps(table, Thing())) is None
    assert table.places_used == MAP_TABLE_SIZE - 1


def test_the_group_is_updated_only_for_what_changed(table):
    owner = Thing()
    table.row_for(owner, maps(table, Thing()))
    table.sync()
    group = table.group(None, 4)
    assert isinstance(group.entries[0], TextureTableBinding) and isinstance(group.entries[1], BufferBinding)
    table.sync()
    assert table.device.updates == []
    arrival = Thing()
    keeper = Thing()
    table.row_for(keeper, maps(table, arrival))
    table.sync()
    [(_, places)] = table.device.updates
    assert list(places.values()) == [arrival]


def test_a_buffer_that_grows_is_made_again_with_the_rows_it_held(table):
    owners = [Thing() for _ in range(1100)]
    for number, owner in enumerate(owners):
        table.row_for(owner, maps(table, table.white))
        if number == 0:
            table.sync()
            first = table.group(None, 4)
    table.sync()
    assert len(table.device.buffers) == 2 and len(table.device.buffers[1].contents) == 2 * len(table.device.buffers[0].contents)
    assert table.group(None, 4) is not first


def test_a_row_is_written_with_its_places_in_the_object_block_tail():
    tail = np.arange(20, dtype=np.float32).tobytes()
    made = np.frombuffer(with_row(tail, 37), np.float32)
    assert made[-3] == 37.0 and made[-4] == 16.0 and made[-1] == 19.0
    assert len(made) == 20


def test_the_slang_module_declares_the_size_of_the_table():
    from OpenGLContext.render import slang

    text = (slang.SLANG_DIR / '_lit_frame.slang').read_text(encoding='utf-8')
    assert '#define MAP_TABLE_SIZE %d' % maptables.MAP_TABLE_SIZE in text
