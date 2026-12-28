"""A hidden GL window for a test that renders in-process.

A test that exercises a pass, a shader or a node directly -- rather than by
running a script in a subprocess -- needs a current GL context and nothing else
of a window. :func:`hidden_window` gives it one and takes it away again::

    from OpenGLContext.testing.glcontext import hidden_window

    with hidden_window('bloom', size=(96, 96)):
        ...                                    # the context is current here

Under pytest, ask for the ``gl_context`` fixture instead and let
:mod:`OpenGLContext.testing.plugin` do this; the plugin turns
:class:`GLUnavailable` into a skip, which is what a machine with no GL target
should get.

**The window is never mapped.** A suite with hundreds of GL tests in it would
otherwise flash hundreds of windows over whatever the person running it is
doing and steal focus while they type. A hidden window renders and reads back
identically -- every ``glReadPixels`` sees the same pixels -- and on Wayland it
is also the only way a swap is guaranteed not to block on a compositor that has
nothing to show.

**The hints are reset first.** GLFW window hints are process-global and sticky,
so without :func:`glfw.default_window_hints` a context asked for as core would
be handed to the next caller who wanted compatibility.

**Or no window at all.** ``OPENGLCONTEXT_TEST_WINDOWING=offscreen`` renders on
a surface the display driver allocates rather than on a hidden window, so the
suite runs where there is no windowing toolkit to open one with -- see
:func:`windowing` for which platforms provide one. What a test gets is the same
either way: a current context of the profile and size it asked for. What
differs is the handle yielded, so a test reaching past the context to the
window it came from asks :func:`windowing` first; :func:`make_current`,
:func:`release_current` and :func:`framebuffer_size` cover what one is usually
reached for and work under both.

:func:`describe_gl` says what the GL here is -- vendor, renderer, version, and
whether it rasterises on the CPU. It opens one probe window for the process and
remembers the answer, and :func:`gl_available` is the same question asked as a
yes or a no.
"""
from __future__ import annotations

import contextlib
import functools
import gc
import importlib
import os
import socket
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, NoReturn, Optional, cast

from OpenGLContext import backends, contextresources, renderoptions
from OpenGLContext.render import api as render_api
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.windowsystem.glfwdestroy import destroy_window


def _gl_backend() -> render_backend.GLFamilyBackend:
    """The desktop GL backend, which a test context's probes of its own context go through."""
    return cast(render_backend.GLFamilyBackend, backends.for_api('gl'))


def _gl() -> Any:
    """The binding the desktop GL backend draws through."""
    return backends.binding('gl')


def _bind_current(api: str = 'gl') -> None:
    """Tell PyOpenGL that the context just made current is the one the thread draws through.

    A window system does this as each of its contexts is made current
    (``Context.bindContextResources``).  A test window is made current by the
    toolkit alone, so without this PyOpenGL keeps reading errors the way the
    previous context had them set up, and a GL error of the new context goes
    unreported.
    """
    backend = backends.for_api(api)
    handle = backend.context_key()
    if handle is not None:
        backend.bind_context(handle)


def _retire_current(api: str = 'gl') -> None:
    """Let go of what the engine and PyOpenGL hold for the context that is current, before it is destroyed."""
    backend = backends.for_api(api)
    handle = backend.context_key()
    contextresources.context_lost()
    if handle is not None:
        backend.forget_context(handle)

#: The profile names :func:`hidden_window` accepts. ``'core'`` is the profile
#: the shader passes want; ``'compatibility'`` additionally has the
#: fixed-function state (``GL_LIGHTING`` and friends) the legacy render arms
#: touch; ``'any'`` leaves the choice to the driver, which is what a test that
#: only needs *a* context should ask for.
PROFILES = ('core', 'compatibility', 'any')

#: The GL version asked for by default: the floor for the core-profile passes
#: and for GLSL 330, which is what every shader here is written against.
DEFAULT_VERSION = (3, 3)

#: The default window size. Big enough to read a rendered shape back out of and
#: small enough that a few hundred of them cost nothing.
DEFAULT_SIZE = (64, 64)

#: Substrings that mark a ``GL_RENDERER`` string as a CPU rasteriser: Mesa's
#: three, Google's, Apple's fallback and Microsoft's. Matched case-insensitively,
#: because a renderer appends its version and build details to the name.
SOFTWARE_RENDERER_NAMES = (
    'llvmpipe', 'softpipe', 'swrast', 'swiftshader', 'lavapipe',
    'software', 'gdi generic',
)

#: Environment variable naming how a test's context is made: ``'glfw'`` for a
#: hidden window, ``'offscreen'`` for no window at all.
WINDOWING_VARIABLE = 'OPENGLCONTEXT_TEST_WINDOWING'

#: The values it may take.
WINDOWINGS = ('glfw', 'offscreen')

#: Which offscreen backend each platform has, by the prefix ``sys.platform``
#: takes there. Windows renders on a WGL pbuffer; a platform absent from this
#: has no windowless path here and says so rather than opening a window the
#: caller asked not to have.
OFFSCREEN_BY_PLATFORM = (
    ('linux', 'egl'),
    ('win32', 'wgl'),
    ('cygwin', 'wgl'),
)


class GLUnavailable(RuntimeError):
    """No GL context could be created here.

    Carries the reason -- no ``glfw``, no display, a driver that refused the
    profile -- so a caller can report it rather than a bare failure.
    """


class DriverGone(GLUnavailable):
    """The driver gave this process contexts and has stopped giving them.

    What a display driver reset looks like from inside the process: every
    later context is refused, in this process alone, until it ends. A caller
    that skips for :class:`GLUnavailable` -- a machine that has no GL to give
    -- has something else to do with this one, since the tests after it would
    each report the driver rather than themselves.
    """


#: How many GL surfaces this process has been given. A driver that refuses one
#: having given out none is a machine without GL; the same refusal after fifty
#: is a driver that has stopped, and :func:`refuse` tells them apart.
_given = 0


def given_a_surface() -> None:
    """Record that this process was given a context or a window."""
    global _given
    _given += 1


def surfaces_given() -> int:
    """How many contexts and windows this process has been given."""
    return _given


