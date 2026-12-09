"""An edge sampled at one point a pixel and at a Halton(2, 3) cycle of points, which shows why a frame is drawn with a sub-pixel jitter.

The scene is a straight edge across a 16 by 16 picture, slanted so that it crosses each row at another fraction of a pixel.  A frame is one
sample a pixel, at the pixel's centre moved by the frame's offset, and a sample is 1 inside the edge and 0 outside.  The offsets are the
engine's (``temporalaa.ProjectionJitter``) and the blend into the history is the resolve's: a frame enters at the weight
``1 / min(frames so far, history length)``.

Without a jitter every pixel is 0 or 1 and the edge is where the picture says it is to within half a pixel.  With it each pixel
converges on the share of its area that lies inside the edge, and the sum of a row's pixels is the edge's position in that row.

Run it with ``python docs/guide/examples/temporal_jitter.py``.
"""
from __future__ import annotations

import numpy as np

from OpenGLContext.passes import temporalaa

SIZE = 16
EDGE_START = 3.3
EDGE_SLOPE = 0.13


def inside(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Whether the points (``x``, ``y``), in pixels with y counted down, lie left of the edge."""
    return x < EDGE_START + EDGE_SLOPE * y


def edge_positions() -> np.ndarray:
    """Where the edge crosses the middle of each row, in pixels from the left."""
    return EDGE_START + EDGE_SLOPE * (np.arange(SIZE) + 0.5)


def coverage(subsamples: int = 64) -> np.ndarray:
    """The share of each pixel inside the edge, found with ``subsamples`` by ``subsamples`` points a pixel."""
    steps = (np.arange(subsamples) + 0.5) / subsamples
    rows, columns = np.mgrid[0:SIZE, 0:SIZE]
    total = np.zeros((SIZE, SIZE))
    for across in steps:
        for down in steps:
            total += inside(columns + across, rows + down)
    return total / subsamples ** 2


def frame(offset: tuple[float, float]) -> np.ndarray:
    """One frame: 1 where the sample of each pixel, at its centre moved by ``offset``, is inside the edge.

    ``offset`` is in pixels, positive to the right and up, as ``ProjectionJitter.offset`` gives it.
    """
    rows, columns = np.mgrid[0:SIZE, 0:SIZE]
    return inside(columns + 0.5 + offset[0], rows + 0.5 - offset[1]).astype(np.float64)


def accumulate(frames: int, phases: int = 8, history_length: int = temporalaa.HISTORY_LENGTH) -> np.ndarray:
    """The history after ``frames`` frames drawn with a cycle of ``phases`` offsets.

    Frame ``n`` enters at ``1 / min(n + 1, history_length)``: the first frames are averaged evenly and later ones
    replace a sixteenth of the history, as the resolve's ``weight`` does.
    """
    jitter = temporalaa.ProjectionJitter(phases)
    history = np.zeros((SIZE, SIZE))
    for number in range(frames):
        weight = 1.0 / min(number + 1, history_length)
        history = history * (1.0 - weight) + frame(jitter.offset(number)) * weight
    return history


def pixel_error(picture: np.ndarray) -> float:
    """The mean absolute difference between ``picture`` and each pixel's true coverage."""
    return float(np.abs(picture - coverage()).mean())


def edge_error(picture: np.ndarray) -> float:
    """The mean distance in pixels between the edge and the sum of each row of ``picture``.

    The values of a row sum to the edge's position in it where each pixel holds its coverage.
    """
    return float(np.abs(picture.sum(axis=1) - edge_positions()).mean())


def main() -> None:
    """Print the error of the edge for one sample a pixel and for cycles of 8, 16 and 32 offsets."""
    print('offsets of the first 8 frames: %s' % [tuple(round(value, 3) for value in temporalaa.ProjectionJitter(8).offset(n)) for n in range(8)])
    print('%-30s %-22s %s' % ('', 'pixel error (of 1)', 'edge position error (pixels)'))
    rows = [('one sample a pixel', frame((0.0, 0.0))),
            ('8 frames, 8 offsets', accumulate(8, 8)),
            ('16 frames, 16 offsets', accumulate(16, 16)),
            ('32 frames, 32 offsets', accumulate(32, 32, 32))]
    for label, picture in rows:
        print('%-30s %-22.4f %.3f' % (label, pixel_error(picture), edge_error(picture)))


if __name__ == '__main__':
    main()
