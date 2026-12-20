"""A closed WebGPU device gives its driver memory back when it is closed, not when the cycle collector next runs.

wgpu's device and its queue refer to each other, so a device left to its finaliser keeps its memory (some 200 MB on a
discrete GPU) until a collection of the oldest generation, and a process that opens and closes devices holds several.
"""
import gc

import numpy as np
import pytest

from OpenGLContext.render.device import BufferUsage, DeviceClosed
from OpenGLContext.testing.glcontext import webgpu_unavailable


@pytest.fixture
def collector_off():
    """No cycle collection in the body, so only reference counts free anything."""
    was = gc.isenabled()
    gc.collect()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


def _device():
    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice  # noqa: PLC0415 wgpu is optional
    return WebGPUDevice.create('software')


def test_a_closed_device_holds_no_driver_device(collector_off):
    from OpenGLContext.renderapi.webgpu.device import held_devices  # noqa: PLC0415 wgpu is optional
    before = held_devices()
    device = _device()
    device.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))
    assert held_devices() == before + 1
    device.close()
    assert held_devices() == before
    del device
    assert held_devices() == before


def test_a_released_window_system_holds_no_driver_device(collector_off):
    """The device a window system with no window made is closed and let go of with it."""
    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition  # noqa: PLC0415 wgpu is optional
    from OpenGLContext.renderapi.webgpu.device import held_devices  # noqa: PLC0415 wgpu is optional
    from OpenGLContext.windowsystem.webgpu import WebGPUWindowSystem  # noqa: PLC0415 wgpu is optional
    before = held_devices()
    system = WebGPUWindowSystem(None)
    system.open(ContextDefinition(api='webgpu', size=(16, 16), webgpuAdapter='software'))
    assert held_devices() == before + 1
    system.release()
    assert held_devices() == before


def test_a_closed_device_refuses_work(collector_off):
    device = _device()
    device.close()
    with pytest.raises(DeviceClosed):
        device.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))
    device.close()
