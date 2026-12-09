"""Composing a crowd's skeletons and joint palettes on a WebGPU device.

:class:`WebGPUSkeleton` is :class:`~OpenGLContext.character.gpuskeleton.GPUSkeleton` on the WebGPU
device's compute passes: the same three dispatches over the same tables, with the Slang modules
``skeleton_world``, ``skeleton_palette`` and ``pose_blend`` of ``shaders/slang``.  Per frame the pose,
or the clips being played, is the only thing that crosses to the device; the palettes are written into
the storage buffer of the device's :class:`~OpenGLContext.passes.webgpuskin.SkinPalette`, which the
skinned vertex stage reads.

Each call that dispatches submits its own frame, so the palette is written before the render frame
that draws it, which the device's queue runs afterwards.
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.character import gpuskeleton
from OpenGLContext.character.gpuskeleton import GROUP, SkeletonCompute
from OpenGLContext.passes import webgpuskin
from OpenGLContext.passes.webgpuskin import SkinPalette
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device,
    Pipeline, ShaderStages,
)

log = logging.getLogger(__name__)

__all__ = ['WebGPUSkeleton', 'dispatch_batch']

#: Bytes of the ``Skeleton`` record of ``_skeleton.slang``: eight 32-bit integers.
RECORD_BYTES = 32

#: The storage buffers one dispatch of the blend reads and writes; a device that allows fewer to a stage cannot run it.
BLEND_BUFFERS = 10

#: The most workgroups a dispatch may have along one dimension (WebGPU's default limit).
MAX_GROUPS = 65535

#: The smallest table: one matrix, which is the element of the widest array a shader declares.
MIN_BYTES = 64

#: Where each dispatch's record is: the blend, the worlds, the palettes.
BLEND_RECORD, WORLD_RECORD, PALETTE_RECORD = 0, 1, 2

_UNIFORM = BindingLayout(0, BindingKind.UNIFORM, ShaderStages.COMPUTE, dynamic=True)

#: Tables can be copied out, which a test or a diagnostic reads the pose through.
_STORAGE = BufferUsage.STORAGE | BufferUsage.COPY_SRC


def _layout(reads: int, writes: Sequence[int] = ()) -> tuple[BindingLayout, ...]:
    """A bind group of the record and storage buffers 1 to ``reads`` (each a write where ``writes`` names it)."""
    return (_UNIFORM, *(BindingLayout(index, BindingKind.STORAGE_READ_WRITE if index in writes else BindingKind.STORAGE, ShaderStages.COMPUTE)
                        for index in range(1, reads + 1)))


#: The pipelines, by name: the module, its entry point, and the bind group.
_PIPELINES = {
    'world': ('skeleton_world', 'compose_worlds', _layout(3, (3,))),
    'palette': ('skeleton_palette', 'compose_palette', _layout(6, (6,))),
    'blend': ('pose_blend', 'blend_pose', _layout(10, (1,))),
}

#: The tables each pipeline binds, in binding order from 1.
_BOUND = {
    'world': ('pose', 'hierarchy', 'world'),
    'palette': ('world', 'joints', 'inverse_bind', 'targets', 'mesh_slots', 'palette'),
    'blend': ('pose', 'rest', 'channel_index', 'channels', 'times', 'values', 'tracks', 'figure_layers', 'layers',
              'masks'),
}


class _Table:
    """One storage buffer of the skeleton, made larger when a write or a reservation needs it.

    A larger buffer is a new one with nothing in it: the pose and the worlds are rewritten every frame, and
    the other tables are written once and held at the size they were written.
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        self.buffer = device.create_buffer(_STORAGE, size=MIN_BYTES)
        self._last: Optional[tuple[Buffer, np.ndarray]] = None

    def reserve(self, size: int) -> None:
        if size > self.buffer.size:
            self.buffer = self._device.create_buffer(_STORAGE, size=max(size, self.buffer.size * 2))

    def write(self, data: np.ndarray, held: bool = False) -> None:
        """Write ``data``; with ``held``, not at all where it is what this table was last written with.

        ``held`` is for the tables only the host writes, which keep what they were given: the pose and the worlds are written by the
        device's own passes, so what the host last put there is not what is there.
        """
        raw = np.ascontiguousarray(data)
        self.reserve(raw.nbytes)
        if not raw.nbytes:
            return
        if held:
            last = self._last
            if last is not None and last[0] is self.buffer and last[1].shape == raw.shape and last[1].dtype == raw.dtype and np.array_equal(last[1], raw):
                return
            self._last = (self.buffer, raw.copy())
        self.buffer.write(raw)


