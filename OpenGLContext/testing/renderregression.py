"""What a render regression command needs: provenance, comparison and the report

``oglc-gltf-regression`` and ``oglc-x3d-regression`` each render a roster of
scenes, one process per view, into a directory of ``<slug>.png`` renders with
a ``<slug>.json`` record beside each, and compare them with a baseline
directory of the same layout. This module holds the parts they share:

- :func:`provenance`, the git revision, time and GPU stamped into each record;
- :func:`compare` and :func:`is_regression`, the per-pixel comparison and the
  rule a render fails by;
- :func:`render_failure`, why a drawing process failed, and
  :func:`write_failure`, the record of a render that failed;
- :func:`promote`, the renders a run drew made baselines, after review;
- :func:`build_report`, the HTML report of whatever renders the directory
  holds, with the baseline, the render, the difference and, where the format
  publishes one, an upstream reference side by side, and a verdict line per row;
  and :func:`exit_status`, the summary of those verdicts and what a run's
  command exits with. Each row judged is also recorded beside the renders
  (:mod:`OpenGLContext.testing.verdicts`), for the page of every check on every
  graphics API that ``oglc-regression-status`` builds.

A drawn view has no verdict until it is compared: drawing succeeds when the
viewer wrote its image, and the comparison with the baseline follows when the
report is built.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any, NamedTuple, Optional

from OpenGLContext import atomicfiles, renderoptions
from OpenGLContext.testing import verdicts

__all__ = [
    'BACKENDS', 'API_BASELINES', 'BORROWED_BASELINES', 'DEVICE_APIS', 'RAYS_BASELINES', 'RAY_OPTIONS', 'RAY_FRAMES', 'DEFAULT_TOLERANCE', 'DIFF_THRESHOLD', 'source_root', 'gl_renderer',
    'provenance', 'capture_environment', 'parse_size', 'add_arguments',
    'module_command', 'run_drawing', 'compare', 'is_regression', 'Allowance', 'ReportCounts', 'render_failure', 'api_failure', 'write_failure',
    'promote', 'build_report',
    'exit_status',
]

#: Percent of pixels a render may have differing from its baseline by more than
#: DIFF_THRESHOLD in a channel (the project's documented visual-regression default).
DEFAULT_TOLERANCE = 2.0
DIFF_THRESHOLD = 8

#: The directory holding the OpenGLContext package.
PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def print_any_name(*streams: Any) -> None:
    """Have ``streams`` (standard output and error where none are given) write a character their encoding lacks as
    its escape, so a view's name prints on any console.
    """
    for stream in streams or (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure is not None:
            reconfigure(errors='backslashreplace')


def source_root() -> Optional[str]:
    """The openglcontext source checkout (a directory with OpenGLContext/ and tests/)

    Searched from the current directory upward, then from this package's
    location. Installed into a virtualenv, the package's own location is
    ``site-packages``, and output derived from it would land inside the venv,
    so the working tree is preferred.
    """
    def markers(candidate: str) -> bool:
        return (os.path.isdir(os.path.join(candidate, 'tests')) and
                os.path.isfile(os.path.join(candidate, 'OpenGLContext', '__init__.py')))

    for start in (os.getcwd(), PACKAGE_PARENT):
        folder = start
        while True:
            for candidate in (folder, os.path.join(folder, 'openglcontext')):
                if markers(candidate):
                    return candidate
            parent = os.path.dirname(folder)
            if parent == folder:
                break
            folder = parent
    return None


#: Run in a subprocess, because it opens a window and the command is about to
#: open its own.
_PROVENANCE_PROGRAM = """\
from OpenGLContext.testing.glcontext import hidden_window
from OpenGL.GL import glGetString, GL_RENDERER, GL_VERSION

with hidden_window('provenance', size=(8, 8), profile='core'):
    print((glGetString(GL_RENDERER) or b'').decode())
    print((glGetString(GL_VERSION) or b'').decode())
