"""Where each shape was a frame ago, for the motion a frame is resolved with.

A pixel's motion between two frames is where its surface point projected in the frame before less where it
projects now. For a shape the lit pass draws that needs the shape's modelview of the frame before, which is
the camera's view and the shape's own transform together, so a moving camera and a moving shape both show.
:class:`MotionHistory` keeps each shape's modelview from one frame to the next, by a key the pass chooses
that survives from frame to frame, and the unjittered projection of the frame before.

A shape seen for the first time moves nothing: its previous modelview is its current one.

A node that stands for many placements (an ``InstancedShape``) also has its placements kept, by the same key
and by index, so that a placement which moves within the node carries its own motion. A node whose placement
count changes starts its placements again.

The history also says whether any shape moved on its own, apart from the camera, in the frame before
(:attr:`moved_before`), which is what decides whether the next frame writes the motion of its shapes at all.
"""
from __future__ import annotations

import itertools
from collections.abc import Hashable, Sequence
from typing import Optional

import numpy as np

__all__ = ['MotionHistory']


class MotionHistory:
    """The modelviews and the projection of the frame before the one being drawn."""

    def __init__(self) -> None:
        #: Each key's row in the stack of the modelviews of the frame before, and in the frame's own, which
        #: is the chunks asked for so far one after another.
        self._before: dict[Hashable, int] = {}
        self._now: dict[Hashable, int] = {}
        self._before_stack = np.zeros((0, 4, 4), np.float32)
        self._chunks: list[np.ndarray] = []
        self._rows = 0
        self._placements_before: dict[Hashable, np.ndarray] = {}
        self._placements_now: dict[Hashable, np.ndarray] = {}
        self._projection_before: Optional[np.ndarray] = None
        self._projection_now: Optional[np.ndarray] = None
        #: Frames begun: what a buffer of this frame's matrices is told a new frame by.
        self.frame = 0
        #: Whether a shape of the frame being drawn has moved on its own, and whether one did in the frame before.
        self.moved = False
        self.moved_before = False
        self._inverse_view_now: Optional[np.ndarray] = None
        self._inverse_view_before: Optional[np.ndarray] = None

    def begin_frame(self, projection: np.ndarray, view: Optional[np.ndarray] = None) -> None:
        """Start a frame: what was current becomes the frame before, and ``projection`` is the unjittered one drawn now.

        ``view`` is the camera's matrix, which tells a shape's own motion from the camera's.
        """
        self._before, self._now = self._now, {}
        self._before_stack = np.concatenate(self._chunks) if self._chunks else np.zeros((0, 4, 4), np.float32)
        self._chunks, self._rows = [], 0
        self._placements_before, self._placements_now = self._placements_now, {}
        self.frame += 1
        self._projection_before, self._projection_now = self._projection_now, np.asarray(projection, dtype='d')
        self.moved_before, self.moved = self.moved, False
        self._inverse_view_before = self._inverse_view_now
        self._inverse_view_now = None if view is None else np.linalg.inv(np.asarray(view, dtype='d'))

    @property
    def projection(self) -> Optional[np.ndarray]:
        """The unjittered projection of the frame being drawn, or None before the first."""
        return self._projection_now

    @property
    def previous_projection(self) -> np.ndarray:
        """The unjittered projection of the frame before, or the current one where there was none."""
        if self._projection_before is not None:
            return self._projection_before
        return self._projection_now if self._projection_now is not None else np.identity(4)

    def previous(self, keys: Sequence[Hashable], matrices: np.ndarray) -> np.ndarray:
        """The modelview each of ``keys`` had a frame ago, as ``(n, 4, 4)``, for the ``matrices`` it has now.

        A key not seen in the frame before takes its current matrix. What is asked for is kept as the
        frame's own, for the next frame to ask.
        """
        current = np.asarray(matrices, dtype=np.float32).reshape(len(keys), 4, 4)
        result = current.copy()
        rows = np.fromiter(map(self._before.get, keys, itertools.repeat(-1)), dtype=np.intp, count=len(keys))
        seen = np.flatnonzero(rows >= 0)
        if len(seen):
            result[seen] = self._before_stack[rows[seen]]
        self._now.update(zip(keys, range(self._rows, self._rows + len(keys))))
        self._chunks.append(current.copy())
        self._rows += len(keys)
        if len(seen) and not self.moved:
            self.moved = self._moved_on_its_own(current[seen], result[seen])
        return result

    def previous_placements(self, key: Hashable, placements: np.ndarray) -> np.ndarray:
        """The ``(n, 4, 4)`` placements the node ``key`` had a frame ago, for the ``placements`` it has now.

        A node not seen in the frame before, or seen with another count of placements, takes its current
        placements, so a placement count that changes has no motion for a frame. A placement that differs from
        its previous within the node counts as a shape that moved on its own. What is asked for is kept, as a
        copy, as the frame's own for the next frame to ask.
        """
        current = np.asarray(placements, dtype=np.float32).reshape(-1, 4, 4)
        held = self._placements_before.get(key)
        self._placements_now[key] = current.copy()
        if held is None or held.shape != current.shape:
            return current
        if not self.moved and not np.array_equal(held, current):
            self.moved = True
        return held

    def _moved_on_its_own(self, now: np.ndarray, before: np.ndarray) -> bool:
        """Whether any of the shapes with these modelviews now and a frame ago moved apart from the camera.

        Without the camera's matrices of both frames a change of modelview counts as a move.
        """
        if self._inverse_view_now is None or self._inverse_view_before is None:
            return bool(np.any(now != before))
        placed_now = now.astype('d') @ self._inverse_view_now
        placed_before = before.astype('d') @ self._inverse_view_before
        return bool(np.abs(placed_now - placed_before).max() > 1e-4)

    def previous_of(self, key: Hashable, matrix: np.ndarray) -> np.ndarray:
        """:meth:`previous` for one shape."""
        one: np.ndarray = self.previous([key], np.asarray(matrix, dtype=np.float32)[None])[0]
        return one
