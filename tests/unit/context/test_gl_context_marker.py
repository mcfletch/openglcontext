"""Declaring the context a test is about, and skipping where it is not to be had.

Most tests want *a* context and should take whatever this machine gives. A few
are about one kind of context and no other -- the compatibility profile's
fixed-function state, a particular windowing backend -- and those say so, run
where it can be had and skip where it cannot, rather than failing on a machine
that was never going to serve them.

See :mod:`OpenGLContext.testing.plugin`.
"""

import pytest

from OpenGLContext.testing import plugin
from OpenGLContext.testing.glcontext import DriverGone, GLUnavailable


class TestWhatAnUnavailableGlComesTo:
    """A machine that cannot serve a test, and a driver that has stopped.

    The first is a skip: the test was never going to run here. The second is
    the end of the session -- the driver gave this process contexts and has
    stopped, so the GL tests after it would each report the driver rather than
    themselves, as 55 failures, 35 errors and 219 skips on 2026-09-27.
    """

    def test_a_machine_with_no_gl_is_a_skip(self):
        with pytest.raises(pytest.skip.Exception) as skipped:
            plugin.unavailable(GLUnavailable('glfw is not importable'))
        assert 'glfw is not importable' in str(skipped.value)

    def test_a_driver_that_has_stopped_ends_the_session(self, monkeypatch):
        monkeypatch.setattr(plugin, '_WORKER_SESSION', {})
        with pytest.raises(pytest.exit.Exception) as stopped:
            plugin.unavailable(DriverGone('the driver would not create a window'))
        assert 'would not create a window' in str(stopped.value)


class TestWhatAMarkerAsksFor:
    def test_a_profile_and_a_backend_are_read_off_it(self):
        asked = plugin.context_asked_for(
            _marker(profile='compatibility', backend='glut'))
        assert asked == {'OPENGLCONTEXT_PROFILE': 'compatibility',
                         'OPENGLCONTEXT_BACKEND': 'glut'}

    def test_the_rest_of_the_configuration_comes_through_too(self):
        """A test about a context kind usually needs the options that go with
        it, and splitting them across a marker and an import would put half the
        answer where nothing can restore it."""
        asked = plugin.context_asked_for(_marker(profile='core', shadows=0))
        assert asked['OPENGLCONTEXT_SHADOWS'] == '0'
        assert asked['OPENGLCONTEXT_PROFILE'] == 'core'

    def test_a_name_already_spelled_in_full_is_left_as_it_is(self):
        asked = plugin.context_asked_for(
            _marker(OPENGLCONTEXT_INSTANCE_MIN=3))
        assert asked == {'OPENGLCONTEXT_INSTANCE_MIN': '3'}

    def test_nothing_asked_for_is_nothing_set(self):
        assert plugin.context_asked_for(_marker()) == {}


class TestWhenItIsPassedOver:
    def test_a_backend_whose_toolkit_is_absent_is_skipped(self):
        reason = plugin.context_skip_reason(
            {'OPENGLCONTEXT_BACKEND': 'nosuchtoolkit'},
            available=lambda _name: False)
        assert reason and 'nosuchtoolkit' in reason

    def test_a_backend_that_is_there_runs(self):
        assert plugin.context_skip_reason(
            {'OPENGLCONTEXT_BACKEND': 'glfw'},
            available=lambda _name: True) is None

    def test_a_profile_this_driver_will_not_give_is_skipped(self):
        reason = plugin.context_skip_reason(
            {'OPENGLCONTEXT_PROFILE': 'compatibility'},
            available=lambda _name: True,
            profile_available=lambda _profile: 'this driver is core-only')
        assert reason == 'this driver is core-only'

    def test_a_profile_it_will_give_runs(self):
        assert plugin.context_skip_reason(
            {'OPENGLCONTEXT_PROFILE': 'core'},
            available=lambda _name: True,
            profile_available=lambda _profile: None) is None

    def test_asking_for_no_kind_in_particular_asks_no_questions(self):
        """An unmarked test must not open a probe window to be told it did not
        need one."""
        def refuse(*_args, **_named):            # pragma: no cover - not called
            raise AssertionError('nothing should have been asked')
        assert plugin.context_skip_reason(
            {}, available=refuse, profile_available=refuse) is None


class _marker:
    """What :func:`context_asked_for` reads of a marker, and nothing else.

    ``pytest.Mark`` is private, and a test that reaches for it is testing
    pytest's internals as well as this.
    """

    def __init__(self, **named):
        self.kwargs = named
