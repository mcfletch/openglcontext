"""The hidden window a test renders in, and the fixtures built on it.

:mod:`OpenGLContext.testing.glcontext` is what a test asks for a GL context
with, in this project and in one built on it, so what it promises is worth
holding to: the context is current when the body runs, the window is never
mapped, the sticky GLFW hints are reset before each one, and there is exactly
one way to find out that this machine cannot render at all.

Under ``OPENGLCONTEXT_TEST_WINDOWING=offscreen`` there is no window, so the
cases that ask GLFW about one are skipped there and say why. Everything about
the *context* -- that it is current, that it is the profile and the size asked
for -- is asked of both, through the backend-neutral helpers, since that is the
part the promise is really about.
"""
import sys
import builtins
import contextlib

import pytest
import numpy as np
from OpenGL.GL import (
    GL_VERSION,
    glGetString,
    GL_CONTEXT_FLAG_FORWARD_COMPATIBLE_BIT,
    GL_CONTEXT_FLAGS,
    glGetIntegerv,
    GL_CONTEXT_PROFILE_MASK,
    GL_CONTEXT_CORE_PROFILE_BIT,
    GL_COLOR_BUFFER_BIT,
    GL_RGB,
    GL_UNSIGNED_BYTE,
    glClear,
    glClearColor,
    glReadPixels,
    glViewport,
)

from OpenGLContext import backends
from OpenGLContext.render import immediate
from OpenGLContext.testing import glcontext
from OpenGLContext.testing.glcontext import (
    GLDescription,
    GLUnavailable,
    describe_gl,
    gl_available,
    hidden_window,
)

glfw_only = pytest.mark.skipif(
    glcontext.windowing() != 'glfw',
    reason='asks GLFW about a window, and %s=offscreen has none'
           % (glcontext.WINDOWING_VARIABLE,))


def _require(*profiles):
    """Skip unless this driver gives a context of each of ``profiles``."""
    for profile in profiles:
        reason = glcontext.profile_unavailable(profile)
        if reason:
            pytest.skip(reason)


def _require_windowless():
    """Skip unless this machine gives a windowless core context."""
    reason = glcontext.offscreen_unavailable('core')
    if reason:
        pytest.skip(reason)


class TestAskingForAContextThatCannotBeGiven:
    """Every refusal is one exception with a reason in it."""

    @glfw_only
    def test_no_glfw_is_a_reason_rather_than_an_import_error(self, monkeypatch):
        real = builtins.__import__

        def refuse(name, *args, **named):
            if name == 'glfw':
                raise ImportError('no glfw here')
            return real(name, *args, **named)

        monkeypatch.setattr(builtins, '__import__', refuse)
        monkeypatch.delitem(__import__('sys').modules, 'glfw', raising=False)
        with pytest.raises(GLUnavailable, match='glfw'):
            with hidden_window('nope'):
                pass                                   # pragma: no cover - never runs

    @glfw_only
    def test_a_driver_that_will_not_initialise_says_so(self, monkeypatch):
        glfw = pytest.importorskip('glfw')
        monkeypatch.setattr(glfw, 'init', lambda: False)
        with pytest.raises(GLUnavailable, match='init'):
            with hidden_window('nope'):
                pass                                   # pragma: no cover - never runs

    @glfw_only
    def test_a_window_the_driver_refuses_says_the_size_and_the_profile(
            self, monkeypatch):
        glfw = pytest.importorskip('glfw')
        monkeypatch.setattr(glfw, 'create_window',
                            lambda *_args, **_named: None)
        with pytest.raises(GLUnavailable, match='32x24 core'):
            with hidden_window('nope', size=(32, 24)):
                pass                                   # pragma: no cover - never runs

    @pytest.mark.usefixtures('desktop_gl')
    def test_a_profile_nobody_offers_is_a_programming_error(self):
        """Not a skip: a typo in a test's own arguments is not a machine that
        cannot render, and skipping it would hide the test forever."""
        with pytest.raises(ValueError, match='sideways'):
            with hidden_window('nope', profile='sideways'):
                pass                                   # pragma: no cover - never runs


