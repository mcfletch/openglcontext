"""Where each shape was a frame ago, for the motion a frame is resolved with.

A pixel's motion between two frames is where its surface point projected in the frame before less where it
projects now. For a shape the lit pass draws that needs the shape's modelview of the frame before, which is
the camera's view and the shape's own transform together, so a moving camera and a moving shape both show.
:class:`MotionHistory` keeps each shape's modelview from one frame to the next, by a key the pass chooses
that survives from frame to frame, and the unjittered projection of the frame before.

A shape seen for the first time moves nothing: its previous modelview is its current one.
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

    def begin_frame(self, projection: np.ndarray) -> None:
        """Start a frame: what was current becomes the frame before, and ``projection`` is the unjittered one drawn now."""
        self._before, self._now = self._now, {}
        self.frame += 1
        self._projection_before, self._projection_now = self._projection_now, np.asarray(projection, dtype='d')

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
        for row, key in enumerate(keys):
            held = before.get(key)
            if held is not None:
                result[row] = held
            self._now[key] = current[row]
        return result

    def previous_of(self, key: Hashable, matrix: np.ndarray) -> np.ndarray:
        """:meth:`previous` for one shape."""
        one: np.ndarray = self.previous([key], np.asarray(matrix, dtype=np.float32)[None])[0]
        return one
