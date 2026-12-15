"""The pace a walker keeps inside zones that set one (:class:`~OpenGLContext.scenegraph.zone.ZoneWalkPace`).

:func:`walk_pace_at` works out the factor a point is in, mixing the zones that hold it by their share
(:func:`OpenGLContext.scenegraph.zones.layers`); the walk outside every zone is 1. :class:`PaceGovernor` eases
the speeds of the walking modes toward that factor, so that crossing a doorway changes the pace over
:attr:`PaceGovernor.seconds` and not in one frame. Neither holds any GL or window.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

from OpenGLContext.scenegraph import zones
from OpenGLContext.scenegraph.zone import WALK_PACE, PlacedZone

__all__ = ['DEFAULT_PACE_SECONDS', 'PACED_SPEEDS', 'PaceGovernor', 'walk_pace_at']

#: The seconds in which the pace closes most of the way to a new factor.
DEFAULT_PACE_SECONDS = 0.35
#: The speeds of a movement mode that a pace scales: the walk, the run and the swim, and not the flight.
PACED_SPEEDS = ('walkSpeed', 'runSpeed', 'swimSpeed')


def walk_pace_at(placed: Iterable[PlacedZone], point: Sequence[float]) -> float:
    """The factor on walking speed at the world ``point``: the zones' factors by share, and 1 for what they leave."""
    candidates = [zone.candidate(WALK_PACE, zone.weight(point)) for zone in placed if zone.setting(WALK_PACE) is not None]
    factor, held = 0.0, 0.0
    for layer in zones.layers(candidates):
        if layer.block is not None:
            factor += layer.share * float(layer.block.factor)
            held += layer.share
    return factor + max(0.0, 1.0 - held)


class PaceGovernor:
    """Scales the walking speeds of movement modes by a factor that eases toward the one asked for."""

    def __init__(self, seconds: float = DEFAULT_PACE_SECONDS) -> None:
        self.seconds = float(seconds)
        #: The factor in force now.
        self.factor = 1.0
        # for each (mode, speed): the speed outside any zone, and the value this governor last wrote
        self._written: dict[tuple[int, str], tuple[float, float]] = {}

    def apply(self, modes: Iterable[Any], target: float, dt: float) -> float:
        """Move the factor toward ``target`` over ``dt`` seconds and write it into ``modes``; the factor.

        A speed some other code has changed since it was written is taken as the new outdoor speed.
        """
        blend = 1.0 if self.seconds <= 0.0 else 1.0 - math.exp(-max(dt, 0.0) / self.seconds)
        self.factor += (float(target) - self.factor) * blend
        if abs(self.factor - target) < 1e-3:
            self.factor = float(target)
        for mode in modes:
            for name in PACED_SPEEDS:
                if not hasattr(mode, name):
                    continue
                current = float(getattr(mode, name))
                key = (id(mode), name)
                held = self._written.get(key)
                base = held[0] if held is not None and abs(current - held[1]) < 1e-9 else current
                value = base * self.factor
                setattr(mode, name, value)
                self._written[key] = (base, float(getattr(mode, name)))
        return self.factor
