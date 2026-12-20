"""The ``webgpu_device`` fixtures of the test plugin: one device for a test, or one for a module."""
import pytest

from OpenGLContext.testing import glcontext, plugin

#: The scoping cases run pytest on a module they write, so the tests whose devices are compared run in one session and in order.
pytest_plugins = ['pytester']


def run_with_devices(pytester, name, source):
    """The outcome of a module of ``source`` run with the test plugin, skipping where there is no software adapter."""
    reason = glcontext.webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    pytester.makepyfile(**{name: source})
    # A process of its own: an in-process run drops the modules it imported, and wgpu's are not imported a second time.
    return pytester.runpytest_subprocess('-p', 'OpenGLContext.testing.plugin', '-p', 'no:randomly', '-p', 'no:cacheprovider',
                                         timeout=120)


class TestADevicePerTest:
    def test_each_test_has_a_new_device_on_the_cpu_rasteriser_and_the_last_is_closed(self, pytester):
        result = run_with_devices(pytester, 'test_each', """
            import pytest
            from OpenGLContext.render.device import BufferUsage, DeviceClosed

            SEEN = []

            def test_first(webgpu_device):
                assert webgpu_device.lost is None
                assert webgpu_device.software
                SEEN.append(webgpu_device)

            def test_second(webgpu_device):
                assert webgpu_device is not SEEN[-1]
                with pytest.raises(DeviceClosed):
                    SEEN[-1].create_buffer(BufferUsage.VERTEX, size=16)
        """)
        result.assert_outcomes(passed=2)


class TestADevicePerModule:
    def test_the_tests_of_a_module_share_one_open_device(self, pytester):
        result = run_with_devices(pytester, 'test_shared', """
            from OpenGLContext.render.device import BufferUsage

            SHARED = []

            def test_first(webgpu_device_shared):
                assert webgpu_device_shared.lost is None
                SHARED.append(webgpu_device_shared)

            def test_second(webgpu_device_shared):
                assert webgpu_device_shared is SHARED[0]
                webgpu_device_shared.create_buffer(BufferUsage.VERTEX, size=16)
        """)
        result.assert_outcomes(passed=2)


class TestWhereThereIsNoAdapter:
    def test_a_machine_with_none_skips_with_the_reason(self, monkeypatch, request):
        monkeypatch.setattr(glcontext, 'webgpu_unavailable', lambda prefer='': 'no adapter matches %r' % (prefer,))
        with pytest.raises(pytest.skip.Exception, match="no adapter matches 'software'"):
            request.getfixturevalue('webgpu_device')

    def test_the_module_fixture_makes_its_device_the_same_way(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'webgpu_unavailable', lambda prefer='': 'no adapter matches %r' % (prefer,))
        with pytest.raises(pytest.skip.Exception, match="no adapter matches 'software'"):
            next(plugin._software_device())