class TestTheWindowItGives:
    def test_the_context_is_current_inside_the_block(self):
        _require('core')
        with hidden_window('current'):
            assert glGetString(GL_VERSION) is not None

    @glfw_only
    def test_it_is_never_mapped(self):
        glfw = pytest.importorskip('glfw')
        _require('core')
        with hidden_window('hidden') as window:
            if glcontext.backend() != 'glfw':
                # A CGL context has no window to be mapped or not.
                pytest.skip('there is no window under the %s backend'
                            % (glcontext.backend(),))
            assert not glfw.get_window_attrib(window, glfw.VISIBLE)

    def test_it_is_the_size_that_was_asked_for(self):
        _require('core')
        with hidden_window('sized', size=(96, 48)) as handle:
            assert glcontext.framebuffer_size(handle) == (96, 48)

    @glfw_only
    def test_a_hint_the_caller_names_reaches_the_window(self):
        """``hints`` is how a test asks for the one thing the arguments do not
        cover.

        The hint asked about here is a window attribute rather than a
        framebuffer format, because a format is negotiated: a driver answers
        ``ALPHA_BITS`` with the nearest pixel format it has, so a colour buffer
        asked for with no alpha arrives with eight bits of it on a desktop that
        offers nothing else, and the answer would say more about the driver
        than about whether the hint was passed on.

        A window attribute is GLFW's own question, so it is asked only of a
        window GLFW made.
        """
        glfw = pytest.importorskip('glfw')
        _require('core')
        with hidden_window('fixed', hints={'RESIZABLE': 0}) as window:
            if glcontext.backend() != 'glfw':
                pytest.skip('the context did not come from GLFW')
            assert not glfw.get_window_attrib(window, glfw.RESIZABLE)

    @glfw_only
    def test_a_hint_one_window_asked_for_is_not_given_to_the_next(self):
        """GLFW hints are process-global and sticky, so without a reset the
        window a test gets is the one the *previous* test asked for."""
        glfw = pytest.importorskip('glfw')
        _require('core')
        with hidden_window('fixed', hints={'RESIZABLE': 0}):
            pass
        with hidden_window('plain') as window:
            if glcontext.backend() != 'glfw':
                pytest.skip('the context did not come from GLFW')
            assert glfw.get_window_attrib(window, glfw.RESIZABLE)

    @pytest.mark.usefixtures('desktop_gl')
    def test_a_core_context_is_forward_compatible(self):
        """The same context :mod:`OpenGLContext.glfwcontext` opens for a real
        window, which asks for both together -- so a test exercises what ships
        rather than a context only a test ever gets. macOS gives no core context
        at all without it, and would skip every GL test in the suite instead."""
        _require('core')
        with hidden_window('forward'):
            flags = int(glGetIntegerv(GL_CONTEXT_FLAGS))
        assert flags & GL_CONTEXT_FLAG_FORWARD_COMPATIBLE_BIT

    def test_a_compatibility_context_is_not(self):
        """Forward-compatible means the deprecated entry points are gone, which
        is the whole of what a compatibility context is asked for."""
        _require('compatibility')
        with hidden_window('compat', profile='compatibility'):
            flags = int(glGetIntegerv(GL_CONTEXT_FLAGS))
        assert not flags & GL_CONTEXT_FLAG_FORWARD_COMPATIBLE_BIT

    def test_a_core_context_follows_a_compatibility_one(self):
        """The GLFW hints are process-global and sticky, so a window asked for
        as core after one asked for as compatibility would inherit the profile
        rather than take the one it asked for."""
        _require('core', 'compatibility')
        with hidden_window('compat-first', profile='compatibility'):
            pass
        with hidden_window('core-after'):
            mask = int(glGetIntegerv(GL_CONTEXT_PROFILE_MASK))
        assert mask & GL_CONTEXT_CORE_PROFILE_BIT


