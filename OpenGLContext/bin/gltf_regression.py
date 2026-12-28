#! /usr/bin/env python
"""Render every glTF demo and diff it against a verified baseline (``oglc-gltf-regression``).

The conformance work was verified by hand: capture a demo, eyeball it against the
Khronos reference, move on. Nothing stored a baseline, so nothing caught a
*regression* when the next shader or loader change landed. This command closes
that loop.

For every scene in the shared roster (`OpenGLContext.loaders.gltf_demos`) and each
of its viewpoints it:

1. renders the model through the ``oglc-gltf`` viewer in its own hidden GL context
   (one process per view -- the robust way to render a batch),
2. compares the new render against **our reference** -- the verified baseline in
   ``tests/reference_images`` submodule -- and flags a regression when they
   diverge beyond tolerance,
3. shows the **upstream reference** beside it as a tertiary sanity check: the
   Khronos screenshot of a sample (fetched and disk-cached), or the picture a
   scene of a content pack was published with, where the pack is installed, and
4. writes an HTML report with *our-reference | new | diff | upstream* side by
   side, click-to-zoom, and an expand-all control. The report links the on-disk
   renders by path (it is not self-contained), keeping it small.

    oglc-gltf-regression                # exit non-zero if a render regressed or failed
    oglc-gltf-regression --bless        # the renders reviewed in the report become baselines
    oglc-gltf-regression --only MetalRoughSpheres --only Duck
    oglc-gltf-regression --rays         # the scenes that ask for it, ray traced on Vulkan

Downloaded ``.glb`` files and reference screenshots are cached under the shared
glTF cache, so reruns only re-render.
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import urllib.parse
from collections.abc import Callable, Sequence
from typing import Any, cast

from OpenGLContext import atomicfiles, renderoptions
from OpenGLContext.testing import gltfconformance, renderregression
from OpenGLContext.loaders import gltf
from OpenGLContext.loaders import hdri, resolver
from OpenGLContext.loaders import gltf_demos
from OpenGLContext.viewer import environment as viewer_environment
from OpenGLContext.viewer import source as viewer_source

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))          # this package's parent dir



def default_report_path() -> str:
    """Default report location: a subdirectory of the source tree's tests/."""
    root = renderregression.source_root() or REPO
    return os.path.join(root, 'tests', 'gltf_regression', 'gltf_regression_report.html')

# Render/capture defaults. Six frames + a short settle is the combination the
# conformance-capture harness proved reliable for back-to-back hidden captures.
DEFAULT_SIZE = (900, 640)
# Canonical capture params -- both the baseline bless and the conformance test
# render with these, so a re-render matches its baseline (a mismatch in frame count
# / settle delay shifts settle-sensitive scenes -- Parthenon, heavy/animated models
# -- past tolerance). Keep bless and test on the SAME values.
DEFAULT_FRAMES = 8
DEFAULT_DELAY = 0.5
#: Views drawn at a time. A large scene holds a few gigabytes while it is drawn.
DEFAULT_JOBS = 4

#: The seconds a view is given to load and draw before its capture is given up.
RENDER_TIMEOUT = 120
#: ... and a view drawn with a probe grid over the scene, whose capture waits for the grid's light to settle: hundreds of frames,
#: each drawing the scene again into the faces of the probes it captures.
PROBE_GRID_TIMEOUT = 600


def default_baseline_root() -> str:
    """Where verified 'our reference' baselines live.

    ``tests/reference_images`` is a submodule of this repository holding every
    image a regression test compares against, so a clone taken with
    ``--recurse-submodules`` can run them; the glTF baselines are its
    ``gltf_baseline`` folder. ``OPENGLCONTEXT_GLTF_BASELINE`` points somewhere
    else, for a working copy kept outside the checkout.
    """
    env = renderoptions.env_text('OPENGLCONTEXT_GLTF_BASELINE')
    if env:
        return env
    return os.path.join(REPO, 'tests', 'reference_images', 'gltf_baseline')


API_BASELINES = renderregression.API_BASELINES
DEVICE_APIS = renderregression.DEVICE_APIS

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


