"""Counts the fragments shaded with and without a depth prepass on a toy scene of overlapping rectangles.

Each rectangle is an opaque surface at one depth.  A fragment is shaded when the hardware runs the (expensive) fragment stage for it.  Four
cases are counted on a pixel grid:

- ``no prepass``: surfaces drawn in the given order, each fragment tested against the depth buffer before shading and shaded where it is nearer.
- ``prepass``: depth written first, then a pass that shades only fragments at the depth the prepass left, so each visible pixel is shaded once.
- ``late depth test``: a pass whose fragment stage runs before the depth test, as when it may discard and writes depth; every rasterised fragment is shaded.
- ``covered``: the pixels at least one rectangle covers, the least any method shades.

Run it: ``python docs/guide/examples/geometry_overdraw.py``
"""
from __future__ import annotations

import argparse
from typing import NamedTuple, Optional

import numpy as np


class Rect(NamedTuple):
    """An axis-aligned opaque surface: pixel columns ``x0`` up to ``x1`` and rows ``y0`` up to ``y1``, at ``depth`` (smaller is nearer)."""

    x0: int
    y0: int
    x1: int
    y1: int
    depth: float


def toy_scene(count: int = 40, size: int = 128, seed: int = 0) -> list[Rect]:
    """``count`` rectangles in a ``size`` by ``size`` frame, each a quarter to half of a side long, at distinct random depths."""
    rng = np.random.default_rng(seed)
    depths = rng.permutation(count) / float(count)
    found = []
    for depth in depths:
        width, height = rng.integers(size // 4, size // 2, size=2)
        x0, y0 = rng.integers(0, size - width), rng.integers(0, size - height)
        found.append(Rect(int(x0), int(y0), int(x0 + width), int(y0 + height), float(depth)))
    return found


def front_to_back(rects: list[Rect]) -> list[Rect]:
    """``rects`` nearest first, the order that lets a depth test reject the most."""
    return sorted(rects, key=lambda each: each.depth)


def back_to_front(rects: list[Rect]) -> list[Rect]:
    """``rects`` farthest first, the order in which every later surface passes the depth test."""
    return sorted(rects, key=lambda each: -each.depth)


def shaded_without_prepass(rects: list[Rect], size: int = 128) -> int:
    """The fragments shaded when ``rects`` are drawn in order, each shaded where its depth is less than the buffer's."""
    buffer = np.full((size, size), np.inf)
    shaded = 0
    for each in rects:
        window = buffer[each.y0:each.y1, each.x0:each.x1]
        passes = np.asarray(each.depth < window)
        shaded += int(passes.sum())
        window[passes] = each.depth
    return shaded


def visible_depth(rects: list[Rect], size: int = 128) -> np.ndarray:
    """The depth buffer a prepass leaves: the least depth at each pixel, infinite where no rectangle is."""
    buffer = np.full((size, size), np.inf)
    for each in rects:
        window = buffer[each.y0:each.y1, each.x0:each.x1]
        np.minimum(window, each.depth, out=window)
    return buffer


def shaded_with_prepass(rects: list[Rect], size: int = 128) -> int:
    """The fragments shaded by a pass that follows the prepass and keeps a fragment whose depth equals the one the prepass left."""
    kept = visible_depth(rects, size)
    shaded = 0
    for each in rects:
        shaded += int(np.count_nonzero(kept[each.y0:each.y1, each.x0:each.x1] == each.depth))
    return shaded


def shaded_late(rects: list[Rect]) -> int:
    """The fragments shaded where the depth test runs after the fragment stage: every fragment of every rectangle."""
    return sum((each.x1 - each.x0) * (each.y1 - each.y0) for each in rects)


def covered_pixels(rects: list[Rect], size: int = 128) -> int:
    """The pixels at least one rectangle covers."""
    return int(np.isfinite(visible_depth(rects, size)).sum())


def counts(rects: list[Rect], size: int = 128) -> dict[str, int]:
    """Every count of the module for ``rects``, in the order they are drawn, and sorted both ways."""
    return {
        'covered': covered_pixels(rects, size),
        'prepass': shaded_with_prepass(rects, size),
        'no prepass, front to back': shaded_without_prepass(front_to_back(rects), size),
        'no prepass, as given': shaded_without_prepass(rects, size),
        'no prepass, back to front': shaded_without_prepass(back_to_front(rects), size),
        'late depth test': shaded_late(rects),
    }


def main(argv: Optional[list[str]] = None) -> None:
    """Print the counts for a scene of ``--count`` rectangles."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--count', type=int, default=40)
    parser.add_argument('--size', type=int, default=128)
    parser.add_argument('--seed', type=int, default=0)
    arguments = parser.parse_args(argv)
    rects = toy_scene(arguments.count, arguments.size, arguments.seed)
    found = counts(rects, arguments.size)
    covered = found['covered']
    print('%-28s %10s %14s' % ('case', 'fragments', 'per covered px'))
    for name, number in found.items():
        print('%-28s %10d %14.2f' % (name, number, number / covered))
    print('triangles: %d in the prepass and %d more in the pass after it' % (2 * len(rects), 2 * len(rects)))


if __name__ == '__main__':
    main()
