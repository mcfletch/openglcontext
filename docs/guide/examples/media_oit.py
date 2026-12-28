"""Weighted blended transparency in NumPy with the engine's weight function, compared with the sorted blend.

A pixel is covered by a few transparent layers over an opaque background.  The sorted result lays the layers over the background from the
farthest to the nearest with the ``over`` operator.  The engine draws the layers in any order into two targets and composites once
(``passes/device/oittargets.py``, ``fragment_weighted`` of ``shaders/slang/pbr_lit.slang``, ``oit.slang``): the first target adds each layer's colour
times its opacity ``a`` and weight ``w`` and keeps the product of ``1 - a`` in its alpha, the second adds ``a w``, and the composite lays
``(1 - product) * sum(c a w) / sum(a w)`` over the background.  Both targets are 16-bit floats, which :func:`weighted_blended` rounds to
in each addition.

Four things are computed: the weight against opacity and depth (it is the cap 3000 for opacities from 0.03 up, at every depth), the error of
two layers against the sorted blend, the same pixel with its layers drawn in every order, and the sum of a 16-bit target against its range.

Run it with ``python docs/guide/examples/media_oit.py``.
"""
from __future__ import annotations

import itertools
from typing import NamedTuple, Sequence

import numpy as np

#: The weight's cap and floor, and the clamp of the composite's divisor, as ``pbr_lit.slang`` and ``oit.slang`` write them.
WEIGHT_CAP = 3000.0
WEIGHT_FLOOR = 1e-2
DIVISOR_RANGE = (0.001, 50000.0)


class Layer(NamedTuple):
    """One transparent surface at one pixel: its colour, its opacity and its window depth (0 at the near plane, 1 at the far plane)."""

    colour: tuple[float, float, float]
    alpha: float
    depth: float


def weight(alpha: float, depth: float) -> float:
    """The weight of a layer of opacity ``alpha`` at window depth ``depth``, which ``fragment_weighted`` computes."""
    found = (min(1.0, alpha * 10.0) + 0.01) ** 3 * 1e8 * (1.0 - depth * 0.9) ** 3
    return float(min(max(found, WEIGHT_FLOOR), WEIGHT_CAP))


def sorted_blend(layers: Sequence[Layer], background: Sequence[float]) -> np.ndarray:
    """The layers laid over ``background`` from the farthest to the nearest: the colour a correctly sorted blend gives."""
    colour = np.asarray(background, dtype=np.float64)
    for layer in sorted(layers, key=lambda each: -each.depth):
        colour = np.asarray(layer.colour) * layer.alpha + colour * (1.0 - layer.alpha)
    return colour


def weighted_blended(layers: Sequence[Layer], background: Sequence[float], half: bool = False) -> np.ndarray:
    """The colour the two targets and the composite give, with the layers added in the order they are listed.

    ``half`` rounds each target to a 16-bit float after each layer, as the engine's ``rgba16float`` and ``r16float`` targets are.
    """
    kind = np.float16 if half else np.float64
    accumulated: np.ndarray = np.zeros(3, dtype=kind)
    through = kind(1.0)
    total = kind(0.0)
    for layer in layers:
        w = weight(layer.alpha, layer.depth)
        accumulated = (accumulated.astype(np.float64) + np.asarray(layer.colour, dtype=np.float64) * layer.alpha * w).astype(kind)
        through = kind(float(through) * (1.0 - layer.alpha))
        total = kind(float(total) + layer.alpha * w)
    covered = 1.0 - float(through)
    divisor = min(max(float(total), DIVISOR_RANGE[0]), DIVISOR_RANGE[1])
    return covered * accumulated.astype(np.float64) / divisor + np.asarray(background, dtype=np.float64) * float(through)


def weight_table(alphas: Sequence[float] = (0.005, 0.01, 0.02, 0.03, 0.1, 0.5, 1.0),
                 depths: Sequence[float] = (0.0, 0.5, 0.9, 0.99, 1.0)) -> np.ndarray:
    """The weight for each opacity (rows) at each window depth (columns)."""
    return np.array([[weight(alpha, depth) for depth in depths] for alpha in alphas])


def two_layers(alpha: float = 0.5) -> tuple[list[Layer], tuple[float, float, float]]:
    """A red layer over a blue one, both of opacity ``alpha``, over a black background."""
    return [Layer((1.0, 0.0, 0.0), alpha, 0.30), Layer((0.0, 0.0, 1.0), alpha, 0.60)], (0.0, 0.0, 0.0)


def three_layers(alpha: float = 0.5) -> tuple[list[Layer], tuple[float, float, float]]:
    """Red, green and blue layers of opacity ``alpha`` at three depths, over a mid grey."""
    return [Layer((0.9, 0.1, 0.1), alpha, 0.30), Layer((0.1, 0.8, 0.2), alpha, 0.45), Layer((0.1, 0.2, 0.9), alpha, 0.60)], (0.5, 0.5, 0.5)


def order_spread(layers: Sequence[Layer], background: Sequence[float], half: bool = False) -> float:
    """The greatest difference in any channel between the colours the layers give in each of their orders."""
    results = np.array([weighted_blended(order, background, half) for order in itertools.permutations(layers)])
    return float(np.ptp(results, axis=0).max())


def sorted_error(layers: Sequence[Layer], background: Sequence[float]) -> float:
    """The greatest difference in any channel between the weighted blend and the sorted blend."""
    return float(np.abs(weighted_blended(layers, background) - sorted_blend(layers, background)).max())


def layers_to_overflow(alpha: float = 1.0, depth: float = 0.5) -> int:
    """How many layers of ``alpha`` at ``depth`` it takes for the sum of weights, held in a 16-bit float, to pass the format's largest value."""
    largest = float(np.finfo(np.float16).max)
    return int(largest // (alpha * weight(alpha, depth))) + 1


def main() -> None:
    """Print the numbers the page quotes."""
    print('weight by opacity (rows) and window depth 0, 0.5, 0.9, 0.99, 1:')
    for alpha, row in zip((0.005, 0.01, 0.02, 0.03, 0.1, 0.5, 1.0), weight_table()):
        print('  a=%-5g' % alpha, ' '.join('%7.1f' % each for each in row))
    layers, background = two_layers()
    print('two layers of opacity 0.5, red in front of blue, over black:')
    print('  sorted   %s' % np.round(sorted_blend(layers, background), 3))
    print('  weighted %s' % np.round(weighted_blended(layers, background), 3))
    layers, background = three_layers()
    layers, background = three_layers(0.37)
    print('three layers of opacity 0.37 over grey: sorted %s, weighted %s' % (np.round(sorted_blend(layers, background), 3), np.round(weighted_blended(layers, background), 3)))
    print('  largest channel error %.3f; spread over the 6 orders %.2e (float64), %.2e (float16 targets)' % (
        sorted_error(layers, background), order_spread(layers, background), order_spread(layers, background, half=True)))
    print('layers of opacity 1 to overflow a 16-bit sum of weights: %d' % layers_to_overflow())


if __name__ == '__main__':
    main()