"""


#: The window systems a run can draw on: a hidden GLFW window, or none at all.
BACKENDS = ('glfw', 'offscreen', 'egl', 'wgl')


#: The graphics APIs compared with baselines other than desktop GL's, and the folder beside those that holds them.
#: Vulkan and WebGPU draw through one device pass, so WebGPU is compared with Vulkan's.
API_BASELINES: dict[str, str] = {'vulkan': 'vulkan', 'webgpu': 'vulkan'}

#: The APIs whose renders are never blessed, and the API whose baselines each is compared with.
BORROWED_BASELINES: dict[str, str] = {'gles': 'gl', 'webgpu': 'vulkan'}

#: The APIs drawn through a device, each with a window system of its own name that needs no window.
DEVICE_APIS = ('vulkan', 'webgpu')

#: The folder beside desktop GL's holding the baselines of the ray-traced view (``--rays``).
RAYS_BASELINES = 'vulkan_rays'

#: What the ray-traced view is drawn with on Vulkan: the raster pass, with shadows, reflections and bounce
#: light traced and glowing surfaces made into lights (docs/vulkan.rst).  It is a still, so the bounce light is traced at every
#: pixel, with no distance past which the irradiance cache stands in (its cells show on a flat wall), and with the most rays a
#: pixel takes, one ray's grain being more than the frames average away.
RAY_OPTIONS: dict[str, str] = {
    'OPENGLCONTEXT_SHADOW_METHOD': 'rays', 'OPENGLCONTEXT_REFLECTIONS': 'rays',
    'OPENGLCONTEXT_GI': 'rays', 'OPENGLCONTEXT_EMISSIVE_LIGHTS': '1',
    'OPENGLCONTEXT_RAY_GI_FAR': '0', 'OPENGLCONTEXT_RAY_GI_RAYS': '16',
}
#: The frames the ray-traced view is drawn before it is captured, at least.  Its rays are chosen by frame number and its bounce
#: light takes 400 frames to settle after the ray scene is built, so the count is above both together: every run then reads the
#: same frame, however many the build took.
RAY_FRAMES = 600


def gl_renderer(backend: str = 'glfw') -> dict[str, str]:
    """The GPU's GL_RENDERER and GL_VERSION, asked in a throwaway context on
    `backend`, the window system the renders are drawn on

    The context is the core profile the renders are made in, since a driver
    that names the profile in GL_VERSION would otherwise stamp every baseline
    with one the renders were never made in.
    """
    try:
        out = subprocess.run(
            [sys.executable, '-c', _PROVENANCE_PROGRAM],
            capture_output=True, text=True, timeout=30,
            env=renderoptions.clean_environment(None, OPENGLCONTEXT_HIDDEN='1', OPENGLCONTEXT_BACKEND=backend),
        ).stdout.splitlines()
        return {'gl_renderer': (out[0].strip() if out else '') or 'unknown',
                'gl_version': out[1].strip() if len(out) > 1 else ''}
    except Exception:
        return {'gl_renderer': 'unknown', 'gl_version': ''}


#: Run in a subprocess, for the same reason, and on the adapter the renders are drawn on: the
#: device's own choice, since a drawing process is given no ``OPENGLCONTEXT_VULKAN_ADAPTER``.
_VULKAN_PROVENANCE_PROGRAM = """\
from OpenGLContext.backends.vulkan.device import VulkanDevice

device = VulkanDevice.create(ray_tracing=False)
try:
    print(device.description)
finally:
    device.close()
"""


def vulkan_device() -> dict[str, str]:
    """The name and Vulkan version of the device a Vulkan render is drawn on, asked in a throwaway process"""
    try:
        out = subprocess.run(
            [sys.executable, '-c', _VULKAN_PROVENANCE_PROGRAM],
            capture_output=True, text=True, timeout=60, env=renderoptions.clean_environment(),
        ).stdout.splitlines()
        return {'vulkan_device': (out[0].strip() if out else '') or 'unknown'}
    except Exception:
        return {'vulkan_device': 'unknown'}


#: What a drawing process runs: the module named, as ``__main__``, with the engine imported from `argv[1]`.
_RUN_MODULE = (
    'import runpy, sys; sys.path.insert(0, sys.argv[1]); module = sys.argv[2]; '
    'sys.argv[:] = [module] + sys.argv[3:]; runpy.run_module(module, run_name="__main__", alter_sys=True)')


def module_command(module: str, args: Sequence[str]) -> list[str]:
    """The command line that runs `module` with `args` as ``python -m`` would, importing the
    engine from where this process imported it

    ``python -m`` puts the working directory first on the path, so a command run from one
    checkout while importing another would draw with the code of the checkout it stood in.
    """
    return [sys.executable, '-c', _RUN_MODULE, PACKAGE_PARENT, module, *args]


def run_drawing(command: Sequence[str], timeout: float, env: Mapping[str, str],
                cwd: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run a drawing process and return what it wrote, as text

    The child writes UTF-8 and is read as UTF-8, so a model's name or a driver's
    message is read under any console encoding; a byte that is not UTF-8, as a
    driver may write, is replaced.  ``subprocess.TimeoutExpired`` after
    ``timeout`` seconds.
    """
    return subprocess.run(command, timeout=timeout, capture_output=True, encoding='utf-8', errors='replace',
                          cwd=cwd, env={**env, 'PYTHONIOENCODING': 'utf-8'}, check=False)


