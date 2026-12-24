"""Which graphics API the script suite runs the demo scripts on."""

import sys

import pytest

from OpenGLContext.testing import gl_env
from OpenGLContext.testing.paths import tests_root

# test_all_scripts stays in the tests root, beside the demos it runs.
sys.path.insert(0, str(tests_root(__file__)))
import test_all_scripts as tas


@pytest.fixture
def run_api(monkeypatch):
    """Say what ``OPENGLCONTEXT_API`` the run settled on; None for a run that named none."""
    def settle(api):
        monkeypatch.delitem(gl_env._RUN, 'OPENGLCONTEXT_API', raising=False)  # noqa: SLF001 the run's own record
        if api is not None:
            monkeypatch.setitem(gl_env._RUN, 'OPENGLCONTEXT_API', api)  # noqa: SLF001 the run's own record
    return settle


def test_a_run_that_names_no_api_leaves_scripts_on_the_default(api_unnamed, run_api):
    run_api(None)
    assert 'OPENGLCONTEXT_API' not in tas._subprocess_env()  # noqa: SLF001 the environment a script is launched in


@pytest.mark.parametrize('api', ['gl', 'gles', 'vulkan'])
def test_a_run_pinned_to_an_api_runs_scripts_on_it(run_api, api):
    run_api(api)
    assert tas._subprocess_env()['OPENGLCONTEXT_API'] == api  # noqa: SLF001 the environment a script is launched in
