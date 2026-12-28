"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_volume.py``."""

from typing import NamedTuple


class Tolerance(NamedTuple):
    """What a scene's two pictures may differ by: the largest channel difference, the mean, the share of pixels over 1."""

    largest: int = 2
    mean: float = 0.5
    share: float = 0.001


#: Measured on the CPU rasterisers every scene is within 2 of 255 with a mean under 0.45 (the 8-bit rounding of each blend, on most of
#: the covered pixels), except the bloom of a tone-mapped volume: the bloom composite inverts the tone curve, which is steep for a colour
#: near 1, so a difference of one part in 2^16 in a colour of the march lights the halo up to 4 levels apart on 2% of the picture.
TOLERANCE: dict[str, Tolerance] = {'volume with tone mapping in bloom': Tolerance(4, 0.3, 0.025)}
