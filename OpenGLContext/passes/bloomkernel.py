"""The taps of the bloom's blur on the device passes.

The glow is blurred by a nine tap Gaussian applied ``BloomPass.BLUR_ITERATIONS`` times along each axis.  The blur is
linear, so applying it that many times is one convolution with the kernel convolved with itself that many times, which
is :func:`kernel`; a pass with that kernel reads the glow once along each axis in place of ``iterations`` times.
 Neighbouring taps of it are merged into one read of the linearly filtered texture (:func:`taps`), which gives the
weighted mean of the two texels it lies between.
"""
from __future__ import annotations

import numpy as np

__all__ = ['FUSED_FROM', 'MAX_ROWS', 'WEIGHTS', 'blur_plan', 'kernel', 'taps']

#: The weights of the nine tap blur: the centre's and then each tap's along one side of it.
WEIGHTS = (0.227027, 0.194594, 0.121621, 0.054054, 0.016216)
#: The rows of :func:`taps` a pass has room for: the centre and a pair of reads for each two texels of the kernel's
#: radius.
MAX_ROWS = 16
#: The texels a glow target is at least across and high for its blur to be made in one pass along each axis.  A pass
#: clamps its reads to the target, so the iterations of a blur, which clamp each in turn, differ from the one pass
#: within the blur's radius of the edge; the target is then wide enough for that to be a thin border.
FUSED_FROM = 160


def kernel(iterations: int) -> np.ndarray:
    """The weights of ``iterations`` applications of the nine tap blur as one kernel, from the centre out: ``4 *
    iterations + 1`` of them.
    """
    if iterations < 1:
        raise ValueError('the blur is applied at least once, not %d times' % (iterations,))
    one = np.array(WEIGHTS[:0:-1] + WEIGHTS, dtype=np.float64)
    full = one
    for _ in range(iterations - 1):
        full = np.convolve(full, one)
    return full[len(full) // 2:]


def taps(iterations: int) -> np.ndarray:
    """The reads of one pass along an axis that blurs as ``iterations`` applications of the nine tap blur do: ``(offset,
    weight)`` rows.

    The first row is the centre, read at offset 0.  Each later row is read at the offset in texels on both sides of the
    centre, with the weight on each: the two texels a pair of the kernel's neighbouring taps are at, merged into the one
    read between them that the texture's linear filter turns into their weights.  The weights of the rows sum to 1.
    """
    weights = kernel(iterations)
    rows = [(0.0, weights[0])]
    radius = len(weights) - 1
    for near in range(1, radius + 1, 2):
        if near < radius:
            both = weights[near] + weights[near + 1]
            rows.append(((near * weights[near] + (near + 1) * weights[near + 1]) / both, both))
        else:
            rows.append((float(near), weights[near]))
    if len(rows) > MAX_ROWS:
        raise ValueError(
            'a blur of %d iterations takes %d reads and a pass has room for %d' % (iterations, len(rows), MAX_ROWS)
        )
    return np.array(rows, dtype=np.float32)


def blur_plan(size: tuple[int, int], iterations: int) -> tuple[int, int]:
    """How a glow target of ``size`` texels is blurred as ``iterations`` applications of the nine tap blur:
    ``(applications a pass makes, passes)``.

    A target of :data:`FUSED_FROM` texels or more each way takes two passes, one along each axis, each making all the
    applications at once. A smaller one takes ``2 * iterations`` passes of one application each.
    """
    if min(size) >= FUSED_FROM:
        return iterations, 2
    return 1, 2 * iterations
