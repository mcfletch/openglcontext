"""The list of the engine's modules, each with the first sentence of its docstring.

``python build-docs.py`` writes it to ``docs/modules.rst``, and so does::

    python -m docbuild.modulelist

The page is not in version control. The modules are read as source, so nothing
is imported and no graphics API is needed.
"""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / 'OpenGLContext'
PAGE = ROOT / 'docs' / 'modules.rst'

#: A full stop that ends a sentence, which the ones in "e.g." and "i.e." do not.
SENTENCE_END = re.compile(r'(?<!e\.g)(?<!i\.e)\.(?=\s|$)')

#: A Sphinx role or a backquoted span, in either of the two forms docstrings use.
CODE = re.compile(r'(?::[\w:]+:)?(``.+?``|`[^`]+`)')


class Module(NamedTuple):
    """A module's dotted name, summary sentence and whether it is a package."""

    name: str
    summary: str
    is_package: bool


def summary(source: str) -> str:
    """The first sentence of the module docstring in ``source``, or ``''``."""
    text = ast.get_docstring(ast.parse(source)) or ''
    paragraph = ' '.join(text.strip().split('\n\n')[0].split())
    end = SENTENCE_END.search(paragraph)
    return paragraph[: end.end()] if end else paragraph


def modules(package: Path = PACKAGE) -> list[Module]:
    """Every module under ``package``, ordered by dotted name."""
    found = []
    for path in package.rglob('*.py'):
        parts = path.relative_to(package.parent).with_suffix('').parts
        is_package = parts[-1] == '__init__'
        if is_package:
            parts = parts[:-1]
        text = path.read_text(encoding='utf-8')
        found.append(Module('.'.join(parts), summary(text), is_package))
    return sorted(found)


def markup(text: str) -> str:
    """``text`` of a docstring as inline reStructuredText that resolves nothing.

    Roles and backquoted names become literals, and the characters that open
    other markup are escaped outside them.
    """
    pieces = CODE.split(text)
    for index, piece in enumerate(pieces):
        if index % 2:
            code = piece.strip('`')
            if code.startswith('~'):
                code = code.rsplit('.', 1)[-1]
            pieces[index] = '``%s``' % code
        else:
            piece = re.sub(r'([*`|\\])', r'\\\1', piece)
            pieces[index] = re.sub(r'_(?!\w)', r'\\_', piece)
    return ''.join(pieces)


def render(package: Path = PACKAGE) -> str:
    """The page: a section for each package, a line for each of its modules."""
    every = modules(package)
    lines = [
        'Module list',
        '===========',
        '',
        'Each module of the engine, with the first sentence of its docstring.',
        '',
    ]
    for section in (module for module in every if module.is_package):
        lines += [section.name, '-' * len(section.name), '']
        if section.summary:
            lines += [markup(section.summary), '']
        own = [
            module
            for module in every
            if not module.is_package and module.name.rpartition('.')[0] == section.name
        ]
        for module in own:
            line = '* :py:mod:`%s`' % module.name
            if module.summary:
                line += ' - ' + markup(module.summary)
            lines.append(line)
        if own:
            lines.append('')
    return '\n'.join(lines)


def write(target: Path = PAGE, package: Path = PACKAGE) -> None:
    """Write the page to ``target``."""
    partial = target.with_name(target.name + '.partial')
    partial.write_text(render(package), encoding='utf-8')
    os.replace(partial, target)


if __name__ == '__main__':
    write()
