"""The backend a thread draws with, and how capabilities are read through it.

The backends here are plain objects with the two methods a driver reading needs, so
no graphics API is involved.
"""

import threading

import pytest

from OpenGLContext import backends
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import capabilities
from OpenGLContext.render.capabilities import DriverReport, RenderCapabilities


class FakeBackend:
    def __init__(self, api='gl', key=7, version='4.6 Mesa', **limits):
        self.api = api
        self.key = key
        self.version = version
        self.limits = limits
        self.reads = 0

    def context_key(self):
        return self.key

    def read_driver(self):
        self.reads += 1
        return DriverReport(self.version, ('GL_KHR_debug',), None, self.limits)


@pytest.fixture(autouse=True)
def clean_activation():
    capabilities.reset_detected()
    yield
    render_backend._local.backend = None
    render_backend._process = None
    capabilities.reset_detected()


class TestDetectThroughTheBackend:
    def test_the_report_becomes_capabilities(self):
        fake = FakeBackend(version='OpenGL ES 3.1 Mesa', max_texture_units=8)
        render_backend.activate(fake)
        caps = RenderCapabilities.detect()
        assert caps.detected
        assert (caps.api, caps.version) == ('gles', (3, 1))
        assert caps.has_extension('GL_KHR_debug')
        assert caps.limit('max_texture_units') == 8

    def test_the_answer_is_remembered_under_the_context(self):
        fake = FakeBackend()
        render_backend.activate(fake)
        first = RenderCapabilities.detect()
        assert RenderCapabilities.detect() is first
        assert fake.reads == 1

    def test_force_reads_the_driver_again(self):
        fake = FakeBackend()
        render_backend.activate(fake)
        RenderCapabilities.detect()
        RenderCapabilities.detect(force=True)
        assert fake.reads == 2

    def test_two_contexts_are_remembered_apart(self):
        fake = FakeBackend(key=1, version='4.6')
        render_backend.activate(fake)
        first = RenderCapabilities.detect()
        fake.key, fake.version = 2, '3.3'
        second = RenderCapabilities.detect()
        assert first.version == (4, 6)
        assert second.version == (3, 3)

    def test_the_same_key_under_two_apis_is_two_contexts(self):
        render_backend.activate(FakeBackend(api='gl', key=5, version='4.6'))
        desktop = RenderCapabilities.detect()
        render_backend.activate(FakeBackend(api='gles', key=5, version='OpenGL ES 3.2'))
        assert RenderCapabilities.detect() is not desktop

    def test_with_no_context_the_answer_is_not_remembered(self):
        fake = FakeBackend(key=None)
        render_backend.activate(fake)
        RenderCapabilities.detect()
        RenderCapabilities.detect()
        assert fake.reads == 2

    def test_a_driver_that_cannot_be_read_gives_the_baseline(self, caplog):
        class Broken(FakeBackend):
            def read_driver(self):
                raise ValueError('no context is current')

        render_backend.activate(Broken())
        caps = RenderCapabilities.detect()
        assert not caps.detected
        assert (caps.api, caps.version) == ('gl', (3, 3))
        assert 'baseline' in caplog.text

    def test_a_key_that_cannot_be_read_is_no_key(self):
        class NoKey(FakeBackend):
            def context_key(self):
                raise RuntimeError('no platform yet')

        fake = NoKey()
        render_backend.activate(fake)
        RenderCapabilities.detect()
        RenderCapabilities.detect()
        assert fake.reads == 2


class TestTheCurrentBackend:
    def test_an_activated_backend_is_the_threads_own(self):
        fake = FakeBackend()
        render_backend.activate(fake)
        assert render_backend.current() is fake

    def test_a_thread_that_activated_none_takes_the_last_activation(self):
        fake = FakeBackend()
        render_backend.activate(fake)
        seen = []
        thread = threading.Thread(target=lambda: seen.append(render_backend.current()))
        thread.start()
        thread.join()
        assert seen == [fake]

    def test_a_thread_keeps_its_own_activation(self):
        main = FakeBackend(api='gl')
        render_backend.activate(main)
        seen = []

        def work():
            own = FakeBackend(api='gles')
            render_backend.activate(own)
            seen.append(render_backend.current() is own)

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        assert seen == [True]
        assert render_backend.current() is main

    def test_with_nothing_activated_the_environment_names_the_api(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        assert render_backend.default_api() == 'gles'
        assert render_backend.current().api == 'gles'

    def test_the_api_defaults_to_desktop_gl(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        assert render_backend.default_api() == 'gl'
        assert render_backend.current().api == 'gl'

    def test_deactivate_forgets_the_backend(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        fake = FakeBackend(api='gles')
        render_backend.activate(fake)
        render_backend.deactivate(fake)
        assert render_backend.current().api == 'gl'

    def test_deactivate_leaves_another_backend_alone(self):
        first, second = FakeBackend(), FakeBackend()
        render_backend.activate(first)
        render_backend.activate(second)
        render_backend.deactivate(first)
        assert render_backend.current() is second


class TestForApi:
    def test_each_api_has_one_backend_object(self):
        assert backends.for_api('gl') is backends.for_api('gl')
        assert backends.for_api('gl') is not backends.for_api('gles')

    def test_the_backend_names_its_api(self):
        assert backends.for_api('gl').api == 'gl'
        assert backends.for_api('gles').api == 'gles'

    def test_an_api_with_no_backend_is_refused(self):
        with pytest.raises(ValueError, match='vulkan'):
            backends.for_api('vulkan')
