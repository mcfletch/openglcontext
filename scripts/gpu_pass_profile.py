"""GPU time of each pass of a showcase frame on the Vulkan device, and of each draw call of the prepass and the lit pass.

    python scripts/gpu_pass_profile.py OUT.json [showcase arguments]

Runs ``oglc-showcase`` (or the command named by ``GPU_PROFILE_MAIN``: ``main``, ``garden_main`` or ``bridge_main`` of
``OpenGLContext.bin.showcase``) with a timestamp written around every render and compute pass of the frame and after every draw call of
the passes named by ``GPU_PROFILE_DETAIL``.  The fragment shader invocations, vertices and triangles of those passes are counted
with a pipeline statistics query.  After ``GPU_PROFILE_SETTLE`` seconds of frames (20 by default) it measures ``GPU_PROFILE_SECONDS``
of them (20), prints the table and writes ``OUT.json``.  The milliseconds are those of one frame that draws the view: the frames that drew one
of the named passes, so that the frames a context makes for other work (uploads, read-backs) are left out of the divisor.  Where no pass matched
the names, every frame read is counted.  The report says how many frames it divided by (``frames``) and what they are (``frames_are``), and gives
the median and the 99th percentile of the frame and GPU times beside the mean.

A run takes the GPU for its length: hold the benchmark lock around it, and read a number beside another of the same session, since
what else the machine is doing moves them by tens of per cent.

    flock /tmp/gpu.lock env OPENGLCONTEXT_API=vulkan OPENGLCONTEXT_RAY_SHADOWS=1 OPENGLCONTEXT_RAY_REFLECTIONS=1 \\
        OPENGLCONTEXT_RAY_OCCLUSION=1 OPENGLCONTEXT_TAA=taau OPENGLCONTEXT_RENDER_SCALE=0.5 \\
        python scripts/gpu_pass_profile.py hero.json --size 3840x2160 --render-scale 0.5 --path hero --loop
"""
from __future__ import annotations

import collections
import contextlib
import importlib
import json
import os
import sys
import time
import weakref
from typing import Any, Optional

import numpy as np
from OpenGL import vk

from OpenGLContext.atomicfiles import staged_file
from OpenGLContext.backends.vulkan import device as vulkan_device
from OpenGLContext.context import Context
from OpenGLContext.processexit import flush_and_exit

#: The timestamps a frame may take, and the pipeline statistics queries of its detailed passes.
STAMPS = 4096
STATISTICS_SLOTS = 8
#: Frames given pools before the oldest is read.  Every frame takes one, the compute poses (``submit(counted=False)``) among them, and reading a pool waits for
#: the frame that wrote it: a ring shorter than the frames in flight and the poses between them makes the host wait for the frame before.
RING = 24
#: Input assembly vertices, vertex shader invocations, clipping primitives and fragment shader invocations.
STATISTICS = 0x1 | 0x4 | 0x40 | 0x80