def _code_root() -> str:
    """The directory of the checkout this package was imported from; the working tree's
    where the package is installed and has no git directory beside it"""
    if os.path.exists(os.path.join(PACKAGE_PARENT, '.git')):
        return PACKAGE_PARENT
    return source_root() or PACKAGE_PARENT


def provenance(renderer: Callable[[], dict[str, str]] = gl_renderer) -> dict[str, str]:
    """The git revision of the code that draws (``-dirty`` where the tree has changes), the
    time and the GPU's identity, stamped into each render's record"""
    root = _code_root()
    git = 'unknown'
    try:
        rev = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=root,
                             capture_output=True, text=True)
        dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=root,
                               capture_output=True, text=True)
        if rev.returncode == 0 and rev.stdout.strip():
            git = rev.stdout.strip() + ('-dirty' if dirty.stdout.strip() else '')
    except Exception:
        pass
    found = {'git': git,
             'rendered_at': datetime.datetime.now().isoformat(timespec='seconds')}
    found.update(renderer())
    return found


def capture_environment(backend: str = 'glfw', **settings: str) -> dict[str, str]:
    """A drawing process's environment: a clean one, hidden, desktop GL in the core
    profile on `backend`, with three shadow cascades, the prefiltered
    environment probe, refracting transmission and no frame counter, and
    `settings` over that

    The probe and the transmission are pinned because their ``auto`` is the
    analytic sky and blended glass on a CPU rasteriser (llvmpipe, lavapipe)
    and the full paths on a GPU, so the same view would otherwise be a
    different picture on each.
    """
    pinned = dict(
        # The baselines these renders are compared with are desktop GL's.
        OPENGLCONTEXT_API='gl', OPENGLCONTEXT_HIDDEN='1', OPENGLCONTEXT_NO_VSYNC='1',
        OPENGLCONTEXT_PROFILE='core', OPENGLCONTEXT_BACKEND=backend,
        OPENGLCONTEXT_SHADOW_CASCADES='3', OPENGLCONTEXT_DISABLE_FPS_DISPLAY='1',
        OPENGLCONTEXT_IBL='full', OPENGLCONTEXT_TRANSMISSION='full')
    pinned.update(settings)
    return renderoptions.clean_environment(None, **pinned)


def parse_size(text: str) -> tuple[int, int]:
    """``WxH`` as (width, height)"""
    width, _, height = text.lower().partition('x')
    return (int(width), int(height))


