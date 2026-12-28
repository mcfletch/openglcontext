"""``--api {gl,gles,webgpu}``: the command-line choice of graphics API.

The option is declared once, in :mod:`OpenGLContext.apioption`, and the commands
that open a window take it from there. The parsing and the definition fields are
checked first; each API then draws a frame through ``oglc-view --capture``.
"""
import argparse

import numpy as np
import pytest

from OpenGLContext import apioption, renderoptions
from OpenGLContext.render import api as render_api
from OpenGLContext.testing.gl_env import import_unconfigured
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.paths import tests_root
from tests.helpers.viewcapture import view_command, run_child, read_frame

view = import_unconfigured('OpenGLContext.bin.view')

WRLS = str(tests_root(__file__) / 'wrls')
MODEL = WRLS + '/instanced_lattice.gltf'


@pytest.fixture
def no_api_in_the_environment(monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
    renderoptions.reset_env_cache()
    yield
    renderoptions.reset_env_cache()


class TestTheSharedOption:
    def parser(self):
        parser = argparse.ArgumentParser()
        apioption.add_api_argument(parser)
        return parser

    @pytest.mark.parametrize('api', ['gl', 'gles', 'webgpu'])
    def test_each_api_is_accepted(self, api):
        assert self.parser().parse_args(['--api', api]).api == api

    def test_an_api_nobody_passed_is_none(self):
        assert self.parser().parse_args([]).api is None

    def test_an_unknown_api_is_refused(self, capsys):
        with pytest.raises(SystemExit):
            self.parser().parse_args(['--api', 'metal'])
        assert 'gles' in capsys.readouterr().err

    def test_the_help_names_the_environment_variable_and_the_extra(self):
        text = self.parser().format_help()
        assert 'OPENGLCONTEXT_API' in text
        assert 'OpenGLContext[webgpu]' in text


class TestDefinitionFields:
    def test_no_api_and_no_environment_leaves_the_definition_alone(self, no_api_in_the_environment):
        assert apioption.definition_fields(None) == {}

    def test_the_environment_names_the_api_where_the_option_does_not(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        renderoptions.reset_env_cache()
        try:
            assert apioption.definition_fields(None) == {'api': 'gles'}
        finally:
            renderoptions.reset_env_cache()

    def test_gles_names_only_the_api(self):
        assert apioption.definition_fields('gles') == {'api': 'gles'}

    def test_webgpu_in_a_window_presents_through_glfw(self):
        assert apioption.definition_fields('webgpu') == {'api': 'webgpu', 'windowsystem': 'glfw'}

    def test_webgpu_with_no_window_names_its_offscreen_window_system(self):
        assert apioption.definition_fields('webgpu', windowed=False) == {
            'api': 'webgpu', 'windowsystem': 'webgpu'}

    def test_a_webgpu_window_resolves_to_the_glfw_presenting_window_system(self):
        from OpenGLContext.context import Context

        definition = Context.resolveDefinition(**apioption.definition_fields('webgpu'))
        assert definition.api == 'webgpu'
        assert Context.chooseWindowSystem(definition) == 'webgpu-glfw'

    def test_applying_an_api_sets_it_for_the_threads_with_no_context(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        apioption.apply_api('gles')
        try:
            assert render_api.default_api() == 'gles'
        finally:
            monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
            renderoptions.reset_env_cache()

    def test_applying_none_changes_nothing(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        apioption.apply_api(None)
        import os
        assert os.environ['OPENGLCONTEXT_API'] == 'gles'


class TestTheViewerTakesIt:
    def test_the_api_lands_in_the_options(self):
        assert view.parse_args([MODEL, '--api', 'gles']).api == 'gles'

    def test_an_api_nobody_passed_is_the_dataclass_default(self):
        assert view.parse_args([MODEL]).api is None

    def test_the_window_names_the_api(self):
        options = view.parse_args([MODEL, '--api', 'gles', '--size', '640x480'])
        assert options.window() == {
            'size': (640, 480), 'sizeInPixels': True, 'fullscreen': False, 'api': 'gles'}

    def test_a_webgpu_window_is_the_glfw_presenting_one(self):
        options = view.parse_args([MODEL, '--api', 'webgpu', '--size', '640x480'])
        assert options.window()['windowsystem'] == 'glfw'

    def test_a_webgpu_capture_is_drawn_with_no_window(self):
        options = view.parse_args(
            [MODEL, '--api', 'webgpu', '--size', '64x48', '--capture', 'x.png'])
        assert options.window() == {'size': (64, 48), 'api': 'webgpu', 'windowsystem': 'webgpu'}

    @pytest.mark.usefixtures('api_unnamed')
    def test_without_the_option_the_window_is_what_it_was(self):
        options = view.parse_args([MODEL, '--size', '640x480'])
        assert options.window() == {'size': (640, 480), 'sizeInPixels': True, 'fullscreen': False}

    def test_the_options_reach_the_context(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(view, 'apply_render_env', lambda _options: None)
        monkeypatch.setattr(view.TestContext, 'ContextMainLoop',
                            classmethod(lambda _cls, **window: seen.update(window)))
        view.main([MODEL, '--api', 'gles', '--size', '640x480'])
        assert seen == {'size': (640, 480), 'sizeInPixels': True, 'fullscreen': False, 'api': 'gles'}

    def test_the_render_environment_carries_it_to_every_thread(self, monkeypatch):
        from OpenGLContext.viewer.environment import apply_render_env

        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        try:
            apply_render_env(view.parse_args([MODEL, '--api', 'gles']))
            assert render_api.default_api() == 'gles'
        finally:
            monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
            renderoptions.reset_env_cache()


class TestTheDemosTakeIt:
    @pytest.mark.parametrize('module', ['x3d_demo', 'lod_demo', 'mirrors_demo', 'terrain_view'])
    def test_the_demo_parses_it(self, module):
        import importlib

        demo = importlib.import_module('OpenGLContext.bin.' + module)
        parser = demo.build_parser()
        assert parser.parse_args(['--api', 'gles']).api == 'gles'
        assert parser.parse_args([]).api is None


@pytest.mark.parametrize('api', ['gl', 'gles', 'webgpu'])
def test_oglc_view_captures_a_picture_through_each_api(api, tmp_path):
    refused = api_unavailable(api)
    if refused:
        pytest.skip(refused)
    out = tmp_path / ('%s.png' % api)
    result = run_child(view_command(
        [MODEL, '--api', api, '--size', '96x72', '--capture', out]))
    assert 'CAPTURE_STATS' in result.stdout
    assert ' api=%s' % api in result.stdout
    frame = read_frame(str(out))
    assert frame.shape == (72, 96, 3)
    assert len(np.unique(frame.reshape(-1, 3), axis=0)) > 8
