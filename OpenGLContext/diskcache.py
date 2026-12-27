"""Generated arrays kept on disk between runs, for what a program would otherwise make again at every start.

A scene made in code -- noise textures, extruded meshes, a sky panorama -- spends its start-up on arrays that are the same
every run.  :class:`DiskCache` keeps those arrays in the user's cache directory, each entry under a key made from everything
the arrays were made from, so a run that finds its key reads the arrays back from one file and a run that does not makes them
and stores them::

    from OpenGLContext import diskcache

    cache = diskcache.default('my-game')
    key = cache.key('rock', size, seed, diskcache.fingerprint(rocks))
    entry = cache.fetch(key, lambda: diskcache.Entry({'positions': positions_of(size, seed)}))
    positions = entry.arrays['positions']

:func:`fingerprint` is the part of a key that stands for code: a hash of the source of the modules that make the arrays, so
editing a generator makes every entry it made unreachable.  Entries are single files written whole or not at all
(:mod:`OpenGLContext.atomicfiles`), checked on read for their key and length, and a file that fails the check is removed
and made again.  A cache never fails the run that uses it: a directory that cannot be written or read is a miss.

Code that is not in files of its own, in a zip archive or a frozen application, is fingerprinted by the source its
loader gives, and by the version of its distribution where the loader has none.

The directory holds at most ``limit`` bytes: the first store of a run removes the entries least recently read until it fits.
:func:`disable` makes :func:`default` answer a cache that stores and finds nothing.
"""
from __future__ import annotations

import ast
import dataclasses
import hashlib
import functools
import importlib
import importlib.metadata
import importlib.util
import inspect
import json
import logging
import os
import pkgutil
import struct
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from types import ModuleType
from typing import Any, NamedTuple

import numpy as np

from OpenGLContext import atomicfiles

__all__ = ['DiskCache', 'Entry', 'cached_array', 'default', 'disable', 'enable', 'fingerprint', 'key_of']

log = logging.getLogger(__name__)

#: Changes when the file layout or the key encoding does, so an older entry is never read as a newer one.
FORMAT = 1
_MAGIC = b'OGLCGEN%d' % FORMAT
#: The boundary each array starts on in the file, in bytes.
_ALIGN = 64
_SUFFIX = '.oglcgen'
#: The most a cache directory holds, unless the cache is made with another.
DEFAULT_LIMIT = 8 << 30


class Entry(NamedTuple):
    """What an entry holds: named arrays, and ``meta``, a structure of ``dict``, ``list``, ``tuple``, ``str``, numbers, ``bool`` and ``None``."""

    arrays: Mapping[str, np.ndarray]
    meta: Any = None


# -- keys -----------------------------------------------------------------------------------------------------------

def key_of(*parts: Any) -> str:
    """A hex digest of ``parts``: numbers, strings, bytes, ``None``, tuples, lists, dicts, sets, dataclasses and NumPy arrays and scalars, nested.

    The same parts give the same key in any process.  A part of another type raises ``TypeError``, because a key that
    ignored one of its inputs would find an entry made from another value of it.
    """
    digest = hashlib.sha256(_MAGIC)
    for chunk in _encode(parts):
        digest.update(chunk)
    return digest.hexdigest()


def _encode(value: Any) -> Iterator[bytes]:
    if value is None:
        yield b'N'
    elif isinstance(value, bool | np.bool_):
        yield b'B1' if value else b'B0'
    elif isinstance(value, int | np.integer):
        yield b'I%d;' % int(value)
    elif isinstance(value, float | np.floating):
        yield b'F' + float(value).hex().encode() + b';'
    elif isinstance(value, str):
        data = value.encode()
        yield b'S%d;' % len(data) + data
    elif isinstance(value, bytes):
        yield b'Y%d;' % len(value) + value
    elif isinstance(value, np.ndarray):
        contiguous = np.asarray(value, order='C')
        if contiguous.dtype.hasobject:
            raise TypeError('an array of objects cannot be part of a cache key')
        yield b'A' + contiguous.dtype.str.encode() + repr(contiguous.shape).encode() + b';'
        yield contiguous.tobytes()
    elif isinstance(value, tuple | list):
        yield (b'T' if isinstance(value, tuple) else b'L') + b'%d;' % len(value)
        for item in value:
            yield from _encode(item)
    elif isinstance(value, dict):
        yield b'D%d;' % len(value)
        for name, item in sorted(((b''.join(_encode(name)), item) for name, item in value.items()), key=lambda pair: pair[0]):
            yield name
            yield from _encode(item)
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        qualified = (type(value).__module__ + '.' + type(value).__qualname__).encode()
        yield b'C%d;' % len(qualified) + qualified
        yield from _encode({field.name: getattr(value, field.name) for field in dataclasses.fields(value)})
    elif isinstance(value, set | frozenset):
        yield b'E%d;' % len(value)
        for chunk in sorted(b''.join(_encode(item)) for item in value):
            yield chunk
    else:
        raise TypeError('%s cannot be part of a cache key' % type(value).__name__)