def add_arguments(parser: argparse.ArgumentParser, *, names: str, baselines: str,
                  renders: str, size: tuple[int, int], frames: int,
                  frames_help: str) -> None:
    """The options both regression commands take

    names -- what `--only` and `--bless` match, said for the help: "whose
        name contains PART", say
    baselines, renders -- the default baseline and render directories, for the help
    """
    parser.add_argument('--only', action='append', metavar='PART',
                        help='draw only the ones %s (repeatable)' % names)
    parser.add_argument('--bless', nargs='*', metavar='PART', default=None,
                        help='make the renders already drawn, as the report shows them, the '
                             'baselines: every one, or those %s; nothing is drawn' % names)
    parser.add_argument('--first-run', action='store_true',
                        help='the baselines do not exist yet: draw the views for review, and exit 0 where none had a '
                             'baseline to compare with (a run over an empty baseline directory otherwise fails)')
    parser.add_argument('--baseline-root', metavar='DIR',
                        help='the baselines (default: %s)' % baselines)
    parser.add_argument('--out-dir', metavar='DIR',
                        help='the renders, records and differences (default: %s)' % renders)
    parser.add_argument('--report', metavar='HTML', help='where the report is written')
    parser.add_argument('--report-only', action='store_true',
                        help='rebuild the report from the renders already drawn')
    parser.add_argument('--size', type=parse_size, default=size, metavar='WxH',
                        help='render size (default %dx%d)' % size)
    parser.add_argument('--frames', type=int, default=frames,
                        help='%s (default %d)' % (frames_help, frames))
    parser.add_argument('--backend', choices=BACKENDS, default='glfw',
                        help="the window system drawn on: a hidden GLFW window (default), "
                             "or none (offscreen, egl, wgl)")
    parser.add_argument('--tolerance', type=float, default=DEFAULT_TOLERANCE, metavar='PCT',
                        help='percent of pixels that may differ (default %.1f)'
                             % DEFAULT_TOLERANCE)
    parser.add_argument('--diff-threshold', type=int, default=DIFF_THRESHOLD, metavar='N',
                        help='per-channel difference a pixel must exceed to count '
                             '(default %d)' % DIFF_THRESHOLD)


def compare(baseline_path: str, new_path: str, diff_out: str,
            threshold: int) -> tuple[Any, dict[str, Any]]:
    """Compare two PNGs: the ComparisonResult and its statistics, writing the
    difference image to `diff_out`"""
    import numpy as np  # noqa: PLC0415 only when comparing
    from PIL import Image  # noqa: PLC0415 only when comparing
    from OpenGLContext.testing.framebuffer_comparison import ComparisonResult  # noqa: PLC0415 only when comparing

    base = np.asarray(Image.open(baseline_path).convert('RGB'))
    new = np.asarray(Image.open(new_path).convert('RGB'))
    result = ComparisonResult(base, new, threshold)
    if result.diff_image is not None:
        Image.fromarray(result.diff_image, 'RGB').save(diff_out)
    stats = {
        'shapes_match': 'Yes' if result.shapes_match else 'No',
        'max_diff': result.max_diff,
        'mean_diff': result.mean_diff,
        'percent_different': result.percent_different,
        'pixels_different': result.pixels_different,
        'total_pixels': result.total_pixels,
    }
    return result, stats


def is_regression(result: Any, tolerance: float) -> bool:
    """Whether a comparison fails: a change of shape, or more than `tolerance`
    percent of pixels differing beyond the per-channel threshold"""
    if not result.shapes_match:
        return True
    return bool(result.percent_different > tolerance)


class Allowance(NamedTuple):
    """What one row of a report is held to, where that is not the run's own tolerance"""

    tolerance: float
    """Percent of pixels the row may have differing; the run's tolerance is the least it is held to."""
    waiver: Optional[str] = None
    """Why the row's difference is known and does not fail the run; None for a row that is gated."""


class ReportCounts(NamedTuple):
    """What a report found, by row"""

    regressions: int
    """Renders that differ from their baselines past the tolerance."""
    errors: int
    """Renders that failed: no image, or a drawing process that did not exit cleanly."""
    matched: int = 0
    """Renders within the tolerance of their baselines."""
    waived: int = 0
    """Renders of rows with a waiver, compared and reported, never failing."""
    unbaselined: int = 0
    """Renders with no baseline blessed for them yet."""


def render_failure(returncode: int, stderr: Optional[str], written: bool) -> Optional[str]:
    """Why a drawing process failed; None where it wrote its image and exited with status 0

    The signal that killed it, or its exit status, with the last line it
    wrote to stderr; that line alone where it exited cleanly and wrote nothing.
    """
    last = (stderr or '').strip().splitlines()[-1:]
    if returncode < 0:
        try:
            how = 'killed by %s' % signal.Signals(-returncode).name
        except ValueError:
            how = 'killed by signal %d' % -returncode
        return ': '.join([how] + last)
    if returncode:
        return ': '.join(['exit status %d' % returncode] + last)
    if not written:
        return last[0] if last else 'no render'
    return None


