"""The environment names the device pass reads each frame are read once; the definition's field outranks them."""
import types

import pytest

from OpenGLContext import renderoptions
from OpenGLContext.passes.device.shadowstage import DeviceShadows
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.devicepass import DevicePass


@pytest.fixture
def pass_():
    renderoptions.reset_env_cache()
    made = DevicePass.__new__(DevicePass)
    made.context = types.SimpleNamespace()
    made.frame_state = FrameState(made.context)
    counted = types.SimpleNamespace(count=lambda *arguments, **keywords: 1)  # the frame rate's count, not read
    made.shadows = DeviceShadows(made.frame_state, None, None, None, None, None, counted, lambda: None)
    yield made
    renderoptions.reset_env_cache()


def test_the_variable_of_instancing_is_read_once(pass_, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '0')
    assert pass_.frame_state.instancing_enabled() is False
    monkeypatch.setenv('OPENGLCONTEXT_INSTANCING', '1')
    assert pass_.frame_state.instancing_enabled() is False
    renderoptions.reset_env_cache()
    assert pass_.frame_state.instancing_enabled() is True


def test_the_variable_of_the_cascades_is_read_once(pass_, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '2')
    assert pass_.shadows.shadow_cascades(pass_.context) == 2
    monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '3')
    assert pass_.shadows.shadow_cascades(pass_.context) == 2