# -- code fingerprints ----------------------------------------------------------------------------------------------

_FILE_DIGESTS: dict[tuple[str, int, int], str] = {}
_FILE_LOCK = threading.Lock()


def _file_digest(path: str) -> str:
    status = os.stat(path)
    found = (path, status.st_mtime_ns, status.st_size)
    with _FILE_LOCK:
        known = _FILE_DIGESTS.get(found)
    if known is None:
        with open(path, 'rb') as source:
            known = hashlib.sha256(source.read()).hexdigest()
        with _FILE_LOCK:
            _FILE_DIGESTS[found] = known
    return known


def _distribution_version(name: str) -> str | None:
    """The version of the distribution the module ``name`` came in, else its top package's ``__version__``; None where neither is known"""
    top = name.partition('.')[0]
    for distribution in importlib.metadata.packages_distributions().get(top, [top]):
        try:
            return importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            pass
    version = getattr(sys.modules.get(top), '__version__', None)
    return None if version is None else str(version)


def _loaded_digest(name: str, loader: Any) -> str:
    """What identifies the code of a module that has no file: its source from ``loader``, else its distribution's version"""
    try:
        source = loader.get_source(name)
    except (AttributeError, ImportError, OSError):
        source = None
    if source is not None:
        return hashlib.sha256(source.encode('utf-8')).hexdigest()
    version = _distribution_version(name)
    if version is None:
        raise ValueError('%s has no source and no version to fingerprint' % name)
    return 'version ' + version


def _module_digest(module: ModuleType) -> str:
    """What identifies the code of one module"""
    path = getattr(module, '__file__', None)
    if path is not None:
        try:
            return _file_digest(path)
        except OSError:
            pass
    return _loaded_digest(module.__name__, getattr(module, '__loader__', None))


def _source_digests(module: ModuleType) -> list[tuple[str, str]]:
    """``(name, digest)`` of the Python code a module or package is made of."""
    folders = list(getattr(module, '__path__', ()))
    if not folders:
        return [(module.__name__, _module_digest(module))]
    if not all(os.path.isdir(folder) for folder in folders):
        found = [(module.__name__, _module_digest(module))]
        for each in pkgutil.walk_packages(folders, module.__name__ + '.'):
            spec = importlib.util.find_spec(each.name)
            found.append((each.name, _loaded_digest(each.name, spec.loader if spec else None)))
        return sorted(found)
    found = []
    for folder in folders:
        for directory, names, files in os.walk(folder):
            names[:] = sorted(name for name in names if name != '__pycache__')
            for file in sorted(files):
                if file.endswith('.py'):
                    path = os.path.join(directory, file)
                    found.append((os.path.relpath(path, folder), _file_digest(path)))
    return found


def fingerprint(*sources: ModuleType | str) -> str:
    """A hex digest of the Python source of ``sources``, each a module, a package (every ``.py`` file under it) or a dotted name.

    Part of the key of anything made by the code in ``sources``, so that editing it leaves the old entries unread.
    ``ValueError`` where one of them has neither source nor a version to know it by.
    """
    digest = hashlib.sha256()
    for source in sources:
        module = importlib.import_module(source) if isinstance(source, str) else source
        digest.update(module.__name__.encode() + b'\0')
        for name, found in _source_digests(module):
            digest.update(name.encode() + b'\0' + found.encode() + b'\0')
    return digest.hexdigest()


# -- meta ------------------------------------------------------------------------------------------------------------

