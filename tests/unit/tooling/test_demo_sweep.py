"""scripts/demo_sweep.py times each demo command on each graphics API"""
import importlib
import importlib.util
import tomllib
import types

import pytest

from OpenGLContext.testing.paths import tests_root

ROOT = tests_root(__file__).parent
spec = importlib.util.spec_from_file_location('demo_sweep', ROOT / 'scripts' / 'demo_sweep.py')
demo_sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo_sweep)

#: The commands with nothing to sweep: they take a file, compare pictures or draw no window; ``oglc-x3d-sound-stress`` measures the audio engine.
NOT_DEMOS = {'oglc-x3d-sound-stress', 'oglc-test', 'oglc-view', 'oglc-gltf-regression', 'oglc-x3d-regression', 'oglc-regression-status',
             'oglc-character-sheet', 'oglc-gait', 'oglc-deb'}


def test_every_demo_command_of_the_engine_is_swept():
    commands = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['scripts']
    wanted = {target.split(':')[0] for name, target in commands.items() if name not in NOT_DEMOS}
    assert {command[0] for command in demo_sweep.DEMOS.values()} == wanted


def test_every_demo_module_has_a_main():
    for module, *_arguments in demo_sweep.DEMOS.values():
        assert callable(importlib.import_module(module).main), module


@pytest.mark.parametrize('mode, api, backend', [('gl', 'gl', 'egl'), ('gles', 'gles', 'egl'), ('vulkan', 'vulkan', 'offscreen'),
                                                ('rays', 'vulkan', 'offscreen'), ('webgpu', 'webgpu', 'offscreen')])
def test_a_mode_is_an_api_offscreen(mode, api, backend):
    found = demo_sweep.environment({'DISPLAY': ':0', 'HOME': '/h'}, mode, system='linux')
    assert (found['OPENGLCONTEXT_API'], found['OPENGLCONTEXT_BACKEND'], found['HOME']) == (api, backend, '/h')
    assert 'DISPLAY' not in found
    assert (found.get('OPENGLCONTEXT_SHADOW_METHOD') == 'rays') == (mode == 'rays')


def test_a_mode_that_is_none_of_them_is_refused():
    with pytest.raises(ValueError, match='metal'):
        demo_sweep.environment({}, 'metal')


def test_a_demo_that_takes_its_api_as_an_option_is_given_it():
    command = ('fog.main', '--api', '{api}')
    assert [demo_sweep.command_for(command, mode)[-1] for mode in ('gl', 'gles', 'vulkan', 'rays')] == ['gl', 'gles', 'vulkan', 'vulkan']


def test_a_demo_is_named_on_the_command_line():
    assert demo_sweep.parse_demo('forest=some.module --trees 5') == ('forest', ('some.module', '--trees', '5'))
    with pytest.raises(Exception, match='NAME=MODULE'):
        demo_sweep.parse_demo('some.module')


def test_timing_starts_once_the_loads_are_done_and_the_scene_has_settled():
    timer = demo_sweep.FrameTimer(settle=2.0, seconds=1.0)
    assert [timer.before(now, loading) for now, loading in ((0.0, True), (3.0, True), (4.0, False), (5.9, False))] == [False] * 4
    assert not timer.after(5.95)
    assert timer.before(6.0, False)
    assert [timer.after(6.0 + 0.25 * number) for number in range(1, 7)] == [False] * 4 + [True, True]
    assert timer.rate(7.5) == {'fps': 4.0, 'ms': 250.0, 'frames': 6}


def test_a_load_that_never_ends_does_not_hold_the_timing_for_good():
    timer = demo_sweep.FrameTimer(settle=0.0, seconds=1.0, patience=10.0)
    assert [timer.before(now, True) for now in (0.0, 9.0, 11.0)] == [False, False, True]


def test_the_table_marks_a_blank_picture_a_failure_and_logged_errors():
    text = demo_sweep.table([
        {'demo': 'lod', 'mode': 'gl', 'fps': 60.2, 'spread': 5.0, 'errors': 0},
        {'demo': 'lod', 'mode': 'rays', 'fps': 30.0, 'spread': 5.0, 'errors': 2, 'logged': ['a node could not be drawn']},
        {'demo': 'ui', 'mode': 'gl', 'fps': 90.0, 'spread': 0.0, 'errors': 0},
        {'demo': 'ui', 'mode': 'rays', 'error': 'exit status 1: ValueError'},
    ])
    rows = [line.split() for line in text.splitlines()]
    assert rows[:3] == [['demo', 'gl', 'rays'], ['lod', '60', '30!'], ['ui', 'blank', 'FAILED']]
    assert 'lod on rays: a node could not be drawn' in text and 'ui on rays: exit status 1: ValueError' in text


@pytest.mark.parametrize('gl, device, api', [
    (True, 'Radeon 8060S 4.6 (Core Profile) Mesa 25.2', 'gl'), (True, 'Radeon 8060S OpenGL ES 3.2 Mesa 25.2', 'gles'),
    (False, 'Radeon 8060S (RADV GFX1151) (Vulkan 1.4.318)', 'vulkan'), (False, 'llvmpipe (WebGPU on Vulkan)', 'webgpu')])
def test_the_api_a_context_drew_with_is_read_from_its_device(gl, device, api):
    assert demo_sweep.drawn_with(gl, device) == api


def test_a_lost_device_and_the_validation_messages_are_faults():
    device = types.SimpleNamespace(lost='vkQueueSubmit2', messages=['VUID-1: wrong'])
    assert demo_sweep.device_faults(device) == ['device lost: vkQueueSubmit2', 'VUID-1: wrong']
    assert demo_sweep.device_faults(types.SimpleNamespace(lost=None, messages=[])) == []
    assert demo_sweep.device_faults(types.SimpleNamespace()) == []


def test_a_demo_that_draws_with_another_api_than_the_mode_has_no_frame_rate(monkeypatch, tmp_path):
    line = demo_sweep.RESULT + '{"fps": 60.0, "ms": 16.7, "frames": 9, "errors": 0, "logged": [], "spread": 9.0, "api": "vulkan"}'
    monkeypatch.setattr(demo_sweep.subprocess, 'run', lambda *a, **named: types.SimpleNamespace(stdout=line, returncode=0))
    options = demo_sweep.parser().parse_args(['run', '--out', str(tmp_path)])
    assert demo_sweep.run('fog', ('some.module',), 'rays', options)['fps'] == 60.0
    refused = demo_sweep.run('fog', ('some.module',), 'gl', options)
    assert refused['error'] == 'drew with vulkan: the demo chooses its own API' and 'fps' not in refused
