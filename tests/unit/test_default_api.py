"""The API a context uses where nothing names one, and what it falls back to."""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys

import pytest

from OpenGLContext import context as context_module, renderoptions
from OpenGLContext.capture import read_back_buffer
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api, backend as render_backend
from OpenGLContext.render.device import APIUnavailable, DeviceUnavailable
from OpenGLContext.renderapi import contexts
from OpenGLContext.testing.glcontext import gl_available
from OpenGLContext.testing.scenes import scene_context
from OpenGLContext.video import commandline, recorder
from tests.unit.test_render_backend import no_open_activation


@pytest.fixture
def linux(monkeypatch, api_unnamed):
    monkeypatch.setattr(sys, 'platform', 'linux')
    monkeypatch.delenv('OPENGLCONTEXT_PROFILE', raising=False)
    renderoptions.reset_env_cache()
    contexts.forget_reports()


class Plain(context_module.Context):
    """A context that declares nothing."""


@pytest.mark.parametrize('platform,expected', [
    ('linux', 'vulkan'), ('win32', 'vulkan'), ('darwin', 'gl'), ('freebsd14', 'gl')])
def test_the_default_follows_the_platform(monkeypatch, api_unnamed, platform, expected):
    monkeypatch.setattr(sys, 'platform', platform)
    assert render_api.default_api() == expected
    assert str(ContextDefinition().api) == expected


def test_reading_the_field_does_not_name_an_api(linux):
    definition = ContextDefinition()
    assert str(definition.api) == 'vulkan'
    assert contexts.by_default(definition)


@pytest.mark.parametrize('definition', [
    {'api': 'vulkan'}, {'api': 'gl'}])
def test_a_named_api_is_not_the_default(linux, definition):
    assert not contexts.by_default(ContextDefinition(**definition))


