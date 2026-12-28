"""When the histories of a traced view start again, once the scene it was first given is whole.

A pass makes a scene's shapes and ray structures over the first frames it draws.  What those frames' rays met is part of
the scene, and the passes that average frames (reflections, bounce light, occlusion, the temporal resolve) keep it for a
long time.  The frame after the first whole one starts them again, so that a picture does not depend on how many frames
the loading took.
"""
from __future__ import annotations

__all__ = ['FirstLoad']


class FirstLoad:
    """Told of each traced frame whether it was whole, says once that the histories are to start again."""

    def __init__(self) -> None:
        self._partial = False
        self._whole = False
        self._due = False

    def drawn(self, whole: bool) -> None:
        """A traced frame of a scene with something in it was drawn; ``whole`` says that nothing of it was left to make.
        """
        if self._whole:
            return
        if whole:
            self._whole, self._due = True, self._partial
        else:
            self._partial = True

    @property
    def due(self) -> bool:
        """Whether the next frame starts the histories again."""
        return self._due

    def take(self) -> bool:
        """:attr:`due`, which is then False."""
        due, self._due = self._due, False
        return due
