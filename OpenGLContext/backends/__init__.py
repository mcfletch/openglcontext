"""The graphics APIs the engine draws with, one package each.

``gl`` is desktop OpenGL (core and compatibility profiles) and imports ``OpenGL.GL``.
``gles`` is OpenGL ES 3 and imports ``OpenGL.GLES3`` only, so a platform that has ES and
no desktop library runs it.  ``webgpu`` is WebGPU, a stub that makes the device of
:mod:`OpenGLContext.renderapi.webgpu`.  ``common`` is pure Python they share.
A backend imports its own API binding and ``common``, and never another backend.

:func:`for_api` answers the one backend object of an API, made at its first use.
Code outside this package reaches a backend through
:func:`OpenGLContext.render.backend.current`; it does not import the ``gl``, ``gles`` or
``webgpu`` package.  The WebGPU pass modules are the listed exception (``BACKEND_IMPORTERS``
in ``tools/gl_surface.py``), and ``tests/unit/test_backend_boundary.py`` holds the rule.
"""
from __future__ import annotations

import threading
from typing import Any

from OpenGLContext.render.backend import Backend

__all__ = ['binding', 'bindings', 'for_api']

_BACKENDS: dict[str, Backend] = {}
_LOCK = threading.RLock()


def for_api(api: str) -> Backend:
    """The backend of ``api`` (``'gl'``, ``'gles'`` or ``'webgpu'``); ``ValueError`` for another name.

    The backend's package is imported here and not before, so a process that draws with
    one API loads no other API's binding.
    """
    backend = _BACKENDS.get(api)
    if backend is not None:
        return backend
    with _LOCK:
        backend = _BACKENDS.get(api)
        if backend is None:
            backend = _BACKENDS[api] = _make(api)
    return backend


def binding(api: str) -> Any:
    """The binding module the GL-family backend of ``api`` draws through (``OpenGL.GL`` for ``'gl'``); ``ValueError`` for WebGPU, which has none."""
    kit = getattr(for_api(api), 'resource_kit', None)
    if kit is None:
        raise ValueError('the %s backend draws through no binding module' % (api,))
    return kit.api


def bindings() -> list[Any]:
    """The binding module each GL-family backend made so far draws through, as ``OpenGL.GL`` is desktop GL's."""
    with _LOCK:
        made = list(_BACKENDS.values())
    return [kit.api for kit in (getattr(backend, 'resource_kit', None) for backend in made) if kit is not None]


def _make(api: str) -> Backend:
    if api == 'gl':
        from OpenGLContext.backends.gl import GLBackend

        return GLBackend()
    if api == 'gles':
        from OpenGLContext.backends.gles import GLESBackend

        return GLESBackend()
    if api == 'webgpu':
        from OpenGLContext.backends.webgpu import WebGPUBackend

        return WebGPUBackend()
    raise ValueError('api %r has no backend; the backends are gl, gles and webgpu' % (api,))