class _Batch:
    """The compute passes of several skeletons recorded into one frame, which is submitted once."""

    def __init__(self, device: Device) -> None:
        self.device = device
        self.frame: Any = None
        self._skeletons: list[Any] = []

    def frame_for(self, skeleton: Any) -> Any:
        """The frame ``skeleton`` records its passes into: a skeleton's tables are written before the frame runs, so a second dispatch of one skeleton is in a frame of its own."""
        if any(each is skeleton for each in self._skeletons):
            self.flush()
        if self.frame is None:
            self.frame = self.device.begin_frame()
        self._skeletons.append(skeleton)
        return self.frame

    def flush(self) -> None:
        if self.frame is not None:
            self.device.submit(self.frame, counted=False)
        self.frame = None
        self._skeletons = []


#: The batch open on each device, between :func:`dispatch_batch`'s entry and exit.
_OPEN: dict[Any, _Batch] = {}


@contextlib.contextmanager
def dispatch_batch(mode: Any) -> Iterator[None]:
    """Within the block, the skeletons of the context ``mode`` is or belongs to dispatch into one frame that is submitted when the block ends.

    Each crowd poses with a dispatch of its own; the poses of the crowds of a population are one submission.  Blocks nest as one.
    """
    from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: PLC0415 kept with its use

    device = webgpu_pass(getattr(mode, 'context', None) or mode).skin_palette().device
    if device in _OPEN:
        yield
        return
    batch = _OPEN[device] = _Batch(device)
    webgpuskin.OPEN_BATCHES[device] = batch.flush
    try:
        yield
    finally:
        del webgpuskin.OPEN_BATCHES[device]
        del _OPEN[device]
        batch.flush()


