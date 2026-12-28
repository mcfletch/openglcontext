"""Requiring an API and preferring one.

``ContextDefinition(api='gles')`` requires ES: where it cannot run, the context
raises an :class:`~OpenGLContext.render.device.APIUnavailable`.
``apiFallback=['gl']`` prefers ES and accepts desktop OpenGL: each API is tried
in order, and ``contextDefinition.api`` names the one the context opened with.
The APIs are registered fakes, so no driver is involved.
"""
import pytest

from OpenGLContext import plugins
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.render.device import APIUnavailable, DeviceUnavailable
from OpenGLContext.windowsystem import WindowSystemUnavailable
from tests.helpers import fake_render_api


@pytest.fixture
def apis(monkeypatch):
    """``fake4``, which works, and ``broken4`` and ``broken5``, whose packages will not import.

    ``OPENGLCONTEXT_BACKEND`` names a GL toolkit, which no window system of ``fake4`` is, so a run
    that sets it does not reach these contexts.
    """
    monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
    with fake_render_api.registered(windowsystem='fake4'):
        before = list(plugins.RenderAPI.registry)
        for name in ('broken4', 'broken5'):
            plugins.RenderAPI(name, 'no_such_package_at_all.Backend', install='pip install %s' % name)
        try:
            yield
        finally:
            plugins.RenderAPI.registry[:] = before
            for name in ('broken4', 'broken5'):
                render_api.forget(name)


def make(**fields):
    return Context(definition=ContextDefinition(size=(16, 16), **fields))


def release(context):
    context.windowsystem.release()
    context.activation.close()


class TestRequiring:
    def test_the_default_is_no_fallback(self):
        assert list(ContextDefinition().apiFallback) == []

    def test_an_unavailable_api_raises_what_made_it_unavailable(self, apis):
        with pytest.raises(DeviceUnavailable, match='pip install broken4'):
            make(api='broken4')

    def test_every_unavailable_api_error_is_one_class(self, apis):
        with pytest.raises(APIUnavailable):
            make(api='broken4')
        with pytest.raises(APIUnavailable):
            make(api='fake4', windowsystem='glfw')


class TestPreferring:
    def test_the_next_api_is_used_where_the_first_is_unavailable(self, apis):
        context = make(api='broken4', apiFallback=['fake4'])
        try:
            assert context.backend is render_api.for_api('fake4')
            assert context.contextDefinition.api == 'fake4'
            assert context.windowsystem.name == 'fake4'
        finally:
            release(context)

    def test_the_first_is_kept_where_it_works(self, apis):
        context = make(api='fake4', apiFallback=['broken4'])
        try:
            assert context.contextDefinition.api == 'fake4'
        finally:
            release(context)

    def test_a_window_system_that_does_not_serve_any_api_tried_is_the_last_error(self, apis):
        with pytest.raises(APIUnavailable) as raised:
            make(api='fake4', windowsystem='glfw', apiFallback=['broken4'])
        assert "'glfw'" in str(raised.value) and 'broken4' in str(raised.value)

    def test_the_apis_tried_each_leave_their_reason_in_the_error(self, apis):
        with pytest.raises(APIUnavailable) as raised:
            make(api='broken4', apiFallback=['broken5'])
        text = str(raised.value)
        assert 'broken4' in text and 'broken5' in text
        assert 'pip install broken4' in text and 'pip install broken5' in text

    def test_a_failed_attempt_leaves_no_activation_behind(self, apis):
        from OpenGLContext.render import backend as render_backend

        context = make(api='broken4', apiFallback=['fake4'])
        try:
            assert render_backend.current() is context.backend
        finally:
            release(context)
        assert render_backend.current().api == (render_api.environment_api() or 'gl')

    def test_a_name_that_is_no_api_is_refused_where_the_definition_is_resolved(self):
        with pytest.raises(ValueError, match="'metal'.*apiFallback|apiFallback.*'metal'"):
            Context.resolveDefinition(api='gl', apiFallback=['metal'])

    def test_a_spelling_is_made_the_registered_name(self):
        assert list(Context.resolveDefinition(api='gles', apiFallback=['GL']).apiFallback) == ['gl']

    def test_a_fallback_that_cannot_take_the_profile_is_refused(self):
        with pytest.raises(ValueError, match="api='gles'.*compatibility"):
            Context.resolveDefinition(api='gl', profile='compatibility', apiFallback=['gles'])
