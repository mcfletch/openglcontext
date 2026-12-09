"""Depth linearisation and depth precision for the projection the device pass draws with.

The pass writes depth as a 32-bit float (Vulkan's ``D32_SFLOAT``) in 0 to 1, 0 at the near plane and 1 at the far plane, from the engine's
perspective matrix with its depth range turned from -1..1 to 0..1 (``webgpuscene.webgpu_clip``).  A pixel's depth is a hyperbola in its distance,
so most of the 0..1 range is spent near the camera.  ``metres_per_step`` measures what that costs far away, and what a reversed range would give.

Run it: ``python docs/guide/examples/geometry_depth.py``
"""
from __future__ import annotations

import argparse
from typing import Any, Optional

import numpy as np

#: The default near and far planes of a ``ViewPlatform``, in metres.
NEAR, FAR = 0.3, 50000.0


def depth_of_distance(distance: Any, near: float = NEAR, far: float = FAR) -> np.ndarray:
    """The depth, 0 at ``near`` and 1 at ``far``, of a point ``distance`` metres in front of the camera along its axis."""
    d = np.asarray(distance, dtype=np.float64)
    return np.asarray(far * (d - near) / ((far - near) * d))


def distance_of_depth(depth: Any, near: float = NEAR, far: float = FAR) -> np.ndarray:
    """The distance in metres that a depth in 0 to 1 stands for; the inverse of :func:`depth_of_distance`, which a pass uses to rebuild a position."""
    z = np.asarray(depth, dtype=np.float64)
    return np.asarray(far * near / (far - z * (far - near)))


def reversed_depth_of_distance(distance: Any, near: float = NEAR, far: float = FAR) -> np.ndarray:
    """The depth of the reversed range, 1 at ``near`` and 0 at ``far``, which float depth stores with more steps where the hyperbola is flat."""
    return np.asarray(1.0 - depth_of_distance(distance, near, far))


def metres_per_step(distance: float, near: float = NEAR, far: float = FAR, reverse: bool = False, bits: Optional[int] = None) -> float:
    """The metres between the depth values on either side of the one a surface ``distance`` metres away is stored as.

    The stored value is a float32 (the next one up is :func:`numpy.spacing` away), or with ``bits`` a fixed-point value of that many bits.
    Two surfaces closer together than this can store the same depth, which z-fights.
    """
    stored = np.float32(reversed_depth_of_distance(distance, near, far) if reverse else depth_of_distance(distance, near, far))
    step = float(np.spacing(stored)) if bits is None else 1.0 / (2 ** bits - 1)
    depth = float(depth_of_distance(distance, near, far))
    # The reversed range stores 1 - depth, so one step up in what it stores is one step down in depth.
    neighbour = depth - step if reverse else depth + step
    return float(abs(distance_of_depth(neighbour, near, far) - distance))


def table(distances: tuple[float, ...] = (1.0, 10.0, 100.0, 1000.0, 10000.0)) -> list[tuple[float, float, float, float]]:
    """For each distance: the metres per step of the engine's float32 depth, of a 24-bit fixed-point depth, and of a reversed float32 depth."""
    return [(d, metres_per_step(d), metres_per_step(d, bits=24), metres_per_step(d, reverse=True)) for d in distances]


def main(argv: Optional[list[str]] = None) -> None:
    """Print the table."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--near', type=float, default=NEAR)
    parser.add_argument('--far', type=float, default=FAR)
    arguments = parser.parse_args(argv)
    print('near %g m, far %g m' % (arguments.near, arguments.far))
    print('%10s %14s %14s %14s' % ('metres', 'float32', 'fixed 24 bit', 'reversed f32'))
    for distance in (1.0, 10.0, 100.0, 1000.0, 10000.0):
        found = (metres_per_step(distance, arguments.near, arguments.far),
                 metres_per_step(distance, arguments.near, arguments.far, bits=24),
                 metres_per_step(distance, arguments.near, arguments.far, reverse=True))
        print('%10g %14.6g %14.6g %14.6g' % (distance, *found))


if __name__ == '__main__':
    main()
