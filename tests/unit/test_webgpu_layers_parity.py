"""The layer nodes (terrain, vegetation, particles, the overlay, splats, volumes) drawn on desktop GL and on WebGPU come out the same.

The scenes are in ``webgpu_layer_scenes.py``.  The comparison is the one of ``test_webgpu_parity.py``: the largest channel
difference allowed is 2 of 255, with a mean of 0.1 and 0.1% of the pixels over 1, unless a scene is listed here with the
tolerance its two rasterisers need.
"""
from typing import NamedTuple

import numpy as np
import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from tests.unit import webgpu_layer_scenes as scenes
from tests.unit.test_webgpu_parity import MAX_DIFFERENCE, MAX_MEAN, MAX_SHARE_OVER_ONE, assert_the_wires_match, render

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
TOLERANCE: dict[str, Tolerance] = {name: MINIFIED for name in scenes.SCENES if name.startswith('terrain')}
TOLERANCE['terrain close to the ground'] = Tolerance(3, 0.3, 0.02)
#: Blended particles are summed over a few overlapping quads whose edges the two rasterisers cover alike, so they match to 6.  A line one pixel wide is
#: lit by the diamond-exit rule on GL and by Vulkan's own on WebGPU, so its pixels are compared as coverage (``WIRES``).
PARTICLES = Tolerance(6, 0.2, 0.05)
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


@pytest.fixture(autouse=True)
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api, software=True)
        if reason:
            pytest.skip(reason)


@pytest.mark.parametrize('name', sorted(scenes.SCENES))
def test_the_picture_matches_desktop_gl(name):
    definition = scenes.DEFINITIONS.get(name, {})
    size = scenes.SIZES.get(name, scenes.SIZE)
    made = scenes.CONTEXTS.get(name)
    where = {'size': size, 'base': made() if made is not None else None}
    desktop, desktop_errors = render('gl', scenes.SCENES[name](), **where, software=True, **definition)
    webgpu, webgpu_errors = render('webgpu', scenes.SCENES[name](), **where, software=True, **definition)
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors,)
    assert desktop.any(), 'the desktop picture is empty'
    assert webgpu.any(), 'the WebGPU picture is empty: the scene draws nothing on WebGPU'
    if name in WIRES:
        return assert_the_wires_match(name, desktop, webgpu)
    tolerance = TOLERANCE.get(name, Tolerance())
    difference = np.abs(desktop - webgpu).max(axis=2)
    over = int((difference > tolerance.largest).sum())
    assert over <= tolerance.edges, '%s: %d pixels differ by more than %d, the largest by %d' % (name, over, tolerance.largest, difference.max())
    assert float(difference.mean()) <= tolerance.mean, '%s: the mean difference is %.3f' % (name, difference.mean())
    assert float((difference > 1).mean()) <= tolerance.share, '%s: %.3f%% of the pixels differ by more than 1' % (name, 100 * (difference > 1).mean())


@pytest.mark.parametrize('name', ('lines', 'points'))
@pytest.mark.parametrize('api', ('gl', 'webgpu'))
def test_a_fog_coordinate_does_not_change_lines_or_points(api, name):
    """Lines and points are fogged by distance on both APIs (docs/x3d.rst): the depths of a FogCoordinate on them change nothing."""
    from tests.unit.test_webgpu_parity import render

    plain = scenes.local_state_document(scenes.SCENE_FOG + (scenes.LINES if name == 'lines' else scenes.POINTS))
    with_depths = scenes.SCENES['%s with a fog coordinate' % name]()
    without, _errors = render(api, plain, size=scenes.SIZE, ibl='off')
    fogged, _errors = render(api, with_depths, size=scenes.SIZE, ibl='off')
    assert without.any() and (without == fogged).all()


@pytest.mark.parametrize('name', ('views ruled by a grid', 'views ruled by a pinned grid', 'views ruled by a grid in fog'))
def test_a_grid_rules_the_views_that_ask_for_one(name):
    """The grid is drawn on WebGPU: the picture is not the one of the same views with no grid, in the pixels of the lines."""
    from tests.unit.test_webgpu_parity import render

    made = scenes.CONTEXTS[name]
    ruled, errors = render('webgpu', scenes.SCENES[name](), size=scenes.VIEWS_SIZE, base=made())
    assert not errors
    bare = scenes.a_scene_of_views()
    unruled, errors = render('webgpu', bare, size=scenes.VIEWS_SIZE, base=scenes.views_context(chrome=name == 'views ruled by a pinned grid'))
    assert not errors
    assert int((np.abs(ruled - unruled).max(axis=2) > 8).sum()) > 400


def test_a_grid_in_a_window_of_one_view_draws_nothing():
    from OpenGLContext.multiview.grid import Grid
    from tests.unit.test_webgpu_parity import render

    with_grid, errors = render('webgpu', scenes.a_scene_of_views(Grid()), size=scenes.VIEWS_SIZE)
    assert not errors
    without, _errors = render('webgpu', scenes.a_scene_of_views(), size=scenes.VIEWS_SIZE)
    assert with_grid.any() and (with_grid == without).all()
