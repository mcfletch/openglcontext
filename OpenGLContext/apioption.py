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
is WebGPU through wgpu (``pip install OpenGLContext[webgpu]``). Without the option
the API is ``OPENGLCONTEXT_API``, and desktop OpenGL where that is unset.
"""
from __future__ import annotations

import argparse
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.renderapi.contexts import APIS

__all__ = ['add_api_argument', 'apply_api', 'definition_fields']


def add_api_argument(parser: argparse.ArgumentParser) -> None:
    """Add ``--api`` to ``parser``.

    The value lands in ``api`` as one of :data:`~OpenGLContext.renderapi.contexts.APIS`.
    Where the option is not given, ``api`` is the parser's own default for an
    option nobody passed (``None``, unless the parser sets ``argument_default``).
    """
    parser.add_argument(
        '--api', choices=APIS, metavar='{%s}' % ','.join(APIS),
        help='the graphics API to draw with: gl (desktop OpenGL), gles (OpenGL ES 3) '
             'or webgpu (WebGPU through wgpu, installed with pip install '
             'OpenGLContext[webgpu]). Default: $OPENGLCONTEXT_API, else gl')


def _named(api: Optional[str]) -> Optional[str]:
    """``api``, else the API ``OPENGLCONTEXT_API`` names, else ``None``."""
    if api:
        return api
    return renderoptions.env_choice(
        'OPENGLCONTEXT_API', renderoptions.CHOICES['api'], {}, '') or None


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
    needs no window.
    """
    api = _named(api)
    if api is None:
        return {}
    fields: dict[str, Any] = {'api': api}
    if api == 'webgpu' and windowed:
        fields['windowsystem'] = 'glfw'
    return fields
