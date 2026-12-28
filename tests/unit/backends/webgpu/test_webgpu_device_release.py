"""A closed WebGPU device gives its driver memory back when it is closed, not when the cycle collector next runs.

wgpu's device and its queue refer to each other, so a device left to its finaliser keeps its memory (some 200 MB on a
discrete GPU) until a collection of the oldest generation, and a process that opens and closes devices holds several.
"""
import gc
import weakref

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
    from OpenGLContext.backends.webgpu.device import WebGPUDevice  # noqa: PLC0415 wgpu is optional
    return WebGPUDevice.create('software')


def test_a_closed_device_holds_no_driver_device(collector_off):
    from OpenGLContext.backends.webgpu.device import held_devices  # noqa: PLC0415 wgpu is optional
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
    from OpenGLContext.backends.webgpu.device import held_devices  # noqa: PLC0415 wgpu is optional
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


def test_what_a_device_keeps_is_made_once_and_let_go_as_it_closes():
    device = _device()
    made = []

    class Pyramids:
        released = False

        def release(self):
            self.released = True

    def make():
        made.append(Pyramids())
        return made[-1]

    assert not device.has_kept('pyramids')
    first = device.kept('pyramids', make)
    assert device.kept('pyramids', make) is first
    assert device.has_kept('pyramids') and len(made) == 1
    released = first
    held = weakref.ref(first)
    del first, made[:]
    device.close()
    assert released.released
    del released
    assert held() is None
    assert not device.has_kept('pyramids')


def test_a_device_whose_pyramids_were_made_is_collected_once_closed():
    """The pyramids hold the device; held for it by a table keyed on the device, they would keep it, and its driver memory, for good."""
    from OpenGLContext.passes.device import screenreflections  # noqa: PLC0415 wgpu is optional
    device = _device()
    screenreflections.hiz_of(device)
    assert screenreflections.has_pair(device)
    device.close()
    gone = weakref.ref(device)
    del device
    gc.collect()
    assert gone() is None
