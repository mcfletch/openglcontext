"""A WebGPU context drawing a floor and a wall with occlusion.method='screen': the cases of ``test_ambient_occlusion_frame.py`` (GL).

The crease between the floor and the wall darkens, the rest of the frame stays as it was drawn, and the option runs under temporal
anti-aliasing, over a half-size scene and where the pass has to give its targets back.
"""
import numpy as np
import pytest

from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image
from tests.unit.test_ambient_occlusion_frame import SIZE, room
from OpenGLContext.rendersettings import merged


@pytest.fixture(autouse=True)
def webgpu_is_available(built_at_once):
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def frame(**definition):
    # The pass makes a few statics a frame, so the first frame of a context holds the shapes made so far
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **definition) as context:
        return settled_image(context).astype(int)


def test_the_crease_between_floor_and_wall_is_darker_with_occlusion_and_the_rest_is_not():
    plain = frame()
    occluded = frame(occlusion={'method': 'screen', 'radius': 1.0})
    difference = plain.mean(axis=2) - occluded.mean(axis=2)
    assert difference.max() > 6
    assert difference.min() > -3
    assert (np.abs(difference) <= 2).mean() > 0.7


def test_the_darkening_is_a_band_along_the_crease_and_not_scattered_over_the_image():
    plain = frame()
    occluded = frame(occlusion={'method': 'screen', 'radius': 1.0})
    changed = (plain.mean(axis=2) - occluded.mean(axis=2)) > 3
    rows = np.where(changed.any(axis=1))[0]
    assert len(rows) > 0
    assert rows.max() - rows.min() < SIZE // 3


def test_occlusion_with_temporal_anti_aliasing_converges_to_the_same_darkening():
    still = frame(occlusion={'method': 'screen', 'radius': 1.0})
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen', 'radius': 1.0}, quality={'temporalAA': 'taa'}) as context:
        sequence = [drawn_image(context).astype(int) for _ in range(12)]
    assert abs(sequence[-1].mean() - still.mean()) < 4.0
    assert np.isfinite(sequence[-1]).all()


def upscaled(**definition):
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **merged({'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}, definition)) as context:
        sequence = [drawn_image(context).astype(int) for _ in range(12)]
        return sequence[-1], webgpu_pass(context).screen.gbuffer_textures


def test_occlusion_under_temporal_upscaling_draws_at_the_windows_size_and_darkens_the_crease():
    plain, none = upscaled()
    occluded, gbuffer = upscaled(occlusion={'method': 'screen', 'radius': 1.0})
    assert none is None
    assert gbuffer.size == (SIZE // 2, SIZE // 2)
    assert occluded.shape == (SIZE, SIZE, 3)
    assert (plain.mean(axis=2) - occluded.mean(axis=2)).max() > 4


def test_the_option_stopping_gives_the_targets_back_and_the_frame_is_the_plain_one_again():
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        assert 'ambient_occlusion' in webgpu_pass(context).report().stages
        context.contextDefinition.occlusion.method = 'off'
        again = drawn_image(context).astype(int)
        assert 'ambient_occlusion' not in webgpu_pass(context).report().stages
        assert webgpu_pass(context).screen.gbuffer_textures is None
    assert np.abs(again - frame()).max() <= 2


def test_a_larger_radius_darkens_more_of_the_floor():
    small = frame(occlusion={'method': 'screen', 'radius': 0.2})
    large = frame(occlusion={'method': 'screen', 'radius': 2.0})
    assert small.mean() > large.mean()


def crease_over_plates(*colours):
    """Plates of ``colours`` at one depth, drawn in that order, with a wall standing on them that occludes beside it."""
    def plate(colour):
        material = PhysicalMaterial(baseColor=colour, roughness=0.9, metallic=0.0)
        return Shape(geometry=Box(size=(6.0, 0.4, 6.0)), appearance=Appearance(material=material))

    wall = Shape(geometry=Box(size=(0.4, 2.0, 6.0)),
                 appearance=Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.5, 0.5), roughness=0.9, metallic=0.0)))
    return [Viewpoint(position=(1.5, 5.0, 4.0), orientation=(1.0, 0.0, 0.0, -0.85)), NavigationInfo(headlight=False),
            Transform(translation=(0.0, 1.0, 0.0), children=[wall]), *(plate(colour) for colour in colours)]


def test_surfaces_at_one_depth_are_corrected_as_the_one_that_shows():
    def drawn(*colours):
        with scene_context(crease_over_plates(*colours), size=(SIZE, SIZE), api='webgpu', ibl='analytic',
                           occlusion={'method': 'screen', 'radius': 1.5}) as context:
            return drawn_image(context).astype(int)

    red, blue = (0.6, 0.05, 0.05), (0.05, 0.05, 0.9)
    assert np.abs(drawn(red, blue) - drawn(red)).max() < 4
