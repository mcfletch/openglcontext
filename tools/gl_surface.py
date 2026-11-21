"""How much of OpenGLContext still names a graphics API outside a backend.

Counts, for each package under ``OpenGLContext/``, the modules that import from
``OpenGL`` (or ``wgpu``) and the calls they make to ``gl*`` functions. The
backends (``OpenGLContext/backends/``) and the files listed with
``--allow`` are not counted: they are where an API belongs. The extraction in
``plans/RENDERING-BACKENDS.md`` ("Backends as packages") is finished when the
total is zero.

    python tools/gl_surface.py                  # a table by package
    python tools/gl_surface.py --files scenegraph   # the files of one package, largest first
    python tools/gl_surface.py --functions 30   # the commonest gl functions
    python tools/gl_surface.py --json           # the same as JSON
"""
from __future__ import annotations

import argparse
import ast
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / 'OpenGLContext'
BACKENDS = ('backends',)
API_MODULES = ('OpenGL', 'wgpu')
GL_NAME = re.compile(r'gl[A-Z]')


def imports_an_api(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split('.')[0] in API_MODULES:
                return True
        elif isinstance(node, ast.Import):
            if any(alias.name.split('.')[0] in API_MODULES for alias in node.names):
                return True
    return False


def gl_calls(tree: ast.AST) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            name = (function.id if isinstance(function, ast.Name)
                    else function.attr if isinstance(function, ast.Attribute) else '')
            if GL_NAME.match(name):
                found.append(name)
    return found


def survey(root: Path = ROOT) -> dict[str, dict]:
    """``{path: {'package': ..., 'imports': bool, 'calls': [names]}}`` for each module that names an API."""
    result = {}
    for path in sorted(root.rglob('*.py')):
        relative = path.relative_to(root)
        parts = relative.parts
        if parts[0] in BACKENDS:
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            continue
        imports, calls = imports_an_api(tree), gl_calls(tree)
        if imports or calls:
            result[str(relative)] = {
                'package': parts[0] if len(parts) > 1 else '(top level)',
                'imports': imports, 'calls': calls,
            }
    return result


def by_package(modules: dict[str, dict]) -> dict[str, tuple[int, int]]:
    table: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for entry in modules.values():
        row = table[entry['package']]
        row[0] += 1
        row[1] += len(entry['calls'])
    return {package: (row[0], row[1]) for package, row in table.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--files', metavar='PACKAGE', help='list the files of one package')
    parser.add_argument('--functions', type=int, metavar='N', help='the N commonest gl functions')
    parser.add_argument('--json', action='store_true')
    arguments = parser.parse_args(argv)
    modules = survey()
    table = by_package(modules)
    if arguments.json:
        json.dump({'packages': table, 'total_files': sum(r[0] for r in table.values()),
                   'total_calls': sum(r[1] for r in table.values())}, sys.stdout, indent=1)
        print()
        return 0
    if arguments.files:
        rows = sorted(((len(e['calls']), name) for name, e in modules.items()
                       if e['package'] == arguments.files), reverse=True)
        for count, name in rows:
            print('%5d  %s' % (count, name))
        return 0
    if arguments.functions:
        names = collections.Counter(c for e in modules.values() for c in e['calls'])
        for name, count in names.most_common(arguments.functions):
            print('%5d  %s' % (count, name))
        return 0
    print('%-16s %6s %7s' % ('package', 'files', 'calls'))
    for package, (files, calls) in sorted(table.items(), key=lambda item: -item[1][1]):
        print('%-16s %6d %7d' % (package, files, calls))
    print('%-16s %6d %7d' % ('total', sum(r[0] for r in table.values()), sum(r[1] for r in table.values())))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