def refuse(what: str, cause: BaseException | None = None) -> NoReturn:
    """Raise for a refused surface: :class:`DriverGone` where there were some.

    ``what`` says what was refused. Where this process has been given surfaces
    already, the reason carries that count and where to look for the reset, so
    the first refusal says why the rest of the run is about the driver.
    """
    if not _given:
        raise GLUnavailable(what) from cause
    raise DriverGone(
        '%s, having been given %d in this process: the driver has stopped '
        'handing them out, which is what a display driver reset looks like '
        'from here (on Windows, a Display event 4101 in the system log, '
        '"stopped responding and has successfully recovered"). Every GL test '
        'after it in this process would answer for the driver rather than for '
        'itself.' % (what, _given)) from cause


def windowing(environ: Mapping[str, str] | None = None) -> str:
    """How a context is made here: ``'glfw'`` or ``'offscreen'``.

    A test that reaches past the context to the window it came from -- to ask
    GLFW what the window's attributes are, or to hand the handle back to GLFW
    -- has nothing to reach for under ``'offscreen'``, and asks this so it can
    skip rather than fail. Everything that only needs *a* current context needs
    neither the question nor the answer.
    """
    if environ is None:
        environ = os.environ
    asked = (environ.get(WINDOWING_VARIABLE, '') or '').strip().lower()
    if not asked:
        return 'glfw'
    if asked not in WINDOWINGS:
        raise ValueError(
            '%s=%r is not recognised (expected one of %s)'
            % (WINDOWING_VARIABLE, asked, ', '.join(WINDOWINGS)))
    return asked


#: Where a local X server's socket is, which is where a client looks for it.
X_SOCKETS = '/tmp/.X11-unix'

#: The first TCP port X displays are numbered from.
X_PORT = 6000

#: What is run to find out whether a display can be opened: a client that
#: builds a window and takes it down again.
X_CLIENT = 'import tkinter; tkinter.Tk().destroy()'


def display_answers(name: str | None = None,
                    directory: str = X_SOCKETS, timeout: float = 30.0) -> bool:
    """Whether a client can open ``name`` (by default ``$DISPLAY``).

    A test that needs an X server -- the Tk and GLUT demos do -- asks this
    rather than whether ``DISPLAY`` is set, so it skips where there is no
    server and runs where there is. The name alone says nothing: a machine
    often carries a socket left behind by a server that has gone, and a
    display that cannot be opened then fails a test rather than skipping it.

    A connection to the socket is what rules out a display nothing serves.
    Where something does answer, a client is run to see whether it is a server
    this process may use -- being listened to is not being let in, and the
    authority a client needs is the client's own business.  With no client to
    run, a display that accepts a connection is taken at its word.  The client
    runs once per display in a process while it succeeds, several test modules
    asking at import; one that failed is tried again after
    :data:`RETRY_SECONDS`.
    """
    display = (os.environ.get('DISPLAY', '') if name is None else name).strip()
    if not _display_listens(display, directory, min(timeout, 2.0)):
        return False
    try:
        import tkinter
    except ImportError:
        return True
    return _client_opens(display, timeout)


#: The platforms whose windows come from the platform itself rather than from
#: an X server, so that there is no display for a client to name.
WITHOUT_X = ('win32', 'darwin')

#: Seconds before a display whose client failed is tried again.  One that
#: opened a window is taken at its word for the rest of the run.
RETRY_SECONDS = 10.0

#: Whether a client opened a window on each display, and when it was tried.
_OPENED: dict[str, tuple[bool, float]] = {}


def client_opens_a_window(timeout: float = 30.0) -> bool:
    """Whether a client can open a window on this machine.

    Where the windows come from an X server this is :func:`display_answers`:
    ``$DISPLAY`` has to name a server that is there and that lets this process
    in. On Windows and macOS the windows come from the platform itself and
    there is no display to name, so what is asked is whether a client opens
    one -- which is what a test of Tk or GLUT needs to know, and is not a
    question about X anywhere.
    """
    if sys.platform not in WITHOUT_X:
        return display_answers(timeout=timeout)
    try:
        import tkinter                     # noqa: F401 the client run below
    except ImportError:
        # Nothing to run, so the platform is taken at its word, as a display
        # that accepts a connection is in `display_answers`.
        return True
    return _client_opens('', timeout)


def _client_opens(display: str, timeout: float) -> bool:
    """Whether a client opens a window on ``display``.

    Tried once per display while it answers, and again after
    :data:`RETRY_SECONDS` where it did not: a client timing out under load is
    not the answer for the rest of the run.
    """
    now = time.monotonic()
    remembered = _OPENED.get(display)
    if remembered is not None and (remembered[0] or now - remembered[1] < RETRY_SECONDS):
        return remembered[0]
    import subprocess
    try:
        opened = subprocess.run(
            [sys.executable, '-c', X_CLIENT], capture_output=True,
            timeout=timeout, env=dict(os.environ, DISPLAY=display))
        answer = opened.returncode == 0
    except (OSError, subprocess.SubprocessError):
        answer = False
    _OPENED[display] = (answer, now)
    return answer


def _display_listens(display: str, directory: str, timeout: float) -> bool:
    """Whether anything is listening where ``display`` says a server would be.

    A display naming a host is a TCP port anywhere.  One naming none is the
    platform's local transport, which is a socket in ``directory`` where there
    are Unix domain sockets and is nothing at all on Windows, so a host-less
    display answers False there.
    """
    host, colon, screen = display.rpartition(':')
    if not colon:
        return False
    try:
        number = int(screen.split('.')[0] or 0)
    except ValueError:
        return False
    try:
        if host and host != 'unix':
            with socket.create_connection((host, X_PORT + number), timeout):
                return True
        elif sys.platform == 'win32':
            return False
        else:
            connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                connection.settimeout(timeout)
                connection.connect(os.path.join(directory, 'X%d' % number))
            finally:
                connection.close()
        return True
    except (OSError, ValueError):
        return False


def offscreen_backend(platform: str | None = None) -> str | None:
    """The windowless backend this platform has, or ``None`` where it has none.

    ``platform`` defaults to ``sys.platform``; pass one to ask about another,
    which is what lets the mapping be checked anywhere.
    """
    if platform is None:
        platform = sys.platform
    for prefix, name in OFFSCREEN_BY_PLATFORM:
        if platform.startswith(prefix):
            return name
    return None


