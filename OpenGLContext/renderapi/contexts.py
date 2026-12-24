"""Which API a context is made for, and what that allows.

``ContextDefinition.api`` names the graphics API a context draws with, one of
those :mod:`OpenGLContext.render.api` registers.  The engine's own:

``gl``
    Desktop OpenGL, core or compatibility profile.  The default on macOS, and
    where Vulkan is unusable.
``gles``
    OpenGL ES 3.0 or later, always on the shader path.  The version the engine
    asks for is the highest the driver gives from 3.2 down to 3.0, and
    ``definition.version`` lowers the ceiling.  The fixed-function pipeline is
    desktop GL's alone, so ``gles`` with ``profile='compatibility'`` is an error.
``webgpu``
    WebGPU through wgpu, which reaches Vulkan, Metal and Direct3D 12.  The
    context owns a wgpu device and no GL context, and is drawn by
    :class:`~OpenGLContext.passes.webgpupass.WebGPUPass`.  It has no
    compatibility profile either.
``vulkan``
    Vulkan 1.3 through ``OpenGL.vk``, the default on Windows and Linux.  The context owns a Vulkan device and no
    GL context, and is drawn by the WebGPU raster pass, or by ray tracing
    (:class:`~OpenGLContext.passes.vulkanraytracepass.VulkanRayTracePass`)
    where ``definition.rayTracing`` is on.

The window system makes the context, and a window system says which APIs it
makes contexts for (:attr:`~OpenGLContext.windowsystem.WindowSystem.apis`);
:func:`require_window_system` checks the pair.

A context class says which APIs it can be drawn with in
:attr:`~OpenGLContext.context.Context.api` or
:attr:`~OpenGLContext.context.Context.supportedAPIs`, and
:func:`settle_declared` applies that to its definition.

Where nothing names an API (:func:`by_default`), :func:`settle_default` takes
``gl`` for a context that uses what only desktop GL has, and
:func:`fallback_for` names what to open where the default cannot be.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.render import api as render_api

__all__ = [
    'ES_FLOOR',
    'ES_CEILING',
    'es_versions',
    'by_default',
    'explain_import_failure',
    'fallback_for',
    'forget_reports',
    'report_fallback',
    'settle_default',
    'unfit_by_default',
    'require_window_system',
    'settle',
    'settle_declared',
]

log = logging.getLogger(__name__)

#: The oldest and newest ES versions the engine asks for.  3.0 has the
#: framebuffer, instancing, uniform-buffer and immutable-storage calls the
#: shader path is written against; 3.2 is the newest release.
ES_FLOOR: tuple[int, int] = (3, 0)
ES_CEILING: tuple[int, int] = (3, 2)


def explain_import_failure(api: str, error: Any) -> Any:
    """``error``, a window system that will not import, with what ``api`` needs added.

    Returns a :class:`~OpenGLContext.windowsystem.WindowSystemImportFailed` whose
    message is the original followed by the install instruction the API
    registered with; an API with none returns ``error`` itself.
    """
    from OpenGLContext.windowsystem import WindowSystemImportFailed

    plugin = render_api.registration(api) if api in render_api.names() else None
    if plugin is None or not plugin.install or not isinstance(error, WindowSystemImportFailed):
        return error
    return WindowSystemImportFailed('%s. %s' % (error, plugin.install))


def es_versions(requested: Any) -> list[tuple[int, int]]:
    """The ES versions to try, highest first, for a ``definition.version``.

    ``(0, 0)`` means no preference.  A version above the ceiling is the
    ceiling, and one below the floor is the floor, so a definition made for
    desktop GL (``(3, 3)``) is still a valid ES request.
    """
    major, minor = int(requested[0]), int(requested[1])
    top = ES_CEILING
    if (major, minor) != (0, 0) and ES_FLOOR <= (major, minor) < ES_CEILING:
        top = (major, minor)
    elif (major, minor) != (0, 0) and (major, minor) < ES_FLOOR:
        top = ES_FLOOR
    return [(top[0], step) for step in range(top[1], ES_FLOOR[1] - 1, -1)]


def settle(definition: Any, profile_named: bool = False) -> None:
    """Check a definition's API against the rest of it, and complete it.

    ``profile_named`` says the caller chose the profile, rather than it being
    the environment's default.  Raises :class:`ValueError` for an API that is
    not registered, and for the compatibility profile named with an API that
    has none, for ``api`` and for each of ``apiFallback``.  The definition's ``api``
    and ``apiFallback`` are put in the registered spelling, which is lower case.
    An API without a compatibility profile takes the core profile.  The window system is not settled here:
    :meth:`~OpenGLContext.context.Context.chooseWindowSystem` reads the
    definition, ``OPENGLCONTEXT_BACKEND`` and the API's own window systems
    together.
    """
    plugin = render_api.registration(definition.api)
    if str(definition.api) != plugin.name:
        definition.api = plugin.name
    fallbacks = []
    for named in definition.apiFallback:
        try:
            fallbacks.append(render_api.registration(named))
        except ValueError as error:
            raise ValueError('apiFallback: %s' % (error,)) from None
    if [str(named) for named in definition.apiFallback] != [one.name for one in fallbacks]:
        definition.apiFallback = [one.name for one in fallbacks]
    if profile_named and definition.profile == 'compatibility':
        for one in [plugin, *fallbacks]:
            if not one.compatibility:
                raise ValueError(
                    "api=%r has no compatibility profile: it draws with shaders "
                    "only, so profile='compatibility' needs api='gl'" % (one.name,))
    if not plugin.compatibility:
        definition.profile = 'core'


def by_default(definition: Any) -> bool:
    """Whether the definition's API is the platform's default: neither the definition nor ``OPENGLCONTEXT_API`` names one."""
    return not renderoptions.was_set(definition, 'api', render_api.ENVIRONMENT)


def _needs_gl(definition: Any, overrides_render: bool) -> str:
    """Why a context nothing named an API for has to be a desktop GL one, or ``''``."""
    if definition.profile == 'compatibility':
        return "profile='compatibility'"
    if definition.renderer == 'vrml97':
        return "renderer='vrml97'"
    if overrides_render:
        return 'Render(), which the OpenGL passes alone call'
    return ''


_reported: set[tuple[str, ...]] = set()


def _report_once(key: tuple[str, ...], message: str, *arguments: Any) -> None:
    if key not in _reported:
        _reported.add(key)
        log.warning(message, *arguments)


def report_renderer(*asked: Optional[str]) -> None:
    """Log, once a process, that a context asking for ``renderer='vrml97'`` is drawn with PBR

    ``asked`` is what the context's class and its definition name.
    """
    if 'vrml97' in asked:
        _report_once(
            ('renderer', 'vrml97'),
            "renderer='vrml97' was asked for: the scene is drawn with PBR, the only core-profile renderer. "
            "lighting='x3d' lights it by X3D's rules (Phong Materials).")


def forget_reports() -> None:
    """Report each fallback again at its next occurrence."""
    _reported.clear()


def settle_default(definition: Any, apis: Sequence[str], overrides_render: bool, program: str) -> None:
    """Take ``gl`` for a context whose API is the default and which needs desktop GL.

    A definition with ``profile='compatibility'`` or ``renderer='vrml97'``, and a
    context class that overrides ``Render``, are drawn by desktop GL.  ``apis``
    are those ``program`` declares, empty where it declares none.  A class that
    overrides ``Render`` is logged once where the API it would draw with is one it
    declares, or it declares none: the message names what to set, or says that
    ``Render`` is not called.
    """
    wanted = str(definition.api)
    named = not by_default(definition)
    # An API outside the declared ones is replaced by one of them in settle_declared.
    undeclared = bool(apis) and wanted not in apis
    if named or (apis and 'gl' not in apis):
        if overrides_render and not undeclared and wanted not in ('gl', 'gles'):
            _report_once(
                ('render', program, wanted),
                "%s overrides Render(), which api=%r does not call. Set api = 'gl' on the class to draw with it.",
                program, wanted)
        return
    if wanted == 'gl':
        return
    why = _needs_gl(definition, overrides_render)
    if not why:
        return
    if overrides_render and not undeclared:
        _report_once(
            ('render', program),
            "%s overrides Render(), which only the OpenGL passes call: it is drawn with api='gl'. "
            "Set api = 'gl' on the class, or api = 'vulkan' where Render() draws nothing.", program)
    definition.api = 'gl'


def fallback_for(api: str, apis: Sequence[str]) -> str:
    """The API a context takes where the default ``api`` is unusable, among those it declares (any, where ``apis`` is empty); ``''`` for none."""
    for name in ('gl', 'gles'):
        if name != api and (not apis or name in apis):
            return name
    return ''


def unfit_by_default(api: str) -> Optional[str]:
    """Why ``api`` is not to be used where nothing asked for it, though a context of it might open; None where nothing says so.

    A backend says so with an ``unfit_as_default()`` method.
    """
    check = getattr(render_api.for_api(api), 'unfit_as_default', None)
    return None if check is None else check()


def report_fallback(api: str, fallback: str, reason: str) -> None:
    """Log, once a process for each reason, that ``fallback`` is used in place of the default ``api``."""
    _report_once(
        ('fallback', api, fallback, reason),
        'The default graphics API %r is not used, and %r is: %s. Set OPENGLCONTEXT_API or '
        'ContextDefinition.api to name one.', api, fallback, reason)


def settle_declared(definition: Any, apis: Sequence[str], named: bool, program: str) -> None:
    """Put one of ``apis``, those the context class ``program`` draws with, in ``definition.api``.

    ``named`` says the definition itself names an API, which has to be one of
    ``apis``; :class:`ValueError` where it is not.  Otherwise the API is the one
    ``OPENGLCONTEXT_API`` names, or the default, where that is one of ``apis``,
    and the first of ``apis`` where it is not.  A variable that is passed over
    is logged as a warning.  An ``apiFallback`` entry outside ``apis`` is dropped.
    """
    supported = [render_api.canonical(one) for one in apis]
    listed = ', '.join(repr(one) for one in supported)
    if definition.apiFallback:
        definition.apiFallback = [
            one for one in definition.apiFallback if render_api.canonical(one) in supported]
    if named:
        if render_api.canonical(definition.api) not in supported:
            raise ValueError('%s draws with %s; it was asked for api=%r' % (program, listed, str(definition.api)))
        return
    asked = render_api.environment_api()
    wanted = asked or render_api.platform_default()
    if wanted not in supported:
        wanted = supported[0]
        if asked:
            log.warning('OPENGLCONTEXT_API=%s is not used: %s draws with %s, and takes %r', asked, program, listed, wanted)
    elif not asked:
        # Left unset, so that it is still the default and may fall back.
        return
    definition.api = wanted


def require_window_system(api: str, name: str) -> None:
    """Raise :class:`~OpenGLContext.windowsystem.WindowSystemUnavailable` where ``name`` cannot make ``api`` contexts.

    Loads the window system ``name`` to read its
    :attr:`~OpenGLContext.windowsystem.WindowSystem.apis`.
    """
    from OpenGLContext import windowsystem

    windowsystem.require_serves(name, api)
