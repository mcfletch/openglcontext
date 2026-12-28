"""An OpenGL ES context is a choice on the definition, made by the window system.

``ContextDefinition.api`` is ``'gl'`` or ``'gles'``.  The pure rules are tested
first (which versions an ES request tries, what a definition may combine, which
window systems can make an ES context, the EGL attribute lists).  The live
cases make a real ES context on the EGL device and read back what the driver
reports.
"""

import pytest

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

from OpenGL import EGL

from OpenGLContext import plugins, renderoptions
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.render import contexts
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.windowsystem import WindowSystemUnavailable
from OpenGLContext.windowsystem import egl as eglwindowsystem


class TestVersionsToTry:
    @pytest.mark.parametrize(
        ('asked', 'tried'),
        [
            ((0, 0), [(3, 2), (3, 1), (3, 0)]),
            ((3, 3), [(3, 2), (3, 1), (3, 0)]),
            ((3, 2), [(3, 2), (3, 1), (3, 0)]),
            ((3, 1), [(3, 1), (3, 0)]),
            ((3, 0), [(3, 0)]),
            ((2, 0), [(3, 0)]),
        ],
    )
    def test_a_request_is_tried_from_the_highest_the_engine_can_use_downwards(
        self, asked, tried
    ):
        assert contexts.es_versions(asked) == tried


class TestTheDefinitionField:
    def test_the_api_is_the_platforms_default_unless_asked(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        renderoptions.reset_env_cache()
        assert ContextDefinition().api == render_api.platform_default()

    def test_the_environment_names_the_default(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        renderoptions.reset_env_cache()
        try:
            assert ContextDefinition().api == 'gles'
        finally:
            renderoptions.reset_env_cache()

    def test_the_field_outranks_the_environment(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        renderoptions.reset_env_cache()
        try:
            assert ContextDefinition(api='gl').api == 'gl'
        finally:
            renderoptions.reset_env_cache()

    def test_the_variable_travels_to_a_child_capture(self):
        assert 'OPENGLCONTEXT_API' in renderoptions.ENVIRONMENT

    def test_an_unknown_api_is_refused_by_name(self):
        with pytest.raises(ValueError, match="'metal'.*gl, gles"):
            Context.resolveDefinition(api='metal')


class TestWhatAnEsDefinitionMayCombine:
    def test_es_settles_on_the_core_profile(self):
        definition = Context.resolveDefinition(api='gles')
        assert definition.profile == 'core'

    def test_es_with_the_compatibility_profile_is_refused_naming_both_fields(self):
        with pytest.raises(ValueError, match="api='gles'.*profile='compatibility'"):
            Context.resolveDefinition(api='gles', profile='compatibility')

    def test_desktop_gl_still_takes_either_profile(self):
        assert Context.resolveDefinition(api='gl', profile='compatibility').profile == (
            'compatibility'
        )
        assert Context.resolveDefinition(api='gl').profile == 'core'

    @pytest.mark.parametrize('name', ['egl', 'glfw'])
    def test_a_window_system_that_makes_es_contexts_is_accepted(self, name):
        assert contexts.require_window_system('gles', name) is None

    def test_a_window_system_that_cannot_is_refused_naming_it_and_the_api(self):
        plugins.WindowSystem('gl-only', 'tests.helpers.fake_render_api.GLOnlyWindowSystem')
        try:
            with pytest.raises(WindowSystemUnavailable, match="'gl-only'.*'gles'.*egl, glfw"):
                contexts.require_window_system('gles', 'gl-only')
        finally:
            plugins.WindowSystem.registry.pop()

    def test_a_window_system_makes_desktop_contexts_unless_it_says_otherwise(self):
        plugins.WindowSystem('gl-only', 'tests.helpers.fake_render_api.GLOnlyWindowSystem')
        try:
            names = ('egl', 'glfw', 'gl-only')
            assert [contexts.require_window_system('gl', name) for name in names] == [None] * len(names)
        finally:
            plugins.WindowSystem.registry.pop()


def attribute(attributes, name):
    """The value following ``name`` in an EGL attribute list."""
    return attributes[attributes.index(name) + 1]


class TestEglAttributes:
    def test_a_desktop_config_asks_for_desktop_gl(self):
        attributes = eglwindowsystem.configAttributes()
        assert attribute(attributes, EGL.EGL_RENDERABLE_TYPE) == EGL.EGL_OPENGL_BIT

    def test_an_es_config_asks_for_es3(self):
        attributes = eglwindowsystem.configAttributes(api='gles')
        assert attribute(attributes, EGL.EGL_RENDERABLE_TYPE) == EGL.EGL_OPENGL_ES3_BIT

    def test_an_es_context_names_its_version_and_no_profile(self):
        attributes = eglwindowsystem.contextAttributes(api='gles', version=(3, 1))
        assert attributes == [
            EGL.EGL_CONTEXT_MAJOR_VERSION, 3,
            EGL.EGL_CONTEXT_MINOR_VERSION, 1,
            EGL.EGL_NONE,
        ]

    def test_a_definition_for_es_asks_for_the_highest_version_first(self):
        definition = ContextDefinition(api='gles')
        attributes = eglwindowsystem.definitionAttributes(definition)
        assert attribute(attributes, EGL.EGL_CONTEXT_MAJOR_VERSION) == 3
        assert attribute(attributes, EGL.EGL_CONTEXT_MINOR_VERSION) == 2

    def test_a_definition_for_es_can_name_a_lower_version(self):
        attributes = eglwindowsystem.definitionAttributes(
            ContextDefinition(api='gles', version=(3, 1))
        )
        assert attribute(attributes, EGL.EGL_CONTEXT_MINOR_VERSION) == 1


def es_unavailable():
    """Why this machine cannot make an ES context, or None where it can."""
    from OpenGLContext.windowsystem.egl import EGLContextError, PbufferContext

    try:
        PbufferContext(width=8, height=8, api='gles').release()
    except EGLContextError as err:
        return 'no ES context on this device: %s' % (err,)
    return None


@pytest.fixture
def es_pbuffer():
    from OpenGLContext.windowsystem.egl import PbufferContext

    reason = es_unavailable()
    if reason:
        pytest.skip(reason)
    context = PbufferContext(width=32, height=32, api='gles')
    try:
        yield context
    finally:
        context.release()


class TestARealEsContext:
    def test_the_driver_reports_an_es_version(self, es_pbuffer):
        from OpenGL.GLES3 import GL_VERSION, glGetString

        text = glGetString(GL_VERSION).decode()
        assert text.startswith('OpenGL ES 3'), text

    def test_the_capability_model_reads_it_as_gles(self, es_pbuffer):
        from OpenGLContext.render import capabilities

        capabilities.reset_detected()
        caps = RenderCapabilities.detect()
        assert caps.detected
        assert caps.api == 'gles'
        assert caps.version >= (3, 0)
        assert caps.has('immutable_storage')
        assert not caps.has('polygon_mode')

    def test_a_framebuffer_clears_and_reads_back(self, es_pbuffer):
        from OpenGL.GLES3 import (
            GL_COLOR_ATTACHMENT0, GL_COLOR_BUFFER_BIT, GL_FRAMEBUFFER,
            GL_FRAMEBUFFER_COMPLETE, GL_RGBA, GL_RGBA8, GL_TEXTURE_2D,
            GL_UNSIGNED_BYTE, glBindFramebuffer, glBindTexture, glCheckFramebufferStatus,
            glClear, glClearColor, glFramebufferTexture2D, glGenFramebuffers,
            glGenTextures, glReadPixels, glTexStorage2D,
        )

        texture = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, texture)
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, 4, 4)
        framebuffer = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, framebuffer)
        glFramebufferTexture2D(
            GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0
        )
        assert glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE
        glClearColor(1.0, 0.0, 0.0, 1.0)
        glClear(GL_COLOR_BUFFER_BIT)
        pixel = bytes(glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE))
        assert pixel == b'\xff\x00\x00\xff'


