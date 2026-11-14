"""A node's reference: its fields and events, and its place in X3D's documentation.

The API page of a node class carries the node's interface and a link to the
node's entry in the X3D specification (:func:`section`, :func:`class_sections`).
The interface is every field and event the node has, with the ones a base node
type declares listed under that type (:func:`members`).  The page of X3D nodes
the engine implements is written from the engine's own vocabulary, each name
linked to its class (:func:`implemented`, :func:`implemented_rst`).

The specification entries are in ``x3dspec.json``, read from the specification's
component pages by::

    python -m docbuild.x3dreference --refresh

A node X3D 4.0 specifies links to ISO/IEC 19775-1 V4.0; one that only the 4.1
draft specifies links to the draft; one of neither that X_ITE documents links to
X_ITE's page.  The engine's own nodes link to none of them.
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import json
import logging
import os
import re
import sys
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any

from OpenGLContext import atomicfiles

__all__ = [
    'Member',
    'class_sections',
    'implemented',
    'implemented_rst',
    'members',
    'section',
    'specification',
    'xite_page',
]

log = logging.getLogger('x3dreference')

HERE = os.path.dirname(os.path.abspath(__file__))

#: The nodes' entries in the documentation each source writes, as read from it.
DATA = os.path.join(HERE, 'x3dspec.json')

#: Where each source's pages are, and what a page calls it.
SOURCES = {
    '4.0': ('X3D 4.0', 'https://www.web3d.org/documents/specifications/19775-1/V4.0/Part01/'),
    '4.1': ('the X3D 4.1 draft', 'https://www.web3d.org/specifications/X3Dv4Draft/ISO-IEC19775-1v4.1-CD/Part01/'),
    'x_ite': ('X_ITE', 'https://create3000.github.io/x_ite/'),
}

#: Components that are not X3D's, listed after the ones that are.
OWN_COMPONENTS = ('OpenGLContext', 'X_ITE')

#: The group of the members a node declares itself.
OWN = ''

#: Default values longer than this are written as their first values and an ellipsis.
LONGEST_DEFAULT = 40


@dataclasses.dataclass(frozen=True)
class Member:
    """One field or event of a node."""

    name: str
    #: The field type, ``SFVec3f``.
    type: str
    #: ``initializeOnly``, ``inputOnly``, ``outputOnly`` or ``inputOutput``.
    access: str
    #: The initial value as a document writes it; empty for an event.
    default: str
    #: The unit, range and choices of a field, as one line.
    notes: str
    #: The name of the class that declares the member.
    declared_by: str
    #: The dotted name of that class.
    declared_in: str


# --------------------------------------------------------------------------- #
# The interface of a node
# --------------------------------------------------------------------------- #
def _number(value: Any) -> str:
    return '%.6g' % (value,)


def _flat(value: Any) -> list[str]:
    if isinstance(value, bool):
        return ['true' if value else 'false']
    if isinstance(value, str):
        return ['"%s"' % (value,)]
    if isinstance(value, int | float):
        return [_number(value)]
    try:
        items = list(value)
    except TypeError:
        return [str(value)]
    return [text for item in items for text in _flat(item)]


def _default(field: Any) -> str:
    """The initial value of ``field`` as an X3D document writes it."""
    kind = str(field.typeName())
    if kind == 'SFNode' or kind.endswith('Node') and kind.startswith('SF'):
        return 'NULL'
    if kind == 'MFNode':
        return '[]'
    texts = _flat(field.getDefault())
    if kind.startswith('MF'):
        shown = texts if len(' '.join(texts)) <= LONGEST_DEFAULT else [*texts[:4], '...']
        return '[%s]' % (' '.join(shown),) if shown else '[]'
    return ' '.join(texts)


def _notes(field: Any) -> str:
    parts = []
    if field.unitCategory:
        parts.append(str(field.unitCategory))
    low, high = field.minimum, field.maximum
    if low is not None and high is not None:
        parts.append('%s to %s' % (_number(low), _number(high)))
    elif low is not None:
        parts.append('%s %s' % ('>' if field.minimumExclusive else '>=', _number(low)))
    elif high is not None:
        parts.append('%s %s' % ('<' if field.maximumExclusive else '<=', _number(high)))
    if field.choices:
        parts.append('one of %s' % (', '.join(str(choice) for choice in field.choices),))
    return '; '.join(parts)


def members(cls: type) -> list[Member]:
    """Every field and event of the node class ``cls``, those it declares first.

    A name is listed once, by the class nearest ``cls`` that declares it.  What
    every Python node has and a document cannot name (``DEF``, ``externalURL``,
    ``rootSceneGraph``) is not listed.
    """
    from vrml import field as fieldmodule  # noqa: PLC0415 imports the scenegraph
    from vrml import node  # noqa: PLC0415 imports the scenegraph

    found: dict[str, Member] = {}
    for base in cls.__mro__:
        if base is node.Node:
            break
        for name, value in vars(base).items():
            if name in found:
                continue
            if isinstance(value, fieldmodule.Event):
                default, notes = '', ''
            elif isinstance(value, fieldmodule.Field):
                default, notes = _default(value), _notes(value)
            else:
                continue
            found[name] = Member(
                name,
                str(value.typeName()),
                str(value.accessType),
                default,
                notes,
                base.__name__,
                '%s.%s' % (base.__module__, base.__qualname__),
            )
    return list(found.values())


# --------------------------------------------------------------------------- #
# Where the documentation is
# --------------------------------------------------------------------------- #
@functools.cache
def _data() -> dict[str, dict[str, str]]:
    with open(DATA, encoding='utf-8') as stream:
        loaded: dict[str, dict[str, str]] = json.load(stream)
    return loaded


def _link(source: str, node: str) -> str | None:
    path = _data().get(source, {}).get(node)
    return None if path is None else SOURCES[source][1] + path


def specification(node: str) -> str | None:
    """The URL of ``node``'s entry in the X3D specification, or None where it has none.

    X3D 4.0's where that has the node, otherwise the 4.1 draft's.
    """
    return _link('4.0', node) or _link('4.1', node)


def xite_page(node: str) -> str | None:
    """The URL of ``node``'s page in X_ITE's documentation, or None where it has none."""
    return _link('x_ite', node)


def _reference(node: str) -> list[str]:
    for source in ('4.0', '4.1', 'x_ite'):
        url = _link(source, node)
        if url:
            label = SOURCES[source][0]
            return ['.. rubric:: Documentation', '', '`%s in %s <%s>`__' % (node, label, url)]
    return []


# --------------------------------------------------------------------------- #
# A class's page
# --------------------------------------------------------------------------- #
def _table(rows: Iterable[Member]) -> list[str]:
    out = [
        '.. list-table::',
        '   :widths: auto',
        '   :header-rows: 1',
        '',
        '   * - Name',
        '     - Type',
        '     - Access',
        '     - Default',
        '     - Notes',
    ]
    for row in rows:
        out += [
            '   * - ``%s``' % (row.name,),
            '     - %s' % (row.type,),
            '     - %s' % (row.access,),
            ('     - ``%s``' % (row.default,)) if row.default else '     -',
            ('     - %s' % (row.notes,)) if row.notes else '     -',
        ]
    return out


def section(cls: type) -> list[str]:
    """The reST blocks for the class of a node: its documentation link and its fields and events.

    Empty for a class that is not a node of the engine.
    """
    from docbuild import nodeusage  # noqa: PLC0415 only when the pages are written

    name = nodeusage.node_name(cls)
    if name is None:
        return []
    blocks = ['\n'.join(_reference(name))] if _reference(name) else []
    # The engine's class and X3D's declaration of one node are the node: a field
    # on either is the node's own.
    groups: dict[str, list[Member]] = {}
    for member in members(cls):
        groups.setdefault(OWN if member.declared_by == name else member.declared_in, []).append(member)
    if not groups:
        return blocks
    lines = ['.. rubric:: Fields and events']
    for declared_in, rows in groups.items():
        heading = (
            'Declared by this node:'
            if declared_in == OWN
            else 'Inherited from :py:class:`%s <%s>`:' % (rows[0].declared_by, declared_in)
        )
        lines += ['', heading, ''] + _table(sorted(rows, key=lambda row: row.name.lower()))
    return [*blocks, '\n'.join(lines)]


def class_sections() -> Callable[[type], list[str]]:
    """The callable PyOpenGL's ``directdocs`` takes as ``class_sections``."""
    return section


