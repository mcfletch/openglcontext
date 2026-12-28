"""``needs_api`` skips a test where an API it names cannot be had, and leaves it running where it can."""

import textwrap

from tests.unit.test_plugin_unavailable_skip import run_pytest

#: An inner conftest under which WebGPU cannot be had, so the answer does not depend on the machine.
NO_WEBGPU = '''
    from OpenGLContext.testing import glcontext

    def answered(api, profile='core', *, software=False):
        return 'no %s here (software=%s)' % (api, software) if api == 'webgpu' else None

    glcontext.api_unavailable = answered
    glcontext.webgpu_unavailable = lambda prefer='': 'no webgpu adapter %s here' % prefer
    glcontext.vulkan_unavailable = lambda ray_tracing=False, prefer='': None
'''


def inner(tmp_path, body):
    (tmp_path / 'conftest.py').write_text(textwrap.dedent(NO_WEBGPU))
    return run_pytest(tmp_path, body)


def test_a_missing_api_skips_the_test_with_the_reason_and_its_fixtures_are_not_made(tmp_path):
    result = inner(tmp_path, '''
        import pytest

        @pytest.fixture(scope='module')
        def made():
            raise RuntimeError('a fixture of a skipped test')

        @pytest.mark.needs_api('gl', 'webgpu', software=True)
        def test_draws_both(made):
            raise AssertionError('not to run')
    ''')
    assert '1 skipped' in result.stdout, result.stdout + result.stderr
    assert 'test_inner.py' in result.stdout
    assert 'no webgpu here (software=True)' in result.stdout


def test_an_api_that_is_there_runs_the_test(tmp_path):
    result = inner(tmp_path, '''
        import pytest

        @pytest.mark.needs_api('gl')
        def test_draws():
            pass

        @pytest.mark.needs_api('vulkan', prefer='software')
        def test_draws_vulkan():
            pass
    ''')
    assert '2 passed' in result.stdout, result.stdout + result.stderr


def test_a_preferred_adapter_is_asked_about(tmp_path):
    result = inner(tmp_path, '''
        import pytest

        pytestmark = pytest.mark.needs_api('webgpu', prefer='software')

        def test_draws():
            pass
    ''')
    assert 'no webgpu adapter software here' in result.stdout, result.stdout + result.stderr


def test_validation_is_on_for_the_test_and_put_back(tmp_path):
    result = inner(tmp_path, '''
        import os
        import pytest

        @pytest.mark.needs_api('vulkan', validation=True)
        def test_validated():
            assert os.environ['OPENGLCONTEXT_VULKAN_VALIDATION'] == '1'

        def test_afterwards():
            assert os.environ.get('OPENGLCONTEXT_VULKAN_VALIDATION') is None
    ''')
    assert '2 passed' in result.stdout, result.stdout + result.stderr
