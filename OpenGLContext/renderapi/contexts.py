"""Which API a context is made for, and what that allows.

``ContextDefinition.api`` names the graphics API a context draws with:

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

The window system makes the context, and not every toolkit can make an ES one;
:func:`require_window_system` says which.
"""
from __future__ import annotations

from typing import Any

__all__ = [
    'APIS',
    'ES_FLOOR',
    'ES_CEILING',
    'ES_WINDOW_SYSTEMS',
    'WEBGPU_WINDOW_SYSTEMS',
    'es_versions',
    'explain_import_failure',
    'require_window_system',
    'settle',
]

#: The APIs a definition may name.
APIS: tuple[str, ...] = ('gl', 'gles', 'webgpu')

#: The oldest and newest ES versions the engine asks for.  3.0 has the
#: framebuffer, instancing, uniform-buffer and immutable-storage calls the
#: shader path is written against; 3.2 is the newest release.
ES_FLOOR: tuple[int, int] = (3, 0)
ES_CEILING: tuple[int, int] = (3, 2)

#: The window systems that can make an ES context: EGL gives one directly, and
#: GLFW asks EGL for it.
ES_WINDOW_SYSTEMS = frozenset(['egl', 'glfw'])

#: The window systems that can make a WebGPU context.  The GL toolkits make GL
#: contexts and nothing else, so WebGPU has window systems of its own: ``webgpu``
#: draws offscreen and ``webgpu-glfw`` presents into a GLFW window.
WEBGPU_WINDOW_SYSTEMS = frozenset(['webgpu', 'webgpu-glfw'])

#: The windowless defaults, which ``api='webgpu'`` takes the place of where a
#: context class pinned one (``EGLContext`` pins ``egl``).
_GL_OFFSCREEN = frozenset(['', 'egl', 'wgl', 'offscreen'])


#: What an API needs installed, said where a window system for it will not import.
_INSTALL = {
    'gles': (
        "api='gles' draws through EGL, which needs the platform's EGL and OpenGL ES "
        'libraries (libEGL and libGLESv2, from Mesa or the GPU driver) and the '
        'OpenGL.EGL binding'),
    'webgpu': (
        "api='webgpu' needs the wgpu package: pip install OpenGLContext[webgpu]"),
}


def explain_import_failure(api: str, error: Any) -> Any:
    """``error``, a window system that will not import, with what ``api`` needs added.

    Returns a :class:`~OpenGLContext.windowsystem.WindowSystemImportFailed` whose
    message is the original followed by the install instruction for ``api``;
    ``gl`` has none and returns ``error`` itself.
    """
    from OpenGLContext.windowsystem import WindowSystemImportFailed

    needs = _INSTALL.get(api)
    if needs is None or not isinstance(error, WindowSystemImportFailed):
        return error
    return WindowSystemImportFailed('%s. %s' % (error, needs))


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
    not in :data:`APIS`, and for ``gles`` or ``webgpu`` with the compatibility
    profile named.  Both take the core profile, since they have no other.  A
    ``webgpu`` definition that names no window system, or the windowless GL
    default a context class pinned, takes the ``webgpu`` window system; one that
    names ``glfw`` takes ``webgpu-glfw``, which presents into a GLFW window.
    """
    api = str(definition.api)
    if api not in APIS:
        raise ValueError('api %r is not one of %s' % (api, ', '.join(APIS)))
    if api == 'gl':
        return
    if profile_named and definition.profile == 'compatibility':
        raise ValueError(
            "api=%r has no compatibility profile: it draws with shaders "
            "only, so profile='compatibility' needs api='gl'" % (api,))
    definition.profile = 'core'
    if api == 'webgpu' and str(definition.windowsystem or '') in _GL_OFFSCREEN:
        definition.windowsystem = 'webgpu'
    elif api == 'webgpu' and str(definition.windowsystem or '') == 'glfw':
        definition.windowsystem = 'webgpu-glfw'


def require_window_system(api: str, name: str) -> None:
    """Raise :class:`~OpenGLContext.windowsystem.WindowSystemUnavailable` where ``name`` cannot make ``api`` contexts."""
    from OpenGLContext.windowsystem import WindowSystemUnavailable

    if api == 'gles' and name not in ES_WINDOW_SYSTEMS:
        raise WindowSystemUnavailable(
            "The %r window system cannot make an OpenGL ES context (api='gles'); "
            "the window systems that can: %s"
            % (name, ', '.join(sorted(ES_WINDOW_SYSTEMS))))
    if api == 'webgpu' and name not in WEBGPU_WINDOW_SYSTEMS:
        raise WindowSystemUnavailable(
            "The %r window system cannot make a WebGPU context (api='webgpu'); "
            "the window systems that can: %s"
            % (name, ', '.join(sorted(WEBGPU_WINDOW_SYSTEMS))))
    if api == 'gl' and name in WEBGPU_WINDOW_SYSTEMS:
        raise WindowSystemUnavailable(
            "The %r window system makes WebGPU contexts only, not api='gl'" % (name,))
