"""A test that raises GLUnavailable is skipped: the machine cannot give it what it asked for."""

from tests.helpers.plugin_unavailable_skip import run_pytest


def test_a_context_the_machine_cannot_give_is_a_skip_with_the_reason(tmp_path):
    result = run_pytest(tmp_path, '''
        from OpenGLContext.testing.glcontext import GLUnavailable

        def test_needs_a_compatibility_context():
            raise GLUnavailable('OpenGL ES has no compatibility profile')
    ''')
    assert '1 skipped' in result.stdout, result.stdout + result.stderr
    assert 'OpenGL ES has no compatibility profile' in result.stdout


def test_any_other_error_is_still_a_failure(tmp_path):
    result = run_pytest(tmp_path, '''
        def test_breaks():
            raise RuntimeError('a defect')
    ''')
    assert '1 failed' in result.stdout, result.stdout + result.stderr


def test_a_passing_test_still_passes(tmp_path):
    result = run_pytest(tmp_path, '''
        def test_fine():
            assert True
    ''')
    assert '1 passed' in result.stdout, result.stdout + result.stderr
