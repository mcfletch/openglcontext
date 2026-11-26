"""The object ids of a pass's id buffers, and the paths they name -- no GL.

A pass draws an id into the buffer for each shape and resolves a pick by
looking the id under the pointer up here.  The buffer is read a frame after it
is drawn, and an asynchronous pick is read some frames later, while the walk of
the scene drops a path the moment its node stops being drawn: a ``Switch`` or a
``MouseOver`` changing its choice does that.  :class:`PickIds` keeps a dropped
path's id answering for the frames a buffer or a read that holds it can still
be in use, so a pointer resting on a shape that has just been switched out is
still on that shape, as it was on screen.
"""
from __future__ import annotations

from typing import Any, Optional

__all__ = ['PickIds']


class PickIds(dict[int, Any]):
    """``{object id: path}`` for the live paths, and for retired ones for :attr:`RETAIN_FRAMES` frames

    :meth:`get` answers both; indexing, membership and iteration are of the live
    paths alone.  An id is never given out twice, so a retired one cannot
    answer for another path.
    """

    #: Frames a retired id still answers: one for the buffer read at the top of
    #: the next frame, and each of the asynchronous picks that may be in flight
    #: (``asyncpick._AsyncPickMixin._ASYNC_MAX_INFLIGHT``), with one to spare.
    RETAIN_FRAMES = 6

    def __init__(self) -> None:
        super().__init__()
        self._retired: dict[int, tuple[Any, int]] = {}
        self._frame = 0

    def retire(self, object_id: int) -> None:
        """Take ``object_id`` out of the live paths; it keeps naming its path for a few frames"""
        path = self.pop(object_id, None)
        if path is not None:
            self._retired[object_id] = (path, self._frame)

    def get(self, object_id: int, default: Any = None) -> Any:
        found = super().get(object_id)
        if found is not None:
            return found
        kept: Optional[tuple[Any, int]] = self._retired.get(object_id)
        return default if kept is None else kept[0]

    def next_frame(self) -> None:
        """Count a frame, and let go of the retired ids no buffer or read can still hold"""
        self._frame += 1
        stale = [object_id for object_id, (_path, frame) in self._retired.items()
                 if self._frame - frame >= self.RETAIN_FRAMES]
        for object_id in stale:
            del self._retired[object_id]
