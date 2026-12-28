"""The light of a LightGrid on the shapes of the static store (:mod:`~OpenGLContext.passes.device.staticstore`).

Each shape the grid lights has a row of its own in the table of states
(:class:`~OpenGLContext.passes.device.statetable.StateTable`), which stays from frame to frame, and its record names
that row.  The rows are written for the shapes that came or moved since they were last written, and for all of them
where a field of the grid was set, the grid being read at the middles of all those shapes in one call.  This module
names no graphics API.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np
from vrml import cache

from OpenGLContext.passes.device import statetable, staticstore

__all__ = ['GRID_FIELDS', 'StoredGridLights']

#: The fields of a LightGrid that its light is read from.
GRID_FIELDS = ('origin', 'spacing', 'counts', 'ambient', 'directional', 'direction', 'intensity')
_STAMP_KEY = 'webgpu.gridlight'


def _stamp(grid: Any) -> Any:
    """An object that is the same one until a field of ``grid`` is set."""
    held = cache.CACHE.getData(grid, _STAMP_KEY)
    if held is None:
        held = object()
        holder = cache.CACHE.holder(grid, held, _STAMP_KEY)
        for name in GRID_FIELDS:
            holder.depend(grid, name)
    return held


class StoredGridLights:
    """The rows of the shapes of ``store`` that a grid lights, in the table ``states``."""

    def __init__(self, store: staticstore.StaticStore, states: statetable.StateTable) -> None:
        self._store = store
        self._states = states
        #: The grid the held shapes are lit by, or None, and the frame it was last said for.
        self.grid: Optional[Any] = None
        self._frame = -1
        self._read: Any = None
        #: The row of each column of the store, 0 for a column no grid lights, and the middle of its shape in the
        #: shape's own space.
        self._rows = np.zeros(0, np.int64)
        self._centres = np.zeros((0, 3))
        self._came: list[int] = []

    def serves(self, grid: Any, frame: int) -> bool:
        """Whether a view lit by ``grid`` may draw from the store in ``frame``: the views of a frame that do have one
        grid, or none.
        """
        return self._frame != frame or grid is self.grid

    def follow(self, grid: Any, frame: int) -> bool:
        """Light the store by ``grid`` in ``frame``; whether there is a grid now where there was none, or the other way,
        so that every shape is to be held anew.
        """
        self._frame = frame
        if grid is self.grid:
            return False
        turned = (grid is None) != (self.grid is None)
        self.grid, self._read = grid, None
        if turned:
            self._states.release()
            self._rows[:] = 0
            self._came = []
            self._store.take_placed()
        return turned

    def hold(self, entry: staticstore.Entry, bounds: Any, tabled: bool) -> None:
        """Give ``entry``, held just now, a row for the grid's light at the middle of ``bounds``, a bounding volume or
        None for one that has none.

        ``tabled`` is whether the shape's maps are in the table of textures
        (:func:`~OpenGLContext.passes.device.statetable.state_scope`).
        """
        slot = entry.slot
        if slot >= len(self._rows):
            more = max(2 * len(self._rows), slot + 1, 256) - len(self._rows)
            self._rows = np.concatenate([self._rows, np.zeros(more, np.int64)])
            self._centres = np.concatenate([self._centres, np.zeros((more, 3))])
        if not self._rows[slot]:
            self._rows[slot] = self._states.hold()
        centre = getattr(bounds, 'center', None)
        self._centres[slot] = (0.0, 0.0, 0.0) if centre is None else np.asarray(centre, dtype=np.float64)[:3]
        self._store.retail(entry, statetable.state_scope(entry.tail, int(self._rows[slot]), tabled))
        self._came.append(slot)

    def leave(self, entry: staticstore.Entry) -> None:
        """Say that no grid lights ``entry``, held just now, whose column may have been that of a shape one did."""
        for slot in entry.columns:
            if slot < len(self._rows) and self._rows[slot]:
                self._states.drop(int(self._rows[slot]))
                self._rows[slot] = 0

    def light(self) -> None:
        """Write the rows of the shapes that came or moved since the last call, or of all of them where the grid's light
        changed.
        """
        moved = self._store.take_placed()
        if self.grid is None:
            return
        read = _stamp(self.grid)
        if read is not self._read:
            self._read = read
            slots = np.flatnonzero(self._rows)
        else:
            slots = np.unique(np.concatenate([np.asarray(self._came, dtype=np.int64), *moved]))
            slots = slots[slots < len(self._rows)]
            slots = slots[self._rows[slots] > 0]
        self._came = []
        if not len(slots):
            return
        worlds = self._store.worlds_at(slots)
        points = np.einsum('ni,nij->nj', self._centres[slots], worlds[:, :3, :3]) + worlds[:, 3, :3]
        self._states.write(self._rows[slots].tolist(),
                           statetable.pack_grid_states(*self.grid.samples(np.nan_to_num(points))))