# --------------------------------------------------------------------------- #
# The page of implemented nodes
# --------------------------------------------------------------------------- #
def implemented() -> list[tuple[str, list[tuple[str, str]]]]:
    """The nodes the engine implements, by component: ``(component, [(node, class), ...])``.

    ``class`` is the dotted name of the engine's class for the node.  The
    components are in alphabetical order, the engine's own and X_ITE's last.
    """
    from OpenGLContext.loaders.x3d import prototypes  # noqa: PLC0415 imports the engine
    from vrml.x3d import components, xite  # noqa: PLC0415 imports the scenegraph

    grouped: dict[str, list[tuple[str, str]]] = {}
    for name, cls in prototypes().items():
        if name == 'X3DScene':
            continue
        component = (xite.declaration(name) or components.declaration(name)).COMPONENT[0]
        grouped.setdefault(component, []).append((name, '%s.%s' % (cls.__module__, cls.__qualname__)))
    order = sorted((c for c in grouped if c not in OWN_COMPONENTS), key=str.lower)
    order += [c for c in OWN_COMPONENTS if c in grouped]
    return [(component, sorted(grouped[component])) for component in order]


def implemented_rst() -> list[str]:
    """The nodes the engine implements as a bullet per component, each name linked to its class."""
    return [
        '- %s - %s' % (component, ', '.join(':py:class:`%s <%s>`' % (name, target) for name, target in names))
        for component, names in implemented()
    ]