class TestWhetherThisMachineCanRenderAtAll:
    def test_it_is_worked_out_once(self, monkeypatch):
        """Every GL test module used to open a probe window of its own to
        decide whether to skip; the answer cannot change while the process
        lives, so it is asked for once."""
        monkeypatch.setattr(glcontext, '_DESCRIPTION', None)
        opened = []
        real = glcontext.hidden_window

        def counted(*args, **named):
            opened.append(args)
            return real(*args, **named)

        monkeypatch.setattr(glcontext, 'hidden_window', counted)
        first, second = gl_available(), gl_available()
        assert first is second
        assert len(opened) == 1

    def test_a_machine_with_no_gl_answers_no_rather_than_raising(
            self, monkeypatch):
        monkeypatch.setattr(glcontext, '_DESCRIPTION', None)

        def refuse(*_args, **_named):
            raise GLUnavailable('no GL here')

        monkeypatch.setattr(glcontext, 'hidden_window', refuse)
        assert gl_available() is False


class TestWhatTheRendererIs:
    """A CPU rasteriser draws the same picture as a GPU and takes a thousand
    times as long, so a test that measures speed has nothing to measure on one.
    :func:`describe_gl` is how the suite -- and a game's suite built on it --
    finds out which it has."""

    def _description(self, renderer):
        return GLDescription(vendor='Mesa', renderer=renderer, version='4.5')

    @pytest.mark.parametrize('renderer', [
        'llvmpipe (LLVM 20.1.2, 256 bits)',
        'softpipe',
        'kms_swrast',
        'SwiftShader Device (Subzero)',
        'Apple Software Renderer',
        'GDI Generic',
    ])
    def test_a_cpu_rasteriser_is_recognised(self, renderer):
        assert self._description(renderer).software

    @pytest.mark.parametrize('renderer', [
        'Radeon 8060S Graphics (radeonsi, gfx1151)',
        'NVIDIA GeForce RTX 3060 Ti/PCIe/SSE2',
        'Mesa Intel(R) Iris(R) Xe Graphics',
        'Apple M1 Pro',
    ])
    def test_a_gpu_is_not(self, renderer):
        assert not self._description(renderer).software

    def test_a_renderer_that_says_nothing_is_taken_for_a_gpu(self):
        """The safer answer: treating a GPU as software only skips tests that
        would have run, while the reverse asserts a speed nothing can reach."""
        assert not self._description('').software

    def test_it_names_the_renderer_it_describes(self):
        assert 'llvmpipe' in repr(self._description('llvmpipe (LLVM 20)'))

    def test_this_machine_is_described_or_reported_as_having_no_gl(self):
        description = describe_gl()
        if description is None:
            pytest.skip('no GL on this machine')
        assert description.renderer and description.version

    def test_it_is_worked_out_once(self, monkeypatch):
        """It costs a window, and the answer cannot change while the process
        lives."""
        monkeypatch.setattr(glcontext, '_DESCRIPTION', None)
        opened = []
        real = glcontext.hidden_window

        def counted(*args, **named):
            opened.append(args)
            return real(*args, **named)

        monkeypatch.setattr(glcontext, 'hidden_window', counted)
        first, second = describe_gl(), describe_gl()
        assert first is second
        assert len(opened) == 1

    def test_a_machine_with_no_gl_describes_nothing_rather_than_raising(
            self, monkeypatch):
        monkeypatch.setattr(glcontext, '_DESCRIPTION', None)

        def refuse(*_args, **_named):
            raise GLUnavailable('no GL here')

        monkeypatch.setattr(glcontext, 'hidden_window', refuse)
        assert describe_gl() is None

    def test_being_able_to_render_is_the_same_question(self, monkeypatch):
        """``gl_available`` and ``describe_gl`` must not disagree, and must not
        open two probe windows to answer the one question."""
        monkeypatch.setattr(glcontext, '_DESCRIPTION', None)
        assert gl_available() is (describe_gl() is not None)


class TestTheFixtures:
    """What a test in another project gets by turning the plugin on."""

    @pytest.mark.usefixtures('gl_context')
    def test_gl_context_is_current(self):
        assert glGetString(GL_VERSION) is not None

    def test_gl_window_makes_the_window_it_is_asked_for(self, gl_window):
        handle = gl_window('factory', size=(80, 40))
        assert glcontext.framebuffer_size(handle) == (80, 40)

    def test_two_windows_can_be_alive_at_once(self, gl_window):
        """A resource cached against one context must not be handed to the
        next, and a test that proves it needs both windows at the same time."""
        first = gl_window('one')
        second = gl_window('two')
        assert first != second


