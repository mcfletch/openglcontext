#! /usr/bin/env python
"""Run the demo commands on each graphics API: whether each draws, how fast, and a picture of what it drew.

::

    python scripts/demo_sweep.py list
    python scripts/demo_sweep.py run --out DIR                                  # every demo, on GL, GLES, Vulkan and with rays
    python scripts/demo_sweep.py run --out DIR --demos lod,cloth --modes gl,rays
    python scripts/demo_sweep.py run --out DIR --demo "forest=openglcontext_forest_demo.run"      # another project's command
    python scripts/demo_sweep.py report DIR                                     # the table again

A demo is a module with a ``main()`` and its arguments; :data:`DEMOS` holds the engine's ``oglc-*`` commands.  A mode is an API, or
``rays``: Vulkan with traced shadows, reflections, occlusion and bounce light (:data:`RAYS`).

A measurement is a process of its own, offscreen at ``--size``.  The demo's own main loop runs, drawing every pass of the loop
whether or not anything moved, for ``--settle`` seconds after its loads are done; then ``--seconds`` of frames are timed between
two waits for the GPU, and the picture is written to ``DIR/<demo>-<mode>.jpg``.  The rate is what the loop sustains, the demo's own
simulation included, with no display to pace it.  The quality ladder is pinned (``OPENGLCONTEXT_QUALITY_TARGET_MS=100``), so a
rate is that of full quality.

``DIR/results.jsonl`` has a line a measurement: ``fps`` and ``ms``, the ``device``, ``errors`` (records logged at ERROR or above, as
the context catches what a node's draw raises), the picture's ``spread`` (the standard deviation of its values, 0 for a blank one),
and ``error`` where there was no measurement.  ``DIR/<demo>-<mode>.log`` is what the process printed.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import importlib
import json
import logging
import os
import runpy
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

#: The name of each demo, its module and its arguments.
DEMOS: dict[str, tuple[str, ...]] = {
    'gltf': ('OpenGLContext.bin.gltf_demo',),
    'terrain': ('OpenGLContext.bin.terrain_view',),
    'lorentz': ('OpenGLContext.bin.lorentz',),
    'ui': ('OpenGLContext.bin.ui_demo',),
    'mirrors': ('OpenGLContext.bin.mirrors_demo',),
    'lighting-lab': ('OpenGLContext.bin.lighting_lab',),
    'audio': ('OpenGLContext.bin.audio_demo',),
    'physics-events': ('OpenGLContext.bin.physics_events_demo',),
    'ragdoll': ('OpenGLContext.bin.ragdoll_demo',),
    'cloth': ('OpenGLContext.bin.cloth_demo',),
    'zones': ('OpenGLContext.bin.zones_demo',),
    'lod': ('OpenGLContext.bin.lod_demo',),
    'cover': ('OpenGLContext.bin.cover_demo',),
    'deformer': ('OpenGLContext.bin.deformer_demo',),
    'x3d': ('OpenGLContext.bin.x3d_demo',),
    'x3d-nurbs': ('OpenGLContext.bin.x3d_nurbs',),
    'x3d-rigidbody': ('OpenGLContext.bin.x3d_rigidbody',),
    'x3d-shaders': ('OpenGLContext.bin.x3d_shaders_demo',),
    'x3d-particles': ('OpenGLContext.bin.x3d_particles',),
    'x3d-splats': ('OpenGLContext.bin.x3d_splats',),
    'x3d-materials': ('OpenGLContext.bin.x3d_materials',),
    'x3d-sound': ('OpenGLContext.bin.x3d_sound',),
    'x3d-volume': ('OpenGLContext.bin.x3d_volume',),
    'x3d-layering': ('OpenGLContext.bin.x3d_layering',),
    'x3d-movie': ('OpenGLContext.bin.x3d_movie',),
}

#: What the ``rays`` mode sets, over Vulkan.
RAYS = {
    'OPENGLCONTEXT_SHADOW_METHOD': 'rays', 'OPENGLCONTEXT_REFLECTIONS': 'rays', 'OPENGLCONTEXT_AO': 'rays',
    'OPENGLCONTEXT_GI': 'rays', 'OPENGLCONTEXT_EMISSIVE_LIGHTS': '1',
}
MODES = ('gl', 'gles', 'vulkan', 'rays')
ALL_MODES = (*MODES, 'webgpu')
RESULT = 'DEMO-SWEEP '


def environment(base: Mapping[str, str], mode: str, system: str = sys.platform) -> dict[str, str]:
    """The environment a demo runs in on ``mode``."""
    if mode not in ALL_MODES:
        raise ValueError('the modes are %s, not %r' % (', '.join(ALL_MODES), mode))
    found = {**base, 'OPENGLCONTEXT_API': 'vulkan' if mode == 'rays' else mode, 'OPENGLCONTEXT_BACKEND': 'offscreen',
             'OPENGLCONTEXT_NO_VSYNC': '1', 'OPENGLCONTEXT_QUALITY_TARGET_MS': '100'}
    if mode == 'rays':
        found.update(RAYS)
    if mode in ('gl', 'gles') and system == 'linux':
        found.update({'EGL_PLATFORM': 'surfaceless', 'PYOPENGL_PLATFORM': 'egl', 'OPENGLCONTEXT_BACKEND': 'egl'})
    if system == 'linux':
        for name in ('DISPLAY', 'WAYLAND_DISPLAY'):
            found.pop(name, None)
    return found


def command_for(command: Sequence[str], mode: str) -> list[str]:
    """``command`` with ``{api}`` in its arguments made the API of ``mode``, for a demo that takes its API as an option."""
    return [word.replace('{api}', environment({}, mode)['OPENGLCONTEXT_API']) for word in command]


def parse_demo(text: str) -> tuple[str, tuple[str, ...]]:
    """``name=module arg arg`` as a name and the entry of :data:`DEMOS` for it."""
    name, _equals, command = text.partition('=')
    words = command.split()
    if not name or not words:
        raise argparse.ArgumentTypeError('a demo is NAME=MODULE [ARGUMENT ...], not %r' % (text,))
    return name, tuple(words)


def drawn_with(gl: bool, device: str) -> str:
    """The API of a context, from whether it draws with GL and from ``device``, its device's description or its GL version."""
    if gl:
        return 'gles' if 'OpenGL ES' in device else 'gl'
    return 'vulkan' if '(Vulkan ' in device else 'webgpu'