def api_failure(asked: str, drawn: Optional[str]) -> Optional[str]:
    """Why a render does not count for the graphics API `asked`: its drawing process reported
    drawing on another, `drawn`. None where they agree, or where the process reported none"""
    if not drawn or drawn == asked:
        return None
    return 'drawn on %s, not on %s' % (drawn, asked)


def write_failure(out_dir: str, slug: str, record: dict[str, Any]) -> None:
    """Write the ``<slug>.json`` of a render that failed; `record` carries ``error``"""
    atomicfiles.write_text(os.path.join(out_dir, slug + '.json'), json.dumps(record, indent=2))


def promote(out_dir: str, baseline_root: str,
            chosen: Callable[[str, dict[str, Any]], bool]) -> list[str]:
    """Make the renders in `out_dir` that `chosen(slug, record)` picks the
    baselines in `baseline_root`, with their records; the slugs promoted

    These are the renders the report shows, so what is blessed is what was
    reviewed. A row whose render failed, or that has no image, is left.
    """
    promoted: list[str] = []
    if not os.path.isdir(out_dir):
        return promoted
    for slug in sorted(name[:-5] for name in os.listdir(out_dir) if name.endswith('.json')):
        record_path = os.path.join(out_dir, slug + '.json')
        image = os.path.join(out_dir, slug + '.png')
        try:
            with open(record_path) as stream:
                record = json.load(stream)
        except (OSError, ValueError):
            continue
        if record.get('error') or not os.path.exists(image) or not chosen(slug, record):
            continue
        os.makedirs(baseline_root, exist_ok=True)
        atomicfiles.copy_file(image, os.path.join(baseline_root, slug + '.png'))
        atomicfiles.copy_file(record_path, os.path.join(baseline_root, slug + '.json'))
        promoted.append(slug)
    return promoted


def _current_copy(src: str, dst: str) -> bool:
    """Whether `dst` is a copy of `src` as it is now: its size, and no older"""
    try:
        source, copy = os.stat(src), os.stat(dst)
    except OSError:
        return False
    return copy.st_size == source.st_size and copy.st_mtime_ns >= source.st_mtime_ns


