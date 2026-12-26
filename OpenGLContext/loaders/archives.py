"""Models in archives.

A model that is more than one file (an OBJ with its material library and
textures, a ``.gltf`` with its buffers, a world with its sidecars) travels as an
archive. A source may name one, as a path or an http(s) URL, with ``#member``
saying which file inside to open::

    scene = Loader.load('couch.zip')
    request = context.sceneLoader.load('world.tar.gz#gallery.glb')

``Loader.load``, :class:`~OpenGLContext.loaders.sceneloader.SceneLoader` and the
viewer all read them. The archive is unpacked whole, not one member at a time:
a model names its other files relative to itself, so they have to be beside it.
It is unpacked once, under the user's application-data directory in a folder
named for the archive's digest, and kept, so opening it again costs no
extraction. A change to the archive is a different folder.

Without ``#member`` an archive holding exactly one file a registered reader
opens opens that; one holding none, or several, raises :class:`UnknownMember`
listing what it holds. An archive is somebody else's file, so it goes through
the extraction content packs use: the unpacked size is limited, and a member
that is absolute or climbs out of the directory is refused with
:class:`~OpenGLContext.contentpacks.archive.UnsafeArchive`.

An archive inside an archive is not a scene.
"""
from __future__ import annotations

import hashlib
import os
from typing import Any, Optional

from OpenGLContext import atomicfiles, userpaths
from OpenGLContext.loaders import resolver
from OpenGLContext.loaders.readers import SceneReader
from OpenGLContext.loaders.resolver import is_url

__all__ = ['ARCHIVE_SUFFIXES', 'ArchiveReader', 'MAX_ARCHIVE_BYTES', 'UNPACKED',
           'UnknownMember', 'archive_cache_dir', 'is_archive', 'member_in',
           'open_archive', 'split_member']

#: What is taken to be an archive, and which extractor reads it.
ARCHIVE_SUFFIXES = {
    '.zip': 'zip',
    '.tar': 'tar', '.tar.gz': 'tar', '.tgz': 'tar',
    '.tar.bz2': 'tar', '.tbz2': 'tar', '.tar.xz': 'tar', '.txz': 'tar',
}

#: Ceiling on an archive fetched from a URL. A world is tens of megabytes; this
#: is the same order as a content pack and far below what would exhaust memory.
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024

#: The file an unpacked archive's directory holds once the extraction is whole.
UNPACKED = '.unpacked'


class UnknownMember(ValueError):
    """The archive does not say, or does not hold, which scene to open."""


def split_member(source: str) -> tuple[str, Optional[str]]:
    """``('world.tar.gz', 'gallery.glb')`` for ``'world.tar.gz#gallery.glb'``.

    Only the last ``#`` counts, and only where something follows it. A Windows
    path has no fragment to find, and a bare ``#`` is not naming a member.
    """
    head, marker, member = source.rpartition('#')
    if not marker or not member:
        return source, None
    return head, member


def is_archive(source: str) -> bool:
    """Whether ``source`` names an archive rather than a scene."""
    return _extractor(split_member(source)[0]) is not None


def _extractor(path: str) -> Optional[str]:
    lowered = path.lower().split('?')[0].split('#')[0].rstrip('/')
    for suffix, kind in ARCHIVE_SUFFIXES.items():
        if lowered.endswith(suffix):
            return kind
    return None


def archive_cache_dir() -> str:
    """Where archives are unpacked: per user, not in shared temp.

    No other account can pre-seed a model this user then opens. Each archive is
    kept under its own digest until somebody removes it; deleting the directory
    at any time costs only the next opening's extraction.
    """
    where = os.path.join(userpaths.appdatadirectory(), 'OpenGLContext', 'archives')
    os.makedirs(where, mode=0o700, exist_ok=True)
    return where


def open_archive(source: str, cache_dir: Optional[str] = None,
                 max_bytes: int = MAX_ARCHIVE_BYTES) -> str:
    """Unpack the archive ``source`` names and return the member to open.

    ``source`` is a path or a URL, optionally with ``#member`` naming what to
    open inside. Without one, an archive holding exactly one scene file opens
    that; anything else is a choice only the caller can make, and it is asked
    for by name through :class:`UnknownMember`.

    Raises ``UnsafeArchive`` for a member that is absolute or climbs out of the
    directory, and ``TooLarge`` for an archive that unpacks past ``max_bytes``.
    """
    path, member = split_member(source)
    kind = _extractor(path)
    if kind is None:
        raise UnknownMember('%s is not an archive this loader reads' % (path,))
    where = _unpack(path, kind, cache_dir, max_bytes)
    return member_in(where, member, path)