def _glfw() -> Any:
    """The ``glfw`` module, or :class:`GLUnavailable` saying it is not here.

    Imported on use rather than at module import: this module is loaded by a
    pytest plugin, and a project whose tests never touch GL should not pay for
    a windowing library to find that out.
    """
    try:
        import glfw
    except Exception as err:                       # pragma: no cover - needs no glfw
        raise GLUnavailable('glfw is not importable: %s' % (err,)) from err
    return glfw


def _apply_hints(glfw: Any, profile: str, version: Sequence[int],
                 forward_compatible: bool, hints: Mapping[str, int] | None) -> None:
    """Ask for the window this context should be, from a clean slate."""
    if profile not in PROFILES:
        raise ValueError('profile must be one of %r, not %r' % (PROFILES, profile))
    glfw.default_window_hints()
    glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
    # Undecorated as well as unmapped, because a caption bar carries a minimum
    # width: Windows widens a decorated 96px window to fit the system menu and
    # the close button, and the framebuffer -- what a capture reads back -- comes
    # back wider than the size asked for.  Nothing shows this window a frame.
    glfw.window_hint(glfw.DECORATED, glfw.FALSE)
    if profile != 'any':
        major, minor = version
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, major)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, minor)
        glfw.window_hint(glfw.OPENGL_PROFILE,
                         glfw.OPENGL_CORE_PROFILE if profile == 'core'
                         else glfw.OPENGL_COMPAT_PROFILE)
    # Core implies forward-compatible, which is the pair
    # :mod:`OpenGLContext.windowsystem.glfw` asks a real window for -- so a test gets
    # the context the engine ships rather than one only a test ever sees. It is
    # also the only core context macOS offers: without the flag the driver
    # refuses the request, and every GL test on that platform would skip.
    if forward_compatible or profile == 'core':
        glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
    for name, value in (hints or {}).items():
        glfw.window_hint(getattr(glfw, name), value)


def _check_compatibility(glfw: Any, window: Any) -> None:
    """Refuse a core-only context handed back to a caller who asked for compat.

    A driver may answer a compatibility request with a core context, and the
    fixed-function enums the legacy render arms touch are then invalid -- which
    surfaces much later as an unrelated GL error. ``GL_LIGHTING`` is the cheapest
    thing to ask about, so ask.
    """
    if not _gl_backend().compatibility_context():
        destroy_window(glfw, window)
        raise GLUnavailable(
            'the driver gave a core-only context where compatibility was '
            'asked for; GL_LIGHTING is unavailable')


#: Which GLFW hint names a buffer CGL also takes, and what CGL calls it.
_CGL_BUFFER_HINTS = {
    'ALPHA_BITS': 'alpha_size',
    'DEPTH_BITS': 'depth_size',
    'STENCIL_BITS': 'stencil_size',
    'SAMPLES': 'samples',
}


def cgl_profile_for(profile: str, version: Sequence[int]) -> str:
    """The CGL profile serving this request, or say why there is none.

    macOS offers a legacy 2.1 profile, a 3.2 core one and a 4.1 core one, and
    no compatibility profile above 2.1 -- so a request for the fixed-function
    pipeline at 3.3 is refused rather than served with a 2.1 context, which
    would let the test pass having exercised something else.
    """
    major, minor = version
    if profile == 'any':
        return 'legacy'
    if profile == 'compatibility':
        raise GLUnavailable(
            'macOS has no compatibility profile above 2.1, and %d.%d was asked '
            'for; the fixed-function paths cannot run here' % (major, minor))
    if (major, minor) >= (4, 1):
        return 'core4'
    if (major, minor) >= (3, 2):
        return 'core3'
    raise GLUnavailable(
        'a core profile below 3.2 does not exist; %d.%d was asked for'
        % (major, minor))


def cgl_buffer_sizes(hints: Mapping[str, int] | None) -> dict:
    """The CGL buffer sizes a caller's GLFW hints ask for.

    A hint CGL has no answer for is refused rather than dropped: a test that
    asked for something and did not get it is a test that passed for the wrong
    reason.
    """
    sizes = {}
    for name, value in (hints or {}).items():
        if name not in _CGL_BUFFER_HINTS:
            raise GLUnavailable(
                'the %s hint has no CGL equivalent, so this window cannot be '
                'made without one' % (name,))
        sizes[_CGL_BUFFER_HINTS[name]] = value
    return sizes


class OffscreenWindow:
    """What :func:`hidden_window` yields where there is no window.

    A CGL context has no drawable and so no framebuffer zero; ``target`` is the
    framebuffer object standing in for one, and is bound while this is current.
    ``size`` is what a caller asks :func:`framebuffer_size` for.
    """

    __slots__ = ('context', 'size', 'target')

    def __init__(self, context: Any, target: Any, size: Sequence[int]) -> None:
        self.context = context
        self.target = target
        self.size = tuple(size)

    def __repr__(self) -> str:
        width, height = self.size
        return '<%s %dx%d>' % (self.__class__.__name__, width, height)


def color_buffer_attachment() -> Any:
    """Which attachment of the drawing framebuffer holds its colour.

    A window's is ``GL_BACK_LEFT``; an offscreen target's is
    ``GL_COLOR_ATTACHMENT0``, since it is a framebuffer object. A test asking
    the framebuffer about its own colour buffer has to name the right one.
    """
    gl = _gl()
    if _BACKEND == 'cgl':
        return gl.GL_COLOR_ATTACHMENT0
    return gl.GL_BACK_LEFT


def framebuffer_size(window: Any) -> tuple:
    """How big the framebuffer of ``window`` is, whichever backend made it.

    A test that wants to know should not have to know what made the context.
    """
    if isinstance(window, OffscreenWindow):
        return window.size
    if hasattr(window, 'width'):
        # A windowless context of the platform's own -- a WGL pbuffer -- which
        # was allocated at a size rather than being asked for one.
        return (window.width, window.height)
    glfw = _glfw()
    return tuple(glfw.get_framebuffer_size(window))


#: 'glfw', 'cgl', or None until something has been created.
_BACKEND: str | None = None


def backend() -> str | None:
    """Which backend made the contexts in this process, once one has been.

    ``'glfw'`` for a hidden window, ``'cgl'`` where GLFW could make no context
    and CGL did, ``'offscreen'`` for the platform's windowless surface where
    the run asked for no window at all, and None before anything has been
    made.  A test asks this where it is about to do something only one of them
    can answer -- a GLFW window attribute, say.
    """
    return _BACKEND