def device_faults(device: Any) -> list[str]:
    """What a device that is not GL says went wrong: that it was lost, and what the validation layer reported where it is on."""
    lost = getattr(device, 'lost', None)
    return [*(['device lost: %s' % lost] if isinstance(lost, str) else []), *getattr(device, 'messages', ())]


class FrameTimer:
    """When a run's timing starts and ends: ``settle`` seconds after the first frame with nothing loading, for ``seconds``."""

    def __init__(self, settle: float, seconds: float, patience: float = 120.0) -> None:
        self.settle, self.seconds, self.patience = settle, seconds, patience
        self.first: float | None = None
        self.loaded: float | None = None
        self.began: float | None = None
        self.frames = 0

    def before(self, now: float, loading: bool) -> bool:
        """Called before each frame; whether timing starts with this one."""
        if self.first is None:
            self.first = now
        if self.loaded is None and (not loading or now - self.first > self.patience):
            self.loaded = now
        if self.began is None and self.loaded is not None and now - self.loaded >= self.settle:
            self.began = now
            return True
        return False

    def after(self, now: float) -> bool:
        """Called after each frame; whether the last of those timed is done."""
        if self.began is None:
            return False
        self.frames += 1
        return now - self.began >= self.seconds and self.frames >= 5

    def rate(self, now: float) -> dict[str, float]:
        assert self.began is not None
        length = now - self.began
        return {'fps': round(self.frames / length, 1), 'ms': round(1000.0 * length / self.frames, 2), 'frames': self.frames}


class ErrorCount(logging.Handler):
    """The records logged at ERROR or above: how many, and the first few."""

    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.count = 0
        self.first: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.count += 1
        if len(self.first) < 3:
            self.first.append('%s: %s' % (record.name, record.getMessage()[:300]))


