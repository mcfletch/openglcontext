"""A WebGPU device the driver loses: the device says so, frames stop failing, and the window system draws on a new one.

wgpu-py reports a lost device as two error records on its ``wgpu`` logger, which name no device.  Each open device
treats a report as a suspicion and asks wgpu itself, with one small call that only a lost device refuses.  A loss
here is wgpu's own: ``GPUDevice.destroy`` takes a device away as a driver reset does and wgpu logs the same records
when the device is next used.
"""

import contextlib
import logging

import numpy as np
import pytest

from OpenGLContext.render.device import BufferUsage, DeviceClosed, DeviceUnavailable, TextureFormat, TextureUsage
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import webgpu_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context


def lose(device):
    """Take ``device`` away as a driver does, and make wgpu report it: it logs the records when the device is next used."""
    device.wgpu.destroy()
    with contextlib.suppress(Exception):
        device.wgpu.create_command_encoder()


def report_loss(reason='Unknown', message='the GPU was reset'):
    """The records wgpu logs when a device is lost, for a device that is not."""
    log = logging.getLogger('wgpu')
    log.error('DEVICE LOST!')
    log.error('The WGPU device was lost (%s):\n%s', reason, message)


def make():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    return webgpudevice.WebGPUDevice.create(prefer='software')


@pytest.fixture
def device():
    made = make()
    yield made
    made.close()


class TestTheDeviceHearsOfTheLoss:
    def test_a_device_is_usable_until_it_is_lost(self, device):
        assert device.lost is None
        device.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))

    def test_a_lost_device_says_why_with_the_reason_wgpu_logged(self, device):
        lose(device)
        assert 'destroyed' in device.lost

    def test_a_lost_device_raises_device_closed_naming_the_loss(self, device):
        lose(device)
        for use in (lambda: device.create_buffer(BufferUsage.VERTEX, size=16),
                    lambda: device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED),
                    device.begin_frame):
            with pytest.raises(DeviceClosed, match='lost.*destroyed'):
                use()

    def test_a_submit_after_the_report_raises_where_wgpu_would_abort_the_process(self, device):
        frame = device.begin_frame()
        lose(device)
        with pytest.raises(DeviceClosed, match='lost'):
            device.submit(frame)

    def test_a_lost_device_can_still_be_closed(self, device):
        lose(device)
        device.close()
        device.close()
        with pytest.raises(DeviceClosed, match='closed'):
            device.begin_frame()

    def test_a_device_closed_before_the_loss_is_left_as_it_was(self):
        made = make()
        made.close()
        report_loss()
        assert made.lost is None

    def test_wgpu_still_words_a_loss_as_the_watch_reads_it(self):
        """The watch matches wgpu's text; a wording change in the pinned wgpu fails here, where it would otherwise turn detection off."""
        import inspect

        _api = pytest.importorskip('wgpu.backends.wgpu_native._api')

        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        source = inspect.getsource(_api)
        assert 'logger.error("DEVICE LOST!")' in source
        assert 'f"The WGPU device was lost ({reason}):\\n{msg}"' in source
        assert webgpudevice._LOST_PREFIX == 'The WGPU device was lost ('

    def test_a_device_made_after_the_loss_is_usable(self, device):
        lose(device)
        later = make()
        try:
            assert later.lost is None
            later.create_buffer(BufferUsage.VERTEX, size=16)
        finally:
            later.close()

    def test_wgpus_log_stays_what_it_was(self, device, caplog):
        with caplog.at_level(logging.ERROR, logger='wgpu'):
            lose(device)
        assert 'DEVICE LOST!' in caplog.text


class TestADirect3DRemoval:
    """Direct3D 12 can take a device away with no loss record from wgpu: the call that fails logs the driver's own words."""

    #: What wgpu logs from the first allocation on a removed device.
    REMOVED = ('Placed buffer creation failed: The GPU device instance has been suspended. Use GetDeviceRemovedReason to '
               'determine the appropriate action. (0x887A0005)')

    def test_the_removal_is_a_loss_that_names_what_the_driver_said(self, device):
        device.wgpu.destroy()
        logging.getLogger('wgpu').error('%s', self.REMOVED)
        assert '0x887A0005' in device.lost

    def test_a_device_that_answers_is_not_lost_by_the_record(self, device):
        logging.getLogger('wgpu').error('%s', self.REMOVED)
        assert device.lost is None

    def test_a_loss_on_warp_says_what_draws_instead(self):
        from OpenGLContext.renderapi.webgpu.device import loss_advice

        advice = loss_advice('D3D12', software=True)
        assert 'WARP' in advice and 'Microsoft.Direct3D.WARP' in advice

    @pytest.mark.parametrize('backend, software', [('D3D12', False), ('Vulkan', True), ('Vulkan', False)])
    def test_a_loss_elsewhere_carries_no_advice(self, backend, software):
        from OpenGLContext.renderapi.webgpu.device import loss_advice

        assert loss_advice(backend, software) == ''