@contextlib.contextmanager
def _cgl_window(size: Sequence[int], profile: str, version: Sequence[int],
                hints: Mapping[str, int] | None) -> Iterator[Any]:
    """A CGL context with an offscreen target bound, current for the body."""
    try:
        from OpenGLContext.backends.windowing import cgl as cgl_binding
    except ImportError as err:                     # pragma: no cover - old PyOpenGL
        raise GLUnavailable('this PyOpenGL has no CGL: %s' % (err,)) from err
    cgl_profile = cgl_profile_for(profile, version)
    sizes = cgl_buffer_sizes(hints)
    width, height = size
    # The pixel format is not what a caller reads back from: with no drawable
    # there is nothing behind it, and the target below is the framebuffer that
    # answers.  So a request for no alpha has to reach the target's own format.
    CGL = cgl_binding.CGL
    color_format = cgl_binding.RGB8 if sizes.get('alpha_size') == 0 else cgl_binding.RGBA8
    try:
        with CGL.headless_context(profile=cgl_profile, **sizes) as context:
            target = CGL.OffscreenTarget(width, height, color_format=color_format)
            try:
                with render_backend.use(backends.for_api('gl')):
                    _bind_current()
                    yield OffscreenWindow(context, target, (width, height))
            finally:
                _retire_current()
                target.release()
    except CGL.CGLError as err:
        raise GLUnavailable('no CGL %s context here: %s'
                            % (cgl_profile, err)) from err


@contextlib.contextmanager
def _egl_pbuffer(size: Sequence[int], profile: str, version: Sequence[int],
                 forward_compatible: bool, api: str = 'gl') -> Iterator[Any]:
    """A GL context on an EGL pbuffer, current for the body.

    The windowless path on Linux.  EGL renders on a *device* rather than on a
    display server, so this needs neither a window nor a session; the hidden
    GLFW window the suite otherwise uses needs a windowing library and a
    display server.
    """
    # The binding alone is asked about: an engine module that fails to import
    # where the binding is here is a defect, not a machine without EGL.
    try:
        importlib.import_module('OpenGLContext.backends.windowing.egl')  # only the availability of the binding is asked
    except ImportError as err:
        raise GLUnavailable('no EGL here: %s' % (err,)) from err
    from OpenGLContext.windowsystem.egl import EGLContextError, PbufferContext
    width, height = size
    try:
        context = PbufferContext(
            width=width, height=height,
            # 'any' means "a context, whichever kind", and names no version:
            # below GL 3.2 there is no profile mask to ask about.
            profile=profile,
            version=tuple(version),
            # Core implies forward-compatible here for the reason it does on a
            # window: it is the pair the engine's own backends ask for, and a
            # test must get the same context whichever mode the run is in.
            forwardCompatible=forward_compatible or profile == 'core',
            api=api,
        )
    except EGLContextError as err:
        refuse('the driver would not give a %dx%d %s offscreen context: %s'
               % (width, height, profile if api == 'gl' else 'OpenGL ES', err), err)
    given_a_surface()
    try:
        with render_backend.use(backends.for_api(api)):
            _bind_current(api)
            yield context
    finally:
        # Made current again first: the caches let go of whichever context is
        # current, and a caller that opened two and released the inner one has
        # left none current by the time this runs -- so the outer one's names
        # would outlive it.  A suite opens hundreds of these in one process,
        # which is the setting in which a driver hands the same address out
        # again.
        try:
            context.make_current()
        except Exception:                      # pragma: no cover - a lost context
            pass
        _retire_current(api)
        context.release()


@contextlib.contextmanager
def offscreen_window(title: str = 'OpenGLContext test',
                     size: Sequence[int] = DEFAULT_SIZE,
                     profile: str = 'core',
                     version: Sequence[int] = DEFAULT_VERSION,
                     forward_compatible: bool = False,
                     hints: Mapping[str, int] | None = None,
                     api: str = 'gl') -> Iterator[Any]:
    """A GL context on no window at all, current for the body.

    ``api='gles'`` makes an OpenGL ES context, which only the EGL backend can.

    Takes the same arguments as :func:`hidden_window` and yields the offscreen
    context object in place of a window handle. ``hints`` are GLFW's vocabulary
    and have no meaning without a window, so they are ignored rather than
    refused: a caller asking for one is asking about a window it has said it
    does not want, and the format hints among them were never requirements
    anyway.
    """
    backend = offscreen_backend()
    if backend is None:
        raise GLUnavailable(
            'no windowless GL backend for %s; unset %s to render on a hidden '
            'window instead' % (sys.platform, WINDOWING_VARIABLE))
    if backend not in ('wgl', 'egl'):          # pragma: no cover - two today
        # Named rather than assumed: a platform added to the map above without
        # a provider here would otherwise import one of these and fail
        # somewhere less obvious.
        raise GLUnavailable('no provider for the %r offscreen backend'
                            % (backend,))

    # The engine reads this to pick a backend; a test that goes on to build an
    # OpenGLContext context inside this one gets the offscreen backend too.
    os.environ.setdefault('OPENGLCONTEXT_BACKEND', backend)
    if backend == 'egl':
        with _egl_pbuffer(size, profile, version, forward_compatible, api) as context:
            yield context
        return
    if api != 'gl':
        raise GLUnavailable('the %r offscreen backend makes desktop GL contexts only, '
                            'not api=%r' % (backend, api))
    from OpenGLContext.backends.windowing.wgl import offscreen

    missing = offscreen.available('legacy' if profile == 'any' else profile)
    if missing:
        raise GLUnavailable(
            'this driver offers no offscreen OpenGL: %s missing'
            % (', '.join(missing),))
    width, height = size
    try:
        context = offscreen.OffscreenContext(
            width=width, height=height,
            # 'any' means "a context, whichever kind" -- and below GL 3.2 the
            # profile mask does not exist, which is what 'legacy' names.
            profile='legacy' if profile == 'any' else profile,
            version=(1, 1) if profile == 'any' else tuple(version),
            # Core implies forward-compatible here for the reason it does on a
            # window: it is the pair the engine's own backends ask for, and a
            # test must get the same context whichever mode the run is in.
            forward_compatible=forward_compatible or profile == 'core',
        )
    except offscreen.WGLError as err:
        refuse('the driver would not give a %dx%d %s offscreen context: %s'
               % (width, height, profile, err), err)
    given_a_surface()
    try:
        with render_backend.use(backends.for_api('gl')):
            _bind_current()
            yield context
    finally:
        # Made current again first: the caches let go of whichever context is
        # current, and a caller that opened two and released the inner one has
        # left none, or the other, current by the time this runs -- so this
        # one's names would outlive it.  A suite opens hundreds of these in one
        # process, which is the setting in which a driver hands the same address
        # out again.
        try:
            context.make_current()
        except Exception:               # pragma: no cover - needs a lost context
            pass
        _retire_current()
        context.release()