def worker(spec: Mapping[str, Any]) -> int:
    """Run the demo in this process, time it, write its picture and the result line, and end the process."""
    from OpenGLContext.context import Context
    from OpenGLContext.processexit import flush_and_exit
    from OpenGLContext.testing.scenes import drawn_image
    from PIL import Image

    logging.basicConfig(level=logging.WARNING)
    errors = ErrorCount()
    logging.getLogger().addHandler(errors)
    timer = FrameTimer(spec['settle'], spec['seconds'])
    size = tuple(spec['size'])
    resolve, draw = Context.resolveDefinition.__func__, Context.OnDraw  # type: ignore[attr-defined]  # a classmethod's function
    reading = []

    def resolved(cls: Any, definition: Any = None, **named: Any) -> Any:
        found = resolve(cls, definition, **named)
        found.size, found.fullscreen, found.windowsystem = size, False, os.environ['OPENGLCONTEXT_BACKEND']
        return found

    def library() -> Any:
        return importlib.import_module('OpenGL.GLES3' if spec['mode'] == 'gles' else 'OpenGL.GL')

    def idle(context: Any) -> None:
        if context.windowsystem.drawsWithGL:
            library().glFinish()
        else:
            getattr(context.windowsystem.device, 'wait_idle', lambda: None)()

    def device(context: Any) -> str:
        if context.windowsystem.drawsWithGL:
            return ' '.join(library().glGetString(name).decode() for name in (library().GL_RENDERER, library().GL_VERSION))
        return str(context.windowsystem.device.description)

    def on_draw(context: Any, *arguments: Any, **named: Any) -> Any:
        if reading:
            return draw(context, *arguments, **named)
        if timer.before(time.perf_counter(), bool(context.loadsPending())):
            idle(context)
            timer.began = time.perf_counter()
        named['force'] = 1
        result = draw(context, **named)
        if timer.after(time.perf_counter()):
            idle(context)
            gl = bool(context.windowsystem.drawsWithGL)
            faults = [] if gl else device_faults(context.windowsystem.device)
            found = {**timer.rate(time.perf_counter()), 'device': device(context), 'errors': errors.count + len(faults),
                     'logged': (list(dict.fromkeys(faults)) + errors.first)[:3]}
            found['api'] = drawn_with(gl, found['device'])
            for text, times in collections.Counter(faults).items():
                print('%d times: %s' % (times, text), flush=True)
            reading.append(True)
            image = drawn_image(context)
            found['spread'] = round(float(image.std()), 2)
            Image.fromarray(image).save(spec['picture'], quality=88)
            print(RESULT + json.dumps(found), flush=True)
            flush_and_exit(0)
        return result

    Context.resolveDefinition = classmethod(resolved)  # type: ignore[assignment, method-assign]  # the sweep sizes the window of any demo
    Context.OnDraw = on_draw  # type: ignore[method-assign]  # and times its frames
    Context.wantsMoreFrames = lambda self, *a: True  # type: ignore[method-assign]  # and draws whether or not anything moved
    module, *rest = spec['command']
    sys.argv = [module, *rest]
    if module.endswith('.py'):
        sys.path.insert(0, os.path.dirname(module))
        runpy.run_path(module, run_name='__main__')
        return 0
    importlib.import_module(module).main()
    return 0


def run(name: str, command: Sequence[str], mode: str, options: argparse.Namespace) -> dict[str, Any]:
    """The result of one demo on one mode, from a process of its own."""
    stem = options.out / ('%s-%s' % (name, mode))
    spec = {'command': command_for(command, mode), 'mode': mode, 'size': options.size, 'settle': options.settle, 'seconds': options.seconds,
            'picture': str(stem.with_suffix('.jpg').resolve())}
    found: dict[str, Any] = {'demo': name, 'mode': mode}
    try:
        done = subprocess.run([sys.executable, os.path.abspath(__file__), 'worker', json.dumps(spec)], env=environment(os.environ, mode),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace',
                              timeout=options.timeout)
        text, status = done.stdout, done.returncode
    except subprocess.TimeoutExpired as failure:
        held = failure.stdout or b''
        text, status = held.decode('utf-8', 'replace') if isinstance(held, bytes) else held, None
    stem.with_suffix('.log').write_text(text, encoding='utf-8')  # noqa: OGC121 a log for a person, not a file another run reads
    lines = [line for line in text.splitlines() if line.startswith(RESULT)]
    if lines:
        found.update(json.loads(lines[-1][len(RESULT):]))
        if status:
            found['error'] = 'measured, then exit status %s' % (status,)
        elif found['api'] != environment({}, mode)['OPENGLCONTEXT_API']:
            found['error'] = 'drew with %s: the demo chooses its own API' % (found.pop('api'),)
            del found['fps']
    else:
        last = [line for line in text.splitlines() if line.strip()][-1:]
        found['error'] = '%s: %s' % ('no result in %d s' % options.timeout if status is None else 'exit status %s' % status, ''.join(last)[:200])
    return found


