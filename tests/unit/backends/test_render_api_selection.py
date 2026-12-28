"""Which window system serves an API, and how a context finds the one for its API.

A window system class says which graphics APIs it makes contexts for
(``WindowSystem.apis``).  :func:`OpenGLContext.windowsystem.choose` takes the API
and passes over a window system that does not serve it; a context built from a
registered fourth API opens on that API's window system and draws through that
API's backend.  No GPU is involved: the fourth API is
``tests/helpers/fake_render_api.py``.
"""
import pytest

from OpenGLContext import renderoptions, windowsystem
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.windowsystem import WindowSystemUnavailable, choose
from OpenGLContext.windowsystem.base import WindowSystem
from tests.helpers import fake_render_api


def system(*apis, offscreen=False):
    """A window system class, as ``choose`` is told about one."""
    return type('Made', (), {'apis': frozenset(apis), 'offscreen': offscreen})


SYSTEMS = {
    'glut': system('gl'),
    'glfw': system('gl', 'gles'),
    'egl': system('gl', 'gles', offscreen=True),
    'webgpu': system('webgpu', offscreen=True),
    'webgpu-glfw': system('webgpu'),
}
REGISTERED = tuple(SYSTEMS)


def importable(*names):
    return lambda name: None if name in names else ImportError('No module named %r' % (name,))


def pick(requested='', api='gl', probe=None, **named):
    return choose(requested, api=api, systems=SYSTEMS.__getitem__, registered=REGISTERED,
                  probe=probe or importable(*REGISTERED), **named)


class TestWhatAWindowSystemMakes:
    def test_a_window_system_makes_desktop_contexts_unless_it_says_otherwise(self):
        assert WindowSystem.apis == frozenset(['gl'])

    def test_glfw_and_egl_make_es_contexts_too(self):
        pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
        from OpenGLContext.windowsystem.egl import EGLWindowSystem
        from OpenGLContext.windowsystem.glfw import GLFWWindowSystem

        assert GLFWWindowSystem.apis == frozenset(['gl', 'gles'])
        assert EGLWindowSystem.apis == frozenset(['gl', 'gles'])

    def test_the_webgpu_window_systems_make_webgpu_contexts_only(self):
        from OpenGLContext.windowsystem.webgpu import WebGPUWindowSystem
        from OpenGLContext.windowsystem.webgpuwindow import WebGPUGLFWWindowSystem

        assert WebGPUWindowSystem.apis == frozenset(['webgpu'])
        assert WebGPUGLFWWindowSystem.apis == frozenset(['webgpu'])


class TestChoosingForAnApi:
    def test_an_empty_request_passes_over_a_system_that_does_not_make_the_api(self):
        assert pick(api='gles') == 'glfw'
        assert pick(api='gl', probe=importable('glut')) == 'glut'
        with pytest.raises(WindowSystemUnavailable):
            pick(api='gles', probe=importable('glut'))

    def test_the_first_of_the_platform_order_that_serves_wins(self):
        assert pick(api='gl') == 'glfw'

    def test_nothing_serving_the_api_is_an_error_naming_it(self):
        with pytest.raises(WindowSystemUnavailable, match="gles"):
            pick(api='gles', probe=importable('glut'))

    def test_an_offscreen_system_is_never_the_fallback(self):
        with pytest.raises(WindowSystemUnavailable, match='egl'):
            pick(api='gl', probe=importable('egl'))

    def test_a_webgpu_system_is_not_a_gl_window(self):
        with pytest.raises(WindowSystemUnavailable):
            pick(api='gl', probe=importable('webgpu', 'webgpu-glfw'))

    def test_a_named_system_that_does_not_make_the_api_says_which_do(self):
        with pytest.raises(WindowSystemUnavailable) as raised:
            pick('glut', api='gles')
        message = str(raised.value)
        assert "'glut'" in message and "'gles'" in message
        assert 'egl, glfw' in message

    def test_the_environment_is_held_to_it_too(self):
        with pytest.raises(WindowSystemUnavailable, match="'glut'.*'gles'"):
            pick('', api='gles', environment='glut')

    def test_a_preference_that_does_not_make_the_api_gives_way(self, caplog):
        assert pick('', api='gles', preference='glut') == 'glfw'
        assert 'glut' in caplog.text

    def test_a_request_with_no_api_asks_nothing_of_the_system(self):
        assert choose('glut', registered=REGISTERED, probe=importable(*REGISTERED)) == 'glut'


