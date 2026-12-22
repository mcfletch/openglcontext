"""The quality ladder of a device pass (``qualityLadder``): the settings a frame is drawn with and the measurement that moves them.

The pass holds one :class:`QualityPacer`.  :meth:`~QualityPacer.begin` is called as a frame starts: it takes the GPU time of an earlier
frame where one has arrived and moves the ladder (:class:`~OpenGLContext.passes.qualityladder.QualityGovernor`, which also moves
dynamic resolution where that is on).  :meth:`~QualityPacer.start` and :meth:`~QualityPacer.stop` stamp the frame's command buffer, so the
time is that of everything the frame records.  The pass reads each setting through :meth:`~QualityPacer.number` and
:meth:`~QualityPacer.shading_rate`.

The CPU time a reading carries is the time from :meth:`~QualityPacer.begin` to :meth:`~QualityPacer.stop`: what the pass takes to
prepare and record the frame, without the wait for the GPU that follows its submission.

A setting the definition or the shell names is not in any rung.  A run whose frames are read back
(:attr:`~OpenGLContext.context.Context.renderingForCapture`, or a recording) is drawn at full quality.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Container, Mapping
from types import MappingProxyType
from typing import Any, NamedTuple, Optional

from OpenGLContext import renderoptions
from OpenGLContext.passes.dynamicresolution import DynamicResolution
from OpenGLContext.passes.qualityladder import SETTINGS, QualityGovernor, QualityLadder, rungs_for
from OpenGLContext.passes.temporaldriver import TARGET_MILLISECONDS, TemporalDriver
from OpenGLContext.render.device import Device, Frame, GpuTimer

log = logging.getLogger(__name__)

__all__ = ['VARIABLES', 'QualityPacer', 'Reading', 'fragment_size']

#: The environment variable of each setting the ladder may change.
VARIABLES: Mapping[str, str] = MappingProxyType({
    'sampleLightsShare': 'OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE',
    'sampleLightsNearest': 'OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST',
    'rayTracedReflectionShare': 'OPENGLCONTEXT_RAY_REFLECTION_SHARE',
    'rayTracedOcclusionShare': 'OPENGLCONTEXT_RAY_OCCLUSION_SHARE',
    'volumetricFogHaloLights': 'OPENGLCONTEXT_FOG_HALO_LIGHTS',
    'litShadingRate': 'OPENGLCONTEXT_LIT_SHADING_RATE',
    'emissiveMergeDistance': 'OPENGLCONTEXT_EMISSIVE_MERGE_DISTANCE',
    'levelDetail': 'OPENGLCONTEXT_LEVEL_DETAIL',
})

_NOTHING: Mapping[str, Any] = MappingProxyType({})


class Reading(NamedTuple):
    """What a finished frame took, and what it was drawn with."""

    gpu_milliseconds: float
    cpu_milliseconds: float
    rung: str
    scale: float


def fragment_size(name: str) -> tuple[int, int]:
    """The pixels across and down that one run of the fragment shader covers at the ``litShadingRate`` ``name``, e.g. ``'2x1'``."""
    across, down = name.split('x')
    return (int(across), int(down))


def _read_back(context: Any) -> bool:
    """Whether the frames of ``context`` are read back, so that their quality may not follow the machine's speed."""
    return bool(getattr(context, 'renderingForCapture', False) or getattr(context, 'recording', False))