def test_the_environment_names_it(linux, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_API', 'vulkan')
    renderoptions.reset_env_cache()
    assert not contexts.by_default(ContextDefinition())


def test_a_thread_with_no_context_gets_gl(linux):
    """Code holding a GL context of its own, with no engine context, draws with GL."""
    with no_open_activation():
        assert render_backend.current().api == 'gl'


class TestWhatImpliesGL:
    def test_nothing_leaves_the_default(self, linux):
        assert str(Plain.resolveDefinition().api) == 'vulkan'

    def test_the_compatibility_profile(self, linux):
        definition = Plain.resolveDefinition(profile='compatibility')
        assert str(definition.api) == 'gl'
        assert definition.profile == 'compatibility'

    def test_the_compatibility_profile_from_the_environment(self, linux, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_PROFILE', 'compatibility')
        renderoptions.reset_env_cache()
        definition = Plain.resolveDefinition()
        assert (str(definition.api), definition.profile) == ('gl', 'compatibility')

    def test_the_vrml97_passes(self, linux):
        assert str(Plain.resolveDefinition(renderer='vrml97').api) == 'gl'

    def test_a_class_that_draws_in_render(self, linux, caplog):
        class Draws(context_module.Context):
            def Render(self, mode=None):
                pass

        with caplog.at_level(logging.WARNING):
            assert str(Draws.resolveDefinition().api) == 'gl'
        assert "api = 'gl'" in caplog.text and 'Draws' in caplog.text

    def test_a_class_that_draws_in_render_and_names_vulkan(self, linux, caplog):
        class Draws(context_module.Context):
            api = 'vulkan'

            def Render(self, mode=None):
                pass

        with caplog.at_level(logging.WARNING):
            assert str(Draws.resolveDefinition().api) == 'vulkan'
        assert 'Render' in caplog.text

    def test_a_declaration_without_the_default(self, linux):
        class Shaders(context_module.Context):
            supportedAPIs = ('gl', 'gles')

        definition = Shaders.resolveDefinition()
        assert str(definition.api) == 'gl'

    def test_a_declaration_with_the_default_is_still_by_default(self, linux):
        class Both(context_module.Context):
            supportedAPIs = ('gl', 'vulkan')

        definition = Both.resolveDefinition()
        assert str(definition.api) == 'vulkan'
        assert contexts.by_default(definition)


class Opening(context_module.Context):
    """Records what would be opened, and refuses the APIs in ``refused``."""

    refused: dict = {}

    def openFor(self, definition, parent=None):
        self.tried.append(str(definition.api))
        if str(definition.api) in self.refused:
            raise self.refused[str(definition.api)]
        return True

    def discardWindowSystem(self):
        pass


def opened(monkeypatch, refused=(), unfit=None, **fields):
    monkeypatch.setattr(contexts, 'unfit_by_default', lambda api: unfit)
    context = Opening.__new__(Opening)
    context.tried = []
    context.refused = dict(refused)
    definition = Opening.resolveDefinition(**fields)
    context.openWindowSystem(definition)
    return context.tried, str(definition.api)


class TestFallback:
    def test_a_usable_default_is_kept(self, linux, monkeypatch):
        assert opened(monkeypatch) == (['vulkan'], 'vulkan')

    @pytest.mark.parametrize('failure', [
        DeviceUnavailable('no device'), APIUnavailable('no surface'),
        ImportError('No module named OpenGL.vk'), OSError('libvulkan.so.1')])
    def test_a_default_that_will_not_open(self, linux, monkeypatch, failure):
        assert opened(monkeypatch, refused={'vulkan': failure}) == (['vulkan', 'gl'], 'gl')

    def test_an_unfit_default_is_not_opened(self, linux, monkeypatch):
        assert opened(monkeypatch, unfit='a CPU rasteriser') == (['gl'], 'gl')

    def test_it_is_logged_once(self, linux, monkeypatch, caplog):
        with caplog.at_level(logging.WARNING):
            opened(monkeypatch, unfit='a CPU rasteriser')
            opened(monkeypatch, unfit='a CPU rasteriser')
        assert caplog.text.count('a CPU rasteriser') == 1
        assert 'OPENGLCONTEXT_API' in caplog.text

    def test_a_named_api_is_not_replaced(self, linux, monkeypatch):
        with pytest.raises(DeviceUnavailable):
            opened(monkeypatch, refused={'vulkan': DeviceUnavailable('none')}, api='vulkan')

    def test_a_named_api_is_not_asked_whether_it_is_fit(self, linux, monkeypatch):
        assert opened(monkeypatch, unfit='a CPU rasteriser', api='vulkan') == (['vulkan'], 'vulkan')

    def test_the_fallback_declared_by_the_application_comes_first(self, linux, monkeypatch):
        tried, api = opened(
            monkeypatch, refused={'vulkan': DeviceUnavailable('none')}, apiFallback=['webgpu'])
        assert (tried, api) == (['vulkan', 'webgpu'], 'webgpu')


class TestWindowSystem:
    """A default Vulkan context opens a window, on the toolkit a GL context would take."""

    @pytest.mark.parametrize('toolkit,expected', [('glfw', 'vulkan-glfw'), ('pygame', 'vulkan-pygame')])
    def test_the_toolkit_of_the_environment(self, linux, monkeypatch, toolkit, expected):
        monkeypatch.setenv('OPENGLCONTEXT_BACKEND', toolkit)
        renderoptions.reset_env_cache()
        assert Plain.chooseWindowSystem(ContextDefinition()) == expected

    def test_nothing_named_takes_a_window(self, linux, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
        monkeypatch.setattr(Plain, 'getWindowSystemPreference', classmethod(lambda cls: 'glfw'))
        renderoptions.reset_env_cache()
        assert Plain.chooseWindowSystem(ContextDefinition()) == 'vulkan-glfw'

    def test_named_vulkan_with_nothing_else_named_is_offscreen(self, linux, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
        renderoptions.reset_env_cache()
        assert Plain.chooseWindowSystem(ContextDefinition(api='vulkan')) == 'vulkan'

    def test_a_toolkit_vulkan_has_no_window_for(self, linux, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_BACKEND', 'glut')
        renderoptions.reset_env_cache()
        with pytest.raises(APIUnavailable):
            Plain.chooseWindowSystem(ContextDefinition())


class TestUnfit:
    def test_vulkan_answers_why(self, monkeypatch):
        from OpenGL import vk
        from OpenGLContext.backends.vulkan import adapters

        # either of these settles the answer before the loader is asked
        monkeypatch.delenv(adapters.ADAPTER_VARIABLE, raising=False)
        monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
        renderoptions.reset_env_cache()
        monkeypatch.setattr(vk, 'loader_available', lambda: False)
        assert 'loader' in render_api.for_api('vulkan').unfit_as_default()

    @pytest.mark.parametrize('adapter,refused', [('', True), ('software', False), ('lavapipe', False)])
    def test_a_cpu_rasteriser(self, monkeypatch, adapter, refused):
        from OpenGLContext.backends.vulkan import adapters

        monkeypatch.setattr(adapters, 'available_adapters', lambda: [('lavapipe', True)])
        monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
        monkeypatch.setenv(adapters.ADAPTER_VARIABLE, adapter)
        renderoptions.reset_env_cache()
        assert bool(render_api.for_api('vulkan').unfit_as_default()) is refused

    def test_a_software_gl_run(self, monkeypatch):
        from OpenGLContext.backends.vulkan import adapters

        monkeypatch.delenv(adapters.ADAPTER_VARIABLE, raising=False)
        monkeypatch.setenv('LIBGL_ALWAYS_SOFTWARE', '1')
        renderoptions.reset_env_cache()
        assert 'LIBGL_ALWAYS_SOFTWARE' in render_api.for_api('vulkan').unfit_as_default()

    def test_a_gpu_is_fit(self, monkeypatch):
        from OpenGLContext.backends.vulkan import adapters

        monkeypatch.setattr(adapters, 'available_adapters', lambda: [('a gpu', False), ('lavapipe', True)])
        monkeypatch.delenv(adapters.ADAPTER_VARIABLE, raising=False)
        monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
        renderoptions.reset_env_cache()
        assert render_api.for_api('vulkan').unfit_as_default() is None


def test_an_error_in_oninit_says_what_to_set():
    class Backend:
        api = 'vulkan'
        drives_current_context = False

    context = Plain.__new__(Plain)
    context.backend = Backend()

    def fail():
        raise RuntimeError('glGenBuffers')

    context.DoInit = fail
    context.initialised = False
    with pytest.raises(RuntimeError) as raised:
        context.completeInit()
    assert "api = 'gl'" in ''.join(getattr(raised.value, '__notes__', []))


@pytest.mark.gpu
def test_a_program_that_names_nothing_draws_on_vulkan(tmp_path):
    """A process of its own: a context with no API named opens a window and draws the scene."""
    reason = render_api.for_api('vulkan').unfit_as_default()
    if sys.platform not in render_api.VULKAN_PLATFORMS or reason:
        pytest.skip(reason or 'the default API here is gl')
    script = tmp_path / 'program.py'
    script.write_text(PROGRAM, encoding='utf-8')
    environment = renderoptions.clean_environment(OPENGLCONTEXT_BACKEND='glfw')
    done = subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, timeout=120, env=environment)
    assert done.returncode == 0, done.stderr
    assert 'vulkan VulkanGLFWWindowSystem red' in done.stdout, done.stdout + done.stderr


PROGRAM = '''
from OpenGLContext import testingcontext
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Material, Shape, sceneGraph


class Program(testingcontext.getInteractive()):
    def OnInit(self):
        self.sg = sceneGraph(children=[Shape(
            geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(1, 0, 0))))])


context = Program()
for _ in range(3):
    context.OnDraw(force=1)
red, green, blue = context.windowsystem.readFrame().reshape(-1, 3).max(axis=0)
print(context.backend.api, type(context.windowsystem).__name__, 'red' if red > 100 > green else (red, green, blue))
context.releaseWindow()
'''


@pytest.mark.parametrize('bake', ['bake_zone_lights', 'bake_mirror_probes', 'bake_probe_grid', 'capture_cubes'])
def test_a_bake_on_a_context_with_no_gl_says_what_to_set(bake):
    """The bakes draw with the OpenGL flat pass, which a Vulkan context does not have."""
    from OpenGLContext.passes import lightmapcapture, mirrorprobecapture, probegridbake, zonebake

    functions = {
        'bake_zone_lights': (zonebake.bake_zone_lights, ()),
        'bake_mirror_probes': (mirrorprobecapture.bake_mirror_probes, ([(0, 0, 0)],)),
        'bake_probe_grid': (probegridbake.bake_probe_grid, (None,)),
        'capture_cubes': (lightmapcapture.capture_cubes, ([(0, 0, 0)],)),
    }

    class Backend:
        api = 'vulkan'
        drives_current_context = False

    class Context:
        backend = Backend()

        def OnDraw(self, force=1):
            pass

    function, arguments = functions[bake]
    with no_open_activation(), pytest.raises(RuntimeError, match="api = 'gl'"):
        function(Context(), *arguments)


class Declares(context_module.Context):
    api = 'vulkan'


@pytest.mark.parametrize('base,expected', [(None, 'gl'), (Declares, 'vulkan')])
def test_scene_context_is_gl_unless_something_names_an_api(api_unnamed, base, expected):
    """A scene a test draws is read back through desktop GL, as ``hidden_window`` is."""
    if not gl_available():
        pytest.skip('no GL target available')
    with scene_context([], base=base) as context:
        assert context.backend.api == expected


def test_the_frame_is_read_back_with_no_context_named_from_the_one_drawing_it():
    """A program that captures in ``presentFrame`` names no context; on a device API the one drawing answers."""
    reason = render_api.for_api('vulkan').unfit_as_default()
    if reason:
        pytest.skip(reason)
    from OpenGLContext import testingcontext

    class Reads(testingcontext.getInteractive()):
        frames: list = []

        def presentFrame(self):
            self.frames.append(read_back_buffer()[0].shape)
            return super().presentFrame()

    with scene_context([], size=(48, 32), base=Reads, api='vulkan') as context:
        context.OnDraw(force=1)
    assert Reads.frames[-1] == (32, 48, 3)


class TestRecording:
    """The video recorder reads the frame through desktop GL."""

    @pytest.fixture(autouse=True)
    def environment_restored(self):
        """``require_recording`` sets a variable of the process."""
        with renderoptions.scoped_env({'OPENGLCONTEXT_API': None}):
            yield

    def test_a_program_that_records_and_names_no_api_draws_with_gl(self, linux, monkeypatch):
        monkeypatch.setattr(recorder, 'load_encoder_api', lambda: None)
        request = commandline.RecordingRequest(path='a.mp4')
        assert commandline.require_recording(argparse.ArgumentParser(), request) is request
        assert render_api.environment_api() == 'gl'

    def test_a_program_that_does_not_record_keeps_the_default(self, linux):
        commandline.require_recording(argparse.ArgumentParser(), None)
        assert render_api.environment_api() == ''

    def test_a_named_api_is_kept(self, linux, monkeypatch):
        monkeypatch.setattr(recorder, 'load_encoder_api', lambda: None)
        renderoptions.set_env('OPENGLCONTEXT_API', 'vulkan')
        commandline.require_recording(argparse.ArgumentParser(), commandline.RecordingRequest(path='a.mp4'))
        assert render_api.environment_api() == 'vulkan'

    def test_a_context_with_no_gl_says_what_to_set(self):
        class Device(recorder.RecordingMixin):
            class backend:
                api = 'vulkan'
                drives_current_context = False

        with pytest.raises(recorder.RecordingUnavailable, match="api = 'gl'"):
            Device().setupRecording('a.mp4')
        Device().setupRecording(None)
