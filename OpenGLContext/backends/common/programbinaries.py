"""Linked programs kept on disk as the driver's own binaries, so a program linked at one start is read back at the next.

A large program takes seconds to compile and link, and the first frame that asks for it waits that long. The driver can
give the program it linked back as a binary (``glGetProgramBinary``); a later run hands that binary to a new program
(``glProgramBinary``) and the link status says whether the driver took it. :class:`ProgramBinaries` keeps those binaries
in a :class:`~OpenGLContext.diskcache.DiskCache`, each under a key made of everything the link was made from: the text of
each stage as the driver is given it, the attribute locations and fragment outputs bound before the link, and the driver's
vendor, renderer and version strings. A changed shader, another GPU or a new driver finds no entry, and a binary the driver
refuses is removed and the program compiled from its sources.

The drivers keep a shader cache of their own, but not every one does, and NVIDIA's is a file a process holds: a second
process running at the same time compiles everything again.

``OPENGLCONTEXT_PROGRAM_CACHE`` names the directory, or turns the cache off with ``0``, ``off`` or ``false``; by default it
is ``OpenGLContext/programs`` in the user's cache directory. The module imports no graphics API: the backend passes its
binding.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import diskcache, renderoptions

__all__ = ['ENVIRONMENT', 'LIMIT', 'ProgramBinaries', 'directory']

log = logging.getLogger(__name__)

#: The variable naming the directory, or turning the cache off.
ENVIRONMENT = renderoptions.MACHINE[0]
#: The most the directory holds in bytes; the entries least recently read go first.
LIMIT = 1 << 30
_OFF = frozenset({'0', 'off', 'false', 'no'})


def directory(value: Optional[str] = None) -> Optional[str]:
    """Where the binaries are kept: ``value`` (by default :data:`ENVIRONMENT`'s), or None where it turns the cache off.

    An empty value is ``OpenGLContext/programs`` in the user's cache directory, None where the platform has none.
    """
    text = (renderoptions.env_text_once(ENVIRONMENT) if value is None else value).strip()
    if text.lower() in _OFF:
        return None
    if text:
        return text
    from OpenGLContext import userpaths

    try:
        return os.path.join(userpaths.cachedirectory(), 'OpenGLContext', 'programs')
    except OSError:
        return None


class ProgramBinaries:
    """The program binaries of one driver, over its binding module ``api``, kept in ``cache``.

    :meth:`for_api` makes one where the binding has the calls and the cache is on. :meth:`key` reads the strings of the
    driver of the current context.
    """

    def __init__(self, api: Any, cache: diskcache.DiskCache, api_error: type[Exception]) -> None:
        self.api = api
        self.api_error = api_error
        self.cache = cache

    @classmethod
    def for_api(cls, api: Any, api_error: type[Exception], where: Optional[str] = None) -> Optional[ProgramBinaries]:
        """The binaries of the driver ``api`` reaches, kept in :func:`directory` of ``where``; None where the cache is off
        or the binding has no program binaries."""
        found = directory(where)
        if found is None or not all(
                callable(getattr(api, name, None)) for name in ('glGetProgramBinary', 'glProgramBinary', 'glProgramParameteri')):
            return None
        return cls(api, diskcache.DiskCache(found, LIMIT), api_error)

    def driver(self) -> tuple[str, ...]:
        """The vendor, renderer and version strings of the driver of the current context.

        Read for each key: the contexts of one process may be made by more than one driver.
        """
        api = self.api
        return tuple(_text(api.glGetString(name)) for name in (api.GL_VENDOR, api.GL_RENDERER, api.GL_VERSION))

    def key(self, stages: Sequence[tuple[str, str]], attributes: Mapping[str, int], outputs: Sequence[str]) -> str:
        """The key of a program linked from ``stages`` (each stage's name and the text the driver is given), with
        ``attributes`` bound to their locations and ``outputs`` to colour 0."""
        return self.cache.key('program', self.driver(), [list(stage) for stage in stages],
                              sorted(attributes.items()), list(outputs))

    def retrievable(self, program: int) -> None:
        """Ask the driver to keep the binary of ``program`` when it is linked; called before the link."""
        api = self.api
        api.glProgramParameteri(program, api.GL_PROGRAM_BINARY_RETRIEVABLE_HINT, api.GL_TRUE)

    def load(self, program: int, key: str) -> bool:
        """Whether ``program`` is linked from the binary kept under ``key``; a binary the driver refuses is removed."""
        entry = self.cache.load(key)
        if entry is None:
            return False
        api = self.api
        binary = np.ascontiguousarray(entry.arrays['binary'], dtype=np.uint8)
        try:
            api.glProgramBinary(program, int(entry.meta['format']), binary, int(binary.size))
            linked = bool(int(api.glGetProgramiv(program, api.GL_LINK_STATUS)))
        except (self.api_error, KeyError, ValueError) as error:
            log.info('a kept program binary was not loaded: %s', error)
            linked = False
        if not linked:
            self.cache.discard(key)
        return linked

    def store(self, program: int, key: str) -> bool:
        """Keep the binary of the linked ``program`` under ``key``; False where the driver gave none or it was not written."""
        api = self.api
        try:
            size = int(api.glGetProgramiv(program, api.GL_PROGRAM_BINARY_LENGTH))
            if size <= 0:
                return False
            binary = np.zeros(size, dtype=np.uint8)
            length = np.zeros(1, dtype=np.int32)
            kind = np.zeros(1, dtype=np.uint32)
            api.glGetProgramBinary(program, size, length, kind, binary)
        except (self.api_error, TypeError, ValueError) as error:
            log.info('the driver gave no program binary: %s', error)
            return False
        if int(length[0]) <= 0:
            return False
        return self.cache.store(key, diskcache.Entry({'binary': binary[:int(length[0])]}, {'format': int(kind[0])}))


def _text(value: Any) -> str:
    return value.decode('utf-8', 'replace') if isinstance(value, bytes) else str(value or '')
