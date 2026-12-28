"""A bounded run: how many frames it draws, what it captures and the clock it runs on.

``OPENGLCONTEXT_AUTO_EXIT_FRAMES`` asks a context to draw that many frames and exit,
``OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR`` to write the last of them to a picture there, and
:func:`OpenGLContext.video.clock.capture_clock` puts such a run on a frame-counting clock.
:class:`CaptureRun` holds that state for a :class:`~OpenGLContext.context.Context`, as
``context.captureRun``; it opens no window and makes no graphics call.
"""
from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Optional

from OpenGLContext import renderoptions

if TYPE_CHECKING:
    from OpenGLContext.video.clock import FixedStepClock

log = logging.getLogger(__name__)

__all__ = ['CaptureRun']


class CaptureRun:
    """The bound, the capture and the clock of one context's run."""

    #: The frames the run draws before it exits; None for an interactive run, and once :meth:`disarm` is called.
    frames: Optional[int] = None
    #: The frames counted so far: those drawn with no load still arriving.
    count = 0
    #: The frames drawn after those with the clock standing still, for light that settles over many frames.
    settle = 0
    #: Where the last frame is written; None writes none.
    directory: Optional[str] = None
    #: Whether this run's frames are read back.  Set for a bounded run and for a settle capture, and not cleared
    #: by :meth:`disarm`: the frame drawn after it is the one the picture is of.
    capturing = False
    #: The frame-counting clock this run advances, if it has one.
    clock: Optional["FixedStepClock"] = None

    def read_environment(self) -> None:
        """Take the bound and the capture directory from the environment."""
        frames = renderoptions.env_text('OPENGLCONTEXT_AUTO_EXIT_FRAMES')
        if frames:
            try:
                self.frames = int(frames)
                self.count = 0
                self.capturing = True
                log.info("Auto-exit enabled: will exit after %s frames", self.frames)
            except ValueError:
                log.warning("Invalid OPENGLCONTEXT_AUTO_EXIT_FRAMES value: %s", frames)
        self.settle = max(0, int(renderoptions.env_number('OPENGLCONTEXT_AUTO_EXIT_SETTLE', 0)))
        directory = renderoptions.env_text('OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR')
        if directory:
            self.directory = directory
            log.info("Auto-exit capture enabled: screenshots will be saved to %s", directory)

    def install_clock(self) -> Optional["FixedStepClock"]:
        """Put the run on a frame-counting clock if it is a capture, and return the clock."""
        from OpenGLContext.video.clock import capture_clock  # noqa: PLC0415 read when a context is built

        clock = capture_clock()
        if clock is not None:
            clock.install()
            log.info("Capture clock: %s frames a second, counted", clock.frame_rate[0])
        self.clock = clock
        return clock

    def restore_clock(self) -> None:
        """Give back the clock the run replaced.  Safe to call twice.

        The time source is process-wide, so a finished context must not leave the world advanced by frames
        nobody is drawing.
        """
        if self.clock is not None:
            self.clock.restore()
            self.clock = None

    def frame(self, loads_pending: bool) -> bool:
        """Count one call to draw, and return whether it ends a bounded run.

        A frame drawn while a load is still arriving is not one of the scene that is to be captured: the clock
        stands still and the count does not move. The clock also stands still for the ``settle`` frames that
        follow the ones asked for, so the picture is of the moment it would be of without them.
        """
        if loads_pending:
            return False
        if self.clock is not None and (self.frames is None or self.count < self.frames):
            self.clock.advance()
        if self.frames is None:
            return False
        self.count += 1
        return self.count >= self.frames + self.settle

    def wants_frames(self) -> bool:
        """Whether a bounded run has frames still to count."""
        return self.frames is not None and self.count < self.frames + self.settle

    def disarm(self) -> None:
        """Stop counting, so that the frame drawn for the capture does not end the run again."""
        self.frames = None

    def capture_path(self, name: str) -> Optional[str]:
        """The PNG the last frame is written to, or None where no directory was asked for.

        ``OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME`` replaces ``name``.
        """
        if not self.directory:
            return None
        name = renderoptions.env_text('OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME', name)
        return os.path.join(self.directory, '%s.png' % name)
