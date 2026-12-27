"""Reading the finished frame out of the framebuffer, and writing it to a PNG

A read of the window target + a vertical flip (a target numbers rows from the
bottom, an image from the top) + a Pillow save, in one place for
the auto-exit hook, the interactive save-image handler, the regression harness
and the test capture runners.

Capture the back buffer from :meth:`OpenGLContext.context.Context.presentFrame`,
before the swap: reading it *after* the swap returns an older frame.
"""
import logging
import os
from collections.abc import Callable
from typing import Any, Optional

import numpy as np
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import state as render_state
from OpenGLContext.render import targets

log = logging.getLogger(__name__)


def ensure_pillow() -> Any:
    """Return the Pillow ``Image`` module, or None (with a warning) if unavailable."""
    try:
        from PIL import Image
        return Image
    except ImportError:
        log.warning("Pillow not available, image saving disabled")
        return None


def read_back_buffer(hud_height: int = 0, context: Any = None) -> tuple[Any, int, int]:
    """Read the current back buffer as a top-down RGB uint8 array.

    hud_height -- pixels to drop from the *bottom* of the frame (where the HUD /
        frame-rate counter is drawn), so regression captures ignore it.
    context - the context the frame is of.  One whose window system does not
        draw with GL (a WebGPU context) answers the frame its window system
        reads back, with no GL call.  With none named on such an API, the one
        drawing on this thread is read.

    Returns ``(pixels, width, height)`` where ``pixels`` has shape
    ``(height, width, 3)`` and is already flipped to top-down image order.
    """
    if context is None and not render_backend.current().drives_current_context:
        from OpenGLContext.context import getCurrentContext  # noqa: PLC0415 context imports this module
        context = getCurrentContext()
    if context is not None and not context.windowsystem.drawsWithGL:
        frame = context.windowsystem.readFrame()
        frame = frame[:max(1, frame.shape[0] - hud_height)] if hud_height > 0 else frame
        return frame, frame.shape[1], frame.shape[0]
    # The viewport the window system set, asked of the context rather than kept.
    cache = render_state.cache()
    cache.forget_framebuffers()
    _vx, _vy, vp_width, vp_height = cache.viewport()
    y = hud_height if hud_height > 0 else 0
    height = max(1, vp_height - hud_height) if hud_height > 0 else vp_height
    width = vp_width

    # Read the on-screen result from the window, whatever a post-process pass left bound:
    # the window target reads the buffer that holds the finished frame.
    rows = targets.window_target().read_color(0, y, width, height)
    pixels = np.flipud(rows[..., :3]).copy()
    return pixels, width, height


def save_png(filepath: str, pixels: Any) -> bool:
    """Save a top-down RGB uint8 array to ``filepath`` as PNG. Returns success bool."""
    if pixels is None:
        log.error("No pixels to save")
        return False
    Image = ensure_pillow()
    if Image is None:
        return False
    os.makedirs(os.path.dirname(filepath) or '.', exist_ok=True)
    Image.fromarray(pixels, mode='RGB').save(filepath)
    return True


def capture_to_png(filepath: str, hud_height: int = 0,
                   skip_blank: bool = True, context: Any = None) -> bool:
    """Read the back buffer and save it to ``filepath``.

    skip_blank -- when True, an all-black frame is not written (the renderer often
        produces a blank first frame; callers that save every frame want the last
        good one to survive). Returns True only when a file was written.
    context - the context the frame is of, as :func:`read_back_buffer` takes it.
    """
    try:
        pixels, _w, _h = read_back_buffer(hud_height, context)
    except Exception as err:  # pragma: no cover - diagnostic only
        log.warning("back-buffer read failed: %r", err)
        return False
    if skip_blank and not pixels.any():
        return False
    return save_png(filepath, pixels)


class SettleCapture:
    """Capture once the scene has settled, then signal the caller to exit.

    Some renderers (e.g. the analytic-sky IBL) take several frames to converge, so a
    single-frame capture reads wrong. A caller drives this from its ``presentFrame``:
    it calls :meth:`tick` every frame and, once both the wall-clock delay and the
    minimum frame count are satisfied, ``tick`` captures to ``path`` and returns True
    so the caller can quit. ``delay`` is a floor on time, ``min_frames`` a floor on
    frames -- whichever is longer wins. A context drawing with ``quality.temporalAA`` is also waited on until
    :meth:`~OpenGLContext.context.Context.framesToConverge` is 0. Until the frame is taken the context's
    :attr:`~OpenGLContext.context.Context.settlingCapture` is True.
    """

    def __init__(self, path: str, delay: float = 0.0, min_frames: int = 1,
                 hud_height: int = 0, context: Any = None) -> None:
        self.path = path
        #: The context the frame is of, as :func:`read_back_buffer` takes it.
        self.context = context
        self.delay = float(delay)
        self.min_frames = max(1, int(min_frames))
        self.hud_height = hud_height
        self._frames = 0
        self._start: Optional[float] = None
        self.done = False
        #: Answers whether what the scene is waiting for has arrived (a streamed world's tiles); the capture
        #: is taken only after it has answered yes for ``quiet_frames`` frames in a row. None waits for nothing.
        self.ready: Optional[Callable[[], bool]] = None
        self.quiet_frames = 0
        self._quiet = 0
        self._mark(True)

    def _mark(self, waiting: bool) -> None:
        """Set the context's :attr:`~OpenGLContext.context.Context.settlingCapture`, where it has a context that takes attributes"""
        if self.context is not None:
            try:
                self.context.settlingCapture = waiting
            except AttributeError:
                pass

    def frames_still_wanted(self) -> int:
        """The frames the context says its resolve over time (``quality.temporalAA``) still wants, and the shapes its pass has still to prepare, or 0.

        A history takes several frames to reach the picture a still camera converges on, so a frame
        read before then differs from the one a viewer settles on.
        """
        wanted = getattr(self.context, 'framesToConverge', None)
        preparing = getattr(self.context, 'shapesPreparing', None)
        return (int(wanted()) if callable(wanted) else 0) + (int(preparing()) if callable(preparing) else 0)

    def tick(self) -> bool:
        """Advance one frame; capture + return True when settled, else False."""
        if self.done:
            return False
        if self.ready is not None:
            self._quiet = self._quiet + 1 if self.ready() else 0
            if self._quiet < self.quiet_frames:
                return False
        # perf_counter is imported lazily so importing this module never touches a
        # clock (keeps it safe for deterministic/replayable environments).
        from time import perf_counter
        if self._start is None:
            self._start = perf_counter()
        self._frames += 1
        if self._frames < self.min_frames:
            return False
        if perf_counter() - self._start < self.delay:
            return False
        if self.frames_still_wanted() > 0:
            return False
        taken = (read_back_buffer(self.hud_height) if self.context is None
                 else read_back_buffer(self.hud_height, self.context))
        save_png(self.path, taken[0])
        self.done = True
        self._mark(False)
        return True
