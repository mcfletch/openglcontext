"""The tone curves of ``passes/tonemapping.py`` as numbers. Each curve is applied to black, to a ramp of light and to a range of highlights.

A tone curve takes linear radiance, which a lit surface can make brighter than 1, to the range 0 to 1 that a display shows.  The
engine's curves are ``none`` (the colour as it is, clipped by the display), ``aces_narkowicz``, ``aces_hill``, ``aces_hill_exposure_boost``
and ``khr_pbr_neutral``.  :func:`curve_table` evaluates each on a grey ramp, and the checks answer three questions:

* does the curve map 0 to 0 (:func:`maps_black_to_black`);
* does a brighter grey never show darker (:func:`is_monotonic`);
* how many of the 8-bit levels of a display do the highlights from 1 to 16 get (:func:`highlight_levels`), which measures how much
  detail a curve keeps above white.

``shown`` is the colour after the curve and the display's clip; ``code`` is that colour as an 8-bit sRGB value, which is what the composite writes for a frame encoded to sRGB.

Run it with ``python docs/guide/examples/post_tone_curves.py``.
"""
from __future__ import annotations

import numpy as np

from OpenGLContext.passes import tonemapping

__all__ = ['HIGHLIGHTS', 'MIDDLE_GREY', 'code', 'curve_table', 'grey', 'highlight_levels', 'is_monotonic', 'main', 'maps_black_to_black', 'shown', 'srgb_encode']

#: The linear reflectance of a middle grey card.
MIDDLE_GREY = 0.18
#: The highlight range the table reports, in linear radiance: four stops above white.
HIGHLIGHTS = (1.0, 16.0)


def grey(values: np.ndarray) -> np.ndarray:
    """``values`` as grey colours, one ``(r, g, b)`` row each."""
    return np.repeat(np.asarray(values, dtype=np.float64)[:, None], 3, axis=1)


def shown(values: np.ndarray, operator: str, exposure: float = 1.0) -> np.ndarray:
    """The grey level (``len(values)`` numbers in 0 to 1) a display shows for linear greys ``values`` through ``operator``."""
    return np.asarray(np.clip(tonemapping.tone_map(grey(values), operator, exposure), 0.0, 1.0)[:, 0])


def srgb_encode(linear: np.ndarray) -> np.ndarray:
    """The sRGB encoding of linear values in 0 to 1: ``12.92 x`` below 0.0031308 and ``1.055 x^(1/2.4) - 0.055`` above."""
    clipped = np.clip(linear, 0.0, 1.0)
    return np.asarray(np.where(clipped <= 0.0031308, clipped * 12.92, 1.055 * clipped ** (1.0 / 2.4) - 0.055))


def srgb_decode(encoded: np.ndarray) -> np.ndarray:
    """The linear value of sRGB values in 0 to 1, the inverse of :func:`srgb_encode`."""
    clipped = np.clip(encoded, 0.0, 1.0)
    return np.asarray(np.where(clipped <= 0.04045, clipped / 12.92, ((clipped + 0.055) / 1.055) ** 2.4))


def blend_of_black_and_white() -> tuple[float, float]:
    """The 8-bit code of the mean of black and white taken in linear light, and the linear value of the mean taken on the codes.

    A blur or a glow that averages encoded values gets the second; one that averages in light gets the first.
    """
    in_light = float(code(np.array([0.5]))[0])
    on_codes = float(srgb_decode(np.array([0.5]))[0])
    return in_light, on_codes


def code(linear: np.ndarray) -> np.ndarray:
    """The 8-bit value of linear values in 0 to 1 after the sRGB encoding."""
    return np.asarray(np.rint(srgb_encode(linear) * 255.0), dtype=np.int64)


def maps_black_to_black(operator: str) -> bool:
    """Whether ``operator`` shows black, a colour of 0, as black."""
    return bool(shown(np.zeros(1), operator)[0] == 0.0)


def is_monotonic(operator: str, samples: int = 2048) -> bool:
    """Whether a grey never shows darker than a dimmer grey, over ``samples`` greys evenly spaced in log radiance from 0.001 to 64."""
    ramp = np.geomspace(0.001, 64.0, samples)
    return bool((np.diff(shown(ramp, operator)) >= -1e-12).all())


def highlight_levels(operator: str, low: float = HIGHLIGHTS[0], high: float = HIGHLIGHTS[1], steps: int = 65) -> int:
    """How many distinct 8-bit sRGB codes the greys from ``low`` to ``high`` (``steps`` of them, evenly spaced in log radiance) show as.

    A curve that clips has one level for every grey above white; a curve that compresses has a level for each of many.
    """
    ramp = np.geomspace(low, high, steps)
    return int(len(np.unique(code(shown(ramp, operator)))))


def curve_table(operators: tuple[str, ...] = tonemapping.OPERATORS) -> dict[str, dict[str, float]]:
    """For each operator: the shown level of middle grey, of 1, of 4 and of 16 (linear radiance), and the levels of the highlight range."""
    table: dict[str, dict[str, float]] = {}
    for operator in operators:
        grey_levels = shown(np.array([MIDDLE_GREY, 1.0, 4.0, 16.0]), operator)
        table[operator] = {
            'grey': float(grey_levels[0]), 'one': float(grey_levels[1]), 'four': float(grey_levels[2]), 'sixteen': float(grey_levels[3]),
            'levels': float(highlight_levels(operator)),
        }
    return table


def main() -> None:
    """Print the table, and whether each curve maps black to black and is monotonic."""
    print('%-26s %7s %7s %7s %7s %8s  %s' % ('operator', '0.18', '1', '4', '16', 'levels', 'black, monotonic'))
    for operator, row in curve_table().items():
        print('%-26s %7.4f %7.4f %7.4f %7.4f %8d  %s, %s' % (
            operator, row['grey'], row['one'], row['four'], row['sixteen'], row['levels'], maps_black_to_black(operator), is_monotonic(operator)))


if __name__ == '__main__':
    main()
