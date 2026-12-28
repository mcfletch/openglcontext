"""The frames the traced bounce light still wants after the ray scene changes (``BounceSettling``), counted without a device."""
from OpenGLContext.passes.device.raybounce import BOUNCE_FRAMES, BounceSettling


def test_a_new_count_wants_every_frame():
    assert BounceSettling().wanted == BOUNCE_FRAMES


def test_each_frame_against_the_same_scene_takes_one_off():
    settling = BounceSettling(10)
    for _ in range(4):
        settling.frame(7)
    assert settling.wanted == 10 - 3


def test_the_count_ends_at_zero_and_stays_there():
    settling = BounceSettling(5)
    for _ in range(20):
        settling.frame(1)
    assert settling.wanted == 0


def test_another_version_of_the_scene_starts_the_count_again():
    settling = BounceSettling(10)
    for _ in range(6):
        settling.frame(1)
    settling.frame(2)
    assert settling.wanted == 10
    settling.frame(2)
    assert settling.wanted == 9


def test_a_frame_whose_cache_has_no_frame_before_it_starts_the_count_again():
    settling = BounceSettling(10)
    for _ in range(6):
        settling.frame(1)
    settling.frame(1, readable=False)
    assert settling.wanted == 10


def test_a_frame_left_as_it_was_forgets_the_count():
    settling = BounceSettling(10)
    for _ in range(6):
        settling.frame(1)
    settling.reset()
    assert settling.wanted == 10
    settling.frame(1)
    assert settling.wanted == 10
