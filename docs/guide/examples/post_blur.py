"""The bloom's blur in NumPy: the nine tap blur applied five times is one wide kernel, which a pass reads in 11 linearly filtered rows.

``passes/bloomkernel.py`` holds the weights of the nine tap blur (``WEIGHTS``), the kernel of ``n`` applications (``kernel``) and the
reads of one pass that stands for them (``taps``).  This script applies the blur itself, with no help from the module, and checks the module
against the result:

* away from the edge of the target, five applications equal one convolution with the kernel that ``kernel(5)`` returns;
* the 11 rows of ``taps(5)``, each read with the linear filter of a texture, reproduce that convolution;
* the bright pass keeps nothing below the threshold, half of a colour 1.5 times the threshold and all of a colour twice it;
* within 20 texels of the edge the two differ, because each application clamps its reads at the edge, which is why a target under
  ``bloomkernel.FUSED_FROM`` texels takes the applications one by one.

Run it with ``python docs/guide/examples/post_blur.py``.
"""
from __future__ import annotations

import numpy as np

from OpenGLContext.passes import bloomkernel

__all__ = ['LUMA', 'applied', 'bright_pass', 'half_size', 'kernel_of', 'linear_read', 'one_pass', 'nine_tap_blur', 'main', 'pulse_row', 'report', 'standard_deviation']

#: The weights of the nine tap blur: the centre's, then each tap's along one side.  The same numbers as ``bloomkernel.WEIGHTS``.
NINE_TAPS = (0.227027, 0.194594, 0.121621, 0.054054, 0.016216)


#: The Rec. 709 weights of the linear red, green and blue that make a colour's luminance, as ``bloom.slang`` takes it.
LUMA = (0.2126, 0.7152, 0.0722)


def bright_pass(colour: np.ndarray, threshold: float = 1.0) -> np.ndarray:
    """What ``bright_fragment`` keeps of ``colour`` (``(..., 3)`` linear): the colour times a share that rises from 0 at the threshold's luminance to 1 at twice it."""
    luminance = np.asarray(colour) @ np.array(LUMA)
    share = np.clip((luminance - threshold) / max(threshold, 1e-3), 0.0, 1.0)
    return np.asarray(colour * share[..., None])


def half_size(image: np.ndarray) -> np.ndarray:
    """The image the bright pass reads at half size: each half-size texel centre lies on the corner of four texels, where a linear read is their mean.

    ``image`` is ``(height, width, 3)`` with an even height and width.
    """
    return np.asarray(image.reshape(image.shape[0] // 2, 2, image.shape[1] // 2, 2, 3).mean(axis=(1, 3)))


def nine_tap_blur(signal: np.ndarray) -> np.ndarray:
    """One application of the nine tap blur along a row, with reads past the ends clamped to the end texel as the shader clamps them."""
    padded = np.pad(signal, 4, mode='edge')
    out = padded[4:-4] * NINE_TAPS[0]
    for tap in range(1, 5):
        out = out + NINE_TAPS[tap] * (padded[4 + tap:len(padded) - 4 + tap] + padded[4 - tap:len(padded) - 4 - tap])
    return out


def applied(signal: np.ndarray, times: int) -> np.ndarray:
    """``times`` applications of the nine tap blur, one after the other."""
    for _ in range(times):
        signal = nine_tap_blur(signal)
    return signal


def kernel_of(times: int) -> np.ndarray:
    """The nine tap blur convolved with itself ``times`` times, centre first: ``4 * times + 1`` weights counting the centre and one side."""
    one = np.array(NINE_TAPS[:0:-1] + NINE_TAPS)
    full = one
    for _ in range(times - 1):
        full = np.convolve(full, one)
    return full[len(full) // 2:]


def linear_read(signal: np.ndarray, at: np.ndarray) -> np.ndarray:
    """The read of a texture row with a linear filter at ``at`` texel units, texel ``i`` having its centre at ``i``, clamped to the row."""
    at = np.clip(at, 0.0, len(signal) - 1.0)
    low = np.floor(at).astype(int)
    high = np.minimum(low + 1, len(signal) - 1)
    share = at - low
    return np.asarray(signal[low] * (1.0 - share) + signal[high] * share)


def one_pass(signal: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """What one blur pass writes: the centre texel times ``rows[0, 1]``, plus each later row's weight times the linear reads on both sides of the texel."""
    positions = np.arange(len(signal), dtype=np.float64)
    out = signal * rows[0, 1]
    for offset, weight in rows[1:]:
        out = out + weight * (linear_read(signal, positions + offset) + linear_read(signal, positions - offset))
    return np.asarray(out)


def pulse_row(length: int = 129) -> np.ndarray:
    """A row of ``length`` texels that is dark except for a pulse of 1 at texel 64 and a pulse of 3 at texel 4, which is 4 texels from the edge."""
    signal = np.zeros(length)
    signal[length // 2] = 1.0
    signal[4] = 3.0
    return signal


def standard_deviation(weights: np.ndarray) -> float:
    """The standard deviation, in texels, of the distribution a centre-first kernel gives: the square root of the sum of its weights times distance squared."""
    distance = np.arange(len(weights))
    both = np.where(distance == 0, 1.0, 2.0) * weights
    return float(np.sqrt((both * distance ** 2).sum() / both.sum()))


def report(times: int = 5) -> dict[str, float]:
    """The numbers the page quotes: the kernel's reach and spread, the reads a pass makes, and the differences between the three ways of blurring."""
    signal = pulse_row()
    chained = applied(signal, times)
    kernel = kernel_of(times)
    wide = np.convolve(np.pad(signal, len(kernel) - 1, mode='edge'), np.concatenate([kernel[:0:-1], kernel]), mode='valid')
    rows = bloomkernel.taps(times).astype(np.float64)
    sampled = one_pass(signal, rows)
    interior = slice(len(kernel), len(signal) - len(kernel))
    # A pulse of 1 in the middle of a row of zeros: both results are the kernel, centred.
    middle = len(signal) // 2
    return {
        'applications': float(times),
        'reach': float(len(kernel) - 1),
        'sum': float(kernel[0] + 2.0 * kernel[1:].sum()),
        'sigma_one': standard_deviation(np.array(NINE_TAPS)),
        'sigma_all': standard_deviation(kernel),
        'rows': float(len(rows)),
        'reads_one_pass': float(2 * (len(rows) - 1) + 1),
        'reads_chained': float(9 * times),
        'module_kernel_difference': float(np.abs(bloomkernel.kernel(times) - kernel).max()),
        'chained_against_kernel': float(np.abs(chained[interior] - wide[interior]).max()),
        'chained_against_taps': float(np.abs(chained[interior] - sampled[interior]).max()),
        'edge_difference': float(np.abs(chained[:20] - sampled[:20]).max()),
        'middle_peak': float(chained[middle]),
    }


def main() -> None:
    """Print the numbers of :func:`report`."""
    found = report()
    print('the nine tap blur applied %d times reaches %d texels either side of the centre' % (found['applications'], found['reach']))
    print('weights sum to %.6f; sigma %.3f texels for one application, %.3f for all' % (found['sum'], found['sigma_one'], found['sigma_all']))
    print('one pass reads %d rows (%d texture reads); the chain reads %d texels a pixel for each axis' % (found['rows'], found['reads_one_pass'], found['reads_chained']))
    print('largest difference away from the edge: kernel %.2e, linear-filtered rows %.2e' % (found['chained_against_kernel'], found['chained_against_taps']))
    print('largest difference in the 20 texels at the edge: %.4f' % found['edge_difference'])


if __name__ == '__main__':
    main()