def table(rows: Iterable[Mapping[str, Any]]) -> str:
    """Frames a second, a demo a row and a mode a column; ``!`` marks one that logged errors and ``blank`` an empty picture."""
    held = {(row['demo'], row['mode']): row for row in rows}
    demos = list(dict.fromkeys(demo for demo, _mode in held))
    modes = [mode for mode in ALL_MODES if any(mode == each for _demo, each in held)]

    def cell(row: Mapping[str, Any] | None) -> str:
        if row is None:
            return '-'
        if 'fps' not in row:
            return 'FAILED'
        if not row['spread']:
            return 'blank'
        return '%.0f%s' % (row['fps'], '!' if row['errors'] or 'error' in row else '')

    lines = ['%-20s' % 'demo' + ''.join('%10s' % mode for mode in modes)]
    lines += ['%-20s' % demo + ''.join('%10s' % cell(held.get((demo, mode))) for mode in modes) for demo in demos]
    lines += ['', *('%s on %s: %s' % (row['demo'], row['mode'], row.get('error') or row['logged'][0]) for row in held.values()
                    if 'error' in row or row.get('errors'))]
    return '\n'.join(lines)


def read(directory: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (directory / 'results.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]


def _size(text: str) -> tuple[int, int]:
    width, _x, height = text.partition('x')
    return int(width), int(height)


def parser() -> argparse.ArgumentParser:
    found = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    commands = found.add_subparsers(dest='action', required=True)
    commands.add_parser('list', help='the demos')
    runs = commands.add_parser('run', help='measure')
    runs.add_argument('--out', type=Path, required=True, help='the directory of the results, added to where it exists')
    runs.add_argument('--demos', default=','.join(DEMOS), help='a comma list of the names list prints (default: all; "" for none)')
    runs.add_argument('--demo', type=parse_demo, action='append', default=[], metavar='"NAME=MODULE [ARGUMENT ...]"',
                      help='another command: a module with a main(), or a .py file; {api} in an argument is the API of the mode')
    runs.add_argument('--modes', default=','.join(MODES), help='a comma list of %s (default: %%(default)s)' % ', '.join(ALL_MODES))
    runs.add_argument('--size', type=_size, default=(1920, 1080), help='WIDTHxHEIGHT (default 1920x1080)')
    runs.add_argument('--settle', type=float, default=6.0, help='seconds drawn before timing (default %(default)s)')
    runs.add_argument('--seconds', type=float, default=4.0, help='seconds timed (default %(default)s)')
    runs.add_argument('--timeout', type=float, default=240.0, help='seconds a measurement may take (default %(default)s)')
    reports = commands.add_parser('report', help='the table of a run')
    reports.add_argument('directory', type=Path)
    workers = commands.add_parser('worker')
    workers.add_argument('spec', type=json.loads)
    return found


def main(argv: Sequence[str] | None = None) -> int:
    options = parser().parse_args(argv)
    if options.action == 'worker':
        return worker(options.spec)
    if options.action == 'list':
        print('\n'.join('%-20s %s' % (name, ' '.join(command)) for name, command in DEMOS.items()))
        return 0
    if options.action == 'report':
        print(table(read(options.directory)))
        return 0
    chosen = {**{name: DEMOS[name] for name in options.demos.split(',') if name}, **dict(options.demo)}
    options.out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for name, command in chosen.items():
        for mode in options.modes.split(','):
            row = run(name, command, mode, options)
            failed += 'error' in row
            with open(options.out / 'results.jsonl', 'a', encoding='utf-8') as out:
                out.write(json.dumps(row) + '\n')
            print('%-20s %-8s %s' % (name, mode, row.get('error') or '%7.1f fps  %6.2f ms  errors %d' % (row['fps'], row['ms'], row['errors'])), flush=True)
    print('\n' + table(read(options.out)))
    return 1 if failed else 0


if __name__ == '__main__':
    with contextlib.suppress(KeyboardInterrupt):
        sys.exit(main())
