"""The ``--api`` command-line option: which graphics API a program draws with.

A command with a window adds the option to its parser, applies what was parsed
before it makes a context, and puts :func:`definition_fields` into the
definition it opens the window with::

    parser = argparse.ArgumentParser()
    add_api_argument(parser)
    options = parser.parse_args()
    apply_api(options.api)
    MyContext.ContextMainLoop(definition=ContextDefinition(
        title='My program', **definition_fields(options.api)))

``--api gl`` is desktop OpenGL, ``--api gles`` is OpenGL ES 3 and ``--api webgpu``
is WebGPU through wgpu (``pip install OpenGLContext[webgpu]``). ``--api vulkan``
is Vulkan 1.3. Without the option
the API is ``OPENGLCONTEXT_API``, and where that is unset the platform's default
(:func:`~OpenGLContext.render.api.platform_default`).

See ``docs/viewer.rst``.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.render import api as render_api

__all__ = ['add_api_argument', 'apply_api', 'definition_fields']


def add_api_argument(parser: argparse.ArgumentParser, choices: Optional[Sequence[str]] = None) -> None:
    """Add ``--api`` to ``parser``, taking ``choices`` where a program draws with only some APIs.

    The value lands in ``api`` as one of :func:`~OpenGLContext.render.api.names`, the
    registered APIs, which include any a distribution registers.
    Where the option is not given, ``api`` is the parser's own default for an
    option nobody passed (``None``, unless the parser sets ``argument_default``).
    """
    choices = tuple(choices or render_api.names())
    parser.add_argument(
        '--api', choices=choices, metavar='{%s}' % ','.join(choices),
        help='the graphics API to draw with: gl (desktop OpenGL), gles (OpenGL ES 3), '
             'webgpu (WebGPU through wgpu, installed with pip install '
             'OpenGLContext[webgpu]) or a registered one. Default: $OPENGLCONTEXT_API, else vulkan on Windows and Linux '
             '(gl where Vulkan is unusable) and gl elsewhere')


def _named(api: Optional[str]) -> Optional[str]:
    """``api``, else the API ``OPENGLCONTEXT_API`` names, else ``None``."""
    if api:
        return api
    return render_api.environment_api() or None


def apply_api(api: Optional[str]) -> None:
    """Make ``api`` the API of every context this process makes that names none.

    A thread that draws with no context of its own, such as a loader thread,
    reads ``OPENGLCONTEXT_API``, so the choice is put there as well as in the
    definition. ``None`` leaves the environment as it is.
    """
    if api:
        renderoptions.set_env('OPENGLCONTEXT_API', api)


def definition_fields(api: Optional[str], *, windowed: bool = True) -> dict[str, Any]:
    """The :class:`~OpenGLContext.contextdefinition.ContextDefinition` fields that choose ``api``.

    ``api`` of ``None`` is whatever ``OPENGLCONTEXT_API`` names, and no fields
    where it names nothing. A WebGPU context draws offscreen unless the
    definition names ``glfw``, which opens the window system that presents into a
    GLFW window; ``windowed=False`` is for a program that writes a picture and
    needs no window, and names the API's offscreen window system so that
    ``OPENGLCONTEXT_BACKEND`` does not open one.
    """
    api = _named(api)
    if api is None:
        return {}
    fields: dict[str, Any] = {'api': api}
    plugin = render_api.registration(api)
    if windowed and plugin.window_system_for('glfw') != 'glfw':
        fields['windowsystem'] = 'glfw'
    elif plugin.windowsystem:
        fields['windowsystem'] = plugin.windowsystem
    return fields