def baseline_root_for(root: str, api: str | None, rays: bool = False) -> str:
    """The baselines a run drawn with `api` is compared with: `root`, desktop GL's, for desktop GL
    (None or ``gl``), its folder for an API with baselines of its own, and ``vulkan_rays`` for the
    ray-traced view"""
    if rays:
        return os.path.join(root, RAYS_BASELINES)
    folder = API_BASELINES.get(api or 'gl')
    return os.path.join(root, folder) if folder else root


def bless_command(api: str | None, rays: bool = False) -> Callable[[dict[str, Any], str], str]:
    """The command that blesses a view's render as a baseline of `api`, or of the ray-traced view,
    for a report's line"""
    flag = ' --rays' if rays else ' --api %s' % api if api in API_BASELINES else ''

    def command(meta: dict[str, Any], slug: str) -> str:
        return 'oglc-gltf-regression%s --bless %s' % (flag, meta.get('scene', slug.split('__')[0]))
    return command


def _env_prefix(name: str = 'pimbackground_') -> str | None:
    """Path prefix of a bundled environment cubemap face set, or None.

    ``pimbackground_`` is the default outdoor set; ``studio_`` is the neutral
    studio set the Khronos material references use (bright grey backdrop +
    softboxes) for metals/glass/anisotropy.
    """
    import OpenGLContext
    prefix = os.path.join(os.path.dirname(OpenGLContext.__file__),
                          'resources', 'environment', name)
    return prefix if os.path.exists(prefix + 'UP.jpg') else None


def _env_prefix_for(spec: gltf_demos.SceneSpec) -> str | None:
    """The env-cubemap prefix a scene should reflect, honouring ``spec.environment``."""
    env = getattr(spec, 'environment', None)
    if env == 'studio':
        return _env_prefix('studio_') or _env_prefix()
    if env == 'studiobright':   # near-white studio for showcase metals/glass
        return _env_prefix('studiobright_') or _env_prefix('studio_') or _env_prefix()
    return _env_prefix()


# The procedural studio cube is smooth and low-detail, so even a mirror metal
# reflects it softly -- unlike the Khronos references, which are shot against a
# real HDR studio. Map the studio keywords to a CC0 Poly Haven HDR panorama the
# viewer loads as both the IBL probe and the skybox, so metals get sharp, detailed
# reflections. Non-keyword ``environment`` values are treated as an explicit HDR
# (a Poly Haven catalogue name or an .hdr URL/path) and passed straight through.
_STUDIO_HDR = 'brown_photostudio_02'
_PROCEDURAL_ENVS = (None, 'studio', 'studiobright')


def _environment_for(spec: gltf_demos.SceneSpec) -> tuple[Any, str]:
    """Return ``(--environment value, --ibl-intensity)`` for a cube-background scene.

    ``'studio'``/``'studiobright'`` resolve to the HDR studio panorama; ``None``
    keeps the bundled procedural outdoor cube; any other value is an explicit HDR
    source (catalogue name or URL) reflected and drawn as the skybox, which for a
    scene of a content pack is a member of the pack.
    """
    env = getattr(spec, 'environment', None)
    if env is not None and env.startswith(hdri.UNIFORM_PREFIX):
        return hdri.resolve(env), repr(float(spec.environment_intensity or 1.0))
    if env is not None and spec.pack is not None:
        return viewer_source.open_pack(spec.in_pack(env)), repr(float(spec.environment_intensity or 1.0))
    if env in ('studio', 'studiobright'):
        return _STUDIO_HDR, '1.0'
    if env == 'procedural_studio':
        # The bundled neutral-grey procedural studio (dim, even). For a *subtle*
        # effect whose colour a bright HDR would tonemap to white -- dielectric
        # thin-film iridescence -- against which the pale tint actually reads, as
        # in the Khronos neutral-grey reference.
        return (_env_prefix('studio_') or _env_prefix()), '0.7'
    if env is None:
        return _env_prefix_for(spec), '0.9'
    return env, '1.0'


# --------------------------------------------------------------------------- #
# Model resolution (cached): local path the viewer can load.
# --------------------------------------------------------------------------- #
_MIRROR_DIR = os.path.join(resolver.default_cache_dir(), 'gltf_mirror')


def _cached_url_path(url: str, cache_dir: str) -> str:
    """Fetch ``url`` into the resolver's cache (once) and return its local path."""
    return resolver.fetch_to_cache(resolver.checked_url(url), cache_dir)


