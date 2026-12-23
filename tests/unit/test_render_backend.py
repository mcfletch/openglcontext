"""The backend a thread draws with, and how capabilities are read through it.

The backends here are plain objects with the two methods a driver reading needs, so
no graphics API is involved.
"""

import sys
import threading
from contextlib import contextmanager

import pytest

from OpenGLContext import backends, plugins
from OpenGLContext.render import api as render_api
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import capabilities
from OpenGLContext.render.capabilities import DriverReport, RenderCapabilities


class FakeBackend:
    drives_current_context = True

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


@contextmanager
def no_open_activation():
    """Run the body with no activation open in the process, then put back the ones that were.

    A test that builds a context and does not close it leaves an activation that answers for every
    thread of the process until the context is collected, so a test of what the backend is with
    nothing activated cannot assume the process starts that way.
    """
    thread_activation = getattr(render_backend._local, 'activation', None)
    with render_backend._entered_lock:
        entered = list(render_backend._entered)
        newest = render_backend._newest
        render_backend._entered[:] = []
        render_backend._newest = None
    render_backend._local.activation = None
    try:
        yield
    finally:
        render_backend._local.activation = thread_activation
        with render_backend._entered_lock:
            render_backend._entered[:] = entered
            render_backend._newest = newest


@pytest.fixture(autouse=True)
def clean_activation():
    capabilities.reset_detected()
    with no_open_activation():
        yield
    render_backend._local.activation = None
    capabilities.reset_detected()


