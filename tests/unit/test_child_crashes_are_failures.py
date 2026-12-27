"""A rendering child that crashes fails the test that started it.

Each module here draws in a child process. The child is replaced by one that
dies on SIGSEGV on a machine with a context, and the module's own set-up has to
report a failure: a skip is for a machine with no context.
"""

import subprocess

import pytest

from tests.unit import (
    test_event_injection_interactive,
    test_gltf_environment_sky_render,
    test_octahedral_impostor_gl,
    test_pick_delivery_interactive,
    test_shadow_rendering,
    test_tiles_terrain_render,
    test_tiles_vegetation_render,
    viewcapture,
)


def _crashed(command, *args, **named):
    return subprocess.CompletedProcess(command, -11, '', 'Fatal Python error: Segmentation fault')


@pytest.fixture
def crashing_child(monkeypatch):
    monkeypatch.setattr(viewcapture, 'gl_available', lambda: True)
    monkeypatch.setattr(subprocess, 'run', _crashed)


CAPTURES = {
    'shadows': lambda tmp_path: test_shadow_rendering._capture('on', str(tmp_path / 'on.png')),
    'environment sky': lambda tmp_path: test_gltf_environment_sky_render.capture(tmp_path, b'{}', 'sky'),
    'tiles terrain': test_tiles_terrain_render.test_terrain_demo_renders_non_blank,
    'tiles vegetation': test_tiles_vegetation_render.test_vegetation_renders_green_foliage,
}


@pytest.mark.parametrize('module', CAPTURES)
def test_a_crashed_capture_fails(module, tmp_path, crashing_child):
    with pytest.raises(pytest.fail.Exception, match='Segmentation fault'):
        CAPTURES[module](tmp_path)


def test_a_crashed_impostor_driver_fails(tmp_path_factory, crashing_child):
    fixture = test_octahedral_impostor_gl.seen.__wrapped__
    with pytest.raises(pytest.fail.Exception, match='Segmentation fault'):
        fixture(tmp_path_factory)


@pytest.mark.parametrize('test', [
    test_event_injection_interactive.test_injected_click_reaches_handler,
    test_pick_delivery_interactive.test_picked_click_reaches_an_on_demand_application,
])
def test_an_application_that_does_not_start_fails(test, monkeypatch):
    """The runner's report of a child that died before it opened its event socket."""
    monkeypatch.setattr('OpenGLContext.testing.glcontext.profile_unavailable', lambda profile: None)

    def did_not_start(*args, **named):
        return subprocess.CompletedProcess([], -11, '', 'Failed to connect to event socket: x.sock')

    def runner(*args, **named):
        done = did_not_start()
        done.timed_out = False
        return done

    with pytest.raises(AssertionError, match='Failed to connect'):
        test(runner)
