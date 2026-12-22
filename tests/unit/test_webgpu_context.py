"""``api='webgpu'`` as a choice on the definition, before any device is made."""

import pytest

from OpenGLContext import renderoptions
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.renderapi import contexts
from OpenGLContext.windowsystem import WindowSystemUnavailable


class TestTheDefinition:
    def test_webgpu_is_one_of_the_apis(self):
        assert 'webgpu' in render_api.names()

    def test_the_field_takes_it(self):
        assert ContextDefinition(api='webgpu').api == 'webgpu'

    def test_the_environment_names_it(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'webgpu')
        renderoptions.reset_env_cache()
        try:
            assert ContextDefinition().api == 'webgpu'
        finally:
            renderoptions.reset_env_cache()

    def test_an_unknown_api_names_the_registered_ones(self):
        with pytest.raises(ValueError, match='gl, gles, webgpu, vulkan'):
            Context.resolveDefinition(api='metal')


class TestWhatItCombinesWith:
    def test_it_asks_for_the_webgpu_window_system(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
        assert Context.chooseWindowSystem(Context.resolveDefinition(api='webgpu')) == 'webgpu'

    def test_it_replaces_an_offscreen_default_a_context_class_pinned(self):
        pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
        from OpenGLContext.eglcontext import EGLContext

        definition = EGLContext.resolveDefinition(api='webgpu')
        assert EGLContext.chooseWindowSystem(definition) == 'webgpu'

    def test_it_has_no_compatibility_profile(self):
        with pytest.raises(ValueError, match="api='webgpu'.*profile='compatibility'"):
            Context.resolveDefinition(api='webgpu', profile='compatibility')

    def test_it_settles_on_the_core_profile(self):
        assert Context.resolveDefinition(api='webgpu').profile == 'core'

    def test_a_named_window_system_that_cannot_make_it_is_refused(self):
        with pytest.raises(WindowSystemUnavailable, match="glut.*webgpu"):
            contexts.require_window_system('webgpu', 'glut')

    def test_the_webgpu_window_system_makes_it_and_only_it(self):
        assert contexts.require_window_system('webgpu', 'webgpu') is None
        with pytest.raises(WindowSystemUnavailable, match="webgpu.*gles"):
            contexts.require_window_system('gles', 'webgpu')
        with pytest.raises(WindowSystemUnavailable, match="webgpu.*'gl'"):
            contexts.require_window_system('gl', 'webgpu')

    def test_the_other_apis_are_unchanged(self):
        assert Context.resolveDefinition(api='gl').windowsystem in ('', 'egl', 'glfw')