def _dl(url: str, dst: str) -> None:
    """Download ``url`` to ``dst`` (once), preserving the on-disk layout so a
    ``.gltf``'s relative buffer/image URIs resolve when the viewer loads it."""
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with resolver.open_url(resolver.checked_url(url), timeout=60) as response:
        atomicfiles.write_bytes(dst, response.read())


def resolve_model(spec: gltf_demos.SceneSpec, parthenon: str | None = None) -> str | None:
    """Return a local, loadable path for a scene's model (or None if unavailable).

    Khronos samples resolve to the cached ``.glb``; a sample published only as
    ``.gltf`` (EnvironmentTest, IridescenceMetallicSpheres, TextureTransformTest)
    is mirrored -- the ``.gltf`` plus its external buffers/images -- into the
    cache so the viewer can load it. A local ``source`` (Parthenon) is used
    as-is, a scene named by URL is fetched into the cache, and a scene of a
    content pack is its file in the installed pack (:func:`pack_model`).
    """
    if spec.pack is not None:
        return pack_model(spec)
    source, is_local = gltf_demos.resolve_source(spec, parthenon)
    if is_local:
        return source if source and os.path.exists(source) else None
    cache_dir = resolver.default_cache_dir()
    if resolver.is_url(source):
        # One published file, so a failed fetch is the end of it: the .gltf
        # mirror below only makes sense for the catalogue's directory layout.
        try:
            return _cached_url_path(cast(str, source), cache_dir)
        except Exception as err:
            print('  resolve FAILED %s: %s' % (spec.name, err))
            return None

    name = cast(str, source)          # a non-local scene resolves to a sample name
    glb_url = gltf.sample_model_url(name)
    try:
        return _cached_url_path(glb_url, cache_dir)
    except Exception:
        pass
    # Fall back to the external .gltf: mirror it plus its referenced URIs.
    base = '%s/%s' % (gltf.SAMPLE_MODELS_BASE, name)
    gdir = os.path.join(_MIRROR_DIR, name)
    local_gltf = os.path.join(gdir, '%s.gltf' % name)
    try:
        _dl('%s/glTF/%s.gltf' % (base, name), local_gltf)
        doc = json.load(open(local_gltf))
        for coll in ('buffers', 'images'):
            for item in doc.get(coll, []):
                uri = item.get('uri')
                if not uri or uri.startswith('data:'):
                    continue
                rel = urllib.parse.unquote(uri)
                _dl('%s/glTF/%s' % (base, uri), os.path.join(gdir, rel))
        return local_gltf
    except Exception as err:
        print('  resolve FAILED %s: %s' % (name, err))
        return None


def pack_model(spec: gltf_demos.SceneSpec) -> str | None:
    """The file of a scene of a content pack, the pack fetched first where it is not installed;
    None where it cannot be had"""
    source, _is_local = gltf_demos.resolve_source(spec)
    try:
        return viewer_source.open_pack(cast(str, source))
    except Exception as err:  # noqa: BLE001 an unavailable model is a row of the report, not the run's end
        print('  resolve FAILED %s: %s' % (spec.name, err))
        return None


# --------------------------------------------------------------------------- #
# Render one view through the viewer CLI (its own hidden GL context).
# --------------------------------------------------------------------------- #
def _drawn_background(spec: gltf_demos.SceneSpec) -> str:
    """The ``--background`` a capture of `spec` is drawn with.

    A scene that names the sky is drawn against
    :func:`~OpenGLContext.viewer.environment.reference_sky_background`, which the
    baselines hold.
    """
    background = spec.capture_background
    return viewer_environment.REFERENCE_SKY if background == 'sky' else background


