"""Which API a context is made for, and what that allows.

``ContextDefinition.api`` names the graphics API a context draws with:

``gl``
    Desktop OpenGL, core or compatibility profile.  The default.
``gles``
    OpenGL ES 3.0 or later, always on the shader path.  The version the engine
    asks for is the highest the driver gives from 3.2 down to 3.0, and
    ``definition.version`` lowers the ceiling.  The fixed-function pipeline is
    desktop GL's alone, so ``gles`` with ``profile='compatibility'`` is an error.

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
    'es_versions',
    'require_window_system',
    'settle',
]

#: The APIs a definition may name.
APIS: tuple[str, ...] = ('gl', 'gles')

#: The oldest and newest ES versions the engine asks for.  3.0 has the
#: framebuffer, instancing, uniform-buffer and immutable-storage calls the
#: shader path is written against; 3.2 is the newest release.
ES_FLOOR: tuple[int, int] = (3, 0)
ES_CEILING: tuple[int, int] = (3, 2)

#: The window systems that can make an ES context: EGL gives one directly, and
#: GLFW asks EGL for it.
ES_WINDOW_SYSTEMS = frozenset(['egl', 'glfw'])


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
    not in :data:`APIS`, and for ``gles`` with the compatibility profile named.
    An ES definition takes the core profile, since ES has no other.
    """
    api = str(definition.api)
    if api not in APIS:
        raise ValueError('api %r is not one of %s' % (api, ', '.join(APIS)))
    if api != 'gles':
        return
    if profile_named and definition.profile == 'compatibility':
        raise ValueError(
            "api='gles' has no compatibility profile: ES draws with shaders "
            "only, so profile='compatibility' needs api='gl'")
    definition.profile = 'core'


def require_window_system(api: str, name: str) -> None:
    """Raise :class:`~OpenGLContext.windowsystem.WindowSystemUnavailable` where ``name`` cannot make ``api`` contexts."""
    if api == 'gles' and name not in ES_WINDOW_SYSTEMS:
        from OpenGLContext.windowsystem import WindowSystemUnavailable

        raise WindowSystemUnavailable(
            "The %r window system cannot make an OpenGL ES context (api='gles'); "
            "the window systems that can: %s"
            % (name, ', '.join(sorted(ES_WINDOW_SYSTEMS))))
