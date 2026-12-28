"""What a device pass does when a part of a frame raises: the rest is drawn, and the failure is logged once."""

import logging
from types import SimpleNamespace

import pytest

from OpenGLContext.passes import webgpuibl, webgpuzones
from OpenGLContext.passes.deviceenvironment import DeviceEnvironment
from OpenGLContext.passes.deviceshapes import DeviceShapes
from OpenGLContext.passes.layerguard import FailureLog
from OpenGLContext.passes.webgpupass import WebGPUPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


class Context:
    """A context whose overlay is ``renderShaderOverlay``; a namespace cannot be referred to weakly, as a context is."""

    def __init__(self, renderShaderOverlay):
        self.renderShaderOverlay = renderShaderOverlay


def refuse(*args, **named):
    raise RuntimeError('refused')


def logged(caplog, words):
    return len([record for record in caplog.records if words in record.getMessage()])


@pytest.fixture
def errors(caplog):
    with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
        yield caplog


@pytest.fixture
def webgpu():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class TestAZonesImageLight:
    @pytest.fixture
    def environment(self):
        found = DeviceEnvironment.__new__(DeviceEnvironment)
        found.state = SimpleNamespace(device=object(), request_redraw=lambda: self.redraws.append(1))
        found.layers = webgpuzones.ProbeLayers()
        found.probe = SimpleNamespace(layers=8)
        found.lit_by = object()
        found._zones = SimpleNamespace(probe_version=0)
        self.redraws = []
        return found

    def frame(self, environment, light):
        layer = environment.image_light_layer(light)
        environment.upload_waiting_lights()
        return layer

    @pytest.mark.tolerates_failures
    def test_a_refused_upload_is_tried_once_for_each_edit(self, environment, monkeypatch, errors):
        light = scenes.image_light()
        monkeypatch.setattr(webgpuibl, 'upload_light', lambda *args: None)
        self.frame(environment, light)
        held = self.frame(environment, light)
        monkeypatch.setattr(webgpuibl, 'upload_light', refuse)
        light.intensity = 3.0
        self.redraws.clear()
        for _ in range(4):
            assert self.frame(environment, light) == held
        assert logged(errors, 'could not be uploaded') == 1
        assert len(self.redraws) == 1
        monkeypatch.setattr(webgpuibl, 'upload_light', lambda *args: None)
        light.intensity = 4.0
        self.frame(environment, light)
        assert environment.layers.uploaded[light] == light.version
        assert not environment.layers.refused

    @pytest.mark.tolerates_failures
    def test_a_light_refused_the_first_time_is_uploaded_after_an_edit(self, environment, monkeypatch, errors):
        light = scenes.image_light()
        monkeypatch.setattr(webgpuibl, 'upload_light', refuse)
        for _ in range(3):
            self.frame(environment, light)
        assert logged(errors, 'could not be uploaded') == 1
        monkeypatch.setattr(webgpuibl, 'upload_light', lambda *args: None)
        light.intensity = 4.0
        self.frame(environment, light)
        assert environment.layers.uploaded[light] == light.version

    def test_a_refused_upload_raises_in_a_test(self, environment, monkeypatch):
        monkeypatch.setattr(webgpuibl, 'upload_light', refuse)
        with pytest.raises(RuntimeError, match='refused'):
            self.frame(environment, scenes.image_light())


@pytest.mark.tolerates_failures
def test_a_text_that_cannot_be_made_is_tried_again_when_it_is_edited(webgpu, monkeypatch, errors):
    asked = []

    def text_draws(self, *args, **named):
        asked.append(1)
        refuse()

    monkeypatch.setattr(DeviceShapes, 'text_draws', text_draws)
    text = basenodes.Text(string=['one'])
    with scene_context([basenodes.Shape(geometry=text)], size=(32, 32), api='webgpu') as context:
        for _ in range(3):
            drawn_image(context)
        assert len(asked) == 1 and logged(errors, 'could not be prepared') == 1
        text.string = ['two']
        drawn_image(context)
        assert len(asked) == 2


@pytest.mark.tolerates_failures
def test_a_generated_texture_that_cannot_be_drawn_is_logged_once(webgpu, monkeypatch, errors):
    monkeypatch.setattr(WebGPUPass, 'plan_capture', refuse)
    with scene_context(scenes.a_generated_cube_reflects_the_scene(), size=(32, 32), api='webgpu', ibl='off') as context:
        for _ in range(4):
            drawn_image(context)
    assert logged(errors, 'generated texture') == 1


@pytest.mark.tolerates_failures
def test_an_overlay_is_asked_again_and_each_run_of_failures_is_logged_once(errors):
    outcomes = iter([refuse, refuse, lambda pass_: None, refuse])
    context = Context(renderShaderOverlay=lambda pass_: next(outcomes)(pass_))
    pass_ = SimpleNamespace(
        context=SimpleNamespace(windowsystem=SimpleNamespace(device=SimpleNamespace(api='webgpu'))), _failures=FailureLog(logging.getLogger('OpenGLContext.passes')))
    for expected in (1, 1, 1, 2):
        WebGPUPass.encode_overlay(pass_, context, None, None)
        assert logged(errors, 'overlay could not be drawn') == expected
