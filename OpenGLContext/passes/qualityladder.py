"""The quality settings that give way when the GPU cannot hold the frame time (``qualityLadder``).

A frame starts at full quality.  :data:`RUNGS` are the steps below it, each cheaper on the GPU than the one
above:

===========  ================================================================================  =====
rung         what it changes                                                                   cost
===========  ================================================================================  =====
``full``     nothing                                                                           1.00
``shared``   ``sampleLightsShare`` 2, ``sampleLightsNearest``, ``rayTracedReflectionShare`` 2, 0.82
             ``rayTracedOcclusionShare`` 2, ``volumetricFogHaloLights`` 4
``coarse``   the above and ``litShadingRate`` 2x1                                              0.74
``distant``  the above, ``emissiveMergeDistance`` :data:`MERGE_DISTANCE` and ``levelDetail``       0.52
             :data:`LEVEL_DETAIL`
===========  ================================================================================  =====

The cost is the GPU time of a frame beside the same frame at full quality, which is what the ladder predicts
a climb by.  :class:`QualityLadder` counts readings as :class:`~OpenGLContext.passes.dynamicresolution.DynamicResolution`
does:

* it goes down after :data:`DROP_AFTER` readings in a row over the target, to the dearest rung the reading
  predicts fits;
* it goes up one rung after :data:`RAISE_AFTER` readings in a row at which that rung is predicted under
  ``headroom`` of the target;
* a climb that is taken back within :data:`RAISE_AFTER` readings doubles the count the next one waits for,
  up to :data:`MOST_PATIENCE` times as long, so a scene on which a rung saves more than predicted settles.

:class:`QualityGovernor` gives each reading to the ladder or to dynamic resolution, one of the two: quality
gives way first and resolution once the ladder is on its last rung; resolution comes back first.  A reading
of a frame whose CPU time was as long as its GPU time moves neither down.

Nothing here holds a GPU: the caller gives milliseconds and applies :attr:`QualityLadder.settings`.
"""
from __future__ import annotations

from collections.abc import Container, Mapping, Sequence
from types import MappingProxyType
from typing import Any, NamedTuple, Optional

from OpenGLContext.passes.dynamicresolution import DynamicResolution, FrameTimeSteps

__all__ = ['DROP_AFTER', 'LEVEL_DETAIL', 'MERGE_DISTANCE', 'MOST_PATIENCE', 'RAISE_AFTER', 'RUNGS', 'SETTINGS', 'QualityGovernor', 'QualityLadder', 'Rung', 'rungs_for']

#: The readings in a row over the target that take the ladder down.
DROP_AFTER = 6
#: The readings in a row with room for the rung above that take the ladder up.  A reading arrives every two or three frames.
RAISE_AFTER = 90
#: How many times :data:`RAISE_AFTER` a climb waits for at most, after climbs that were taken back.
MOST_PATIENCE = 32
#: The metres beyond which the last rung shades glowing shapes' lights that are close together as one (``emissiveMergeDistance``).
MERGE_DISTANCE = 20.0
#: The share of the detail the last rung draws the level-of-detail nodes with (``levelDetail``): each switches to a coarser level at about
#: the distance where it would have at twice the metres, so the shapes drawn are fewer.
LEVEL_DETAIL = 0.5


class Rung(NamedTuple):
    """One step of the ladder."""

    name: str
    #: The settings it changes, by the name of the context definition's field.
    settings: Mapping[str, Any]
    #: The GPU time of a frame on this rung beside the same frame at full quality.
    cost: float


#: The rungs, full quality first.  Each is listed with what it adds to the ones above it; :func:`rungs_for` gives each all it holds.
RUNGS: tuple[Rung, ...] = (
    Rung('full', MappingProxyType({}), 1.0),
    Rung('shared', MappingProxyType({'sampleLightsShare': 2, 'sampleLightsNearest': True, 'rayTracedReflectionShare': 2,
                                         'rayTracedOcclusionShare': 2, 'volumetricFogHaloLights': 4}), 0.82),
    Rung('coarse', MappingProxyType({'litShadingRate': '2x1'}), 0.74),
    Rung('distant', MappingProxyType({'emissiveMergeDistance': MERGE_DISTANCE, 'levelDetail': LEVEL_DETAIL}), 0.52),
)

#: Every setting a rung changes.
SETTINGS: frozenset[str] = frozenset(name for rung in RUNGS for name in rung.settings)