class QualityPacer:
    """The quality ladder of one pass."""

    def __init__(self) -> None:
        #: The milliseconds of GPU time a frame is to take; None for the definition's ``qualityTarget`` where that is assigned or named by the
        #: shell, else dynamic resolution's target, :data:`~OpenGLContext.passes.temporaldriver.TARGET_MILLISECONDS` unless that was changed.
        self.target_milliseconds: Optional[float] = None
        #: The controller while the ladder runs, else None.
        self.governor: Optional[QualityGovernor] = None
        self._allowed: frozenset[str] = frozenset()
        self._started = 0.0
        #: Whether the last reading was over the target with nothing left to lower, and whether the CPU held it up: said once while it lasts.
        self._said_lowest = self._said_held = self._said_loading = False
        self.forget_device()

    def forget_device(self) -> None:
        """Drop the timer, which is of the device that is gone; the next frame makes one.  The rung and the target stay."""
        self._timer: Optional[GpuTimer] = None
        self._no_timer = False
        self._readings = 0
        self._timing = False

    @property
    def rung(self) -> Optional[str]:
        """The name of the rung the frame is drawn on, None where the ladder is not running."""
        return None if self.governor is None else self.governor.ladder.rung.name

    @property
    def settings(self) -> Mapping[str, Any]:
        """The settings the ladder changes for the frame."""
        return _NOTHING if self.governor is None else self.governor.ladder.settings

    def number(self, context: Any, name: str, default: int) -> int:
        """The setting ``name`` of the frame: the ladder's where it changes it, else the definition's, else the shell's."""
        found = self.settings.get(name)
        if found is not None:
            return int(found)
        return int(renderoptions.number(context, name, renderoptions.env_number_once(VARIABLES[name], default)))

    def measure(self, context: Any, name: str, default: float) -> float:
        """The setting ``name`` of the frame as a number that need not be whole, found as :meth:`number` finds one."""
        found = self.settings.get(name)
        if found is not None:
            return float(found)
        return renderoptions.number(context, name, renderoptions.env_number_once(VARIABLES[name], default))

    def flag(self, context: Any, name: str, default: bool) -> bool:
        """The switch ``name`` of the frame: the ladder's where it changes it, else the definition's, else the shell's."""
        found = self.settings.get(name)
        if found is not None:
            return bool(found)
        return renderoptions.flag(context, name, renderoptions.env_flag_once(VARIABLES[name], default))

    def shading_rate(self, context: Any) -> tuple[int, int]:
        """The ``litShadingRate`` of the frame, as :func:`fragment_size` has it."""
        return fragment_size(self.settings.get('litShadingRate') or renderoptions.option_choice(context, 'litShadingRate'))

    # -- a frame ------------------------------------------------------------
    def begin(self, context: Any, device: Device, driver: Optional[TemporalDriver], loading: bool = False,
              without: Container[str] = frozenset()) -> None:
        """At the start of a frame: whether the ladder runs, and where the reading that has arrived moves it.

        ``driver`` is the pass's temporal anti-aliasing, whose dynamic resolution the ladder's controller moves while it runs.  A reading
        taken while the scene is ``loading`` is left out.  ``without`` names settings that would change nothing in this frame; no rung
        holds them.
        """
        self._started = time.perf_counter()
        self._timing = False
        wanted = renderoptions.option_flag(context, 'qualityLadder') and not _read_back(context)
        if wanted and self._timer is None and not self._no_timer:
            self._timer = device.create_timer()
            if self._timer is None:
                self._no_timer = True
                log.info('qualityLadder is off: the device has no timestamp queries')
        running = wanted and self._timer is not None
        if driver is not None:
            driver.governed = running
        if not running:
            self.governor = None
            return
        if self.target_milliseconds:
            target = self.target_milliseconds
        elif renderoptions.was_set(context, 'qualityTarget', 'OPENGLCONTEXT_QUALITY_TARGET_MS'):
            target = float(renderoptions.option_number(context, 'qualityTarget'))
        else:
            target = TARGET_MILLISECONDS if driver is None else driver.target_milliseconds
        allowed = frozenset(name for name in SETTINGS if name not in without and not renderoptions.was_set(context, name, VARIABLES[name])
                            and (name != 'litShadingRate' or device.coarse_shading))
        if self.governor is None or allowed != self._allowed:
            ladder = QualityLadder(target, rungs_for(allowed))
            if self.governor is not None:
                ladder.reset(self.governor.ladder.rung.name)
            self.governor, self._allowed = QualityGovernor(ladder), allowed
            log.debug('quality ladder: %s', ', '.join(each.name for each in ladder.rungs))
        ladder = self.governor.ladder
        ladder.target = target
        resolution = None if driver is None else driver.dynamic
        if resolution is not None:
            resolution.target = target
        found = self.reading()
        if found is None:
            return
        if loading:
            if not self._said_loading:
                log.info('quality ladder: readings wait while the scene is still making shapes (the GPU took %.1f ms)', found.gpu_milliseconds)
            self._said_loading = True
            return
        self._said_loading = False
        before = ladder.rung.name
        scale_before = None if resolution is None else resolution.scale
        self.governor.observe(*found, resolution=resolution)
        if ladder.rung.name != before:
            log.info('quality ladder: %s to %s (the GPU took %.1f ms, the target is %.1f ms)',
                     before, ladder.rung.name, found.gpu_milliseconds, target)
        if resolution is not None and resolution.scale != scale_before:
            log.info('quality ladder: render scale %.2f to %.2f (the GPU took %.1f ms, the target is %.1f ms)',
                     scale_before, resolution.scale, found.gpu_milliseconds, target)
        self._say_limits(ladder, resolution, found, target)

    def _say_limits(self, ladder: QualityLadder, resolution: Optional[DynamicResolution], found: Reading, target: float) -> None:
        """Log once each time a frame stays over the target with nothing left to lower, and once each time the CPU is what holds it up."""
        over = found.gpu_milliseconds > target
        lowest = over and found.rung == ladder.rungs[-1].name and (resolution is None or found.scale <= resolution.steps[0] + 1e-6)
        held = over and found.cpu_milliseconds >= found.gpu_milliseconds
        if lowest and not self._said_lowest:
            log.info('quality ladder: at its lowest settings%s the GPU takes %.1f ms, over the target of %.1f ms (the CPU took %.1f ms)',
                     '' if resolution is None else ' and render scale %.2f' % resolution.scale, found.gpu_milliseconds, target, found.cpu_milliseconds)
        if held and not self._said_held:
            log.info('quality ladder: holds, the CPU took %.1f ms to make a frame the GPU finished in %.1f ms, over the target of %.1f ms',
                     found.cpu_milliseconds, found.gpu_milliseconds, target)
        self._said_lowest, self._said_held = lowest, held

    def reading(self) -> Optional[Reading]:
        """The frame the GPU has finished since the last call, or None."""
        timer = self._timer
        if timer is None:
            return None
        timer.poll()
        if timer.reading == self._readings or timer.milliseconds is None:
            return None
        self._readings = timer.reading
        cpu, rung, scale = timer.tag
        return Reading(timer.milliseconds, cpu, rung, scale)

    def start(self, frame: Frame) -> None:
        """Stamp the start of ``frame``'s commands, where the ladder runs and the last measurement has been read."""
        if self.governor is not None and self._timer is not None and self._timer.idle:
            frame.stamp(self._timer, 0)
            self._timing = True

    def stop(self, frame: Frame, scale: float) -> None:
        """Stamp the end of the commands of a frame drawn at the render scale ``scale``."""
        if not self._timing or self._timer is None:
            return
        self._timing = False
        frame.stamp(self._timer, 1)
        cpu = (time.perf_counter() - self._started) * 1000.0
        frame.resolve(self._timer, (cpu, self.rung, scale))