class TestChoosingHowAContextIsMade:
    """``OPENGLCONTEXT_TEST_WINDOWING`` is read here and nowhere else, so a
    suite cannot half-select a windowing mode."""

    def test_nothing_asked_for_is_a_hidden_window(self):
        assert glcontext.windowing({}) == 'glfw'

    def test_an_empty_setting_is_the_same_as_none(self):
        """What an unexported shell variable expands to."""
        assert glcontext.windowing(
            {glcontext.WINDOWING_VARIABLE: ''}) == 'glfw'

    @pytest.mark.parametrize('name', glcontext.WINDOWINGS)
    def test_each_name_is_accepted(self, name):
        assert glcontext.windowing({glcontext.WINDOWING_VARIABLE: name}) == name

    def test_it_is_read_case_and_space_insensitively(self):
        assert glcontext.windowing(
            {glcontext.WINDOWING_VARIABLE: '  OFFSCREEN '}) == 'offscreen'

    def test_a_name_nobody_offers_is_refused_with_the_whole_list(self):
        """A typo here would otherwise select the default silently, and a run
        meant to prove the windowless path works would prove nothing."""
        with pytest.raises(ValueError) as raised:
            glcontext.windowing({glcontext.WINDOWING_VARIABLE: 'sideways'})
        for name in glcontext.WINDOWINGS:
            assert name in str(raised.value)


class TestARefusalThatFollowsSurfacesThisProcessHad:
    """A driver that stops handing out contexts part-way through a run.

    Every GL test after it fails, in that process, for a reason that is not in
    any of them: on Windows a display driver reset (a Display 4101 in the
    system log) takes the process's contexts with it and refuses new ones. The
    first refusal is where that gets said, since a run of it reports the driver
    rather than the code under test.
    """

    @pytest.fixture(autouse=True)
    def _nothing_given_yet(self, monkeypatch):
        monkeypatch.setattr(glcontext, '_given', 0)

    def test_the_first_refusal_is_a_machine_without_gl(self):
        with pytest.raises(GLUnavailable) as refused:
            glcontext.refuse('no window')
        assert str(refused.value) == 'no window'
        assert not isinstance(refused.value, glcontext.DriverGone)

    def test_a_refusal_after_one_is_the_driver_having_stopped(self):
        glcontext.given_a_surface()
        glcontext.given_a_surface()
        with pytest.raises(glcontext.DriverGone) as gone:
            glcontext.refuse('no window')
        said = str(gone.value)
        assert said.startswith('no window, having been given 2 in this process')
        assert 'display driver reset' in said
        assert '4101' in said

    def test_the_driver_having_stopped_is_still_a_gl_being_unavailable(self):
        """A caller that has not been taught the difference keeps its old
        behaviour rather than seeing an exception it does not catch."""
        glcontext.given_a_surface()
        with pytest.raises(GLUnavailable):
            glcontext.refuse('no window')

    def test_what_refused_it_is_carried_as_the_cause(self):
        glcontext.given_a_surface()
        cause = RuntimeError('wglCreateContextAttribsARB refused')
        with pytest.raises(glcontext.DriverGone) as gone:
            glcontext.refuse('no context', cause)
        assert gone.value.__cause__ is cause

    def test_the_count_is_what_this_process_was_given(self):
        assert glcontext.surfaces_given() == 0
        glcontext.given_a_surface()
        assert glcontext.surfaces_given() == 1


