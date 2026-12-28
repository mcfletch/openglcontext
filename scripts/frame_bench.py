#! /usr/bin/env python
"""Frame CPU time, GPU time and per-stage costs of a streamed town and of a crowd, on GL and Vulkan, offscreen.

::

    python scripts/frame_bench.py town --town DIR            # every camera, API, size and ladder setting
    python scripts/frame_bench.py crowd                      # the crowd street at 0, 100, 200 and 400 figures
    python scripts/frame_bench.py all --town DIR --out run.jsonl
    python scripts/frame_bench.py town --town DIR --apis vulkan --sizes 3840x2160 --ladders pinned --cameras lane,ring --passes

    python scripts/frame_bench.py ablate --town DIR          # GL, 1080p, the fields camera, one setting changed a run

``--town DIR`` is a baked 3D Tiles town: a folder holding ``tileset.json`` and ``cameras.json``, which maps each camera's name to
``{"eye": [x, y, z], "target": [x, y, z]}``.  The cameras measured are ``lane``, ``ring``, ``fields``, ``wood`` and ``hearth``
(``--cameras``).  ``$OPENGLCONTEXT_BENCH_TOWN`` names the folder where ``--town`` is not given.

A measurement is one process: the scene settles for ``--settle`` seconds, then ``--seconds`` of frames are timed, and the process
exits.  Each case is measured at the sizes ``--sizes`` names (``1920x1080`` and ``3840x2160``), on the APIs ``--apis`` names (``gl``
and ``vulkan``) and with the quality ladder pinned or free (``--ladders``).  Pinned is ``OPENGLCONTEXT_QUALITY_TARGET_MS=100``: the
ladder keeps the full render scale and the full options.  Free leaves the target at its default of 15 ms, so the ladder lowers the render
scale and the options to hold it; the rung and the render scale reached are in the report.  The scene is drawn with the settings of the
hero town's slice view (volumetric fog, weather, bloom, ray occlusion, screen-space reflections, temporal upscaling from half the size).

What a row reports, milliseconds a frame (the median of the frames timed unless it says otherwise):

``frame``
    the time between frames.  On Vulkan the device runs frames while the next is recorded, so it is the larger of the CPU and
    GPU times and what a player sees.  On GL it is ``OnDraw`` plus the wait for the GPU, since an offscreen GL context has no swap to
    pace it and each frame ends in ``glFinish``.
``cpu``
    the CPU time of the process a frame, all threads.
``draw``
    the time ``Context.OnDraw`` holds the main thread.
``gpu``
    the GPU time of a frame between its first and last command: a timestamp pair across the frame's commands.
``bound``
    the larger of ``cpu`` and ``gpu``, the frame time a pipelined run reaches.  60 frames a second needs it under 16.6.

Under the table, each camera lists the main-thread time of the stages of a frame (``stages``), which are inclusive and overlap:
``prepare`` contains ``prepare_part``.  ``--passes`` repeats each case once more with a GPU timestamp pair around each pass and prints
the passes by time: on Vulkan every screen-space, compute and encode pass; on GL each stage that the CPU stage list names.  The
stamps add to the GPU time, so those runs are not the ``gpu`` of the table.  A driver that holds commands until a batch is full (NVIDIA on
Windows) executes a stamp when its batch is sent, so a stage that issues no GPU work reads as the CPU time until the next batch;
``FRAME_BENCH_STAMP_SYNC=flush`` sends the commands after each stamp and ``finish`` also waits for the GPU at each stage boundary
(the ``stamps-flush`` and ``stamps-finish`` ablations set them), which turns the spans into each stage's own GPU time.  The
``rasterizer-discard`` ablation makes the opaque draws with fragments discarded, so a frame that stays as long is bound by the CPU.

Every timed run holds the lock ``--lock`` names (``/tmp/gpu.lock`` where there is one), so two measurements on a machine never overlap,
and waits up to ``--busy-wait`` seconds for the GPU to read idle (``gpu_busy_percent`` of a Linux AMD card, ``nvidia-smi``), recording what
it read.  Nothing here opens a window: Vulkan runs on the offscreen window system and GL on EGL (Linux) or a WGL pbuffer (Windows).

The crowd is ``tests/helpers/_crowd_street_harness.py``: 120 m of lamp-lit street with a population of animated figures.  ``crowd`` runs it
for each of ``--figures`` on each API, size and ladder setting with the same slice settings, and reports the harness's numbers.

``ablate`` measures one camera (``--cameras``, ``fields`` by default) with the slice settings and then once more for each of the
changes in :data:`ABLATIONS` (``--ablations`` names some of them), on ``--apis`` (``gl``) at ``--sizes`` (``1920x1080``) with the ladder
pinned.  Each change is one environment variable or two; the table gives every variant's GPU time and its difference from ``baseline``,
which says where a frame's time is.

``scene`` measures the glTF research scenes (``--scenes``) with the scene probe grid off and on (``--grids``), or any glTF file: ``--model
FILE`` draws it with ``--view-args`` as its ``oglc-view`` arguments, such as ``--view-args="--no-cameras --eye 1,2,3 --look-at 4,5,6"``.  A model with
no camera is recentred on the scene's centre by ``--no-cameras``, and ``--eye`` and ``--look-at`` are then measured from that centre.  A model's
row is named by its file.

``--out FILE`` appends one JSON object a measurement.  ``--list`` prints the measurements a command would make and exits.
"""
from __future__ import annotations

import argparse
import contextlib
import cProfile
import dataclasses
import functools
import hashlib
import itertools
import json
import os
import re
import shlex
import platform
import shutil
import statistics
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Optional

from OpenGLContext import atomicfiles

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchlib import percentile  # noqa: E402 found beside this script

#: The marker the worker's report line starts with.
REPORT = 'FRAMEBENCH '
CAMERAS = ('lane', 'ring', 'fields', 'wood', 'hearth')
SIZES = ('1920x1080', '3840x2160')
APIS = ('gl', 'vulkan')
FIGURES = (0, 100, 200, 400)
#: The quality target, in milliseconds, of a pinned ladder: far above any frame time, so the ladder never gives anything up.
PINNED_TARGET = '100'
LADDERS = ('pinned', 'free')
#: The settings of the hero town's slice view that the engine reads; a GL context takes the ones it has.
SLICE = {
    'OPENGLCONTEXT_VOLUMETRIC_FOG': '1', 'OPENGLCONTEXT_WEATHER': '1', 'OPENGLCONTEXT_BLOOM': '1', 'OPENGLCONTEXT_AO': 'rays',
    'OPENGLCONTEXT_TAA': 'taau', 'OPENGLCONTEXT_RENDER_SCALE': '0.5', 'OPENGLCONTEXT_REFLECTIONS': 'screen', 'OPENGLCONTEXT_QUALITY_ADAPT': 'settings',
}
#: The names, as patterns, of the hero town's ground and vegetation shapes: the lit draws of a shape whose name matches are not made.
GROUND = r'^joined:(ground_|headland|crop_|forest_floor|yard_mud|dirt|mud|meadow|hero_flank|grass$)'
VEGETATION = r'^joined:(hero_(oak|spruce|sugar_maple|red_maple|grass)|blade_|hay|clump_|hedge)'
#: The changes ``ablate`` makes to the slice settings, one a run: the environment variables each sets.  A light cap of ``n`` shades a surface by the
#: ``n`` lights the engine keeps; a ``debug-`` view stops the lit shader after the term it names.
ABLATIONS: dict[str, dict[str, str]] = {
    'baseline': {},
    'lights-1': {'OPENGLCONTEXT_MAXIMUM_LIGHTS': '1'},
    'lights-4': {'OPENGLCONTEXT_MAXIMUM_LIGHTS': '4'},
    'lights-10': {'OPENGLCONTEXT_MAXIMUM_LIGHTS': '10'},
    'no-shadows': {'OPENGLCONTEXT_SHADOWS': '0'},
    'no-ibl': {'OPENGLCONTEXT_IBL': 'off'},
    'no-bloom': {'OPENGLCONTEXT_BLOOM': '0'},
    'no-fog': {'OPENGLCONTEXT_VOLUMETRIC_FOG': '0'},
    'no-weather': {'OPENGLCONTEXT_WEATHER': '0'},
    'no-ssr': {'OPENGLCONTEXT_REFLECTIONS': 'off'},
    'no-taau': {'OPENGLCONTEXT_TAA': 'off', 'OPENGLCONTEXT_RENDER_SCALE': '1'},
    'no-probe-grid': {'OPENGLCONTEXT_PROBE_GRID': '0', 'OPENGLCONTEXT_SCENE_PROBE_GRID': '0'},
    'no-oit': {'OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY': '0'},
    'no-transmission': {'OPENGLCONTEXT_TRANSMISSION': 'off'},
    'no-multisample': {'OPENGLCONTEXT_MULTISAMPLING': '0'},
    'prepass': {'OPENGLCONTEXT_DEPTH_PREPASS': '1'},
    'prepass-auto': {'OPENGLCONTEXT_DEPTH_PREPASS': 'auto'},
    'vertex-lit-cutouts': {'OPENGLCONTEXT_VERTEX_LIGHTING': 'cutouts'},
    'vertex-lit-all': {'OPENGLCONTEXT_VERTEX_LIGHTING': 'all'},
    'prepass-no-cutouts': {'OPENGLCONTEXT_DEPTH_PREPASS': 'opaque'},
    'opaque-depth-copy': {'OPENGLCONTEXT_OPAQUE_DEPTH_BLIT': '0'},
    'lod-bias+2': {'OPENGLCONTEXT_TEXTURE_LOD_BIAS': '2'},
    'white-textures': {'FRAME_BENCH_WHITE_TEXTURES': '1'},
    'flat-shader': {'FRAME_BENCH_FLAT_SHADER': '1'},
    'no-discard': {'FRAME_BENCH_NO_DISCARD': '1'},
    'no-normal-map': {'FRAME_BENCH_NO_MAPS': 'hasNormal'},
    'no-metal-rough-map': {'FRAME_BENCH_NO_MAPS': 'hasMetallicRoughness'},
    'no-occlusion-map': {'FRAME_BENCH_NO_MAPS': 'hasOcclusion'},
    'no-emissive-map': {'FRAME_BENCH_NO_MAPS': 'hasEmissive'},
    'no-pbr-maps': {'FRAME_BENCH_NO_MAPS': 'hasNormal,hasMetallicRoughness,hasOcclusion,hasEmissive'},
    'hide-ground': {'FRAME_BENCH_HIDE': GROUND},
    'hide-vegetation': {'FRAME_BENCH_HIDE': VEGETATION},
    'hide-ground-vegetation': {'FRAME_BENCH_HIDE': GROUND + '|' + VEGETATION},
    'hide-sky': {'FRAME_BENCH_HIDE_SKY': '1'},
    'features-all': {'OPENGLCONTEXT_SHADER_FEATURES': 'all'},
    'end-normal': {'FRAME_BENCH_SHADER_EDITS': 'end-normal'},
    'no-shadow-reads': {'FRAME_BENCH_SHADER_EDITS': 'no-shadow-reads'},
    'eager-shadows': {'OPENGLCONTEXT_SHADOW_READS': 'eager'},
    'lazy-shadows': {'OPENGLCONTEXT_SHADOW_READS': 'lazy'},
    'end-lights': {'FRAME_BENCH_SHADER_EDITS': 'end-lights'},
    'end-ambient': {'FRAME_BENCH_SHADER_EDITS': 'end-ambient'},
    'end-compose': {'FRAME_BENCH_SHADER_EDITS': 'end-compose'},
    'lights-walk': {'FRAME_BENCH_SHADER_EDITS': 'lights-walk'},
    'shadow-1tap': {'FRAME_BENCH_SHADER_EDITS': 'shadow-1tap'},
    'shadow-cascade-0': {'FRAME_BENCH_SHADER_EDITS': 'shadow-cascade-0'},
    'no-ripple': {'FRAME_BENCH_SHADER_EDITS': 'no-ripple'},
    'material-direct': {'FRAME_BENCH_SHADER_EDITS': 'material-direct'},
    'const-hdr': {'FRAME_BENCH_SHADER_EDITS': 'const-hdr'},
    'early-shadows': {'FRAME_BENCH_SHADER_EDITS': 'early-shadows'},
    'const-modes': {'FRAME_BENCH_SHADER_EDITS': 'const-modes'},
    'const-lightmap': {'FRAME_BENCH_SHADER_EDITS': 'const-lightmap'},
    'no-zone-probes': {'FRAME_BENCH_SHADER_EDITS': 'no-zone-probes'},
    'const-all': {'FRAME_BENCH_SHADER_EDITS': 'const-modes,const-lightmap,no-ripple'},
    'pcf-loop': {'FRAME_BENCH_SHADER_EDITS': 'pcf-loop'},
    'shadow-unrolled': {'FRAME_BENCH_SHADER_EDITS': 'shadow-unrolled'},
    'debug-albedo': {'OPENGLCONTEXT_DEBUG_VIEW': 'albedo'},
    'debug-direct': {'OPENGLCONTEXT_DEBUG_VIEW': 'direct-diffuse'},
    'debug-ambient': {'OPENGLCONTEXT_DEBUG_VIEW': 'ambient-diffuse'},
    'pipeline-2': {'FRAME_BENCH_GL_PIPELINE': '2'},
    'pipeline-3': {'FRAME_BENCH_GL_PIPELINE': '3'},
    'stamps-flush': {'FRAME_BENCH_STAMP_SYNC': 'flush'},
    'stamps-finish': {'FRAME_BENCH_STAMP_SYNC': 'finish'},
    'rasterizer-discard': {'FRAME_BENCH_RASTERIZER_DISCARD': '1'},
    'bare': {'OPENGLCONTEXT_MAXIMUM_LIGHTS': '1', 'OPENGLCONTEXT_SHADOWS': '0', 'OPENGLCONTEXT_IBL': 'off', 'OPENGLCONTEXT_BLOOM': '0',
             'OPENGLCONTEXT_VOLUMETRIC_FOG': '0', 'OPENGLCONTEXT_WEATHER': '0', 'OPENGLCONTEXT_REFLECTIONS': 'off', 'OPENGLCONTEXT_TAA': 'off',
             'OPENGLCONTEXT_RENDER_SCALE': '1', 'OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY': '0'},
}
#: The methods of the GL pass whose inclusive main-thread time a frame reports.
GL_STAGES = (
    'OpenGLContext.passes._flat:FlatPass.renderFrameShadows', 'OpenGLContext.passes._flat:FlatPass.renderViewShader',
    'OpenGLContext.passes._flat:FlatPass.shaderRenderOpaque', 'OpenGLContext.passes._flat:FlatPass.shaderRenderTransparent',
    'OpenGLContext.passes._flat:FlatPass.gatherPaths', 'OpenGLContext.passes._flat:FlatPass.setupViewLighting',
    'OpenGLContext.passes._flat:FlatPass.setupShaderLights', 'OpenGLContext.passes.volumepass:VolumePassMixin.opaqueDepth',
    'OpenGLContext.passes._flat:FlatPass.renderZoneProbes', 'OpenGLContext.passes._flat:FlatPass.renderGeneratedTextures',
    'OpenGLContext.passes._flat:FlatPass.renderReflections', 'OpenGLContext.passes._flat:FlatPass.endTemporalDraw',
    'OpenGLContext.passes._flat:FlatPass.finishViews', 'OpenGLContext.passes._flat:FlatPass._end_bloom',
    'OpenGLContext.passes._flat:FlatPass.applyScreenSpace', 'OpenGLContext.passes._flat:FlatPass.shaderRenderTransmissive',
    # The calls between the stages above, stamped so that the stretches no stamp covers (``gap`` rows) name less of the frame.
    'OpenGLContext.passes._flat:FlatPass.prepareViews', 'OpenGLContext.passes._flat:FlatPass.clearUncovered',
    'OpenGLContext.passes._flat:FlatPass.iblPrepare', 'OpenGLContext.passes._flat:FlatPass.beginTemporalDraw',
    'OpenGLContext.passes._flat:FlatPass.beginMotion', 'OpenGLContext.passes._flat:FlatPass._drawBackground',
    'OpenGLContext.passes._flat:FlatPass.renderShared', 'OpenGLContext.passes._flat:FlatPass.selectRenderViews',
    'OpenGLContext.passes._flat:FlatPass.submitAsyncPicks', 'OpenGLContext.passes._flat:FlatPass.processPickEventsFromBuffer',
)
#: Calls before ``prepareViews`` that the CPU stage list also times on GL (they are not stamped on the GPU): the event cascade, making the context current and the setup of the lit programs.
GL_PRELUDE_STAGES = (
    'OpenGLContext.context:Context.DoEventCascade', 'OpenGLContext.context:Context.setCurrent', 'OpenGLContext.context:Context.getPickEvents',
    'OpenGLContext.passes._flat:FlatPass.prepareLightClusters', 'OpenGLContext.passes.flatcore:FlatPass.prepareShadowReads',
)
#: The CPU stage that holds the time from the start of ``OnDraw`` to the call of ``prepareViews``.
LEAD_STAGE = 'frame start > prepareViews'
#: The same for the Vulkan device pass.
VULKAN_STAGES = (
    'OpenGLContext.passes.device.devicepass:DevicePass.draw_frame', 'OpenGLContext.passes.device.devicepass:DevicePass.prepare',
    'OpenGLContext.passes.device.devicepass:DevicePass.prepare_part', 'OpenGLContext.passes.device.devicepass:DevicePass.level_walk',
    'OpenGLContext.passes.device.shadowstage:DeviceShadows.plan_shadows', 'OpenGLContext.passes.device.shapestage:DeviceShapes.shape_draws',
    'OpenGLContext.passes.device.nodestage:DeviceNodes.node_draws', 'OpenGLContext.passes.device.shapestage:DeviceShapes.collapse',
    'OpenGLContext.passes.device.devicepass:DevicePass.upload_rays', 'OpenGLContext.passes.device.devicepass:DevicePass.encode_prepass',
    'OpenGLContext.passes.device.devicepass:DevicePass.encode_lit_gbuffer', 'OpenGLContext.passes.device.screenstage:DeviceScreen.encode_screen_space',
    'OpenGLContext.passes.device.screenstage:DeviceScreen.encode_fog', 'OpenGLContext.passes.device.bloomstage:DeviceBloom.encode_bloom',
)
#: The most draws of a frame that ``--draws`` stamps.
DRAW_STAMPS = 4096

