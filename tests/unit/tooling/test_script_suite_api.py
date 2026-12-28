"""Which graphics API the script suite runs the demo scripts on."""


import pytest

from OpenGLContext.testing import gl_env, renderregression

from tests.helpers import script_suite as tas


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


def test_a_ray_traced_script_has_time_for_the_frames_its_light_settles_over(monkeypatch):
    """A ray traced run draws ``RAY_FRAMES`` frames more than the one its script's limit was set for."""
    monkeypatch.setattr(tas, 'RAY_TRACED', False)
    plain = tas.get_script_timeout('nurbsobject.py')
    assert plain == tas.SLOW_TIMEOUT
    monkeypatch.setattr(tas, 'RAY_TRACED', True)
    assert tas.get_script_timeout('nurbsobject.py') == plain + renderregression.RAY_FRAMES * tas.RAY_FRAME_SECONDS
