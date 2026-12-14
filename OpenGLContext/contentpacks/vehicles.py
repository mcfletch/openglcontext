"""The cars of the vehicle packs installed on this machine.

A vehicle pack is a content pack holding glTF cars
(:mod:`OpenGLContext.loaders.gltf.vehicle`) and an index of them, ``vehicles.json``::

    {"vehicles": [{"name": "wagon79", "title": "Estate wagon, 1979", "file": "wagon79.glb", "preview": "wagon79.jpg"}]}

``title`` and ``preview`` are optional. Vehicle packs share one store, :data:`STORE`, so that any game finds the cars whoever
published them: a release command installs there with ``store=vehicle_store, register=True``
(:class:`~OpenGLContext.contentpacks.publish.Release`), and :func:`installed_vehicles` lists what the store's registries say
is there.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from OpenGLContext.loaders.documentvalues import parse_object, require_array, require_object
from OpenGLContext.loaders.resolver import ContainedPath, contain, read_contained

from .store import ContentStore

log = logging.getLogger(__name__)

__all__ = ['INDEX', 'STORE', 'InstalledVehicle', 'installed_vehicles', 'vehicle_store']

#: The application name of the store vehicle packs are installed in.
STORE = 'oglc-vehicles'
#: The index at the top of a vehicle pack.
INDEX = 'vehicles.json'
#: The most an index is read to, in bytes.
INDEX_BYTES = 1 << 20


@dataclass(frozen=True)
class InstalledVehicle:
    """A car on this machine: its name, what a chooser calls it, its model, its picture and the pack it came in."""

    name: str
    title: str
    model: ContainedPath
    preview: ContainedPath | None
    pack: str


def vehicle_store() -> ContentStore:
    """The store vehicle packs are installed in."""
    return ContentStore(STORE)


def _file(root: str, name: object) -> ContainedPath:
    if not isinstance(name, str) or not name:
        raise IOError('%r names no file' % (name,))
    path = contain(root, name)
    if not os.path.isfile(path):
        raise IOError('%s is not in the pack' % name)
    return path


def installed_vehicles(store: ContentStore | None = None) -> list[InstalledVehicle]:
    """Every car of every vehicle pack installed in ``store``, by name; the first pack to name a car has it.

    An index or an entry that cannot be read is logged and left out.
    """
    store = store or vehicle_store()
    found: dict[str, InstalledVehicle] = {}
    for pack in store.load_registries():
        root = store.root_for(pack)
        if root is None or not os.path.isfile(os.path.join(root, INDEX)):
            continue
        try:
            document = parse_object(read_contained(contain(root, INDEX), max_bytes=INDEX_BYTES), INDEX)
            entries = require_array(document.get('vehicles'), INDEX)
        except (IOError, ValueError) as error:
            log.warning('%s: %s cannot be read: %s', pack.key, INDEX, error)
            continue
        for entry in entries:
            try:
                given = require_object(entry, INDEX)
                name = given.get('name')
                if not isinstance(name, str) or not name:
                    raise IOError('an entry has no name')
                title, preview = given.get('title'), given.get('preview')
                car = InstalledVehicle(name=name, title=title if isinstance(title, str) and title else name,
                                       model=_file(root, given.get('file')),
                                       preview=None if preview is None else _file(root, preview), pack=pack.key)
            except (IOError, ValueError) as error:
                log.warning('%s: a car of %s is left out: %r: %s', pack.key, INDEX, entry, error)
                continue
            found.setdefault(name, car)
    return [found[name] for name in sorted(found)]
