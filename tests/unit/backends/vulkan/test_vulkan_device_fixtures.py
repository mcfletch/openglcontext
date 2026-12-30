"""The ``vulkan_device`` and ``open_vulkan_device`` fixtures of the test plugin."""
import pytest

from OpenGLContext.testing import glcontext

#: The cases run pytest on a module they write, so what a fixture does at its end is seen.
pytest_plugins = ['pytester']


def run(pytester, source):
    reason = glcontext.software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    pytester.makepyfile(test_inner=source)
    return pytester.runpytest_subprocess('-p', 'OpenGLContext.testing.plugin', '-p', 'no:randomly', '-p', 'no:cacheprovider',
                                         '-rsE', timeout=120)


def test_vulkan_device_is_a_validating_device_on_the_cpu_rasteriser_closed_after_the_test(pytester):
    result = run(pytester, """
        SEEN = []

        def test_first(vulkan_device):
            assert vulkan_device.software
            SEEN.append(vulkan_device)

        def test_second(vulkan_device):
            assert vulkan_device is not SEEN[0]
    """)
    result.assert_outcomes(passed=2)


def test_a_validation_message_fails_the_test_that_used_the_device(pytester):
    result = run(pytester, """
        from types import SimpleNamespace

        def test_leaves_a_message(vulkan_device):
            said = SimpleNamespace(name='VUID-test', text='a complaint from the layer')
            if vulkan_device._messenger is None:  # the validation layer is not installed
                vulkan_device._messenger = SimpleNamespace(messages=[], close=lambda: None)
            vulkan_device._messenger.messages.append(said)
    """)
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(['*a complaint from the layer*'])


def test_a_module_holds_a_device_open_for_its_tests(pytester):
    result = run(pytester, """
        import pytest

        @pytest.fixture(scope='module')
        def device(open_vulkan_device):
            with open_vulkan_device(placement='discrete') as made:
                yield made

        SEEN = []

        def test_first(device):
            assert device.software
            SEEN.append(device)

        def test_second(device):
            assert device is SEEN[0]
    """)
    result.assert_outcomes(passed=2)


def test_a_device_the_machine_cannot_give_is_a_skip_with_the_reason(pytester):
    result = run(pytester, """
        from OpenGLContext.testing import glcontext

        def test_asks(open_vulkan_device, monkeypatch):
            monkeypatch.setattr(glcontext, 'vulkan_unavailable', lambda ray_tracing=False, prefer='': 'no %s device here' % prefer)
            with open_vulkan_device():
                raise AssertionError('not to run')
    """)
    result.assert_outcomes(skipped=1)
    result.stdout.fnmatch_lines(['*no software device here*'])
