"""A white floor beside a glowing red wall drawn with gi.method='screen' on GL, WebGPU and Vulkan.

The floor takes the wall's colour once there is a frame to gather from, and the option runs beside the others and under
upscaling.
"""
import numpy as np
import pytest

from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.passes.screenspacegi import NEW_FRAME, SETTLE_FRAMES, BounceSettling, ScreenSpaceGI
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.apis import DEVICE_APIS, DRAWING_APIS, on
from tests.helpers.screen_space_gi_frame import SIZE, floor_pixels, floor_redness, room

pytestmark = pytest.mark.usefixtures('built_at_once')

each_api = pytest.mark.parametrize('api', DRAWING_APIS)
each_device = pytest.mark.parametrize('api', DEVICE_APIS)


def frames(api, count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition, **on(api)) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


@each_api
def test_the_floor_takes_colour_from_the_wall_once_there_is_a_frame_to_gather_from(api):
    plain = frames(api, 1)[0]
    bounced = frames(api, 6, gi={'method': 'screen'})
    where = floor_pixels(plain)
    assert where.sum() > 300
    assert floor_redness(bounced[-1], where) > floor_redness(plain, where) + 0.7


@each_api
def test_the_first_frame_has_nothing_to_gather_from_and_draws_as_without_the_option(api):
    plain = frames(api, 1)[0]
    first = frames(api, 1, gi={'method': 'screen'})[0]
    assert np.abs(plain - first).max() <= 3


@each_api
def test_bounce_with_the_other_options_and_upscaling_draws(api):
    sequence = frames(api, 8, reflections={'method': 'screen'}, gi={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert sequence[-1].shape == (SIZE, SIZE, 3)
    assert np.isfinite(sequence[-1]).all()
    plain = frames(api, 1)[0]
    assert floor_redness(sequence[-1], floor_pixels(plain)) > floor_redness(plain, floor_pixels(plain)) + 0.4


@each_device
def test_the_bounce_and_the_reflections_share_one_frame_before(api):
    with scene_context(room(), size=(SIZE, SIZE), reflections={'method': 'screen'}, gi={'method': 'screen'}, **on(api)) as context:
        for _ in range(3):
            drawn_image(context)
        held = device_pass(context)
        assert held.screen.bounce.history is held.screen.reflections.history is held.screen.frame_history


@each_device
def test_the_option_stopping_gives_the_targets_back_and_the_frame_is_the_plain_one_again(api):
    with scene_context(room(), size=(SIZE, SIZE), gi={'method': 'screen'}, **on(api)) as context:
        for _ in range(3):
            drawn_image(context)
        assert 'screen_space_gi' in device_pass(context).report().stages
        context.contextDefinition.gi.method = 'off'
        again = drawn_image(context).astype(int)
        assert 'screen_space_gi' not in device_pass(context).report().stages
    assert np.abs(again - frames(api, 1)[0]).max() <= 2


@each_device
def test_bounce_alone_asks_for_frames_until_its_filter_has_settled(api):
    with scene_context(room(), size=(SIZE, SIZE), gi={'method': 'screen'}, **on(api)) as context:
        drawn_image(context)
        assert context.framesToConverge() > 0
        for _ in range(40):
            drawn_image(context)
        assert context.framesToConverge() == 0
        context.getViewPlatform().setPosition((0, 3.5, 5.5))
        drawn_image(context)
        assert context.framesToConverge() > 0


class TestFramesStillWanted:
    """A window that draws on demand goes on drawing until the GL pass's filter has averaged its frames."""

    def test_a_still_view_asks_for_frames_and_then_stops(self):
        with scene_context(room(), size=(SIZE, SIZE), api='gl', gi={'method': 'screen'}) as context:
            drawn_image(context)
            assert context.framesToConverge() == SETTLE_FRAMES
            for _ in range(SETTLE_FRAMES):
                drawn_image(context)
            assert context.framesToConverge() == 0

    def test_a_camera_that_moves_starts_the_count_again(self):
        with scene_context(room(), size=(SIZE, SIZE), api='gl', gi={'method': 'screen'}) as context:
            for _ in range(SETTLE_FRAMES + 1):
                drawn_image(context)
            context.platform.setPosition((0.5, 3.5, 5))
            drawn_image(context)
            assert context.framesToConverge() == SETTLE_FRAMES

    @pytest.mark.tolerates_failures
    def test_a_pass_that_fails_asks_for_no_frames(self, monkeypatch):
        with scene_context(room(), size=(SIZE, SIZE), api='gl', gi={'method': 'screen'}) as context:
            drawn_image(context)

            def fail(*args, **named):
                raise RuntimeError('refused')

            monkeypatch.setattr(ScreenSpaceGI, 'apply', fail)
            drawn_image(context)
            assert context.framesToConverge() == 0


class TestBounceSettling:
    def test_the_count_runs_down_while_the_camera_stays(self):
        settling = BounceSettling()
        assert settling.wanted == 0
        camera = np.identity(4)
        for count in range(SETTLE_FRAMES + 3):
            settling.frame(camera)
            assert settling.wanted == max(0, SETTLE_FRAMES - count)

    def test_a_reset_and_a_moved_camera_each_start_it_again(self):
        settling = BounceSettling()
        for _ in range(5):
            settling.frame(np.identity(4))
        moved = np.identity(4)
        moved[3, 0] = 1.0
        settling.frame(moved)
        assert settling.wanted == SETTLE_FRAMES
        settling.reset()
        assert settling.wanted == 0

    def test_the_first_frame_is_under_a_thirty_second_of_the_picture_by_the_end(self):
        assert (1.0 - NEW_FRAME) ** SETTLE_FRAMES <= 1.0 / 32.0 < (1.0 - NEW_FRAME) ** (SETTLE_FRAMES - 1)