def number(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


SETTLE = number('GPU_PROFILE_SETTLE', 20)
SECONDS = number('GPU_PROFILE_SECONDS', 20)
DETAIL = set(os.environ.get('GPU_PROFILE_DETAIL', 'encode_lit_gbuffer,encode_prepass').split(','))


class Pools:
    """The query pools of one frame, and what was recorded into them."""

    def __init__(self, device: Any) -> None:
        self.stamps = vk.vkCreateQueryPool(device.handle, vk.VkQueryPoolCreateInfo(queryType=vk.VK_QUERY_TYPE_TIMESTAMP, queryCount=STAMPS))
        self.statistics = vk.vkCreateQueryPool(device.handle, vk.VkQueryPoolCreateInfo(
            queryType=vk.VK_QUERY_TYPE_PIPELINE_STATISTICS, queryCount=STATISTICS_SLOTS, pipelineStatistics=STATISTICS))
        self.reset()
        self.used = False

    def reset(self) -> None:
        #: A label for each stamp that starts a pass: ``(first stamp, last stamp, name)``; the others are None.
        self.labels: list[Optional[tuple[int, int, str]]] = []
        #: For each detailed pass, its first stamp and the ``(stamp, name)`` after each of its draw calls.
        self.draws: list[tuple[int, list[tuple[int, str]]]] = []
        self.counted: list[str] = []
        self.measuring = False


class Profile:
    """What the frames of one device measured add up to, and the pools of that device's frames."""

    def __init__(self) -> None:
        self.pools: list[Pools] = []
        self.turn = 0
        self.passes: dict[str, float] = collections.defaultdict(float)
        self.calls: dict[str, float] = collections.defaultdict(float)
        self.call_counts: collections.Counter[str] = collections.Counter()
        self.pass_counts: collections.Counter[str] = collections.Counter()
        self.counts: dict[str, np.ndarray] = collections.defaultdict(lambda: np.zeros(4))
        self.counted_frames: collections.Counter[str] = collections.Counter()
        #: The milliseconds from the first stamp to the last of each frame that drew one of the passes ``GPU_PROFILE_DETAIL`` names.
        self.frames: list[float] = []
        #: The same for every frame pool read while measuring, whatever it drew.
        self.collected: list[float] = []

    def add_frame(self, milliseconds: float, counted: bool) -> None:
        """Record a frame read while measuring; ``counted`` where it drew one of the detailed passes."""
        self.collected.append(milliseconds)
        if counted:
            self.frames.append(milliseconds)

    def collect(self, device: Any, pools: Pools) -> None:
        """Read the frame the pools were recorded in, which has run."""
        used = len(pools.labels)
        times = np.zeros(used, np.uint64)
        flags = vk.VK_QUERY_RESULT_64_BIT | vk.VK_QUERY_RESULT_WAIT_BIT
        vk.vkGetQueryPoolResults(device.handle, pools.stamps, 0, used, 8 * used, times, 8, flags)
        counts = np.zeros((len(pools.counted), 4), np.uint64)
        if pools.counted:
            vk.vkGetQueryPoolResults(device.handle, pools.statistics, 0, len(pools.counted), counts.nbytes, counts, 32, flags)
        if not pools.measuring:
            return
        def milliseconds(first: int, last: int) -> float:
            ticks = vulkan_device.timestamp_ticks(times[first], times[last], device.timestamp_bits)
            return (ticks or 0) * device.timestamp_period * 1e-6

        for label in pools.labels:
            if label is not None:
                first, last, name = label
                self.passes[name] += milliseconds(first, last)
                self.pass_counts[name] += 1
        for first, ends in pools.draws:
            previous = first
            for stamp, name in ends:
                self.calls[name] += milliseconds(previous, stamp)
                self.call_counts[name] += 1
                previous = stamp
        for index, name in enumerate(pools.counted):
            self.counts[name] += counts[index].astype(np.float64)
            self.counted_frames[name] += 1
        self.add_frame(milliseconds(0, used - 1), bool(pools.counted))

    def report(self) -> dict[str, Any]:
        """The times of one frame that draws the view.

        Those are the frames that drew a detailed pass; where no pass matched the names, every frame read is one, so the
        divisor is never the 1 of an empty list.  ``frames`` is the divisor and ``frames_are`` says what it counts.
        """
        drawn = self.frames or self.collected
        frames = max(len(drawn), 1)
        return {
            'frames': len(drawn),
            'frames_are': ('frames that drew a pass named by GPU_PROFILE_DETAIL' if self.frames
                           else 'every frame collected' if self.collected else 'no frame collected'),
            'gpu_ms': round(sum(drawn) / frames, 2),
            'gpu_median_ms': round(float(np.median(drawn)), 2) if drawn else None,
            'gpu_p99_ms': round(float(np.percentile(drawn, 99)), 2) if drawn else None,
            'passes': {name: [round(self.passes[name] / frames, 3), round(self.pass_counts[name] / frames, 2)]
                       for name in sorted(self.passes, key=lambda each: -self.passes[each])[:70]},
            'calls': {name: [round(self.calls[name] / frames, 3), round(self.call_counts[name] / frames, 2)]
                      for name in sorted(self.calls, key=lambda each: -self.calls[each])[:60]},
            'counts': {name: [round(float(each / max(self.counted_frames[name], 1))) for each in total]
                       for name, total in self.counts.items()},
        }


class Profiles:
    """The profile of each device of the process: a frame reads the query pools of its own device and no other's.

    A process can make more than one device (the image-based-light probe makes one of its own), and a query pool belongs to the device
    that made it.
    """

    def __init__(self) -> None:
        #: Set by the clock once the settle time has passed; the pools of the frames begun after it are read into the report.
        self.measuring = False
        self._devices: weakref.WeakKeyDictionary[Any, Profile] = weakref.WeakKeyDictionary()

    def of(self, device: Any) -> Profile:
        """The profile of ``device``, made on first asking."""
        if device not in self._devices:
            self._devices[device] = Profile()
        return self._devices[device]

    def next_pools(self, device: Any, make: Any = Pools) -> Pools:
        """The pools a frame of ``device`` records into: a new one while the ring is short, else the oldest, whose frame is read first."""
        profile = self.of(device)
        if len(profile.pools) < RING:
            profile.pools.append(make(device))
        pools = profile.pools[profile.turn % len(profile.pools)]
        profile.turn += 1
        if pools.used:
            profile.collect(device, pools)
        pools.reset()
        pools.used = True
        pools.measuring = self.measuring
        return pools

    def busiest(self) -> Profile:
        """The profile of the device that collected the most frames, which is the one that draws the view; an empty one where there is none."""
        return max(self._devices.values(), key=lambda each: len(each.collected), default=Profile())


PROFILES = Profiles()


def stamp(frame: Any) -> Optional[int]:
    """Write a timestamp into the pool of ``frame``; the stamp's index, or None where the pool is full."""
    pools = frame.profile_pools
    at = len(pools.labels)
    if at >= STAMPS - 2:
        return None
    vk.vkCmdWriteTimestamp(frame.commands, vk.VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, pools.stamps, at)
    pools.labels.append(None)
    return at



def install_frames() -> None:
    """Every frame is given a pool of its device, and the pool it replaces is read."""
    made = vulkan_device._VulkanFrame.__init__

    def init(self: Any, device: Any) -> None:
        made(self, device)
        pools = PROFILES.next_pools(device)
        vk.vkCmdResetQueryPool(self.commands, pools.stamps, 0, STAMPS)
        vk.vkCmdResetQueryPool(self.commands, pools.statistics, 0, STATISTICS_SLOTS)
        vk.vkCmdWriteTimestamp(self.commands, vk.VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, pools.stamps, 0)
        pools.labels.append(None)
        self.profile_pools = pools

    vulkan_device._VulkanFrame.__init__ = init


def install_passes() -> None:
    """A stamp before and after each pass, named for the caller and the first pipeline the pass sets."""
    for name in ('render_pass', 'compute_pass'):
        install_pass(name)
    made = vulkan_device._Encoder.set_pipeline

    def set_pipeline(self: Any, pipeline: Any) -> Any:
        names = getattr(self, 'profile_names', None)
        if names is not None and not names:
            names.append(getattr(pipeline, 'profile_label', 'compute'))
        return made(self, pipeline)

    vulkan_device._Encoder.set_pipeline = set_pipeline


def install_pass(method: str) -> None:
    original = getattr(vulkan_device._VulkanFrame, method)

    @contextlib.contextmanager
    def patched(self: Any, *args: Any, **named: Any) -> Any:
        caller = sys._getframe(2).f_code
        who = '%s.%s' % (os.path.basename(caller.co_filename)[:-3], caller.co_name)
        pools = self.profile_pools
        first = stamp(self)
        detailed = method == 'render_pass' and caller.co_name in DETAIL and len(pools.counted) < STATISTICS_SLOTS
        with original(self, *args, **named) as encoder:
            encoder.profile_names = []
            encoder.profile_ends = None
            if detailed:
                slot = len(pools.counted)
                pools.counted.append(caller.co_name)
                vk.vkCmdBeginQuery(self.commands, pools.statistics, slot, 0)
                start = stamp(self)
                encoder.profile_ends = []
                if start is not None:
                    pools.draws.append((start, encoder.profile_ends))
            yield encoder
            if detailed:
                vk.vkCmdEndQuery(self.commands, pools.statistics, slot)
        last = stamp(self)
        if first is not None and last is not None:
            target = target_of(args, named) if method == 'render_pass' else written_of(args[0] if args else named.get('writes', ()))
            pools.labels[first] = (first, last, '%s | %s%s' % (who, (encoder.profile_names or ['(none)'])[0], target))

    setattr(vulkan_device._VulkanFrame, method, patched)


def target_of(args: tuple[Any, ...], named: dict[str, Any]) -> str:
    """The size and format of the pass's first target, its attachments' count and whether it clears or loads."""
    color = args[0] if args else named.get('color')
    depth = args[1] if len(args) > 1 else named.get('depth')
    shown = color if color is not None else depth
    text = ' %dx%d %s' % (shown.width, shown.height, shown.format.value) if shown is not None else ''
    clear = named.get('clear', args[2] if len(args) > 2 else (0.0, 0.0, 0.0, 1.0))
    return '%s +%d %s%s' % (text, len(named.get('extra_colors', ())), 'clear' if clear is not None else 'load', ' d' if depth is not None else '')


def written_of(writes: Any) -> str:
    """The size and format of the first texture a compute pass names as written, and how many more it writes."""
    if not writes:
        return ' compute'
    return ' %dx%d %s +%d compute' % (writes[0].width, writes[0].height, writes[0].format.value, len(writes) - 1)


def install_pipelines() -> None:
    """Each pipeline is named by its fragment entry, its specialisation constants, its depth test and its vertex entry; a compute
    pipeline by its entry and constants."""
    made_compute = vulkan_device.VulkanDevice.create_compute_pipeline

    def create_compute_pipeline(self: Any, description: Any) -> Any:
        pipeline = made_compute(self, description)
        try:
            shader = description.program.description
            label = '%s:%s' % (shader.label, shader.stages[-1].entry)
            label += ''.join(' %s=%g' % each for each in sorted(dict(description.constants).items()))
        except (AttributeError, IndexError):
            label = 'compute'
        pipeline.profile_label = label  # type: ignore[attr-defined]  # a name of the profile's own, read back where the pipeline is set
        return pipeline

    vulkan_device.VulkanDevice.create_compute_pipeline = create_compute_pipeline  # type: ignore[method-assign]  # wrapped for the profiled run
    made = vulkan_device.VulkanDevice.create_pipeline

    def create_pipeline(self: Any, description: Any) -> Any:
        pipeline = made(self, description)
        try:
            stages = description.program.description.stages
            constants = dict(description.constants)
            label = '%s:%s' % (description.program.description.label, getattr(stages[-1], 'entry', '?'))
            if 'FEATURES' in constants:
                label += ' F%d' % int(constants.pop('FEATURES'))
            label += ''.join(' %s=%g' % each for each in sorted(constants.items()))
            label += ' z%s' % (description.depth.compare.value if description.depth is not None else '-')
            label += ' vs=%s' % (getattr(stages[0], 'entry', '?'),)
        except (AttributeError, IndexError):
            label = 'pipeline'
        pipeline.profile_label = label
        return pipeline

    vulkan_device.VulkanDevice.create_pipeline = create_pipeline


def install_calls() -> None:
    """A stamp after each draw call of a detailed pass, named for the pipelines the call drew with."""
    encoder = vulkan_device._VulkanRenderEncoder

    def hook(method: str, name_of: Any) -> None:
        original = getattr(encoder, method)

        def patched(self: Any, *args: Any, **named: Any) -> Any:
            ends = getattr(self, 'profile_ends', None)
            label = name_of(self, *args, **named) if ends is not None else None
            result = original(self, *args, **named)
            if ends is not None:
                at = stamp(self.frame)
                if at is not None:
                    ends.append((at, label))
            return result

        setattr(encoder, method, patched)

    def label(pipeline: Any) -> str:
        return getattr(pipeline, 'profile_label', 'pipeline')

    hook('draw_runs', lambda self, shared, runs: ' + '.join(sorted({label(each[0].pipeline) for each in runs})))
    hook('draw_meshes', lambda self, shared, draws: ' + '.join(sorted({label(each.plan.pipeline) for each in draws})))
    for method in ('draw', 'draw_indexed', 'draw_indirect', 'draw_indexed_indirect_many'):
        hook(method, lambda self, *args, **named: label(self.pipeline))


def install_clock(output: str) -> None:
    """Start measuring after the settle time, and write the report after the measuring time.

    A camera path loops, and a frame's cost follows where the camera is on it, so the times are counted from the moment the path starts
    where there is one: two runs measure the same stretch of the path whatever time the scene took to build.
    """
    started: list[float] = []
    drawn: list[float] = []
    original = Context.OnDraw

    def on_draw(self: Any, *args: Any, **named: Any) -> Any:
        result = original(self, *args, **named)
        now = time.perf_counter()
        path_started = getattr(self, 'started', None)
        if not started and (path_started is not None or not hasattr(self, 'started')):
            started.append(now)
        if result and started and now - started[0] > SETTLE:
            PROFILES.measuring = True
            drawn.append(now)
            if now - drawn[0] > SECONDS:
                finish(output, np.diff(np.array(drawn)) * 1000.0)
        return result

    Context.OnDraw = on_draw


def summary(report: dict[str, Any]) -> list[str]:
    """The lines ``finish`` prints for a report: the frame and GPU times, then the passes, the calls and the counts."""
    lines = ['frame %.2f ms (median %.2f, p99 %.2f), GPU %.2f ms (median %.2f, p99 %.2f) of a frame that draws the view, frames: %d (%s)' % (
        report['mean_ms'], report['median_ms'], report['p99_ms'], report['gpu_ms'], report['gpu_median_ms'] or 0.0, report['gpu_p99_ms'] or 0.0,
        report['frames'], report['frames_are'])]
    lines.extend('  %7.3f ms  x%5.2f  %s' % (milliseconds, count, name) for name, (milliseconds, count) in report['passes'].items())
    lines.extend('  call %7.3f ms  x%5.1f  %s' % (milliseconds, count, name) for name, (milliseconds, count) in report['calls'].items())
    lines.append('  assembled vertices, vertex shader invocations, clipped primitives, fragment shader invocations: %s' % (report['counts'],))
    return lines


def finish(output: str, intervals: np.ndarray) -> None:
    report = PROFILES.busiest().report()
    report['mean_ms'] = round(float(intervals.mean()), 2)
    report['median_ms'] = round(float(np.median(intervals)), 2)
    report['p99_ms'] = round(float(np.percentile(intervals, 99)), 2)
    print('\n'.join(summary(report)))
    with staged_file(output, 'w') as written:
        json.dump(report, written, indent=1)
    flush_and_exit(0)


def main() -> int:
    output = sys.argv[1]
    install_frames()
    install_passes()
    install_pipelines()
    install_calls()
    install_clock(output)
    showcase = importlib.import_module('OpenGLContext.bin.showcase.' + os.environ.get('GPU_PROFILE_MAIN', 'main'))
    return int(showcase.main(sys.argv[2:]) or 0)


if __name__ == '__main__':
    sys.exit(main())
