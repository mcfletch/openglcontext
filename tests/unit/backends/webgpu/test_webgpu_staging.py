"""Staging buffers of the WebGPU device: none is in a submitted frame while it is mapped or destroyed, which wgpu ends the process for."""
import numpy as np
import pytest

from OpenGLContext.render.device import TextureFormat, TextureUsage


class Refused:
    """A map promise the driver refused."""

    def sync_wait(self):
        raise RuntimeError('Could not map buffer')


@pytest.fixture
def device(webgpu_device):
    return webgpu_device


@pytest.fixture
def red(device):
    texture = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(texture, clear=(1.0, 0.0, 0.0, 1.0)):
        pass
    device.submit(frame)
    return texture


def read(device, texture):
    """A frame that reads one texel of ``texture``, and the read."""
    frame = device.begin_frame()
    return frame, frame.read_texels([(texture, [(1, 1)])])


def texel(found):
    return np.asarray(found.result()[0])[0].tolist()


class TestAReadback:
    def test_the_buffer_of_a_finished_read_is_used_again(self, device, red):
        frame, found = read(device, red)
        device.submit(frame)
        buffer = found._buffer
        assert texel(found) == [255, 0, 0, 255]
        assert device.take_readback(4) is buffer

    def test_a_buffer_whose_map_was_refused_is_not_used_again(self, device, red):
        frame, found = read(device, red)
        device.submit(frame)
        found._promise.sync_wait()    # the buffer is mapped, and what waits for it hears that it is not
        buffer, found._promise = found._buffer, Refused()
        found.release()
        assert device.take_readback(4) is not buffer
        frame, found = read(device, red)
        device.submit(frame)
        assert texel(found) == [255, 0, 0, 255]

    def test_a_read_released_before_its_frame_is_submitted_leaves_the_frame_whole(self, device, red):
        for _ in range(8):
            device.pool_readback(device.wgpu.create_buffer(size=4, usage=0x0009))    # a full pool destroys what it is given
        frame, found = read(device, red)
        device._readback_pool.append(device.wgpu.create_buffer(size=4, usage=0x0009))
        found.release()
        device.submit(frame)
        assert found.ready()
        with pytest.raises(RuntimeError, match='released'):
            found.result()

    def test_the_buffer_of_an_abandoned_frame_is_used_again(self, device, red):
        frame, found = read(device, red)
        buffer = found._buffer
        frame.abandon()
        assert device.take_readback(4) is buffer


class TestATimer:
    def timed(self, device, timer, texture):
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        frame.stamp(timer, 1)
        frame.resolve(timer, tag='frame')
        device.submit(frame)

    def test_a_timer_whose_map_was_refused_measures_the_next_frame(self, device, red):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('the adapter has no timestamp queries')
        self.timed(device, timer, red)
        timer._promise.sync_wait()    # mapped, and the timer hears that it is not
        timer._promise = Refused()
        timer.wait()
        assert timer.idle and timer.reading == 0
        self.timed(device, timer, red)
        timer.wait()
        assert timer.reading == 1 and timer.milliseconds >= 0.0