@contextlib.contextmanager
def hidden_window(title: str = 'OpenGLContext test',
                  size: Sequence[int] = DEFAULT_SIZE,
                  profile: str = 'core',
                  version: Sequence[int] = DEFAULT_VERSION,
                  forward_compatible: bool = False,
                  hints: Mapping[str, int] | None = None,
                  api: str | None = None) -> Iterator[Any]:
    """A GL context, current for the body, gone afterwards.

    ``api`` defaults to ``OPENGLCONTEXT_API`` (``gl`` where unset, whatever the
    engine's own default: this is a GL context), so a run of
    the suite with ``OPENGLCONTEXT_API=gles`` makes OpenGL ES contexts; a test
    that asks for the compatibility profile is then refused with
    :class:`GLUnavailable`, which is a skip.

    ``api='gles'`` is an OpenGL ES context, made on the EGL device with no
    window (``version`` is then the highest ES version to ask for, and ``profile``
    is not used).

    ``title`` names the window (a diagnostic; nothing shows it), ``size`` is
    ``(width, height)`` in pixels, and ``profile`` is one of :data:`PROFILES`.
    ``forward_compatible`` asks for a forward-compatible context, which a
    ``'core'`` one is regardless; and ``hints`` is any further ``{GLFW hint
    name: value}`` a caller needs -- for example ``{'ALPHA_BITS': 0}`` for a
    window whose readback should have no alpha.

    A hint naming part of the framebuffer's format -- ``ALPHA_BITS``,
    ``DEPTH_BITS``, ``SAMPLES`` -- is a request rather than a requirement: the
    driver answers with the nearest pixel format it offers. Asking for
    ``{'ALPHA_BITS': 0}`` gets a colour buffer with eight bits of alpha on a
    desktop that offers no alpha-less format, so a caller that needs to know
    what it got should ask the framebuffer rather than assume.

    Yields the GLFW window handle; an :class:`OffscreenWindow` where the
    context came from CGL; or, under
    ``OPENGLCONTEXT_TEST_WINDOWING=offscreen``, the offscreen context of
    :func:`offscreen_window`. :func:`framebuffer_size` reads the size of any of
    them. Raises :class:`GLUnavailable` if there is no ``glfw``, no display, no
    windowless backend, or the driver will not give the profile asked for.

    **Where GLFW cannot make a context, CGL is tried.** GLFW asks macOS for an
    accelerated pixel format and nothing else, so on a machine with no
    accelerated renderer it can make none at all; CGL is the layer underneath
    and will. There is no framebuffer zero in one, so an offscreen target is
    bound in its place and drawing and reading back behave as they do on a
    window.
    """
    global _BACKEND
    if api is None:
        api = render_api.environment_api() or 'gl'
    if api == 'gles' and profile == 'compatibility':
        raise GLUnavailable('OpenGL ES has no compatibility profile')
    if api == 'gles':
        with offscreen_window(title, size, 'core', version, False, hints,
                              api='gles') as context:
            _BACKEND = 'offscreen'
            yield context
        return
    if windowing() == 'offscreen':
        # Asked for outright, so neither of the window paths below is tried:
        # the point of asking is that this machine is not to open one.
        with offscreen_window(title, size, profile, version,
                              forward_compatible, hints) as context:
            _BACKEND = 'offscreen'
            yield context
        return
    if _BACKEND != 'cgl':
        try:
            with _glfw_window(title, size, profile, version,
                              forward_compatible, hints) as window:
                _BACKEND = 'glfw'
                yield window
            return
        except GLUnavailable:
            if _BACKEND == 'glfw' or sys.platform != 'darwin':
                raise
    with _cgl_window(size, profile, version, hints) as window:
        _BACKEND = 'cgl'
        yield window


def release_foreign_context() -> bool:
    """Let go of a GL context this process holds; answer whether there was one

    A thread may hold one context, and a platform's binding APIs do not know
    about each other: this GLFW asks EGL for the thread, and a GLX context
    already on it makes that ``EGL_BAD_ACCESS``.  A suite run on any backend
    but GLFW is exactly that arrangement, since these windows are opened
    whichever backend the run is on.

    The context let go of belongs to whatever opened it, and that owner is done
    with it: a test window is made between tests, not during one.
    """
    backend = _gl_backend()
    try:
        if not backend.context_key():
            return False
        return bool(backend.release_current_context())
    except Exception:                   # pragma: no cover - no GL at all
        return False


@contextlib.contextmanager
def _glfw_window(title: str, size: Sequence[int], profile: str,
                 version: Sequence[int], forward_compatible: bool,
                 hints: Mapping[str, int] | None) -> Iterator[Any]:
    """An unmapped GLFW window, current for the body, gone afterwards."""
    glfw = _glfw()
    # The engine reads this to pick a backend; a test that goes on to build an
    # OpenGLContext context inside the window gets the one that owns it.
    os.environ.setdefault('OPENGLCONTEXT_BACKEND', 'glfw')
    if not glfw.init():
        raise GLUnavailable('glfw.init() failed: no display or no GL driver')
    _apply_hints(glfw, profile, version, forward_compatible, hints)
    width, height = size
    release_foreign_context()
    window = glfw.create_window(width, height, title, None, None)
    if not window:
        refuse('the driver would not create a %dx%d %s window'
               % (width, height, profile))
    given_a_surface()
    glfw.make_context_current(window)
    with render_backend.use(backends.for_api('gl')):
        _bind_current()
    if profile == 'compatibility':
        _check_compatibility(glfw, window)
    try:
        with render_backend.use(backends.for_api('gl')):
            yield window
    finally:
        # *This* window current first.  `contextresources.context_lost` names
        # the context that is current, and a test that drove a second window
        # left that one current -- so the caches would be told about the wrong
        # context and this one's GL names would stay reachable.  A suite opens
        # hundreds of these in one process, which is the setting in which a
        # driver hands the same address out again, and a cache still holding
        # the dead context's programs answers with them.
        try:
            glfw.make_context_current(window)
        except Exception:               # pragma: no cover - needs a lost window
            pass
        _retire_current()
        destroy_window(glfw, window)