class TestNoOpenActivation:
    def test_an_activation_open_before_is_not_seen_inside_and_is_back_after(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        left_open = render_backend.activate(FakeBackend(api='gles'))
        assert render_backend.current().api == 'gles'
        with no_open_activation():
            assert render_backend._process_backend() is None
            assert render_backend.current().api == 'gl'
        assert render_backend.current().api == 'gles'
        left_open.close()

    def test_one_left_open_by_another_thread_is_not_seen_inside(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        held = []
        worker = threading.Thread(target=lambda: held.append(render_backend.activate(FakeBackend(api='gles'))))
        worker.start()
        worker.join()
        with no_open_activation():
            assert render_backend.current().api == 'gl'
        held[0].close()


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

    def test_a_context_that_is_lost_is_forgotten_so_a_reused_handle_is_read_again(self):
        from OpenGLContext import contextresources

        fake = FakeBackend(key=9, version='4.6')
        render_backend.activate(fake)
        RenderCapabilities.detect()
        contextresources.context_lost()
        fake.version = 'OpenGL ES 3.0'
        again = RenderCapabilities.detect()
        assert (again.api, again.version) == ('gles', (3, 0))
        assert fake.reads == 2

    def test_losing_one_context_keeps_the_answers_of_the_others(self):
        from OpenGLContext import contextresources

        fake = FakeBackend(key=1)
        render_backend.activate(fake)
        first = RenderCapabilities.detect()
        fake.key = 2
        RenderCapabilities.detect()
        contextresources.context_lost()
        fake.key = 1
        assert RenderCapabilities.detect() is first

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

    def test_a_thread_that_activated_none_takes_the_api_of_the_newest_activation_not_the_environment(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_API', 'gles')
        main = FakeBackend(api='gl')
        render_backend.activate(main)
        seen = []
        thread = threading.Thread(target=lambda: seen.append(render_backend.current()))
        thread.start()
        thread.join()
        assert seen == [main]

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

    def test_with_no_context_and_no_name_a_thread_draws_with_desktop_gl(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
        monkeypatch.setattr(sys, 'platform', 'linux')
        assert render_backend.default_api() == 'vulkan'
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


class RecordingBackend(FakeBackend):
    """Answers each call with a name that says which one it was and what it was given."""

    def translate_shader(self, source, stage=None):
        return ('translate', source, stage)

    def compile_shader(self, source, shader_type):
        return ('compile_shader', source, shader_type)

    def compile_program(self, *shaders, **named):
        return ('compile_program', shaders, named)

    def depth_range(self, near, far):
        self.called = ('depth_range', near, far)

    def draw_to_attachments(self, *attachments):
        self.called = ('draw_to_attachments', attachments)

    def read_buffer(self, target, offset, nbytes):
        return (target, offset, nbytes)

    def read_texture_rgba(self, texture, width, height, *, level=0, target=None, layer=None, floats=True):
        return (texture, width, height, level, target, layer, floats)

    def polygon_mode(self, mode):
        return mode == 1

    def set_depth_clamp(self, enabled):
        return enabled


class TestTheModulesCallThroughTheCurrentBackend:
    @pytest.fixture
    def recording(self):
        backend = RecordingBackend()
        render_backend.activate(backend)
        return backend

    def test_shading_asks_the_backend(self, recording):
        from OpenGLContext.render import shading

        assert shading.translate('src', 'vertex') == ('translate', 'src', 'vertex')
        assert shading.compileShader('src', 5) == ('compile_shader', 'src', 5)
        assert shading.compileProgram(1, 2, validate=False) == ('compile_program', (1, 2), {'validate': False})

    def test_immediate_asks_the_backend(self, recording):
        from OpenGLContext.render import immediate

        immediate.depth_range(0.25, 0.75)
        assert recording.called == ('depth_range', 0.25, 0.75)
        immediate.draw_to_attachments(1, 3)
        assert recording.called == ('draw_to_attachments', (1, 3))
        assert immediate.read_buffer(34, 8, 16) == (34, 8, 16)
        assert immediate.read_texture_rgba(3, 4, 5, level=2, layer=1) == (3, 4, 5, 2, None, 1, True)
        assert immediate.polygon_mode(1) is True
        assert immediate.set_depth_clamp(False) is False

    def test_a_warning_is_reported_once_for_a_device(self, caplog):
        from OpenGLContext.render import immediate

        device = RenderCapabilities.from_strings('OpenGL ES 3.2')
        immediate.reset_warnings()
        immediate.report_once(device, 'wireframe')
        immediate.report_once(device, 'wireframe')
        immediate.report_once(device, 'depth read')
        assert caplog.text.count('is not available on OpenGL ES 3.2') == 2
        immediate.reset_warnings()
        immediate.report_once(device, 'wireframe')
        assert caplog.text.count('wireframe is not available') == 2


    def test_the_message_names_the_api_of_the_device(self, caplog):
        from OpenGLContext.render import immediate

        immediate.reset_warnings()
        immediate.report_once(RenderCapabilities.from_strings('4.6 Mesa'), 'wireframe')
        assert 'wireframe is not available on OpenGL 4.6' in caplog.text
        assert 'OpenGL ES' not in caplog.text

    def test_two_renderers_of_one_version_are_each_reported(self, caplog):
        from OpenGLContext.render import immediate

        immediate.reset_warnings()
        for renderer in ('llvmpipe', 'Radeon', 'llvmpipe'):
            immediate.report_once(RenderCapabilities.from_strings('4.6 Mesa', renderer=renderer), 'wireframe')
        assert caplog.text.count('wireframe is not available') == 2


class TestUse:
    def test_the_body_draws_with_the_backend_and_the_previous_one_comes_back(self):
        before, inside = FakeBackend(), FakeBackend()
        render_backend.activate(before)
        with render_backend.use(inside):
            assert render_backend.current() is inside
        assert render_backend.current() is before


class TestForApi:
    def test_each_api_has_one_backend_object(self):
        assert backends.for_api('gl') is backends.for_api('gl')
        assert backends.for_api('gl') is not backends.for_api('gles')

    def test_the_backend_names_its_api(self):
        assert backends.for_api('gl').api == 'gl'
        assert backends.for_api('gles').api == 'gles'

    def test_an_api_with_no_backend_is_refused(self):
        with pytest.raises(ValueError, match='metal'):
            backends.for_api('metal')


class TestForApiWhileABackendImports:
    def test_a_backend_that_asks_for_another_while_it_is_made_does_not_deadlock(self, monkeypatch):
        """A backend package that calls ``for_api`` or ``bindings`` as it imports holds the lock the call takes."""
        monkeypatch.setattr(render_api, '_BACKENDS', {})
        monkeypatch.setattr(plugins.RenderAPI, 'registry', list(plugins.RenderAPI.registry))
        plugins.RenderAPI('outer', 'no.such.Backend')
        plugins.RenderAPI('inner', 'no.such.Backend')
        made = []

        def make(plugin):
            if plugin.name == 'outer':
                backends.bindings()
                made.append(backends.for_api('inner'))
            return FakeBackend(api=plugin.name)

        monkeypatch.setattr(render_api, '_make', make)
        answered = []
        thread = threading.Thread(target=lambda: answered.append(backends.for_api('outer')), daemon=True)
        thread.start()
        thread.join(5)
        assert not thread.is_alive(), 'for_api deadlocked on its own lock'
        assert answered[0].api == 'outer' and made[0].api == 'inner'
