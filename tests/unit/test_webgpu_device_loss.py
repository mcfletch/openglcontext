"""A WebGPU device the driver loses: the device says so, frames stop failing, and the window system draws on a new one.

wgpu-py reports a lost device as two error records on its ``wgpu`` logger.  The device watches that logger, so
the cases here send those records the way wgpu does.
"""

import logging

import numpy as np
import pytest

from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import BufferUsage, TextureFormat, TextureUsage
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import webgpu_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context


def lose_every_device(reason='Unknown', message='the GPU was reset'):
    """What wgpu logs when a device is lost."""
    log = logging.getLogger('wgpu')
    log.error('DEVICE LOST!')
    log.error('The WGPU device was lost (%s):\n%s', reason, message)


@pytest.fixture
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


class TestTheDeviceHearsOfTheLoss:
    def test_a_device_is_usable_until_wgpu_reports_it_lost(self, device):
        assert device.lost is None
        device.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))

    def test_the_log_records_of_the_loss_name_the_reason_and_the_message(self, device):
        lose_every_device('Unknown', 'the GPU was reset')
        assert 'Unknown' in device.lost
        assert 'the GPU was reset' in device.lost

    def test_the_first_record_alone_marks_the_device_lost(self, device):
        logging.getLogger('wgpu').error('DEVICE LOST!')
        assert device.lost is not None

    def test_a_lost_device_raises_device_closed_naming_the_loss(self, device):
        lose_every_device('Unknown', 'the GPU was reset')
        for use in (lambda: device.create_buffer(BufferUsage.VERTEX, size=16),
                    lambda: device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED),
                    device.begin_frame):
            with pytest.raises(rhi.DeviceClosed, match='lost.*the GPU was reset'):
                use()

    def test_a_lost_device_can_still_be_closed(self, device):
        lose_every_device()
        device.close()
        device.close()
        with pytest.raises(rhi.DeviceClosed, match='closed'):
            device.begin_frame()

    def test_a_device_closed_before_the_loss_is_left_as_it_was(self):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        made = webgpudevice.WebGPUDevice.create(prefer='software')
        made.close()
        lose_every_device()
        assert made.lost is None

    def test_every_open_device_hears_it(self, device):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        other = webgpudevice.WebGPUDevice.create(prefer='software')
        try:
            lose_every_device()
            assert device.lost is not None and other.lost is not None
        finally:
            other.close()

    def test_a_device_made_after_the_loss_is_usable(self, device):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        lose_every_device()
        later = webgpudevice.WebGPUDevice.create(prefer='software')
        try:
            assert later.lost is None
            later.create_buffer(BufferUsage.VERTEX, size=16)
        finally:
            later.close()

    def test_wgpus_log_stays_what_it_was(self, device, caplog):
        with caplog.at_level(logging.ERROR, logger='wgpu'):
            lose_every_device()
        assert 'DEVICE LOST!' in caplog.text


def scene():
    return [
        basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.0),
        basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.8, 0.3, 0.2))),
                        geometry=basenodes.Sphere(radius=0.8)),
        basenodes.Viewpoint(position=(0, 0, 4)),
    ]


class TestTheOffscreenWindowSystemAfterALoss:
    def test_the_next_frame_is_drawn_on_a_new_device_and_looks_the_same(self):
        with scene_context(scene(), size=(48, 48), api='webgpu', ibl='off') as context:
            before = drawn_image(context)
            lost = context.windowsystem.device
            lose_every_device()
            after = drawn_image(context)
            now = context.windowsystem.device
            assert now is not lost and now.lost is None
            assert lost.lost is not None
            assert np.array_equal(before, after)
            assert context.windowsystem.size == (48, 48)

    def test_the_pass_starts_its_resources_again_on_the_new_device(self):
        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)
            webgpu_pass = context._webgpuPass
            lose_every_device()
            context.OnDraw(force=1)
            assert webgpu_pass._device is context.windowsystem.device

    def test_a_frame_that_fails_as_the_device_is_lost_is_skipped_and_the_next_is_drawn(self):
        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            before = drawn_image(context)
            device = context.windowsystem.device

            def fail(frame):
                lose_every_device()
                raise RuntimeError('Parent device is lost')

            device.submit = fail
            assert context.OnDraw(force=1) == 0
            after = drawn_image(context)
            assert context.windowsystem.device is not device
            assert np.array_equal(before, after)

    def test_an_error_on_a_device_that_is_not_lost_is_not_hidden(self):
        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)

            def fail(frame):
                raise RuntimeError('some other failure')

            context.windowsystem.device.submit = fail
            with pytest.raises(RuntimeError, match='some other failure'):
                context.OnDraw(force=1)

    def test_where_no_device_can_be_made_the_window_system_closes_and_the_frame_is_skipped(self, monkeypatch):
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)

            def refuse(prefer='', environ=None):
                raise rhi.DeviceUnavailable('no adapters left')

            monkeypatch.setattr(WebGPUDevice, 'create', staticmethod(refuse))
            lose_every_device()
            assert context.OnDraw(force=1) == 0
            assert not context.windowsystem.isOpen()
            assert context.windowsystem.device is None

    def test_the_joint_palette_asked_for_between_frames_is_the_new_devices(self):
        from OpenGLContext.scenegraph.skinning import ranges_for

        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)
            old = ranges_for(context)
            assert old.device is context.windowsystem.device
            lose_every_device()
            fresh = ranges_for(context)
            assert fresh is not old
            assert fresh.device is context.windowsystem.device
            assert fresh.device.lost is None
