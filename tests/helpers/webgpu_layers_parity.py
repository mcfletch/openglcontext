"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_layers_parity.py``."""

from typing import NamedTuple

from tests.helpers import webgpu_layer_scenes as scenes
from tests.helpers.webgpu_parity import MAX_DIFFERENCE, MAX_MEAN, MAX_SHARE_OVER_ONE


#: Scenes whose pictures differ more than the default allows, as (largest difference, mean, share of pixels over 1).
class Tolerance(NamedTuple):
    """What a scene's two pictures may differ by: the largest channel difference, the mean, the share of pixels over 1,
    and how many pixels may differ by more than the largest (the texels of an alpha cutout's edge)."""

    largest: int = MAX_DIFFERENCE
    mean: float = MAX_MEAN
    share: float = MAX_SHARE_OVER_ONE
    edges: int = 0


#: A detail texture of a terrain is minified to a few texels a pixel, and the two rasterisers choose the mip level of a pixel from
#: slightly different derivatives, so the noise in the picture differs by a few levels over most of the picture.  A close view of
#: the same ground, where each texel is several pixels, matches to the default.
MINIFIED = Tolerance(10, 2.5, 0.75)
#: Vegetation is alpha cutouts, so a pixel on the edge of a leaf is in on one picture and out on the other where the two filter the
#: alpha a little differently.  Elsewhere the pictures are within 4 of 255.
CUTOUTS = Tolerance(4, 1.2, 0.25, 100)
#: Blended particles are summed over a few overlapping quads whose edges the two rasterisers cover alike, so they match to 6.  A line one pixel wide is
#: lit by the diamond-exit rule on GL and by Vulkan's own on WebGPU, so its pixels are compared as coverage (``WIRES``).
PARTICLES = Tolerance(6, 0.2, 0.05)
TOLERANCE: dict[str, Tolerance] = {name: MINIFIED for name in scenes.SCENES if name.startswith('terrain')}
TOLERANCE['terrain close to the ground'] = Tolerance(3, 0.3, 0.02)

TOLERANCE.update({name: PARTICLES for name in scenes.PARTICLES})
WIRES = {'streaks', 'streaks cut by a plane', 'x3d lines', 'lines in a local fog', 'lines cut by a plane', 'lines beside a group with a state', 'lines with a fog coordinate'}


#: Translucent panels over a world, a glow and text, the blends of which the two rasterisers round to different 8-bit values.
TOLERANCE.update({name: Tolerance(2, 0.5, 0.001) for name in scenes.OVERLAY})


#: Splats are blended premultiplied over each other, so the 8-bit rounding of each blend adds up.
TOLERANCE.update({name: Tolerance(5, 1.3, 0.25) for name in scenes.SPLATS})
TOLERANCE.update({name: CUTOUTS for name in scenes.VEGETATION})


#: A grid line that lies on the lower edge of a view is on the last row of the view for Vulkan and not for GL's diamond-exit rule, so one row of the picture
#: (42 pixels) differs; the lines in the rest of the views, which are axis aligned in the orthographic views, are the same pixels.
TOLERANCE.update({name: Tolerance(2, 0.2, 0.001, 64) for name in scenes.VIEWS if 'grid' in name})


#: A tree's foliage is many small cutouts, so there are more edge pixels.
TOLERANCE.update({name: Tolerance(4, 1.5, 0.25, 250) for name in scenes.VEGETATION if name.startswith('tree')})
