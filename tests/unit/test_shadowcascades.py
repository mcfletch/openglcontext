"""The number of cascades the frame rate gives a directional light: one, a second after sustained headroom, one fewer at once when it sags."""

from OpenGLContext.passes import shadowcascades
from OpenGLContext.passes.shadowcascades import CascadeCount
from OpenGLContext.passes.shadowpool import _CascadeControllerMixin


def test_a_frame_of_unknown_rate_has_one_cascade():
    count = CascadeCount()
    assert [count.next(0.0, 2) for _ in range(100)] == [1] * 100


def test_a_second_cascade_is_added_after_the_headroom_has_held_for_the_frames_it_asks():
    count = CascadeCount()
    held = [count.next(shadowcascades.FPS_UP + 10.0, 2) for _ in range(shadowcascades.UP_FRAMES)]
    assert held[:-1] == [1] * (shadowcascades.UP_FRAMES - 1)
    assert held[-1] == 2


def test_no_more_cascades_than_the_ceiling():
    count = CascadeCount()
    assert max(count.next(500.0, 2) for _ in range(500)) == 2
    assert count.next(500.0, 1) == 1


def test_a_frame_rate_that_falls_to_the_floor_sheds_a_cascade_and_is_not_asked_to_climb_for_a_while():
    count = CascadeCount()
    for _ in range(shadowcascades.UP_FRAMES):
        count.next(500.0, 2)
    assert count.count == 2
    assert count.next(shadowcascades.FPS_DOWN - 1.0, 2) == 1
    assert [count.next(500.0, 2) for _ in range(shadowcascades.UP_FRAMES + 10)] == [1] * (shadowcascades.UP_FRAMES + 10)
    later = [count.next(500.0, 2) for _ in range(shadowcascades.COOLDOWN + shadowcascades.UP_FRAMES)]
    assert later[-1] == 2


def test_a_frame_rate_between_the_two_holds_the_count_and_restarts_the_climb():
    count = CascadeCount()
    for _ in range(shadowcascades.UP_FRAMES - 1):
        count.next(500.0, 2)
    count.next((shadowcascades.FPS_UP + shadowcascades.FPS_DOWN) / 2.0, 2)
    assert count.next(500.0, 2) == 1, 'the streak began again'


def test_the_gl_controller_reads_the_same_thresholds():
    assert (_CascadeControllerMixin._CASCADE_FPS_UP, _CascadeControllerMixin._CASCADE_FPS_DOWN,
            _CascadeControllerMixin._CASCADE_UP_FRAMES, _CascadeControllerMixin._CASCADE_COOLDOWN) == (
        shadowcascades.FPS_UP, shadowcascades.FPS_DOWN, shadowcascades.UP_FRAMES, shadowcascades.COOLDOWN)