def _plain(value: Any) -> Any:
    """``value`` with NumPy scalars and arrays made Python numbers and lists, for storing as text; ``TypeError`` for another type."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return _plain(value.tolist())
    if isinstance(value, tuple):
        return tuple(_plain(item) for item in value)
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {_plain(name): _plain(item) for name, item in value.items()}
    raise TypeError('%s cannot be stored as meta' % type(value).__name__)


# -- the cache ---------------------------------------------------------------------------------------------------------

class DiskCache:
    """A directory of entries, one file each, named by key.

    ``directory`` of None makes a cache that finds and stores nothing, which is what :func:`default` answers after
    :func:`disable`.  ``limit`` is the most the directory holds in bytes.
    """

    def __init__(self, directory: str | None, limit: int = DEFAULT_LIMIT) -> None:
        self.directory = directory
        self.limit = limit
        self._trimmed = False
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        """Whether this cache keeps anything."""
        return self.directory is not None

    @staticmethod
    def key(*parts: Any) -> str:
        """The key of ``parts`` (see :func:`key_of`)."""
        return key_of(*parts)

    def path(self, key: str) -> str | None:
        """Where the entry ``key`` is, or None for a cache with no directory."""
        return None if self.directory is None else os.path.join(self.directory, key + _SUFFIX)

    def __contains__(self, key: str) -> bool:
        path = self.path(key)
        return path is not None and os.path.isfile(path)

    def load(self, key: str) -> Entry | None:
        """The entry stored under ``key``, or None where there is none or what is there fails its checks (which removes it)."""
        path = self.path(key)
        if path is None:
            return None
        try:
            entry = _read(path, key)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, SyntaxError, TypeError, struct.error) as error:
            log.warning('cache entry %s is unusable (%s); it is made again', path, error)
            self._remove(path)
            return None
        try:
            os.utime(path)  # the order entries are trimmed in
        except OSError:
            pass
        return entry

    def store(self, key: str, entry: Entry) -> bool:
        """Write ``entry`` under ``key``; False, with the run going on, where it cannot be written."""
        path = self.path(key)
        if path is None:
            return False
        try:
            os.makedirs(self.directory or '', exist_ok=True)
            with atomicfiles.staged_file(path) as target:
                _write(target, key, entry)
        except (OSError, TypeError, ValueError) as error:
            log.warning('cache entry %s was not written: %s', path, error)
            return False
        self._trim_once()
        return True

    def discard(self, key: str) -> None:
        """Remove the entry under ``key``, which its user found unusable; nothing happens where there is none."""
        path = self.path(key)
        if path is not None:
            self._remove(path)

    def fetch(self, key: str, make: Callable[[], Entry]) -> Entry:
        """The entry under ``key``; where there is none, what ``make()`` returns, stored under it."""
        found = self.load(key)
        if found is not None:
            return found
        made = make()
        self.store(key, made)
        return made

    def trim(self, limit: int | None = None) -> int:
        """Remove the entries read least recently until the directory holds at most ``limit`` bytes (this cache's by default); the bytes removed."""
        if self.directory is None:
            return 0
        wanted = self.limit if limit is None else limit
        entries = []
        try:
            for name in os.listdir(self.directory):
                if name.endswith(_SUFFIX):
                    status = os.stat(os.path.join(self.directory, name))
                    entries.append((status.st_mtime, status.st_size, os.path.join(self.directory, name)))
        except OSError:
            return 0
        total = sum(size for _, size, _ in entries)
        removed = 0
        for _, size, path in sorted(entries):
            if total <= wanted:
                break
            if self._remove(path):
                total -= size
                removed += size
        return removed

    def _trim_once(self) -> None:
        with self._lock:
            if self._trimmed:
                return
            self._trimmed = True
        self.trim()

    @staticmethod
    def _remove(path: str) -> bool:
        try:
            os.remove(path)
        except OSError:
            return False
        return True


def _write(target: Any, key: str, entry: Entry) -> None:
    """The magic, the arrays each starting on a 64-byte boundary, then a JSON header and the header's offset, which ends the file."""
    arrays = {name: np.asarray(array, order='C') for name, array in entry.arrays.items()}
    plain = _plain(entry.meta)
    meta = repr(plain)
    if ast.literal_eval(meta) != plain:
        raise ValueError('the meta does not survive being written as text')
    listing = []
    target.write(_MAGIC.ljust(_ALIGN, b'\0'))
    offset = _ALIGN
    for name, array in arrays.items():
        if array.dtype.hasobject:
            raise TypeError('%s is an array of objects' % name)
        listing.append({'name': name, 'dtype': array.dtype.str, 'shape': list(array.shape), 'offset': offset})
        target.write(memoryview(array).cast('B') if array.size else b'')
        offset += array.nbytes
        padding = -offset % _ALIGN
        target.write(b'\0' * padding)
        offset += padding
    target.write(json.dumps({'key': key, 'meta': meta, 'arrays': listing}).encode())
    target.write(struct.pack('<Q', offset))


def _read(path: str, key: str) -> Entry:
    """The entry in ``path``, ``ValueError`` where the file is not whole, not of this format or of another key."""
    with open(path, 'rb') as source:
        size = os.fstat(source.fileno()).st_size
        if size < _ALIGN + 8 or source.read(len(_MAGIC)) != _MAGIC:
            raise ValueError('not a cache entry of this format')
        source.seek(size - 8)
        (start,) = struct.unpack('<Q', source.read(8))
        if not _ALIGN <= start <= size - 8:
            raise ValueError('the header is not where the file says')
        source.seek(start)
        header = json.loads(source.read(size - 8 - start))
        if header['key'] != key:
            raise ValueError('the entry is of another key')
        arrays = {}
        for item in header['arrays']:
            shape = tuple(item['shape'])
            dtype = np.dtype(item['dtype'])
            if dtype.hasobject:
                raise ValueError('an array of objects')
            count = int(np.prod(shape, dtype=np.int64))
            if item['offset'] + count * dtype.itemsize > start:
                raise ValueError('%s runs past the header' % item['name'])
            source.seek(item['offset'])
            array = np.fromfile(source, dtype=dtype, count=count)
            if array.size != count:
                raise ValueError('%s is short' % item['name'])
            arrays[item['name']] = array.reshape(shape)
    return Entry(arrays, ast.literal_eval(header['meta']))


# -- the shared caches ---------------------------------------------------------------------------------------------------

_DEFAULTS: dict[str, DiskCache] = {}
_DISABLED = False
_DEFAULTS_LOCK = threading.Lock()


def default(namespace: str, limit: int = DEFAULT_LIMIT) -> DiskCache:
    """The cache of ``namespace`` in the user's cache directory (``OpenGLContext/generated/<namespace>`` under it), the same object each time.

    A cache that keeps nothing where :func:`disable` was called or the platform has no cache directory.
    """
    from OpenGLContext import userpaths

    with _DEFAULTS_LOCK:
        if _DISABLED:
            return DiskCache(None)
        found = _DEFAULTS.get(namespace)
        if found is None:
            try:
                directory: str | None = os.path.join(userpaths.cachedirectory(), 'OpenGLContext', 'generated', namespace)
            except OSError:
                directory = None
            found = _DEFAULTS[namespace] = DiskCache(directory, limit)
        return found


def cached_array(namespace: str, *depends: ModuleType | str,
                 worth: Callable[[Mapping[str, Any]], bool] | None = None) -> Callable[[Callable[..., np.ndarray]], Callable[..., np.ndarray]]:
    """A decorator that keeps the array a function returns, under the function's arguments, in the cache of ``namespace``.

    The key is the function's qualified name, its arguments by name with the defaults filled in, and a fingerprint of the source of
    the function's module and of ``depends``, which names the modules the function calls that are not its own.  ``worth`` is called
    with the arguments as a mapping and answers whether to keep this result: an array cheaper to make than to read is not worth a file.
    The arguments are what :func:`key_of` takes.  The array that comes back from a hit is a copy the caller may change.
    The function is called, and nothing kept, where the cache is disabled or the code cannot be fingerprinted.
    """
    def decorate(function: Callable[..., np.ndarray]) -> Callable[..., np.ndarray]:
        signature = inspect.signature(function)

        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> np.ndarray:
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            if worth is not None and not worth(bound.arguments):
                return function(*args, **kwargs)
            cache = default(namespace)
            if not cache.enabled:
                return function(*args, **kwargs)
            try:
                code = fingerprint(importlib.import_module(function.__module__), *depends)
            except ValueError as error:
                log.debug('%s is not cached: %s', function.__qualname__, error)
                return function(*args, **kwargs)
            key = cache.key('array', function.__qualname__, dict(bound.arguments), code)
            return cache.fetch(key, lambda: Entry({'array': function(*args, **kwargs)})).arrays['array']
        return wrapper
    return decorate


def disable() -> None:
    """Make :func:`default` answer caches that keep nothing, for a run that must make everything again."""
    global _DISABLED
    _DISABLED = True


def enable() -> None:
    """Undo :func:`disable`."""
    global _DISABLED
    _DISABLED = False
