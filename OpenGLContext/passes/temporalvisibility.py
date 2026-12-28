"""Leaving undrawn the static shapes the frames before showed none of.

Each static opaque shape is drawn inside an occlusion query now and then, and the answers are read
a frame or more later without waiting for them (:class:`QueryRing`). A shape whose draw passed no
sample is *hidden*: it is left out of the next frames' colour draw and drawn again, inside a
query, every ``period`` frames, each shape at a phase of its own so the draws that look for a
reveal are spread over the frames. A hidden shape is drawn again at most ``period - 1`` frames
after it is first seen, plus the frames its query takes to come back.

A shape is drawn in every frame, whatever it last showed, while the camera moves or turns faster
than :attr:`VisibilityPolicy.move` or :attr:`VisibilityPolicy.turn` a frame, for
:attr:`VisibilityPolicy.hold` frames after it stops, and for as long as the camera is within
:attr:`VisibilityPolicy.near` of the shape's bounding sphere. A shape that is not static, that
draws with a program of its own, that has no answer yet, or whose objects are not made yet is
drawn in every frame.

What is left out is a statement about the frames before the shape's last test, not about this
frame: a shape revealed between two tests is missing until the next one. The option is off by
default for that reason; see ``docs/renderpasses.rst``.

This module holds the rule and the ring of queries; it works on records and states and names no
graphics API, the queries being the render protocol's
(:mod:`OpenGLContext.render.targets`). The pass that applies it is
:mod:`OpenGLContext.passes.temporalpass`.
"""
from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from OpenGLContext.render import targets
from OpenGLContext.render.backend import current_gl

__all__ = ['QueryRing', 'ShapeVisibility', 'VisibilityPolicy', 'VisibilityTracker', 'camera_moved', 'near_spheres']

log = logging.getLogger(__name__)


class ShapeVisibility:
    """What the frames before showed of one shape, kept on its path"""

    __slots__ = ('eligible', 'hidden', 'known', 'left_out', 'phase', 'testing')

    def __init__(self, eligible: bool, phase: int) -> None:
        #: Whether the shape may be left undrawn at all
        self.eligible = eligible
        #: Whether the newest answer passed no sample
        self.hidden = False
        #: Whether any answer has come back
        self.known = False
        self.phase = phase
        #: The frame whose draw of the shape is made inside a query
        self.testing = -1
        #: The frame in which the shape is left undrawn
        self.left_out = -1


@dataclass
class VisibilityPolicy:
    """When a shape is drawn and when it is drawn inside a query"""

    #: Frames between the draws of a hidden shape
    period: int = 6
    #: Frames between the queries of a shape that was seen
    retest: int = 3
    #: Metres a camera may be from a shape's bounding sphere before the shape is drawn in every frame
    near: float = 5.0
    #: Metres a frame the camera may move before every shape is drawn
    move: float = 0.25
    #: Radians a frame the camera may turn before every shape is drawn
    turn: float = 0.01
    #: Frames every shape is drawn for after the camera moved or turned too fast
    hold: int = 6

    def decide(self, state: ShapeVisibility, frame: int, always: bool) -> tuple[bool, bool]:
        """``(draw, test)`` for a shape in `frame`; `always` draws it whatever it last showed"""
        if not state.eligible:
            return True, False
        due = (frame + state.phase) % (self.period if state.hidden else self.retest) == 0
        if not state.known:
            return True, True
        if state.hidden and not always and not due:
            return False, False
        return True, due or state.hidden


def camera_moved(before: Optional[tuple[np.ndarray, np.ndarray]], eye: np.ndarray, forward: np.ndarray
                 ) -> tuple[float, float]:
    """The metres the eye moved and the radians the view turned since `before`, an ``(eye, forward)`` or None"""
    if before is None:
        return float('inf'), float('inf')
    cosine = float(np.clip(np.dot(before[1], forward), -1.0, 1.0))
    return float(np.linalg.norm(eye - before[0])), float(np.arccos(cosine))


def near_spheres(corners: np.ndarray, eye: np.ndarray, margin: float) -> np.ndarray:
    """Which of the ``(N, 8, 3)`` boxes `corners` the eye is within `margin` of the bounding sphere of"""
    centre = corners.mean(axis=0 if corners.ndim == 2 else 1)
    radius = np.linalg.norm(corners - centre[:, None, :], axis=-1).max(axis=1)
    return np.asarray(np.linalg.norm(centre - eye, axis=-1) < radius + margin)


