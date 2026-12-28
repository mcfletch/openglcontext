"""Stand-ins more than one test module takes."""
from typing import Any

from OpenGLContext.events.renderqueue import RenderQueue


class FakeClock:
    """A time source the test moves by hand: call it for the time, ``advance`` it to pass some."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        """Pass ``seconds`` and return the time it is then."""
        self.now += seconds
        return self.now


class PickEvent:
    """A mouse button event waiting to be picked at ``(x, y)``: a pick pass writes the rest of it."""

    type = 'mousebutton'

    def __init__(self, x: int, y: int) -> None:
        self._point = (x, y)
        self.paths: Any = None
        self.viewCoordinate: Any = None
        self.modelViewMatrix: Any = None
        self.projectionMatrix: Any = None
        self.viewport: Any = None

    def getPickPoint(self) -> tuple[int, int]:
        return self._point

    def setObjectPaths(self, paths: Any) -> None:
        self.paths = paths


class PickContext:
    """A context that records the events a pick pass hands it."""

    def __init__(self) -> None:
        self.processed: list[Any] = []

    def ProcessEvent(self, event: Any) -> None:
        self.processed.append(event)


class PickMode:
    """The render mode of a pick pass, holding a :class:`PickContext`."""

    def __init__(self) -> None:
        self.context = PickContext()


class QueueContext:
    """A context's render queue and redraw requests, with no window."""

    def __init__(self) -> None:
        self.renderQueue = RenderQueue()
        self.redraws = 0

    def triggerRedraw(self, force: int = 0) -> None:
        self.redraws += 1