def make_current(handle: Any) -> None:
    """Draw through ``handle`` from here on, whichever backend made it.

    What a test that drives two contexts needs -- a resource cached against the
    first must not be handed to the second -- said once rather than as a GLFW
    call in each test module, which is what stops those tests from being
    GLFW-only.  A windowless context of the platform's own carries the method;
    anything else is a GLFW window handle.  PyOpenGL is told the context that
    is now current, as a window system tells it.
    """
    if hasattr(handle, 'make_current'):
        handle.make_current()
    else:
        _glfw().make_context_current(handle)
    _bind_current(render_backend.current_gl().api)


def release_current() -> None:
    """Leave no context current on this thread.

    The other half of :func:`make_current`: what a test does to show that a
    cache keyed on the current context answers differently when there is none.
    """
    if windowing() == 'offscreen':
        if offscreen_backend() == 'egl':
            from OpenGLContext.backends.windowing.egl import EGL

            # The display to let go of is the one this thread is drawing
            # through; with nothing current there is nothing to release.
            display = EGL.eglGetCurrentDisplay()
            if display and display != EGL.EGL_NO_DISPLAY:
                EGL.eglMakeCurrent(display, EGL.EGL_NO_SURFACE,
                                   EGL.EGL_NO_SURFACE, EGL.EGL_NO_CONTEXT)
            return
        from OpenGLContext.backends.windowing.wgl import HDC, HGLRC, WGL

        WGL.wglMakeCurrent(HDC(0), HGLRC(0))
        return
    _glfw().make_context_current(None)


class GLDescription:
    """What the GL implementation in this process calls itself.

    The three strings are ``GL_VENDOR``, ``GL_RENDERER`` and ``GL_VERSION`` as
    the driver gave them. :attr:`software` reads the renderer name, which is
    where an implementation says whether a GPU is doing the work.
    """

    __slots__ = ('renderer', 'vendor', 'version')

    def __init__(self, vendor: str, renderer: str, version: str) -> None:
        self.vendor = vendor
        self.renderer = renderer
        self.version = version

    @property
    def software(self) -> bool:
        """Whether this GL rasterises on the CPU.

        A renderer that names nothing recognisable is reported as hardware:
        that is the safer answer, since calling a GPU software only passes over
        tests that would have run, while the reverse holds a CPU rasteriser to
        a speed no CPU reaches.
        """
        renderer = self.renderer.lower()
        return any(name in renderer for name in SOFTWARE_RENDERER_NAMES)

    def __repr__(self) -> str:
        kind = 'software' if self.software else 'hardware'
        return '<%s %s, %s (%s)>' % (
            self.__class__.__name__, self.renderer, self.version, kind)


#: ``None`` until asked, then the description or ``False`` where there is no GL.
_DESCRIPTION: GLDescription | bool | None = None


def describe_gl() -> GLDescription | None:
    """What the GL here is, or ``None`` where a context cannot be made at all.

    Answered once and remembered: it costs a window, it cannot change while the
    process lives, and a ``skipif`` in every GL test file would otherwise open
    and close a probe window apiece.
    """
    global _DESCRIPTION
    if _DESCRIPTION is None:
        try:
            with hidden_window('probe', profile='any'):
                device = RenderCapabilities.detect(force=True)
                _DESCRIPTION = GLDescription(
                    vendor=device.vendor, renderer=device.renderer, version=device.version_text)
        except GLUnavailable:
            _DESCRIPTION = False
        except Exception:                          # pragma: no cover - driver-specific
            _DESCRIPTION = False
    return _DESCRIPTION if isinstance(_DESCRIPTION, GLDescription) else None


def current_binding() -> Any:
    """The binding module the current context's API draws through: ``OpenGL.GL`` on desktop GL, ``OpenGL.GLES3`` on ES.

    A test that reads GL state back asks for it by this, so it runs on either API.
    """
    return backends.binding(RenderCapabilities.detect().api)


def gl_available() -> bool:
    """Whether a GL context can be created in this process at all."""
    return describe_gl() is not None


#: Why each profile asked about could not be had, by profile name; ``None``
#: where it could. Remembered for the same reason :func:`describe_gl` is.
_PROFILE_REFUSALS: dict[str, Optional[str]] = {}


def profile_unavailable(profile: str) -> str | None:
    """Why this driver will not give a ``profile`` context, or ``None``.

    A driver that offers only a core profile refuses a compatibility request
    outright, and a test about the fixed-function pipeline has nothing to run
    on there. Asking costs one window per profile for the process, and the
    answer cannot change while it lives.
    """
    if profile not in _PROFILE_REFUSALS:
        try:
            with hidden_window('probe %s' % (profile,), profile=profile):
                _PROFILE_REFUSALS[profile] = None
        except GLUnavailable as err:
            _PROFILE_REFUSALS[profile] = (
                'this test is about a %s context and the driver here will not '
                'give one: %s' % (profile, err))
        except Exception as err:               # pragma: no cover - driver-specific
            _PROFILE_REFUSALS[profile] = (
                'this test is about a %s context and asking for one here '
                'failed: %s' % (profile, err))
    return _PROFILE_REFUSALS[profile]


_ES_REFUSAL: list[Optional[str]] = []


def es_unavailable() -> str | None:
    """Why this machine will not give an OpenGL ES context, or ``None``.

    One probe context for the process; the answer cannot change while it lives.
    """
    if not _ES_REFUSAL:
        try:
            with hidden_window('probe es', api='gles'):
                _ES_REFUSAL.append(None)
        except GLUnavailable as err:
            _ES_REFUSAL.append('the driver here will not give an OpenGL ES context: %s' % (err,))
        except Exception as err:               # pragma: no cover - driver-specific
            _ES_REFUSAL.append('asking for an OpenGL ES context here failed: %s' % (err,))
    return _ES_REFUSAL[0]


