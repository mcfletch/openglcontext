"""What a walk through a streamed world is judged by: one record for each frame, and the figures a run reports.  No GL.

A frame is timed in two parts.  ``record_ms`` is the CPU's: the streaming tick that makes, drops and adopts tiles, and the pass recording the
frame and submitting it.  ``gpu_ms`` is the time from the submission to the device being idle again, which is the graphics card's time for
the frame less what it overlapped with recording.  A frame that is drawn while the next is recorded takes the longer of the two, so
:attr:`FrameRecord.pipelined_ms` is that; the frames' sum is what a loop that waits for each frame to finish takes.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

__all__ = ['FrameRecord', 'Spike', 'percentile', 'spikes', 'summarise']


@dataclass(frozen=True)
class FrameRecord:
    """One frame of a walk.

    ``update_ms`` is the streaming tick, ``record_ms`` the whole of the CPU's part of the frame including it, ``gpu_ms`` the wait after
    submission.  ``tiles`` is how many tiles the frame drew, ``arrived`` how many of them it was the first to draw and ``dropped`` how many
    the frame before drew that it did not.  ``preparing`` is the shapes the pass left for later frames to make, ``pending`` the placements the
    ray scene left out for want of their structures.  ``draws`` and ``triangles`` are what the pass recorded, ``traced`` the triangles of the
    ray scene and ``placed`` its placements.  ``memory`` is the device memory the pass held in bytes.
    """

    index: int
    update_ms: float
    record_ms: float
    gpu_ms: float
    tiles: int
    arrived: int
    dropped: int
    preparing: int
    pending: int
    draws: int
    triangles: int
    traced: int
    placed: int
    memory: int
    structures: int = 0
    scratch: int = 0

    @property
    def pipelined_ms(self) -> float:
        """The frame's time where recording and the card's work overlap: the longer of the two."""
        return max(self.record_ms, self.gpu_ms)

    @property
    def serial_ms(self) -> float:
        """The frame's time where each frame is waited for."""
        return self.record_ms + self.gpu_ms

    def as_dict(self) -> dict[str, Any]:
        """The record as a plain dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class Spike:
    """A frame that took ``factor`` times the median of the walk, and what it was doing."""

    index: int
    milliseconds: float
    factor: float
    arrived: int
    dropped: int
    update_ms: float
    record_ms: float
    gpu_ms: float


def percentile(values: Sequence[float], share: float) -> float:
    """The ``share`` (0 to 100) percentile of ``values``; 0 for none."""
    return float(np.percentile(np.asarray(values, 'f8'), share)) if len(values) else 0.0


def spikes(frames: Sequence[FrameRecord], factor: float = 2.0, floor_ms: float = 8.0) -> list[Spike]:
    """The frames whose pipelined time is over ``factor`` times the walk's median and over the median by ``floor_ms``."""
    if not frames:
        return []
    median = percentile([frame.pipelined_ms for frame in frames], 50)
    found = []
    for frame in frames:
        if frame.pipelined_ms > factor * median and frame.pipelined_ms - median > floor_ms:
            found.append(Spike(frame.index, frame.pipelined_ms, frame.pipelined_ms / max(median, 1e-9), frame.arrived, frame.dropped,
                               frame.update_ms, frame.record_ms, frame.gpu_ms))
    return found


def summarise(frames: Sequence[FrameRecord]) -> dict[str, Any]:
    """The figures of a walk: the time of a frame (median, mean, 99th percentile, worst), where it goes, what is drawn and traced, the memory held, and the spikes.

    Times are in milliseconds of the pipelined frame unless named ``serial``.  ``spikes_at_arrival`` is how many of the spikes are frames in which a tile arrived.
    """
    if not frames:
        raise ValueError('a walk has at least one frame')
    pipelined = [frame.pipelined_ms for frame in frames]
    found = spikes(frames)
    return {
        'frames': len(frames),
        'median_ms': percentile(pipelined, 50),
        'mean_ms': float(np.mean(pipelined)),
        'p99_ms': percentile(pipelined, 99),
        'worst_ms': max(pipelined),
        'serial_median_ms': percentile([frame.serial_ms for frame in frames], 50),
        'record_median_ms': percentile([frame.record_ms for frame in frames], 50),
        'record_p99_ms': percentile([frame.record_ms for frame in frames], 99),
        'gpu_median_ms': percentile([frame.gpu_ms for frame in frames], 50),
        'gpu_p99_ms': percentile([frame.gpu_ms for frame in frames], 99),
        'update_median_ms': percentile([frame.update_ms for frame in frames], 50),
        'update_worst_ms': max(frame.update_ms for frame in frames),
        'tiles': max(frame.tiles for frame in frames),
        'tiles_arrived': sum(frame.arrived for frame in frames),
        'tiles_dropped': sum(frame.dropped for frame in frames),
        'draws_median': percentile([frame.draws for frame in frames], 50),
        'triangles_median': percentile([frame.triangles for frame in frames], 50),
        'traced_median': percentile([frame.traced for frame in frames], 50),
        'placed_median': percentile([frame.placed for frame in frames], 50),
        'memory_mb': max(frame.memory for frame in frames) / 1e6,
        'structures_mb': max(frame.structures for frame in frames) / 1e6,
        'scratch_mb': max(frame.scratch for frame in frames) / 1e6,
        'spikes': len(found),
        'spikes_at_arrival': sum(1 for spike in found if spike.arrived or spike.dropped),
        'worst_spikes': [asdict(spike) for spike in sorted(found, key=lambda spike: -spike.milliseconds)[:5]],
    }
