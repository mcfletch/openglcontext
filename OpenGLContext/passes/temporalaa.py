"""Temporal anti-aliasing and upscaling: the sub-pixel jitter and whether a frame's history can be used.

A temporal resolve draws each frame with the projection moved by a fraction of a pixel and blends
the result into the frames before it. Two decisions in that belong to no shader and need no GL:

* :class:`ProjectionJitter` is the offset each frame draws with and the projection that carries it.
* :class:`TemporalPlan` is the frame sequence: what size each frame is drawn at, which jitter it takes,
  and whether the history the resolve reads still describes what is on screen.

``ContextDefinition.temporalAA`` (``off``, ``taa`` or ``taau``), ``quality.renderScale`` and
``quality.textureLodBias`` are what a pass builds a plan from. ``taa`` draws at the window's size; ``taau``
draws at ``quality.renderScale`` of its width and height and the resolve brings the image to the window's
size.

Matrices follow the engine's row-vector convention: a point is ``p @ M``, and a clip-space offset
is the matrix's right-hand factor.
"""
from __future__ import annotations

import math
from collections.abc import Hashable
from dataclasses import dataclass
from typing import Optional

import numpy as np

__all__ = ['MODES', 'HISTORY_LENGTH', 'MIN_SCALE', 'halton', 'phase_count', 'scaled_size', 'ProjectionJitter',
           'FramePlan',
           'TemporalPlan']

#: The values ``quality.temporalAA`` takes.
MODES: tuple[str, ...] = ('off', 'taa', 'taau')

#: The frames of history a still image accumulates before it stops changing.
HISTORY_LENGTH = 16

#: The smallest fraction of the window's width and height a ``taau`` frame is drawn at.
MIN_SCALE = 0.25

#: The jitter cycle's length at full size, and the longest it grows to.
_MIN_PHASES = 8
_MAX_PHASES = 32


def halton(index: int, base: int) -> float:
    """The ``index``-th value of the Halton sequence in ``base``, in [0, 1).

    The index starts at 1: every base gives 0 for index 0.
    """
    if index < 1:
        raise ValueError('the Halton sequence starts at index 1, not %d' % index)
    result = 0.0
    fraction = 1.0
    while index > 0:
        fraction /= base
        result += fraction * (index % base)
        index //= base
    return result


def phase_count(scale: float) -> int:
    """The length of the jitter cycle for a frame drawn at ``scale`` of the window's size.

    8 at full size, growing with the square of the upscaling ratio so that every output pixel is
    covered by about as many samples, and 32 at most.
    """
    return max(_MIN_PHASES, min(_MAX_PHASES, round(_MIN_PHASES / (scale * scale))))


def scaled_size(size: tuple[int, int], scale: float) -> tuple[int, int]:
    """``size`` times ``scale`` on each axis, rounded, and at least one pixel across and high."""
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


class ProjectionJitter:
    """A Halton(2, 3) cycle of sub-pixel offsets, and a projection carrying one.

    An offset is in pixels of the frame being drawn, in [-0.5, 0.5) on each axis, positive to the
    right and up. The cycle repeats after ``phases`` frames.
    """

    def __init__(self, phases: int = _MIN_PHASES) -> None:
        if phases < 1:
            raise ValueError('a jitter cycle has at least one phase, not %d' % phases)
        self.phases = phases

    def offset(self, frame: int) -> tuple[float, float]:
        """The pixel offset of frame number ``frame``."""
        index = frame % self.phases + 1
        return halton(index, 2) - 0.5, halton(index, 3) - 0.5

    def jittered(self, projection: np.ndarray, frame: int, size: tuple[int, int]) -> np.ndarray:
        """``projection`` moved by frame ``frame``'s offset, for a frame ``size`` pixels across and high.

        A new matrix; the one given is not changed. The offset is applied in clip space, so it is the
        same number of pixels at every depth and in an orthographic projection as in a perspective one.
        """
        dx, dy = self.offset(frame)
        shift = np.identity(4)
        shift[3, 0] = 2.0 * dx / size[0]
        shift[3, 1] = 2.0 * dy / size[1]
        matrix = np.asarray(projection)
        result = np.asarray(matrix, dtype='d') @ shift
        shifted: np.ndarray = result.astype(matrix.dtype if matrix.dtype.kind == 'f' else 'f')
        return shifted


@dataclass(frozen=True)
class FramePlan:
    """What one frame of a temporal sequence is drawn with."""

    #: The frame's place in the jitter cycle: 0 for the first of a sequence.
    index: int
    #: Frames since the history was last reset, which the history holds: 0 for a frame with none.
    accumulated: int
    #: The pixel offset the frame's projection takes (see :class:`ProjectionJitter`).
    jitter: tuple[float, float]
    #: Whether the history the resolve reads describes what this frame shows.
    history_valid: bool
    #: Why the history was dropped, or None when it was kept.
    reset_reason: Optional[str]
    #: The size the scene is drawn at.
    internal_size: tuple[int, int]
    #: The size the resolve produces, which is the window's.
    output_size: tuple[int, int]