#: The GL query targets that count what a draw ran and kept: fragment shader invocations (``GL_ARB_pipeline_statistics_query``, core in 4.6) and samples that passed the depth test.
FRAGMENT_INVOCATIONS, SAMPLES_PASSED = 0x82F4, 0x8914
#: The Vulkan pass's encoders that record whole passes, which ``--passes`` stamps.
VULKAN_ENCODERS = (
    'devicepass:DevicePass.encode_prepass', 'devicepass:DevicePass.encode_lit_gbuffer', 'screenstage:DeviceScreen.encode_gbuffer',
    'motionstage:DeviceMotion.encode_motion', 'screenstage:DeviceScreen.encode_fog', 'screenstage:DeviceScreen.encode_water',
    'bloomstage:DeviceBloom.encode_bloom',
)


@dataclasses.dataclass(frozen=True)
class Case:
    """One measurement: what is drawn, on which API, at what size, with the ladder pinned or free."""

    kind: str
    api: str
    size: str
    ladder: str
    #: The camera's name for a town, the figure count for a crowd.
    subject: str
    passes: bool = False
    #: Whether each draw of the lit pass is timed by a GPU timestamp pair (GL only).
    draws: bool = False
    #: For a scene, whether the engine's scene probe grid is ``off``, ``on`` or ``tetra`` (on, with four probes a lookup); for an ablation, the
    #: name in :data:`ABLATIONS`; else empty.
    variant: str = ''

    def label(self) -> str:
        return '%s %s %s %s %s%s%s' % (self.kind, self.api, self.size, self.ladder, self.subject, '/' + self.variant if self.variant else '',
                                       (' passes' if self.passes else '') + (' draws' if self.draws else ''))

    @property
    def name(self) -> str:
        """What a table row calls the case: the subject, and the grid variant of a scene."""
        subject = os.path.basename(self.subject) if is_model_path(self.subject) else self.subject
        return subject + ('/' + self.variant if self.variant else '')


def is_model_path(subject: str) -> bool:
    """Whether a scene subject names a glTF file, rather than one of the research scenes."""
    return subject.lower().endswith(('.glb', '.gltf'))


def matrix(kind: str, *, apis: Sequence[str], sizes: Sequence[str], ladders: Sequence[str], subjects: Sequence[str], passes: bool = False,
           variants: Sequence[str] = ('',), draws: bool = False) -> list[Case]:
    """The cases of a run: one for each API, size, ladder setting and subject, and a second with ``passes`` for each where it asks.

    ``draws`` adds one more for each GL case, with a GPU timestamp pair around each draw of the lit pass.

    A ``variant`` (the scene probe grid's setting) applies to the GL cases only: the Vulkan device pass has no scene grid, so its cases have none.
    The order keeps what is compared together side by side: the APIs of a size and ladder setting are consecutive, and so are the
    subjects of an API, so one table of a size and a ladder setting is printed whole before the next.
    """
    cases: list[Case] = []
    for size, ladder, api in itertools.product(sizes, ladders, apis):
        for subject, variant in itertools.product(subjects, variants if api == 'gl' else ('',)):
            cases.append(Case(kind, api, size, ladder, str(subject), variant=variant))
            if passes:
                cases.append(Case(kind, api, size, ladder, str(subject), passes=True, variant=variant))
            if draws and api == 'gl':
                cases.append(Case(kind, api, size, ladder, str(subject), draws=True, variant=variant))
    return cases


class Stillness:
    """Whether a value has stayed the same for ``frames`` frames in a row."""

    def __init__(self, frames: int) -> None:
        self.frames = frames
        self._value: Any = object()
        self._run = 0

    def note(self, value: Any) -> bool:
        """Take the value of a frame; whether it has now been the same for ``frames`` frames after the first."""
        if value == self._value:
            self._run += 1
        else:
            self._value, self._run = value, 0
        return self._run >= self.frames


def parse_size(text: str) -> tuple[int, int]:
    """``(width, height)`` of a size written ``WIDTHxHEIGHT``."""
    width, _, height = text.partition('x')
    if not (width.isdigit() and height.isdigit() and int(width) > 0 and int(height) > 0):
        raise ValueError('a size is WIDTHxHEIGHT in pixels, not %r' % text)
    return int(width), int(height)


def child_environment(base: Mapping[str, str], api: str, ladder: str, system: str) -> dict[str, str]:
    """The environment a measuring process runs in.

    The slice settings are defaults a variable already in ``base`` outranks.  A pinned ladder sets the quality target to ``PINNED_TARGET``,
    a free one removes whatever ``base`` holds, so the target is the default.  Linux gives GL the EGL window system on no display, and
    Windows the WGL pbuffer; Vulkan draws on its own offscreen window system on both.
    """
    if api not in APIS:
        raise ValueError('the APIs are %s, not %r' % (', '.join(APIS), api))
    if ladder not in LADDERS:
        raise ValueError('the ladder settings are %s, not %r' % (', '.join(LADDERS), ladder))
    environment = {**SLICE, **base}
    environment['OPENGLCONTEXT_API'] = api
    if ladder == 'pinned':
        environment['OPENGLCONTEXT_QUALITY_TARGET_MS'] = PINNED_TARGET
    else:
        environment.pop('OPENGLCONTEXT_QUALITY_TARGET_MS', None)
    environment['OPENGLCONTEXT_TEST_WINDOWING'] = 'offscreen'
    if api == 'gl' and system == 'linux':
        environment.update({'EGL_PLATFORM': 'surfaceless', 'PYOPENGL_PLATFORM': 'egl', 'OPENGLCONTEXT_BACKEND': 'egl'})
    else:
        environment['OPENGLCONTEXT_BACKEND'] = 'offscreen'
    if system == 'linux':
        environment.pop('WAYLAND_DISPLAY', None)
        environment.pop('DISPLAY', None)
    return environment


def summarise(*, frames: Sequence[float], draws: Sequence[float], cpu_seconds: float, gpu: Sequence[float]) -> dict[str, Any]:
    """The report's numbers from the timed frames.

    ``frames`` are the intervals between frames and ``draws`` the time each ``OnDraw`` held the main thread, in milliseconds;
    ``cpu_seconds`` is the process CPU time over all of ``frames``; ``gpu`` are the GPU milliseconds of each frame read.
    """
    if not frames:
        raise ValueError('no frames were timed')
    ordered = sorted(frames)
    cpu = cpu_seconds * 1000.0 / len(frames)
    summary: dict[str, Any] = {
        'frames': len(frames), 'frame_ms': round(statistics.median(frames), 2), 'frame_p95_ms': round(percentile(ordered, 95), 2),
        'frame_max_ms': round(ordered[-1], 2), 'draw_ms': round(statistics.median(draws), 2), 'cpu_ms': round(cpu, 2),
        'slow_frames': sum(1 for each in frames if each > 2.0 * statistics.median(frames)),
    }
    if gpu:
        summary['gpu_ms'] = round(statistics.median(gpu), 2)
        summary['gpu_p95_ms'] = round(percentile(sorted(gpu), 95), 2)
        summary['gpu_readings'] = len(gpu)
        summary['bound_ms'] = round(max(cpu, summary['gpu_ms']), 2)
    return summary


def stage_medians(rows: Sequence[Mapping[str, tuple[float, int]]]) -> dict[str, tuple[float, float]]:
    """``{stage: (median milliseconds a frame, median calls a frame)}`` from each frame's ``{stage: (seconds, calls)}``."""
    names = sorted({name for row in rows for name in row})
    return {name: (round(statistics.median(row.get(name, (0.0, 0))[0] for row in rows) * 1000.0, 3),
                   statistics.median(row.get(name, (0.0, 0))[1] for row in rows)) for name in names}


def gpu_busy(read: Optional[Any] = None) -> Optional[float]:
    """How busy the GPU reads in per cent, the highest of the cards that say; None where nothing says.

    ``read`` replaces the readers for a test: a callable returning the list of readings.
    """
    readings = read() if read is not None else _busy_readings()
    return max(readings) if readings else None


def _busy_readings() -> list[float]:
    found: list[float] = []
    for path in sorted(Path('/sys/class/drm').glob('card*/device/gpu_busy_percent')) if sys.platform.startswith('linux') else []:
        with contextlib.suppress(OSError, ValueError):
            found.append(float(path.read_text().strip()))
    if not found and shutil.which('nvidia-smi'):
        with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
            text = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu', '--format=csv,noheader,nounits'],
                                  capture_output=True, text=True, timeout=20, check=False).stdout
            found.extend(float(line) for line in text.split() if line.strip())
    return found


def quiet_gpu(wait: float, limit: float = 5.0, *, read: Optional[Any] = None, sleep: Any = time.sleep, clock: Any = time.monotonic) -> Optional[float]:
    """Wait up to ``wait`` seconds for :func:`gpu_busy` to read ``limit`` per cent or less; the last reading (None where there is none)."""
    deadline = clock() + wait
    busy = gpu_busy(read)
    while busy is not None and busy > limit and clock() < deadline:
        sleep(2.0)
        busy = gpu_busy(read)
    return busy


