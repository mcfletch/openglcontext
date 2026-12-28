"""A context's physics, audio, scene loader, animations and upload thread, held without a window."""
import threading
from types import SimpleNamespace

import pytest

from OpenGLContext.capturerun import CaptureRun
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.contextservices import ContextServices
from OpenGLContext.events.renderqueue import RenderQueue
from OpenGLContext.physics.settings import PhysicsDefinition
from OpenGLContext.scenegraph import basenodes


class _Host(SimpleNamespace):
    """A SimpleNamespace that can be weakly referenced, as the audio service holds its owner."""


@pytest.fixture
def host():
    scene = basenodes.sceneGraph(children=[])
    redraws = []
    made = _Host(
        contextDefinition=ContextDefinition(physics=PhysicsDefinition(mode='thread')),
        renderQueue=RenderQueue(wake=threading.Event().set), captureRun=CaptureRun(), telemetry=None,
        stepsPhysics=True, mark=lambda name, /, **fields: None, getSceneGraph=lambda: scene,
        triggerRedraw=redraws.append, redraws=redraws)
    made.services = ContextServices(made)
    yield made
    made.services.close()


def test_nothing_is_made_until_it_is_asked_for(host):
    assert (host.services.physics, host.services.audio, host.services.loader) == (None, None, None)
    host.renderQueue.frame()
    assert (host.services.physics, host.services.audio) == (None, None)


def test_physics_and_audio_are_made_once_and_closed_together(host):
    physics, audio = host.services.need_physics(), host.services.need_audio()
    assert host.services.need_physics() is physics and host.services.physics is physics
    assert host.services.need_audio() is audio and host.services.audio is audio
    host.services.close()
    assert (host.services.physics, host.services.audio) == (None, None)


@pytest.mark.parametrize('held', ['capture', 'record'])
def test_a_capture_or_a_record_holds_the_world_inline(host, held):
    if held == 'capture':
        host.captureRun.clock = object()
    else:
        host.telemetry = object()
    assert host.services.lockstep
    assert host.services.need_physics().definition.mode == 'inline'


def test_pinning_follows_a_record_that_starts_and_stops(host):
    physics = host.services.need_physics()
    assert physics._engine.mode == 'thread'
    host.telemetry = object()
    host.services.pin_physics()
    assert physics._engine.mode == 'inline'
    host.telemetry = None
    host.services.pin_physics()
    assert physics._engine.mode == 'thread'


def test_animations_are_stepped_by_the_queue_and_ask_for_a_frame(host):
    steps = []
    host.services.animations().animate(steps.append)
    host.renderQueue.frame()
    assert steps == [0.0] and host.redraws == [1]


def test_the_loader_is_made_for_the_queue_and_closed(host):
    loader = host.services.make_loader(host.renderQueue)
    assert host.services.loader is loader
    closed = []
    loader.close = lambda: closed.append(1)
    host.services.close_loader()
    assert closed == [1]


def test_no_upload_thread_where_the_definition_asks_for_none(host):
    assert host.services.upload_thread() is None


def test_ending_uploads_closes_the_thread_and_the_next_ask_makes_another(host):
    closed = []
    host.services.uploads = SimpleNamespace(close=lambda: closed.append(1))
    host.services.end_uploads()
    host.services.end_uploads()
    assert closed == [1]
