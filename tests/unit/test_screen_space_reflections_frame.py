"""A context drawing a polished metal floor in front of a red wall with reflections.method='screen' (GL)."""
import numpy as np

from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.screen_space_reflections_frame import SIZE, redness, room, room_without_an_environment, varnished_room


def frames(count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


def test_the_wall_is_reflected_in_the_floor_once_there_is_a_frame_to_trace_in():
    plain = frames(1)[0]
    traced = frames(5, reflections={'method': 'screen'})
    assert redness(traced[-1]) > redness(plain) + 4


def test_a_scene_with_no_environment_reflects_the_wall_too():
    with scene_context(room_without_an_environment(), size=(SIZE, SIZE), ibl='off') as context:
        plain = drawn_image(context).astype(int)
    with scene_context(room_without_an_environment(), size=(SIZE, SIZE), ibl='off', reflections={'method': 'screen'}) as context:
        traced = [drawn_image(context).astype(int) for _ in range(5)][-1]
    assert redness(traced) > redness(plain) + 4


def test_a_smooth_clear_coat_over_a_rough_floor_reflects_the_wall():
    with scene_context(varnished_room(), size=(SIZE, SIZE)) as context:
        plain = drawn_image(context).astype(int)
    with scene_context(varnished_room(), size=(SIZE, SIZE), reflections={'method': 'screen'}) as context:
        traced = [drawn_image(context).astype(int) for _ in range(5)][-1]
    assert redness(traced) > redness(plain) + 2


def test_the_first_frame_has_nothing_to_trace_in_and_draws_as_without_the_option():
    plain = frames(1)[0]
    first = frames(1, reflections={'method': 'screen'})[0]
    assert np.abs(plain - first).max() <= 3


def test_a_rougher_floor_than_the_limit_is_not_reflected():
    plain = frames(1)[0]
    traced = frames(5, reflections={'method': 'screen', 'maxRoughness': 0.01})
    assert abs(redness(traced[-1]) - redness(plain)) < 1.5


def test_reflections_with_temporal_anti_aliasing_and_occlusion_draw():
    sequence = frames(8, reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'})
    assert redness(sequence[-1]) > redness(frames(1)[0]) + 3
    assert np.isfinite(sequence[-1]).all()


def test_reflections_and_occlusion_under_temporal_upscaling_draw_at_the_windows_size():
    sequence = frames(8, reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert sequence[-1].shape == (SIZE, SIZE, 3)
    assert redness(sequence[-1]) > redness(frames(1)[0]) + 2
    assert np.isfinite(sequence[-1]).all()
