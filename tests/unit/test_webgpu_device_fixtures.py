"""The ``webgpu_device`` fixtures of the test plugin: one device for a test, or one for a module."""
import pytest

from OpenGLContext.render.device import BufferUsage, DeviceClosed
from OpenGLContext.testing import glcontext, plugin

SEEN = []


class TestADevicePerTest:
    def test_the_device_is_open_and_on_the_cpu_rasteriser(self, webgpu_device):
        assert webgpu_device.lost is None
        assert webgpu_device.software
        SEEN.append(webgpu_device)

    def test_the_next_test_has_a_new_device_and_the_last_was_closed(self, webgpu_device):
        assert webgpu_device is not SEEN[-1]
        with pytest.raises(DeviceClosed):
            SEEN[-1].create_buffer(BufferUsage.VERTEX, size=16)


class TestADevicePerModule:
    SHARED = []

    def test_the_first_test_has_the_device(self, webgpu_device_shared):
        assert webgpu_device_shared.lost is None
        self.SHARED.append(webgpu_device_shared)

    def test_the_second_test_has_the_same_device_still_open(self, webgpu_device_shared):
        assert webgpu_device_shared is self.SHARED[0]
        webgpu_device_shared.create_buffer(BufferUsage.VERTEX, size=16)


class TestWhereThereIsNoAdapter:
    def test_a_machine_with_none_skips_with_the_reason(self, monkeypatch, request):
        monkeypatch.setattr(glcontext, 'webgpu_unavailable', lambda prefer='': 'no adapter matches %r' % (prefer,))
        with pytest.raises(pytest.skip.Exception, match="no adapter matches 'software'"):
            request.getfixturevalue('webgpu_device')

    def test_the_module_fixture_makes_its_device_the_same_way(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'webgpu_unavailable', lambda prefer='': 'no adapter matches %r' % (prefer,))
        with pytest.raises(pytest.skip.Exception, match="no adapter matches 'software'"):
            next(plugin._software_device())