@contextlib.contextmanager
def held(path: Optional[str]) -> Iterator[None]:
    """Hold the advisory lock on the file ``path`` (created if missing) for the block; no lock where ``path`` is None or the platform has none."""
    if not path:
        yield
        return
    try:
        import fcntl
    except ImportError:
        yield
        return
    with open(path, 'a+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def table(rows: Iterable[Mapping[str, Any]]) -> str:
    """The rows of one size and ladder setting as text: a line each, the cameras (or figure counts) by API."""
    lines = ['%-8s %-7s %7s %7s %7s %7s %7s %7s  %s' % ('subject', 'api', 'frame', 'cpu', 'draw', 'gpu', 'gpu p95', 'bound', 'drawn')]
    for row in rows:
        drawn = ', '.join('%s %s' % (name, row[name]) for name in ('shapes', 'draws', 'rung', 'fill_s', 'capture_ms') if row.get(name) is not None)
        lines.append('%-8s %-7s %s  %s' % (row['subject'], row['api'], ' '.join(cell(row, key) for key in
                                                                                ('frame_ms', 'cpu_ms', 'draw_ms', 'gpu_ms', 'gpu_p95_ms', 'bound_ms')), drawn))
    return '\n'.join(lines)


def ablation_table(rows: Iterable[Mapping[str, Any]]) -> str:
    """The rows of one camera on one API as text: a line for each change, its GPU time and the difference from the first row, the baseline."""
    ordered = list(rows)
    base = next((row['gpu_ms'] for row in ordered if row.get('gpu_ms') is not None), None)
    lines = ['%-24s %7s %7s %7s %7s %9s %6s' % ('variant', 'frame', 'cpu', 'gpu', 'gpu p95', 'gpu diff', '')]
    for row in ordered:
        gpu = row.get('gpu_ms')
        if gpu is None or base is None:
            difference, share = '%9s' % '-', '-'
        else:
            difference, share = '%+9.1f' % (gpu - base), '%+.0f%%' % (100.0 * (gpu - base) / base) if base else '-'
        lines.append('%-24s %s %s %s %s %s %6s' % (row['subject'], *(cell(row, key) for key in ('frame_ms', 'cpu_ms', 'gpu_ms', 'gpu_p95_ms')), difference, share))
    return '\n'.join(lines)


def cell(row: Mapping[str, Any], key: str) -> str:
    """A millisecond figure of ``row`` in seven columns, a dash where the row has none."""
    return '%7.1f' % row[key] if row.get(key) is not None else '%7s' % '-'


def profile_lines(profiler: Any, limit: int, frames: int) -> list[str]:
    """The ``limit`` functions that held the main thread longest in ``profiler``'s frames, as ``milliseconds a frame, calls a frame, name``.

    The time is the function's own, and the profiler's cost is in every figure, so the rows say where the time went and not what it came to.
    """
    import pstats
    stats = pstats.Stats(profiler)
    if dump := os.environ.get('FRAME_BENCH_PROFILE_DUMP'):
        stats.dump_stats(dump)  # the whole table, for pstats' callers and cumulative views
    rows = sorted(stats.stats.items(), key=lambda item: -item[1][2])[:limit]  # type: ignore[attr-defined]  # pstats' table is not in its stubs
    count = max(frames, 1)
    return ['%8.3f ms %7.1f calls  %s:%d %s' % (values[2] * 1000.0 / count, values[0] / count, os.path.basename(key[0]), key[1], key[2])
            for key, values in rows]


def stage_lines(report: Mapping[str, Any], limit: int = 12) -> list[str]:
    """The ``stages`` of a report, the largest first, one line each."""
    stages = report.get('stages') or {}
    ordered = sorted(stages.items(), key=lambda item: -item[1][0])
    found = ['    %-34s %8.2f ms  x %.1f' % (name, milliseconds, calls) for name, (milliseconds, calls) in ordered[:limit]]
    return found + (['    profile: milliseconds and calls a frame, own time'] + ['      ' + line for line in report['cpu_profile']] if report.get('cpu_profile') else [])


def pass_lines(report: Mapping[str, Any], limit: int = 14) -> list[str]:
    """The ``gpu_passes`` of a report, the largest first, one line each.

    An ``encode_`` row on Vulkan and a stage on GL include the passes it records, so the rows do not add up to the frame.
    """
    found = report.get('gpu_passes') or {}
    ordered = sorted(found.items(), key=lambda item: -item[1])
    return ['    %-90s %7.3f ms' % (name[:90], milliseconds) for name, milliseconds in ordered[:limit]]


def screen_share(corners: Any, modelview: Any, projection: Any) -> float:
    """The share of the screen that the box with ``corners`` (eight points of 3, in the object's space) covers, 0 to 1.

    The matrices are row-vector matrices, as the engine keeps them.  The box is bounded by its projection, clipped to the screen; a box with a
    corner behind the eye is taken to cover the screen.
    """
    import numpy as np
    points = np.asarray(corners, dtype='d').reshape(-1, 3)
    homogeneous = np.concatenate([points, np.ones((len(points), 1))], axis=1)
    clip = homogeneous @ np.asarray(modelview, dtype='d') @ np.asarray(projection, dtype='d')
    front = clip[:, 3] > 1e-9
    kept = [clip[i] for i in range(len(clip)) if front[i]]
    for a, b in itertools.combinations(range(len(clip)), 2):
        # An edge of the box joins corners that differ in one coordinate only; where one end is in front of the eye and one behind, its end at the eye's plane stays.
        if front[a] != front[b] and np.count_nonzero(points[a] != points[b]) == 1:
            t = (1e-9 - clip[a, 3]) / (clip[b, 3] - clip[a, 3])
            kept.append(clip[a] + t * (clip[b] - clip[a]))
    if not kept:
        return 0.0
    clip = np.array(kept)
    clip[:, 3] = np.maximum(clip[:, 3], 1e-6)
    ndc = clip[:, :2] / clip[:, 3:4]
    low, high = np.clip(ndc.min(axis=0), -1.0, 1.0), np.clip(ndc.max(axis=0), -1.0, 1.0)
    return float(max(0.0, high[0] - low[0]) * max(0.0, high[1] - low[1]) / 4.0)


def texture_mib(sizes: Iterable[Optional[tuple[int, int]]]) -> float:
    """The memory in MiB of the textures of ``sizes`` (width and height in texels, None for a texture with no image), as four bytes a texel and a chain of mip levels."""
    return round(sum(w * h for w, h in (each for each in sizes if each)) * 4 * 4 / 3 / 2**20, 1)


def rank_draws(samples: Mapping[Any, Sequence[float]], info: Mapping[Any, Mapping[str, Any]], top: int = 15,
               counts: Optional[Mapping[Any, Sequence[tuple[int, int]]]] = None, pixels: int = 0) -> dict[str, Any]:
    """The draws with the largest median GPU time: ``{'top': [...], 'draws': n, 'total_ms': sum of medians}``.

    ``samples`` has each draw's milliseconds in each frame it was drawn in, ``info`` what is known of the draw (its ``name``, ``material``,
    ``triangles``, ``share`` of the screen and ``program``); each row of ``top`` is that with ``ms`` and ``frames`` added.  ``counts`` has each
    draw's fragment shader invocations and samples that passed the depth test in each frame; a row then has the median ``fragments`` and
    ``passed``, ``ns_per_fragment``, and, where ``pixels`` is the frame's, ``screens``: the fragments run in screens' worth of pixels.
    """
    import numpy as np
    medians = {key: float(np.median(values)) for key, values in samples.items() if len(values)}
    ordered = sorted(medians, key=lambda key: -medians[key])
    rows = []
    for key in ordered[:top]:
        row = {**info.get(key, {}), 'ms': round(medians[key], 3), 'frames': len(samples[key])}
        found = (counts or {}).get(key)
        if found:
            row['fragments'] = int(np.median([ran for ran, _kept in found]))
            row['passed'] = int(np.median([kept for _ran, kept in found]))
            if pixels:
                row['screens'] = round(row['fragments'] / pixels, 2)
            if row['fragments']:
                row['ns_per_fragment'] = round(row['ms'] * 1e6 / row['fragments'], 1)
        rows.append(row)
    return {'top': rows, 'draws': len(medians), 'total_ms': round(sum(medians.values()), 3)}


def draw_lines(report: Mapping[str, Any]) -> list[str]:
    """The ``gpu_draws`` of a report as text: the largest draws, one line each, with what the lit pass took in all."""
    found = report.get('gpu_draws')
    if not found:
        return []
    lines = ['  %d draws, %.1f ms of GPU in them; the lit pass %.1f ms, the frame %.1f ms' % (found['draws'], found['total_ms'], found.get('opaque_ms') or 0.0,
                                                                                               report.get('gpu_ms') or 0.0),
             '  %7s %7s %-10s %6s %8s %7s %6s %4s %6s  %-30s %s' % ('ms', 'tris', 'kind', 'screen', 'frags', 'screens', 'ns/frag', 'maps', 'MiB', 'shape', 'program')]
    for row in found['top']:
        lines.append('  %7.3f %7s %-10s %5.1f%% %8s %7s %6s %4s %6s  %-30s %s' % (
            row['ms'], row.get('triangles', '-'), row.get('kind', '-'), 100.0 * row.get('share', 0.0), row.get('fragments', '-'), row.get('screens', '-'),
            row.get('ns_per_fragment', '-'), row.get('maps', '-'), row.get('map_mib', '-'), str(row.get('name', '-'))[:30], row.get('program', '-')))
    return lines


# ---------------------------------------------------------------------------------------------------------------------------------
# The parent: one process a measurement.

def worker_command(case: Case, options: argparse.Namespace) -> list[str]:
    """The command line of the process that measures ``case``."""
    here = os.path.abspath(__file__)
    if case.kind == 'crowd':
        harness = os.path.join(os.path.dirname(os.path.dirname(here)), 'tests', 'helpers', '_crowd_street_harness.py')
        return [sys.executable, harness, case.api, case.subject, str(options.crowd_frames), 'size=' + case.size, 'slice=1', 'ladder=1',
                'lamps=%d' % options.lamps]
    spec = {'kind': 'town' if case.kind == 'ablate' else case.kind, 'town': options.town, 'camera': case.subject, 'size': case.size, 'api': case.api, 'settle': options.settle,
            'seconds': options.seconds, 'minimum': options.min_frames, 'passes': case.passes, 'draws': case.draws, 'top': options.top, 'variant': case.variant,
            'fill': options.fill if case.kind == 'scene' else 0.0, 'quiet': options.quiet_frames,
            'view_args': shlex.split(options.view_args)}
    return [sys.executable, here, '--worker', json.dumps(spec)]


def run_case(case: Case, options: argparse.Namespace) -> dict[str, Any]:
    """Measure ``case`` in a process of its own, holding the lock; its report, or ``{'error': text}``."""
    environment = child_environment(os.environ, case.api, case.ladder, 'linux' if sys.platform.startswith('linux') else sys.platform)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # The checkout this script is in is the last on the path, so a PYTHONPATH naming another engine checkout measures that one.
    environment['PYTHONPATH'] = os.pathsep.join(filter(None, [environment.get('PYTHONPATH', ''), here, os.path.join(here, 'tests')]))
    if case.kind == 'scene':
        environment.update(scene_environment(case.variant))
    elif case.kind == 'ablate':
        environment.update(ABLATIONS[case.variant])
    command = worker_command(case, options)
    with held(options.lock):
        busy = quiet_gpu(options.busy_wait)
        started = time.monotonic()
        done = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=options.timeout, check=False)
    keep_stderr(os.environ.get('FRAME_BENCH_STDERR_DIR', ''), case, done.stderr)
    report: dict[str, Any] = {}
    for line in done.stdout.splitlines():
        text = line[len(REPORT):] if line.startswith(REPORT) else line if line.startswith('{') else ''
        if text:
            with contextlib.suppress(ValueError):
                report = json.loads(text)
    if not report:
        tail = (done.stderr or done.stdout).strip().splitlines()[-8:]
        report = {'error': 'exit %d: %s' % (done.returncode, ' | '.join(tail))}
    if case.kind == 'crowd' and 'error' not in report:
        report = crowd_row(report)
    report.update({'case': dataclasses.asdict(case), 'subject': case.name, 'api': case.api, 'size': case.size, 'ladder': case.ladder,
                   'gpu_busy_before': busy, 'seconds_taken': round(time.monotonic() - started, 1)})
    return report


def keep_stderr(folder: str, case: Case, text: str) -> Optional[Path]:
    """Write the standard error of ``case``'s worker to ``folder`` as ``<name>.stderr`` and answer the path; None where ``folder`` is empty or there is nothing to keep.

    The worker's standard error is otherwise read for its last lines when it fails. A driver's own report (Mesa's ``INTEL_DEBUG=fs`` lists each
    fragment shader's SIMD width and spills) comes through it.
    """
    if not folder or not text:
        return None
    where = Path(folder)
    where.mkdir(parents=True, exist_ok=True)
    name = '%s-%s-%s-%s%s.stderr' % (case.kind, case.api, case.subject, case.variant or 'base', '-passes' if case.passes else '')
    path = where / re.sub(r'[^A-Za-z0-9._-]+', '_', name)
    with atomicfiles.staged_file(str(path), 'w', encoding='utf-8') as out:
        out.write(text)
    return path


def scene_environment(variant: str) -> dict[str, str]:
    """The environment that turns the engine's scene probe grid on (``on``, ``tetra``) or off (anything else)."""
    return {'OPENGLCONTEXT_SCENE_PROBE_GRID': '1' if variant in ('on', 'tetra') else '0'}


