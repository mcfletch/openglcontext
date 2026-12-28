"""The irradiance cache's blend of one texel over frames, with the bounces it carries.

Each frame a probe face receives the light of its rays and blends it into what the texel held with the weight
:func:`~OpenGLContext.passes.device.raybounce.cache_blend` gives (``RayBounce.trace`` computes it, ``cache_at`` of ``rt_gi.slang`` applies it).
The first frames of a cache are an even average, and later frames weigh ``CACHE_BLEND``; a cache whose window and light stay as they are
goes on averaging evenly past ``SETTLE_AFTER`` frames, down to ``SETTLED_BLEND``. The functions here run that rule on a texel fed a fixed light through a one-ray estimate, and on a texel
that also reads its own light back as the next bounce.

Run it with ``python docs/guide/examples/gi_cache_blend.py``.
"""
from __future__ import annotations

from typing import Callable, Optional

import numpy as np
from numpy.typing import NDArray

from OpenGLContext.passes.device.raybounce import CACHE_BLEND, cache_blend

__all__ = ['blend_weight', 'accumulate', 'noisy_samples', 'bounce_series', 'equivalent_samples', 'frames_to_reach', 'steady_ratio', 'main']

Array = NDArray[np.float64]


def blend_weight(age: int, still: int = 0) -> float:
    """The weight of a new sample of a probe whose cache has been written for ``age`` frames, the last ``still`` of them with its window and light."""
    return cache_blend(age, still)


def accumulate(samples: Array, weight: Callable[[int], float] = blend_weight, initial: Optional[float] = None) -> Array:
    """What a texel holds after each frame of ``samples``: ``lerp(old, sample, weight(age))``.

    A texel that held nothing (``initial`` None) takes its first sample as it is, as a cell the window has just taken in does.
    """
    held = np.empty(len(samples))
    value = initial
    for age, sample in enumerate(samples):
        value = float(sample) if value is None else (1.0 - weight(age)) * value + weight(age) * float(sample)
        held[age] = value
    return held


def noisy_samples(frames: int, light: float = 0.19, seed: int = 3) -> Array:
    """One ray a frame from a fixed light: the ray finds a surface of radiance 1 with probability ``light`` and leaves otherwise."""
    return (np.random.default_rng(seed).random(frames) < light).astype(np.float64)


def equivalent_samples(weight: float) -> float:
    """The number of independent samples a blend of constant ``weight`` is worth: its variance is ``weight / (2 - weight)`` of one sample's."""
    return (2.0 - weight) / weight


def frames_to_reach(weight: float, share: float = 0.9) -> int:
    """The frames a blend of constant ``weight`` takes to cover ``share`` of a step in the light it is fed."""
    return int(np.ceil(np.log(1.0 - share) / np.log(1.0 - weight)))


def bounce_series(albedo: float, source: float = 1.0, frames: int = 400, weight: Callable[[int], float] = blend_weight) -> Array:
    """A texel that is lit by ``source`` and by ``albedo`` times its own light a frame ago, blended with the same weight.

    It settles to ``source / (1 - albedo)``, the sum of the bounces, at the rate ``1 - weight * (1 - albedo)`` a frame.
    """
    held = np.empty(frames)
    value = 0.0
    for age in range(frames):
        sample = source + albedo * value
        value = sample if age == 0 else (1.0 - weight(age)) * value + weight(age) * sample
        held[age] = value
    return held


def steady_ratio(frames: int = 20000, light: float = 0.19, seed: int = 3) -> float:
    """The standard deviation of the texel's value once it is steady, over the standard deviation of one ray's sample."""
    samples = noisy_samples(frames, light, seed)
    held = accumulate(samples)
    return float(held[200:].std() / samples.std())


def main() -> None:
    """Print the blend's weights, its start against a constant weight, its noise, and the bounces gathering."""
    print('weights for ages 0..12:', ' '.join('%.3f' % blend_weight(age) for age in range(13)))
    print('a blend of %.2f is worth %.1f samples and takes %d frames to cover 90%% of a step' % (
        CACHE_BLEND, equivalent_samples(CACHE_BLEND), frames_to_reach(CACHE_BLEND)))
    fixed = np.full(30, 0.19)
    even_start = accumulate(fixed)
    from_zero = accumulate(fixed, lambda age: CACHE_BLEND, initial=0.0)
    print('a fixed light of 0.19 after 1, 5 and 20 frames: even start %s, constant weight from zero %s' % (
        ' '.join('%.3f' % even_start[each - 1] for each in (1, 5, 20)), ' '.join('%.3f' % from_zero[each - 1] for each in (1, 5, 20))))
    print('steady noise of the texel over the noise of one ray: %.3f (sqrt(w / (2 - w)) = %.3f)' % (
        steady_ratio(), np.sqrt(CACHE_BLEND / (2.0 - CACHE_BLEND))))
    for albedo in (0.5, 0.6):
        series = bounce_series(albedo)
        limit = 1.0 / (1.0 - albedo)
        print('albedo %.1f: share of the settled light after 50, 150 and 400 frames: %s' % (
            albedo, ' '.join('%.3f' % (series[each - 1] / limit) for each in (50, 150, 400))))


if __name__ == '__main__':
    main()
