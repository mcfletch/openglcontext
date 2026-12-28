"""How many more frames to wait for a picture that is averaged over frames to stop changing.

A resolve over time, traced bounce light and a probe grid each count down the frames they still want while the camera and
the scene stay as they are, and start the count again when either changes.  A scene that keeps changing, such as one
with a morphing shape, starts it again in every frame.
"""
from __future__ import annotations

from typing import Optional

__all__ = ['MARGIN', 'Convergence']

#: The frames past the most a pass has asked for that a count may go without a new lowest before the wait ends.
MARGIN = 60


class Convergence:
    """The frames still wanted, by what the render pass says after each.

    The wait ends where the count reaches 0, and where it has not fallen below its lowest for as many frames as the most
    it has been and :data:`MARGIN`: a still scene reaches 0 in that many, so one that has not is moving.  A count that
    falls to a new lowest afterwards is waited for again, and one that is more than any before starts the wait again: a
    probe grid asks for hundreds of frames once it is made, after a resolve over time has asked for a few.
    """

    def __init__(self) -> None:
        #: The frames still wanted, 0 where the wait has ended.
        self.wanted = 0
        self._lowest: Optional[int] = None
        self._most = 0
        self._since = 0

    def note(self, frames: int, preparing: bool = False) -> None:
        """Take what the pass wants after a frame; ``preparing`` says that it is still making the scene's shapes, which
        is not counted."""
        self.wanted = frames = max(0, int(frames))
        if frames == 0 or preparing:
            self._lowest, self._most, self._since = None, 0, 0
            return
        longer = frames > self._most
        self._most = max(self._most, frames)
        if longer or self._lowest is None or frames < self._lowest:
            self._lowest, self._since = frames, 0
            return
        self._since += 1
        if self._since > self._most + MARGIN:
            self.wanted = 0