class TestTheTestHarnessMakesEsContexts:
    def test_hidden_window_for_es_is_an_es_context(self, es_pbuffer):
        from OpenGL.GLES3 import GL_VERSION, glGetString
        from OpenGLContext.testing.glcontext import hidden_window

        es_pbuffer.release()
        with hidden_window('es', size=(16, 16), api='gles'):
            assert glGetString(GL_VERSION).startswith(b'OpenGL ES 3')

    def test_the_es_fixture_gives_a_current_es_context(self, es_context):
        from OpenGL.GLES3 import GL_VERSION, glGetString

        assert glGetString(GL_VERSION).startswith(b'OpenGL ES 3')


class TestGlfwHints:
    """The hints GLFW is given for the context, which a window-less run can check."""

    glfw = pytest.importorskip('glfw')

    def hints(self, **named):
        from OpenGLContext.windowsystem import glfw as glfwwindowsystem

        return glfwwindowsystem.contextHints(
            Context.resolveDefinition(**named), named.get('_version'))

    def test_an_es_context_asks_glfw_for_es_through_egl_and_names_no_profile(self):
        glfw = self.glfw
        hints = dict(self.hints(api='gles'))
        assert hints[glfw.CLIENT_API] == glfw.OPENGL_ES_API
        assert hints[glfw.CONTEXT_CREATION_API] == glfw.EGL_CONTEXT_API
        assert (hints[glfw.CONTEXT_VERSION_MAJOR], hints[glfw.CONTEXT_VERSION_MINOR]) == (3, 2)
        assert glfw.OPENGL_PROFILE not in hints
        assert glfw.OPENGL_FORWARD_COMPAT not in hints

    def test_an_es_context_can_be_asked_for_a_version_below_the_highest(self):
        from OpenGLContext.windowsystem import glfw as glfwwindowsystem

        glfw = self.glfw
        hints = dict(glfwwindowsystem.contextHints(
            Context.resolveDefinition(api='gles'), (3, 0)))
        assert (hints[glfw.CONTEXT_VERSION_MAJOR], hints[glfw.CONTEXT_VERSION_MINOR]) == (3, 0)

    def test_a_desktop_core_context_is_asked_for_as_before(self):
        glfw = self.glfw
        hints = dict(self.hints(api='gl'))
        assert hints[glfw.OPENGL_PROFILE] == glfw.OPENGL_CORE_PROFILE
        assert hints[glfw.OPENGL_FORWARD_COMPAT] == glfw.TRUE
        assert (hints[glfw.CONTEXT_VERSION_MAJOR], hints[glfw.CONTEXT_VERSION_MINOR]) == (3, 3)
        assert glfw.CLIENT_API not in hints

    def test_a_desktop_compatibility_context_names_that_profile(self):
        glfw = self.glfw
        hints = dict(self.hints(api='gl', profile='compatibility', version=(3, 3)))
        assert hints[glfw.OPENGL_PROFILE] == glfw.OPENGL_COMPAT_PROFILE
