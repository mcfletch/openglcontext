"""The environment names the device pass reads each frame are read once; the definition's field outranks them."""
import types

import pytest

from OpenGLContext import renderoptions
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.webgpupass import WebGPUPass


@pytest.fixture
def pass_():
    renderoptions.reset_env_cache()
    made = WebGPUPass.__new__(WebGPUPass)
    made.context = types.SimpleNamespace()
    made.frame_state = FrameState(made.context)
    made._cascade_count = types.SimpleNamespace(count=lambda *arguments, **keywords: 1)  # noqa: SLF001 the frame rate's count, not read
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
    assert pass_.shadow_cascades(pass_.context) == 2
    monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '3')
    assert pass_.shadow_cascades(pass_.context) == 2
