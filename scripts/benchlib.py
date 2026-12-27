"""What the benchmark scripts share, so that their figures can be compared."""
from __future__ import annotations

from collections.abc import Sequence

__all__ = ['percentile']


def percentile(ordered: Sequence[float], share: float) -> float:
    """The value ``share`` per cent of the way through the ascending ``ordered``, by linear interpolation."""
    if not ordered:
        raise ValueError('no values')
    position = (len(ordered) - 1) * share / 100.0
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)