class TestAGraphicsApiNamedAsAWindowSystem:
    def test_the_error_says_it_is_an_api(self):
        with pytest.raises(WindowSystemUnavailable) as raised:
            pick('gles')
        assert 'OPENGLCONTEXT_API' in str(raised.value)
        assert 'ContextDefinition.api' in str(raised.value)

    def test_a_name_that_is_neither_gets_no_such_hint(self):
        with pytest.raises(WindowSystemUnavailable) as raised:
            pick('no-such-toolkit')
        assert 'OPENGLCONTEXT_API' not in str(raised.value)


class TestTheWindowSystemOfAWebGPUContext:
    def test_a_context_that_names_nothing_opens_the_offscreen_one(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
        assert Context.chooseWindowSystem(Context.resolveDefinition(api='webgpu')) == 'webgpu'

    def test_a_toolkit_the_definition_names_becomes_its_webgpu_window_system(self):
        definition = Context.resolveDefinition(api='webgpu', windowsystem='glfw')
        assert Context.chooseWindowSystem(definition) == 'webgpu-glfw'

    def test_a_windowless_gl_default_a_context_class_pinned_gives_way(self):
        pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
        from OpenGLContext.eglcontext import EGLContext

        assert EGLContext.chooseWindowSystem(EGLContext.resolveDefinition(api='webgpu')) == 'webgpu'

    def test_the_environment_names_a_toolkit_and_gets_the_same(self, monkeypatch):
        """``OPENGLCONTEXT_BACKEND=glfw`` is read where the definition names nothing."""
        monkeypatch.setenv('OPENGLCONTEXT_BACKEND', 'glfw')
        assert Context.chooseWindowSystem(Context.resolveDefinition(api='webgpu')) == 'webgpu-glfw'

    def test_the_field_outranks_the_environment(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_BACKEND', 'glfw')
        definition = Context.resolveDefinition(api='webgpu', windowsystem='webgpu')
        assert Context.chooseWindowSystem(definition) == 'webgpu'

    def test_a_toolkit_that_cannot_make_it_is_refused_naming_both(self):
        definition = Context.resolveDefinition(api='webgpu', windowsystem='glut')
        with pytest.raises(WindowSystemUnavailable, match="'glut'.*'webgpu'"):
            Context.chooseWindowSystem(definition)

    def test_the_definition_is_left_as_it_was_given(self):
        assert Context.resolveDefinition(api='webgpu').windowsystem == ''


class TestAFourthApi:
    """An API registered by a package, with a window system of its own, makes a context."""

    @pytest.fixture
    def fourth(self):
        with fake_render_api.registered():
            yield

    def test_its_name_is_a_valid_definition_value(self, fourth):
        assert ContextDefinition(api='fake4').api == 'fake4'
        assert Context.resolveDefinition(api='fake4').api == 'fake4'

    def test_it_is_refused_a_compatibility_profile_like_any_other_core_only_api(self, fourth):
        assert Context.resolveDefinition(api='fake4').profile == 'core'

    def test_a_context_opens_on_its_window_system_and_holds_its_backend(self, fourth):
        context = Context(definition=ContextDefinition(api='fake4', windowsystem='fake4', size=(16, 16)))
        try:
            assert context.backend is render_api.for_api('fake4')
            assert context.windowsystem.name == 'fake4'
            assert context.drawingPass() is None
            assert context.drawingPass() is None
            with pytest.raises(DeviceUnavailable, match='fake4'):
                context.capabilities  # noqa: B018 the property raises
        finally:
            context.windowsystem.release()
            context.activation.close()

    def test_the_context_is_drawn_by_the_pass_its_backend_gives(self, fourth):
        from OpenGLContext.passes import renderpass

        context = Context(definition=ContextDefinition(api='fake4', windowsystem='fake4', size=(16, 16)))
        try:
            drawn = renderpass.defaultRenderPasses(context)
            held = context.backend.drawing_pass(context, create=False)
            assert held is drawn and held.frames == 1
            assert context.drawingPass() is held
        finally:
            context.windowsystem.release()
            context.activation.close()

    def test_a_window_system_that_does_not_make_it_is_refused(self, fourth):
        definition = ContextDefinition(api='fake4', windowsystem='glfw')
        with pytest.raises(WindowSystemUnavailable, match="'glfw'.*'fake4'"):
            Context(definition=definition)

    def test_the_environment_can_name_it(self, fourth, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'fake4')
        renderoptions.reset_env_cache()
        assert render_api.default_api() == 'fake4'
        assert ContextDefinition().api == 'fake4'

    def test_a_context_class_has_no_backend_hook_to_override(self):
        """The backend is the registry's answer for the settled definition."""
        assert not hasattr(Context, 'chooseBackend')


def test_the_registered_set_is_back_after_the_fourth_api_leaves():
    assert 'fake4' not in render_api.names()
    assert 'fake4' not in windowsystem.registered()
