"""Choosing among many lights with a chance proportional to their strength, and weighting what is chosen by the inverse of the chance.

``shaders/slang/_light_select.slang`` shades the ``SELECT_TOP`` strongest lights of a pixel as they are and stands ``SELECT_PICKS`` lights chosen
among the rest for all of them.  A light ``i`` of weight ``w_i`` is chosen with the chance ``p_i = w_i / R`` of its weight in the sum ``R`` of the
rest, and a chosen light is shaded with the share ``R / (K w_i)`` of the ``K`` picks.  The mean of that estimate is the sum over every light, whatever the weights are.  This module
runs the choice as the shader makes it, a weighted reservoir for each pick, and compares the estimate with the sum.

Run it with ``python docs/guide/examples/lighting_selection.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SELECT_TOP = 8
SELECT_PICKS = 4


@dataclass
class Lights:
    """What each light gives a pixel: its weight, which is what the choice sees, and its contribution, which is what the pixel needs."""

    weight: np.ndarray
    contribution: np.ndarray


def make_lights(count: int = 200, seed: int = 3) -> Lights:
    """``count`` lights whose weights fall off as a power law, as the lights of a street do, and whose contribution is close to their weight.

    The contribution is the weight times a factor between 0.5 and 1.5 that the choice does not see, as the material of a surface
    is not seen by the choice the shader makes from a rough surface's brightness.
    """
    rng = np.random.default_rng(seed)
    weight = 1.0 / (1.0 + np.arange(count)) ** 1.2
    rng.shuffle(weight)
    return Lights(weight, weight * rng.uniform(0.5, 1.5, count))


def top_lights(weight: np.ndarray, count: int = SELECT_TOP) -> np.ndarray:
    """The indices of the ``count`` strongest lights.  The shader keeps them as it walks the lights; the set is the same."""
    return np.argsort(-weight, kind='stable')[:count]


def reservoir_picks(weight: np.ndarray, picks: int, trials: int, rng: np.random.Generator) -> np.ndarray:
    """``(trials, picks)`` indices chosen among ``weight`` with the chance of each light's share of the sum, by streaming the lights once.

    Each pick is a reservoir that keeps light ``i`` in place of the one it holds where a number ``u`` from 0 to 1 satisfies
    ``u * (sum of the weights so far) < w_i``, which is ``offer_to_picks`` of the shader.  A light survives the offers after it with the
    chance the sum so far is of the sum at the end, so it is held at the end with the chance ``w_i / R``.
    """
    held = np.zeros((trials, picks), dtype=np.int64)
    running = 0.0
    for index, w in enumerate(weight):
        running += float(w)
        replace = rng.random((trials, picks)) * running < w
        held[replace] = index
    return held


def estimate(lights: Lights, trials: int = 20000, seed: int = 11, uniform: bool = False, weighted: bool = True) -> np.ndarray:
    """``trials`` estimates of the sum of every light's contribution: the top lights as they are and the picks standing for the rest.

    With ``uniform`` the picks are chosen with equal chance, ``1 / N`` each, in place of by weight.  Without ``weighted`` a pick is added as it
    is, with no division by its chance.
    """
    rng = np.random.default_rng(seed)
    top = top_lights(lights.weight)
    rest = np.setdiff1d(np.arange(len(lights.weight)), top)
    weight = lights.weight[rest]
    if uniform:
        held = rng.integers(0, len(rest), (trials, SELECT_PICKS))
        chance = np.full(len(rest), 1.0 / len(rest))
    else:
        held = reservoir_picks(weight, SELECT_PICKS, trials, rng)
        chance = weight / weight.sum()
    contribution = lights.contribution[rest]
    share = 1.0 / chance[held] if weighted else np.ones(held.shape)
    picked = (contribution[held] * share).sum(axis=1) / SELECT_PICKS
    return np.asarray(lights.contribution[top].sum() + picked)


def main() -> None:
    lights = make_lights()
    exact = float(lights.contribution.sum())
    top = top_lights(lights.weight)
    print('200 lights: the sum of their contributions is %.4f, the 8 strongest carry %.1f%% of it' % (exact, 100.0 * lights.contribution[top].sum() / exact))
    for name, options in (('chosen by weight, divided by the chance', {}), ('chosen with equal chance, divided by the chance', {'uniform': True}),
                          ('chosen by weight, not divided by the chance', {'weighted': False})):
        values = estimate(lights, **options)
        error = float(values.std() / np.sqrt(len(values)))
        print('%-48s mean %.4f (standard error %.4f), spread %.4f' % (name, values.mean(), error, values.std()))


if __name__ == '__main__':
    main()