def crowd_row(report: Mapping[str, Any]) -> dict[str, Any]:
    """A crowd harness's report in the town report's names."""
    row: dict[str, Any] = {key: report[key] for key in ('gpu', 'shapes', 'draws', 'provenance', 'posed') if key in report}
    row.update({'frame_ms': report['frame_ms'], 'draw_ms': report['draw_cpu_ms'], 'gpu_ms': report.get('gpu_ms'),
                'stages': {name: (value, 1.0) for name, value in report.get('stages_ms', {}).items()}, 'update_ms': report.get('update_ms')})
    cpu = report['draw_cpu_ms'] + (report.get('update_ms') or 0.0)
    row['cpu_ms'] = round(cpu, 2)
    row['bound_ms'] = round(max(cpu, row['gpu_ms']), 2) if row['gpu_ms'] is not None else None
    return row


def file_digests(folder: str) -> list[tuple[str, int, str]]:
    """``(relative path, size in bytes, sha256)`` of every file under ``folder``, sorted by path, with ``/`` between the parts of a path."""
    found = []
    for base, _folders, names in os.walk(folder):
        for name in names:
            path = os.path.join(base, name)
            digest = hashlib.sha256()
            with open(path, 'rb') as handle:
                for block in iter(lambda: handle.read(1 << 20), b''):
                    digest.update(block)
            found.append((os.path.relpath(path, folder).replace(os.sep, '/'), os.path.getsize(path), digest.hexdigest()))
    return sorted(found)


def manifest_text(digests: Sequence[tuple[str, int, str]]) -> str:
    """The manifest of a folder: a line a file, ``sha256  size  path``."""
    return ''.join('%s  %10d  %s\n' % (digest, size, path) for path, size, digest in digests)


def manifest_differences(expected: str, digests: Sequence[tuple[str, int, str]]) -> list[str]:
    """What differs between a manifest's text and the files of a folder: a line a file that is missing, extra or has other bytes."""
    wanted = {}
    for line in expected.splitlines():
        digest, size, path = line.split(None, 2)
        wanted[path] = (int(size), digest)
    found = {path: (size, digest) for path, size, digest in digests}
    problems = ['missing: %s' % path for path in sorted(wanted.keys() - found.keys())]
    problems += ['extra: %s' % path for path in sorted(found.keys() - wanted.keys())]
    problems += ['differs: %s (%d bytes, wanted %d)' % (path, found[path][0], wanted[path][0]) for path in sorted(found.keys() & wanted.keys())
                 if found[path] != wanted[path]]
    return problems


def manifest_command(options: argparse.Namespace) -> int:
    """``manifest FOLDER``: print the manifest of a folder, write it to ``--write``, or compare it with ``--check``; 1 where it differs."""
    digests = file_digests(options.folder)
    total = sum(size for _path, size, _digest in digests)
    if options.check:
        problems = manifest_differences(Path(options.check).read_text(encoding='utf-8'), digests)
        print('\n'.join(problems[:50] + (['... %d more' % (len(problems) - 50)] if len(problems) > 50 else [])))
        print('%d files, %d bytes: %s' % (len(digests), total, 'differs from ' + options.check if problems else 'the same as ' + options.check))
        return 1 if problems else 0
    text = manifest_text(digests)
    if options.write:
        with atomicfiles.staged_file(options.write, 'w', encoding='utf-8') as out:
            out.write(text)
        print('%d files, %d bytes written to %s' % (len(digests), total, options.write))
    else:
        print(text, end='')
    return 0


def town_digest(folder: Optional[str]) -> str:
    """The first 12 hexadecimal digits of the SHA-256 of a town's ``tileset.json``, which names the bake; empty where there is none."""
    path = os.path.join(folder or '', 'tileset.json')
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12] if folder and os.path.exists(path) else ''


def provenance(report: Mapping[str, Any]) -> str:
    """The device, the engine checkout and whether PyOpenGL's accelerators were loaded, as the table's title adds them; a warning where they were not."""
    parts = [str(report[key]) for key in ('gpu', 'engine') if report.get(key)]
    if 'accelerate' in report:
        parts.append('accelerate yes' if report['accelerate'] else 'ACCELERATE NOT LOADED: CPU times are 15 to 20 per cent high, put OpenGL_accelerate on PYTHONPATH')
    return ' (%s)' % '; '.join(parts) if parts else ''


def describe_machine() -> str:
    """The machine: host, operating system and Python."""
    return '%s, %s %s, Python %s' % (platform.node(), platform.system(), platform.release(), platform.python_version())


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line; 0 where every measurement produced a report."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ['--worker']:
        return worker(json.loads(arguments[1]))
    options = parser().parse_args(arguments)
    if options.command == 'manifest':
        return manifest_command(options)
    options.town = options.town or os.environ.get('OPENGLCONTEXT_BENCH_TOWN')
    ablating = options.command == 'ablate'
    options.apis = options.apis or (['gl'] if ablating else list(APIS))
    options.sizes = options.sizes or (['1920x1080'] if ablating else list(SIZES))
    options.cameras = options.cameras or (['fields'] if ablating else list(CAMERAS))
    if options.quick:
        options.settle, options.seconds, options.crowd_frames, options.min_frames = 6.0, 4.0, 20, 10
    cases: list[Case] = []
    if options.command in ('town', 'all', 'ablate'):
        if not options.town:
            print('a town is needed: --town DIR or $OPENGLCONTEXT_BENCH_TOWN (a folder with tileset.json and cameras.json)', file=sys.stderr)
            return 2
    if options.command in ('town', 'all'):
        cases += matrix('town', apis=options.apis, sizes=options.sizes, ladders=options.ladders, subjects=options.cameras, passes=options.passes, draws=options.draws)
    if ablating:
        unknown = [name for name in options.ablations if name not in ABLATIONS]
        if unknown:
            print('no such ablation: %s; the ablations are %s' % (', '.join(unknown), ', '.join(ABLATIONS)), file=sys.stderr)
            return 2
        cases += [Case('ablate', api, size, 'pinned', camera, variant=name)
                  for size, api, camera in itertools.product(options.sizes, options.apis, options.cameras) for name in options.ablations]
        if options.passes:
            cases += [Case('ablate', api, size, 'pinned', camera, passes=True, variant=name)
                      for size, api, camera in itertools.product(options.sizes, options.apis, options.cameras) for name in options.ablations]
    if options.command == 'scene':
        cases += matrix('scene', apis=options.apis, sizes=options.sizes, ladders=['pinned'], subjects=options.scenes, passes=options.passes,
                        variants=options.grids, draws=options.draws)
    if options.command in ('crowd', 'all'):
        cases += matrix('crowd', apis=options.apis, sizes=options.sizes, ladders=options.ladders, subjects=[str(n) for n in options.figures])
    if options.list:
        for case in cases:
            print(case.label())
        return 0
    print('frame_bench: %s; %d measurements; settle %.0f s, %.0f s timed' % (describe_machine(), len(cases), options.settle, options.seconds), flush=True)
    if options.town:
        print('town %s, tileset.json sha256 %s' % (options.town, town_digest(options.town) or 'missing'), flush=True)
    failures = 0
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    ablated: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for case in cases:
        report = run_case(case, options)
        if options.out:
            with open(options.out, 'a', encoding='utf-8') as handle:
                handle.write(json.dumps(report) + '\n')
        if 'error' in report:
            failures += 1
            print('FAILED %s: %s' % (case.label(), report['error']), flush=True)
            report = {'subject': case.name, 'api': case.api, 'error': report['error']}
            if case.kind != 'ablate':
                continue
        if case.kind == 'ablate' and case.passes:
            print('\n%s\n%s' % (case.label(), '\n'.join(pass_lines(report) + stage_lines(report))), flush=True)
            continue
        if case.kind == 'ablate':
            group = ablated.setdefault((case.api, case.size, case.subject), [])
            group.append(report)
            if len(group) == len(options.ablations):
                print('\n%s %s at %s%s' % (case.api, case.subject, case.size, provenance(next((each for each in group if 'error' not in each), {}))))
                print(ablation_table(group), flush=True)
            continue
        if case.draws:
            print('\n%s\n%s' % (case.label(), '\n'.join(draw_lines(report))), flush=True)
            continue
        if case.passes:
            print('\n%s\n%s' % (case.label(), '\n'.join(pass_lines(report) + stage_lines(report))), flush=True)
            continue
        groups.setdefault((case.kind, case.size, case.ladder), []).append(report)
        key = (case.kind, case.size, case.ladder)
        if sum(1 for each in cases if (each.kind, each.size, each.ladder) == key and not each.passes and not each.draws) == len(groups[key]):
            print('\n%s at %s, ladder %s%s' % (case.kind, case.size, case.ladder, provenance(groups[key][0])))
            print(table(groups[key]), flush=True)
            for each in groups[key]:
                lines = stage_lines(each)
                if lines:
                    print('  %s %s stages:' % (each['api'], each['subject']))
                    print('\n'.join(lines), flush=True)
    return 1 if failures else 0


