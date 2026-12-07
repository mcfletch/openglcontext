"""The roster of people the showcase scene is populated from: recipes, the generator, the content directory and the manifest.

Twelve figures are made by ``opengl_people`` (MakeHuman bodies shaped by sliders and dressed in garments of its CC0 packs, rigged to a
VRM skeleton, written as skinned glTF with Quaternius clips) and kept as ``.glb`` files in a content directory, not in the repository.
``opengl_people`` is imported only here and only when a figure is generated; a program that finds the files already generated does not need
it.  ``python -m OpenGLContext.bin.showcase.assets.figures`` generates the roster and writes ``manifest.json`` beside it, with each file's
SHA-256, size, the recipe it was made from and the licences of the data it holds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from typing import Any, Optional

__all__ = ['FIGURES', 'Figure', 'LICENCES', 'figure_directory', 'figure_path', 'generate', 'main', 'manifest', 'present']


@dataclass(frozen=True)
class Figure:
    """One member of the roster: a name and the ``opengl_people`` sliders and garments that make it, and what to say about its age and build."""

    name: str
    values: dict[str, Any] = field(default_factory=dict)
    #: A word or two for the scene's author choosing who stands where.
    note: str = ''

    def settings(self) -> str:
        """The ``--set`` text of the generator's command line."""
        return ','.join('%s=%s' % item for item in self.values.items())


#: Twelve figures of different builds, ages, ancestries and dress.  ``gender`` 0 is female and 1 male, ``age`` 0 to 1 spans child to elder.
FIGURES: tuple[Figure, ...] = (
    Figure('man.jacket', dict(gender=1, age=0.5, weight=0.5, height=0.55, caucasian=0.7, african=0.1, asian=0.2, outfit='male_casualsuit03', hair='short02',
                              shoes='shoes02'), 'a man in a jacket'),
    Figure('woman.casual', dict(gender=0, age=0.42, weight=0.45, height=0.45, caucasian=0.2, african=0.6, asian=0.2, outfit='female_casualsuit02',
                                hair='long01', shoes='shoes03'), 'a woman in casual clothes, long hair'),
    Figure('man.worker', dict(gender=1, age=0.55, weight=0.65, height=0.6, muscle=0.6, caucasian=0.3, african=0.5, asian=0.2, outfit='male_worksuit01',
                              hair='short01', shoes='shoes05'), 'a man in work clothes'),
    Figure('woman.elegant', dict(gender=0, age=0.5, weight=0.4, height=0.55, caucasian=0.5, african=0.1, asian=0.4, outfit='female_elegantsuit01',
                                 hair='bob01', shoes='shoes01'), 'a woman in a suit, bobbed hair'),
    Figure('teen.hoodie', dict(gender=1, age=0.27, weight=0.4, height=0.45, caucasian=0.2, african=0.2, asian=0.6, outfit='male_casualsuit05',
                               hat='donitz_monk_robe_hood', shoes='shoes04'), 'a teenager in a hood'),
    Figure('man.elder', dict(gender=1, age=0.9, weight=0.55, height=0.4, caucasian=0.8, african=0.1, asian=0.1, outfit='male_casualsuit01',
                             hair='short04', hat='fedora01', shoes='shoes02'), 'an older man in a hat'),
    Figure('woman.sport', dict(gender=0, age=0.35, weight=0.35, height=0.5, muscle=0.6, caucasian=0.3, african=0.3, asian=0.4, outfit='female_sportsuit01',
                               hair='ponytail01', shoes='shoes04'), 'a woman in sports clothes, ponytail'),
    Figure('man.big', dict(gender=1, age=0.45, weight=0.85, height=0.65, caucasian=0.1, african=0.8, asian=0.1, outfit='male_casualsuit06', hair='afro01',
                           over='punkduck_winter_coat', shoes='shoes06'), 'a large man in a long coat'),
    Figure('woman.coat', dict(gender=0, age=0.6, weight=0.5, height=0.5, caucasian=0.7, african=0.1, asian=0.2, outfit='female_casualsuit01',
                              over='punkduck_winter_coat', hair='bob02', shoes='toigo_ankle_boots_female'), 'a woman in a winter coat'),
    Figure('man.suit', dict(gender=1, age=0.5, weight=0.45, height=0.62, caucasian=0.4, african=0.2, asian=0.4, outfit='male_elegantsuit01', hair='short01',
                            hat='fedora_cocked', shoes='shoes01'), 'a man in a suit and hat'),
    Figure('woman.dress', dict(gender=0, age=0.4, weight=0.5, height=0.5, caucasian=0.3, african=0.2, asian=0.5, outfit='toigo_keyhole_neck_dress',
                               hair='braid01', hat='aethelraed_unraed_cloche_hat', shoes='shoes03'), 'a woman in a dress and cloche hat'),
    Figure('man.beanie', dict(gender=1, age=0.38, weight=0.5, height=0.52, caucasian=0.5, african=0.3, asian=0.2, outfit='male_casualsuit02',
                              hat='elvs_slouchy_beanie1', hair='short03', shoes='shoes05'), 'a man in a beanie'),
)