def render_view(spec: gltf_demos.SceneSpec, camera: int | None, model: str, out: str,
                size: tuple[int, int], frames: int, delay: float,
                backend: str = 'glfw', api: str | None = None,
                rays: bool = False) -> tuple[bool, dict[str, Any]]:
    """Render one scene/camera to ``out``. Returns ``(ok, stats)`` where ``stats``
    holds the viewer-reported ``load_seconds``/``fps``, its ``returncode``, and
    an ``error`` where it failed (:func:`renderregression.render_failure`).
    `rays` draws the ray-traced view, with ``RAY_OPTIONS``."""
    w, h = size
    if rays:
        frames, delay = max(frames, RAY_FRAMES), 0.0
    common = ['--no-physics', '--capture', out,
              '--frames', str(frames), '--capture-delay', repr(delay),
              '--size', '%dx%d' % (w, h), '--background', _drawn_background(spec)]
    # Shadows are left out unless the scene says they are part of what it
    # shows: a capture with them is slower and depends on the cascade fit.
    if not spec.shadows:
        common.append('--no-shadows')
    if camera is None:
        args = [model, '--no-cameras', '--no-rotate',
                '--yaw', repr(spec.yaw), '--elevation', repr(spec.elevation),
                '--tilt', repr(spec.tilt), '--margin', repr(spec.margin)] + common
        if spec.eye is not None and spec.look_at is not None:
            # ``=`` form so a negative coordinate isn't parsed as another option.
            args += ['--eye=%s' % ','.join(repr(v) for v in spec.eye),
                     '--look-at=%s' % ','.join(repr(v) for v in spec.look_at)]
    else:
        # Baked camera: adopt the authored pose, don't re-frame or spin.
        args = [model, '--camera', str(camera), '--no-rotate'] + common
    if spec.capture_background == 'cube':
        env_arg, ibl = _environment_for(spec)
        if env_arg:
            args += ['--environment', env_arg, '--ibl-intensity', ibl]
    # Pin animated models to a fixed time so the captured pose is reproducible
    # (otherwise the frame lands at whatever animation time the settle reached).
    if spec.anim_time is not None:
        args += ['--anim-time', repr(float(spec.anim_time))]
    # A scene compared with a picture shot at a known exposure is drawn at it, not at what the light meter reads.
    if spec.exposure is not None:
        args += ['--exposure', repr(float(spec.exposure))]
    if spec.lights:
        args += ['--lights', spec.lights]
    if spec.sun_light:
        args.append('--sun-light')
    for material in spec.mirrors:
        args += ['--mirror', material]
    # The traced view has reflections and occlusion of its own.
    if not rays:
        if spec.screen_reflections:
            args.append('--screen-reflections')
        if spec.ambient_occlusion:
            args += ['--ambient-occlusion', spec.ambient_occlusion]

    # Started from a *clean* rendering environment rather than from whatever
    # this process happens to be carrying: a baseline comparison whose result
    # depends on which variables were set before it is not a baseline.  See
    # `renderoptions.clean_environment`.
    env = renderregression.capture_environment(
        backend, OPENGLCONTEXT_BLOOM='1' if getattr(spec, 'bloom', False) else '0',
        **(RAY_OPTIONS if rays else {}))
    if rays and spec.rays_averaged:
        env['OPENGLCONTEXT_TAA'] = 'taa'
    # A scene compared with a picture drawn with a known tone curve names it.
    if spec.tone_mapping:
        env['OPENGLCONTEXT_TONE_MAPPING'] = spec.tone_mapping
    # Desktop GL and the raster views of Vulkan have no traced bounce light; a scene that asks for it is lit by a probe grid over
    # the scene instead, and by the lights of its glowing surfaces as the traced view is.
    if spec.probe_grid and (api in (None, 'gl') or not rays):
        env['OPENGLCONTEXT_SCENE_PROBE_GRID'] = '1'
        env['OPENGLCONTEXT_EMISSIVE_LIGHTS'] = '1'
    if api is not None:
        # The graphics API the view is drawn with; Vulkan has a window system of its own, which draws with no window.
        env['OPENGLCONTEXT_API'] = api
        if api in DEVICE_APIS:
            env['OPENGLCONTEXT_BACKEND'] = api
    timeout = PROBE_GRID_TIMEOUT if 'OPENGLCONTEXT_SCENE_PROBE_GRID' in env else RENDER_TIMEOUT
    try:
        proc = renderregression.run_drawing(
            renderregression.module_command('OpenGLContext.bin.view', args),
            timeout=timeout, cwd=renderregression.source_root() or REPO, env=env)
    except subprocess.TimeoutExpired:
        return False, {'error': 'timed out after %d seconds' % timeout}
    stats = _parse_capture_stats(proc.stdout)
    stats['returncode'] = proc.returncode
    error = renderregression.render_failure(proc.returncode, proc.stderr, os.path.exists(out)) \
        or renderregression.api_failure(api or 'gl', stats.get('api'))
    if error is not None:
        stats['error'] = error
    return error is None, stats