def parser() -> argparse.ArgumentParser:
    """The command line."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('town', 'crowd', 'scene', 'ablate', 'all', 'manifest'),
                        help='the hero town, the crowd street, research scenes, one camera with a setting changed a run, the town and the crowd, or the manifest of a baked folder')
    parser.add_argument('folder', nargs='?', help='manifest: the folder to describe')
    parser.add_argument('--write', help='manifest: write the manifest to this file')
    parser.add_argument('--check', help='manifest: compare the folder with the manifest in this file')
    parser.add_argument('--scenes', type=csv, default=['ResearchKitchen'], help='the glTF research scenes of the scene command (default %(default)s)')
    parser.add_argument('--model', type=csv, dest='scenes', help='scene command: glTF files to draw in place of the research scenes (the scenes are named by path)')
    parser.add_argument('--view-args', default='', help='scene command: more oglc-view arguments for a --model scene, as one string, e.g. "--no-cameras --eye 1,2,3 --look-at 4,5,6"; '
                        'write it as --view-args=... where it starts with a dash')
    parser.add_argument('--grids', type=csv, default=['off', 'on'], help='the scene probe grid of GL scenes: off, on, tetra (default off,on)')
    parser.add_argument('--fill', type=float, default=0.0, help='scene command: seconds to wait at most for the probe grid to settle before timing (default none)')
    parser.add_argument('--town', help='a baked town: a folder with tileset.json and cameras.json (default $OPENGLCONTEXT_BENCH_TOWN)')
    parser.add_argument('--ablations', type=csv, default=list(ABLATIONS), help='ablate: the changes to measure (default all: %s)' % ', '.join(ABLATIONS))
    parser.add_argument('--apis', type=csv, default=None, help='comma list of gl, vulkan (default both; ablate: gl)')
    parser.add_argument('--sizes', type=csv, default=None, help='comma list of WIDTHxHEIGHT (default %s; ablate: 1920x1080)' % ','.join(SIZES))
    parser.add_argument('--ladders', type=csv, default=LADDERS, help='comma list of pinned, free (default both)')
    parser.add_argument('--cameras', type=csv, default=None, help='the town cameras (default %s; ablate: fields)' % ','.join(CAMERAS))
    parser.add_argument('--figures', type=lambda text: [int(v) for v in csv(text)], default=FIGURES, help='the crowd sizes (default 0,100,200,400)')
    parser.add_argument('--lamps', type=int, default=60, help='the crowd street\'s lamps (default %(default)s)')
    parser.add_argument('--crowd-frames', type=int, default=60, help='frames the crowd street times (default %(default)s)')
    parser.add_argument('--settle', type=float, default=30.0, help='seconds of frames before timing starts (default %(default)s)')
    parser.add_argument('--seconds', type=float, default=10.0, help='seconds of frames timed (default %(default)s)')
    parser.add_argument('--quiet-frames', type=int, default=120,
                        help='frames the scene must go on drawing with no shape state changed before timing starts, once the settle time is over; 0 times at the settle time (default %(default)s)')
    parser.add_argument('--min-frames', type=int, default=30, help='frames timed at the least, however long they take (default %(default)s)')
    parser.add_argument('--passes', action='store_true', help='add a run per town case, and per ablation of ablate, with a GPU timestamp pair around each pass')
    parser.add_argument('--draws', action='store_true', help='add a GL run per town case with a GPU timestamp pair around each draw of the lit pass, and print the largest')
    parser.add_argument('--top', type=int, default=15, help='draws: how many of the largest draws to list (default %(default)s)')
    parser.add_argument('--quick', action='store_true', help='settle 6 s, time 4 s and at least 10 frames: for a trial of the command')
    parser.add_argument('--lock', default='/tmp/gpu.lock' if os.name == 'posix' else None, help='the file locked while a measurement runs (default %(default)s; "" for none)')
    parser.add_argument('--busy-wait', type=float, default=60.0, help='seconds to wait for the GPU to read idle (default %(default)s)')
    parser.add_argument('--timeout', type=float, default=1800.0, help='seconds a measurement may take (default %(default)s)')
    parser.add_argument('--out', help='append each measurement as a JSON line to this file')
    parser.add_argument('--list', action='store_true', help='print the measurements and exit')
    return parser


def csv(text: str) -> list[str]:
    """The items of a comma list."""
    return [each.strip() for each in text.split(',') if each.strip()]


# ---------------------------------------------------------------------------------------------------------------------------------
# The worker: one town camera, in the process that draws it.

def scene_arguments(name: str, size: str, view_arguments: Sequence[str] = ()) -> list[str]:
    """The ``oglc-view`` arguments that draw the research scene ``name`` as the glTF regression does, and the environment it sets.

    A ``name`` that is a path to a glTF file is drawn as ``view_arguments`` say, with no physics.  Where ``--no-cameras`` recentres the model the
    viewer measures ``--eye`` and ``--look-at`` from the scene's centre.
    """
    if is_model_path(name):
        return [name, '--no-physics', '--size', size, *view_arguments]
    from OpenGLContext.bin import gltf_regression
    from OpenGLContext.loaders import gltf_demos
    scene = gltf_demos.scene_for(name)
    model = gltf_regression.pack_model(scene)
    if model is None:
        raise SystemExit('the research scene %s is not on this machine' % name)
    camera = scene.camera_ids()[0]
    arguments = [model, '--no-physics', '--size', size, '--background', scene.capture_background]
    if not scene.shadows:
        arguments.append('--no-shadows')
    if camera is None:
        arguments += ['--no-cameras', '--no-rotate', '--yaw', repr(scene.yaw), '--elevation', repr(scene.elevation), '--tilt', repr(scene.tilt),
                      '--margin', repr(scene.margin)]
    else:
        arguments += ['--camera', str(camera), '--no-rotate']
    if scene.capture_background == 'cube':
        environment, intensity = gltf_regression._environment_for(scene)
        if environment:
            arguments += ['--environment', environment, '--ibl-intensity', intensity]
    if scene.exposure is not None:
        arguments += ['--exposure', repr(float(scene.exposure))]
    if scene.lights:
        arguments += ['--lights', scene.lights]
    if scene.sun_light:
        arguments.append('--sun-light')
    if scene.tone_mapping:
        os.environ['OPENGLCONTEXT_TONE_MAPPING'] = scene.tone_mapping
    os.environ.setdefault('OPENGLCONTEXT_BLOOM', '1' if getattr(scene, 'bloom', False) else '0')
    return arguments


def worker(spec: Mapping[str, Any]) -> int:
    """Draw the town from a camera or a research scene, time the frames after the settle and print the report line.  Does not return where it succeeds."""
    import importlib

    import numpy as np
    api = str(spec['api'])
    settle, length, stamped = float(spec['settle']), float(spec['seconds']), bool(spec['passes'])
    drawn = DrawStamps(parse_size(str(spec['size']))[0] * parse_size(str(spec['size']))[1]) if spec.get('draws') and api == 'gl' else None
    if drawn is not None:
        drawn.install()
    minimum, fill = int(spec['minimum']), float(spec.get('fill') or 0.0)
    width, height = parse_size(str(spec['size']))
    scene = spec.get('kind') == 'scene'
    if scene:
        view_arguments = scene_arguments(str(spec['camera']), str(spec['size']), spec.get('view_args') or ())
    else:
        folder = str(spec['town'])
        with open(os.path.join(folder, 'cameras.json'), encoding='utf-8') as handle:
            cameras = json.load(handle)
        if spec['camera'] not in cameras:
            print('no camera %r in %s; it has %s' % (spec['camera'], folder, ', '.join(cameras)), file=sys.stderr)
            return 2
        pose = cameras[spec['camera']]
        view_arguments = [os.path.join(folder, 'tileset.json'), '--eye=' + ','.join(map(str, pose['eye'])), '--look-at=' + ','.join(map(str, pose['target']))]

    import OpenGLContext
    from OpenGLContext.bin import view
    from OpenGLContext.context import Context
    from OpenGLContext.passes import renderpass
    from OpenGLContext.processexit import flush_and_exit
    from OpenGLContext.viewer.options import ViewerOptions
    named = ViewerOptions.window
    ViewerOptions.window = lambda self: {**named(self), 'windowsystem': 'offscreen', 'size': (width, height), 'fullscreen': False}  # type: ignore[method-assign]  # the bench swaps the method on the class
    # The measurement draws every frame whether or not anything moved.
    Context.wantsMoreFrames = lambda self, *a: True  # type: ignore[method-assign]  # the bench swaps the method on the class
    if spec.get('variant') == 'tetra':
        from OpenGLContext.passes import scenegrid
        laid = scenegrid.SceneGrid.grid_for

        def tetrahedral(self: Any, box: Any) -> Any:
            node = laid(self, box)
            if node is not None:
                node.interpolation = 'TETRAHEDRAL'
            return node
        scenegrid.SceneGrid.grid_for = tetrahedral  # type: ignore[method-assign]  # the bench swaps the method on the class

    totals: dict[str, list[float]] = {}

    def wrap(spec_text: str) -> None:
        module, rest = spec_text.split(':')
        owner_name, method = rest.split('.')
        owner = getattr(importlib.import_module(module), owner_name)
        inner = getattr(owner, method)
        key = method
        totals[key] = [0.0, 0]

        @functools.wraps(inner)
        def timed(*args: Any, **named_arguments: Any) -> Any:
            started = time.perf_counter()
            if key == 'prepareViews':
                totals[LEAD_STAGE][0] += started - frame_start[0]
                totals[LEAD_STAGE][1] += 1
            try:
                return inner(*args, **named_arguments)
            finally:
                totals[key][0] += time.perf_counter() - started
                totals[key][1] += 1
        setattr(owner, method, timed)

    frame_start = [0.0]
    if api == 'gl':
        totals[LEAD_STAGE] = [0.0, 0]
    for stage in (GL_STAGES + GL_PRELUDE_STAGES if api == 'gl' else VULKAN_STAGES):
        try:
            wrap(stage)
        except (ImportError, AttributeError) as failure:
            print('stage %s is not measured: %s' % (stage, failure), file=sys.stderr)

    from OpenGLContext.passes import shapestate
    still = Stillness(int(spec.get('quiet') or 0))
    quiet: list[bool] = [False]
    start: list[Optional[float]] = [None]
    #: When timing starts: after ``settle`` seconds, or where the scene probe grid is asked to fill first, once it holds.
    timing_from: list[Optional[float]] = [None]
    fills: dict[str, Any] = {}
    ends: list[float] = []
    draws: list[float] = []
    rows: list[dict[str, tuple[float, int]]] = []
    cpu_marks: list[float] = []
    gpu: list[float] = []
    passes: dict[str, list[float]] = {}
    hooks = _gpu_hooks(api, stamped, gpu, passes, drawn)
    profiler = cProfile.Profile() if os.environ.get('FRAME_BENCH_PROFILE') else None
    inner_draw = Context.OnDraw

    def on_draw(self: Any, *args: Any, **named_arguments: Any) -> Any:
        now = time.perf_counter()
        frame_start[0] = now
        if start[0] is None:
            start[0] = now
        if timing_from[0] is None:
            if fill <= 0.0:
                timing_from[0] = now + settle
            elif _grid_held(renderpass.current_pass(), fills) or now - start[0] > fill:
                fills['fill_s'] = round(now - start[0], 1) if fills.get('held') else None
                timing_from[0] = now + settle
        if timing_from[0] is not None and now >= timing_from[0] and not quiet[0]:
            # Shapes and materials arriving, or a light's field set each frame, move the generation; timing starts once it has held, or after three settle times more.
            reached = still.note(shapestate.generation())
            quiet[0] = reached or now >= timing_from[0] + 3 * settle
            if quiet[0]:
                fills['quiet'] = reached
                fills['settled_s'] = round(now - start[0], 1)
                if api == 'gl':
                    fills['memory_start'] = gl_memory()
                timing_from[0] = now
        timing = timing_from[0] is not None and now >= timing_from[0] and quiet[0]
        before = {key: tuple(value) for key, value in totals.items()} if timing else {}
        hooks.before(self, timing)
        if profiler is not None and timing:
            profiler.enable()
        try:
            result = inner_draw(self, *args, **named_arguments)
        finally:
            if profiler is not None and timing:
                profiler.disable()
        end = time.perf_counter()
        waited = hooks.after(self, timing)
        if timing:
            ends.append(end + waited)
            draws.append((end - now) * 1000.0)
            cpu_marks.append(time.process_time())
            rows.append({key: (totals[key][0] - before[key][0], int(totals[key][1] - before[key][1])) for key in totals})
            if end - timing_from[0] > length and len(ends) > minimum:
                intervals = [(b - a) * 1000.0 for a, b in zip(ends, ends[1:], strict=False)]
                summary = summarise(frames=intervals, draws=draws[1:], cpu_seconds=cpu_marks[-1] - cpu_marks[0] if len(cpu_marks) > 1 else 0.0, gpu=gpu)
                stats = self.renderStats
                summary.update({'accelerate': _accelerated(), 'engine': os.path.dirname(os.path.dirname(os.path.abspath(OpenGLContext.__file__))),
                                **fills, 'gpu': hooks.device_name(self), 'shapes': stats.shapes, 'draws': stats.draws, 'rung': stats.qualityRung, 'stages': stage_medians(rows),
                                'gpu_passes': {name: round(float(np.median(values)), 3) for name, values in passes.items()},
                                **prepass_report(renderpass.current_pass()),
                                **light_grid_report(renderpass.current_pass()),
                                **lit_programs_report(renderpass.current_pass()),
                                **shadow_report(renderpass.current_pass()),
                                **({'cpu_profile': profile_lines(profiler, int(os.environ.get('FRAME_BENCH_PROFILE') or 0), len(ends))} if profiler is not None else {}),
                                **({'gpu_draws': drawn.report(int(spec.get('top') or 15))} if drawn is not None else {}),
                                **({'gpu_memory': gl_memory()} if api == 'gl' else {})})
                print(REPORT + json.dumps(summary), flush=True)
                flush_and_exit(0)
        return result

    Context.OnDraw = on_draw  # type: ignore[method-assign]  # the bench swaps the method on the class
    install_ablations(os.environ)
    view.main([*view_arguments, '--api', api])
    return 0


def prepass_report(flat: Any) -> dict[str, Any]:
    """The form of the depth pre-pass ``drawing.depthPrepass='auto'`` chose and what each form cost it in its last trial, as ``prepass_arm`` and ``prepass_costs``; empty where it chose nothing."""
    choice = getattr(flat, '_prepass_choice', None)
    if choice is None:
        return {}
    return {'prepass_arm': choice.chosen,
            'prepass_costs': {arm: round(cost, 2) for arm in choice.arms if (cost := choice.cost(arm)) is not None}}


def shadow_report(flat: Any) -> dict[str, Any]:
    """The shadow maps a frame reads, as ``shadows``: each slot's kind and cascades, the map's side in texels, whether the filter is soft and the order the programs read the maps in; empty where the frame has no shadow slot"""
    bindings = getattr(flat, 'shadowBindings', None) or []
    if not bindings:
        return {}
    program = getattr(flat, '_shader_program_instance', None)
    return {'shadows': {'slots': [{'kind': slot['kind'], 'cascades': len(slot.get('lights') or ()) if slot['kind'] == 'directional' else 1} for slot in bindings],
                        'resolution': getattr(flat, 'shadow_resolution', None), 'soft': bool(getattr(flat, 'shadow_soft', False)),
                        'reads': getattr(program, 'shadow_reads', None)}}


def lit_programs_report(flat: Any) -> dict[str, Any]:
    """The lit programs the pass made, as ``lit_programs``: each one's parts, sorted, and whether it compiled, in the order they were made; empty where the pass has no variants"""
    variants = getattr(getattr(flat, '_shader_program_instance', None), '_variants', None)
    if not variants:
        return {}
    return {'lit_programs': [{'parts': sorted(key), 'made': program is not None} for key, program in variants.items()]}


def light_grid_report(flat: Any) -> dict[str, Any]:
    """The lights a frame lists by cell, as ``light_grid``: the cell's side, the buckets that list a light and how many each lists; empty where no lights are listed"""
    import numpy as np  # noqa: PLC0415 kept with its use
    held = getattr(flat, '_listedLights', None)
    grid = getattr(held, 'grid', None)
    if grid is None:
        return {}
    listed = grid.counts[grid.counts > 0]
    report: dict[str, Any] = {'cell': round(float(grid.cell), 3), 'everywhere': int(len(grid.everywhere)), 'buckets': int(listed.size)}
    if listed.size:
        report.update({'mean': round(float(listed.mean()), 2), 'median': float(np.median(listed)),
                       'p95': float(np.percentile(listed, 95)), 'max': int(listed.max())})
    return {'light_grid': report}


def _grid_held(flat: Any, found: dict[str, Any]) -> bool:
    """Whether the frame's recaptured probe grids have settled; ``found`` takes the probes, the capture cost and rate of the grids."""
    if flat is None or not hasattr(flat, 'recapturedGrids'):
        return False
    updaters = (getattr(flat, '_probeUpdaters', None) or {}).values()
    if not flat.recapturedGrids() or not updaters:
        return False
    found.update({'probes': sum(len(each._live) for each, _waiting in updaters),
                  'capture_ms': round(max((each._cost or 0.0) for each, _waiting in updaters) * 1000.0, 2),
                  'capture_rate': max(each.rate for each, _waiting in updaters)})
    found['held'] = all(each.holding for each, _waiting in updaters)
    return bool(found['held'])


def _accelerated() -> bool:
    """Whether PyOpenGL's C accelerators are loaded.  Without them every GL and Vulkan call costs more, and a frame's CPU time is 15 to 20 per cent higher."""
    from OpenGL import acceleratesupport
    return bool(acceleratesupport.ACCELERATE_AVAILABLE)


@dataclasses.dataclass
class _Hooks:
    """What the worker does around a frame to read the GPU: ``before`` and ``after`` a draw, and the device's name."""

    before: Any
    after: Any
    device_name: Any


