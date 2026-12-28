#! /usr/bin/env python
"""Render Web3D's X3D examples and compare them with baselines (``oglc-x3d-regression``)

Every ``.x3d`` document in the chosen archives of Web3D's example corpus
(`vrml.x3d.corpus`) is drawn as its author wrote it: in a plain Context, from
its bound viewpoint or X3D's default one, against its own Background or
black, and after the textures and Inlines it names have arrived. Each render
is compared with **our reference** -- the blessed baseline in the
``tests/reference_images`` submodule -- and the report shows a reference render
beside them: X_ITE's, from the ``x3d_xite`` folder of the same submodule
(``scripts/x3d_xite_references.py`` draws them), else Web3D's own render of the
same viewpoint, published with each example. Each row says how much ours
differs from the reference; that figure is for the reader of the report and
fails no run.

    oglc-x3d-regression --fetch          # download the corpus with its images, once
    oglc-x3d-regression                  # exit non-zero if a render regressed or failed
    oglc-x3d-regression --bless          # the renders reviewed in the report become baselines
    oglc-x3d-regression --bless --bless-within 0.5   # those within 0.5% of their reference
    oglc-x3d-regression --only Geometry/Box --jobs 8
    oglc-x3d-regression --samples        # the node samples in docs/samples/nodes, against their own baselines
    oglc-x3d-regression --api vulkan     # drawn on Vulkan, against Vulkan's baselines
    oglc-x3d-regression --rays           # ray traced on Vulkan, against baselines of its own

Each document is drawn in a process of its own, and ``--jobs`` runs that
many at a time. ``--samples`` draws the documents of a directory of node samples
instead of the corpus; each names the frames it is drawn for in a
``sample:frames`` ``meta`` of its ``head``, and there is no X_ITE or Web3D render
beside it. A sample of a node only some graphics APIs draw names them in a
``sample:api`` ``meta`` and is drawn on those alone. Only the XML encoding is drawn: the corpus tests in pyvrml97
hold the other encodings to the same scene graph. Scripts are not run, so a
scene a Script builds is drawn as the document leaves it.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Optional

from OpenGLContext import atomicfiles, renderoptions
from OpenGLContext.testing import renderregression
from OpenGLContext.video.clock import CAPTURE_FPS

__all__ = [
    'Scene', 'find_scenes', 'upstream_render', 'render_scene', 'parse_render_report',
    'build_report', 'run', 'main', 'capture_time', 'WORLD_START', 'CAPTURE_FPS',
    'find_samples', 'SAMPLE_FRAMES', 'SAMPLE_API', 'APIS', 'RAYS', 'drawn_api', 'baseline_root_for',
]

#: The graphics APIs documents are drawn on. Vulkan has baselines of its own, in the ``vulkan`` folder of
#: the baseline directory; the others are compared with desktop GL's, which are the directory's.
APIS = ('gl', 'gles', 'webgpu', 'vulkan')

#: The view ``--rays`` draws, wherever a function takes an API: Vulkan with
#: :data:`OpenGLContext.testing.renderregression.RAY_OPTIONS`, with baselines of its own.
RAYS = 'rays'

#: The size of the renders Web3D publishes, so each sits beside its own.
DEFAULT_SIZE = (792, 465)
#: Frames drawn once the document's loads have arrived, on the capture clock.
DEFAULT_FRAMES = 8
#: Seconds one document's process is given.
RENDER_TIMEOUT = 120.0
#: The most drawing processes run at once by default: each holds a GL
#: context and a scene, and they share one GPU.
MAX_DEFAULT_JOBS = 8
#: The archives drawn where none are named.
DEFAULT_ARCHIVES = ('ConformanceNist', 'Vrml2Sourcebook')
#: The most problems a document's record keeps.
MAX_PROBLEMS = 20
#: The world time, in seconds since 1970, a document's first frame is drawn at
#: (2000-01-01): a TimeSensor with startTime 0 has run its cycle long before.
WORLD_START = 946684800.0


def capture_time(frames: int) -> float:
    """The world time, in seconds since 1970, of the frame a run of `frames`
    frames reads back

    The clock stands at :data:`WORLD_START` while the document's loads arrive
    and moves one step of 1/:data:`CAPTURE_FPS` seconds before each frame
    counted, and once more before the frame that is read.
    """
    return WORLD_START + (frames + 1) / CAPTURE_FPS


#: The ``head`` ``meta`` a node sample names the frames it is drawn for in.
SAMPLE_FRAMES = 'sample:frames'
#: The ``head`` ``meta`` a node sample names the graphics APIs that draw its node in, separated by
#: spaces; every API draws a sample without one.
SAMPLE_API = 'sample:api'
#: The size of a node sample's render.
SAMPLE_SIZE = (640, 480)
#: Begins the line the drawing process reports on.
REPORT_MARK = 'X3D_RENDER '
#: The per-channel difference a pixel must exceed to count as differing from
#: the reference: wider than DIFF_THRESHOLD, as another renderer shades otherwise.
REFERENCE_THRESHOLD = 32


@dataclass(frozen=True)
class Scene:
    """One document of the corpus"""

    #: The archive and the path under the archive's examples, without ``.x3d``.
    name: str
    #: The document's file.
    path: str
    #: The folder of every archive's examples: its content root, as a scene may
    #: name files of its own archive and of others.
    root: str
    #: The frames to draw it for where the document names them (a node
    #: sample does); None for the run's own.
    frames: Optional[int] = None
    #: Whether it is a node sample, which has no reference render.
    sample: bool = False

    @property
    def slug(self) -> str:
        """The name its render and baseline files take"""
        return self.name.replace('/', '.')


def default_jobs() -> int:
    """Documents drawn at a time where none is named: the processor count, at
    most :data:`MAX_DEFAULT_JOBS`"""
    return max(1, min(os.cpu_count() or 1, MAX_DEFAULT_JOBS))


def default_baseline_root(samples: bool = False) -> str:
    """Where the blessed baselines live: ``OPENGLCONTEXT_X3D_BASELINE``, else the
    ``x3d_baseline`` folder of the ``tests/reference_images`` submodule, or its
    ``x3d_samples`` for the node samples"""
    named = renderoptions.env_text('OPENGLCONTEXT_X3D_BASELINE')
    if named:
        return os.path.join(named, 'samples') if samples else named
    root = renderregression.source_root() or renderregression.PACKAGE_PARENT
    return os.path.join(root, 'tests', 'reference_images',
                        'x3d_samples' if samples else 'x3d_baseline')


def drawn_api(api: str) -> str:
    """The graphics API the view `api` names is drawn on: Vulkan for :data:`RAYS`"""
    return 'vulkan' if api == RAYS else api


def baseline_root_for(root: str, api: str) -> str:
    """The baselines a run drawn on `api` is compared with: `root`, desktop GL's, for desktop GL and
    OpenGL ES, and a folder in it for the ray-traced view and for Vulkan, which WebGPU shares"""
    folder = renderregression.RAYS_BASELINES if api == RAYS else renderregression.API_BASELINES.get(api)
    return os.path.join(root, folder) if folder else root


def default_samples_root() -> str:
    """Where the node samples are: ``docs/samples/nodes``"""
    root = renderregression.source_root() or renderregression.PACKAGE_PARENT
    return os.path.join(root, 'docs', 'samples', 'nodes')


def default_reference_root() -> str:
    """Where X_ITE's renders are kept: the ``x3d_xite`` folder of the
    ``tests/reference_images`` submodule"""
    root = renderregression.source_root() or renderregression.PACKAGE_PARENT
    return os.path.join(root, 'tests', 'reference_images', 'x3d_xite')


def default_report_path(samples: bool = False, api: str = 'gl') -> str:
    root = renderregression.source_root() or renderregression.PACKAGE_PARENT
    return os.path.join(root, 'tests', 'x3d_regression',
                        ('x3d_samples_report%s.html' if samples else 'x3d_regression_report%s.html')
                        % _api_suffix(api))


def _api_suffix(api: str) -> str:
    """What the names of the files of a run on `api` end with: nothing for desktop GL"""
    return '' if api == 'gl' else '-' + api


def default_out_dir(samples: bool = False, api: str = 'gl') -> str:
    """The renders, records and differences of the latest run of each document on `api`"""
    return os.path.join(os.path.dirname(default_report_path()),
                        ('sample-renders' if samples else 'renders') + _api_suffix(api))


def find_scenes(root: str, archives: Sequence[str],
                only: Optional[Sequence[str]] = None) -> list[Scene]:
    """The non-empty documents of `archives` in the corpus at `root`, by name;
    with `only`, those whose name contains one of its strings"""
    from vrml.x3d import corpus  # noqa: PLC0415 only when looking
    found = []
    for archive in archives:
        examples = corpus.examples(archive, root)
        for folder, _dirs, names in os.walk(examples):
            for name in names:
                path = os.path.join(folder, name)
                if not name.endswith('.x3d') or os.path.getsize(path) == 0:
                    continue
                relative = os.path.relpath(path, examples)[:-len('.x3d')].replace(os.sep, '/')
                scene = Scene('%s/%s' % (archive, relative), path, os.path.dirname(examples))
                if not only or any(part in scene.name for part in only):
                    found.append(scene)
    return sorted(found, key=lambda scene: scene.name)


def find_samples(directory: str, only: Optional[Sequence[str]] = None, api: str = 'gl') -> list[Scene]:
    """The node samples (``<Node>.x3d``) in `directory` that are drawn on `api`, by node; with
    `only`, those whose name contains one of its strings. The content root of each is
    `directory`."""
    from vrml.x3d import files  # noqa: PLC0415 only when looking
    found = []
    for name in sorted(os.listdir(directory)) if os.path.isdir(directory) else ():
        if not name.endswith('.x3d'):
            continue
        path = os.path.join(directory, name)
        meta = {item.name: item.content for item in files.load(path).meta}
        if drawn_api(api) not in (meta.get(SAMPLE_API) or drawn_api(api)).split():
            continue
        wanted = meta.get(SAMPLE_FRAMES)
        scene = Scene('Samples/%s' % name[:-len('.x3d')], path, directory,
                      frames=int(wanted) if wanted else None, sample=True)
        if not only or any(part in scene.name for part in only):
            found.append(scene)
    return found


def upstream_render(document: str, viewpoint: Optional[dict[str, Any]]) -> Optional[str]:
    """Web3D's render of `document` from the viewpoint it opened on; None if unpublished

    `viewpoint` holds the bound viewpoint's ``description`` and ``DEF``, and is
    None for a document with none, which Web3D names ``Default_viewpoint``.
    """
    from vrml.x3d import corpus  # noqa: PLC0415 only when looking
    renders = corpus.viewpoint_renders(document)
    if viewpoint is None:
        return renders.get('Default_viewpoint')
    for key in ('description', 'DEF'):
        name = corpus.render_name(viewpoint.get(key) or '')
        if name and name in renders:
            return renders[name]
    return None


def parse_render_report(stdout: Optional[str]) -> dict[str, Any]:
    """What the drawing process reported, from its :data:`REPORT_MARK` line"""
    for line in (stdout or '').splitlines():
        if line.startswith(REPORT_MARK):
            found: dict[str, Any] = json.loads(line[len(REPORT_MARK):])
            return found
    return {}


def render_outcome(returncode: int, stdout: Optional[str], stderr: Optional[str],
                   written: bool, api: str = 'gl') -> tuple[bool, dict[str, Any]]:
    """Whether a drawing process succeeded, and what it reported

    It succeeded where it wrote its image, exited with status 0 and did not
    report drawing on an API other than `api`. The report is its :data:`REPORT_MARK` line with its ``returncode``, and an
    ``error`` where it failed (:func:`~OpenGLContext.testing.renderregression.render_failure`).
    """
    report = parse_render_report(stdout)
    report['returncode'] = returncode
    error = (renderregression.render_failure(returncode, stderr, written)
             or renderregression.api_failure(drawn_api(api), report.get('api')))
    if error is not None:
        report['error'] = error
    return error is None, report


def render_scene(scene: Scene, out: str, size: tuple[int, int], frames: int,
                 timeout: float = RENDER_TIMEOUT,
                 backend: str = 'glfw', multisampling: int = 4,
                 api: str = 'gl') -> tuple[bool, dict[str, Any]]:
    """Draw `scene` on `api` to the PNG `out` in a process of its own on window system `backend` with
    `multisampling` samples a pixel; whether it succeeded (:func:`render_outcome`), and what
    the process reported"""
    if os.path.exists(out):
        os.remove(out)
    env = _render_environment(out, frames, backend, multisampling, api)
    command = [sys.executable, '-m', 'OpenGLContext.bin.x3d_regression', '--render', scene.path,
               '--root', scene.root, '--size', '%dx%d' % size]
    try:
        proc = renderregression.run_drawing(command, timeout=timeout, env=env, cwd=os.path.dirname(scene.path))
    except subprocess.TimeoutExpired:
        return False, {'error': 'timed out after %.0f seconds' % timeout}
    return render_outcome(proc.returncode, proc.stdout, proc.stderr, os.path.exists(out), api)


def _render_environment(out: str, frames: int, backend: str = 'glfw', multisampling: int = 4,
                        api: str = 'gl') -> dict[str, str]:
    """The drawing process's environment: a clean one on `backend`, drawing
    on `api` at `multisampling` samples a pixel and capturing `frames`
    frames to `out`

    Vulkan and WebGPU have window systems of their own, which open no window, and are drawn with the
    weather option on, so a document's ``Weather`` node is drawn. The GL family does not draw one.
    The ray-traced view settles for :data:`~OpenGLContext.testing.renderregression.RAY_FRAMES` frames more,
    with the document's clock standing still.
    """
    drawing = drawn_api(api)
    settings = {'OPENGLCONTEXT_API': drawing}
    if drawing in renderregression.DEVICE_APIS:
        settings.update(OPENGLCONTEXT_BACKEND=drawing, OPENGLCONTEXT_WEATHER='1')
    if api == RAYS:
        settings.update(renderregression.RAY_OPTIONS, OPENGLCONTEXT_AUTO_EXIT_SETTLE=str(renderregression.RAY_FRAMES))
    env = renderregression.capture_environment(
        backend, OPENGLCONTEXT_MULTISAMPLING=str(int(multisampling)),
        OPENGLCONTEXT_RENDERER='pbr', OPENGLCONTEXT_BLOOM='0',
        OPENGLCONTEXT_AUDIO='0', OPENGLCONTEXT_SEED='4242',
        OPENGLCONTEXT_CAPTURE_START=repr(WORLD_START),
        OPENGLCONTEXT_AUTO_EXIT_FRAMES=str(frames),
        OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR=os.path.dirname(os.path.abspath(out)),
        OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME=os.path.splitext(os.path.basename(out))[0])
    env.update(settings)
    return env


def draw_document(path: str, root: str, size: tuple[int, int]) -> None:
    """Open `path` in a plain Context and let the capture run draw and read it

    `root` is a content root (:func:`OpenGLContext.loaders.resolver.add_content_root`):
    Web3D's examples name images in folders above their own.

    Run in the drawing process. Its frames are not counted, and its clock does
    not move, until the document's own loads -- the scene, and the textures
    and Inlines its nodes fetch -- have arrived, or the context's load wait
    (:mod:`OpenGLContext.events.loadwait`) has run out. Prints the read's
    problems, the bound viewpoint, the graphics API drawn on and whether the wait ran out as one
    :data:`REPORT_MARK` line.
    """
    from OpenGLContext import testingcontext  # noqa: PLC0415 only in the drawing process
    from OpenGLContext.contextdefinition import ContextDefinition  # noqa: PLC0415 only in the drawing process
    from OpenGLContext.loaders import resolver  # noqa: PLC0415 only in the drawing process
    from OpenGLContext.loaders.loader import Loader  # noqa: PLC0415 only in the drawing process

    resolver.add_content_root(root)
    base: Any = testingcontext.getInteractive()
    report: dict[str, Any] = {'problems': [], 'viewpoint': None, 'loads_waited': False}

    class Document(base):                       # pragma: no cover - its own process
        def OnInit(self) -> None:
            self.sg = Loader.load(path)
            report['problems'] = [
                '%s: %s' % (problem.severity, problem.message)
                for problem in getattr(self.sg, 'problems', ())
                if problem.severity != 'info'][:MAX_PROBLEMS]

        def _autoExitCapture(self) -> None:
            from OpenGLContext.passes.viewpointbinding import default_viewpoint  # noqa: PLC0415 its own process
            view = getattr(self.sg, 'boundViewpoint', None)
            if view is not None and view is not default_viewpoint(self.sg):
                report['viewpoint'] = {'description': str(view.description),
                                       'DEF': str(getattr(view, 'DEF', '') or '')}
            report['loads_waited'] = bool(getattr(self, 'loadWait', None)
                                          and self.loadWait.waited)
            report['api'] = getattr(getattr(self, 'backend', None), 'api', None)
            print(REPORT_MARK + json.dumps(report), flush=True)
            super()._autoExitCapture()

    Document.ContextMainLoop(definition=ContextDefinition(size=size))


def _difference(reference: str, ours: str) -> Optional[float]:
    """Percent of pixels differing from the reference beyond REFERENCE_THRESHOLD"""
    import numpy as np  # noqa: PLC0415 only when comparing
    from PIL import Image  # noqa: PLC0415 only when comparing
    from OpenGLContext.testing.framebuffer_comparison import compare_images  # noqa: PLC0415 only when comparing
    try:
        theirs = np.asarray(Image.open(reference).convert('RGB'))
        mine = np.asarray(Image.open(ours).convert('RGB'))
    except OSError:
        return None
    result = compare_images(theirs, mine, threshold=REFERENCE_THRESHOLD)
    return 100.0 if not result.shapes_match else float(result.percent_different)


def _reference(scene: Scene, report: dict[str, Any], args: argparse.Namespace,
               rendered: str) -> dict[str, Any]:
    """The reference a render is shown beside, and how much it differs from it"""
    if scene.sample:
        return {'reference': None, 'reference_errors': [], 'upstream': None,
                'reference_difference': None}
    found: dict[str, Any] = {'reference': 'Web3D', 'reference_errors': [],
                             'upstream': upstream_render(scene.path, report.get('viewpoint'))}
    x_ite = os.path.join(args.reference_root or default_reference_root(), scene.slug + '.png')
    if args.reference == 'x_ite' and os.path.exists(x_ite):
        found.update(reference='X_ITE', upstream=x_ite)
        try:
            with open(os.path.splitext(x_ite)[0] + '.json') as stream:
                record = json.load(stream)
        except (OSError, ValueError):
            record = {}
        if record.get('x_ite'):
            found['reference'] = 'X_ITE %s' % record['x_ite']
        found['reference_errors'] = list(record.get('errors', ()))
    found['reference_difference'] = (_difference(found['upstream'], rendered)
                                     if found['upstream'] else None)
    return found


def _view_metadata(scene: Scene, report: dict[str, Any], args: argparse.Namespace,
                   provenance: dict[str, str]) -> dict[str, Any]:
    return {
        'scene': scene.name,
        'slug': scene.slug,
        'document': scene.path,
        'problems': list(report.get('problems', ())),
        'viewpoint': report.get('viewpoint'),
        'loads_waited': report.get('loads_waited', False),
        'frames': scene.frames or args.frames,
        'size': list(args.size),
        'git': provenance['git'],
        'rendered_at': provenance['rendered_at'],
        'api': drawn_api(args.api),
        'rays': args.api == RAYS,
        **{key: provenance[key] for key in ('gl_renderer', 'gl_version', 'vulkan_device') if key in provenance},
    }


def render_scenes(scenes: Sequence[Scene], out_dir: str, baseline_root: str,
                  args: argparse.Namespace, provenance: dict[str, str]) -> list[str]:
    """Draw each scene to ``<slug>.png`` in `out_dir` with its ``<slug>.json``
    record, `args.jobs` at a time; the slugs drawn. A render that failed has a
    record with its ``error``."""
    os.makedirs(out_dir, exist_ok=True)

    def one(scene: Scene) -> str:
        try:
            return drawn(scene)
        except Exception as error:  # noqa: BLE001 one document's failure is its row, not the run's end
            record = {'scene': scene.name, 'slug': scene.slug, 'document': scene.path,
                      'error': '%s: %s' % (type(error).__name__, error)}
            try:
                renderregression.write_failure(out_dir, scene.slug, record)
            except OSError:
                pass  # noqa: S110 the run reports the failure; a record that cannot be written adds nothing
            return '  FAIL  %s (%s)' % (scene.name, record['error'])

    def drawn(scene: Scene) -> str:
        new_path = os.path.join(out_dir, scene.slug + '.png')
        ok, report = render_scene(scene, new_path, args.size, scene.frames or args.frames,
                                  backend=args.backend,
                                  multisampling=args.multisampling, api=args.api)
        record = _view_metadata(scene, report, args, provenance)
        if not ok:
            record.update(error=report.get('error', 'no render'),
                          returncode=report.get('returncode'))
            renderregression.write_failure(out_dir, scene.slug, record)
            return '  FAIL  %s (%s)' % (scene.name, record['error'])
        record.update(_reference(scene, report, args, new_path))
        atomicfiles.write_text(os.path.join(out_dir, scene.slug + '.json'),
                               json.dumps(record, indent=2))
        return '  DREW  %s' % scene.name

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for line in pool.map(one, scenes):
            print(line, flush=True)
    return [scene.slug for scene in scenes]


def build_report(out_dir: str, baseline_root: str, report_path: str, tolerance: float,
                 diff_threshold: int, drawn: Optional[Sequence[str]] = None,
                 title: str = 'X3D Example Regression -- our reference vs new',
                 say: Optional[Callable[[str], None]] = None,
                 beside: Optional[tuple[str, str]] = None, beside_stands_in: bool = False
                 ) -> renderregression.ReportCounts:
    """The HTML report of the renders in `out_dir`, with each document's reference
    as the upstream column; the rows that fail, among `drawn` where given. `beside` is
    ``(label, directory)`` of other baselines shown and compared beside each render and never
    counted: desktop GL's, in a Vulkan or WebGPU run. With `beside_stands_in` a render with no baseline of
    its own is held to that one"""
    return renderregression.build_report(
        out_dir, baseline_root, report_path, tolerance, diff_threshold,
        title=title,
        upstream=lambda meta, _slug: meta.get('upstream'),
        describe=_describe, drawn=drawn,
        upstream_label=lambda meta: str(meta.get('reference') or 'Upstream'), say=say, beside=beside,
        beside_stands_in=beside_stands_in)


def _describe(meta: dict[str, Any]) -> str:
    """A row's title: the document, and how far it is from its reference"""
    difference = meta.get('reference_difference')
    if difference is None:
        return str(meta.get('scene', ''))
    return '%s -- %.0f%% unlike %s' % (meta.get('scene', ''), difference,
                                       meta.get('reference', 'the reference'))