#: The licences of what the generator draws on, for the manifest.
LICENCES = {
    'makehuman': 'CC0 1.0: MakeHuman base mesh, targets, skins and the system assets (clothes, hair)',
    'garments': 'CC0 1.0, or CC-BY 4.0 with the credit in each exported file for the packs that say so',
    'clips': 'Quaternius Universal Animation Library, CC0 1.0',
}


def figure_directory(create: bool = False) -> str:
    """The content directory the roster is kept in: ``showcase/figures`` under the engine's directory in the user's application data directory."""
    from OpenGLContext import userpaths  # noqa: PLC0415 only the figure store asks
    path = os.path.join(userpaths.appdatadirectory(), 'OpenGLContext', 'showcase', 'figures')
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def figure_path(name: str, directory: Optional[str] = None) -> str:
    """Where the ``.glb`` of the figure ``name`` is (or will be), in ``directory`` or the content directory."""
    return os.path.join(directory or figure_directory(), 'figure.%s.glb' % name)


def present(directory: Optional[str] = None) -> list[Figure]:
    """The members of the roster whose files exist in ``directory`` or the content directory."""
    return [figure for figure in FIGURES if os.path.exists(figure_path(figure.name, directory))]


def _digest(path: str) -> str:
    sha = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            sha.update(block)
    return sha.hexdigest()


def manifest(directory: Optional[str] = None) -> dict[str, Any]:
    """The manifest of the files present: for each its recipe, size and SHA-256, and the licences of the data."""
    directory = directory or figure_directory()
    entries = []
    for figure in present(directory):
        path = figure_path(figure.name, directory)
        entries.append(dict(name=figure.name, file=os.path.basename(path), bytes=os.path.getsize(path), sha256=_digest(path), recipe=figure.values, note=figure.note))
    return dict(generator='opengl_people', licences=LICENCES, figures=entries)


def generate(directory: Optional[str] = None, names: Optional[Sequence[str]] = None, force: bool = False) -> list[str]:
    """Generate the figures of the roster (or ``names``) with ``opengl_people`` into ``directory``; the paths made.

    A file already there is kept unless ``force``.  Raises ``ImportError`` where ``opengl_people`` is not installed and its data
    (``opengl-people-fetch``) is not fetched.
    """
    from opengl_people.generate import generate as make  # noqa: PLC0415 opengl_people is the generator's alone, loaded when asked
    directory = directory or figure_directory(True)
    os.makedirs(directory, exist_ok=True)
    made = []
    for figure in FIGURES:
        if names is not None and figure.name not in names:
            continue
        path = figure_path(figure.name, directory)
        if os.path.exists(path) and not force:
            continue
        make(Path(path), dict(figure.values))
        made.append(path)
    from OpenGLContext import atomicfiles  # noqa: PLC0415 only a write needs it
    atomicfiles.write_bytes(os.path.join(directory, 'manifest.json'), json.dumps(manifest(directory), indent=2).encode('utf-8'))
    return made


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog='showcase-figures', description='Generate the showcase scene\'s people with opengl_people.')
    parser.add_argument('--directory', help='where to write the figures (default: the content directory)')
    parser.add_argument('--force', action='store_true', help='make a figure again where its file exists')
    parser.add_argument('--list', action='store_true', help='list the roster and which files are present')
    parser.add_argument('names', nargs='*', help='only these figures')
    options = parser.parse_args(argv)
    if options.list:
        have = {f.name for f in present(options.directory)}
        for figure in FIGURES:
            print('%-16s %-7s %s' % (figure.name, 'present' if figure.name in have else 'missing', figure.note))
        return 0
    made = generate(options.directory, options.names or None, options.force)
    for path in made:
        print('wrote', path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