class VisibilityTracker:
    """The frame count, the camera's last pose and the shapes' phases, for one view's draws"""

    def __init__(self) -> None:
        self.frame = 0
        self.pose: Optional[tuple[np.ndarray, np.ndarray]] = None
        #: Frames left in which every shape is drawn
        self.holding = 0
        self._sequence = 0

    def new_state(self, eligible: bool) -> ShapeVisibility:
        """The state of a shape not seen before; each gets a phase of its own"""
        state = ShapeVisibility(eligible, self._sequence)
        self._sequence += 1
        return state

    def begin_frame(self, policy: VisibilityPolicy, eye: np.ndarray, forward: np.ndarray) -> bool:
        """Count a frame seen from `eye` looking along `forward`; whether every shape is drawn in it"""
        self.frame += 1
        moved, turned = camera_moved(self.pose, eye, forward)
        self.pose = (eye, forward)
        if moved > policy.move or turned > policy.turn:
            self.holding = policy.hold
        elif self.holding:
            self.holding -= 1
        return self.holding > 0

    def plan(self, policy: VisibilityPolicy, states: list[ShapeVisibility], everything: bool,
             near: Optional[np.ndarray]) -> tuple[int, int]:
        """Mark each of `states` as left out of this frame or drawn inside a query; how many of each

        `everything` draws every shape, and `near` is a boolean for each state of the shapes the
        camera is close to, which are drawn too.
        """
        left = tested = 0
        frame = self.frame
        for at, state in enumerate(states):
            draw, test = policy.decide(state, frame, everything or (near is not None and bool(near[at])))
            if not draw:
                state.left_out = frame
                left += 1
            elif test:
                state.testing = frame
                tested += 1
        return left, tested


class QueryRing:
    """Occlusion queries issued around draws and read back, in order, as the GPU finishes them

    One query is active at a time. :meth:`poll` reads the oldest answers that are ready and stops at
    the first that is not, since the GPU finishes them in the order they were issued; it never waits.

    A query the driver refuses is recorded in :attr:`failure` and the ring issues no more: a frame
    that goes on drawing without its queries is correct, and the pass reads :attr:`failure` to switch the
    option off.
    """

    #: The most answers kept waiting; older ones are dropped
    LIMIT = 4096

    def __init__(self) -> None:
        self.free: list[Any] = []
        self.pending: deque[tuple[Any, Any]] = deque()
        self.active: Optional[tuple[Any, Any]] = None
        #: The error of the first query the driver refused, or None
        self.failure: Optional[Exception] = None

    def begin(self, owner: Any) -> bool:
        """Start a query whose answer goes to `owner`; whether one was started"""
        if self.failure is not None:
            return False
        try:
            query = self.free.pop() if self.free else targets.create_occlusion_queries(1)[0]
            query.begin()
        except (
            current_gl().api_error,
            RuntimeError,
        ) as err:  # whatever a driver refuses switches the option off and the frame is drawn
            self.failure = err
            return False
        self.active = (query, owner)
        return True

    def end(self, keep: bool = True) -> None:
        """End the active query; its answer is read unless `keep` is False, which discards it"""
        if self.active is None:
            return
        query, owner = self.active
        self.active = None
        try:
            query.end()
        except (current_gl().api_error, RuntimeError) as err:  # as in begin
            self.failure = err
            return
        if keep:
            self.pending.append((query, owner))
            if len(self.pending) > self.LIMIT:
                dropped, _owner = self.pending.popleft()
                self.free.append(dropped)
        else:
            self.free.append(query)

    def poll(self, consume: Callable[[Any, bool], None]) -> int:
        """Pass each answer that is ready, oldest first, to `consume(owner, any_sample_passed)`; how many"""
        done = 0
        try:
            while self.pending:
                query, owner = self.pending[0]
                if not query.ready():
                    break
                passed = query.passed()
                self.pending.popleft()
                self.free.append(query)
                consume(owner, passed)
                done += 1
        except (current_gl().api_error, RuntimeError) as err:  # as in begin
            self.failure = err
        return done

    def release(self) -> None:
        """Delete every query, with the context current"""
        held = [*self.free, *(query for query, _owner in self.pending)]
        if self.active is not None:
            held.append(self.active[0])
        self.free, self.pending, self.active = [], deque(), None
        if held:
            targets.delete_occlusion_queries(held)