def run(args: argparse.Namespace) -> int:
    from vrml.x3d import corpus  # noqa: PLC0415 only when running
    samples = args.samples is not None
    root = args.samples or default_samples_root() if samples else args.corpus or corpus.directory()
    if args.fetch and not samples:
        archives = corpus.with_references(args.archive or DEFAULT_ARCHIVES)
        for name, count in corpus.fetch(archives, root, resources=True).items():
            print('%s: %d documents' % (name, count))
    gl_root = args.baseline_root or default_baseline_root(samples)
    baseline_root = baseline_root_for(gl_root, args.api)
    out_dir = args.out_dir or default_out_dir(samples, args.api)
    report = args.report or default_report_path(samples, args.api)
    if samples and tuple(args.size) == DEFAULT_SIZE:
        args.size = SAMPLE_SIZE
    if args.bless is not None:
        return bless(out_dir, baseline_root, args.bless, args.bless_within, args.api)
    drawn = None
    if not args.report_only:
        if samples:
            scenes = find_samples(root, args.only, args.api)
        else:
            scenes = find_scenes(root, args.archive or DEFAULT_ARCHIVES, args.only)
        if not scenes:
            print('No node samples in %s' % root if samples else
                  'No X3D documents in %s; --fetch downloads the corpus' % root)
            return 2
        provenance = renderregression.provenance(
            renderregression.vulkan_device if drawn_api(args.api) == 'vulkan'
            else lambda: renderregression.gl_renderer(args.backend))
        print('%s %s (%d documents)' % ('Samples:    ' if samples else 'Corpus:     ', root, len(scenes)))
        print('Baselines:  %s' % baseline_root)
        print('Renders:    %s' % out_dir)
        print('Provenance: git %s, %s, %s' % (
            provenance['git'], provenance['rendered_at'],
            provenance.get('vulkan_device') or provenance.get('gl_renderer')))
        drawn = render_scenes(scenes, out_dir, baseline_root, args, provenance)
    os.makedirs(out_dir, exist_ok=True)
    counts = build_report(out_dir, baseline_root, report, args.tolerance,
                          args.diff_threshold, drawn,
                          title='Node Sample Regression -- our reference vs new' if samples
                          else 'X3D Example Regression -- our reference vs new', say=print,
                          beside=('desktop GL', gl_root) if baseline_root != gl_root else None,
                          beside_stands_in=args.api == 'webgpu')
    return renderregression.exit_status(counts, report, baseline_root, getattr(args, 'first_run', False))

