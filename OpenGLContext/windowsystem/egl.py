"""Offscreen rendering on EGL: a window system with no window

An EGL context needs no window, no display server and no compositor: it renders
on a device you name and gives you the pixels back.  That makes it the context
to use on a build machine, in a batch renderer, in a service that returns images
over HTTP, or anywhere a window would be a nuisance rather than a feature.

A context on it is a context like any other, so a scenegraph, the render
passes, the caches and the screenshot machinery all work unchanged::

    from OpenGLContext.context import Context

    class Offscreen(Context):
        def Render(self, mode=None):
            glClearColor(0.2, 0.3, 0.3, 1.0)
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

    Offscreen.ContextMainLoop(windowsystem='egl', size=(640, 480))

``windowsystem='offscreen'`` asks for this on Linux and for the WGL pbuffer
(:mod:`OpenGLContext.windowsystem.wgl`) on Windows.

Rendering goes to a pbuffer, which is a real default framebuffer.  Every pass
that draws to framebuffer zero, reads it back or takes a screenshot therefore
behaves as it does on a window, and nothing has to know it is offscreen.

**Which device gets used.**  A machine may offer several EGL devices -- a GPU
and a CPU rasteriser, or several GPUs.  By default the engine renders on the
first hardware device.  Two things change that:

``OPENGLCONTEXT_EGL_DEVICE``
    An index into the device list.  Use it to pin a run to one GPU of several.
``LIBGL_ALWAYS_SOFTWARE`` / ``GALLIUM_DRIVER``
    When the environment asks for software rendering, a software device is
    chosen.  This is not merely a courtesy: asking Mesa for a display on a
    *hardware* device while software rendering is demanded is a contradiction it
    refuses and then crashes on, so honouring the request is what keeps the
    process alive.

The two have to agree.  Where they do not -- a pinned GPU, or a machine with no
software device on it, while software rendering is demanded -- the request is
refused with an :class:`EGLContextError` naming both settings, rather than
served with the device that would take the process down.  Every other mismatch
falls back: wanting a GPU and finding only a CPU rasteriser is slow, not fatal,
so it renders and says so in the log.

``devices()`` reports what is available and what each one is.

**Where this works.**  EGL is the GL binding on Linux and Android, and this
backend is for those: PyOpenGL reaches EGL through its Linux platform module,
which selects between EGL and GLX at run time.  Windows has no EGL of its own --
an installed ANGLE or Mesa provides one, but ANGLE offers GL ES rather than
desktop GL, so the ``eglBindAPI(EGL_OPENGL_API)`` this backend needs fails
there.  macOS has no EGL at all.

For offscreen rendering on those platforms, use a windowing backend with a
hidden window: ``OPENGLCONTEXT_HIDDEN=1`` renders and reads back identically,
and is what the test suite uses.  What it cannot do is run with no display
server at all, which is the thing this backend is for.

Where EGL is absent, opening a context on it raises :class:`EGLContextError`
rather than failing obscurely, so an application can try it and fall back.
"""

import ctypes
import logging
import os
import threading
from collections.abc import Hashable, Iterable, Mapping, Sequence
from typing import Any, Literal, Optional

from OpenGLContext.backends.windowing.egl import (
    EGL, EGL_PLATFORM_DEVICE_EXT, DeviceInfo, devices, eglGetPlatformDisplayEXT,
)

from OpenGLContext import backends, renderoptions
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import resources
from OpenGLContext.render.device import APIUnavailable
from OpenGLContext.renderapi.contexts import es_versions
from OpenGLContext.windowsystem.base import SharedContext, WindowSystem

log = logging.getLogger(__name__)

__all__ = (
    'EGLContextError',
    'EGLWindowSystem',
    'PROFILES',
    'PbufferContext',
    'chooseConfig',
    'chooseDevice',
    'closeDisplay',
    'configAttributes',
    'contextAttributes',
    'createContext',
    'createPbufferSurface',
    'createFirstContext',
    'definitionAttributeLists',
    'definitionAttributes',
    'devices',
    'openDisplay',
    'prefersSoftware',
    'selectDevice',
)

#: The profiles :func:`contextAttributes` accepts.  ``'any'`` names neither a
#: profile nor a version, which is the only thing to ask for below GL 3.2,
#: where the profile mask does not exist.
PROFILES = ('core', 'compatibility', 'any')

