"""A probe of whether a WebGPU device can be made leaves no device behind to be released by the collector later."""
import gc

import pytest

from OpenGLContext.testing import glcontext
from OpenGLContext.testing.glcontext import webgpu_unavailable


def live_devices():
    import wgpu  # noqa: PLC0415 kept with its use

    return [each for each in gc.get_objects() if isinstance(each, wgpu.GPUDevice)]


def test_a_probe_leaves_no_wgpu_device_to_be_collected_later(monkeypatch):
    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    gc.collect()
    held = len(live_devices())
    monkeypatch.setattr(glcontext, '_WEBGPU_REFUSAL', {})
    gc.disable()
    try:
        assert webgpu_unavailable('software') is None
        assert len(live_devices()) == held
    finally:
        gc.enable()
