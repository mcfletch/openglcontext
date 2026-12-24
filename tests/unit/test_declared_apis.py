"""The APIs a context class declares: ``api`` requires one, ``supportedAPIs`` lists several.

No window is opened: :meth:`~OpenGLContext.context.Context.resolveDefinition` is
what settles the API.
"""
import logging

import pytest

from OpenGLContext import renderoptions
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.renderapi import contexts


class DesktopOnly(Context):
    api = 'gl'


class Shaded(Context):
    supportedAPIs = ('gl', 'gles')


class Legacy(Context):
    api = 'gl'
    profile = 'compatibility'


class DrawsItself(Context):
    api = 'gl'
    profile = 'compatibility'

    def Render(self, mode=None):
        pass


@pytest.fixture
def settings(monkeypatch):
    """Set ``OPENGLCONTEXT_API`` (None unsets it) and the default API."""
    def put(variable=None, default='vulkan'):
        monkeypatch.setattr(render_api, 'platform_default', lambda: default)
        if variable is None:
            monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        else:
            monkeypatch.setenv('OPENGLCONTEXT_API', variable)
        renderoptions.reset_env_cache()
    yield put
    monkeypatch.undo()
    renderoptions.reset_env_cache()


class TestOneAPI:
    @pytest.mark.parametrize('default', ['gl', 'vulkan'])
    def test_it_is_the_api_whatever_the_default(self, settings, default):
        settings(default=default)
        assert DesktopOnly.resolveDefinition().api == 'gl'

    def test_a_definition_that_names_no_api_keeps_it(self, settings):
        settings()
        assert DesktopOnly.resolveDefinition(ContextDefinition(size=(8, 8))).api == 'gl'

    @pytest.mark.parametrize('variable', ['vulkan', 'gles'])
    def test_the_variable_does_not_change_it_and_is_reported(self, settings, caplog, variable):
        settings(variable)
        with caplog.at_level(logging.WARNING, 'OpenGLContext.renderapi.contexts'):
            assert DesktopOnly.resolveDefinition().api == 'gl'
        assert 'OPENGLCONTEXT_API=%s' % variable in caplog.text

    def test_a_definition_naming_another_is_refused(self, settings):
        settings()
        with pytest.raises(ValueError, match="DesktopOnly draws with 'gl'.*'vulkan'"):
            DesktopOnly.resolveDefinition(ContextDefinition(api='vulkan'))
        with pytest.raises(ValueError, match="DesktopOnly draws with 'gl'"):
            DesktopOnly.resolveDefinition(api='gles')

    def test_the_compatibility_profile_settles_under_another_default(self, settings):
        settings()
        definition = Legacy.resolveDefinition()
        assert (definition.api, definition.profile) == ('gl', 'compatibility')

    def test_resolving_the_result_again_changes_nothing(self, settings):
        settings()
        definition = DesktopOnly.resolveDefinition()
        assert DesktopOnly.resolveDefinition(definition).api == 'gl'


class TestSeveralAPIs:
    def test_a_default_outside_the_list_gives_the_first(self, settings):
        settings()
        assert Shaded.resolveDefinition().api == 'gl'

    def test_a_default_in_the_list_is_kept(self, settings):
        settings(default='gles')
        assert Shaded.resolveDefinition().api == 'gles'

    def test_the_variable_chooses_among_them(self, settings):
        settings('gles')
        assert Shaded.resolveDefinition().api == 'gles'

    def test_a_variable_outside_the_list_gives_the_first_and_is_reported(self, settings, caplog):
        settings('vulkan')
        with caplog.at_level(logging.WARNING, 'OpenGLContext.renderapi.contexts'):
            assert Shaded.resolveDefinition().api == 'gl'
        assert 'OPENGLCONTEXT_API=vulkan' in caplog.text

    def test_a_definition_chooses_among_them(self, settings):
        settings()
        assert Shaded.resolveDefinition(api='GLES').api == 'gles'

    def test_a_definition_outside_the_list_is_refused(self, settings):
        settings()
        with pytest.raises(ValueError, match="Shaded draws with 'gl', 'gles'"):
            Shaded.resolveDefinition(api='vulkan')


    def test_a_fallback_outside_the_list_is_dropped(self, settings):
        settings()
        definition = Shaded.resolveDefinition(api='gl', apiFallback=['vulkan', 'gles'])
        assert list(definition.apiFallback) == ['gles']


def test_a_class_that_declares_nothing_takes_the_default(settings):
    settings()
    assert Context.resolveDefinition().api == 'vulkan'


@pytest.mark.parametrize('variable', [None, 'vulkan'])
def test_a_class_that_declares_gl_and_draws_in_render_is_not_told_to(settings, caplog, variable):
    settings(variable)
    contexts.forget_reports()
    with caplog.at_level(logging.WARNING):
        assert DrawsItself.resolveDefinition().api == 'gl'
    assert 'Render' not in caplog.text
