"""A log of the render and compute passes a device records for each frame.

A frame of the Vulkan and WebGPU device pass is a sequence of render and compute passes, each a ``with`` block on a
:class:`~OpenGLContext.render.device.Frame`.  :class:`PassLog` keeps one :class:`PassRecord` for each pass of each frame the
device begins. A record holds the function that opened the pass, the program of the first pipeline the pass set and the
size and format of its target::

    from OpenGLContext.debug.passlog import PassLog

    log = PassLog.attach(context.windowsystem.device)
    context.OnDraw(force=1)
    for record in log.last_frame():
        print(record.name, record.size, record.format)

:meth:`PassLog.attach` replaces ``begin_frame`` on the device it is given, and the frames that returns carry recording versions of
``render_pass`` and ``compute_pass``.  The passes are not changed.  :meth:`PassLog.detach` puts the device back as it was.
"""
from __future__ import annotations

import dataclasses
import os
import sys
import weakref
from collections import deque
from collections.abc import Callable
from typing import Any, Optional

__all__ = ['PassLog', 'PassRecord']

#: Frames kept; the log holds the most recent ones.
KEPT_FRAMES = 8


@dataclasses.dataclass(frozen=True)
class PassRecord:
    """One pass of one frame."""

    #: ``'render'`` or ``'compute'``.
    kind: str
    #: The module and function that opened the pass: ``webgpuscreenpass.run``.
    recorder: str
    #: The shader module and entry of the first pipeline the pass set (``rt_shadow_mask:mask_fragment``), or ``''`` where the
    #: pass records its draws without setting one through the encoder (the lit passes' draws are recorded in bulk).
    program: str
    #: The size of the pass's first target in texels, or None for a compute pass.
    size: Optional[tuple[int, int]]
    #: The format of that target, the first colour attachment's or the depth texture's.
    format: str
    #: The colour attachments beyond the first.
    extra_colors: int
    #: Whether the pass has a depth attachment.
    depth: bool
    #: Whether the pass clears its first colour attachment.
    clears: bool

    @property
    def name(self) -> str:
        """``program`` where the pass names one, else ``recorder``: what a table of the frame lists the pass as."""
        return self.program or self.recorder


#: Functions that only open a pass for their caller, which the log names in their place.
OPENERS = frozenset({'begin_pass'})


def _caller(depth: int) -> str:
    """The module and function ``depth`` frames up, past the helpers that only open a pass."""
    frame = sys._getframe(depth)
    while frame.f_back is not None and frame.f_code.co_name in OPENERS:
        frame = frame.f_back
    code = frame.f_code
    return '%s.%s' % (os.path.basename(code.co_filename)[:-3], code.co_name)


class _Pass:
    """The ``with`` block of one pass: the device's, with the record made when it ends."""

    def __init__(self, log: 'PassLog', frame_records: list[PassRecord], inner: Any, kind: str, recorder: str,
                 size: Optional[tuple[int, int]], format: str, extra: int, depth: bool, clears: bool) -> None:
        self.log, self.records, self.inner = log, frame_records, inner
        self.kind, self.recorder, self.size, self.format, self.extra, self.depth, self.clears = kind, recorder, size, format, extra, depth, clears
        self.program = ''

    def __enter__(self) -> Any:
        encoder = self.inner.__enter__()
        original = encoder.set_pipeline

        def set_pipeline(pipeline: Any) -> Any:
            if not self.program:
                self.program = self.log.labels.get(pipeline, '')
            return original(pipeline)

        # Draws of plans bind their pipelines in the device's own call, which names the program of the first plan it draws.
        def named_by(call: str, plan_of: Callable[..., Any]) -> None:
            drawn = getattr(encoder, call, None)
            if drawn is None:
                return

            def draw(*arguments: Any, **keywords: Any) -> Any:
                if not self.program:
                    try:
                        self.program = self.log.labels.get(plan_of(*arguments, **keywords).pipeline, '')
                    except (IndexError, AttributeError, TypeError):
                        pass    # a call with nothing to draw names no program
                return drawn(*arguments, **keywords)

            setattr(encoder, call, draw)

        try:
            encoder.set_pipeline = set_pipeline
            named_by('draw_runs', lambda shared, runs: runs[0][0])
            named_by('draw_meshes', lambda shared, draws: draws[0].plan)
            named_by('draw_mesh_set', lambda shared, meshes, members, *rest, **more: meshes.plans[int(members[0])])
        except AttributeError:
            pass    # an encoder with no instance dictionary names no program
        return encoder

    def __exit__(self, *exception: Any) -> Any:
        stopped = self.inner.__exit__(*exception)
        if exception[0] is None:
            self.records.append(PassRecord(self.kind, self.recorder, self.program, self.size, self.format, self.extra, self.depth, self.clears))
        return stopped


