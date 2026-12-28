"""One pass's temporal anti-aliasing, a frame at a time: whether it runs, the jitter, the resolve.

The pass holds one :class:`TemporalDriver`. A frame goes through it in four steps:

1. :meth:`~TemporalDriver.configure` reads ``quality.temporalAA``, ``quality.renderScale`` and
   ``quality.textureLodBias`` from the context definition.
2. :meth:`~TemporalDriver.begin_draw` is called with the views about to be drawn. It plans the frame
   and, where the frame can be resolved, makes :meth:`~TemporalDriver.jitter` move the projection each
   view is drawn with.
3. :meth:`~TemporalDriver.end_draw` returns the projection to what the camera gave.
4. :meth:`~TemporalDriver.resolve` blends the frame into the history and answers the image to show.

A frame is resolved only when the window is one view. A window of several views, or of layers, is
drawn as it would be without the option: each part has a rectangle of its own and a camera of its own,
which a history of the whole window does not describe.

See ``docs/lighting-pipeline.rst``.
"""
from __future__ import annotations

import logging
import weakref
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import temporalaa
from OpenGLContext.passes.dynamicresolution import DynamicResolution
from OpenGLContext.passes.layerguard import LayerGuard
from OpenGLContext.passes.temporalaa import FramePlan, TemporalPlan
from OpenGLContext.strictfailures import release_or_log

log = logging.getLogger(__name__)

__all__ = ['TARGET_MILLISECONDS', 'TemporalDriver']

#: The GPU time a frame is to take where ``quality.adapt`` is on: a 60 Hz frame with a little to spare.
TARGET_MILLISECONDS = 15.0