class TestWhichPlatformsRenderWithoutAWindow:
    @pytest.mark.parametrize('platform', ['win32', 'cygwin'])
    def test_windows_renders_on_a_pbuffer(self, platform):
        assert glcontext.offscreen_backend(platform) == 'wgl'

    @pytest.mark.parametrize('platform', ['linux', 'linux2'])
    def test_linux_renders_on_an_egl_pbuffer(self, platform):
        assert glcontext.offscreen_backend(platform) == 'egl'

    @pytest.mark.parametrize('platform', ['darwin'])
    def test_a_platform_with_no_backend_here_says_so(self, platform):
        """Said rather than guessed: opening a window for a caller who asked
        for none is worse than refusing."""
        assert glcontext.offscreen_backend(platform) is None

    def test_a_mapped_platform_has_a_provider_behind_it(self):
        """A name in the map must have code answering to it.

        :func:`offscreen_window` turns both "no backend for this platform" and
        "no provider for that backend" into :class:`GLUnavailable`, and the
        cases below skip on one, so a platform mapped to a backend nobody
        implemented would read as a skipped suite rather than a missing one.
        """
        backend = glcontext.offscreen_backend()
        if backend is None:
            pytest.skip('no windowless backend for %s' % (sys.platform,))
        try:
            with glcontext.offscreen_window('provider'):
                pass
        except GLUnavailable as err:
            assert 'no provider' not in str(err), str(err)

    def test_it_reads_the_platform_by_default(self):
        assert glcontext.offscreen_backend() == glcontext.offscreen_backend(
            sys.platform)

    def test_asking_for_one_where_there_is_none_names_the_variable(
            self, monkeypatch):
        monkeypatch.setattr(glcontext, 'offscreen_backend', lambda: None)
        with pytest.raises(GLUnavailable, match=glcontext.WINDOWING_VARIABLE):
            with glcontext.offscreen_window('nope'):
                pass                                   # pragma: no cover - never runs

    def test_no_egl_binding_is_a_reason(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'offscreen_backend', lambda: 'egl')
        monkeypatch.setitem(sys.modules, 'OpenGLContext.backends.windowing.egl', None)
        with pytest.raises(GLUnavailable, match='no EGL here'):
            with glcontext.offscreen_window('nope'):
                pass                                   # pragma: no cover - never runs

    def test_an_engine_module_that_does_not_import_is_not_a_reason(
            self, monkeypatch):
        """The EGL binding is here, so the failure is a defect in the engine,
        and reads as one rather than as a machine without EGL."""
        # `exc_type`: PyOpenGL's EGL module is there and raises ImportError
        # where the platform has no EGL library, which is a machine to skip on
        # rather than an import to report.
        pytest.importorskip('OpenGL.EGL', exc_type=ImportError)
        monkeypatch.setattr(glcontext, 'offscreen_backend', lambda: 'egl')
        monkeypatch.setitem(sys.modules, 'OpenGLContext.windowsystem.egl', None)
        with pytest.raises(ImportError) as raised:
            with glcontext.offscreen_window('nope'):
                pass                                   # pragma: no cover - never runs
        assert not isinstance(raised.value, GLUnavailable)


@pytest.mark.skipif(glcontext.offscreen_backend() is None,
                    reason='no windowless GL backend on this platform')
class TestTheWindowlessContext:
    """The same promises as the hidden window, with no window behind them."""

    def test_the_context_is_current_inside_the_block(self):
        _require_windowless()
        with glcontext.offscreen_window('current'):
            assert glGetString(GL_VERSION) is not None

    def test_it_is_the_size_that_was_asked_for(self):
        _require_windowless()
        with glcontext.offscreen_window('sized', size=(96, 48)) as handle:
            assert glcontext.framebuffer_size(handle) == (96, 48)

    def test_it_is_the_profile_that_was_asked_for(self):
        _require_windowless()
        with glcontext.offscreen_window('core'):
            mask = int(glGetIntegerv(GL_CONTEXT_PROFILE_MASK))
        assert mask & GL_CONTEXT_CORE_PROFILE_BIT

    def test_a_frame_drawn_into_it_reads_back(self):
        """A context that creates cleanly and draws nothing is still a context,
        so this asks for the pixels."""
        _require_windowless()
        with glcontext.offscreen_window('drawn', size=(32, 16)):
            glViewport(0, 0, 32, 16)
            glClearColor(0.0, 1.0, 0.0, 1.0)
            glClear(GL_COLOR_BUFFER_BIT)
            raw = glReadPixels(0, 0, 32, 16, GL_RGB, GL_UNSIGNED_BYTE)
        pixels = np.frombuffer(bytes(raw), dtype=np.uint8).reshape(16, 32, 3)
        assert float(pixels[..., 1].mean()) > 250

    def test_two_can_be_alive_at_once(self):
        """A resource cached against one context must not be handed to the
        next, and a test that proves it needs both at the same time."""
        _require_windowless()
        with glcontext.offscreen_window('one') as first:
            with glcontext.offscreen_window('two') as second:
                assert first is not second
                glcontext.make_current(first)
                glcontext.make_current(second)

    def test_a_hint_is_ignored_rather_than_refused(self):
        """``hints`` is GLFW's vocabulary and means nothing without a window;
        a caller passing one is asking about a window it said it did not
        want. The context is the one the same call without it gives."""
        _require_windowless()
        with glcontext.offscreen_window('hinted', size=(40, 20),
                                        hints={'RESIZABLE': 0}) as handle:
            assert glGetString(GL_VERSION) is not None
            assert glcontext.framebuffer_size(handle) == (40, 20)


