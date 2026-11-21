"""The object that stands for one graphics API, and which one the calling thread draws with.

A :class:`Backend` is the API's side of everything the engine asks that is not a
resource: what the current context reports about itself, and (as the seams of
``plans/RENDERING-BACKENDS.md`` land) the shader text its compiler takes and the
calls the API spells its own way.  The implementations are the packages of
``OpenGLContext.backends``; this module names none of them and imports no API.

A context activates its backend when it is made and each time it becomes current
(:func:`activate`).  :func:`current` answers the calling thread's backend, then the
last one any thread activated, then the one ``OPENGLCONTEXT_API`` names.
"""
from __future__ import annotations

import importlib
import threading
from typing import Any, Optional, Protocol

from OpenGLContext import renderoptions
from OpenGLContext.render.capabilities import DriverReport

__all__ = ['Backend', 'activate', 'current', 'default_api', 'deactivate']


class Backend(Protocol):
    """One graphics API's implementation of what the engine asks of it."""

    #: ``'gl'``, ``'gles'`` or ``'webgpu'``.
    api: str

    def context_key(self) -> Any:
        """A hashable name for the API context that is current on this thread, or None where there is none."""

    def read_driver(self) -> DriverReport:
        """What the current context reports about itself; raises where no context is current."""


_local = threading.local()
_process: Optional[Backend] = None


def default_api() -> str:
    """The API a context uses where its definition names none: ``OPENGLCONTEXT_API``, else ``gl``."""
    return renderoptions.env_choice('OPENGLCONTEXT_API', renderoptions.CHOICES['api'], {}, 'gl')


def activate(backend: Backend) -> None:
    """Make ``backend`` the one the calling thread draws with, and the fallback for other threads."""
    global _process
    _local.backend = backend
    _process = backend


def deactivate(backend: Backend) -> None:
    """Forget ``backend`` as this thread's and the process's backend, where it is still the one."""
    global _process
    if getattr(_local, 'backend', None) is backend:
        _local.backend = None
    if _process is backend:
        _process = None


def current() -> Backend:
    """The backend the calling thread draws with.

    The thread's own activation comes first.  A thread that never activated one
    (a loader or an upload thread) takes the last activation of any thread, and
    a process that has activated none takes the backend of :func:`default_api`.
    """
    backend = getattr(_local, 'backend', None)
    if backend is not None:
        return backend  # type: ignore[no-any-return]  # a threading.local attribute is Any
    if _process is not None:
        return _process
    return _named(default_api())


def _named(api: str) -> Backend:
    """The backend for ``api``, looked up in ``OpenGLContext.backends`` at the call so this module imports none."""
    backends = importlib.import_module('OpenGLContext.backends')
    return backends.for_api(api)  # type: ignore[no-any-return]  # a module found by name is Any