def _adapter_environment(variable: str) -> tuple[str, str]:
    """What the environment names for a device: the text of ``variable`` and of ``LIBGL_ALWAYS_SOFTWARE``.

    The adapter of a device is chosen from these before the adapter a call asks for, so an answer about a device
    holds for the environment it was found under and for no other.
    """
    environment = renderoptions.environment()
    return environment.get(variable, '').strip().lower(), environment.get('LIBGL_ALWAYS_SOFTWARE', '').strip().lower()


#: What making a WebGPU device answered, by the adapter asked for and the environment's adapter; ``None`` where one was made.
_WEBGPU_REFUSAL: dict[tuple[str, tuple[str, str]], Optional[str]] = {}


def webgpu_unavailable(prefer: str = '') -> str | None:
    """Why this machine will not give a WebGPU device, or ``None``.

    One probe device for each ``prefer`` and environment for the process.  ``prefer`` is the adapter to ask for, as
    :meth:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice.create` takes it; ``OPENGLCONTEXT_WEBGPU_ADAPTER``
    outranks it, and with neither the adapter is the one the environment chooses.  A test that needs the CPU
    rasteriser asks :func:`software_unavailable`: under a variable that names a GPU, ``prefer='software'`` is answered
    with the GPU.
    """
    from OpenGLContext.renderapi.webgpu.device import ADAPTER_VARIABLE

    asked = (prefer, _adapter_environment(ADAPTER_VARIABLE))
    if asked not in _WEBGPU_REFUSAL:
        from OpenGLContext.render.device import DeviceUnavailable
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        try:
            probe = WebGPUDevice.create(prefer)
            probe.close()
            # The wgpu device is released now, while no other device of the process is in use: released later by the collector, the
            # OpenGL backend's release takes the adapter's EGL context while a device that is in use holds it, and the process aborts.
            del probe
            gc.collect()
        except DeviceUnavailable as err:
            _WEBGPU_REFUSAL[asked] = 'no WebGPU device here: %s' % (err,)
        except Exception as err:               # pragma: no cover - driver-specific
            _WEBGPU_REFUSAL[asked] = 'asking for a WebGPU device here failed: %s' % (err,)
        else:
            _WEBGPU_REFUSAL[asked] = None
    return _WEBGPU_REFUSAL[asked]


#: The memory layouts a Vulkan test of buffers runs on, as ``VulkanDevice.create(memory=...)`` takes them: None for the device's own memory,
#: and the discrete cards of :data:`~OpenGLContext.backends.vulkan.placement.LAYOUTS` that a device makes the placements of.  A test with
#: ``params=VULKAN_MEMORY, ids=vulkan_memory_id`` runs the copies a card with VRAM of its own needs on a machine whose memory is shared with the host.
VULKAN_MEMORY: tuple[str | None, ...] = (None, 'window', 'resizable')


def vulkan_memory_id(memory: str | None) -> str:
    """The name of ``memory``, a member of :data:`VULKAN_MEMORY`, in a test's id."""
    return memory or 'native'


#: What making a Vulkan device answered, by whether ray tracing was asked for, the adapter asked for and the environment's adapter; ``None`` where one was made.
_VULKAN_REFUSAL: dict[tuple[bool, str, tuple[str, str]], Optional[str]] = {}


def vulkan_unavailable(ray_tracing: bool = False, prefer: str = '') -> str | None:
    """Why this machine will not give a Vulkan device, or one with ray queries where ``ray_tracing`` asks, or ``None``.

    One probe device for each question and environment for the process, on the adapter ``prefer`` names unless
    ``OPENGLCONTEXT_VULKAN_ADAPTER`` or ``LIBGL_ALWAYS_SOFTWARE`` choose another.  A test that needs the CPU
    rasteriser asks :func:`software_unavailable`: under a variable that names a GPU, ``prefer='software'`` is
    answered with the GPU.  A PyOpenGL without ``OpenGL.vk`` is a reason; any other failure to import the backend
    is raised.
    """
    import importlib.util

    if importlib.util.find_spec('OpenGL.vk') is None:
        return 'this PyOpenGL has no OpenGL.vk'
    from OpenGLContext.backends.vulkan.adapters import ADAPTER_VARIABLE

    asked = (ray_tracing, prefer, _adapter_environment(ADAPTER_VARIABLE))
    if asked not in _VULKAN_REFUSAL:
        _VULKAN_REFUSAL[asked] = _vulkan_probe(ray_tracing, prefer)
    return _VULKAN_REFUSAL[asked]


def glsl_compiler_unavailable() -> str | None:
    """Why GLSL cannot be compiled to SPIR-V here (no ``glslangValidator``), or ``None``.

    A case that makes a Vulkan pipeline from GLSL text skips with this reason.
    """
    from OpenGLContext.backends.vulkan import shaders
    from OpenGLContext.render.device import DeviceUnavailable

    try:
        shaders.compiler()
    except DeviceUnavailable as err:
        return str(err)
    return None


def _vulkan_probe(ray_tracing: bool, prefer: str) -> str | None:
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    from OpenGLContext.render.device import DeviceUnavailable

    try:
        device = VulkanDevice.create(prefer)
    except DeviceUnavailable as err:
        return 'no Vulkan device here: %s' % (err,)
    try:
        if ray_tracing and not device.ray_queries:
            return '%s offers no ray queries' % (device.description,)
        return None
    finally:
        device.close()


@contextlib.contextmanager
def webgpu_device(prefer: str = 'software') -> Iterator[Any]:
    """A WebGPU device for the body, closed afterwards.

    ``prefer`` is the adapter, as :func:`webgpu_unavailable` takes it: the CPU rasteriser unless
    ``OPENGLCONTEXT_WEBGPU_ADAPTER`` names another.  Raises
    :class:`~OpenGLContext.render.device.DeviceUnavailable` where there is none; a test asks
    :func:`webgpu_unavailable` first or takes the ``webgpu_device`` fixture, which skips.
    """
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    device = WebGPUDevice.create(prefer)
    try:
        yield device
    finally:
        device.close()