class TestWhichDeviceWasLost:
    """The records name no device, and only the device that was lost takes them for its own."""

    def test_the_device_that_is_gone_is_lost_and_the_other_is_not(self, device):
        other = make()
        try:
            lose(device)
            assert device.lost is not None
            assert other.lost is None
            other.create_buffer(BufferUsage.VERTEX, size=16)
            with pytest.raises(DeviceClosed, match='lost'):
                device.create_buffer(BufferUsage.VERTEX, size=16)
        finally:
            other.close()

    def test_a_device_that_answers_is_not_lost_by_a_report_that_names_no_device(self, device):
        report_loss('Unknown', 'the GPU was reset')
        assert device.lost is None
        device.create_buffer(BufferUsage.VERTEX, size=16)

    def test_a_report_that_is_the_first_record_alone_leaves_a_device_that_answers(self, device):
        logging.getLogger('wgpu').error('DEVICE LOST!')
        assert device.lost is None
        device.begin_frame()

    def test_a_device_that_answers_is_asked_once_for_each_report(self, device, monkeypatch):
        asked = []
        real = device.wgpu.create_buffer
        monkeypatch.setattr(device.wgpu, 'create_buffer', lambda **kw: asked.append(kw) or real(**kw), raising=False)
        report_loss()
        device.create_buffer(BufferUsage.VERTEX, size=16)
        device.create_buffer(BufferUsage.VERTEX, size=16)
        probes = [kw for kw in asked if kw.get('size') == 4]
        assert len(probes) == 1

    def test_the_reason_and_message_of_the_detailed_record_are_the_reason_of_the_loss(self, device):
        device.wgpu.destroy()
        report_loss('Unknown', 'the GPU was reset')
        assert device.lost == 'Unknown: the GPU was reset'

    def test_the_first_record_alone_gives_the_generic_reason(self, device):
        device.wgpu.destroy()
        logging.getLogger('wgpu').error('DEVICE LOST!')
        assert device.lost == 'the driver reported the device lost'


class TestTheRecordsWgpuLogs:
    """The wording the device reads, checked against the wgpu that is installed.

    wgpu logs the first ten reports of a loss in full and then only the first record of each, so the full wording
    is read from a process of its own.
    """

    CODE = """
import contextlib, logging, sys
logging.basicConfig(level=logging.ERROR, stream=sys.stdout, format='%(name)s|%(message)r')
from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
device = WebGPUDevice.create(prefer='software')
device.wgpu.destroy()
with contextlib.suppress(Exception):
    device.wgpu.create_command_encoder()
print('lost=%r' % (device.lost,))
"""

    def test_wgpu_logs_the_two_records_when_a_device_is_used_after_it_is_lost(self):
        import subprocess
        import sys

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        done = subprocess.run([sys.executable, '-c', self.CODE], capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr
        assert "wgpu|'DEVICE LOST!'" in done.stdout
        assert "wgpu|'The WGPU device was lost (destroyed):\\nDevice lost'" in done.stdout
        assert "lost='destroyed: Device lost'" in done.stdout

    def test_a_lost_device_refuses_a_buffer_in_words_the_check_reads(self, device):
        device.wgpu.destroy()
        with pytest.raises(Exception, match='(?i)device is lost'):
            device.wgpu.create_buffer(size=4, usage=1 << 3)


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
            lose(lost)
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
            lose(context.windowsystem.device)
            context.OnDraw(force=1)
            assert webgpu_pass.frame_state.device is context.windowsystem.device

    def test_a_frame_that_fails_as_the_device_is_lost_is_skipped_and_the_next_is_drawn(self):
        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            before = drawn_image(context)
            device = context.windowsystem.device

            def fail(frame):
                lose(device)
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

            def refuse(prefer='', environ=None, canvas=None):
                raise DeviceUnavailable('no adapters left')

            monkeypatch.setattr(WebGPUDevice, 'create', staticmethod(refuse))
            lose(context.windowsystem.device)
            assert context.OnDraw(force=1) == 0
            assert not context.windowsystem.isOpen()
            assert context.windowsystem.device is None

    def test_the_joint_palette_asked_for_between_frames_is_the_new_devices(self):
        from OpenGLContext.scenegraph.skinning import ranges_for

        with scene_context(scene(), size=(32, 32), api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)
            old = ranges_for(context)
            assert old.device is context.windowsystem.device
            lose(old.device)
            fresh = ranges_for(context)
            assert fresh is not old
            assert fresh.device is context.windowsystem.device
            assert fresh.device.lost is None