class TemporalPlan:
    """The sequence of frames a context draws with temporal anti-aliasing.

    One plan holds one view's sequence. :meth:`begin_frame` is called once a frame with what the
    frame is drawn from; the history is dropped when any of it differs from the frame before, and
    kept otherwise.
    """

    def __init__(self, mode: str = 'off', scale: float = 1.0, lod_bias: float = 0.0,
                 history_length: int = HISTORY_LENGTH) -> None:
        self.mode = 'off'
        self.scale = 1.0
        self.lod_bias = lod_bias
        self.history_length = max(1, history_length)
        self.jitter = ProjectionJitter(_MIN_PHASES)
        self._reset: Optional[str] = 'first frame'
        self._previous: Optional[tuple[Hashable, ...]] = None
        self._index = -1
        self._accumulated = -1
        self._rephase = False
        self._still = -1
        self.configure(mode, scale)
        self._reset = 'first frame'

    @property
    def active(self) -> bool:
        """Whether frames are drawn jittered and resolved at all."""
        return self.mode != 'off'

    @property
    def effective_scale(self) -> float:
        """The fraction of the window's size a frame is drawn at: ``scale`` for ``taau``, 1 otherwise."""
        return self.scale if self.mode == 'taau' else 1.0

    @property
    def accumulation(self) -> int:
        """The frames of history the resolve keeps: ``history_length``, or the jitter cycle where that is longer.

        An upscaling resolve has one sample in each scene pixel a frame, and an output pixel takes
        each of the cycle's offsets once, so a history shorter than the cycle never holds them all.
        """
        return max(self.history_length, self.jitter.phases) if self.mode == 'taau' else self.history_length

    @property
    def mip_bias(self) -> float:
        """The bias material textures are sampled with: log2 of the scale, and the authored sharpening."""
        return math.log2(self.effective_scale) + self.lod_bias

    def configure(self, mode: str, scale: float = 1.0) -> None:
        """Change the mode or the scale. A change drops the history; setting what is set does not."""
        if mode not in MODES:
            raise ValueError('temporalAA is one of %s, not %r' % (', '.join(MODES), mode))
        scale = min(1.0, max(MIN_SCALE, float(scale)))
        if (mode, scale) == (self.mode, self.scale):
            return
        self.mode, self.scale = mode, scale
        self.jitter = ProjectionJitter(phase_count(self.effective_scale))
        self._reset = 'settings change'

    def restart(self, keep_history: bool) -> None:
        """Have the jitter cycle begin again at the next frame, so that what follows does not depend on how many frames
        were drawn before.

        ``keep_history`` leaves the history to fade, so that no frame is shown without it; otherwise the next frame
        begins it again, as the first frame does.
        """
        if keep_history:
            self._rephase = True
        else:
            self._reset = 'restarted'

    def failed(self) -> None:
        """Say the frame just begun was not completed, so the history it was to write is not there."""
        self._reset = 'failed frame'

    def begin_frame(self, size: tuple[int, int], fov: float, layout: Hashable, scene: Hashable,
                    cut: bool = False, moved: bool = False) -> FramePlan:
        """Plan the next frame.

        ``size`` is the window's, ``fov`` the camera's field of view, ``layout`` anything that names
        how the window is divided into views, ``scene`` anything that changes when the scene is
        replaced, ``cut`` is True for a frame that jumps to a new viewpoint and ``moved`` for one
        whose camera is not where the frame before had it. A move keeps the history and starts
        the count :meth:`frames_to_converge` answers from.
        """
        state = (tuple(size), round(float(fov), 6), layout, scene)
        reason = self._reset
        if reason is None and self._previous is not None:
            if cut:
                reason = 'camera cut'
            elif state[0] != self._previous[0]:
                reason = 'resize'
            elif state[1] != self._previous[1]:
                reason = 'field of view'
            elif state[2] != self._previous[2]:
                reason = 'view layout'
            elif state[3] != self._previous[3]:
                reason = 'scene change'
        self._reset = None
        self._previous = state
        began = reason is not None or self._rephase
        self._rephase = False
        self._index = 0 if began else self._index + 1
        self._accumulated = 0 if reason is not None else self._accumulated + 1
        self._still = 0 if began or moved else self._still + 1
        width, height = size
        internal = scaled_size((width, height), self.effective_scale)
        return FramePlan(index=self._index, accumulated=self._accumulated, jitter=self.jitter.offset(self._index),
                         history_valid=reason is None, reset_reason=reason,
                         internal_size=internal, output_size=(width, height))

    def frames_to_converge(self) -> int:
        """The frames a camera that stops still has to be drawn before the image stops changing.

        The history is as long as it will be after ``accumulation`` frames with the camera where it
        is: counted from the last reset, or the last frame whose camera moved.
        """
        if not self.active:
            return 0
        return max(0, self.accumulation - 1 - self._still)