@contextlib.contextmanager
def vulkan_device(prefer: str = 'software', *, validation: bool = False, **create: Any) -> Iterator[Any]:
    """A Vulkan device for the body, closed afterwards.

    ``prefer`` is the adapter and ``create`` the further arguments, as
    :meth:`~OpenGLContext.backends.vulkan.device.VulkanDevice.create` takes them; ``OPENGLCONTEXT_VULKAN_ADAPTER``
    outranks ``prefer``.  ``validation`` switches the validation layer on, and a body that ends normally with a
    message from the layer raises ``AssertionError``.  Raises
    :class:`~OpenGLContext.render.device.DeviceUnavailable` where there is no device; a test asks
    :func:`vulkan_unavailable` first or takes the ``open_vulkan_device`` fixture, which skips.
    """
    from OpenGLContext.backends.vulkan.device import VulkanDevice

    device = VulkanDevice.create(prefer, validation=True if validation else None, **create)
    try:
        yield device
    finally:
        device.close()
    if validation:
        assert not device.messages, device.messages


_SOFTWARE_GL_REFUSAL: list[Optional[str]] = []


def software_gl_unavailable() -> str | None:
    """Why this machine will not give a desktop GL context on a CPU rasteriser, or ``None``.

    Where the GL of the run is a CPU rasteriser already the answer is ``None``.  Where it is a GPU, a windowless
    context is asked for with ``LIBGL_ALWAYS_SOFTWARE`` set, which only an EGL device can give: Windows and macOS
    have no such device for desktop GL.  One probe for the process.
    """
    if not _SOFTWARE_GL_REFUSAL:
        _SOFTWARE_GL_REFUSAL.append(_probe_software_gl())
    return _SOFTWARE_GL_REFUSAL[0]


def _probe_software_gl() -> str | None:
    from OpenGLContext.testing.scenes import scene_environment  # noqa: PLC0415 scenes imports this module

    found = describe_gl()
    if found is None:
        return 'no desktop GL context can be made here'
    if found.software:
        return None
    try:
        with scene_environment({'LIBGL_ALWAYS_SOFTWARE': '1'}), offscreen_window('probe software', profile='any'):
            device = RenderCapabilities.detect(force=True)
            renderer = GLDescription(device.vendor, device.renderer, device.version_text)
    except GLUnavailable as err:
        return 'desktop GL here is rasterised by a GPU (%s) and a CPU rasteriser is not on offer: %s' % (found.renderer, err)
    if not renderer.software:
        return 'desktop GL here is rasterised by a GPU (%s) and the windowless context is too (%s)' % (found.renderer, renderer.renderer)
    return None


def software_settings(api: str) -> tuple[dict[str, Any], dict[str, str]]:
    """The definition fields and the environment that draw a scene of ``api`` on a CPU rasteriser.

    Desktop GL needs none where the run's GL is a CPU rasteriser; on a GPU it is the EGL window system
    on the software device (``LIBGL_ALWAYS_SOFTWARE``).  WebGPU and Vulkan are the software adapter, which
    ``OPENGLCONTEXT_WEBGPU_ADAPTER`` and ``OPENGLCONTEXT_VULKAN_ADAPTER`` name so that they outrank the adapter a definition or
    the environment of the run asks for.  :func:`software_unavailable` says whether the machine has the device; any other
    ``api`` is a ``ValueError``.
    """
    if api == 'webgpu':
        return {}, {'OPENGLCONTEXT_WEBGPU_ADAPTER': 'software'}
    if api == 'vulkan':
        return {}, {'OPENGLCONTEXT_VULKAN_ADAPTER': 'software'}
    if api == 'gl':
        found = describe_gl()
        if found is not None and found.software:
            return {}, {}
        return {'windowsystem': 'egl'}, {'LIBGL_ALWAYS_SOFTWARE': '1'}
    raise ValueError('there is no CPU rasteriser setting for the %r API: desktop GL, WebGPU and Vulkan have one' % (api,))


def software_unavailable(api: str) -> str | None:
    """Why this machine will not draw ``api`` on a CPU rasteriser, or ``None``.

    The question :func:`software_settings` is the answer to: a desktop GL context on the software device of
    an EGL display (:func:`software_gl_unavailable`), or a WebGPU or Vulkan device on the software adapter
    (:func:`webgpu_unavailable`, :func:`vulkan_unavailable`), asked under the environment
    :func:`software_settings` gives the scene, so that an adapter variable naming a GPU does not answer for the
    CPU rasteriser.  A test that needs one calls this and skips on the reason; a test that prefers one and runs
    on whatever the variable names asks the probe of its API.
    """
    if api == 'gl':
        return software_gl_unavailable()
    if api in ('webgpu', 'vulkan'):
        from OpenGLContext.testing.scenes import scene_environment  # noqa: PLC0415 scenes imports this module

        with scene_environment(software_settings(api)[1]):
            return webgpu_unavailable('software') if api == 'webgpu' else vulkan_unavailable(prefer='software')
    return 'there is no CPU rasteriser setting for the %r API: desktop GL, WebGPU and Vulkan have one' % (api,)


def api_unavailable(api: str, profile: str = 'core', *, software: bool = False) -> str | None:
    """Why this machine will not give a context of ``api``, or ``None``.

    ``profile`` is asked about for desktop GL; an ES context has none.  ``software`` asks about the context
    a scene gets from ``scene_context(..., software=True)``, a CPU rasteriser (:func:`software_unavailable`).
    """
    if software:
        return software_unavailable(api) or api_unavailable(api, profile)
    if api == 'gles':
        return es_unavailable()
    if api == 'webgpu':
        return webgpu_unavailable()
    if api == 'vulkan':
        return vulkan_unavailable()
    return profile_unavailable(profile)


#: Why a windowless context of each profile asked about could not be had, by
#: profile name; ``None`` where it could.
_OFFSCREEN_REFUSALS: dict[str, Optional[str]] = {}


def offscreen_unavailable(profile: str = 'core') -> str | None:
    """Why this machine will not give a windowless ``profile`` context, or ``None``.

    Asked of :func:`offscreen_window` once per profile for the process. Only
    :class:`GLUnavailable` is a reason: any other exception is raised to the
    caller, since it is a defect in the offscreen path rather than a machine
    without one.
    """
    if profile not in _OFFSCREEN_REFUSALS:
        try:
            with offscreen_window('probe %s' % (profile,), profile=profile):
                _OFFSCREEN_REFUSALS[profile] = None
        except GLUnavailable as err:
            _OFFSCREEN_REFUSALS[profile] = (
                'this test is about a windowless %s context and this machine '
                'will not give one: %s' % (profile, err))
    return _OFFSCREEN_REFUSALS[profile]