# --------------------------------------------------------------------------- #
# Reading the documentation
# --------------------------------------------------------------------------- #
def _fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={'User-Agent': 'docbuild'})  # noqa: S310 the URLs are SOURCES'
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 the URLs are SOURCES'
        return str(response.read().decode('utf-8', 'replace'))


def _specification_entries(base: str, vocabulary: set[str]) -> dict[str, str]:
    """The node entries of a specification: its node index, then the anchors of its component pages."""
    found = {
        name: path
        for path, name in re.findall(r"href='(components/[^']*#[A-Za-z0-9]+)'>([A-Za-z0-9]+)</a>", _fetch(base + 'nodeIndex.html'))
    }
    architecture = _fetch(base + 'Architecture.html')
    for page in sorted(set(re.findall(r"components/[A-Za-z0-9]+\.html", architecture))):
        for anchor in set(re.findall(r"<a name='([A-Z][A-Za-z0-9]+)'>", _fetch(base + page))):
            if anchor in vocabulary and anchor not in found:
                found[anchor] = '%s#%s' % (page, anchor)
    return found


def refresh(path: str = DATA) -> dict[str, dict[str, str]]:
    """Read the entries of the documentation from the web and write them to ``path``."""
    from docbuild import nodeusage  # noqa: PLC0415 only when the data is read

    vocabulary = set(nodeusage.node_names())
    data: dict[str, dict[str, str]] = {}
    data['4.0'] = {
        name: entry for name, entry in _specification_entries(SOURCES['4.0'][1], vocabulary).items() if name in vocabulary
    }
    data['4.1'] = {
        name: entry
        for name, entry in _specification_entries(SOURCES['4.1'][1], vocabulary).items()
        if name in vocabulary and name not in data['4.0']
    }
    overview = _fetch(SOURCES['x_ite'][1] + 'components/overview/')
    pages = {
        node.lower(): 'components/%s/%s/' % (component, node)
        for component, node in re.findall(r'href="/x_ite/components/([a-z0-9_-]+)/([a-z0-9_-]+)/?"', overview)
    }
    data['x_ite'] = {
        name: pages[name.lower()]
        for name in sorted(vocabulary)
        if name.lower() in pages and name not in data['4.0'] and name not in data['4.1']
    }
    ordered = {source: dict(sorted(entries.items())) for source, entries in data.items()}
    atomicfiles.write_text(path, json.dumps(ordered, indent=1) + '\n')
    _data.cache_clear()
    return ordered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--refresh', action='store_true', help="read the specification's pages again and write %s" % (DATA,))
    options = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    if not options.refresh:
        parser.print_help()
        return 2
    for source, entries in refresh().items():
        print('%s: %d nodes' % (source, len(entries)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