def build_report(out_dir: str, baseline_root: str, report_path: str, tolerance: float,
                 diff_threshold: int, title: str,
                 upstream: Callable[[dict[str, Any], str], Optional[str]] = lambda _meta, _slug: None,
                 describe: Callable[[dict[str, Any]], str] = lambda meta: meta.get('description', ''),
                 drawn: Optional[Collection[str]] = None,
                 upstream_label: Callable[[dict[str, Any]], str] = lambda _meta: 'Upstream',
                 allowance: Optional[Callable[[dict[str, Any], str], Allowance]] = None,
                 say: Optional[Callable[[str], None]] = None,
                 beside: Optional[tuple[str, str]] = None,
                 bless_command: Optional[Callable[[dict[str, Any], str], str]] = None,
                 beside_stands_in: bool = False,
                 ) -> ReportCounts:
    """Write the HTML report of the renders in `out_dir`; what its rows found

    Each ``<slug>.json`` in `out_dir` is a row: its ``<slug>.png`` against the
    baseline of that name in `baseline_root`, with the difference image, and
    the image `upstream` gives for the row's record and slug (None for none),
    headed by what `upstream_label` gives for the record. A row
    whose record has an ``error``, or with no render, is an error, and one with
    no baseline is skipped until blessed. Where `drawn` names the slugs this run
    drew, every other row is shown as not drawn and counts for nothing. Images
    from other trees are copied in beside the renders, so the report and its
    render directory move as one.

    `allowance(record, slug)` gives a row's own :class:`Allowance`: its tolerance
    where that is more than `tolerance`, and its waiver, which makes a row that
    differs a ``waived`` one in place of a regression. `say` is given one line per
    row as it is judged: the verdict, the slug and how much of the frame differs.

    `beside` is ``(label, directory)``: baselines of another kind, each shown in a
    column of its own beside the row's render, compared with it and reported on
    the row's line, and never counted. `bless_command(record, slug)` is the command
    that makes a row's missing baseline, named on its line. With `beside_stands_in` a
    row with no baseline in `baseline_root` is held to the one in `beside`, where that has it,
    and its line names whose it is.
    """
    from OpenGLContext.testing.report_generator import TestReportGenerator  # noqa: PLC0415 only when reporting
    gen = TestReportGenerator(title=title)
    report_dir = os.path.dirname(os.path.abspath(report_path))

    def stage(src: Optional[str], name: str) -> Optional[str]:
        if not (src and os.path.exists(src)):
            return None
        if os.path.abspath(src).startswith(report_dir + os.sep):
            return src
        dst = os.path.join(out_dir, name)
        if _current_copy(src, dst):
            return dst
        try:
            atomicfiles.copy_file(src, dst)
            return dst
        except OSError:
            return src

    judged: dict[str, tuple[str, str]] = {}

    def announce(verdict: str, slug: str, detail: str = '') -> None:
        judged[slug] = (verdict, detail)
        if say is not None:
            say('  %-11s %s%s' % (verdict, slug, '  ' + detail if detail else ''))

    regressions = errors = matched = waived = unbaselined = 0
    companion: Optional[dict[str, Any]] = None
    slugs = sorted(name[:-5] for name in os.listdir(out_dir) if name.endswith('.json'))
    for slug in slugs:
        try:
            with open(os.path.join(out_dir, slug + '.json')) as stream:
                meta = json.load(stream)
        except Exception:
            meta = {}
        new_path = os.path.join(out_dir, slug + '.png')
        baseline_path = os.path.join(baseline_root, slug + '.png')
        shown_beside, source = beside, ''
        if beside_stands_in and beside is not None and not os.path.exists(baseline_path):
            stand_in = os.path.join(beside[1], slug + '.png')
            if os.path.exists(stand_in):
                baseline_path, shown_beside, source = stand_in, None, " against %s's baseline" % beside[0]
        diff_path = os.path.join(out_dir, slug + '_diff.png')
        try:
            upstream_path = upstream(meta, slug)
        except Exception:
            upstream_path = None
        status, stats, stderr, companion = 'pass', None, '', None
        own = allowance(meta, slug) if allowance is not None else Allowance(tolerance)
        allowed = max(tolerance, own.tolerance)
        if drawn is not None and slug not in drawn:
            status, stderr = 'skip', 'not drawn in this run'
        elif meta.get('error') or not os.path.exists(new_path):
            status, errors = 'error', errors + 1
            stderr = str(meta.get('error') or 'no render on disk')
            announce('ERROR', slug, stderr)
        elif not os.path.exists(baseline_path) and own.waiver is not None:
            # A waived view is given no baseline: the waiver, not a bless, is its standing.
            status, waived = 'skip', waived + 1
            stderr = 'WAIVED: %s\nno baseline' % own.waiver
            companion = _companion(shown_beside, out_dir, slug, new_path, diff_threshold, stage)
            announce('WAIVED', slug, '; '.join(['no baseline'] + ([companion['line']] if companion else [])))
        elif not os.path.exists(baseline_path):
            command = bless_command(meta, slug) if bless_command is not None else ''
            status, unbaselined = 'skip', unbaselined + 1
            stderr = 'no baseline -- review the render, then: %s' % command if command else 'no baseline -- bless after reviewing'
            companion = _companion(shown_beside, out_dir, slug, new_path, diff_threshold, stage)
            words = ['review, then: %s' % command] if command else []
            if companion is not None:
                words.append(companion['line'])
            announce('UNBASELINED', slug, '; '.join(words))
        else:
            result, stats = compare(baseline_path, new_path, diff_path, diff_threshold)
            detail = ('shape differs: %s' % result if not result.shapes_match else
                      '%.2f%% differ (allowed %.1f%%)' % (stats['percent_different'], allowed)) + source
            companion = _companion(shown_beside, out_dir, slug, new_path, diff_threshold, stage)
            if companion is not None:
                detail += '; ' + companion['line']
            if own.waiver is not None:
                status, waived = 'skip', waived + 1
                stderr = 'WAIVED: %s\n%s' % (own.waiver, result)
                announce('WAIVED', slug, detail)
            elif is_regression(result, allowed):
                status, regressions = 'fail', regressions + 1
                stderr = 'REGRESSION: %s' % result
                announce('REGRESSED', slug, detail)
            else:
                matched += 1
                stderr = str(result)
                announce('MATCH', slug, detail)
        if meta.get('problems'):
            stderr = '\n'.join([stderr] + list(meta['problems'])).strip()
        baseline = stage(baseline_path, slug + '_baseline.png')
        result_image = new_path if os.path.exists(new_path) else None
        difference = diff_path if (stats and os.path.exists(diff_path)) else None
        beside_it = stage(upstream_path, slug + '_upstream.png')
        if slug in judged:
            verdict, detail = judged[slug]
            verdicts.record(out_dir, verdicts.Verdict(
                slug, describe(meta) or slug, verdict, own.waiver + '; ' + detail if own.waiver else detail,
                None if stats is None else float(stats['percent_different']),
                result_image, baseline, difference, beside_it, upstream_label(meta),
                str(meta.get('vulkan_device') or meta.get('gl_renderer') or ''),
                str(meta.get('git') or ''), str(meta.get('rendered_at') or '')))
        gen.add_test({
            'test_name': '%s -- %s' % (slug, describe(meta)),
            'status': status,
            'reference_image': baseline,
            'result_image': result_image,
            'diff_image': difference,
            'upstream_image': beside_it,
            'upstream_label': upstream_label(meta),
            'comparison_stats': stats,
            'companions': [companion] if companion is not None else [],
            'metadata': meta,
            'stderr': stderr,
            'duration': 0.0,
        })
    os.makedirs(report_dir, exist_ok=True)
    # Linked rather than embedded: a run is hundreds of views of four images
    # each, which embedded would make one HTML file of hundreds of megabytes.
    gen.save(report_path, embed_images=False)
    return ReportCounts(regressions, errors, matched, waived, unbaselined)


