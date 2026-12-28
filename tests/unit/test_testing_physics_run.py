"""``inline_physics`` makes a service a test drives frame by frame, and ``run_for`` drives it."""
import pytest

from OpenGLContext.testing.physics import inline_physics, run_for


def test_the_service_steps_in_the_frame_at_100_ticks_a_second_unless_told():
    service = inline_physics()
    try:
        definition = service.definition
        assert (definition.mode, definition.tickHz, definition.maxCatchUp) == ('inline', 100.0, 2.0)
    finally:
        service.close()


def test_a_setting_given_takes_the_place_of_the_default():
    service = inline_physics(tickHz=60.0, gravity=(0.0, 0.0, 0.0))
    try:
        assert (service.definition.tickHz, tuple(service.definition.gravity)) == (60.0, (0.0, 0.0, 0.0))
    finally:
        service.close()


@pytest.mark.parametrize('frame,frames', [(1.0 / 60.0, 30), (0.02, 25), (0.5, 1)])
def test_run_for_passes_the_frames_of_the_time_asked(frame, frames):
    passed, set_up = [], []

    class Service:
        def frame(self, dt):
            passed.append((dt, len(set_up)))

    run_for(Service(), 0.5, frame=frame, setup=lambda: set_up.append(None))
    assert passed == [(frame, number) for number in range(1, frames + 1)]


def test_run_for_frames_are_a_sixtieth_of_a_second_unless_told():
    passed = []

    class Service:
        def frame(self, dt):
            passed.append(dt)

    run_for(Service(), 0.1)
    assert passed == [1.0 / 60.0] * 6