class TemporalDriver:
    """The temporal anti-aliasing state of one render pass."""

    def __init__(self, make_resolve: Optional[Callable[[], Any]] = None) -> None:
        self.plan = TemporalPlan()
        #: The milliseconds of GPU time a frame is to take where ``quality.adapt`` moves the scale to meet it.
        self.target_milliseconds = TARGET_MILLISECONDS
        #: The render scale's controller while ``quality.adapt`` is on and the frame is ``taau``, else None.
        self.dynamic: Optional[DynamicResolution] = None
        #: Whether the quality ladder runs and gives :attr:`dynamic` its readings, in place of the pass's own
        #: measurement.  The scale then follows the frame time as the ladder's last step, unless ``quality.adapt`` was
        #: assigned or named by the shell.
        self.governed = False
        #: Makes the object that blends a frame into the history; the GL one unless a test gives another.
        self._make_resolve = make_resolve
        self._resolver: Any = None
        self._guard = LayerGuard('temporal resolve', off=self._lost, logger=log)
        self._frame: Optional[FramePlan] = None
        #: Whether the last frame begun was one that is resolved, which the count of frames still wanted describes.
        self._resolved = False
        self._view_projection: Optional[np.ndarray] = None
        #: The camera's :attr:`~OpenGLContext.move.viewplatform.ViewPlatform.cuts` as the frame before saw it.
        self._cuts = 0
        self._jittering = False
        self._drawn: Optional[np.ndarray] = None
        self._warned: set[str] = set()
        self._scene: Any = None
        self._scenes = 0

    # -- configuration -----------------------------------------------------
    def configure(self, source: Any, read_back: Optional[bool] = None) -> None:
        """Read the options from the context definition ``source`` finds.

        A pass whose ladder of settings is the quality ladder's own (the Vulkan pass) sets :attr:`governed` itself.
        Where ``read_back`` is given, a ``taau`` frame is governed by ``quality.adapt`` as :meth:`govern_by_ladder`
        says, ``read_back`` being whether the frame is a capture or a recording.
        """
        mode = renderoptions.option_choice(source, 'quality.temporalAA')
        if mode not in temporalaa.MODES:
            mode = 'off'
        if mode == 'taau' and read_back is not None:
            self.govern_by_ladder(source, read_back)
        scale = min(1.0, max(temporalaa.MIN_SCALE, renderoptions.option_number(source, 'quality.renderScale')))
        if mode == 'taau' and self._follows_frame_time(source):
            if self.dynamic is None or self.dynamic.steps[-1] != scale:
                self.dynamic = DynamicResolution(self.target_milliseconds, ceiling=scale,
                                                 floor=min(scale, temporalaa.MIN_SCALE))
            self.dynamic.target = self.target_milliseconds
            scale = self.dynamic.scale
        else:
            self.dynamic = None
        self.plan.configure(mode, scale)
        self.plan.lod_bias = renderoptions.option_number(source, 'quality.textureLodBias')

    def govern_by_ladder(self, source: Any, read_back: bool = False) -> None:
        """Let ``quality.adapt`` of ``source`` move the render scale by the GPU's time, as it does where the pass has a
        ladder of settings too.

        A frame that is ``read_back`` (a capture, a recording) is drawn at the scale the definition names.
         ``quality.target``, where the application or the shell set it, is the time aimed at.
        """
        self.governed = renderoptions.option_choice(source, 'quality.adapt') in ('settings', 'ladder') and not read_back
        if self.governed:
            if renderoptions.was_set(source, 'quality.target'):
                self.target_milliseconds = renderoptions.option_number(source, 'quality.target')
            else:
                self.target_milliseconds = TARGET_MILLISECONDS

    def _follows_frame_time(self, source: Any) -> bool:
        """Whether the scale follows the GPU's time: ``quality.adapt`` is ``resolution``, or ``ladder`` and the ladder
        runs.
        """
        adapt = renderoptions.option_choice(source, 'quality.adapt')
        return adapt == 'resolution' or (adapt == 'ladder' and self.governed)

    def observe_gpu(self, milliseconds: float, scale: float) -> None:
        """Give the controller one reading of the GPU's time for a frame drawn at ``scale``, if there is one."""
        if self.dynamic is not None:
            self.dynamic.observe(milliseconds, scale)

    @property
    def wanted(self) -> bool:
        """Whether the option is on and has not been switched off by a failure."""
        return self.plan.active and not self._guard.failed

    @property
    def active(self) -> bool:
        """Whether the frame being drawn has been jittered, and so is to be resolved."""
        return self._frame is not None

    # -- a frame -----------------------------------------------------------
    @staticmethod
    def resolvable(frames: Sequence[Any]) -> bool:
        """Whether a frame of ``frames`` can be resolved: it is one view and not a layer's part."""
        return len(frames) == 1 and getattr(frames[0], 'part', None) is None

    def scene_size(self, frames: Sequence[Any], size: tuple[int, int]) -> tuple[int, int]:
        """The size the views of a frame are drawn at, where ``size`` is the window's.

        ``quality.renderScale`` of it for a ``taau`` frame that will be resolved; the window's size for any
        other, which is drawn as it would be without the option.
        """
        if self.wanted and self.resolvable(frames):
            return temporalaa.scaled_size(size, self.plan.effective_scale)
        return size

    def begin_draw(self, frames: Sequence[Any], size: tuple[int, int], scene: Any) -> bool:
        """Plan the frame whose ``frames`` views are about to be drawn; True where it will be jittered."""
        self._frame = None
        self._jittering = False
        self._drawn = None
        self._resolved = False
        if not self.wanted:
            return False
        if not self.resolvable(frames):
            self._warn_once('views', 'temporal anti-aliasing resolves a window of one view; '
                                     'this frame is drawn without it')
            return False
        view = frames[0]
        frustum = getattr(view.camera, 'frustum', None)
        fov = float(frustum[0]) if frustum else 0.0
        current = np.asarray(view.modelproj, dtype='d')
        previous = self._view_projection
        moved = (
            previous is None or previous.shape != current.shape or not bool((np.abs(previous - current) <= 1e-9).all())
        )
        cuts = int(getattr(view.camera, 'cuts', 0))
        cut, self._cuts = cuts != self._cuts, cuts
        planned = self.plan.begin_frame(size, fov, 'one', self._scene_number(scene), cut=cut, moved=moved)
        self._frame = planned
        self._view_projection = current
        self._jittering = True
        self._resolved = True
        return True

    def frames_to_converge(self) -> int:
        """The frames the camera, if it stays where the last frame had it, still has to be drawn from.

        0 where the option is off, the frame was not resolved, or the history is as long as it gets.
        """
        if not self.wanted or not self._resolved:
            return 0
        return self.plan.frames_to_converge()

    def _scene_number(self, scene: Any) -> int:
        """A number that changes when ``scene`` is not the scene of the frame before.

        Compared by identity, since two scenes that are equal as values are still two scenes; the
        previous scene is held weakly where it can be.
        """
        previous = self._scene() if isinstance(self._scene, weakref.ref) else self._scene
        if scene is not previous:
            self._scenes += 1
            try:
                self._scene = weakref.ref(scene)
            except TypeError:
                self._scene = scene
        return self._scenes

    def jitter(self, projection: Any) -> Any:
        """``projection`` moved by this frame's offset while the views are drawn; as given otherwise."""
        frame = self._frame
        if not self._jittering or frame is None:
            return projection
        moved = self.plan.jitter.jittered(np.asarray(projection), frame.index, frame.internal_size)
        self._drawn = moved
        return moved

    @property
    def dither_shift(self) -> float:
        """The phase added to a dither pattern this frame, in [0, 1): it moves by the golden ratio a frame while
        the frame is jittered, so the resolve integrates a fade that is dithered; 0 otherwise."""
        frame = self._frame
        if not self._jittering or frame is None:
            return 0.0
        return (frame.index * 0.6180339887498949) % 1.0

    @property
    def drawn_projection(self) -> Optional[np.ndarray]:
        """The jittered projection the frame was last drawn with, or None where it was not jittered."""
        return self._drawn

    def end_draw(self) -> None:
        """Stop jittering: what is drawn from here on is drawn as the camera has it."""
        self._jittering = False

    @property
    def mip_bias(self) -> float:
        """The bias material textures are sampled with this frame."""
        return self.plan.mip_bias

    # -- the resolve -------------------------------------------------------
    def resolve(self, scene: Any, depth: Any, motion: Any = None, surface: Any = None) -> Any:
        """The frame blended into the history, or None where it was not jittered or the resolve failed.

        ``motion`` and ``surface`` are the G-buffer's attachments where the frame wrote them.
        """
        frame, view_projection = self._frame, self._view_projection
        self._frame = None
        if frame is None or view_projection is None or depth is None:
            return None
        image = self._guard.run(self._blend, scene, depth, frame, view_projection, motion, surface)
        if image is None:
            self.plan.failed()
        return image

    def _blend(self, scene: Any, depth: Any, frame: FramePlan, view_projection: np.ndarray,
               motion: Any = None, surface: Any = None) -> Any:
        if self._resolver is None:
            if self._make_resolve is not None:
                self._resolver = self._make_resolve()
            else:
                from OpenGLContext.passes.taapass import TemporalResolve
                self._resolver = TemporalResolve()
        if motion is None:
            return self._resolver.resolve(scene, depth, frame, view_projection, self.plan.accumulation)
        return self._resolver.resolve(scene, depth, frame, view_projection, self.plan.accumulation,
                                      motion, surface)

    def _lost(self) -> None:
        """What a failed resolve leaves: no frame in flight, and no history to trust."""
        self._frame = None
        self._jittering = False

    def release(self) -> None:
        """Give back the history's GL objects."""
        resolver, self._resolver = self._resolver, None
        if resolver is not None:
            release_or_log('the temporal history', resolver.release)

    def _warn_once(self, key: str, message: str) -> None:
        if key not in self._warned:
            self._warned.add(key)
            log.info(message)