def _parse_capture_stats(stdout: str | None) -> dict[str, Any]:
    """Pull ``load_seconds``/``fps`` from the viewer's ``CAPTURE_STATS`` line."""
    stats: dict[str, Any] = {}
    for line in (stdout or '').splitlines():
        if line.startswith('CAPTURE_STATS'):
            for tok in line.split()[1:]:
                key, _, val = tok.partition('=')
                try:
                    stats[key] = float(val) if val not in ('', 'None') else None
                except ValueError:
                    stats[key] = val or None
    return stats


# --------------------------------------------------------------------------- #
# Driver.
# --------------------------------------------------------------------------- #
def select_scenes(only: list[str] | None, rays: bool = False) -> list[gltf_demos.SceneSpec]:
    """The scenes to run: all, or the subset named in ``only`` (case-sensitive); of those, only the
    scenes drawn in the ray-traced view where `rays`."""
    scenes = [s for s in gltf_demos.iter_scenes() if s.rays or not rays]
    if not only:
        return scenes
    wanted = set(only)
    return [s for s in scenes if s.name in wanted]


def _view_metadata(spec: gltf_demos.SceneSpec, camera: int | None, url: str | None,
                   args: argparse.Namespace, provenance: dict[str, str],
                   stats: dict[str, Any] | None = None) -> dict[str, Any]:
    """The per-view render metadata recorded to a sidecar JSON and shown in the
    report: what was rendered, how it was framed/lit, and the run provenance.

    ``api`` names the graphics API the view was drawn with (``gl`` for desktop GL),
    and `provenance` adds the git revision, the time and the device.

    ``url`` is the ORIGINAL source the viewer loaded -- the remote http(s) URL for a
    Khronos sample (loaded as an untrusted resource through the resolver), not a
    local cache path -- so the record reflects the real load context. ``stats``
    carries the viewer-reported load time / fps for this render."""
    env_arg = ibl = None
    if spec.capture_background == 'cube':
        env_arg, ibl = _environment_for(spec)
    stats = stats or {}
    record = {
        'scene': spec.name,
        'slug': spec.slug(camera),
        'camera': camera,
        'url': url,
        'load_context': 'url' if isinstance(url, str) and url.startswith(('http://', 'https://')) else 'local',
        'load_seconds': stats.get('load_seconds'),
        'fps': stats.get('fps'),
        'background': spec.capture_background,
        'environment': env_arg,
        'ibl_intensity': ibl,
        'framing': ({'eye': list(spec.eye), 'look_at': list(spec.look_at)}
                    if spec.eye is not None and spec.look_at is not None
                    else {'yaw': spec.yaw, 'elevation': spec.elevation,
                          'tilt': spec.tilt, 'margin': spec.margin}),
        'anim_time': spec.anim_time,
        'frames': args.frames,
        'delay': args.delay,
        'size': list(args.size),
        'api': getattr(args, 'api', None) or 'gl',
        'rays': bool(getattr(args, 'rays', False)),
    }
    record.update(provenance)
    return record


def default_out_dir() -> str:
    """Persistent directory of the latest per-view renders/metadata/diffs. Kept
    across runs so re-rendering one scene (``--only``) leaves the others intact;
    the report is assembled from whatever it holds."""
    return os.path.join(os.path.dirname(default_report_path()), 'renders')