def close_to_reference(record: dict[str, Any], within: float) -> bool:
    """Whether a render differs from its reference by less than `within`
    percent of its pixels; False where it was compared with none"""
    difference = record.get('reference_difference')
    return difference is not None and difference < within


def bless(out_dir: str, baseline_root: str, parts: Sequence[str],
          within: Optional[float] = None, api: str = 'gl') -> int:
    """Make the renders in `out_dir` drawn on `api` baselines: every one, or those whose
    document's name contains one of `parts`, and of those only the ones
    differing from their reference by less than `within` percent where it is
    given; 1 where there were none. A render drawn on another API is left."""
    others: list[str] = []

    def chosen(slug: str, record: dict[str, Any]) -> bool:
        if parts and not any(part in record.get('scene', '') for part in parts):
            return False
        drawn = RAYS if record.get('rays') else record.get('api', 'gl')
        if drawn != api:
            others.append('%s (drawn on %s)' % (slug, drawn))
            return False
        return within is None or close_to_reference(record, within)

    promoted = renderregression.promote(out_dir, baseline_root, chosen)
    for slug in promoted:
        print('  BLESS %s' % slug)
    if others:
        print('Left %d render(s) not drawn on %s: %s' % (len(others), api, ', '.join(others)))
    if not promoted:
        print('Nothing to bless in %s: draw the documents first' % out_dir)
        return 1
    print('%d baseline(s) in %s' % (len(promoted), baseline_root))
    return 0


