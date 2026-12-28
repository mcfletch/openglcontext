"""A context owns its backend; an activation that outlives its context does not choose another context's API."""

import gc
import threading

import pytest

from OpenGLContext import backends
from OpenGLContext.render import backend as render_backend
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import scene_context

from tests.unit.test_render_backend import FakeBackend, clean_activation  # noqa: F401 the fixture the cases here share


@pytest.fixture(autouse=True)
def environment_names_desktop_gl(desktop_gl):
    """The environment names desktop GL, so an answer of any other API came from an activation."""


class TestAnActivationBelongsToItsOwner:
    def test_a_closed_activation_answers_nothing(self):
        gles = backends.for_api('gles')
        activation = render_backend.activate(gles)
        assert render_backend.current() is gles
        activation.close()
        assert render_backend.current().api == 'gl'

    def test_closing_from_another_thread_ends_the_claim_on_the_thread_that_made_it(self):
        gles = backends.for_api('gles')
        activation = render_backend.activate(gles)
        closer = threading.Thread(target=activation.close)
        closer.start()
        closer.join()
        assert render_backend.current().api == 'gl'

    def test_entering_one_activation_replaces_the_other(self):
        first = render_backend.activate(backends.for_api('gles'))
        second = render_backend.activate(backends.for_api('gl'))
        first.close()
        assert render_backend.current().api == 'gl', 'closing the first leaves the second'
        second.close()

    def test_a_thread_with_no_activation_answers_the_api_of_the_newest_open_one(self):
        gles = render_backend.activate(backends.for_api('gles'))
        seen = []
        thread = threading.Thread(target=lambda: seen.append(render_backend.current().api))
        thread.start()
        thread.join()
        assert seen == ['gles']
        gles.close()

    def test_that_answer_follows_the_newest_activation_still_open(self):
        first = render_backend.activate(backends.for_api('gles'))
        second = render_backend.activate(backends.for_api('gl'))

        def asked():
            seen = []
            thread = threading.Thread(target=lambda: seen.append(render_backend.current().api))
            thread.start()
            thread.join()
            return seen[0]

        assert asked() == 'gl'
        second.close()
        assert asked() == 'gles'
        first.close()
        assert asked() == 'gl', 'nothing is open: the environment names the API'

    def test_entering_an_older_activation_again_makes_it_the_newest(self):
        first = render_backend.activate(backends.for_api('gles'))
        second = render_backend.activate(backends.for_api('gl'))
        first.enter()
        seen = []
        thread = threading.Thread(target=lambda: seen.append(render_backend.current().api))
        thread.start()
        thread.join()
        assert seen == ['gles']
        first.close()
        second.close()

    def test_a_thread_keeps_its_own_activation_over_the_newest(self):
        render_backend.activate(backends.for_api('gles'))
        seen = []

        def work():
            own = render_backend.activate(FakeBackend(api='gl'))
            seen.append(render_backend.current().api)
            own.close()

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        assert seen == ['gl']
        assert render_backend.current().api == 'gles'

    def test_an_activation_dropped_unclosed_answers_nothing(self):
        backends.for_api('gl')  # the answer once nothing is open: the desktop backend
        def work():
            render_backend.activate(backends.for_api('gles'))

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        del thread
        gc.collect()
        seen = []
        other = threading.Thread(target=lambda: seen.append(render_backend.current().api))
        other.start()
        other.join()
        assert seen == ['gl']

    def test_a_derived_activation_has_its_own_cache_and_leaves_the_process_answer_alone(self):
        owner = render_backend.activate(backends.for_api('gles'))
        seen = []

        def work():
            own = owner.derive()
            own.enter()
            seen.append((own.state() is not owner.state(), render_backend.current_state() is own.state()))

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        assert seen == [(True, True)]
        owner.close()
        assert render_backend.current().api == 'gl'

    def test_a_derived_activation_closes_with_its_owner(self):
        owner = render_backend.activate(backends.for_api('gles'))
        child = owner.derive()
        owner.close()
        assert not child.live
        assert not owner.derive().live, 'one derived from a closed activation is closed'

    def test_use_puts_back_the_activation_that_was_open_and_not_one_that_closed(self):
        gles = render_backend.activate(backends.for_api('gles'))
        with render_backend.use(backends.for_api('gl')):
            gles.close()
        assert render_backend.current().api == 'gl', 'the closed one is not restored'


class TestAContextThatFailsToOpen:
    def test_it_leaves_no_activation_naming_its_api(self):
        from OpenGLContext.context import Context
        from OpenGLContext.windowsystem import WindowSystemUnavailable

        backends.for_api('gl')  # the answer once nothing is open: the desktop backend
        with pytest.raises(WindowSystemUnavailable):
            Context(api='gles', windowsystem='tk')
        assert render_backend.current().api == 'gl'

    def test_one_that_fails_after_its_window_opened_leaves_none_either(self):
        from OpenGLContext.context import Context

        class Fails(Context):
            def setupCallbacks(self):
                raise RuntimeError('a callback failed')

        reason = api_unavailable('gles')
        if reason:
            pytest.skip(reason)
        with pytest.raises(RuntimeError, match='a callback failed'):
            Fails(api='gles', windowsystem='egl', size=(32, 32))
        assert render_backend.current().api == 'gl'