def resolve_model_url(spec: gltf_demos.SceneSpec,
                      parthenon: str | None = None) -> tuple[str | None, bool]:
    """The source the viewer should load, and whether it is a URL.

    A scene of a content pack is its file in the installed pack, fetched first where
    the pack is not installed (:func:`pack_model`).
    A Khronos sample resolves to its **http(s) URL** so the viewer loads it through
    the security-hardened resolver -- an untrusted remote resource, exactly as an
    end user would -- rather than as a trusted local file. The ``.glb`` variant is
    used when it exists (probed via the shared cache), else the multi-file ``.gltf``
    URL, whose external buffers/images the resolver fetches same-origin. A scene
    that names its own URL is handed over as it stands, and the local Parthenon
    build stays a path. Returns ``(source, is_url)`` or ``(None, False)``.
    """
    if spec.pack is not None:
        return pack_model(spec), False
    source, is_local = gltf_demos.resolve_source(spec, parthenon)
    if is_local:
        return (source if source and os.path.exists(source) else None), False
    if resolver.is_url(source):
        return source, True
    name = cast(str, source)          # a non-local scene resolves to a sample name
    glb_url = gltf.sample_model_url(name)
    try:
        _cached_url_path(glb_url, resolver.default_cache_dir())   # confirm it exists
        return glb_url, True
    except Exception:
        return '%s/%s/glTF/%s.gltf' % (gltf.SAMPLE_MODELS_BASE, name, name), True


def render_scenes(scenes: list[gltf_demos.SceneSpec], out_dir: str, baseline_root: str,
                  parthenon: str | None, args: argparse.Namespace,
                  provenance: dict[str, str]) -> list[str]:
    """Render each selected view to ``out_dir`` (``<slug>.png`` + ``<slug>.json``),
    ``args.jobs`` at a time, each in a process of its own; the slugs drawn, in the
    order of `scenes`. Overwrites only the rendered views, so prior renders of other
    scenes survive for the report. A view that failed has a record with its
    ``error``."""
    os.makedirs(out_dir, exist_ok=True)

    def one(spec: gltf_demos.SceneSpec, camera: int | None, url: str | None) -> str:
        slug = spec.slug(camera)
        try:
            return _render_one(spec, camera, url, slug, out_dir, args, provenance)
        except Exception as error:  # noqa: BLE001 one view's failure is its row, not the run's end
            record = {'scene': spec.name, 'error': '%s: %s' % (type(error).__name__, error)}
            try:
                renderregression.write_failure(out_dir, slug, record)
            except OSError:
                pass  # noqa: S110 the printed line reports it; there is nowhere to record it
            return '  FAIL  %s (%s)' % (slug, record['error'])

    # A model is fetched here, one at a time, so no two views fetch the same one at once.
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, getattr(args, 'jobs', 1))) as pool:
        drawing = []
        for spec in scenes:
            url, _is_url = resolve_model_url(spec, parthenon)
            drawing += [(spec.slug(camera), pool.submit(one, spec, camera, url)) for camera in spec.camera_ids()]
        for _slug, line in drawing:
            print(line.result(), flush=True)
    return [slug for slug, _line in drawing]


def _render_one(spec: gltf_demos.SceneSpec, camera: int | None, url: str | None, slug: str,
                out_dir: str, args: argparse.Namespace, provenance: dict[str, str]) -> str:
    """Draw one view and write its record; the line printed for it"""
    new_path = os.path.join(out_dir, slug + '.png')
    if url is None:
        renderregression.write_failure(out_dir, slug, {
            'scene': spec.name, 'error': 'model unavailable'})
        return '  ERROR %s (model unavailable)' % slug
    ok, stats = render_view(spec, camera, url, new_path, args.size,
                            args.frames, args.delay, getattr(args, 'backend', 'glfw'), getattr(args, 'api', None),
                            rays=bool(getattr(args, 'rays', False)))
    metadata = _view_metadata(spec, camera, url, args, provenance, stats)
    if not ok:
        metadata['error'] = stats.get('error', 'no render')
        renderregression.write_failure(out_dir, slug, metadata)
        return '  FAIL  %s (%s)' % (slug, metadata['error'])
    atomicfiles.write_text(os.path.join(out_dir, slug + '.json'), json.dumps(metadata, indent=2))
    return '  DREW  %s' % slug


