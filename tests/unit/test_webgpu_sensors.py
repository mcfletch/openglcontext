"""Nodes that are bound to a context (a TimeSensor, a KeySensor) run in a scene the device pass draws, as they do in the GL pass's."""
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.events import systemtime  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def driven():
    """A box that a TimeSensor and a PositionInterpolator move along x, and the nodes that move it."""
    mover = basenodes.Transform(children=[scenes.lit(basenodes.Box(size=(1, 1, 1)))])
    clock = basenodes.TimeSensor(cycleInterval=10.0, loop=True)
    path = basenodes.PositionInterpolator(key=[0.0, 1.0], keyValue=[(-2.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
    return mover, clock, path, [scenes.sun(), mover, clock, path]


def test_a_time_sensor_in_the_scene_moves_what_it_is_routed_to(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(systemtime, 'systemTime', lambda: now[0])
    mover, clock, path, children = driven()
    with scene_context(children, size=(48, 48), api='vulkan', software=True, ibl='off') as context:
        scene = context.getSceneGraph()
        scene.addRoute(clock, 'fraction_changed', path, 'set_fraction')
        scene.addRoute(path, 'value_changed', mover, 'set_translation')
        drawn_image(context)
        first = tuple(mover.translation)
        now[0] = 102.5
        drawn_image(context)
        assert tuple(mover.translation) != first
        assert webgpu_pass(context).prepare(context) is not None
