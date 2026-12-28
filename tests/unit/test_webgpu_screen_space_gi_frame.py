"""A WebGPU context drawing a white floor beside a glowing red wall with gi.method='screen': the cases of ``test_screen_space_gi_frame.py`` (GL).

The floor takes the wall's colour once there is a frame to gather from, and the option runs beside the others and under upscaling.
"""
import numpy as np
import pytest

from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_screen_space_gi_frame import SIZE, floor_pixels, floor_redness, room


@pytest.fixture(autouse=True)
def webgpu_is_available(built_at_once):
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def frames(count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', **definition) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


def test_the_floor_takes_colour_from_the_wall_once_there_is_a_frame_to_gather_from():
    plain = frames(1)[0]
    bounced = frames(6, gi={'method': 'screen'})
    where = floor_pixels(plain)
    assert where.sum() > 300
    assert floor_redness(bounced[-1], where) > floor_redness(plain, where) + 0.7


def test_the_first_frame_has_nothing_to_gather_from_and_draws_as_without_the_option():
    plain = frames(1)[0]
    first = frames(1, gi={'method': 'screen'})[0]
    assert np.abs(plain - first).max() <= 3


def test_bounce_with_the_other_options_and_upscaling_draws():
    sequence = frames(8, reflections={'method': 'screen'}, gi={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert sequence[-1].shape == (SIZE, SIZE, 3)
    assert np.isfinite(sequence[-1]).all()
    plain = frames(1)[0]
    assert floor_redness(sequence[-1], floor_pixels(plain)) > floor_redness(plain, floor_pixels(plain)) + 0.4


def test_the_bounce_and_the_reflections_share_one_frame_before():
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', reflections={'method': 'screen'}, gi={'method': 'screen'}) as context:
        for _ in range(3):
            drawn_image(context)
        held = webgpu_pass(context)
        assert held.screen.bounce.history is held.screen.reflections.history is held.screen.frame_history


def test_the_option_stopping_gives_the_targets_back_and_the_frame_is_the_plain_one_again():
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', gi={'method': 'screen'}) as context:
        for _ in range(3):
            drawn_image(context)
        assert 'screen_space_gi' in webgpu_pass(context).report().stages
        context.contextDefinition.gi.method = 'off'
        again = drawn_image(context).astype(int)
        assert 'screen_space_gi' not in webgpu_pass(context).report().stages
    assert np.abs(again - frames(1)[0]).max() <= 2


def test_bounce_alone_asks_for_frames_until_its_filter_has_settled():
    with scene_context(room(), size=(SIZE, SIZE), api='webgpu', gi={'method': 'screen'}) as context:
        drawn_image(context)
        assert context.framesToConverge() > 0
        for _ in range(40):
            drawn_image(context)
        assert context.framesToConverge() == 0
        context.getViewPlatform().setPosition((0, 3.5, 5.5))
        drawn_image(context)
        assert context.framesToConverge() > 0
