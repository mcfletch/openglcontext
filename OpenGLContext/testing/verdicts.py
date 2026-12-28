"""What each regression check found of each view, as files a status page is built from

A regression command judges a view once, when it compares the render with its
baseline. It writes what it found with :func:`record`, one JSON file a view in the
``verdicts`` folder of its render directory, and
:mod:`OpenGLContext.testing.statuspage` reads them back with :func:`read`. A view
drawn again replaces its own file and no other, so processes that draw views side by
side write without a lock, and a run of a few views leaves the rest as they were.

Image paths are held relative to the render directory, which can be moved with the
files under it.
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any, Optional

from OpenGLContext import atomicfiles

__all__ = ['VERDICTS', 'FAILURES', 'Verdict', 'record', 'read', 'FOLDER']

#: The folder of a render directory the files are in.
FOLDER = 'verdicts'

#: The verdicts, worst first, and what each says.
VERDICTS: dict[str, str] = {
    'ERROR': 'the view failed to draw',
    'REGRESSED': 'the render differs from its baseline by more than is allowed',
    'UNBASELINED': 'the view was drawn and has no baseline to compare with',
    'WAIVED': 'the difference is known and recorded, and fails nothing',
    'SKIPPED': 'the view does not run on this API or this machine',
    'RAN': 'a script with no picture ran without a fault',
    'MATCH': 'the render matches its baseline',
}

#: The verdicts that fail a run.
FAILURES = frozenset({'ERROR', 'REGRESSED'})

#: The fields of a :class:`Verdict` that name an image.
_IMAGES = ('result', 'baseline', 'difference', 'upstream')


@dataclass(frozen=True)
class Verdict:
    """What a check found of one view on one graphics API"""

    slug: str
    """The view's name in file names: the same on every API."""
    name: str
    """The view's name for a reader."""
    verdict: str
    """One of :data:`VERDICTS`."""
    detail: str = ''
    """The words of the check's own verdict line: how much differs, or why it failed."""
    percent: Optional[float] = None
    """Percent of the pixels that differ from the baseline; None where nothing was compared."""
    result: Optional[str] = None
    baseline: Optional[str] = None
    difference: Optional[str] = None
    upstream: Optional[str] = None
    """The picture of another renderer, for the reader."""
    upstream_label: str = 'Upstream'
    device: str = ''
    """What drew it."""
    git: str = ''
    drawn_at: str = ''
    """ISO 8601, local time."""


def record(directory: str, found: Verdict) -> None:
    """Write `found` in the ``verdicts`` folder of the render directory `directory`"""
    if found.verdict not in VERDICTS:
        raise ValueError('%r is not one of %s' % (found.verdict, ', '.join(VERDICTS)))
    values = asdict(found)
    for name in _IMAGES:
        if values[name]:
            values[name] = _relative(values[name], directory)
    folder = os.path.join(directory, FOLDER)
    os.makedirs(folder, exist_ok=True)
    atomicfiles.write_text(os.path.join(folder, found.slug + '.json'), json.dumps(values, indent=1))


def _relative(path: str, directory: str) -> str:
    try:
        return os.path.relpath(os.path.abspath(path), os.path.abspath(directory)).replace(os.sep, '/')
    except ValueError:  # another drive on Windows has no relative form
        return os.path.abspath(path)


def read(directory: str) -> list[Verdict]:
    """The verdicts recorded in the render directory `directory`, by slug, with their image paths absolute; a file
    that is not a verdict is passed over"""
    folder = os.path.join(directory, FOLDER)
    names = {each.name for each in fields(Verdict)}
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(folder, name), encoding='utf-8') as stream:
                values = json.load(stream)
        except (OSError, ValueError):
            continue
        if not isinstance(values, Mapping) or values.get('verdict') not in VERDICTS or 'slug' not in values:
            continue
        kept: dict[str, Any] = {key: value for key, value in values.items() if key in names}
        for image in _IMAGES:
            if kept.get(image):
                kept[image] = os.path.normpath(os.path.join(os.path.abspath(directory), kept[image]))
        kept.setdefault('name', kept['slug'])
        found.append(Verdict(**kept))
    return found
