"""The setting of a frame that costs least on this machine, found by drawing the frame with each in turn.

A frame setting can pay on one GPU and cost on another: a depth pre-pass of alpha-masked surfaces saves a
card that shades hidden leaves and adds a second pass over every mesh to one that is bound by its triangles.
:class:`TrialChoice` takes the arms (the settings) and a schedule. It hands each frame an arm to be drawn with,
takes back what that frame cost, and settles on the arm with the lowest cost. It holds that arm for a number of
frames and then tries them all again, so a scene that changes is followed.

The arms are drawn in blocks, round and round, so a camera that moves while the trial runs gives every arm the
same stretch of it. The first frames of a block are not counted: the setting has just changed and the GPU's
reading of a frame arrives a frame or two after it is drawn. The cost of an arm is the larger of the medians of
its CPU and GPU times, which is the frame time a pipelined loop reaches; an arm that moves work from the GPU to the
CPU is not credited with the GPU's saving where the CPU is the limit. An arm replaces the first one only where it
costs less by ``margin``.

Nothing here reads a clock or names GL: the caller measures and records.
"""
from __future__ import annotations

import statistics
from collections.abc import Sequence
from typing import NamedTuple, Optional

__all__ = ['Draw', 'TrialChoice']


class Draw(NamedTuple):
    """The arm a frame is drawn with and what to hand back to :meth:`TrialChoice.record_cpu` and
    :meth:`~TrialChoice.record_gpu`.
    """

    arm: str
    #: Whether the frame's cost counts towards the choice.
    counted: bool
    #: Which trial the frame belongs to; a reading that arrives after the next trial began is dropped.
    trial: int


class TrialChoice:
    """Chooses one of ``arms`` by timing each of them."""

    def __init__(self, arms: Sequence[str], *, block: int = 8, rounds: int = 2, settle: int = 2, hold: int = 900,
                 margin: float = 0.03, patience: int = 8) -> None:
        """``block`` frames of each arm, ``rounds`` times round; ``settle`` of each block are not counted.

        ``hold`` frames are drawn with the chosen arm before the next trial. After the last block the incumbent is drawn
        for up to ``patience`` frames while the GPU's readings arrive. The first of ``arms`` is the one drawn unless
        another is cheaper by ``margin`` (a share of its cost).
        """
        if not arms:
            raise ValueError('a choice needs at least one arm')
        if block < 1 or rounds < 1 or hold < 1 or patience < 0 or margin < 0.0:
            raise ValueError('a trial draws at least one frame of each arm and holds its choice for at least one frame')
        if not 0 <= settle < block:
            raise ValueError('settle leaves at least one counted frame in a block')
        self.arms = tuple(arms)
        self.block, self.rounds, self.settle = int(block), int(rounds), int(settle)
        self.hold, self.margin, self.patience = int(hold), float(margin), int(patience)
        #: The arm drawn when no trial is under way: the first until a trial has chosen.
        self.chosen = self.arms[0]
        self._trial = 0
        self._phase = 'hold' if len(self.arms) == 1 else 'trial'
        self._frame = 0
        self._waited = 0
        self._cpu: dict[str, list[float]] = {}
        self._gpu: dict[str, list[float]] = {}
        self._begin()

    @property
    def trialling(self) -> bool:
        """Whether the frames now being drawn are a trial's."""
        return self._phase in ('trial', 'settling')

    def samples(self, arm: str) -> tuple[list[float], list[float]]:
        """The CPU and GPU milliseconds of ``arm``'s counted frames in the current trial."""
        return list(self._cpu.get(arm, ())), list(self._gpu.get(arm, ()))

    def restart(self) -> None:
        """Begin a trial with the next frame: what the frame draws has changed so that the choice may not hold."""
        if len(self.arms) > 1:
            self._phase = 'trial'
            self._begin()

    def next_frame(self) -> Draw:
        """The arm for the frame about to be drawn."""
        if self._phase == 'trial':
            span = self.block * len(self.arms) * self.rounds
            if self._frame < span:
                inside = self._frame % self.block
                arm = self.arms[(self._frame // self.block) % len(self.arms)]
                self._frame += 1
                return Draw(arm, inside >= self.settle, self._trial)
            self._phase, self._waited = 'settling', 0
        if self._phase == 'settling':
            if self._waited >= self.patience or self._complete():
                self._decide()
            else:
                self._waited += 1
                return Draw(self.chosen, False, self._trial)
        if self._phase == 'hold':
            if len(self.arms) > 1 and self._frame >= self.hold:
                self._phase = 'trial'
                self._begin()
                return self.next_frame()
            self._frame += 1
        return Draw(self.chosen, False, self._trial)

    def record_cpu(self, draw: Draw, milliseconds: float) -> None:
        """The main-thread milliseconds the frame of ``draw`` took."""
        if draw.counted and draw.trial == self._trial and self._phase in ('trial', 'settling'):
            self._cpu.setdefault(draw.arm, []).append(float(milliseconds))

    def record_gpu(self, draw: Draw, milliseconds: float) -> None:
        """The GPU milliseconds the frame of ``draw`` took, which arrive after the frame."""
        if draw.counted and draw.trial == self._trial and self._phase in ('trial', 'settling'):
            self._gpu.setdefault(draw.arm, []).append(float(milliseconds))

    def cost(self, arm: str) -> Optional[float]:
        """What ``arm`` costs a frame in this trial's readings: the larger of its CPU and GPU medians, or None before
        any.
        """
        medians = [statistics.median(readings[arm]) for readings in (self._cpu, self._gpu) if readings.get(arm)]
        return max(medians) if medians else None

    def _begin(self) -> None:
        self._trial += 1
        self._frame = 0
        self._cpu, self._gpu = {}, {}

    def _complete(self) -> bool:
        """Whether every arm has as many GPU readings as it was drawn counted frames, or none is being read."""
        counted = self.rounds * (self.block - self.settle)
        if not any(self._gpu.values()):
            return False
        return all(len(self._gpu.get(arm, ())) >= counted for arm in self.arms)

    def _decide(self) -> None:
        costs = {arm: self.cost(arm) for arm in self.arms}
        first = costs[self.arms[0]]
        best = min((arm for arm in self.arms if costs[arm] is not None), key=lambda arm: costs[arm] or 0.0,
                   default=None)
        self.chosen = self.arms[0]
        if best is not None and first is not None and (costs[best] or 0.0) <= first * (1.0 - self.margin):
            self.chosen = best
        self._phase, self._frame = 'hold', 0
