"""The graphics APIs the engine can draw with, registered by name.

An API is a :class:`~OpenGLContext.plugins.RenderAPI` naming the dotted path of
its :class:`~OpenGLContext.render.backend.Backend` class.  The engine registers
``gl``, ``gles``, ``webgpu`` and ``vulkan``; a distribution registers another in the
``openglcontext.renderapis`` entry-point group::

    [project.entry-points."openglcontext.renderapis"]
    metal = "oglc_metal:MetalBackend"

Nothing is imported until :func:`for_api` is asked for the name, and a backend
whose package will not import raises
:class:`~OpenGLContext.render.device.DeviceUnavailable` with what to install.

``ContextDefinition.api``, ``OPENGLCONTEXT_API`` and ``--api`` all name an API
this registry holds.  Where nothing names one the API is :func:`platform_default`:
``vulkan`` on Windows and Linux, ``gl`` elsewhere.  A context whose API came
from that default takes ``gl`` where Vulkan is unusable
(:meth:`~OpenGLContext.context.Context.openWindowSystem`); a named API is never
replaced.  :func:`default_api` is the one reader of the environment
variable: it is read at the first ask, and :func:`OpenGLContext.renderoptions.set_env`
is the one call that makes it read again.

This module imports no graphics API.
"""
from __future__ import annotations

import logging
import sys
import threading
from typing import TYPE_CHECKING

from OpenGLContext import plugins, renderoptions
from OpenGLContext.render.device import DeviceUnavailable

if TYPE_CHECKING:
    from OpenGLContext.render.backend import Backend

__all__ = [
    'ENTRY_POINT_GROUP', 'ENVIRONMENT', 'VULKAN_PLATFORMS', 'canonical', 'default_api', 'environment_api', 'for_api',
    'forget', 'made', 'names', 'platform_default', 'registration',
]

log = logging.getLogger(__name__)

#: The entry-point group a distribution names its graphics APIs in, as
#: ``name = "package.module:BackendClass"``.
ENTRY_POINT_GROUP = 'openglcontext.renderapis'

#: The environment variable that names the API a context uses where its definition names none.
ENVIRONMENT = 'OPENGLCONTEXT_API'

#: The platforms (``sys.platform``) whose default API is Vulkan.
VULKAN_PLATFORMS = ('linux', 'win32')

_BACKENDS: dict[str, Backend] = {}
_LOCK = threading.RLock()


def names() -> tuple[str, ...]:
    """The registered API names, in registration order.

    The engine's own are registered as :mod:`OpenGLContext` loads; those other
    distributions declare in :data:`ENTRY_POINT_GROUP` are added the first time
    this is asked, from their metadata and without importing them.
    """
    plugins.discover(plugins.RenderAPI, ENTRY_POINT_GROUP)
    return tuple(plugin.name for plugin in plugins.RenderAPI.all())


def _lookup(name: object) -> plugins.RenderAPI | None:
    """The registration of the API ``name`` spells, or None."""
    wanted = str(name).strip().lower()
    names()
    found = plugins.RenderAPI.by_name(wanted)
    assert found is None or isinstance(found, plugins.RenderAPI)
    return found


def registration(name: object) -> plugins.RenderAPI:
    """The :class:`~OpenGLContext.plugins.RenderAPI` registered as ``name``, case and surrounding space ignored.

    Raises :class:`ValueError` naming the registered APIs where there is none.
    """
    found = _lookup(name)
    if found is None:
        raise ValueError('api %r is not one of %s' % (name, ', '.join(names())))
    return found


def canonical(name: object) -> str:
    """The registered spelling of ``name``, which is lower case; :class:`ValueError` for an API that is not registered."""
    return registration(name).name


def for_api(name: str) -> Backend:
    """The backend of the API called ``name``, made at its first ask and the same object after.

    The backend's package is imported here and not before, so a process that draws
    with one API loads no other API's binding.  :class:`ValueError` for a name that
    is not registered; :class:`~OpenGLContext.render.device.DeviceUnavailable`,
    carrying the install instruction, where the package will not import.
    """
    backend = _BACKENDS.get(name)
    if backend is not None:
        return backend
    plugin = registration(name)
    with _LOCK:
        backend = _BACKENDS.get(plugin.name)
        if backend is None:
            backend = _BACKENDS[plugin.name] = _make(plugin)
    return backend


def _make(plugin: plugins.RenderAPI) -> Backend:
    """A new backend object from the class ``plugin`` names."""
    try:
        cls = plugins.importByName(plugin.import_path)
    except ImportError as error:
        raise DeviceUnavailable(unavailable_text(plugin, error)) from error
    backend: Backend = cls()
    return backend


def unavailable_text(plugin: plugins.RenderAPI, error: object) -> str:
    """The sentence for an API whose package, or a package it needs, will not import: ``error`` and then the install instruction, where there is one."""
    text = 'The %r graphics API will not load (%s): %s' % (plugin.name, plugin.import_path, error)
    if plugin.install:
        text += '. ' + plugin.install
    return text


def made() -> list[Backend]:
    """The backend of each API made so far."""
    with _LOCK:
        return list(_BACKENDS.values())


def forget(name: str) -> None:
    """Drop the backend made for ``name``, so the next :func:`for_api` makes another.

    For a package that unregisters an API and a test that registers one.
    """
    found = _lookup(name)
    with _LOCK:
        _BACKENDS.pop(name if found is None else found.name, None)


def _read_environment() -> str:
    raw = renderoptions.env_text(ENVIRONMENT)
    if not raw:
        return ''
    found = _lookup(raw)
    if found is None:
        log.warning('ignoring %s=%r: expected one of %s', ENVIRONMENT, raw, ', '.join(names()))
        return ''
    return found.name


def environment_api() -> str:
    """The API ``OPENGLCONTEXT_API`` names, or ``''`` where it is unset, blank or not a registered API.

    Read at the first ask and kept: a value that names no registered API is
    logged once, naming the variable and the APIs there are.
    :func:`OpenGLContext.renderoptions.set_env` and
    :func:`~OpenGLContext.renderoptions.reset_env_cache` make it read again.
    """
    return str(renderoptions.env_once(ENVIRONMENT, _read_environment))


def platform_default() -> str:
    """``vulkan`` on the :data:`VULKAN_PLATFORMS`, else ``gl``."""
    return 'vulkan' if sys.platform in VULKAN_PLATFORMS else 'gl'


def default_api() -> str:
    """The API a context uses where its definition names none: :func:`environment_api`, else :func:`platform_default`."""
    return environment_api() or platform_default()