def _gpu_hooks(api: str, stamped: bool, gpu: list[float], passes: dict[str, list[float]], draws: Optional[DrawStamps] = None) -> _Hooks:
    """The GPU readings of ``api``.  ``gpu`` collects the frame's milliseconds; with ``stamped``, ``passes`` collects each pass's, and ``draws`` each draw's (GL)."""
    if api == 'vulkan':
        return _vulkan_hooks(stamped, gpu, passes)
    return _gl_hooks(stamped, gpu, passes, draws)


def _vulkan_hooks(stamped: bool, gpu: list[float], passes: dict[str, list[float]]) -> _Hooks:
    import importlib
    import inspect

    from OpenGLContext.passes.device import devicepass, qualitypacer
    from OpenGLContext.passes.device import fullscreenpass as screen

    armed = [False]
    holder: dict[str, Any] = {}
    timers: dict[str, Any] = {}
    last: dict[str, Any] = {}
    reading = qualitypacer.QualityPacer.reading

    def read(self: Any) -> Any:
        found = reading(self)
        if found is not None and armed[0]:
            gpu.append(found.gpu_milliseconds)
        return found
    qualitypacer.QualityPacer.reading = read  # type: ignore[method-assign]  # the bench swaps the method on the class
    begun = devicepass.DevicePass.draw_frame

    def draw_frame(self: Any, context: Any, device: Any) -> Any:
        holder['device'] = device
        return begun(self, context, device)
    devicepass.DevicePass.draw_frame = draw_frame  # type: ignore[method-assign]  # the bench swaps the method on the class

    def stamp_around(label: str, frame: Any, call: Any) -> Any:
        device = holder.get('device')
        timer = timers.get(label)
        if timer is None and device is not None:
            timer = timers[label] = device.create_timer()
        wanted = timer is not None and timer.idle and armed[0]
        if wanted:
            frame.stamp(timer, 0)
        try:
            return call()
        finally:
            if wanted:
                frame.stamp(timer, 1)
                frame.resolve(timer, label)

    if stamped:
        for cls in (screen.ScreenPass, screen.ComputeScreenPass):
            _label_screen_pass(cls, stamp_around)
        for spec in VULKAN_ENCODERS:
            module, qualified = spec.split(':')
            owner, name = qualified.split('.')
            cls = getattr(importlib.import_module('OpenGLContext.passes.' + module), owner)
            function = getattr(cls, name, None)
            if function is None:
                continue
            signature = inspect.signature(function)
            if 'frame' not in signature.parameters:
                continue

            def encoder(self: Any, *args: Any, __label: str = '%s.%s' % (module, name), __function: Any = function,
                        __signature: Any = signature, **named: Any) -> Any:
                frame = __signature.bind(self, *args, **named).arguments['frame']
                return stamp_around(__label, frame, lambda: __function(self, *args, **named))
            setattr(cls, name, encoder)

    def before(context: Any, timing: bool) -> None:
        armed[0] = timing

    def after(context: Any, timing: bool) -> float:
        if timing:
            for name, timer in timers.items():
                timer.poll()
                if timer.reading != last.get(name) and timer.milliseconds is not None:
                    last[name] = timer.reading
                    passes.setdefault(name, []).append(float(timer.milliseconds))
        return 0.0

    return _Hooks(before, after, lambda context: str(context.windowsystem.device.description))


def _label_screen_pass(cls: Any, stamp_around: Any) -> None:
    """Name each screen pass by its module and entry point, and stamp each ``run``."""
    init = cls.__init__
    run = cls.run

    def __init__(self: Any, device: Any, module: Any, entry: Any, *args: Any, **named: Any) -> None:
        self._bench_label = '%s.%s' % (module, entry)
        init(self, device, module, entry, *args, **named)

    def stamped_run(self: Any, frame: Any, *args: Any, **named: Any) -> Any:
        return stamp_around(self._bench_label, frame, lambda: run(self, frame, *args, **named))
    cls.__init__ = __init__
    cls.run = stamped_run


def stamp_gaps(total: float, stamps: Iterable[tuple[str, float, float]], floor: float = 0.05) -> list[tuple[str, str, float]]:
    """The stretches of a ``total`` milliseconds frame that no stamp covers, as ``(the stamp before, the stamp after, milliseconds)``.

    ``stamps`` are ``(name, begin, end)`` in milliseconds from the frame's start; stamps nest, and a stretch inside one is covered.  The frame's
    start and end are named ``frame start`` and ``frame end``.  Stretches shorter than ``floor`` are timer granularity and are left out.
    """
    gaps: list[tuple[str, str, float]] = []
    edge, previous = 0.0, 'frame start'
    for name, begin, end in sorted(stamps, key=lambda stamp: (stamp[1], -stamp[2])):
        if begin > edge + floor:
            gaps.append((previous, name, begin - edge))
        if end > edge:
            edge, previous = end, name
    if total > edge + floor:
        gaps.append((previous, 'frame end', total - edge))
    return gaps


def gl_pipeline_depth(environ: Mapping[str, str]) -> int:
    """The ``FRAME_BENCH_GL_PIPELINE`` of ``environ``: how many GL frames may be in flight, 0 for each frame to be finished before the next is drawn; a negative or non-numeric value raises ``ValueError``."""
    text = environ.get('FRAME_BENCH_GL_PIPELINE', '').strip()
    if not text:
        return 0
    depth = int(text)
    if depth < 0:
        raise ValueError('FRAME_BENCH_GL_PIPELINE is %d; it is 0 or the number of frames in flight' % depth)
    return depth


class FrameFences:
    """The frames a GL context has submitted and not yet seen finish, oldest first, at most ``depth`` of them.

    ``submit(item)`` records a frame behind its fence; where ``depth`` frames are then in flight, it waits for the oldest and answers
    ``(item, seconds waited)``, else ``None``.  ``drain()`` waits for each frame left and yields them the same way.  ``fence`` makes a
    fence for the frame just submitted and ``wait`` blocks until one has signalled; both are the caller's, so that the queue holds no GL.
    """

    def __init__(self, depth: int, fence: Any, wait: Any) -> None:
        if depth < 1:
            raise ValueError('a pipeline holds at least one frame, not %d' % depth)
        self.depth, self._fence, self._wait = depth, fence, wait
        self._flying: list[tuple[Any, Any]] = []

    def submit(self, item: Any) -> Optional[tuple[Any, float]]:
        self._flying.append((item, self._fence()))
        if len(self._flying) < self.depth:
            return None
        return self._oldest()

    def drain(self) -> Iterator[tuple[Any, float]]:
        while self._flying:
            yield self._oldest()

    def _oldest(self) -> tuple[Any, float]:
        item, fence = self._flying.pop(0)
        started = time.perf_counter()
        self._wait(fence)
        return item, time.perf_counter() - started


def _pipelined_gl_hooks(depth: int, gpu: list[float]) -> _Hooks:
    """GL hooks that leave ``depth`` frames in flight, the way a swapping window runs, in place of a ``glFinish`` after each.

    The frame's GPU time is a timestamp pair across it, read when its fence has signalled; the frame time is then the interval between frames
    finishing, which is the larger of the CPU's and the GPU's time where the two overlap and their sum where something in the frame makes the CPU wait.
    """
    import ctypes

    from OpenGL import GL
    from OpenGL.GL import GL_QUERY_RESULT, GL_TIMESTAMP, glGetQueryObjectui64v, glQueryCounter

    state: dict[str, Any] = {'queries': None, 'count': 0, 'current': None}

    def fence() -> Any:
        found = GL.glFenceSync(GL.GL_SYNC_GPU_COMMANDS_COMPLETE, 0)
        GL.glFlush()
        return found

    def wait(sync: Any) -> None:
        while GL.glClientWaitSync(sync, GL.GL_SYNC_FLUSH_COMMANDS_BIT, 1_000_000_000) == GL.GL_TIMEOUT_EXPIRED:
            pass
        GL.glDeleteSync(sync)

    fences = FrameFences(depth, fence, wait)

    def read(frame: Optional[tuple[Optional[tuple[int, int]], bool]]) -> None:
        if frame is not None and frame[1] and frame[0] is not None:
            first, last = ctypes.c_uint64(), ctypes.c_uint64()
            glGetQueryObjectui64v(frame[0][0], GL_QUERY_RESULT, first)
            glGetQueryObjectui64v(frame[0][1], GL_QUERY_RESULT, last)
            gpu.append((last.value - first.value) / 1e6)

    def before(context: Any, timing: bool) -> None:
        if state['queries'] is None:
            state['queries'] = [int(v) for v in GL.glGenQueries(2 * (depth + 1))]
        pair = state['queries'][2 * (state['count'] % (depth + 1)):][:2]
        state['count'] += 1
        state['current'] = (pair[0], pair[1])
        glQueryCounter(pair[0], GL_TIMESTAMP)

    def after(context: Any, timing: bool) -> float:
        glQueryCounter(state['current'][1], GL_TIMESTAMP)
        done = fences.submit((state['current'], timing))
        if done is None:
            return 0.0
        read(done[0])
        return done[1]

    def device_name(context: Any) -> str:
        from OpenGL.GL import GL_RENDERER, glGetString
        return glGetString(GL_RENDERER).decode()

    return _Hooks(before, after, device_name)


def _gl_hooks(stamped: bool, gpu: list[float], passes: dict[str, list[float]], draws: Optional[DrawStamps] = None) -> _Hooks:
    import ctypes

    depth = gl_pipeline_depth(os.environ)
    if depth:
        if stamped or draws is not None:
            raise ValueError('FRAME_BENCH_GL_PIPELINE reads one GPU time a frame; --passes and --draws read the stages of a frame that has finished')
        return _pipelined_gl_hooks(depth, gpu)

    from OpenGL import GL
    from OpenGL.GL import GL_QUERY_RESULT, GL_TIMESTAMP, glGetQueryObjectui64v, glQueryCounter

    state: dict[str, Any] = {'queries': None, 'stamps': []}
    if stamped:
        _stamp_gl_stages(state)

    def before(context: Any, timing: bool) -> None:
        if state['queries'] is None:
            state['queries'] = [int(v) for v in GL.glGenQueries(2 + 2 * 256)]
        state['timing'] = timing
        state['used'] = 0
        state['stamps'] = []
        if draws is not None:
            draws.begin(timing)
        if timing:
            glQueryCounter(state['queries'][0], GL_TIMESTAMP)

    def after(context: Any, timing: bool) -> float:
        """Finish the frame (the serial GL path is paced by the wait, which is part of its frame time) and read the stamps; the seconds waited."""
        queries = state['queries']
        if timing:
            glQueryCounter(queries[1], GL_TIMESTAMP)
        started = time.perf_counter()
        GL.glFinish()
        waited = time.perf_counter() - started
        if timing:
            first, last = ctypes.c_uint64(), ctypes.c_uint64()
            glGetQueryObjectui64v(queries[0], GL_QUERY_RESULT, first)
            glGetQueryObjectui64v(queries[1], GL_QUERY_RESULT, last)
            gpu.append((last.value - first.value) / 1e6)
            each: dict[str, float] = {}
            spans: list[tuple[str, float, float]] = []
            for name, begin, end in state['stamps']:
                a, b = ctypes.c_uint64(), ctypes.c_uint64()
                glGetQueryObjectui64v(begin, GL_QUERY_RESULT, a)
                glGetQueryObjectui64v(end, GL_QUERY_RESULT, b)
                each[name] = each.get(name, 0.0) + (b.value - a.value) / 1e6
                spans.append((name, (a.value - first.value) / 1e6, (b.value - first.value) / 1e6))
            gaps = stamp_gaps((last.value - first.value) / 1e6, spans)
            for before, after_name, length in gaps:
                each['gap %s > %s' % (before, after_name)] = each.get('gap %s > %s' % (before, after_name), 0.0) + length
            each['unstamped'] = sum(length for _before, _after, length in gaps)
            for name, value in each.items():
                passes.setdefault(name, []).append(value)
            if draws is not None:
                draws.read()
        return waited

    def device_name(context: Any) -> str:
        from OpenGL.GL import GL_RENDERER, glGetString
        return glGetString(GL_RENDERER).decode()

    return _Hooks(before, after, device_name)


