"""A window that draws only when something changes keeps drawing while its history converges (GL).

The loop asks the context for a frame by its redraw request. A frame resolved over time sets the
request until the history is as long as it will be with the camera where it is, then stops setting it.
The clock is fixed, so nothing but the resolve asks for a frame.
"""
import pytest

from OpenGLContext.events import systemtime
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.testing.scenes import scene_context

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""


@pytest.fixture
def fixed_clock():
    previous = systemtime.setTimeSource(lambda: 1000.0)
    yield
    systemtime.setTimeSource(previous)


def frames_until_it_stops_asking(context, limit=200):
    """Frames the loop draws for the requests a frame leaves, one drawPoll at a time."""
    drawn = 0
    while context.redrawRequest.is_set() and drawn < limit:
        context.drawPoll(0)
        drawn += 1
    return drawn


def settled_context(**definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    return scene_context(scene, size=(64, 64), **definition)


@pytest.mark.parametrize('definition, extra', [
    ({'quality': {'temporalAA': 'taa'}}, 15),
    ({'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}, 31),
], ids=['taa', 'taau'])
def test_a_camera_that_stops_asks_for_the_frames_the_history_needs_and_then_for_none(fixed_clock, definition, extra):
    with settled_context(**definition) as context:
        context.OnDraw(force=1)
        assert context.redrawRequest.is_set()
        assert context.framesToConverge() == extra
        assert frames_until_it_stops_asking(context) == extra
        assert context.framesToConverge() == 0
        assert not context.redrawRequest.is_set()


def test_a_context_with_the_option_off_asks_for_nothing(fixed_clock):
    with settled_context() as context:
        context.OnDraw(force=1)
        assert not context.redrawRequest.is_set()
        assert context.framesToConverge() == 0


def test_switching_the_option_off_ends_the_requests(fixed_clock):
    with settled_context(quality={'temporalAA': 'taa'}) as context:
        context.OnDraw(force=1)
        assert context.framesToConverge() == 15
        context.contextDefinition.quality.temporalAA = 'off'
        context.OnDraw(force=1)
        assert context.framesToConverge() == 0
        assert not context.redrawRequest.is_set()


def test_a_camera_that_moves_again_asks_again(fixed_clock):
    with settled_context(quality={'temporalAA': 'taa'}) as context:
        context.OnDraw(force=1)
        frames_until_it_stops_asking(context)
        assert not context.redrawRequest.is_set()
        platform = context.getViewPlatform()
        platform.position = (0.3, 0.0, 10.0)
        context.OnDraw(force=1)
        assert context.redrawRequest.is_set()
        assert frames_until_it_stops_asking(context) == 15


def test_a_camera_that_keeps_moving_keeps_the_count_at_its_start(fixed_clock):
    with settled_context(quality={'temporalAA': 'taa'}) as context:
        platform = context.getViewPlatform()
        for step in range(6):
            platform.position = (0.1 * step, 0.0, 10.0)
            context.OnDraw(force=1)
            assert context.framesToConverge() == 15


def test_an_offscreen_loop_runs_until_the_history_has_converged(fixed_clock):
    with settled_context(quality={'temporalAA': 'taa'}) as context:
        context.OnDraw(force=1)
        assert context.wantsMoreFrames()
        frames_until_it_stops_asking(context)
        assert not context.wantsMoreFrames()


@pytest.mark.parametrize('definition, frames', [
    ({}, 1),
    ({'quality': {'temporalAA': 'taa'}}, 16),
    ({'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}, 32),
], ids=['off', 'taa', 'taau'])
def test_a_settled_capture_waits_for_the_history_to_converge(fixed_clock, tmp_path, definition, frames):
    from OpenGLContext.capture import SettleCapture
    with settled_context(**definition) as context:
        shot = SettleCapture(str(tmp_path / 'still.png'), delay=0.0, min_frames=1, context=context)
        drawn = 0
        while not shot.done and drawn < 100:
            context.OnDraw(force=1)
            drawn += 1
            shot.tick()
    assert shot.done
    assert drawn == frames
    assert (tmp_path / 'still.png').exists()