def bless(out_dir: str, baseline_root: str, names: Sequence[str], api: str | None = None,
          rays: bool = False) -> int:
    """Make the renders in `out_dir` drawn with `api` the baselines of `api` under
    `baseline_root`, desktop GL's directory: every one, or those of the scenes
    `names` names; 1 where there were none. `rays` blesses the ray-traced view's.

    A render drawn with another API, or in the other of the raster and the
    ray-traced view, is left, so blessing one set of baselines never writes another's.
    """
    wanted = set(names)
    asked = api or 'gl'
    others: list[str] = []

    def chosen(slug: str, record: dict[str, Any]) -> bool:
        if wanted and record.get('scene', slug.split('__')[0]) not in wanted:
            return False
        if record.get('api', 'gl') != asked:
            others.append('%s (drawn on %s)' % (slug, record.get('api', 'gl')))
            return False
        if bool(record.get('rays', False)) != rays:
            others.append('%s (%s)' % (slug, 'ray traced' if record.get('rays') else 'not ray traced'))
            return False
        return True
    target = baseline_root_for(baseline_root, api, rays)
    promoted = renderregression.promote(out_dir, target, chosen)
    for slug in promoted:
        print('  BLESS %s' % slug)
    if others:
        print('Left %d render(s) not drawn on %s: %s' % (len(others), asked, ', '.join(others)))
    if not promoted:
        print('Nothing to bless in %s: render the scenes first' % out_dir)
        return 1
    print('%d baseline(s) in %s' % (len(promoted), target))
    return 0


def allowance_for(api: str | None, rays: bool = False) -> Callable[[dict[str, Any], str], renderregression.Allowance]:
    """What each row of a run drawn with `api`, ray traced with `rays`, is held to: the tolerance and the waiver
    `gltfconformance` gives its scene, as the conformance suite holds it"""
    def allowance(meta: dict[str, Any], slug: str) -> renderregression.Allowance:
        scene = meta.get('scene', slug.split('__')[0])
        return renderregression.Allowance(
            gltfconformance.tolerance_for(scene, api, slug), gltfconformance.waiver(scene, api, rays))
    return allowance


def upstream_for(meta: dict[str, Any], slug: str) -> str | None:
    """The upstream picture of a report's row: the one a scene of a content pack was
    published with, where the pack is installed, or a Khronos sample's screenshot"""
    spec = gltf_demos.scene_for(meta.get('scene', slug.split('__')[0]))
    if spec.pack is not None and spec.reference is not None:
        return viewer_source.installed_member(spec.in_pack(spec.reference))
    if not spec.upstream:
        return None
    return gltf.cache_reference_screenshot(spec.name)


def upstream_label_for(meta: dict[str, Any]) -> str:
    """What drew a row's upstream picture, heading its column"""
    return gltf_demos.scene_for(meta.get('scene', '')).reference_label or 'Khronos'


def build_report(out_dir: str, baseline_root: str, report_path: str, tolerance: float,
                 diff_threshold: int, drawn: list[str] | None = None, api: str | None = None,
                 say: Callable[[str], None] | None = None,
                 beside: tuple[str, str] | None = None, rays: bool = False) -> renderregression.ReportCounts:
    """Assemble the HTML report from whatever renders are present in ``out_dir``
    (each ``<slug>.json`` + ``<slug>.png``), diffed against the baseline, with the
    upstream picture of each scene (:func:`upstream_for`) beside it. Decoupled from
    rendering, so re-rendering one scene then rebuilding keeps every other row.
    Each row is held to the standing its scene has in the conformance suite
    (`gltfconformance`) for `api`, the graphics API the views were drawn with
    (None for desktop GL), and `say` is given its verdict line. `beside` is
    ``(label, directory)`` of other baselines shown and compared beside each row
    and never counted: desktop GL's, in a Vulkan run. Returns what the rows found,
    among `drawn` where given."""
    return renderregression.build_report(
        out_dir, baseline_root, report_path, tolerance, diff_threshold,
        title='glTF Demo Regression -- our reference vs new',
        upstream=upstream_for, drawn=drawn, upstream_label=upstream_label_for,
        allowance=allowance_for(api, rays), say=say, beside=beside, bless_command=bless_command(api, rays))


def renderer_of(args: argparse.Namespace) -> Callable[[], dict[str, str]]:
    """What names the device a run's renders are drawn on: the Vulkan device for a Vulkan run,
    the GL renderer on the run's window system for desktop GL"""
    if api_of(args) == 'vulkan':
        return renderregression.vulkan_device
    return lambda: renderregression.gl_renderer(args.backend)


def api_of(args: argparse.Namespace) -> str | None:
    """The graphics API a run's views are drawn with: Vulkan for the ray-traced view, else ``--api``"""
    return 'vulkan' if getattr(args, 'rays', False) else getattr(args, 'api', None)


