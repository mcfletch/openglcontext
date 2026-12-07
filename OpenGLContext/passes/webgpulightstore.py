"""The buffers a frame's lights are read from: every view's light records, and the tile lists of the views that have them.

The lit surface (``shaders/slang/_lit_frame.slang``) reads both as storage buffers, at the places each view's ``Frame`` block names
(:func:`~OpenGLContext.passes.webgpuscene.with_light_info`).  :class:`LightStore` grows them with the lights of the frame; how many
lights a frame may have is the device's storage buffer range divided by the size of a record.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpulights import ViewLights
from OpenGLContext.render.device import Buffer, BufferUsage, Device

__all__ = ['LightStore', 'ViewPlace']

#: The least bytes of either buffer: a storage buffer cannot be empty.
_LEAST = 256

#: Where a view's lights are: the index of its first light, the index of its tile lists in the tile buffer (``NO_TILES`` where it has none)
#: and the tiles of a row.
ViewPlace = tuple[int, int, int]


class LightStore:
    """The light buffer and the tile buffer of a device, rewritten each frame."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._lights: Buffer = device.create_buffer(BufferUsage.STORAGE, size=_LEAST)
        self._tiles: Buffer = device.create_buffer(BufferUsage.STORAGE, size=_LEAST)
        #: Counts the times a buffer was replaced by a larger one, which a bind group made of the old ones needs to know.
        self.serial = 0
        #: The lights every view of the last frame wrote, and those left out for want of room.
        self.written = 0
        self.dropped = 0

    @property
    def lights(self) -> Buffer:
        return self._lights

    @property
    def tiles(self) -> Buffer:
        return self._tiles

    @property
    def capacity(self) -> int:
        """How many lights the device's storage buffer holds."""
        return max(1, int(getattr(self._device, 'storage_limit', 1 << 27)) // webgpuscene.LIGHT_BYTES)

    def write(self, views: Sequence[ViewLights]) -> list[ViewPlace]:
        """Write the lights and tile lists of ``views`` in turn; where each view's are.

        A view's lights past the device's capacity are not written, and its count is the frame block's to lower.
        """
        capacity = self.capacity
        records = bytearray()
        tiles: list[np.ndarray] = []
        places: list[ViewPlace] = []
        first = 0
        tile_words = 0
        self.dropped = 0
        for view in views:
            held = min(view.count, max(capacity - first, 0))
            self.dropped += view.count - held
            records += view.records[:held * webgpuscene.LIGHT_BYTES]
            if view.tiles is None or held < view.count:
                places.append((first, webgpuscene.NO_TILES, 0))
            else:
                places.append((first, tile_words, view.tiles.grid[0]))
                tiles.append(view.tiles.words)
                tile_words += view.tiles.words.size
            first += held
        self.written = first
        self._lights = self._fit(self._lights, bytes(records))
        self._tiles = self._fit(self._tiles, np.concatenate(tiles).tobytes() if tiles else b'')
        return places

    def _fit(self, held: Buffer, data: bytes) -> Buffer:
        if len(data) > held.size:
            held = self._device.create_buffer(BufferUsage.STORAGE, size=max(len(data), 2 * held.size))
            self.serial += 1
        if data:
            held.write(data)
        return held

    def bindings(self) -> list[Any]:
        """The bindings of the frame group that read the lights and tile lists (:data:`~OpenGLContext.passes.webgpupass.LIGHT_BINDINGS`)."""
        from OpenGLContext.render.device import BufferBinding
        return [BufferBinding(4, self._lights), BufferBinding(5, self._tiles)]
