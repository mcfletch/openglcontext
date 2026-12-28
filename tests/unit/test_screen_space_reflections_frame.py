"""A polished metal floor in front of a red wall drawn with reflections.method='screen' on GL, WebGPU and Vulkan, and the
option on a device that cannot trace.
"""
import logging

import numpy as np
import pytest

from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.render.device import TextureFormat
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.apis import DEVICE_APIS, DRAWING_APIS, on
from tests.helpers.screen_space_reflections_frame import SIZE, redness, room, room_without_an_environment, varnished_room

pytestmark = pytest.mark.usefixtures('built_at_once')

each_api = pytest.mark.parametrize('api', DRAWING_APIS)
each_device = pytest.mark.parametrize('api', DEVICE_APIS)


def frames(api, count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition, **on(api)) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


@each_api
def test_the_wall_is_reflected_in_the_floor_once_there_is_a_frame_to_trace_in(api):
    plain = frames(api, 1)[0]
    traced = frames(api, 5, reflections={'method': 'screen'})
    assert redness(traced[-1]) > redness(plain) + 4


@each_api
def test_a_scene_with_no_environment_reflects_the_wall_too(api):
    with scene_context(room_without_an_environment(), size=(SIZE, SIZE), ibl='off', **on(api)) as context:
        plain = drawn_image(context).astype(int)
    with scene_context(room_without_an_environment(), size=(SIZE, SIZE), ibl='off',
                       reflections={'method': 'screen'}, **on(api)) as context:
        traced = [drawn_image(context).astype(int) for _ in range(5)][-1]
    assert redness(traced) > redness(plain) + 4


@each_api
def test_a_smooth_clear_coat_over_a_rough_floor_reflects_the_wall(api):
    with scene_context(varnished_room(), size=(SIZE, SIZE), **on(api)) as context:
        plain = drawn_image(context).astype(int)
    with scene_context(varnished_room(), size=(SIZE, SIZE), reflections={'method': 'screen'}, **on(api)) as context:
        traced = [drawn_image(context).astype(int) for _ in range(5)][-1]
    assert redness(traced) > redness(plain) + 2


@each_api
def test_the_first_frame_has_nothing_to_trace_in_and_draws_as_without_the_option(api):
    plain = frames(api, 1)[0]
    first = frames(api, 1, reflections={'method': 'screen'})[0]
    assert np.abs(plain - first).max() <= 3


@each_api
def test_a_rougher_floor_than_the_limit_is_not_reflected(api):
    plain = frames(api, 1)[0]
    traced = frames(api, 5, reflections={'method': 'screen', 'maxRoughness': 0.01})
    assert abs(redness(traced[-1]) - redness(plain)) < 1.5


@each_api
def test_reflections_with_temporal_anti_aliasing_and_occlusion_draw(api):
    sequence = frames(api, 8, reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'})
    assert redness(sequence[-1]) > redness(frames(api, 1)[0]) + 3
    assert np.isfinite(sequence[-1]).all()


@each_api
def test_reflections_and_occlusion_under_temporal_upscaling_draw_at_the_windows_size(api):
    sequence = frames(api, 8, reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert sequence[-1].shape == (SIZE, SIZE, 3)
    assert redness(sequence[-1]) > redness(frames(api, 1)[0]) + 2
    assert np.isfinite(sequence[-1]).all()


@each_device
def test_the_option_stopping_gives_the_history_back_and_the_frame_is_the_plain_one_again(api):
    with scene_context(room(), size=(SIZE, SIZE), reflections={'method': 'screen'}, **on(api)) as context:
        for _ in range(3):
            drawn_image(context)
        assert 'screen_space_reflections' in webgpu_pass(context).report().stages
        context.contextDefinition.reflections.method = 'off'
        again = drawn_image(context).astype(int)
        assert 'screen_space_reflections' not in webgpu_pass(context).report().stages
    assert np.abs(again - frames(api, 1)[0]).max() <= 2


@pytest.mark.needs_api('webgpu')
def test_a_device_that_cannot_render_to_a_32_bit_float_says_so_once_and_draws_without_reflections(caplog):
    api = 'webgpu'
    with scene_context(room(), size=(SIZE, SIZE), reflections={'method': 'screen'}, occlusion={'method': 'screen'}, **on(api)) as context:
        context.windowsystem.liveDevice()._renderable[TextureFormat.R32_FLOAT] = False
        with caplog.at_level(logging.INFO, logger='OpenGLContext.passes'):
            sequence = [drawn_image(context).astype(int) for _ in range(4)]
        assert webgpu_pass(context).screen.gbuffer_textures is not None
    said = [record for record in caplog.records if 'reflections.method is off: the device cannot render to r32float' in record.getMessage()]
    assert len(said) == 1
    assert abs(redness(sequence[-1]) - redness(frames(api, 1)[0])) < 3