class DrawStamps:
    """A GPU timestamp pair around each draw of the lit pass of the main view, on GL: what each costs, and what it is.

    The pass is drawn as it is without them, except that the draws of pooled meshes are made as they are asked for and not held to be made
    together, so that each draw is its own.  A pair around a draw measures from the moment the GPU reaches its first command to the moment
    it has finished its last, so the sum over the draws is less than the pass where the GPU idles between draws.
    """

    #: What is wrapped: the module, the class, the method, and what the call says of the draw it makes (``key``, ``kind`` and the lit program's ``variant`` and mesh).
    DRAWS = (('OpenGLContext.passes.shapedraw', 'ShapeDrawMixin', 'draw_planned'), ('OpenGLContext.passes.shapedraw', 'ShapeDrawMixin', 'draw_run'),
             ('OpenGLContext.passes.shapedraw', 'ShapeDrawMixin', 'draw_own'), ('OpenGLContext.scenegraph.shape', 'Shape', 'Render'),
             ('OpenGLContext.passes.pbrpass', 'PBRPass', '_drawInstanceGroup'))

    def __init__(self, pixels: int = 0) -> None:
        #: The pixels of the frame, which the fragments a draw ran are counted against.
        self.pixels = int(pixels)
        self.samples: dict[Any, list[float]] = {}
        #: Each draw's fragment shader invocations and samples that passed the depth test, a pair for each frame it was drawn in; empty where the driver cannot count them.
        self.counts: dict[Any, list[tuple[int, int]]] = {}
        self._counting: Optional[bool] = None
        self._counters: list[int] = []
        self._fragments: list[tuple[Any, int, int]] = []
        self.info: dict[Any, dict[str, Any]] = {}
        self.opaque: list[float] = []
        self._queries: Optional[list[int]] = None
        self._stamps: list[tuple[Any, int, int]] = []
        self._opaque: Optional[tuple[int, int]] = None
        self._timing = False
        self._views = 0
        self._opaque_depth = 0
        self._inside = False
        self._boxes: dict[Any, Any] = {}

    def install(self) -> None:
        """Wrap the draws of the lit pass and the views and the opaque pass that bound them, and stop the held draws of pooled meshes."""
        import importlib
        flat = importlib.import_module('OpenGLContext.passes._flat').FlatPass
        self._wrap(flat, 'renderViewShader', self._view)
        self._wrap(flat, 'shaderRenderOpaque', self._opaque_pass)
        shaderpass = importlib.import_module('OpenGLContext.passes.shaderpass')
        shaderpass.SceneShaderProgram.beginDrawQueue = lambda self: None
        for module, owner, method in self.DRAWS:
            self._wrap(getattr(importlib.import_module(module), owner), method, functools.partial(self._draw, method))

    @staticmethod
    def _wrap(owner: Any, method: str, around: Any) -> None:
        inner = getattr(owner, method)

        @functools.wraps(inner)
        def wrapped(*args: Any, **named: Any) -> Any:
            return around(inner, args, named)
        setattr(owner, method, wrapped)

    def begin(self, timing: bool) -> None:
        """A frame starts; ``timing`` says whether its draws are stamped."""
        import OpenGL.GL as gl
        if self._queries is None:
            self._queries = [int(v) for v in gl.glGenQueries(2 + 2 * DRAW_STAMPS)]
            self._counting = self._can_count()
            if self._counting:
                self._counters = [int(v) for v in gl.glGenQueries(2 * DRAW_STAMPS)]
        self._timing = timing
        self._stamps = []
        self._fragments = []
        self._opaque = None

    @staticmethod
    def _can_count() -> bool:
        """Whether the driver counts fragment shader invocations, found by asking it to for no draws."""
        import OpenGL.GL as gl
        try:
            gl.glGetError()
            name = int(gl.glGenQueries(1)[0])
            gl.glBeginQuery(FRAGMENT_INVOCATIONS, name)
            gl.glEndQuery(FRAGMENT_INVOCATIONS)
            gl.glDeleteQueries(1, [name])
            return gl.glGetError() == 0
        except Exception:
            return False

    def _view(self, inner: Any, args: tuple[Any, ...], named: dict[str, Any]) -> Any:
        self._views += 1
        try:
            return inner(*args, **named)
        finally:
            self._views -= 1

    def _opaque_pass(self, inner: Any, args: tuple[Any, ...], named: dict[str, Any]) -> Any:
        if not self._timing or self._views != 1 or self._opaque_depth or self._opaque is not None:
            return inner(*args, **named)
        from OpenGL.GL import GL_TIMESTAMP, glQueryCounter
        assert self._queries is not None
        begin, end = self._queries[0], self._queries[1]
        self._opaque_depth += 1
        glQueryCounter(begin, GL_TIMESTAMP)
        try:
            return inner(*args, **named)
        finally:
            glQueryCounter(end, GL_TIMESTAMP)
            self._opaque = (begin, end)
            self._opaque_depth -= 1

    def _draw(self, method: str, inner: Any, args: tuple[Any, ...], named: dict[str, Any]) -> Any:
        if not (self._timing and self._opaque_depth and not self._inside) or len(self._stamps) >= DRAW_STAMPS:
            return inner(*args, **named)
        key, label = self.describe(method, args, named)
        from OpenGL.GL import GL_TIMESTAMP, glQueryCounter
        assert self._queries is not None
        at = 2 + 2 * len(self._stamps)
        begin, end = self._queries[at], self._queries[at + 1]
        if key not in self.info:
            self.info[key] = label()
        self._inside = True
        counted = self._counting and len(self._fragments) < DRAW_STAMPS
        if counted:
            from OpenGL.GL import glBeginQuery
            fragments, passed = self._counters[2 * len(self._fragments)], self._counters[2 * len(self._fragments) + 1]
            glBeginQuery(FRAGMENT_INVOCATIONS, fragments)
            glBeginQuery(SAMPLES_PASSED, passed)
        glQueryCounter(begin, GL_TIMESTAMP)
        try:
            return inner(*args, **named)
        finally:
            glQueryCounter(end, GL_TIMESTAMP)
            if counted:
                from OpenGL.GL import glEndQuery
                glEndQuery(SAMPLES_PASSED)
                glEndQuery(FRAGMENT_INVOCATIONS)
                self._fragments.append((key, fragments, passed))
            self._inside = False
            self._stamps.append((key, begin, end))

    def describe(self, method: str, args: tuple[Any, ...], named: Mapping[str, Any]) -> tuple[Any, Any]:
        """The key of the draw a call of ``method`` with ``args`` and ``named`` makes, and a function that says what the draw is."""
        if method == 'draw_planned':
            planned, mode = args[1], args[4]
            return planned.draw, functools.partial(self._planned, [planned], mode, 'draw')
        if method == 'draw_run':
            rows, mode = args[1], args[4]
            return rows[0].draw, functools.partial(self._planned, list(rows), mode, 'run of %d' % len(rows))
        if method == 'draw_own':
            return args[1], functools.partial(self._plain, args[3], 'own')
        if method == 'Render':
            return args[0], functools.partial(self._plain, named.get('mode', args[1] if len(args) > 1 else None), 'shape', args[0])
        return args[1], functools.partial(self._plain, None, 'instanced')

    def _plain(self, mode: Any, kind: str, node: Any = None) -> dict[str, Any]:
        path = getattr(mode, 'renderPath', None)
        return {'name': shape_name(path) if path else str(getattr(node, 'DEF', None) or type(node).__name__), 'kind': kind}

    def _planned(self, rows: list[Any], mode: Any, kind: str) -> dict[str, Any]:
        head = rows[0]
        mesh = head.piece.mesh if head.piece is not None else None
        triangles = 0
        for row in rows:
            made = row.piece.mesh if row.piece is not None else None
            if made is not None:
                triangles += (len(made.indices) if made.indices is not None else len(made.positions)) // 3
        maps = head.look.maps or {}
        sizes = [holder.imageSize() for holder in maps.values() if hasattr(holder, 'imageSize')]
        share = 0.0
        if mesh is not None and mesh.positions is not None and len(mesh.positions):
            share = screen_share(self._box(mesh), mode.matrix, mode.projection)
        variant = head.variant
        return {'name': shape_name(getattr(mode, 'renderPath', None)), 'kind': kind, 'maps': len(maps), 'map_mib': texture_mib(sizes), 'triangles': triangles, 'share': round(share, 4),
                'program': str(getattr(variant, 'features', None) or getattr(variant, 'name', None) or variant)[:60]}

    def _box(self, mesh: Any) -> Any:
        import numpy as np
        found = self._boxes.get(mesh)
        if found is None:
            low, high = mesh.positions.min(axis=0), mesh.positions.max(axis=0)
            found = self._boxes[mesh] = np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
        return found

    def read(self) -> None:
        """Take the frame's stamps, after the GPU has finished it."""
        import ctypes

        from OpenGL.GL import GL_QUERY_RESULT, glGetQueryObjectui64v

        def milliseconds(begin: int, end: int) -> float:
            first, last = ctypes.c_uint64(), ctypes.c_uint64()
            glGetQueryObjectui64v(begin, GL_QUERY_RESULT, first)
            glGetQueryObjectui64v(end, GL_QUERY_RESULT, last)
            return (last.value - first.value) / 1e6
        for key, begin, end in self._stamps:
            self.samples.setdefault(key, []).append(milliseconds(begin, end))
        for key, fragments, passed in self._fragments:
            ran, kept = ctypes.c_uint64(), ctypes.c_uint64()
            glGetQueryObjectui64v(fragments, GL_QUERY_RESULT, ran)
            glGetQueryObjectui64v(passed, GL_QUERY_RESULT, kept)
            self.counts.setdefault(key, []).append((ran.value, kept.value))
        if self._opaque is not None:
            self.opaque.append(milliseconds(*self._opaque))

    def report(self, top: int = 15) -> dict[str, Any]:
        """:func:`rank_draws` of the frames read, with the median time of the opaque pass as ``opaque_ms``."""
        import numpy as np
        found = rank_draws(self.samples, self.info, top, self.counts, self.pixels)
        found['opaque_ms'] = round(float(np.median(self.opaque)), 3) if self.opaque else None
        return found


def install_ablations(environ: Mapping[str, str]) -> None:
    """Make the changes to the drawing that ``environ``'s ``FRAME_BENCH_`` variables ask for, in the process that draws.

    ``HIDE`` is a pattern: the lit draws of a shape whose name (:func:`shape_name`) matches are not made.  ``HIDE_SKY`` leaves the sky out, as
    a black background.  ``WHITE_TEXTURES`` has every 2D texture that is given an image hold a white texel in place of it, so that the maps read
    cost the fetch and not the memory.
    """
    import importlib
    pattern = environ.get('FRAME_BENCH_HIDE')
    if pattern:
        found = re.compile(pattern)
        for module, owner, method, mode_at in (('OpenGLContext.passes.shapedraw', 'ShapeDrawMixin', 'draw_planned', 4),
                                               ('OpenGLContext.passes.shapedraw', 'ShapeDrawMixin', 'draw_run', 4)):
            klass = getattr(importlib.import_module(module), owner)
            inner = getattr(klass, method)

            def hidden(*args: Any, __inner: Any = inner, __at: int = mode_at, **named: Any) -> Any:
                if found.search(shape_name(getattr(args[__at], 'renderPath', None))):
                    return None
                return __inner(*args, **named)
            setattr(klass, method, hidden)
    if environ.get('FRAME_BENCH_RASTERIZER_DISCARD'):
        _discard_opaque_rasterization(importlib.import_module('OpenGLContext.passes._flat').FlatPass)
    if environ.get('FRAME_BENCH_HIDE_SKY'):
        flat = importlib.import_module('OpenGLContext.passes._flat').FlatPass
        flat.currentBackground = lambda self, *args, **named: None  # type: ignore[method-assign]  # the bench swaps the method on the class
    unmapped = unmapped_fragment(tuple(name for name in environ.get('FRAME_BENCH_NO_MAPS', '').split(',') if name))
    edits = [name for name in environ.get('FRAME_BENCH_SHADER_EDITS', '').split(',') if name]
    edited = edited_fragment(edits) if edits else unmapped
    for variable, edit in (('FRAME_BENCH_FLAT_SHADER', flat_fragment), ('FRAME_BENCH_NO_DISCARD', undiscarded_fragment),
                           ('FRAME_BENCH_NO_MAPS', unmapped), ('FRAME_BENCH_SHADER_EDITS', edited)):
        if environ.get(variable):
            # A module that imported the loader after the first was changed holds the changed one.
            for module in ('OpenGLContext.passes.shadersource', 'OpenGLContext.passes.shaderpass', 'OpenGLContext.passes.pbrpass'):
                module_object = importlib.import_module(module)
                if not getattr(module_object.load_fragment_source, 'edited_by', None) == edit.__name__:
                    module_object.load_fragment_source = edit(module_object.load_fragment_source)
    if environ.get('FRAME_BENCH_WHITE_TEXTURES'):
        import numpy as np
        resources = importlib.import_module('OpenGLContext.backends.common.resources')
        texture = resources.Texture
        specified = texture.specify

        def white(self: Any, width: int, height: int, format: Any, texels: Any = None, *args: Any, **named: Any) -> Any:
            if texels is None or self.kind.name != 'TEXTURE_2D' or width <= 1 or height <= 1:
                return specified(self, width, height, format, texels, *args, **named)
            if named.get('level', 0):
                return None
            return specified(self, 1, 1, format, np.full((1, 1, np.asarray(texels).shape[-1]), 255, dtype=np.uint8), *args, **named)
        texture.specify = white  # type: ignore[method-assign]  # the bench swaps the method on the class


def _discard_opaque_rasterization(flat: Any) -> None:
    """Make the opaque draws of ``flat`` (the GL pass) with ``GL_RASTERIZER_DISCARD`` on: the CPU issues them and the vertex stage runs, and no fragment does."""
    from OpenGL.GL import GL_RASTERIZER_DISCARD, glDisable, glEnable
    inner = flat._shaderRenderOpaque

    def discarded(self: Any, *args: Any, **named: Any) -> Any:
        glEnable(GL_RASTERIZER_DISCARD)
        try:
            return inner(self, *args, **named)
        finally:
            glDisable(GL_RASTERIZER_DISCARD)
    flat._shaderRenderOpaque = discarded


#: The lines of the lit fragment shader (the alpha test and the end of its ``#if``) after which ``flat-shader`` ends it, and what it ends it with: the base colour read, the alpha test made, and the fragment written with no lighting.
FLAT_AFTER = 'if (alphaMode == 1 && alpha < alphaCutoff) discard;  // MASK\n#endif'
FLAT_END = '    fragColor = vec4(albedo, 1.0); fragObjectId = vec4(0.0); return;'


def flat_fragment(load: Any) -> Any:
    """``load`` (``load_fragment_source``) made to end the lit shader at :data:`FLAT_AFTER`, so that a draw costs its texture read, its alpha test and its fill.

    ``ValueError`` where the shader has no such line, so that a measurement is not of a shader the ablation did not change.
    """
    @functools.wraps(load)
    def loaded(filename: str, *args: Any, **named: Any) -> str:
        source = load(filename, *args, **named)
        if filename != 'pbr.frag':
            return source
        if FLAT_AFTER not in source:
            raise ValueError('pbr.frag has no line %r to end the flat shader at' % FLAT_AFTER)
        return source.replace(FLAT_AFTER, FLAT_AFTER + '\n' + FLAT_END, 1)
    loaded.edited_by = flat_fragment.__name__  # type: ignore[attr-defined] # a mark the ablation reads
    return loaded


