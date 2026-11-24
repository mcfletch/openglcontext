"""Small faults of the WebGPU device and pass: a timer left resolving, a shared default, a limit asked for and not used."""

import numpy as np
import pytest

from OpenGLContext.passes import webgpupass
from OpenGLContext.render.device import BindingKind, ShaderStages, TextureFormat, TextureUsage
from OpenGLContext.testing.glcontext import webgpu_unavailable


@pytest.fixture
def device():
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = WebGPUDevice.create(prefer='software')
    yield made
    made.close()


class TestASubmitThatFails:
    def timed_frame(self, device):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('the adapter has no timestamp queries')
        target = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        with frame.render_pass(target, None, clear=(0.0, 0.0, 0.0, 1.0)):
            pass
        frame.stamp(timer, 1)
        frame.resolve(timer)
        return timer, frame

    def test_the_timer_of_the_frame_is_free_for_the_next(self, device, monkeypatch):
        timer, frame = self.timed_frame(device)
        assert not timer.idle
        monkeypatch.setattr(device.wgpu.queue, 'submit', lambda commands: (_ for _ in ()).throw(RuntimeError('the queue refused')))
        with pytest.raises(RuntimeError, match='queue refused'):
            device.submit(frame)
        assert timer.idle
        monkeypatch.undo()
        again, next_frame = self.timed_frame(device)
        device.submit(next_frame)
        again.wait()
        assert again.reading == 1

    def test_the_staging_buffer_of_a_read_goes_back_to_the_pool(self, device, monkeypatch):
        target = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(target, None, clear=(1.0, 0.0, 0.0, 1.0)):
            pass
        read = frame.read_texels([(target, [(1, 1)])])
        monkeypatch.setattr(device.wgpu.queue, 'submit', lambda commands: (_ for _ in ()).throw(RuntimeError('the queue refused')))
        with pytest.raises(RuntimeError, match='queue refused'):
            device.submit(frame)
        assert len(device._readback_pool) == 1
        assert frame.readbacks == []
        assert read.ready()


class TestTheDefaultOfAPickBatch:
    def test_the_parts_of_a_batch_are_not_one_list_shared_by_every_batch(self):
        default = webgpupass._PickBatch._field_defaults['parts']
        assert isinstance(default, tuple)
        first = webgpupass._PickBatch([], None, [], [], np.eye(4), np.eye(4), (0, 0, 1, 1))
        second = webgpupass._PickBatch([], None, [], [], np.eye(4), np.eye(4), (0, 0, 1, 1))
        assert first.parts == second.parts == ()


class TestTheSamplersOfTheLitSurface:
    def test_they_fit_the_number_a_stage_is_guaranteed(self):
        from OpenGLContext.renderapi.webgpu.device import GUARANTEED_STAGE_LIMIT

        groups = (webgpupass.OBJECT_GROUP, webgpupass.SHADOW_GROUP, webgpupass.ENVIRONMENT_GROUP)
        samplers = sum(1 for group in groups for slot in group if slot.kind in (BindingKind.SAMPLER, BindingKind.COMPARISON_SAMPLER) and ShaderStages.FRAGMENT in slot.visibility)
        assert samplers == 13 <= GUARANTEED_STAGE_LIMIT

    def test_the_device_asks_for_more_textures_alone(self):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        assert set(webgpudevice._RAISED) == {'max-sampled-textures-per-shader-stage'}
        assert not hasattr(webgpudevice, 'STAGE_SAMPLERS')


class TestTheDevice:
    def test_it_is_made_on_the_adapter_asked_for(self):
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        made = WebGPUDevice.create(prefer='software')
        try:
            assert made.software
        finally:
            made.close()

