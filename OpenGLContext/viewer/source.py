"""Where a model comes from, and getting it.

A viewer opens a filesystem path, an http(s) URL, or a member of an archive
named with a fragment::

    oglc-view model.glb
    oglc-view https://example.com/model.glb
    oglc-view world.tar.gz#gallery.glb
    oglc-view https://example.com/world.tar.gz#gallery.glb

The difference matters further than the fetch: a multi-file ``.gltf`` names its
``.bin`` and its images by URI *relative to the document*, so whatever fetches
it has to keep hold of where it came from. Archives are unpacked by
:mod:`OpenGLContext.loaders.archives`, which the loaders use too.

A content pack is named by its key (``oglc-view --pack``): :func:`open_pack`
finds it in a registry, fetches it into the store if it is not there, and
answers the scene it holds.
"""
import os
from collections.abc import Sequence
from typing import TYPE_CHECKING, Optional

from OpenGLContext.contentpacks import ContentPack, ContentStore
from OpenGLContext.contentpacks import catalog, fetch
from OpenGLContext.loaders import gltf, resolver
from OpenGLContext.loaders.archives import (
    ARCHIVE_SUFFIXES, UnknownMember, is_archive, member_in, open_archive, split_member,
)
from OpenGLContext.loaders.resolver import is_url
from OpenGLContext.viewer.commentary import say

if TYPE_CHECKING:
    from OpenGLContext.loaders.gltf.scene import GLTFScene

__all__ = ['ARCHIVE_SUFFIXES', 'ENGINE_REGISTRY',
           'UnknownMember', 'declare_content_roots', 'is_archive', 'is_url',
           'installed_member', 'load_gltf_source',
           'open_archive', 'open_pack', 'pack_named', 'pack_root', 'resolve_source',
           'split_member']

#: The content packs the engine itself publishes: the demo worlds.
ENGINE_REGISTRY = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), 'packs.json')

#: The application name the engine's own packs are stored under.
ENGINE_STORE = 'openglcontext'


def pack_named(key: str, registry: str = ENGINE_REGISTRY) -> ContentPack:
    """The pack ``key`` in ``registry``; :class:`UnknownMember` if none."""
    packs = catalog.merge(catalog.load(registry))
    found = catalog.pack_for_key(key, packs)
    if found is None:
        raise UnknownMember('there is no content pack %r; there are: %s'
                            % (key, ', '.join(pack.key for pack in packs)))
    return found


def open_pack(key: str, registry: str = ENGINE_REGISTRY,
              store: Optional[ContentStore] = None) -> str:
    """The scene a content pack holds, fetching the pack if it is not here.

    ``key`` names a pack in ``registry`` -- the engine's own demo worlds by
    default -- and the pack is found in, or fetched into, ``store`` (the
    engine's own store by default) through
    :func:`~OpenGLContext.contentpacks.fetch.fetch_pack`: its digest checked,
    its unpacking bounded, and a second run finding it without a download.
    Naming the key is the consent; what is fetched, how large it is and whose
    it is are printed before the download.

    The pack's marker is the scene, unless ``key`` names a member after ``#``
    (``openglcontext/gltf-research-scenes#.../cornell_box_extended.glb``): a
    pack holding many scenes opens the one named, resolved under the pack's
    directory and refused if it climbs out of it.
    """
    key, member = split_member(key)
    pack = pack_named(key, registry)
    root = pack_root(pack, store)
    return member_in(root, member if member is not None else pack.marker, key)


def installed_member(key: str, registry: str = ENGINE_REGISTRY,
                     store: Optional[ContentStore] = None) -> Optional[str]:
    """The file ``key`` names, as :func:`open_pack` takes it, where its pack is
    installed and holds it; None where either is not so.

    Nothing is fetched: this is for something worth showing only when it is
    already here, such as a reference picture published in a pack. A member
    naming its way out of the pack's directory is refused as it is by
    :func:`open_pack`.
    """
    key, member = split_member(key)
    pack = pack_named(key, registry)
    where = store if store is not None else ContentStore(ENGINE_STORE)
    root = where.root_for(pack)
    if root is None:
        return None
    try:
        return member_in(root, member if member is not None else pack.marker, key)
    except UnknownMember:
        return None


def pack_root(pack: ContentPack, store: Optional[ContentStore] = None) -> str:
    """The directory ``pack`` is unpacked in, in ``store`` (the engine's own by default),
    fetching it first where it is not there; see :func:`open_pack`"""
    where = store if store is not None else ContentStore(ENGINE_STORE)
    root = where.root_for(pack)
    if root is None:
        say('Fetching %s (%s) -- %s\n' % (pack.title, pack.human_size(),
                                          pack.copyright))
        root = fetch.fetch_pack(pack, where)
    return root


def declare_content_roots(roots: Sequence[str]) -> None:
    """Declare each of ``roots`` a content root, before a source is read.

    A world under one may reference any file under it rather than only those
    under its own directory (:func:`resolver.add_content_root`). Raises
    ``ValueError`` for a root that is not a directory.
    """
    for root in roots:
        resolver.add_content_root(root)


def resolve_source(source: Optional[str],
                   cache_dir: Optional[str] = None) -> Optional[str]:
    """``source`` if it names something openable, else None.

    A local path must exist, so a typo is answered before a window opens rather
    than as an empty scene.  A URL is returned unchanged for
    :func:`load_gltf_source` to fetch, since whether it resolves is not knowable
    without asking.  An archive is unpacked and the member inside it returned,
    because everything downstream wants a file it can open.

    Answering rather than exiting, because what to do about a source that is not
    there depends on who asked: a viewer starting up has nothing else to do and
    exits, while one already showing a scene keeps showing it and says so. A
    local archive that is not there is None as well.

    An archive that *is* there but does not say which scene to open -- it holds
    several, or none, or not the member named -- raises :class:`UnknownMember`,
    whose message lists what the archive holds, since that listing is what the
    person needs to name one.
    """
    if source is None:
        return None
    if is_archive(source):
        if not is_url(source) and not os.path.exists(split_member(source)[0]):
            return None
        return open_archive(source, cache_dir=cache_dir)
    if is_url(source):
        return source
    return source if os.path.exists(source) else None


def load_gltf_source(source: str) -> "GLTFScene":
    """Load a :class:`GLTFScene` from a path or an http(s) URL.

    A URL goes through the security-hardened resolver -- same-origin,
    size-capped, disk-cached -- keeping the document URL to resolve a multi-file
    ``.gltf``'s external ``.bin`` and image references against.  Fetching the
    document by itself cannot: the base URL is gone by then and those relative
    references have nowhere to resolve from.  A self-contained ``.glb`` loads
    either way.

    A **Khronos sample** URL falls back through the other variants it may have
    been published as.  Not every sample ships a ``.glb`` -- Sponza, SciFiHelmet
    and Suzanne publish only ``glTF/`` -- so naming the binary one, which is the
    one to prefer, answered 404 for those and they could not be opened at all.
    """
    if is_url(source):
        return gltf.load_sample_url(source)
    return gltf.load_gltf(source)
