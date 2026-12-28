"""``inline_physics`` makes a service a test drives frame by frame, and ``run_for`` drives it."""
import pytest

from OpenGLContext.physics.settings import PhysicsDefinition
from OpenGLContext.testing import physics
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


class Service:
    """A service of ``mode`` that records the length of each frame it is passed."""

    def __init__(self, mode='inline'):
        self.definition = PhysicsDefinition(mode=mode)
        self.passed = []

    def frame(self, dt):
        self.passed.append(dt)


@pytest.fixture
def slept(monkeypatch):
    """The seconds asked of ``time.sleep``, which returns at once."""
    asked = []
    monkeypatch.setattr(physics.time, 'sleep', asked.append)
    return asked


@pytest.mark.parametrize('frame,frames', [(1.0 / 60.0, 30), (0.02, 25), (0.5, 1)])
def test_run_for_passes_the_frames_of_the_time_asked(frame, frames, slept):
    service, set_up = Service(), []
    run_for(service, 0.5, frame=frame, setup=lambda: set_up.append(len(service.passed)))
    assert service.passed == [frame] * frames
    assert set_up == list(range(frames)), 'setup runs before each frame'
    assert not slept


def test_run_for_frames_are_a_sixtieth_of_a_second_unless_told():
    service = Service()
    run_for(service, 0.1)
    assert service.passed == [1.0 / 60.0] * 6


def test_a_world_on_a_thread_of_its_own_is_given_the_time_of_each_frame(slept):
    service = Service('thread')
    run_for(service, 0.1, frame=0.02)
    assert service.passed == slept == [0.02] * 5
