"""The maps of the static store's draws held in one table, so that draws differing only in their textures are one
multi-draw.

A device that indexes a table of textures (:attr:`~OpenGLContext.render.device.Device.texture_table_size`) lets a lit
shader read a map from ``map_table[place]``.  :class:`MapTable` gives each texture a place in the table and each set of
six maps (a :class:`~OpenGLContext.passes.device.framedraws.Resources`) a row of the ``table_materials`` buffer holding
the places of its maps.  A draw names its row in ``Object.scope.y`` (:func:`with_row`), and the shader of the ``TABLE``
variant of ``pbr_lit.slang`` finds its textures from it.  A place or a row is held for as long as the resources that own
it live.

The table's bind group is updated before a frame records its commands (:meth:`MapTable.sync`): the textures that arrived
or left since the last frame are written into it, in place where no frame in flight reads the group and into a copy
where one does.  The module names no graphics API.
"""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Pipeline, ShaderStages, Texture,
    TextureTableBinding,
)

__all__ = ['CHANNELS', 'MAP_TABLE_SIZE', 'ROW_BYTES', 'TABLE_GROUP', 'MapTable', 'with_row']

#: The textures one table holds: ``MAP_TABLE_SIZE`` of ``_lit_frame.slang``.
MAP_TABLE_SIZE = 2048
#: The maps of a material, which the six places of a row are the table's places of, in the order of
#: ``Object.params.z``'s bits.
CHANNELS = 6
#: A row of ``table_materials``: two ``uint4`` of places, the second's last two words unused.
ROW_BYTES = 32
#: The rows a buffer is first made with.
_FIRST_ROWS = 1024

#: The bind group a pipeline of the ``TABLE`` variant ends with.
TABLE_GROUP = (
    BindingLayout(0, BindingKind.TEXTURE_TABLE, ShaderStages.FRAGMENT, count=MAP_TABLE_SIZE),
    BindingLayout(1, BindingKind.STORAGE, ShaderStages.FRAGMENT),
)


def with_row(tail: bytes, row: int) -> bytes:
    """``tail``, the material half of an object block, with the draw's row of the table in the place of the id a pick of
    lines writes.
    """
    found = np.frombuffer(tail, np.float32).copy()
    found[-3] = float(row)
    return found.tobytes()


def _release(table: 'weakref.ref[MapTable]', row: int, places: tuple[int, ...]) -> None:
    """Give back ``row`` and the places only it held, once the resources that owned it are collected."""
    held = table()
    if held is not None:
        held._give_back(row, places)


class MapTable:
    """The textures and rows of one device's tabled draws."""

    def __init__(self, device: Device, white: Texture) -> None:
        self.device = device
        self.white = white
        #: The texture of each place, white where there is none.
        self._textures: list[Texture] = [white] * MAP_TABLE_SIZE
        self._places: dict[Texture, int] = {}
        #: How many rows name each place.
        self._holders: dict[int, int] = {}
        self._free_places = list(range(MAP_TABLE_SIZE - 1, 0, -1))
        self._owners: weakref.WeakKeyDictionary[Any, int] = weakref.WeakKeyDictionary()
        self._rows = bytearray(_FIRST_ROWS * ROW_BYTES)
        self._free_rows = list(range(_FIRST_ROWS - 1, -1, -1))
        self._buffer: Optional[Buffer] = None
        self._group: Optional[BindGroup] = None
        #: The places that hold something other than what the group was last made or updated with, and the rows not yet
        #: written.
        self._changed: dict[int, Texture] = {}
        self._written: Optional[tuple[int, int]] = None

    @property
    def places_used(self) -> int:
        """The places holding a texture, the white one excluded."""
        return len(self._places)

    @property
    def rows_used(self) -> int:
        return len(self._owners)

    def row_for(self, owner: Any, textures: Sequence[Texture]) -> Optional[int]:
        """The row of the maps ``textures`` (one for each of :data:`CHANNELS`), held for as long as ``owner`` lives.

        None where the table has no place left for the textures that are not in it already.
        """
        row = self._owners.get(owner)
        if row is not None:
            return row
        wanted = dict.fromkeys(texture for texture in textures if texture is not self.white
                               and texture not in self._places)
        if len(wanted) > len(self._free_places):
            return None
        for texture in wanted:
            place = self._free_places.pop()
            self._places[texture] = place
            self._textures[place] = texture
            self._changed[place] = texture
        places = tuple(0 if texture is self.white else self._places[texture] for texture in textures)
        if not self._free_rows:
            self._grow()
        row = self._free_rows.pop()
        for place in set(places):
            if place:
                self._holders[place] = self._holders.get(place, 0) + 1
        padded = np.zeros(ROW_BYTES // 4, np.uint32)
        padded[:len(places)] = places
        at = row * ROW_BYTES
        self._rows[at:at + ROW_BYTES] = padded.tobytes()
        low, high = self._written or (row, row)
        self._written = (min(low, row), max(high, row))
        self._owners[owner] = row
        weakref.finalize(owner, _release, weakref.ref(self), row, places)
        return row

    def _give_back(self, row: int, places: tuple[int, ...]) -> None:
        self._free_rows.append(row)
        for place in set(places):
            if not place:
                continue
            left = self._holders[place] - 1
            if left:
                self._holders[place] = left
                continue
            del self._holders[place]
            del self._places[self._textures[place]]
            self._textures[place] = self.white
            self._changed[place] = self.white
            self._free_places.append(place)

    def _grow(self) -> None:
        """Room for twice the rows; the buffer, and the group that names it, are made again."""
        rows = len(self._rows) // ROW_BYTES
        self._rows.extend(bytes(len(self._rows)))
        self._free_rows.extend(range(2 * rows - 1, rows - 1, -1))
        self._buffer = self._group = None

    def sync(self) -> None:
        """Write the rows made and the places changed since the last call; before a frame records a command that binds
        the table.
        """
        if self._buffer is None:
            self._buffer = self.device.create_buffer(BufferUsage.STORAGE, size=len(self._rows))
            self._buffer.write(bytes(self._rows))
            self._written = None
        elif self._written is not None:
            low, high = self._written
            self._buffer.write(bytes(self._rows[low * ROW_BYTES:(high + 1) * ROW_BYTES]), low * ROW_BYTES)
            self._written = None
        if self._group is None:
            self._changed = {}
        elif self._changed:
            changed, self._changed = self._changed, {}
            self._group = self.device.update_texture_table(self._group, 0, changed)

    def group(self, pipeline: Pipeline, index: int) -> BindGroup:
        """The bind group of the table for a pipeline of the ``TABLE`` variant whose table is its group ``index``, made
        at the first ask.
        """
        if self._group is None:
            if self._buffer is None:
                self.sync()
            assert self._buffer is not None
            self._group = self.device.create_bind_group(pipeline, index, [
                TextureTableBinding(0, tuple(self._textures)), BufferBinding(1, self._buffer)])
        return self._group