class TestContextsOfDifferentApis:
    def make(self, api):
        return scene_context([], size=(32, 32), api=api)

    @pytest.mark.needs_api('gl', 'gles')
    @pytest.mark.parametrize('order', [('gl', 'gles'), ('gles', 'gl')])
    def test_closing_in_either_order_leaves_the_backend_of_the_one_still_open(self, order):
        outer = self.make(order[0])
        inner = self.make(order[1])
        with outer as first, inner as second:
            assert first.backend.api == order[0] and second.backend.api == order[1]
            second.setCurrent()
            assert render_backend.current().api == order[1]
            first.setCurrent()
            assert render_backend.current().api == order[0]
            first.unsetCurrent()
        assert render_backend.current().api == 'gl', 'both closed: the environment names the API'

    @pytest.mark.needs_api('gl', 'gles')
    def test_a_context_closed_on_another_thread_does_not_leave_its_api_on_this_one(self):
        with self.make('gles') as context:
            context.setCurrent()
            assert render_backend.current().api == 'gles'
            context.unsetCurrent()
            closer = threading.Thread(target=context.activation.close)
            closer.start()
            closer.join()
            assert render_backend.current().api == 'gl'

    @pytest.mark.needs_api('gl', 'gles')
    def test_a_context_answers_its_own_backend_whatever_the_thread_last_entered(self):
        with self.make('gles') as es, self.make('gl') as desktop:
            es.setCurrent()
            assert es.capabilities.api == 'gles'
            es.unsetCurrent()
            desktop.setCurrent()
            assert desktop.capabilities.api == 'gl'
            desktop.unsetCurrent()
            assert desktop.backend.api == 'gl' and es.backend.api == 'gles'


class TestAWebGPUContextAsksItsOwnPass:
    def test_a_pass_cached_under_no_gl_context_is_not_the_contexts(self, monkeypatch):
        """A pass drawn with no GL context current is cached under the key None, which is also what a WebGPU context's key is."""
        from unittest import mock

        from OpenGLContext.passes import renderpass
        from tests.unit import webgpu_scenes as scenes

        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)
        stranger = mock.MagicMock()
        monkeypatch.setitem(renderpass._passes, None, stranger)
        with scene_context(scenes.pick_row(), size=(32, 32), api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)
            assert context.drawingPass() is context._webgpuPass
            assert context.flushPendingPicks() == 0
            stranger.flushAsyncPicks.assert_not_called()


class TestTheUploadThread:
    @pytest.mark.needs_api('gl', 'gles')
    def test_it_draws_with_the_api_of_the_context_that_owns_it(self):
        from OpenGLContext.gpuupload import UploadThread

        seen = []

        class Shared:
            def make_current(self):
                pass

            def release_current(self):
                pass

            def destroy(self):
                pass

        with scene_context([], size=(32, 32), api='gles') as context:
            uploads = UploadThread(Shared(), activation=context.activation)
            try:
                uploads.run(lambda: seen.append(render_backend.current().api))
            finally:
                uploads.close()
        assert seen == ['gles']

    @pytest.mark.needs_api('gl', 'gles')
    def test_it_stops_answering_an_api_once_its_context_is_closed(self):
        from OpenGLContext.gpuupload import UploadThread

        seen = []

        class Shared:
            def make_current(self):
                pass

            def release_current(self):
                pass

            def destroy(self):
                pass

        with scene_context([], size=(32, 32), api='gles') as context:
            uploads = UploadThread(Shared(), activation=context.activation)
        try:
            seen.append(uploads.run(lambda: render_backend.current().api))
        finally:
            uploads.close()
        assert seen == ['gl']

    @pytest.mark.needs_api('gl', 'gles')
    def test_it_has_a_pipeline_state_cache_of_its_own_and_leaves_the_owners_alone(self):
        from OpenGLContext.gpuupload import UploadThread

        class Shared:
            def make_current(self):
                pass

            def release_current(self):
                pass

            def destroy(self):
                pass

        with scene_context([], size=(32, 32), api='gles') as context:
            context.setCurrent()
            owners = context.activation.state()
            owners.before_change = lambda: pytest.fail('the upload thread flushed the render thread\'s draws')
            uploads = UploadThread(Shared(), activation=context.activation)
            try:
                seen = uploads.run(lambda: render_backend.current_state())
            finally:
                uploads.close()
            owners.before_change = None
            context.unsetCurrent()
        assert seen is not owners