class TestWhetherAWindowlessContextCanBeHad:
    """Asked once per profile, of :func:`offscreen_window` itself."""

    @pytest.fixture(autouse=True)
    def nothing_remembered(self, monkeypatch):
        monkeypatch.setattr(glcontext, '_OFFSCREEN_REFUSALS', {})

    def test_it_is_worked_out_once_per_profile(self, monkeypatch):
        opened = []

        @contextlib.contextmanager
        def offscreen(_title, profile='core', **_named):
            opened.append(profile)
            yield object()

        monkeypatch.setattr(glcontext, 'offscreen_window', offscreen)
        for profile in ('core', 'core', 'compatibility'):
            assert glcontext.offscreen_unavailable(profile) is None
        assert opened == ['core', 'compatibility']

    def test_a_refusal_is_the_reason_to_skip(self, monkeypatch):
        def refuse(_title, _profile='core', **_named):
            raise GLUnavailable('no EGL here')

        monkeypatch.setattr(glcontext, 'offscreen_window', refuse)
        reason = glcontext.offscreen_unavailable('core')
        assert 'core' in reason and 'no EGL here' in reason

    def test_any_other_failure_is_not_a_reason(self, monkeypatch):
        """A defect in the offscreen path fails the test that asked, rather
        than reading as a machine without the backend."""
        def broken(_title, _profile='core', **_named):
            raise TypeError('a defect')

        monkeypatch.setattr(glcontext, 'offscreen_window', broken)
        with pytest.raises(TypeError, match='a defect'):
            glcontext.offscreen_unavailable('core')


class TestPyOpenGLIsToldTheContext:
    """A window system names each context it makes current to PyOpenGL, and the test windows do the same."""

    def test_a_window_is_bound_as_it_opens_and_forgotten_as_it_closes(self, monkeypatch, desktop_gl):
        _require('core')
        backend = backends.for_api('gl')
        told = []
        bind, forget = backend.bind_context, backend.forget_context

        def bound(handle):
            told.append(('bind', handle))
            bind(handle)

        def forgotten(handle):
            told.append(('forget', handle))
            forget(handle)

        monkeypatch.setattr(backend, 'bind_context', bound)
        monkeypatch.setattr(backend, 'forget_context', forgotten)
        with hidden_window('told', size=(16, 16)):
            handle = backend.context_key()
            assert handle
        assert told == [('bind', handle), ('forget', handle)]

    def test_a_context_made_current_by_hand_is_bound(self, monkeypatch, desktop_gl):
        _require('core')
        backend = backends.for_api('gl')
        told = []
        bind = backend.bind_context
        with hidden_window('first', size=(16, 16)) as first, hidden_window('second', size=(16, 16)):
            monkeypatch.setattr(backend, 'bind_context', lambda handle: (told.append(handle), bind(handle)))
            glcontext.make_current(first)
            assert told == [backend.context_key()]

    def test_the_second_window_reports_the_gl_errors_of_its_own_context(self):
        """GL_LIGHTING is an invalid enum in a core context; PyOpenGL says so in the window opened after another."""
        _require('core')
        for _ in range(3):
            with hidden_window('core', size=(16, 16)):
                assert immediate.compatibility_context() is False


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