def _unpack(path: str, kind: str, into: Optional[str], max_bytes: int) -> str:
    """The directory ``path`` is unpacked into, unpacking it if it is not.

    Unpacked beside that directory and renamed into place when whole, under a
    lock so two readers opening one archive take turns, so an extraction that
    stopped part way is never opened as the model. A directory without the
    completion file is unpacked again.
    """
    from OpenGLContext.contentpacks import archive  # noqa: PLC0415 only an archive needs the extraction
    # An archive the caller named follows redirects to any public host, as a
    # content pack does: release hosts serve every asset through a CDN.
    local = (resolver.fetch_to_cache(resolver.checked_url(path), max_bytes=max_bytes,
                                     redirects=resolver.PUBLIC_HOSTS)
             if is_url(path) else path)
    root = into if into is not None else archive_cache_dir()
    # Named for what it holds rather than for where it came from, so the same
    # archive fetched twice is one directory and a changed archive is another.
    where = os.path.join(root, _digest(local))
    with atomicfiles.file_lock(where + '.lock'):
        if not os.path.exists(os.path.join(where, UNPACKED)):
            with atomicfiles.staged_directory(where) as staging:
                archive.extract(local, staging, kind, max_bytes=max_bytes)
                atomicfiles.write_text(os.path.join(staging, UNPACKED), '')
    return where


def _digest(path: str) -> str:
    found = hashlib.sha256()
    with resolver.open_contained(resolver.contained_source(path)) as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            found.update(block)
    return found.hexdigest()[:24]


def member_in(where: str, member: Optional[str], named: str) -> str:
    """The file to open under ``where``: the one asked for, or the only one."""
    if member is not None:
        # Through the resolver, so a member naming its way out of the unpacked
        # directory is refused here as it would be in a document.
        found: str = resolver.Resolver(base_dir=where).resolve(member)
        if not os.path.exists(found):
            raise UnknownMember(
                '%s holds no %r. It holds: %s' % (named, member, _listing(where)))
        return found
    scenes = _scenes(where)
    if len(scenes) == 1:
        return scenes[0]
    if not scenes:
        raise UnknownMember(
            '%s holds nothing this loader opens. It holds: %s' % (named, _listing(where)))
    raise UnknownMember(
        '%s holds more than one scene; name one with #, as in "%s#%s". It holds: %s'
        % (named, named, os.path.relpath(scenes[0], where).replace(os.sep, '/'), _listing(where)))


def _scenes(where: str) -> list[str]:
    """Every file under ``where`` a registered reader opens, by its name,
    shallowest first. An archive is not one."""
    from OpenGLContext.loaders import formats  # noqa: PLC0415 formats registers readers on import
    names = tuple(name for name in formats.scene_names() if name not in ARCHIVE_SUFFIXES)
    found: list[str] = []
    for root, _directories, files in os.walk(where):
        for leaf in files:
            if leaf.lower().endswith(names):
                found.append(os.path.join(root, leaf))
    return sorted(found, key=lambda path: (path.count(os.sep), path))


def _listing(where: str, most: int = 12) -> str:
    # Named as a member is asked for, with slashes, whatever separator the platform's paths use.
    names = sorted(os.path.relpath(os.path.join(root, leaf), where).replace(os.sep, '/')
                   for root, _directories, files in os.walk(where)
                   for leaf in files if leaf != UNPACKED or root != where)
    shown = ', '.join(names[:most])
    return shown + (', ...' if len(names) > most else '') if names else '(nothing)'


class ArchiveReader(SceneReader):
    """Reads the model inside an archive with the reader its name chooses

    Registered for the archive suffixes under
    :class:`OpenGLContext.plugins.Adapter`, so a source naming an archive loads
    through ``SceneLoader`` like any other. The archive is unpacked on the
    worker, the member's reader is chosen by the member's name, and what that
    reader produces is the result, mounted as that reader mounts it. Options
    given to the loader go to the member's reader.
    """

    name = 'archive'

    def __init__(self) -> None:
        self.inner: Optional[SceneReader] = None
        self._options: Any = None
        self._configured = False

    def configure(self, options: Any) -> None:
        """Keep ``options`` for the reader of the member, which is not chosen until the read"""
        self._options = options
        self._configured = True

    def read(self, source: str) -> Any:
        """Unpack ``source`` and read the member it names, or the only scene in it"""
        from OpenGLContext.loaders.formats import adapter_for  # noqa: PLC0415 formats registers readers on import
        member = open_archive(source)
        inner = adapter_for(member)
        if self._configured:
            inner.configure(self._options)
        self.inner = inner
        return inner.read(member)

    def nodes(self, native: Any) -> list[Any]:
        """The nodes the member's reader mounts ``native`` as"""
        if self.inner is not None:
            return self.inner.nodes(native)
        return super().nodes(native)

    def shutdown(self) -> None:
        """Release what the member's reader holds"""
        if self.inner is not None:
            self.inner.shutdown()
