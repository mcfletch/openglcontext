"""Which API a context is made for, and what that allows.

``ContextDefinition.api`` names the graphics API a context draws with, one of
those :mod:`OpenGLContext.render.api` registers.  The engine's own:

``gl``
    Desktop OpenGL, core or compatibility profile.  The default.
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
    Vulkan 1.3 through ``OpenGL.vk``.  The context owns a Vulkan device and no
    GL context, and is drawn by the WebGPU raster pass, or by ray tracing
    (:class:`~OpenGLContext.passes.vulkanraytracepass.VulkanRayTracePass`)
    where ``definition.rayTracing`` is on.

The window system makes the context, and a window system says which APIs it
makes contexts for (:attr:`~OpenGLContext.windowsystem.WindowSystem.apis`);
:func:`require_window_system` checks the pair.
"""
from __future__ import annotations

from typing import Any

from OpenGLContext.render import api as render_api

__all__ = [
    'ES_FLOOR',
    'ES_CEILING',
    'es_versions',
    'explain_import_failure',
    'require_window_system',
    'settle',
]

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


def require_window_system(api: str, name: str) -> None:
    """Raise :class:`~OpenGLContext.windowsystem.WindowSystemUnavailable` where ``name`` cannot make ``api`` contexts.

    Loads the window system ``name`` to read its
    :attr:`~OpenGLContext.windowsystem.WindowSystem.apis`.
    """
    from OpenGLContext import windowsystem

    windowsystem.require_serves(name, api)