def build_parser(prog: str = 'oglc-x3d-regression') -> argparse.ArgumentParser:
    from vrml.x3d import corpus  # noqa: PLC0415 for the archive names
    parser = argparse.ArgumentParser(prog=prog, description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--fetch', action='store_true',
                        help='download and extract the archives, with their images and '
                             "Web3D's renders, before drawing")
    parser.add_argument('--archive', action='append', choices=corpus.ARCHIVES,
                        help='an archive to draw (repeatable; default %s)'
                             % ' and '.join(DEFAULT_ARCHIVES))
    parser.add_argument('--samples', nargs='?', const='', default=None, metavar='DIR',
                        help='draw the node samples in DIR (default docs/samples/nodes) '
                             'instead of the corpus, against baselines of their own, '
                             'at %dx%d unless --size says otherwise' % SAMPLE_SIZE)
    parser.add_argument('--corpus', metavar='DIR',
                        help='the corpus directory (default: vrml.x3d.corpus.directory())')
    renderregression.add_arguments(
        parser, names='whose document name contains a PART',
        baselines='tests/reference_images/x3d_baseline or $OPENGLCONTEXT_X3D_BASELINE',
        renders='tests/x3d_regression/renders', size=DEFAULT_SIZE, frames=DEFAULT_FRAMES,
        frames_help='frames drawn once the loads have arrived')
    parser.add_argument('--api', choices=APIS, default='gl',
                        help='the graphics API drawn on (default %(default)s); vulkan has baselines of its '
                             "own, in the baselines' vulkan folder, and --bless with it writes those; gles is "
                             "compared with desktop GL's and webgpu with Vulkan's, or desktop GL's where Vulkan has "
                             "none, and --bless writes neither from them")
    parser.add_argument('--rays', dest='api', action='store_const', const=RAYS,
                        help='draw on Vulkan with traced shadows, reflections and bounce light, against '
                             "the baselines' vulkan_rays folder")
    parser.add_argument('--jobs', type=int, default=default_jobs(), metavar='N',
                        help='documents drawn at a time (default: the processor count, '
                        'at most %d)' % MAX_DEFAULT_JOBS)
    parser.add_argument('--reference', choices=('x_ite', 'web3d'), default='x_ite',
                        help="what each render is shown beside: X_ITE's render of it "
                             "(default, where there is one), or Web3D's published one")
    parser.add_argument('--reference-root', metavar='DIR',
                        help="X_ITE's renders (default: tests/reference_images/x3d_xite)")
    parser.add_argument('--bless-within', type=float, metavar='PCT',
                        help='with --bless, bless only the renders whose difference from '
                             'their reference is less than PCT percent of their pixels')
    parser.add_argument('--multisampling', type=int, default=4, metavar='N',
                        help="samples a pixel (default 4, X_ITE's Antialiased and "
                             "Multisampling defaults; 0 draws without)")
    parser.add_argument('--render', metavar='DOCUMENT', help=argparse.SUPPRESS)
    parser.add_argument('--root', metavar='DIR', help=argparse.SUPPRESS)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    renderregression.print_any_name()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.bless_within is not None and args.bless is None:
        parser.error('--bless-within chooses among the renders --bless makes baselines')
    if args.bless is not None and args.api in renderregression.BORROWED_BASELINES:
        parser.error('%s has no baselines of its own; bless those it is compared to with --api %s'
                     % (args.api, renderregression.BORROWED_BASELINES[args.api]))
    if args.render:                             # pragma: no cover - its own process
        draw_document(args.render, args.root or os.path.dirname(args.render), args.size)
        return 0
    return run(args)


if __name__ == '__main__':  # pragma: no cover - CLI entry point
    sys.exit(main())
