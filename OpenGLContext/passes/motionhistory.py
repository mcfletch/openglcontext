"""Where each shape was a frame ago, for the motion a frame is resolved with.

A pixel's motion between two frames is where its surface point projected in the frame before less where it
projects now. For a shape the lit pass draws that needs the shape's modelview of the frame before, which is
the camera's view and the shape's own transform together, so a moving camera and a moving shape both show.
:class:`MotionHistory` keeps each shape's modelview from one frame to the next, by a key the pass chooses
that survives from frame to frame, and the unjittered projection of the frame before.

A shape seen for the first time moves nothing: its previous modelview is its current one.

The history also says whether any shape moved on its own, apart from the camera, in the frame before
(:attr:`moved_before`), which is what decides whether the next frame writes the motion of its shapes at all.
"""
from __future__ import annotations

from collections.abc import Hashable, Sequence
from typing import Optional

import numpy as np

__all__ = ['MotionHistory']


class MotionHistory:
    """The modelviews and the projection of the frame before the one being drawn."""

    def __init__(self) -> None:
        self._before: dict[Hashable, np.ndarray] = {}
        self._now: dict[Hashable, np.ndarray] = {}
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
        before = self._before
        seen = []
        for row, key in enumerate(keys):
            held = before.get(key)
            if held is not None:
                result[row] = held
                seen.append(row)
            self._now[key] = current[row]
        if seen and not self.moved:
            self.moved = self._moved_on_its_own(current[seen], result[seen])
        return result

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
