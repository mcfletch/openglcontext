"""``OPENGLCONTEXT_API``: one reader, read once, and a clear message for a value that names no API.

A definition's default, a loader thread with no context and a command line all
ask :func:`OpenGLContext.render.api.default_api`.  The variable is read at the
first ask; ``renderoptions.set_env`` is the call that makes it read again.
"""
import logging
import os
import threading

import pytest

from OpenGLContext import apioption, backends, renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.render import backend as render_backend
from tests.unit.test_render_backend import no_open_activation

LOG = 'OpenGLContext.render.api'


@pytest.fixture(autouse=True)
def nothing_activated():
    """The cases here read the API a thread with no context gets, which an activation left open by another module answers for."""
    with no_open_activation():
        yield


@pytest.fixture
def api_variable(monkeypatch):
    """Set or clear ``OPENGLCONTEXT_API`` and forget what was read."""
    def put(value):
        if value is None:
            monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        else:
            monkeypatch.setenv('OPENGLCONTEXT_API', value)
        renderoptions.reset_env_cache()
    return put


class TestOneReader:
    def test_a_definition_and_a_thread_with_no_context_agree(self, api_variable):
        api_variable('gles')
        assert ContextDefinition().api == 'gles'
        assert render_api.default_api() == 'gles'
        assert render_backend.default_api() == 'gles'
        assert apioption.definition_fields(None) == {'api': 'gles'}

    def test_a_variable_set_after_the_first_read_is_not_read_again(self, api_variable, monkeypatch):
        """Every reader gives the first answer: none of them sees a late edit of ``os.environ``."""
        api_variable('gl')
        assert render_api.default_api() == 'gl'
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        assert render_api.default_api() == 'gl'
        assert ContextDefinition().api == 'gl'
        assert render_backend.current().api == 'gl'

    def test_set_env_is_the_call_that_reads_it_again(self, api_variable):
        api_variable('gl')
        assert render_api.default_api() == 'gl'
        renderoptions.set_env('OPENGLCONTEXT_API', 'gles')
        assert render_api.default_api() == 'gles'
        assert ContextDefinition().api == 'gles'
        assert render_backend.current().api == 'gles'

    def test_apply_api_reaches_every_reader(self, api_variable):
        api_variable(None)
        assert ContextDefinition().api == render_api.platform_default()
        apioption.apply_api('gles')
        assert ContextDefinition().api == 'gles'
        assert render_backend.current().api == 'gles'

    def test_a_loader_thread_does_not_read_the_environment_per_call(self, api_variable, monkeypatch):
        api_variable('gl')
        reads = []
        real = renderoptions.env_text
        monkeypatch.setattr(renderoptions, 'env_text', lambda *args: reads.append(args) or real(*args))
        render_api.default_api()
        before = len(reads)
        for _ in range(50):
            render_backend.current()
        assert len(reads) == before


class TestAValueThatNamesNoApi:
    def test_it_is_a_warning_naming_the_variable_and_the_apis(self, api_variable, caplog):
        api_variable('metal')
        with caplog.at_level(logging.WARNING, logger=LOG):
            assert render_api.default_api() == render_api.platform_default()
        assert len(caplog.records) == 1
        text = caplog.records[0].getMessage()
        assert 'OPENGLCONTEXT_API' in text and "'metal'" in text
        assert 'gl, gles, webgpu' in text

    def test_a_loader_thread_calling_current_many_times_warns_once(self, api_variable, caplog):
        backends.for_api('gl')  # what an unknown name falls back to: the desktop backend
        api_variable('metal')
        seen = []
        with caplog.at_level(logging.WARNING, logger=LOG):
            def load():
                seen.extend(render_backend.current().api for _ in range(200))
            thread = threading.Thread(target=load)
            thread.start()
            thread.join()
        assert set(seen) == {'gl'}
        assert len([r for r in caplog.records if 'OPENGLCONTEXT_API' in r.getMessage()]) == 1

    def test_the_definition_default_does_not_warn_again(self, api_variable, caplog):
        api_variable('metal')
        with caplog.at_level(logging.WARNING, logger=LOG):
            ContextDefinition()
            ContextDefinition()
            render_api.default_api()
        assert len(caplog.records) == 1

    @pytest.mark.parametrize('spelling', ['GLES', ' Gles ', 'gles'])
    def test_a_spelling_of_a_registered_api_is_accepted(self, api_variable, spelling):
        api_variable(spelling)
        assert render_api.default_api() == 'gles'

    def test_blank_is_unset(self, api_variable, caplog):
        api_variable('  ')
        with caplog.at_level(logging.WARNING, logger=LOG):
            assert render_api.default_api() == render_api.platform_default()
            assert render_api.environment_api() == ''
        assert not caplog.records

    def test_the_field_is_checked_by_the_same_function(self):
        from OpenGLContext.context import Context

        with pytest.raises(ValueError, match="'metal'.*gl, gles, webgpu"):
            Context.resolveDefinition(api='metal')
        assert Context.resolveDefinition(api='GLES').api == 'gles'


def test_the_variable_is_not_read_at_import():
    assert 'OPENGLCONTEXT_API' not in renderoptions._ENV_CACHE or os.environ.get('OPENGLCONTEXT_API') is not None