class PassLog:
    """The passes of the frames a device begins."""

    def __init__(self) -> None:
        #: The most recent frames, oldest first; each a list of the frame's passes in the order they were recorded.
        self.frames: deque[list[PassRecord]] = deque(maxlen=KEPT_FRAMES)
        #: The program label of each pipeline the device made while the log was attached.
        self.labels: weakref.WeakKeyDictionary[Any, str] = weakref.WeakKeyDictionary()
        self._device: Any = None
        self._saved: dict[str, Any] = {}

    @classmethod
    def attach(cls, device: Any) -> 'PassLog':
        """A log of ``device``'s frames from now on.  Pipelines made before the call have no program in the log."""
        log = cls()
        log._device = device
        began, made = device.begin_frame, device.create_pipeline
        log._saved = {'begin_frame': began, 'create_pipeline': made}

        def create_pipeline(description: Any) -> Any:
            pipeline = made(description)
            try:
                stages = description.program.description.stages
                log.labels[pipeline] = '%s:%s' % (description.program.description.label, getattr(stages[-1], 'entry', '?'))
            except (AttributeError, IndexError, TypeError):
                pass    # a pipeline whose program carries no label stays unnamed
            return pipeline

        def begin_frame() -> Any:
            frame = began()
            log.watch(frame)
            return frame

        device.begin_frame, device.create_pipeline = begin_frame, create_pipeline
        return log

    def detach(self) -> None:
        """Put the device back as it was; the frames already begun keep recording into the log."""
        device = self._device
        if device is None:
            return
        for name, original in self._saved.items():
            setattr(device, name, original)
        self._device = None

    def watch(self, frame: Any) -> None:
        """Record the passes of ``frame``, a frame of the device this log is attached to."""
        records: list[PassRecord] = []
        self.frames.append(records)
        render, compute = frame.render_pass, getattr(frame, 'compute_pass', None)

        def render_pass(color: Any, depth: Any = None, *args: Any, **named: Any) -> Any:
            shown = color if color is not None else depth
            size = (shown.width, shown.height) if shown is not None else None
            clear = named.get('clear', args[0] if args else (0.0, 0.0, 0.0, 1.0))
            return _Pass(self, records, render(color, depth, *args, **named), 'render', _caller(2), size,
                         shown.format.value if shown is not None else '', len(named.get('extra_colors', ())), depth is not None,
                         color is not None and clear is not None)

        frame.render_pass = render_pass
        if compute is not None:
            def compute_pass() -> Any:
                return _Pass(self, records, compute(), 'compute', _caller(2), None, '', 0, False, False)

            frame.compute_pass = compute_pass

    def last_frame(self) -> list[PassRecord]:
        """The passes of the most recent frame that recorded any, in order."""
        for records in reversed(self.frames):
            if records:
                return list(records)
        return []

    def frame_with(self, count: int) -> list[PassRecord]:
        """The most recent frame of at least ``count`` passes: the frame that drew the view, where others upload or read back."""
        for records in reversed(self.frames):
            if len(records) >= count:
                return list(records)
        return []
