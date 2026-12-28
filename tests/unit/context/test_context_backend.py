"""A context holds the backend of its ``api`` and makes it the one its thread draws with."""

import pytest

from OpenGLContext import backends
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import scene_context


class TestChoosingTheBackend:
    @pytest.mark.parametrize('api', ['gl', 'gles', 'webgpu'])
    def test_each_api_of_a_definition_has_its_backend(self, api):
        backend = backends.for_api(str(ContextDefinition(api=api).api))
        assert backend.api == api
        assert backend is render_api.for_api(api)

    def test_the_webgpu_backend_names_no_driver_report(self):
        with pytest.raises(DeviceUnavailable, match='WebGPU'):
            backends.for_api('webgpu').read_driver()
        assert backends.for_api('webgpu').context_key() is None

    def test_the_webgpu_backend_is_not_a_call_style_backend(self):
        with render_backend.use(backends.for_api('webgpu')):
            with pytest.raises(DeviceUnavailable, match='webgpu'):
                render_backend.current_gl()

    def test_the_gl_family_backends_are_call_style_backends(self):
        for api in ('gl', 'gles'):
            with render_backend.use(backends.for_api(api)):
                assert render_backend.current_gl().api == api


def require(api):
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)


class TestAContext:
    @pytest.mark.parametrize('api', ['gl', 'gles'])
    def test_it_holds_its_backend_and_draws_with_it(self, api):
        require(api)
        with scene_context([], api=api) as context:
            assert context.backend is backends.for_api(api)
            assert render_backend.current() is context.backend
            assert context.capabilities.api == api
            assert context.capabilities.detected

    def test_a_context_that_becomes_current_again_activates_its_backend_again(self):
        require('gl')
        with scene_context([], api='gl') as context:
            render_backend.activate(backends.for_api('gles'))
            context.setCurrent()
            try:
                assert render_backend.current() is context.backend
            finally:
                context.unsetCurrent()

    def test_a_webgpu_context_holds_the_webgpu_backend(self):
        require('webgpu')
        with scene_context([], api='webgpu') as context:
            assert context.backend is backends.for_api('webgpu')
            with pytest.raises(DeviceUnavailable, match='webgpu'):
                assert context.capabilities

    @pytest.mark.parametrize('api', ['gl', 'gles', 'webgpu'])
    def test_a_closed_context_leaves_no_backend_active(self, api):
        require(api)
        with scene_context([], api=api):
            assert render_backend.current().api == api
        assert render_backend.current().api == (render_api.environment_api() or 'gl')


class TestAnEglPbuffer:
    @pytest.mark.parametrize('api', ['gl', 'gles'])
    def test_it_names_its_api_while_it_lives(self, api):
        pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
        require(api)
        from OpenGLContext.windowsystem.egl import PbufferContext

        with PbufferContext(width=16, height=16, api=api) as pbuffer:
            assert pbuffer.api == api
            assert render_backend.current() is backends.for_api(api)
            assert RenderCapabilities.detect().api == api
        assert render_backend.current().api == (render_api.environment_api() or 'gl')