def run(args: argparse.Namespace) -> int:
    api = args.api = api_of(args)
    rays = bool(getattr(args, 'rays', False))
    gl_root = args.baseline_root or default_baseline_root()
    baseline_root = baseline_root_for(gl_root, api, rays)
    out_dir = args.out_dir or default_out_dir()
    os.makedirs(out_dir, exist_ok=True)
    parthenon = args.parthenon or gltf_demos.find_parthenon()
    report = args.report or default_report_path()
    if getattr(args, 'bless', None) is not None:
        return bless(out_dir, gl_root, args.bless, api, rays)

    drawn = None
    if not getattr(args, 'report_only', False):
        provenance = renderregression.provenance(renderer_of(args))
        print('Baselines: %s' % baseline_root)
        print('Renders:   %s' % out_dir)
        print('Provenance: git %s, %s, %s' % (
            provenance['git'], provenance['rendered_at'],
            provenance.get('vulkan_device') or provenance.get('gl_renderer')))
        drawn = render_scenes(select_scenes(args.only, rays), out_dir, baseline_root,
                              parthenon, args, provenance)

    print('Verdicts against %s%s:' % (baseline_root, ' (drawn on %s)' % api if api else ''))
    beside = ('desktop GL', gl_root) if baseline_root != gl_root else None
    counts = build_report(out_dir, baseline_root, report, args.tolerance, args.diff_threshold,
                          drawn, api, print, beside, rays)
    return renderregression.exit_status(counts, report, baseline_root, getattr(args, 'first_run', False))


def build_parser(prog: str = 'oglc-gltf-regression') -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=prog, description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    renderregression.add_arguments(
        p, names='of the scene named PART',
        baselines='tests/reference_images/gltf_baseline or $OPENGLCONTEXT_GLTF_BASELINE; '
                  'a run with --api vulkan uses its vulkan folder',
        renders='tests/gltf_regression/renders', size=DEFAULT_SIZE, frames=DEFAULT_FRAMES,
        frames_help='frames drawn before the capture')
    p.add_argument('--parthenon', metavar='GLB',
                   help='path to a local Parthenon .glb (default: OPENGLCONTEXT_PARTHENON, else the parthenon directory beside the checkout)')
    p.add_argument('--api', choices=('gl', 'gles', 'webgpu', 'vulkan'), default=None,
                   help='the graphics API the views are drawn with (default: the viewer\'s own, desktop GL); '
                        'Vulkan has baselines of its own, and --bless with it writes those; gles and webgpu are '
                        'compared with desktop GL\'s, which --bless does not write from them')
    p.add_argument('--rays', action='store_true',
                   help='draw the ray-traced view on Vulkan: traced shadows, reflections and bounce light, and '
                        'glowing surfaces as lights, for the scenes that ask for it; its baselines are the '
                        'vulkan_rays folder')
    p.add_argument('--delay', type=float, default=DEFAULT_DELAY,
                   help='settle seconds before capture (default %.2f)' % DEFAULT_DELAY)
    p.add_argument('--jobs', type=int, default=DEFAULT_JOBS, metavar='N',
                   help='views drawn at a time, each in a process of its own (default %(default)s)')
    return p


def main(argv: list[str] | None = None) -> int:
    renderregression.print_any_name()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.rays and args.api == 'gl':
        parser.error('--rays draws on Vulkan; it cannot be drawn with --api gl')
    if args.rays and args.api in ('gles', 'webgpu'):
        parser.error('--rays draws on Vulkan; it cannot be drawn with --api %s' % args.api)
    if getattr(args, 'bless', None) is not None and args.api in ('gles', 'webgpu'):
        parser.error('%s is compared with desktop GL\'s baselines; bless those with --api gl' % args.api)
    if args.rays and getattr(args, 'bless', None) is None and not args.report_only:
        from OpenGLContext.testing import glcontext
        reason = glcontext.vulkan_unavailable(ray_tracing=True)
        if reason:
            # Without ray tracing each view would be drawn without it and reported as a regression.
            parser.error('--rays needs a device that traces rays: %s' % reason)
    return run(args)


if __name__ == '__main__':  # pragma: no cover - CLI entry point
    sys.exit(main())
