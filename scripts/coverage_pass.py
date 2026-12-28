#! /usr/bin/env python
"""Statement coverage of the engine over a pytest run and every Python process the run starts.

::

    python scripts/coverage_pass.py --label canary -- tests/unit -m "not serial" --tier canary
    python scripts/coverage_pass.py --label unit -- tests/unit -m "not serial" -n 10 --dist loadgroup
    python scripts/coverage_pass.py --report coverage-reports/20261228-150000-canary     # print it again
    python scripts/coverage_pass.py --combine REPORT REPORT --label all                  # several runs as one

What follows ``--`` goes to pytest.  Each run has a directory of its own, ``coverage-reports/<date>-<time>-<label>/``:

``summary.txt``
    the total, the share of each package, and the modules no line of which ran beyond the import
``coverage.json``, ``coverage.xml``, ``html/``
    coverage.py's own reports, for a tool, a service and a reader
``coverage.dat``, ``coverage.rc``
    the combined data and the configuration it was collected with
``pytest.log``
    what the run printed

coverage.py's start-up hook (the ``.pth`` file its installation adds) begins the measurement in every Python process that
inherits ``COVERAGE_PROCESS_START``: the ``pytest-xdist`` workers, the demo scripts, the child of a crash test.  A process that is
killed, or that an embedded interpreter without that installation runs, is not in the figures.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / 'coverage-reports'
PACKAGE = 'OpenGLContext'

#: ``omit`` leaves out what no user runs: the second test root, and modules generated to hold data.
CONFIGURATION = """\
[run]
parallel = true
data_file = {data}
source_pkgs = {package}
omit =
    */{package}/tests/*
    */{package}/resources/*
sigterm = true
core = {core}
context = ${{COVERAGE_TEST-}}
disable_warnings =
    no-data-collected
    module-not-imported
    module-not-measured

[report]
exclude_also =
    if TYPE_CHECKING:
    raise NotImplementedError
    @overload
"""


def new_directory(label: str, now: datetime.datetime, reports: Path = REPORTS) -> Path:
    """The directory of a run that starts ``now``, made."""
    found = reports / ('%s-%s' % (now.strftime('%Y%m%d-%H%M%S'), label))
    found.mkdir(parents=True)
    return found


def configure(directory: Path, package: str = PACKAGE, by_test: bool = False) -> dict[str, str]:
    """Write ``coverage.rc`` in ``directory``; the environment that makes each Python process measure itself with it.

    ``by_test`` records which test ran each line, which only the slower of coverage.py's two cores does."""
    rc = directory / 'coverage.rc'
    text = CONFIGURATION.format(data=directory / 'coverage.dat', package=package, core='ctrace' if by_test else 'sysmon')
    rc.write_text(text, encoding='utf-8')  # noqa: OGC121 read once it is written
    return {'COVERAGE_PROCESS_START': str(rc), 'COVERAGE_RCFILE': str(rc)}


def measure(directory: Path, command: Sequence[str], package: str = PACKAGE, by_test: bool = False) -> int:
    """Run ``command`` measured, with its output in ``pytest.log`` as well as here; its exit status."""
    environment = {**os.environ, **configure(directory, package, by_test)}
    with open(directory / 'pytest.log', 'wb') as log:  # noqa: OGC121 a log is read as it grows
        with subprocess.Popen(list(command), env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
            assert child.stdout is not None
            for line in child.stdout:
                log.write(line)
                sys.stdout.buffer.write(line)
                sys.stdout.buffer.flush()
    return child.returncode


def _coverage(directory: Path, *arguments: str) -> None:
    environment = {name: value for name, value in os.environ.items() if name != 'COVERAGE_PROCESS_START'}
    subprocess.run([sys.executable, '-m', 'coverage', *arguments, '--rcfile=%s' % (directory / 'coverage.rc',)],
                   env=environment, check=True, stdout=subprocess.DEVNULL)


def write_reports(directory: Path, data: Iterable[Path] = ()) -> str:
    """Combine the data of the processes, or the files ``data``, write each report, and return the summary."""
    given = [str(path) for path in data]
    _coverage(directory, 'combine', *(['--keep', *given] if given else []))
    _coverage(directory, 'json', '-o', str(directory / 'coverage.json'))
    _coverage(directory, 'xml', '-o', str(directory / 'coverage.xml'))
    _coverage(directory, 'html', '-d', str(directory / 'html'))
    text = summary(json.loads((directory / 'coverage.json').read_text(encoding='utf-8')))
    (directory / 'summary.txt').write_text(text, encoding='utf-8')  # noqa: OGC121 made again by --combine
    return text


def _package_of(path: str) -> str:
    """``OpenGLContext/passes/device/x.py`` is in ``OpenGLContext/passes``; a top-level module in ``OpenGLContext``."""
    parts = Path(path).as_posix().split('/')
    if PACKAGE in parts:
        parts = parts[parts.index(PACKAGE):]
    return '/'.join(parts[:2]) if len(parts) > 2 else parts[0]


def functions_never_run(measured: Mapping[str, Any]) -> tuple[int, int]:
    """``(those with no line run, all)`` of the functions of one file of the JSON report."""
    functions = [each for name, each in measured.get('functions', {}).items() if name and each['summary']['num_statements']]
    return sum(1 for each in functions if not each['summary']['covered_lines']), len(functions)


def summary(report: Mapping[str, Any]) -> str:
    """The total, each package, the modules where no function ran, and the modules with the most lines not run."""
    files: Mapping[str, Any] = report['files']
    packages: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    idle, missing = [], []
    for path, measured in files.items():
        counts = measured['summary']
        if not counts['num_statements']:
            continue
        held = packages[_package_of(path)]
        held[0] += counts['covered_lines']
        held[1] += counts['num_statements']
        never, functions = functions_never_run(measured)
        if functions and never == functions:
            idle.append((counts['missing_lines'], path))
        missing.append((counts['missing_lines'], counts['percent_covered'], path))
    totals = report['totals']
    lines = ['total %.1f%% of %d statements in %d files' % (totals['percent_covered'], totals['num_statements'], len(files)), '',
             'share    statements  not run  package']
    for name, (covered, statements) in sorted(packages.items(), key=lambda each: each[1][0] / each[1][1]):
        lines.append('%5.1f%%  %11d  %7d  %s' % (100.0 * covered / statements, statements, statements - covered, name))
    lines += ['', 'modules no function of which ran: %d' % len(idle)]
    lines += ['%7d  %s' % each for each in sorted(idle, reverse=True)]
    lines += ['', 'the 40 modules with the most statements not run']
    lines += ['%7d  %5.1f%%  %s' % each for each in sorted(missing, reverse=True)[:40]]
    return '\n'.join(lines) + '\n'


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--label', default='run', help='the end of the name of the directory (default: %(default)s)')
    parser.add_argument('--reports', type=Path, default=REPORTS, help='where the directories are (default: %(default)s)')
    parser.add_argument('--report', type=Path, metavar='DIRECTORY', help='print the summary of a run that is finished')
    parser.add_argument('--combine', type=Path, nargs='+', metavar='DIRECTORY', help='report the data of several runs as one')
    parser.add_argument('--by-test', action='store_true', help='record which test ran each line (slower)')
    parser.add_argument('pytest', nargs='*', help='the arguments of pytest, after --')
    options = parser.parse_args(argv)
    if options.report:
        print((options.report / 'summary.txt').read_text(encoding='utf-8'))
        return 0
    directory = new_directory(options.label, datetime.datetime.now(), options.reports)
    status = 0
    if options.combine:
        configure(directory)
        text = write_reports(directory, [each / 'coverage.dat' for each in options.combine])
    else:
        plugin = []
        if options.by_test:
            plugin = ['-p', 'coverage_by_test']
            os.environ['PYTHONPATH'] = os.pathsep.join(filter(None, [str(ROOT / 'scripts'), os.environ.get('PYTHONPATH')]))
        status = measure(directory, [sys.executable, '-m', 'pytest', *plugin, *options.pytest], by_test=options.by_test)
        text = write_reports(directory)
    print(text)
    print(directory)
    return status


if __name__ == '__main__':
    with contextlib.suppress(KeyboardInterrupt):
        sys.exit(main())