class WebGPUSkeleton(SkeletonCompute):
    """The skeleton and palette arithmetic of one crowd, run by compute passes on a device.

    Built for one rig layout and reused; :meth:`run` takes a frame's poses and the skins to write, and
    leaves the palettes on the device.
    """

    def __init__(self, device: Device, parents: np.ndarray, joints_per_figure: int) -> None:
        super().__init__(joints_per_figure)
        self.device = device
        self._pipelines: dict[str, Pipeline] = {}
        self._tables: dict[str, _Table] = {}
        self._groups: dict[str, tuple[tuple[Any, ...], BindGroup]] = {}
        self._records: Optional[Buffer] = None
        self._stride = 0
        #: The blend that :meth:`blend` has recorded for the :meth:`run` after it to dispatch with its own.
        self._blended: Optional[tuple[str, int, tuple[int, ...], int]] = None
        self.ok = self._build(parents)

    @classmethod
    def for_context(cls, mode: Any, parents: np.ndarray, joints_per_figure: int
                    ) -> Optional[tuple['WebGPUSkeleton', SkinPalette]]:
        """``(skeleton, palette)`` for the WebGPU context ``mode`` is or belongs to; None where it could not be built.

        The palette is the device's :class:`~OpenGLContext.passes.webgpuskin.SkinPalette`, which the skeleton writes.
        """
        from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: PLC0415 kept with its use
        palette = webgpu_pass(getattr(mode, 'context', None) or mode).skin_palette()
        skeleton = cls(palette.device, parents, joints_per_figure)
        return (skeleton, palette) if skeleton.ok else None

    # -- setting up --------------------------------------------------------
    def _build(self, parents: np.ndarray) -> bool:
        try:
            names = ['world', 'palette']
            if (gpuskeleton.compute_blend_is_enabled()
                    and int(getattr(self.device, 'storage_stage_limit', 0)) >= BLEND_BUFFERS):
                names.append('blend')
            for name in names:
                module, entry, group = _PIPELINES[name]
                self._pipelines[name] = self.device.create_compute_pipeline(
                    ComputePipelineDescription(slang.module_program(self.device, module, compute=entry), (group,)))
            for table in {each for name in names for each in _BOUND[name]} - {'palette'}:
                self._tables[table] = _Table(self.device)
            self._stride = -(-RECORD_BYTES // self.device.uniform_alignment) * self.device.uniform_alignment
            self._records = self.device.create_buffer(BufferUsage.UNIFORM, size=self._stride * 3)
            self._tables['hierarchy'].write(np.ascontiguousarray(parents, dtype=np.int32))
        except Exception as err:
            log.warning('WebGPU skeleton unavailable (%s); staying on the CPU', err)
            self.release()
            return False
        return True

    def _upload(self, name: str, data: np.ndarray) -> None:
        self._tables[name].write(data)

    def _blend_ready(self) -> bool:
        return 'blend' in self._pipelines

    # -- the frame ---------------------------------------------------------
    def blend(self, tracks: Any, layers: Any, spans: Any, masks: Optional[np.ndarray] = None) -> bool:
        """Describe the blend of every figure's clips; the device runs it with the :meth:`run` that follows, in one frame with that run's passes."""
        if not self.clip_index or not self._blend_ready():
            return False
        count = len(spans)
        joints = self.joints_per_figure
        if not self._fits(count * joints):
            return False
        played = np.zeros((max(len(tracks), 1), 4), dtype=np.float32)
        if len(tracks):
            played[:len(tracks)] = tracks
        stack = np.zeros((max(len(layers), 1), 4), dtype=np.float32)
        if len(layers):
            stack[:len(layers)] = layers
        ranges = np.zeros((max(count, 1), 4), dtype=np.int32)
        if count:
            ranges[:count, :2] = spans
        words = self.mask_words()
        if masks is None or not len(masks):
            masks = np.zeros((1, words), dtype=np.uint32)
        self._tables['tracks'].write(played)
        self._tables['layers'].write(stack, held=True)
        self._tables['figure_layers'].write(ranges, held=True)
        self._tables['masks'].write(np.ascontiguousarray(masks, dtype=np.uint32), held=True)
        self._tables['pose'].reserve(count * joints * 3 * 16)
        # The blend is run with the dispatches of the :meth:`run` that follows it, in one frame, so that the group is one submission.
        self._blended = ('blend', BLEND_RECORD, (joints, count, words, 0, 0), (count * joints + GROUP - 1) // GROUP)
        return True

    def run(self, pose: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]],
            targets: Sequence[tuple[int, int, int, int]], palette_buffer: Any, count: int = 0) -> bool:
        blended, self._blended = self._blended, None
        if not self.ok or not len(targets):
            return False
        joints = self.joints_per_figure
        if pose is not None:
            count = len(pose[0])
        elif not count:
            return False
        table, mesh_slots, widest = self._pack_targets(targets)
        if not (self._fits(count * joints) and self._fits(len(targets) * widest)):
            return False
        if pose is not None:
            self._tables['pose'].write(gpuskeleton.pack_pose(pose))
        self._tables['world'].reserve(count * joints * 64)
        self._tables['targets'].write(table, held=True)
        self._tables['mesh_slots'].write(mesh_slots, held=True)
        self._dispatch(*([blended] if blended is not None and pose is None else []),
                       ('world', WORLD_RECORD, (joints, count, 0, 0, 0), (count * joints + GROUP - 1) // GROUP),
                       ('palette', PALETTE_RECORD, (joints, 0, 0, len(targets), widest),
                        (len(targets) * widest + GROUP - 1) // GROUP), palette=palette_buffer)
        return True

    @staticmethod
    def _fits(threads: int) -> bool:
        """Whether ``threads`` is within one dimension of a dispatch."""
        return (threads + GROUP - 1) // GROUP <= MAX_GROUPS

    def _dispatch(self, *passes: tuple[str, int, tuple[int, ...], int], palette: Any = None) -> None:
        """Run ``passes``, each ``(pipeline, record, values, groups)``, in one compute pass of a frame of their own."""
        assert self._records is not None
        # The records of the passes are in a row of the buffer, written together.
        first = min(record for _name, record, _values, _groups in passes)
        last = max(record for _name, record, _values, _groups in passes)
        blocks = np.zeros((last - first + 1, self._stride // 4), dtype=np.int32)
        for _name, record, values, _groups in passes:
            blocks[record - first, :len(values)] = values
        self._records.write(blocks, first * self._stride)
        batch = _OPEN.get(self.device)
        frame = self.device.begin_frame() if batch is None else batch.frame_for(self)
        with frame.compute_pass() as encoder:
            for name, record, _values, groups in passes:
                encoder.set_pipeline(self._pipelines[name])
                encoder.set_bind_group(0, self._group(name, palette), [record * self._stride])
                encoder.dispatch(groups)
        if batch is None:
            self.device.submit(frame, counted=False)

    def _group(self, name: str, palette: Any) -> BindGroup:
        """The bind group of pipeline ``name``, made again where a table has been replaced by a larger one."""
        buffers = tuple(palette if each == 'palette' else self._tables[each].buffer for each in _BOUND[name])
        held = self._groups.get(name)
        if held is not None and len(held[0]) == len(buffers) and all(a is b for a, b in zip(held[0], buffers)):
            return held[1]
        assert self._records is not None
        entries: list[Any] = [BufferBinding(0, self._records, RECORD_BYTES)]
        entries.extend(BufferBinding(index, buffer) for index, buffer in enumerate(buffers, start=1))
        group = self.device.create_bind_group(self._pipelines[name], 0, entries)
        self._groups[name] = (buffers, group)
        return group

    def release(self) -> None:
        """Drop the pipelines and tables; the device frees them with the last reference."""
        self._pipelines = {}
        self._tables = {}
        self._groups = {}
        self._records = None
        self.ok = False
