"""The graphics APIs the engine draws with, one package each.

``gl`` is desktop OpenGL (core and compatibility profiles) and imports ``OpenGL.GL``.
``gles`` is OpenGL ES 3 and imports ``OpenGL.GLES3`` only, so a platform that has ES and
no desktop library runs it.  ``vulkan`` is Vulkan 1.3 through ``OpenGL.vk``, with its own
device (:mod:`OpenGLContext.backends.vulkan.device`).  ``webgpu`` is WebGPU, whose device is in
:mod:`OpenGLContext.backends.webgpu`.  ``common`` is pure Python they share, and ``windowing``
holds the window-system libraries PyOpenGL binds.
A backend imports its own API binding and ``common``, and never another backend.

Each API is registered by name in :mod:`OpenGLContext.render.api`, which
:func:`for_api` answers: the one backend object of an API, made at its first use.
A package outside the engine registers its own API there and needs nothing from this one.
Code outside this package reaches a backend through
:func:`OpenGLContext.render.backend.current`; it does not import the ``gl``, ``gles``,
``vulkan`` or ``webgpu`` package.  The window systems that make a device and
``testing/glcontext.py`` are the listed exceptions (``BACKEND_IMPORTERS`` in
``tools/gl_surface.py``), and ``tests/unit/backends/test_backend_boundary.py`` holds the rule.
"""
from __future__ import annotations

from typing import Any

from OpenGLContext.render.api import for_api, made

__all__ = ['binding', 'bindings', 'for_api']


def binding(api: str) -> Any:
    """The binding module the GL-family backend of ``api`` draws through (``OpenGL.GL`` for ``'gl'``); ``ValueError`` for WebGPU, which has none."""
    kit = getattr(for_api(api), 'resource_kit', None)
    if kit is None:
        raise ValueError('the %s backend draws through no binding module' % (api,))
    return kit.api


def bindings() -> list[Any]:
    """The binding module each GL-family backend made so far draws through, as ``OpenGL.GL`` is desktop GL's."""
    return [kit.api for kit in (getattr(backend, 'resource_kit', None) for backend in made()) if kit is not None]