def _companion(beside: Optional[tuple[str, str]], out_dir: str, slug: str, new_path: str,
               threshold: int, stage: Callable[[Optional[str], str], Optional[str]]) -> Optional[dict[str, Any]]:
    """The render compared with the baseline of `slug` in `beside`'s directory: the
    column the report shows and the words its line ends with; None where there is none"""
    if beside is None:
        return None
    label, root = beside
    path = os.path.join(root, slug + '.png')
    if not os.path.exists(path):
        return None
    tag = '_'.join(label.lower().split())
    diff_path = os.path.join(out_dir, '%s_%s_diff.png' % (slug, tag))
    result, stats = compare(path, new_path, diff_path, threshold)
    line = ('%s: shape differs' % label if not result.shapes_match
            else '%s %.2f%% differ' % (label, stats['percent_different']))
    return {'label': label[:1].upper() + label[1:], 'image': stage(path, '%s_%s.png' % (slug, tag)),
            'diff_image': diff_path if os.path.exists(diff_path) else None, 'stats': stats, 'line': line}


def exit_status(counts: ReportCounts, report_path: str,
                baseline_root: Optional[str] = None, first_run: bool = False) -> int:
    """Print where the report is and what it found; 1 where anything failed, else 0

    A run that failed nothing but compared nothing, because `baseline_root` holds
    no baselines (a checkout without its reference images), is a failure too: it
    has not held the renders to anything. `first_run` says the baselines are yet to be
    made from this run's renders, and the run is then not held to them.
    """
    print('\nReport: %s' % report_path)
    print('%d match their baselines, %d regressed, %d waived, %d without a baseline, %d failed to draw'
          % (counts.matched, counts.regressions, counts.waived, counts.unbaselined, counts.errors))
    if counts.regressions:
        print('%d regression(s) detected.' % counts.regressions)
    if counts.errors:
        print('%d render(s) failed.' % counts.errors)
    unheld = (baseline_root is not None and not first_run and not counts.matched and not counts.waived
              and counts.unbaselined and not _has_baselines(baseline_root))
    if unheld:
        print('no baselines in %s: nothing was compared. Check out the reference images, name a copy of '
              'them, or pass --first-run where the baselines are yet to be made.' % baseline_root)
    return 1 if counts.regressions or counts.errors or unheld else 0


def _has_baselines(root: str) -> bool:
    """Whether `root` is a directory holding at least one baseline image"""
    try:
        return any(name.endswith('.png') for name in os.listdir(root))
    except OSError:
        return False
