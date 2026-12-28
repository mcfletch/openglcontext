"""The object ids of a pass's id buffers, the paths they name, and the draw buffer they are written to.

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

import logging
from typing import Any, Optional

from OpenGLContext.render import immediate
from OpenGLContext.render.backend import current_gl

__all__ = ['OBJECT_ID_ATTACHMENT', 'PickIds', 'disable_object_id_blend']

log = logging.getLogger(__name__)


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


#: The draw buffer a pass writes the packed object id to.
OBJECT_ID_ATTACHMENT = 1


def disable_object_id_blend() -> None:
    """Keep the object id out of alpha blending; to be called after each switch of blending on.

    Blending the id uses the id's own alpha byte as the factor, so a pick behind a see-through surface would read the
    average of two ids, and a point's id would be multiplied to zero.  A driver without indexed blend enables keeps the
    blend, which is logged.
    """
    try:
        immediate.disable_attachment_blend(OBJECT_ID_ATTACHMENT)
    except current_gl().api_error as err:
        log.debug('indexed blend disable unavailable: %s', err)