def rungs_for(allowed: Container[str], rungs: Sequence[Rung] = RUNGS) -> tuple[Rung, ...]:
    """The rungs of ``rungs`` where only the settings in ``allowed`` may be changed, each holding its own and those of the rungs above.

    A rung that would change nothing more than the one above it is left out; full quality is always first.
    """
    held: dict[str, Any] = {}
    found = [Rung(rungs[0].name, MappingProxyType({}), rungs[0].cost)]
    for rung in rungs[1:]:
        own = {name: value for name, value in rung.settings.items() if name in allowed}
        if own:
            held.update(own)
            found.append(Rung(rung.name, MappingProxyType(dict(held)), rung.cost))
    return tuple(found)


class QualityLadder(FrameTimeSteps):
    """The rung a frame is drawn on, moved by the GPU's frame time.

    ``target`` is the milliseconds a frame is to take and ``rungs`` what :func:`rungs_for` answered, every
    rung by default.  It starts on the first, full quality.
    """

    def __init__(self, target: float, rungs: Optional[Sequence[Rung]] = None, drop_after: int = DROP_AFTER,
                 raise_after: int = RAISE_AFTER, headroom: float = 0.85) -> None:
        self.rungs: tuple[Rung, ...] = tuple(rungs) if rungs is not None else rungs_for(SETTINGS)
        #: The rungs from the cheapest, as :class:`~OpenGLContext.passes.dynamicresolution.FrameTimeSteps` numbers its steps.
        self._steps = self.rungs[::-1]
        super().__init__(target, len(self._steps), drop_after, raise_after, headroom)
        self._patience = 1
        #: The readings since the last climb while it may still be taken back, None otherwise.
        self._since_climb: Optional[int] = None

    @property
    def rung(self) -> Rung:
        """The rung to draw the next frame on."""
        return self._steps[self._index]

    @property
    def settings(self) -> Mapping[str, Any]:
        """The settings the rung changes, empty at full quality."""
        return self.rung.settings

    def observe(self, milliseconds: float, rung: str) -> Rung:
        """Take one reading of the GPU's frame time, drawn on the rung named ``rung``; the rung to draw on next.

        A reading of another rung than the current one is left out: it arrives a frame or two after the ladder moved.
        """
        if rung == self.rung.name and milliseconds >= 0.0:
            self.take(milliseconds)
        return self.rung

    def take(self, milliseconds: float) -> None:
        if self._since_climb is not None:
            self._since_climb += 1
            if self._since_climb > self.raise_after:
                self._since_climb, self._patience = None, 1
        super().take(milliseconds)

    def reset(self, rung: str) -> None:
        """Hold the rung named ``rung``, the cheapest where there is none of that name, and forget the readings in progress."""
        self._index = next((index for index, each in enumerate(self._steps) if each.name == rung), 0)
        self._since_climb = None
        self.forget()

    def _readings_to_climb(self) -> int:
        return self.raise_after * self._patience

    def _predicted(self, milliseconds: float, index: int) -> float:
        return milliseconds * self._steps[index].cost / self.rung.cost

    def _move(self, index: int) -> None:
        before = self._index
        super()._move(index)
        if self._index > before:
            self._since_climb = 0
        elif self._index < before:
            if self._since_climb is not None:
                self._patience = min(self._patience * 2, MOST_PATIENCE)
            self._since_climb = None


class QualityGovernor:
    """Gives each reading of the GPU's frame time to the quality ladder or to dynamic resolution."""

    def __init__(self, ladder: QualityLadder) -> None:
        self.ladder = ladder

    def observe(self, gpu_milliseconds: float, cpu_milliseconds: Optional[float], rung: str, scale: float,
                resolution: Optional[DynamicResolution] = None) -> None:
        """Take the reading of a frame drawn on the rung named ``rung`` at the render scale ``scale``.

        ``cpu_milliseconds`` is the time the CPU took to make that frame, None where it was not measured:
        a frame over the target whose CPU took as long as its GPU moves nothing down, since a cheaper
        picture would not make it arrive sooner.  ``resolution`` is dynamic resolution's controller where
        it is on.  Over the target, the ladder goes down until it is on its last rung and then the
        resolution does; under it, the resolution comes back to its ceiling before the ladder climbs.
        """
        ladder = self.ladder
        if rung != ladder.rung.name or gpu_milliseconds < 0.0 or (resolution is not None and abs(scale - resolution.scale) > 1e-6):
            return
        over = gpu_milliseconds > ladder.target
        if over and cpu_milliseconds is not None and cpu_milliseconds >= gpu_milliseconds:
            ladder.forget()
            if resolution is not None:
                resolution.forget()
            return
        if resolution is not None and (ladder.at_bottom if over else not resolution.at_top):
            ladder.forget()
            resolution.observe(gpu_milliseconds, scale)
            return
        if resolution is not None:
            resolution.forget()
        ladder.observe(gpu_milliseconds, rung)