#: Values of ``LIBGL_ALWAYS_SOFTWARE`` that mean "no".  Anything else is a yes,
#: because Mesa itself treats the variable as set-or-not.
_OFF = ('', '0', 'false', 'no', 'off')

#: ``GALLIUM_DRIVER`` values that name a CPU rasteriser.
_SOFTWARE_DRIVERS = ('llvmpipe', 'softpipe', 'swr', 'swrast', 'lavapipe')

#: Environment variable pinning the run to one device by index.
DEVICE_VARIABLE = 'OPENGLCONTEXT_EGL_DEVICE'

#: Said when the environment asks for software rendering and only a GPU is on
#: offer.  Mesa refuses to force software rasterisation onto a display built on
#: a hardware device, and having refused it dereferences the screen it declined
#: to build -- so this pair is not a slow render but a lost process, and the
#: caller is told which of the two settings to drop.
_CONTRADICTION = (
    'software rendering is demanded (LIBGL_ALWAYS_SOFTWARE / GALLIUM_DRIVER) '
    'but %s, which is a hardware device.  Mesa crashes rather than forcing '
    'software rasterisation onto one, so drop one of the two settings.'
)


class EGLContextError(APIUnavailable):
    """An offscreen context could not be created, or was misconfigured."""


def prefersSoftware(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether this environment is asking for software rendering."""
    if environ is None:
        environ = renderoptions.environment()
    if environ.get('LIBGL_ALWAYS_SOFTWARE', '').strip().lower() not in _OFF:
        return True
    return environ.get('GALLIUM_DRIVER', '').strip().lower() in _SOFTWARE_DRIVERS


def chooseDevice(
    available: Iterable[DeviceInfo],
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[DeviceInfo]:
    """The device to render on, or ``None`` when there are none.

    An explicit ``OPENGLCONTEXT_EGL_DEVICE`` wins.  Otherwise the first device
    of the preferred kind is taken -- hardware normally, software where the
    environment has asked for it -- falling back to the first device of any kind
    rather than refusing to run.
    """
    if environ is None:
        environ = renderoptions.environment()
    available = tuple(available)
    if not available:
        return None

    pinned = environ.get(DEVICE_VARIABLE, '').strip()
    if pinned:
        try:
            index = int(pinned)
        except ValueError:
            raise EGLContextError(
                '%s must be a device index, got %r; %d device(s) available'
                % (DEVICE_VARIABLE, pinned, len(available))
            ) from None
        if not 0 <= index < len(available):
            raise EGLContextError(
                '%s=%d is out of range; %d device(s) available'
                % (DEVICE_VARIABLE, index, len(available))
            )
        device = available[index]
        if prefersSoftware(environ) and not device.software:
            raise EGLContextError(_CONTRADICTION % (
                '%s=%d names %r' % (DEVICE_VARIABLE, index, device),
            ))
        return device

    wantSoftware = prefersSoftware(environ)
    for device in available:
        if device.software == wantSoftware:
            return device
    if wantSoftware:
        raise EGLContextError(_CONTRADICTION % (
            'the only device(s) here are %s'
            % ', '.join(repr(device) for device in available),
        ))
    # Wanting a GPU and being offered only a CPU rasteriser is merely slow, so
    # it runs; the caller can see what it got from the log.
    log.warning('no hardware EGL device available; using %r', available[0])
    return available[0]


def configAttributes(
    depthBuffer: int = 24,
    stencilBuffer: int = 8,
    alpha: bool = False,
    rgb: bool = True,
    multisampleSamples: int = 0,
    multisampleBuffer: int = 0,
    api: str = 'gl',
) -> list[int]:
    """The ``eglChooseConfig`` attribute list for these buffer settings.

    ``api`` is ``'gl'`` for a config that renders desktop OpenGL and ``'gles'``
    for one that renders OpenGL ES 3.

    Sizes of zero or less are left out rather than requested as zero, so the
    implementation picks; that is what a :class:`ContextDefinition` default of
    ``-1`` means.  The surface type is always a pbuffer: there is no window, so
    it has to be a surface EGL can make on its own.
    """
    attributes: list[int] = [
        EGL.EGL_SURFACE_TYPE, EGL.EGL_PBUFFER_BIT,
        EGL.EGL_RENDERABLE_TYPE,
        EGL.EGL_OPENGL_ES3_BIT if api == 'gles' else EGL.EGL_OPENGL_BIT,
        # ``rgb`` picks the kind of colour buffer, not merely how many bits of
        # one: asking for RGB and then declining to say how wide each channel is
        # would leave the parameter with nothing to do.
        EGL.EGL_COLOR_BUFFER_TYPE,
        EGL.EGL_RGB_BUFFER if rgb else EGL.EGL_LUMINANCE_BUFFER,
    ]
    if rgb:
        attributes += [
            EGL.EGL_RED_SIZE, 8,
            EGL.EGL_GREEN_SIZE, 8,
            EGL.EGL_BLUE_SIZE, 8,
        ]
    if alpha:
        attributes += [EGL.EGL_ALPHA_SIZE, 8]
    if depthBuffer > 0:
        attributes += [EGL.EGL_DEPTH_SIZE, int(depthBuffer)]
    if stencilBuffer > 0:
        attributes += [EGL.EGL_STENCIL_SIZE, int(stencilBuffer)]
    if multisampleSamples > 0:
        attributes += [
            EGL.EGL_SAMPLE_BUFFERS, int(multisampleBuffer) or 1,
            EGL.EGL_SAMPLES, int(multisampleSamples),
        ]
    attributes.append(EGL.EGL_NONE)
    return attributes


def _eglArray(values: Sequence[int]) -> Any:
    return (EGL.EGLint * len(values))(*[int(value) for value in values])


def contextAttributes(
    profile: str = 'core',
    version: Sequence[int] = (3, 3),
    forwardCompatible: bool = False,
    api: str = 'gl',
) -> list[int]:
    """The ``eglCreateContext`` attribute list for this profile and version.

    ``profile`` is one of :data:`PROFILES`.  ``'any'`` asks for nothing at all,
    which is what gets the context the implementation makes by default -- below
    GL 3.2 there is no profile mask to ask about.  A context asked for as core
    is additionally forward-compatible where ``forwardCompatible`` says so,
    which is the pair the windowed backends ask for.

    ``api='gles'`` names the version and no profile: an ES context has neither
    a profile mask nor a forward-compatible flag.
    """
    if api == 'gles':
        return [
            EGL.EGL_CONTEXT_MAJOR_VERSION, int(version[0]),
            EGL.EGL_CONTEXT_MINOR_VERSION, int(version[1]),
            EGL.EGL_NONE,
        ]
    if profile not in PROFILES:
        # A ValueError rather than an EGLContextError: the name came from the
        # caller's own source, so this is a typo to fix and not a machine that
        # cannot render.  Callers turn the latter into a skip.
        raise ValueError(
            'no EGL profile named %r (expected one of %s)'
            % (profile, ', '.join(PROFILES)))
    if profile == 'any':
        return [EGL.EGL_NONE]
    major, minor = version
    attributes: list[int] = [
        EGL.EGL_CONTEXT_MAJOR_VERSION, int(major),
        EGL.EGL_CONTEXT_MINOR_VERSION, int(minor),
        EGL.EGL_CONTEXT_OPENGL_PROFILE_MASK,
        (EGL.EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT if profile == 'core'
         else EGL.EGL_CONTEXT_OPENGL_COMPATIBILITY_PROFILE_BIT),
    ]
    if forwardCompatible:
        attributes += [EGL.EGL_CONTEXT_OPENGL_FORWARD_COMPATIBLE, EGL.EGL_TRUE]
    attributes.append(EGL.EGL_NONE)
    return attributes


def definitionAttributes(
    definition: Any, version: Optional[Sequence[int]] = None
) -> list[int]:
    """The ``eglCreateContext`` attribute list a :class:`ContextDefinition` asks for.

    The same request the windowed backends make of their toolkits: a core
    profile at the definition's version, forward-compatible; a compatibility
    profile where the definition names a version of 3.2 or later, which is
    where the profile mask begins; and otherwise the context the
    implementation makes by default.

    For ``api='gles'`` it is the ES version ``version`` names, or the highest
    :func:`~OpenGLContext.renderapi.contexts.es_versions` gives the definition's
    version where there is none; :func:`definitionAttributeLists` gives all of
    them.
    """
    if str(definition.api) == 'gles':
        asked = version or es_versions(definition.version)[0]
        return contextAttributes(api='gles', version=asked)
    profile = str(definition.profile)
    version = (int(definition.version[0]), int(definition.version[1]))
    if profile == 'core':
        return contextAttributes('core', version, forwardCompatible=True)
    if profile == 'compatibility' and version >= (3, 2):
        return contextAttributes('compatibility', version)
    return contextAttributes('any')


def definitionAttributeLists(definition: Any) -> list[list[int]]:
    """Every attribute list to try for a definition, in the order to try them.

    One for desktop GL.  For ES one per version from the highest the definition
    allows down to 3.0, since a driver that offers 3.1 refuses a request for
    3.2 and the engine runs on either.
    """
    if str(definition.api) != 'gles':
        return [definitionAttributes(definition)]
    return [definitionAttributes(definition, asked)
            for asked in es_versions(definition.version)]


def selectDevice(environ: Optional[Mapping[str, str]] = None) -> DeviceInfo:
    """The EGL device to render on, or say that this system offers none."""
    available = devices()
    # chooseDevice answers None only for an empty list, so the two questions --
    # are there any, and which -- are one question here.
    device = chooseDevice(available, environ) if available else None
    if device is None:
        raise EGLContextError(
            'no EGL devices; this system cannot create an offscreen EGL '
            'context (EGL_EXT_device_enumeration is missing or reports none)'
        )
    log.info('EGL offscreen context on %r of %d device(s)', device, len(available))
    return device


#: How many live contexts each initialised EGL display has.
#: ``eglGetPlatformDisplayEXT`` answers the *same* display for the same device,
#: and ``eglTerminate`` invalidates every context and surface on it, so a
#: context that terminated on its way out would take its siblings with it.
#: Keyed by the handle rather than by the wrapper, which is a new object each
#: call.  A process holds one or two of these, so the map never grows.
_DISPLAY_USES: dict[int, int] = {}
#: Held while :data:`_DISPLAY_USES` is read and changed, since a context may be
#: built or released on any thread.
_DISPLAY_LOCK = threading.Lock()


def _address(handle: Any) -> int:
    """The address an EGL handle wrapper carries, which is its identity; 0 for none."""
    return ctypes.cast(handle, ctypes.c_void_p).value or 0


def _letGo(display: Any, context: Any) -> None:
    """Leave the calling thread with no context, if ``context`` is its current one.

    A context that is not current is left alone, and so is whichever one is:
    releasing one of two must not take the other off the thread.
    """
    if context is not None and _address(EGL.eglGetCurrentContext()) == _address(context):
        EGL.eglMakeCurrent(
            display, EGL.EGL_NO_SURFACE, EGL.EGL_NO_SURFACE, EGL.EGL_NO_CONTEXT)


def openDisplay(device: DeviceInfo) -> Any:
    """An initialised EGL display for ``device``, counted as one more user.

    :func:`closeDisplay` gives it back.  Initialising a display that is already
    initialised is EGL's own idempotent call, so the count is what decides when
    it may be terminated rather than the initialisation.
    """
    display = eglGetPlatformDisplayEXT(EGL_PLATFORM_DEVICE_EXT, device.handle, None)
    if not display or display == EGL.EGL_NO_DISPLAY:
        raise EGLContextError('eglGetPlatformDisplayEXT gave no display for %r' % (device,))
    major, minor = EGL.EGLint(), EGL.EGLint()
    if not EGL.eglInitialize(display, major, minor):
        raise EGLContextError('eglInitialize failed for %r' % (device,))
    key = _address(display)
    with _DISPLAY_LOCK:
        _DISPLAY_USES[key] = users = _DISPLAY_USES.get(key, 0) + 1
    log.debug('EGL %d.%d on %r, %d user(s)', major.value, minor.value,
              device, users)
    return display


def closeDisplay(display: Any) -> bool:
    """Give back one use of ``display``; terminate it on the last.

    Returns True where this was the last use and the display was terminated.
    """
    key = _address(display)
    with _DISPLAY_LOCK:
        remaining = _DISPLAY_USES.get(key, 0) - 1
        if remaining > 0:
            _DISPLAY_USES[key] = remaining
            return False
        _DISPLAY_USES.pop(key, None)
        # Inside the lock: a context opening the display on another thread
        # between the count and the terminate would be handed a dead one.
        EGL.eglTerminate(display)
    return True


#: How many of the configs matching a request :func:`chooseConfig` reads before it picks one.
_CANDIDATES = 64

#: The configs' colour channel sizes, which a request for a width is a minimum of.
_CHANNEL_SIZES = (EGL.EGL_RED_SIZE, EGL.EGL_GREEN_SIZE, EGL.EGL_BLUE_SIZE, EGL.EGL_ALPHA_SIZE)


def _channelsAsWideAsAsked(display: Any, configs: Sequence[Any], attributes: Sequence[int]) -> Any:
    """The first of ``configs`` whose colour channels are the widths ``attributes`` ask for, or the first.

    EGL lists a config with wider channels before a narrower one, so a request for 8 bits is
    answered first with a 10-bit config where the display has one, and bytes read from it are
    rounded differently from the 8-bit buffer a window gives.
    """
    wanted = {token: int(value) for token, value in zip(attributes[::2], attributes[1::2], strict=False)
              if token in _CHANNEL_SIZES and value > 0}
    size = EGL.EGLint()
    for config in configs:
        if all(EGL.eglGetConfigAttrib(display, config, token, size) and size.value == width
               for token, width in wanted.items()):
            return config
    return configs[0]


def chooseConfig(display: Any, attributes: Sequence[int], asked: str = '',
                 api: str = 'gl') -> Any:
    """The EGL config on ``display`` matching ``attributes`` whose colour channels are the widths asked for.

    ``asked`` describes the request in the error raised where nothing matches,
    since the attribute list itself is a flat array of enum values and tells a
    reader very little.
    """
    if api == 'gles':
        if not EGL.eglBindAPI(EGL.EGL_OPENGL_ES_API):
            raise EGLContextError('eglBindAPI(EGL_OPENGL_ES_API) failed; no OpenGL ES here')
    elif not EGL.eglBindAPI(EGL.EGL_OPENGL_API):
        raise EGLContextError('eglBindAPI(EGL_OPENGL_API) failed; no desktop GL here')
    configs = (EGL.EGLConfig * _CANDIDATES)()
    found = (EGL.EGLint * 1)()
    if not EGL.eglChooseConfig(
        display, _eglArray(attributes), configs, _CANDIDATES, found
    ) or not found[0]:
        raise EGLContextError('no EGL config matched the requested buffers %s' % (asked,))
    return _channelsAsWideAsAsked(display, configs[:found[0]], attributes)


def createContext(display: Any, config: Any,
                  attributes: Optional[Sequence[int]] = None, share: Any = None) -> Any:
    """A GL context on ``display``, sharing its buffers and textures with ``share`` where one is given.

    ``attributes`` of None asks for no profile and no version, which is the
    context the implementation makes by default; :func:`contextAttributes`
    builds one that names them.
    """
    context = EGL.eglCreateContext(
        display, config, EGL.EGL_NO_CONTEXT if share is None else share,
        None if attributes is None else _eglArray(attributes))
    if not context or context == EGL.EGL_NO_CONTEXT:
        raise EGLContextError('eglCreateContext failed')
    return context


def createFirstContext(display: Any, config: Any,
                       attributeLists: Sequence[Sequence[int]]) -> Any:
    """The first context ``eglCreateContext`` makes from these attribute lists.

    Each is tried in order and the error of the last is raised where none works,
    so an ES request for 3.2 lands on 3.1 or 3.0 where that is what the driver
    has.
    """
    failure = EGLContextError('no attribute list to create a context from')
    for attributes in attributeLists:
        try:
            return createContext(display, config, attributes)
        except EGLContextError as err:
            failure = err
    raise failure


def createPbufferSurface(display: Any, config: Any, width: int, height: int) -> Any:
    """A pbuffer surface of this size: the drawable there is no window for."""
    attributes = _eglArray([EGL.EGL_WIDTH, width, EGL.EGL_HEIGHT, height, EGL.EGL_NONE])
    surface = EGL.eglCreatePbufferSurface(display, config, attributes)
    if not surface or surface == EGL.EGL_NO_SURFACE:
        raise EGLContextError('eglCreatePbufferSurface failed for %dx%d' % (width, height))
    return surface


class PbufferContext:
    """A GL context on an EGL pbuffer, current from construction to release.

    The surface alone, with no scenegraph, no event loop and no engine caches
    behind it: what a caller wanting a windowless context outside the engine's
    own Context classes builds on, and what
    :mod:`OpenGLContext.testing.glcontext` renders on where a run asks for no
    window.  :class:`EGLWindowSystem` is the same surface driving an
    OpenGLContext context.

    ``width`` and ``height`` stay readable afterwards, so a caller can ask how
    big the framebuffer is without having kept the numbers itself::

        with PbufferContext(width=96, height=48) as gl:
            glReadPixels(0, 0, gl.width, gl.height, GL_RGB, GL_UNSIGNED_BYTE)

    A pbuffer is single-buffered, so the frame just drawn is in the front
    buffer rather than waiting on a swap; ``glFlush`` is what makes it
    readable, and :meth:`flush` is that call named.

    ``private`` keeps this context's API to the thread it is current on: a
    helper thread's context in a process that draws with another API.
    """

    #: The device this was built on; a caller reporting what it got reads it.
    device: Optional[DeviceInfo] = None
    display: Any = None
    context: Any = None
    surface: Any = None
    #: ``'gl'`` or ``'gles'``: the API the context was made for, and the backend made current with it.
    api: str = 'gl'
    #: The claim that this context's API is the one its thread draws with; closed by :meth:`release`.
    _activation: Optional[render_backend.Activation] = None

    def __init__(self, width: int = 256, height: int = 256,
                 profile: str = 'core',
                 version: Sequence[int] = (3, 3),
                 forwardCompatible: bool = False,
                 depthBuffer: int = 24, stencilBuffer: int = 8,
                 alpha: bool = False,
                 environ: Optional[Mapping[str, str]] = None,
                 api: str = 'gl', private: bool = False) -> None:
        self.width = int(width)
        self.height = int(height)
        self.api = api
        self.private = private
        try:
            self.device = selectDevice(environ)
            self.display = openDisplay(self.device)
            config = chooseConfig(
                self.display,
                configAttributes(depthBuffer=depthBuffer,
                                 stencilBuffer=stencilBuffer, alpha=alpha, api=api),
                'depth=%s stencil=%s alpha=%s' % (depthBuffer, stencilBuffer, alpha),
                api=api)
            if api == 'gles':
                self.context = createFirstContext(
                    self.display, config,
                    [contextAttributes(api='gles', version=asked)
                     for asked in es_versions(version)])
            else:
                self.context = createContext(
                    self.display, config,
                    contextAttributes(profile, version, forwardCompatible))
            self.surface = createPbufferSurface(
                self.display, config, self.width, self.height)
            self.make_current()
        except Exception:
            # A half-built context still holds a display and perhaps a surface,
            # and a caller that only ever sees the exception has no handle to
            # give them back with.
            self.release()
            raise

    def make_current(self) -> None:
        """Bind this context and its surface to the calling thread.

        Named as :class:`OpenGL.WGL.offscreen.OffscreenContext` names it: a
        caller holding a windowless context of whichever platform it is on
        drives it through the same two calls.
        """
        if not EGL.eglMakeCurrent(
            self.display, self.surface, self.surface, self.context
        ):
            raise EGLContextError('eglMakeCurrent failed')
        if self._activation is None:
            activation = render_backend.Activation(backends.for_api(self.api))
            # A private context is its thread's own: threads with no activation go on answering the API they did.
            self._activation = activation.derive() if self.private else activation
        self._activation.enter()

    def flush(self) -> None:
        """Finish the frame so its pixels can be read back."""
        resources.flush()

    def release(self) -> None:
        """Give back the EGL objects this holds.  Safe to call twice.

        Callable part-way through construction, where some of them do not exist
        yet.
        """
        if self.display is None:
            return
        _letGo(self.display, self.context)
        if self._activation is not None:
            self._activation.close()
        if self.surface is not None:
            EGL.eglDestroySurface(self.display, self.surface)
            self.surface = None
        if self.context is not None:
            EGL.eglDestroyContext(self.display, self.context)
            self.context = None
        closeDisplay(self.display)
        self.display = None

    def __enter__(self) -> 'PbufferContext':
        return self

    def __exit__(self, *exception: Any) -> Literal[False]:
        self.release()
        return False

    def __repr__(self) -> str:
        return '<%s %dx%d>' % (self.__class__.__name__, self.width, self.height)


class EGLSharedContext(SharedContext):
    """A context on a 1 x 1 pbuffer that shares its objects with a window system's"""

    def __init__(self, display: Any, config: Any, attributes: Sequence[int], parent: Any) -> None:
        self.display = display
        self.context: Any = createContext(display, config, attributes, share=parent)
        try:
            self.surface: Any = createPbufferSurface(display, config, 1, 1)
        except BaseException:
            EGL.eglDestroyContext(display, self.context)
            raise

    def make_current(self) -> None:
        if not EGL.eglMakeCurrent(self.display, self.surface, self.surface, self.context):
            raise EGLContextError('eglMakeCurrent failed for the shared context')

    def release_current(self) -> None:
        _letGo(self.display, self.context)

    def destroy(self) -> None:
        if self.context is None:
            return
        _letGo(self.display, self.context)
        EGL.eglDestroySurface(self.display, self.surface)
        EGL.eglDestroyContext(self.display, self.context)
        self.context = self.surface = None


class EGLWindowSystem(WindowSystem):
    """A pbuffer on an EGL device, and no window at all.

    Nothing *outside* delivers a keystroke or a mouse move, but the context's
    event machinery is fully present and can be driven:
    :func:`OpenGLContext.events.synthetic.dispatch` puts an input record through
    the route the platform would have used, so a test can pick an object, walk
    the camera or dismiss a dialogue with no window and no user::

        from OpenGLContext.events import synthetic
        synthetic.dispatch(context, {'type': 'keyboard', 'key': 'w', 'state': 1})
        synthetic.dispatch(context, {
            'type': 'mousebutton', 'button': 0, 'state': 1,
            'x': 160, 'y': 120, 'pick': True,
        })
        context.OnDraw(force=1)     # a picked event arrives with the pass

    That is the vocabulary telemetry replay and the out-of-process event
    injector already speak, so a script written for one drives the others.

    The time manager drives ``TimeSensor`` as usual, so an animation can be
    rendered frame by frame even though no one is watching it happen.

    The main loop renders the context's ``frameCount`` frames and returns,
    rather than waiting for a user who is not there.  ``context.window`` is the
    pbuffer surface.
    """

    name = 'egl'
    apis = frozenset(['gl', 'gles'])
    offscreen = True
    pollsEvents = False

    #: The EGL objects this window system owns, or None before they are made
    #: and after they have been given back.
    display: Any = None
    surface: Any = None
    eglContext: Any = None
    device: Optional[DeviceInfo] = None
    config: Any = None
    #: The size the pbuffer was made at, which a pbuffer cannot change.
    size: tuple[int, int] = (0, 0)
    #: What the context was asked for, for the contexts made to share with it.
    definition: Any = None
    #: The attribute list ``eglCreateContext`` accepted, once there is a context.
    contextAttributesUsed: Optional[Sequence[int]] = None
    _sharedContexts: Optional[list[EGLSharedContext]] = None

    # -- construction, one step per EGL call that can fail ------------------

    def open(self, definition: Any, parent: Any = None) -> bool:
        width, height = [int(value) for value in definition.size]
        self.definition = definition
        self.device = self.selectDevice()
        # Each step raises EGLContextError on failure, and every one of them
        # can: no config matches the requested buffers, no desktop GL on this
        # device.  The module's own advice is to try EGL and fall back, so a
        # failure is an expected outcome -- and an initialised display left
        # behind is a leak per attempt, for an application that tries several
        # devices or reduces its buffer request and tries again.
        try:
            self.display = self.openDisplay(self.device)
            # Kept: a pbuffer has a fixed size, so resizing means making
            # another one against the same config.
            self.config = self.chooseConfig(definition)
            self.eglContext = self.createContext(definition, self.config)
            self.window = self.surface = self.createSurface(
                self.config, width, height)
            self.size = (width, height)
            self.bind()
        except BaseException:
            # Not context_lost(): no cache ever saw this context, and
            # announcing its loss would drop another context's objects.
            self.abandon()
            raise
        return True

    def selectDevice(self) -> DeviceInfo:
        return selectDevice()

    def openDisplay(self, device: DeviceInfo) -> Any:
        return openDisplay(device)

    def chooseConfig(self, definition: Any) -> Any:
        attributes = configAttributes(
            depthBuffer=definition.depthBuffer if definition.depthBuffer > 0 else 24,
            stencilBuffer=definition.stencilBuffer,
            alpha=bool(definition.alpha),
            rgb=bool(definition.rgb),
            multisampleSamples=max(0, definition.multisampleSamples),
            multisampleBuffer=max(0, definition.multisampleBuffer),
            api=str(definition.api),
        )
        return chooseConfig(
            self.display, attributes,
            '(depth=%s stencil=%s alpha=%s samples=%s)'
            % (
                definition.depthBuffer,
                definition.stencilBuffer,
                definition.alpha,
                definition.multisampleSamples,
            ),
            api=str(definition.api),
        )

    def createContext(self, definition: Any, config: Any) -> Any:
        failure = EGLContextError('eglCreateContext failed')
        for attributes in definitionAttributeLists(definition):
            try:
                context = createContext(self.display, config, attributes)
            except EGLContextError as err:
                failure = err
                continue
            self.contextAttributesUsed = attributes
            return context
        raise failure

    def sharedAttributes(self) -> Sequence[int]:
        """The attribute list the context was made with, for one that shares with it."""
        return self.contextAttributesUsed or definitionAttributes(self.definition)

    def createSurface(self, config: Any, width: int, height: int) -> Any:
        return createPbufferSurface(self.display, config, width, height)

    # -- the WindowSystem contract ------------------------------------------

    def bind(self) -> None:
        """Bind the EGL context and its surface to this thread, and nothing else."""
        if not EGL.eglMakeCurrent(self.display, self.surface, self.surface,
                                  self.eglContext):
            raise EGLContextError('eglMakeCurrent failed')

    def makeCurrent(self) -> Optional[Hashable]:
        if self.display is None:
            return None
        self.bind()
        return self.glHandle()

    def sharedContext(self) -> Optional[SharedContext]:
        """A context on this display that shares this one's buffers and textures; None once this has been released"""
        if self.display is None or self.eglContext is None:
            return None
        shared = EGLSharedContext(self.display, self.config, self.sharedAttributes(), self.eglContext)
        if self._sharedContexts is None:
            self._sharedContexts = []
        self._sharedContexts.append(shared)
        return shared

    def drawableSize(self) -> tuple[int, int]:
        return self.size

    def resize(self, width: int, height: int) -> tuple[int, int]:
        """Render at a new size.

        An EGL pbuffer is created at a fixed size and cannot be resized, so this
        builds a replacement and drops the old one.  The GL context survives, so
        textures, buffers and programs are all still there afterwards.
        """
        if width <= 0 or height <= 0:
            raise EGLContextError('cannot render at %dx%d' % (width, height))
        if (width, height) == self.size:
            return self.size
        replacement = self.createSurface(self.config, width, height)
        EGL.eglMakeCurrent(
            self.display, EGL.EGL_NO_SURFACE, EGL.EGL_NO_SURFACE, EGL.EGL_NO_CONTEXT
        )
        EGL.eglDestroySurface(self.display, self.surface)
        self.window = self.surface = replacement
        self.size = (width, height)
        self.bind()
        return self.size

    def swap(self) -> None:
        """Finish the frame.

        A pbuffer has nothing to present to, so this is a flush: the point at
        which this frame's commands are guaranteed to have been issued to the
        driver, which is what a readback, a capture or an encode after it
        depends on.

        ``eglSwapBuffers`` is not what does it.  The EGL specification gives it
        no effect on any surface that is not a back-buffered window, so on a
        pbuffer it returns EGL_TRUE and issues nothing.
        """
        resources.flush()

    def running(self) -> bool:
        return self.display is not None and not self.finished

    def mainLoop(self) -> Any:
        """Render frames until nothing wants another, then let the pbuffer go.

        The frames are those of
        :meth:`~OpenGLContext.windowsystem.base.WindowSystem.drawRequestedFrames`.
        """
        context = self.context
        try:
            self.drawRequestedFrames()
        finally:
            context.closeJournals('mainloop-ended')
            self.release()

    def release(self) -> None:
        """Release the GL objects, the context, the surface and the display.

        The engine's caches hold GL objects belonging to this context, so they
        are dropped before it goes: a later context handed the same identifiers
        by the driver would otherwise inherit them.
        """
        if self.display is None:
            return
        # This context current first: it is the only moment the caches holding
        # its GL names can delete them rather than merely forget them, and the
        # caches are told which context is going by asking which one is
        # current -- so closing one of two would otherwise retire the wrong.
        try:
            self.bind()
        except Exception:               # pragma: no cover - needs a lost display
            pass
        self.context.releaseContextResources(self.glHandle())
        self.abandon()

    def abandon(self) -> None:
        """Give back whatever EGL objects this has taken.

        Callable part-way through construction, where some of them do not exist
        yet, as well as from :meth:`release`.  It touches no engine cache,
        because on the construction path no cache ever saw this context.
        """
        if self.display is None:
            return
        for shared in self._sharedContexts or ():
            shared.destroy()
        self._sharedContexts = None
        _letGo(self.display, self.eglContext)
        if self.surface is not None:
            EGL.eglDestroySurface(self.display, self.surface)
            self.window = self.surface = None
        if self.eglContext is not None:
            EGL.eglDestroyContext(self.display, self.eglContext)
            self.eglContext = None
        closeDisplay(self.display)
        self.display = None
