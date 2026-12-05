"""The parts of wgpu-py that have no public name, which the device and the surface read.

A wgpu without one is refused by name with the requirement of the ``webgpu`` extra in the message, or the feature
that needs it is left off, so a renamed attribute never shows up as a render thread that waits for no reason.
"""

import pytest

from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.renderapi.webgpu import device as webgpudevice
from OpenGLContext.testing.glcontext import webgpu_unavailable


@pytest.fixture
def device():
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


class TestTheRequirement:
    def test_it_is_the_wgpu_requirement_of_the_webgpu_extra(self):
        requirement = webgpudevice.wgpu_requirement()
        assert requirement.startswith('wgpu')
        assert 'extra' not in requirement

    def test_a_name_wgpu_lacks_is_refused_with_the_requirement_and_the_version(self):
        wgpu = pytest.importorskip('wgpu')

        with pytest.raises(DeviceUnavailable) as caught:
            webgpudevice.require_attributes(object(), ('_thread_event',), 'a buffer map promise')
        message = str(caught.value)
        assert '_thread_event' in message and 'a buffer map promise' in message
        assert webgpudevice.wgpu_requirement() in message and wgpu.__version__ in message

    def test_every_name_that_is_missing_is_listed(self):
        pytest.importorskip('wgpu')
        with pytest.raises(DeviceUnavailable, match='_a.*_b'):
            webgpudevice.require_attributes(object(), ('_a', '_b'), 'a thing')

    def test_names_that_are_there_pass(self):
        class Thing:
            _a = 1
            _b = 2

        assert webgpudevice.require_attributes(Thing(), ('_a', '_b'), 'a thing') is None


class TestThisWgpu:
    def test_a_device_made_on_it_found_the_names_of_its_buffer_map(self, device):
        assert device.lost is None

    def test_a_buffer_map_promise_has_the_event_the_readbacks_poll(self, device):
        from OpenGLContext.renderapi.webgpu.device import _wgpu

        buffer = device.wgpu.create_buffer(size=16, usage=_wgpu().BufferUsage.MAP_READ | _wgpu().BufferUsage.COPY_DST)
        promise = buffer.map_async('READ')
        try:
            assert hasattr(promise._thread_event, 'is_set')
        finally:
            promise.sync_wait()
            buffer.unmap()

    def test_the_queue_gives_its_timestamp_period(self, device):
        period = webgpudevice._queue_period(device.wgpu.queue)
        assert period is not None and period > 0


class TestAMissingName:
    def test_a_queue_that_cannot_give_the_period_gives_none(self):
        assert webgpudevice._queue_period(object()) is None

    def test_a_device_whose_queue_cannot_give_the_period_has_no_timers(self, monkeypatch, caplog):
        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        monkeypatch.setattr(webgpudevice, '_queue_period', lambda queue: None)
        made = webgpudevice.WebGPUDevice.create(prefer='software')
        try:
            assert made.timestamps is False
            assert made.create_timer() is None
        finally:
            made.close()
        assert 'timestamp' in caplog.text and webgpudevice.wgpu_requirement() in caplog.text

    def test_a_device_with_the_period_has_timers_where_the_adapter_has_the_feature(self, device):
        assert device.timestamps == ('timestamp-query' in device.adapter.features)
        assert device.timestamp_period > 0

    def test_a_promise_without_its_event_is_refused_naming_it(self):
        pytest.importorskip('wgpu')
        class Promise:
            def sync_wait(self):
                return None

        class Buffer:
            def map_async(self, mode):
                return Promise()

            def unmap(self):
                pass

            def destroy(self):
                pass

        class Device:
            def create_buffer(self, **arguments):
                return Buffer()

        with pytest.raises(DeviceUnavailable, match='_thread_event'):
            webgpudevice._check_buffer_map(Device())
