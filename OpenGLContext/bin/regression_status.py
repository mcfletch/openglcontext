#! /usr/bin/env python
"""Every regression check on every graphics API, on one page (``oglc-regression-status``)

The page holds the glTF scenes, the X3D node samples, Web3D's X3D examples and the
scripts and tutorials, each drawn on OpenGL, OpenGL ES, WebGPU and Vulkan, and ray traced
on Vulkan. A grid at the top counts the verdicts of each check on
each API. Below it every view is a row with its renders side by side; a click compares a
render with its baseline.

    oglc-regression-status --run                          # draw everything, then write the page
    oglc-regression-status --run --check samples --api vulkan --api webgpu
    oglc-regression-status                                # the page again from what is drawn

Each check is drawn by its own command, one after another: ``oglc-gltf-regression``,
``oglc-x3d-regression`` and ``tests/test_all_scripts.py``. The renders and verdicts stay
under ``tests/regression_status``, so a run of one check leaves the others on the page as
they were, with the time they were drawn and the revision that drew them. Exits 1 where any
view on the page regressed or failed to draw, or a check that was asked for left no verdict.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence
from typing import Optional

from OpenGLContext import renderoptions
from OpenGLContext.testing import renderregression, statuspage, verdicts

__all__ = ['command_for', 'draw', 'main', 'default_root']


def _checkout() -> str:
    return renderregression.source_root() or renderregression.PACKAGE_PARENT


def default_root() -> str:
    """Where the renders, the verdicts and the page are: ``tests/regression_status``"""
    return os.path.join(_checkout(), 'tests', 'regression_status')


def command_for(check: str, api: str, directory: str, only: Sequence[str] = (), jobs: Optional[int] = None) -> list[str]:
    """The command line that draws `check` on `api` into `directory`"""
    if check == 'scripts':
        found = [sys.executable, '-m', 'pytest', '-q', os.path.join('tests', 'test_all_scripts.py'),
                 '--script-results', directory, '-n', str(jobs or 8)]
        found += ['--script-rays'] if api == 'rays' else []
        return found + (['-k', ' or '.join(only)] if only else [])
    args = ['--out-dir', directory, '--report', os.path.join(directory, 'report.html'), '--first-run']
    args += ['--rays'] if api == 'rays' else ['--api', api]
    for part in only:
        args += ['--only', part]
    if jobs:
        args += ['--jobs', str(jobs)]
    if check == 'gltf':
        return renderregression.module_command('OpenGLContext.bin.gltf_regression', args)
    if check == 'samples':
        args.append('--samples')
    return renderregression.module_command('OpenGLContext.bin.x3d_regression', args)


def draw(root: str, check: str, api: str, only: Sequence[str] = (), jobs: Optional[int] = None) -> bool:
    """Draw `check` on `api`, its output in ``run.log`` beside the renders; whether it left a verdict"""
    directory = statuspage.run_directory(root, check, api)
    os.makedirs(directory, exist_ok=True)
    pinned = {'OPENGLCONTEXT_API': 'vulkan' if api == 'rays' else api} if check == 'scripts' else {}
    with open(os.path.join(directory, 'run.log'), 'w', encoding='utf-8') as log:  # noqa: OGC121 a log read while the run writes it
        subprocess.run(command_for(check, api, directory, only, jobs), cwd=_checkout(), stdout=log,
                       stderr=subprocess.STDOUT, check=False, env={**renderoptions.environment(), **pinned})
    return bool(verdicts.read(directory))


def summary(runs: Sequence[statuspage.Run]) -> list[str]:
    """A line for each check on each API: how many views have each verdict"""
    lines = []
    for run in runs:
        counts = run.counts
        words = ', '.join('%d %s' % (counts[verdict], verdict.lower())
                          for verdict in verdicts.VERDICTS if counts[verdict]) or 'not run'
        lines.append('  %-22s %-13s %s' % (statuspage.CHECKS[run.check], statuspage.APIS[run.api], words))
    return lines


def build_parser(prog: str = 'oglc-regression-status') -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--run', action='store_true', help='draw the checks before writing the page')
    parser.add_argument('--check', action='append', choices=tuple(statuspage.CHECKS),
                        help='with --run, a check to draw (repeatable; default every one)')
    parser.add_argument('--api', action='append', choices=tuple(statuspage.APIS),
                        help='with --run, an API to draw on (repeatable; default every one)')
    parser.add_argument('--only', action='append', default=[], metavar='PART',
                        help="with --run, draw only the views the check's own command chooses by PART (repeatable)")
    parser.add_argument('--jobs', type=int, metavar='N',
                        help="processes drawing at a time (default: each command's own, and 8 for the scripts)")
    parser.add_argument('--root', metavar='DIR',
                        help='the renders and verdicts, a folder for each check and API (default: tests/regression_status)')
    parser.add_argument('--page', metavar='HTML', help='where the page is written (default: index.html in the root)')
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    renderregression.print_any_name()
    args = build_parser().parse_args(argv)
    root = os.path.abspath(args.root or default_root())
    silent = []
    if args.run:
        for check, title in statuspage.CHECKS.items():
            for api in statuspage.APIS:
                if check in (args.check or statuspage.CHECKS) and api in (args.api or statuspage.APIS):
                    print('Drawing %s on %s' % (title, statuspage.APIS[api]), flush=True)
                    if not draw(root, check, api, args.only, args.jobs):
                        silent.append(os.path.join(statuspage.run_directory(root, check, api), 'run.log'))
    page = os.path.abspath(args.page or os.path.join(root, 'index.html'))
    revision = renderregression.provenance(dict)['git']
    runs = statuspage.write_page(root, page, '' if revision == 'unknown' else revision)
    print('\n'.join(summary(runs)))
    for log in silent:
        print('No verdict was left; the output is in %s' % log)
    print('\nPage: %s' % page)
    return 1 if silent or any(run.failed for run in runs) or not any(run.views for run in runs) else 0


if __name__ == '__main__':  # pragma: no cover - CLI entry point
    sys.exit(main())
