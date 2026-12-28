"""A floor and a wall drawn with occlusion.method='screen' on GL, WebGPU and Vulkan.

The crease between the floor and the wall darkens, the rest of the frame stays as it was drawn, and the option runs
under temporal anti-aliasing, over a half-size scene and where the device pass has to give its targets back.
"""
import numpy as np
import pytest

from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.rendersettings import merged
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import draw_scene, drawn_image, scene_context
from tests.helpers.ambient_occlusion_frame import SIZE, room
from tests.helpers.apis import DEVICE_APIS, DRAWING_APIS, on

pytestmark = pytest.mark.usefixtures('built_at_once')

each_api = pytest.mark.parametrize('api', DRAWING_APIS)
each_device = pytest.mark.parametrize('api', DEVICE_APIS)


def frame(api, **definition):
    return draw_scene(room(), size=(SIZE, SIZE), settle=True, **on(api), **definition).astype(int)


@each_api
def test_the_crease_between_floor_and_wall_is_darker_with_occlusion_and_the_rest_is_not(api):
    plain = frame(api)
    occluded = frame(api, occlusion={'method': 'screen', 'radius': 1.0})
    difference = plain.mean(axis=2) - occluded.mean(axis=2)
    assert difference.max() > 6
    assert difference.min() > -3
    assert (np.abs(difference) <= 2).mean() > 0.7


@each_api
def test_the_darkening_is_a_band_along_the_crease_and_not_scattered_over_the_image(api):
    plain = frame(api)
    occluded = frame(api, occlusion={'method': 'screen', 'radius': 1.0})
    changed = (plain.mean(axis=2) - occluded.mean(axis=2)) > 3
    rows = np.where(changed.any(axis=1))[0]
    assert len(rows) > 0
    assert rows.max() - rows.min() < SIZE // 3


@each_api
def test_occlusion_with_temporal_anti_aliasing_converges_to_the_same_darkening(api):
    still = frame(api, occlusion={'method': 'screen', 'radius': 1.0})
    with scene_context(room(), size=(SIZE, SIZE), occlusion={'method': 'screen', 'radius': 1.0},
                       quality={'temporalAA': 'taa'}, **on(api)) as context:
        sequence = [drawn_image(context).astype(int) for _ in range(12)]
    assert abs(sequence[-1].mean() - still.mean()) < 4.0
    assert np.isfinite(sequence[-1]).all()


def upscaled(api, **definition):
    """The twelfth frame of a half-size scene, and the size of the G-buffer the device pass has, or None."""
    options = merged({'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}, definition)
    with scene_context(room(), size=(SIZE, SIZE), **on(api), **options) as context:
        sequence = [drawn_image(context).astype(int) for _ in range(12)]
        held = None if api == 'gl' else device_pass(context).screen.gbuffer_textures
        return sequence[-1], None if held is None else held.size


@each_api
def test_occlusion_under_temporal_upscaling_draws_at_the_windows_size_and_darkens_the_crease(api):
    plain, none = upscaled(api)
    occluded, gbuffer = upscaled(api, occlusion={'method': 'screen', 'radius': 1.0})
    assert none is None
    assert gbuffer == (None if api == 'gl' else (SIZE // 2, SIZE // 2))
    assert occluded.shape == (SIZE, SIZE, 3)
    assert (plain.mean(axis=2) - occluded.mean(axis=2)).max() > 4


@each_device
def test_the_option_stopping_gives_the_targets_back_and_the_frame_is_the_plain_one_again(api):
    with scene_context(room(), size=(SIZE, SIZE), occlusion={'method': 'screen'}, **on(api)) as context:
        drawn_image(context)
        assert 'ambient_occlusion' in device_pass(context).report().stages
        context.contextDefinition.occlusion.method = 'off'
        again = drawn_image(context).astype(int)
        assert 'ambient_occlusion' not in device_pass(context).report().stages
        assert device_pass(context).screen.gbuffer_textures is None
    assert np.abs(again - frame(api)).max() <= 2


@each_api
def test_a_larger_radius_darkens_more_of_the_floor(api):
    small = frame(api, occlusion={'method': 'screen', 'radius': 0.2})
    large = frame(api, occlusion={'method': 'screen', 'radius': 2.0})
    assert small.mean() > large.mean()


def crease_over_plates(*colours):
    """Plates of ``colours`` at one depth, drawn in that order, with a wall standing on them that occludes beside it."""
    def plate(colour):
        material = PhysicalMaterial(baseColor=colour, roughness=0.9, metallic=0.0)
        return Shape(geometry=Box(size=(6.0, 0.4, 6.0)), appearance=Appearance(material=material))

    grey = PhysicalMaterial(baseColor=(0.5, 0.5, 0.5), roughness=0.9, metallic=0.0)
    wall = Shape(geometry=Box(size=(0.4, 2.0, 6.0)), appearance=Appearance(material=grey))
    return [Viewpoint(position=(1.5, 5.0, 4.0), orientation=(1.0, 0.0, 0.0, -0.85)), NavigationInfo(headlight=False),
            Transform(translation=(0.0, 1.0, 0.0), children=[wall]), *(plate(colour) for colour in colours)]


@each_api
def test_surfaces_at_one_depth_are_corrected_as_the_one_that_shows(api):
    def drawn(*colours):
        return draw_scene(crease_over_plates(*colours), size=(SIZE, SIZE), ibl='analytic',
                          occlusion={'method': 'screen', 'radius': 1.5}, **on(api)).astype(int)

    red, blue = (0.6, 0.05, 0.05), (0.05, 0.05, 0.9)
    assert np.abs(drawn(red, blue) - drawn(red)).max() < 4
