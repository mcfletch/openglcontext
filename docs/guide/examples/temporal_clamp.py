"""The neighbourhood clamp of the temporal resolve on a row of pixels. It removes the trail of a moving edge and costs a thin line some of its light.

A bar 8 pixels wide moves right across a dark row.  The camera is still, so reprojection by the camera leaves each pixel's history where
it is, and the history of a pixel the bar has left still holds the bar: a trail, the ghost.  Three resolves run on it:

* ``none`` blends the history in as it is, at the weight ``1 / min(frames so far, history length)`` of ``taa_resolve.slang``.
* ``clip`` first pulls the history into the colour box of the three pixels around it, the mean plus and minus ``sigmas`` standard
  deviations (the resolve's box is the 3 by 3 pixels of a picture, in YCoCg; this is one channel in one row).
* ``motion`` finds the history where the bar was, a speed's worth of pixels back, which is what the motion pass gives a moving shape, and clips it as ``clip`` does.

The second case is a line 0.7 pixels wide at rest, drawn with the 8 offsets of the jitter cycle.  A frame whose sample misses the line leaves
three dark pixels, the box shrinks to a point, and the clip pulls the history there to 0.

Run it with ``python docs/guide/examples/temporal_clamp.py``.
"""
from __future__ import annotations

import numpy as np

from OpenGLContext.passes import temporalaa
from OpenGLContext.passes.taapass import colour_box_sigmas

PIXELS = 48
BAR_WIDTH = 8.0
BAR_START = 4.0


def sample_bar(left: float, width: float = BAR_WIDTH, offset: float = 0.0) -> np.ndarray:
    """1 at each pixel whose centre, moved by ``offset``, lies in the bar from ``left`` to ``left + width``."""
    centres = np.arange(PIXELS) + 0.5 + offset
    return ((centres >= left) & (centres < left + width)).astype(np.float64)


def neighbourhood(current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The mean and the standard deviation of each pixel and its two neighbours (the edge pixels repeat)."""
    padded = np.pad(current, 1, mode='edge')
    stack = np.stack([padded[:-2], padded[1:-1], padded[2:]])
    mean = stack.mean(axis=0)
    return mean, np.sqrt(np.maximum((stack ** 2).mean(axis=0) - mean * mean, 0.0))


def clip_history(history: np.ndarray, current: np.ndarray, sigmas: float) -> np.ndarray:
    """``history`` pulled to the edge of the colour box (``sigmas`` deviations about the mean) where it lies outside it.

    The pull runs along the line to the box's centre, so a value outside the box ends on its edge.  The box is at least
    1e-4 wide, as the shader's is.
    """
    mean, spread = neighbourhood(current)
    extent = np.maximum(spread * sigmas, 1e-4)
    offset = history - mean
    outside = np.abs(offset) / extent
    return np.where(outside > 1.0, mean + offset / np.maximum(outside, 1.0), history)


def resolve(history: np.ndarray, current: np.ndarray, frame: int, sigmas: float = 0.0, history_length: int = temporalaa.HISTORY_LENGTH) -> np.ndarray:
    """The blend of frame number ``frame`` into ``history``, clipped to a box of ``sigmas`` deviations where that is above 0."""
    weight = 1.0 / min(frame + 1, history_length)
    if sigmas > 0.0:
        history = clip_history(history, current, sigmas)
    return history * (1.0 - weight) + current * weight


def moving_bar(frames: int = 40, speed: float = 0.5, mode: str = 'none', sigmas: float = colour_box_sigmas(0.0)) -> tuple[np.ndarray, np.ndarray]:
    """The history and the current frame after ``frames`` frames of a bar moving ``speed`` pixels a frame.

    ``mode`` is ``none``, ``clip`` or ``motion``; ``sigmas`` is the box's half-width in deviations for the last two.  The default is the
    width the resolve uses for a camera that is still (``colour_box_sigmas(0)``), which is the width a moving shape is clipped to
    under a still camera.
    """
    if mode not in ('none', 'clip', 'motion'):
        raise ValueError('mode is none, clip or motion, not %r' % (mode,))
    centres = np.arange(PIXELS) + 0.5
    history = sample_bar(BAR_START)
    current = history
    for number in range(1, frames):
        current = sample_bar(BAR_START + speed * number)
        before = history
        if mode == 'motion':
            before = np.interp(centres - speed, centres, history, left=0.0, right=0.0)
        history = resolve(before, current, number, sigmas if mode != 'none' else 0.0)
    return history, current


def trail(history: np.ndarray, current: np.ndarray) -> float:
    """The sum of the history over the pixels more than 2 pixels from the bar of ``current``: the light that is left where the bar is not."""
    centres = np.arange(PIXELS) + 0.5
    lit = np.nonzero(current > 0.5)[0]
    centre = (lit[0] + lit[-1] + 1) / 2.0
    far = np.abs(centres - centre) > BAR_WIDTH / 2.0 + 2.0
    return float(history[far].sum())


def thin_line(sigmas: float, width: float = 0.7, left: float = 10.3, frames: int = 64) -> float:
    """The light of a line ``width`` pixels wide at rest that the history holds, averaged over the last 32 of ``frames`` frames.

    The line's own light is ``width``.  The frames are drawn with the 8 offsets of the jitter cycle; ``sigmas`` is the clip's box, 0 for none.
    """
    jitter = temporalaa.ProjectionJitter(8)
    history = sample_bar(left, width, jitter.offset(0)[0])
    held = []
    for number in range(1, frames):
        current = sample_bar(left, width, jitter.offset(number)[0])
        history = resolve(history, current, number, sigmas)
        held.append(history.sum())
    return float(np.mean(held[-32:]))


def main() -> None:
    """Print the trail of a moving bar under each resolve, and the light of a thin line at rest."""
    wide = colour_box_sigmas(0.0)
    print('box half-width, camera still: %.2f deviations; camera moving 4 pixels a frame: %.2f' % (wide, colour_box_sigmas(4.0)))
    print('bar moving 0.5 pixel a frame, history after 40 frames, summed beyond 2 pixels of the bar:')
    for mode in ('none', 'clip', 'motion'):
        history, current = moving_bar(40, 0.5, mode)
        print('  %-7s %.3f' % (mode, trail(history, current)))
    print('line 0.7 pixel wide at rest, light the history holds (the line has 0.700):')
    for label, sigmas in (('none', 0.0), ('clip %.2f' % wide, wide), ('clip 0.75', colour_box_sigmas(4.0))):
        print('  %-9s %.3f' % (label, thin_line(sigmas)))


if __name__ == '__main__':
    main()