def undiscarded_fragment(load: Any) -> Any:
    """``load`` (``load_fragment_source``) made to leave every ``discard`` out of the lit shader and the shaders it includes, so that no draw has one.

    The alpha-tested cards then draw as solid quads; what the ablation measures is the opaque draws, which an early depth test may then reject.
    """
    @functools.wraps(load)
    def loaded(filename: str, *args: Any, **named: Any) -> str:
        source = load(filename, *args, **named)
        if filename != 'pbr.frag':
            return source
        found = re.subn(r'\bdiscard\s*;', ';', source)
        if not found[1]:
            raise ValueError('pbr.frag has no discard to leave out')
        return found[0]
    loaded.edited_by = undiscarded_fragment.__name__  # type: ignore[attr-defined] # a mark the ablation reads
    return loaded


def unmapped_fragment(names: Sequence[str]) -> Any:
    """The edit of ``load`` (``load_fragment_source``) that has the lit shader read none of the maps ``names`` (``hasNormal`` and the like), as a material without them is drawn

    ``ValueError`` where the shader defines no such name. A map that is not read is not fetched, so what the ablation measures is the fetch and what is done with it.
    """
    def edit(load: Any) -> Any:
        @functools.wraps(load)
        def loaded(filename: str, *args: Any, **named: Any) -> str:
            source = load(filename, *args, **named)
            if filename != 'pbr.frag':
                return source
            for name in names:
                source, found = re.subn(r'#define %s \(\(materialTextures & \d+\) != 0\)' % re.escape(name), '#define %s false' % name, source)
                if not found:
                    raise ValueError('pbr.frag has no map %r to leave out' % name)
            return source
        loaded.edited_by = 'unmapped_fragment'  # type: ignore[attr-defined] # a mark the ablation reads
        return loaded
    edit.__name__ = 'unmapped_fragment'
    return edit


#: Edits of the lit fragment shader's source that ``ablate`` makes, each a list of ``(text, replacement)``: every ``text`` occurs once in
#: ``pbr.frag`` and its includes.  An ``end-`` edit ends the shader after the stage it names, writing a colour that depends on what the stage
#: computed so that the compiler keeps the stage; the cost of a stage is the difference between two of them.
SHADER_EDITS: dict[str, list[tuple[str, str]]] = {
    'end-normal': [('    float NcdotV = max(dot(Nc, V), 1e-4);',
                    '    float NcdotV = max(dot(Nc, V), 1e-4);\n'
                    '    fragColor = vec4(albedo * NdotV + N * 0.01 + V * 0.001 + vec3(zoneAll * 0.001 + NcdotV * 0.001), alpha);\n'
                    '    fragObjectId = vec4(0.0); return;')],
    # No shadow map is read: every light's shadow factor is 1.
    'no-shadow-reads': [('shade = shadowOfLight(slot);', 'shade = 1.0;')],
    'end-lights': [('    // --- ambient / environment reflection.',
                    '    fragColor = vec4(albedo * 0.001 + LoDiffuse + LoSpecular + LoSheen, alpha);\n'
                    '    fragObjectId = vec4(0.0); return;\n'
                    '    // --- ambient / environment reflection.')],
    'end-ambient': [('    vec3 diffuseTerm = ambDiffuse + LoDiffuse;',
                     '    fragColor = vec4(ambDiffuse + ambSpecular + LoDiffuse + LoSpecular, alpha);\n'
                     '    fragObjectId = vec4(0.0); return;\n'
                     '    vec3 diffuseTerm = ambDiffuse + LoDiffuse;')],
    'end-compose': [('    color *= cameraExposure;',
                     '    fragColor = vec4(color, alpha);\n'
                     '    fragObjectId = vec4(0.0); return;\n'
                     '    color *= cameraExposure;')],
    # The light loop with no reflection lobes: the walk, the attenuation and the shadow factor are read and summed.
    'lights-walk': [('        if (NdotL <= 0.0) continue;      // the reflection lobes need a front-lit face',
                     '        { LoDiffuse += radianceBase * NdotL; continue; }')],
    # One tap of the shadow map for every shadowed light.
    'shadow-1tap': [('    int r = int(clamp(ceil(radiusTexels * 0.5), 1.0, float(PCF_MAX_RADIUS)));', '    int r = 0;'),
                    ('    float spacing = radiusTexels / float(r);', '    float spacing = 0.0;')],
    # Every directional light reads its finest cascade: the cascade choice and the spread of the reads over four maps are what it leaves out.
    'shadow-cascade-0': [('        index += c;', '        index += 0;')],
    # Every draw is outside every zone: the loops over a draw's zone layers are left out of the environment lookups.
    'no-zone-probes': [('uniform int zoneLayers;', '#define zoneLayers 0\n//')],
    # The material's block is read where a factor is used and not copied into the shader's own record when it starts: the registers
    # that record holds through the whole program are left out.
    'material-direct': [('Material _M;', '#define _M materials[vMaterialIndex]'), ('    _M = materials[vMaterialIndex];\n', '')],
    # The frame is never written as linear HDR for the bloom composite: the inverse tone curves that take a displayed colour back are left out.
    'const-hdr': [('uniform bool hdrOutput;', 'const bool hdrOutput = false;')],
    # No draw has a lightmap, in a program that holds the code that reads one.
    'const-lightmap': [('#define hasLightmap ((materialTextures & 32) != 0)', '#define hasLightmap false')],
    # The eager shadow slots are resolved before the material's maps and the lobes are worked out, in place of just before the light walk.
    'early-shadows': [('#if SHADOW_READS_EAGER\n'
                       '    // Every slot\'s shadow map is read before the walk, so the reads are in flight while the lights are summed.\n'
                       '    float lightShadow[MAX_LIGHTS];\n'
                       '    resolveShadows(lightShadow);\n'
                       '#endif\n', ''),
                      ('    float metallic = metallicFactor;\n    float roughness = roughnessFactor;\n    if (specGlossMode) {',
                       '#if SHADOW_READS_EAGER\n    float lightShadow[MAX_LIGHTS];\n    resolveShadows(lightShadow);\n#endif\n'
                       '    float metallic = metallicFactor;\n    float roughness = roughnessFactor;\n    if (specGlossMode) {')],
    # The water's ripple, which every lit program holds, left out.
    'no-ripple': [('    if (!waveEnabled || waveSteepness <= 0.0) { return vec2(0.0); }', '    return vec2(0.0);')],
}
#: Constants the lit shader's macros take, for ``const-`` ablations: the code a constant makes dead is left out of the program, so the difference
#: from the baseline is what the code costs a program that never takes it.
SHADER_CONSTANTS: dict[str, dict[str, str]] = {
    'const-modes': {'specGlossMode': 'false', 'bakedLightMode': 'false', 'volumeScatterMode': 'false', 'displayedMode': 'false', 'dispersion': '0.0'},
    'pcf-loop': {'PCF_UNROLL_3X3': '0'},
    'shadow-unrolled': {'SHADOW_SLOT_LOOP': '0'},
}


def edited_fragment(names: Sequence[str]) -> Any:
    """The edit of ``load`` (``load_fragment_source``) that makes the changes ``names`` give: the :data:`SHADER_EDITS` and :data:`SHADER_CONSTANTS`

    ``ValueError`` where a name is in neither, or where a text an edit replaces is not in the shader exactly once.
    """
    unknown = [name for name in names if name not in SHADER_EDITS and name not in SHADER_CONSTANTS]
    if unknown:
        raise ValueError('no shader edit %s' % ', '.join(unknown))

    def edit(load: Any) -> Any:
        @functools.wraps(load)
        def loaded(filename: str, *args: Any, **named: Any) -> str:
            source = load(filename, *args, **named)
            if filename != 'pbr.frag':
                return source
            for name in names:
                if name == 'shadow-unrolled':
                    # The slots written out are four; a program of more slots has them read in the loop.
                    source = re.sub(r'^#define MAX_SHADOW_LIGHTS \d+$', '#define MAX_SHADOW_LIGHTS 4', source, flags=re.MULTILINE)
                for old, new in SHADER_EDITS.get(name, ()):
                    if source.count(old) != 1:
                        raise ValueError('pbr.frag has %d of the text %r that %s replaces' % (source.count(old), old, name))
                    source = source.replace(old, new, 1)
                for macro, value in SHADER_CONSTANTS.get(name, {}).items():
                    source, found = re.subn(r'^#define %s\b.*$' % re.escape(macro), '#define %s %s' % (macro, value), source, flags=re.MULTILINE)
                    if found != 1:
                        raise ValueError('pbr.frag defines %r %d times, which %s makes %s' % (macro, found, name, value))
            return source
        loaded.edited_by = 'edited_fragment'  # type: ignore[attr-defined] # a mark the ablation reads
        return loaded
    edit.__name__ = 'edited_fragment'
    return edit


#: The ``GL_NVX_gpu_memory_info`` queries, in kilobytes (the count of evictions is a count): the card's own memory, what the driver may use, what is free, and the evictions.
NVX_MEMORY = {'dedicated': 0x9047, 'total': 0x9048, 'free': 0x9049, 'evictions': 0x904A, 'evicted': 0x904B}


def memory_report(read: Any) -> Optional[dict[str, int]]:
    """The video memory of the card in MiB (``dedicated``, ``total``, ``used``) and the evictions so far (``evictions``, ``evicted``), from ``read(query)`` of :data:`NVX_MEMORY`.

    None where ``read`` raises, for a driver that has no ``GL_NVX_gpu_memory_info``.  A card that evicts textures from its memory while a scene draws is
    paging them back from the host's, a cost per frame that no setting of the frame changes.
    """
    try:
        found = {name: int(read(token)) for name, token in NVX_MEMORY.items()}
    except Exception:
        return None
    return {'dedicated_mib': found['dedicated'] // 1024, 'total_mib': found['total'] // 1024, 'used_mib': (found['total'] - found['free']) // 1024,
            'evictions': found['evictions'], 'evicted_mib': found['evicted'] // 1024}


def gl_memory() -> Optional[dict[str, int]]:
    """:func:`memory_report` of the current GL context."""
    from OpenGL.GL import glGetError, glGetIntegerv
    from OpenGL.GL.NVX import gpu_memory_info

    def read(token: int) -> int:
        if not gpu_memory_info.glInitGpuMemoryInfoNVX():
            raise RuntimeError('no GL_NVX_gpu_memory_info')
        value = int(glGetIntegerv(token))
        if glGetError():
            raise RuntimeError('the driver does not answer %#x' % token)
        return value
    return memory_report(read)


def shape_name(path: Any) -> str:
    """What the last two named nodes of a scene ``path`` are called, joined with ``/``."""
    names = []
    for node in path or ():
        for attribute in ('name', 'DEF', 'defName'):
            value = getattr(node, attribute, None)
            if isinstance(value, str) and value:
                names.append(value)
                break
    return '/'.join(names[-2:]) or '-'


#: What ``FRAME_BENCH_STAMP_SYNC`` may say a stamp does to the command stream: nothing, send it to the GPU, or wait for the GPU to reach it.
STAMP_SYNC_MODES = ('', 'flush', 'finish')


def stamp_sync_mode(environ: Mapping[str, str]) -> str:
    """The ``FRAME_BENCH_STAMP_SYNC`` of ``environ``: ``''``, ``'flush'`` or ``'finish'``; anything else raises ``ValueError``.

    A driver that holds commands until a batch is full executes a stamp when the batch is sent, so the span between two stamps with no GPU
    work between them still counts the time the CPU took to issue the next batch.  ``flush`` sends the commands after each stamp, which
    moves each stamp to the moment it was issued.  ``finish`` also waits for the GPU before each stage begins and after it ends, so a span
    is the GPU's own time for the stage with nothing queued behind it.  The frame is slower by the waits; the spans are what each stage costs.
    """
    mode = environ.get('FRAME_BENCH_STAMP_SYNC', '')
    if mode not in STAMP_SYNC_MODES:
        raise ValueError('FRAME_BENCH_STAMP_SYNC is %r; it may be %s' % (mode, ', '.join(repr(m) for m in STAMP_SYNC_MODES)))
    return mode


def _stamp_gl_stages(state: dict[str, Any]) -> None:
    """Put a GPU timestamp before and after each stage of the GL pass that the CPU stage list names, in the order they run."""
    import importlib

    from OpenGL.GL import GL_TIMESTAMP, glFinish, glFlush, glQueryCounter
    sync = stamp_sync_mode(os.environ)
    for stage in GL_STAGES:
        module, rest = stage.split(':')
        owner_name, method = rest.split('.')
        owner = getattr(importlib.import_module(module), owner_name)
        inner = getattr(owner, method)

        def stamped(*args: Any, __inner: Any = inner, __name: str = method, **named: Any) -> Any:
            if not state.get('timing') or state['used'] >= 256 or state['queries'] is None:
                return __inner(*args, **named)
            begin, end = state['queries'][2 + 2 * state['used']], state['queries'][3 + 2 * state['used']]
            state['used'] += 1
            if sync == 'finish':
                glFinish()
            glQueryCounter(begin, GL_TIMESTAMP)
            if sync:
                glFlush()
            try:
                return __inner(*args, **named)
            finally:
                if sync == 'finish':
                    glFinish()
                glQueryCounter(end, GL_TIMESTAMP)
                if sync:
                    glFlush()
                state['stamps'].append((__name, begin, end))
        setattr(owner, method, stamped)


if __name__ == '__main__':
    sys.exit(main())
