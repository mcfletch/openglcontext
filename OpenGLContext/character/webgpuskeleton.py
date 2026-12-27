"""Composing a crowd's skeletons and joint palettes on a WebGPU device.

:class:`WebGPUSkeleton` is :class:`~OpenGLContext.character.gpuskeleton.GPUSkeleton` on the WebGPU
device's compute passes: the same three dispatches over the same tables, with the Slang modules
``skeleton_world``, ``skeleton_palette`` and ``pose_blend`` of ``shaders/slang``.  Per frame the pose,
or the clips being played, is the only thing that crosses to the device; the palettes are written into
the storage buffer of the device's :class:`~OpenGLContext.passes.webgpuskin.SkinPalette`, which the
skinned vertex stage reads.

Each call that dispatches submits its own frame, so the palette is written before the render frame
that draws it, which the device's queue runs afterwards.  Within :func:`dispatch_batch` the crowds that blend on
the device are posed together where their rigs are laid out alike: each crowd's blend and palettes are put
off to the end of the batch, and one skeleton holding the clips, rests and skins of all of them runs the three
dispatches once (:class:`_Merged`).  A caller that keeps its figures' tables from frame to frame has the same joined
skeleton pose them from one table (:meth:`WebGPUSkeleton.player`).
"""
from __future__ import annotations

import contextlib
import logging
import weakref
from collections.abc import Iterator, Sequence
from typing import Any, NamedTuple, Optional, cast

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

__all__ = ['WebGPUSkeleton', 'dispatch_batch', 'joined_skeletons']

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


class _Put(NamedTuple):
    """A crowd's blend and palettes put off to the end of a batch: the skeleton, the tables :meth:`WebGPUSkeleton.blend` made with the rows
    in use of each, the targets as packed, the widest skin, how many figures and the palette."""

    skeleton: 'WebGPUSkeleton'
    blend: '_Blend'
    targets: np.ndarray
    mesh_slots: np.ndarray
    widest: int
    figures: int
    palette: Any


class _Blend(NamedTuple):
    """The blend tables of one call of :meth:`WebGPUSkeleton.blend`, each padded to a row, and how many rows of each are in use."""

    played: np.ndarray
    tracks: int
    stack: np.ndarray
    layers: int
    ranges: np.ndarray
    masks: np.ndarray
    mask_rows: int


class _Batch:
    """The compute passes of several skeletons recorded into one frame, which is submitted once."""

    def __init__(self, device: Device) -> None:
        self.device = device
        self.frame: Any = None
        self._skeletons: list[Any] = []
        #: The blends and palettes put off to the end of the batch.
        self.put: list[_Put] = []

    def frame_for(self, skeleton: Any) -> Any:
        """The frame ``skeleton`` records its passes into: a skeleton's tables are written before the frame runs, so a second dispatch of one skeleton is in a frame of its own."""
        if any(each is skeleton for each in self._skeletons):
            self.flush()
        if self.frame is None:
            self.frame = self.device.begin_frame()
        self._skeletons.append(skeleton)
        return self.frame

    def flush(self) -> None:
        """Run what was put off, then submit the frame."""
        put, self.put = self.put, []
        if put:
            _run_together(self, put)
        if self.frame is not None:
            self.device.submit_with_next(self.frame)
        self.frame = None
        self._skeletons = []


class _Merged:
    """One skeleton holding the clips, rests and skins of several crowds' skeletons of one rig layout, end to end, which runs their poses in one set of dispatches.

    It keeps every skeleton it has joined that is still built, so a frame that poses some of the crowds (the others not due) joins nothing; its
    tables are made again where a skeleton joins, one is released, or one described its clips or skins again (:attr:`WebGPUSkeleton.described`).
    """

    def __init__(self, skeleton: 'WebGPUSkeleton') -> None:
        self.skeleton = skeleton
        #: Each skeleton joined, held weakly so that a crowd that goes takes its tables with it at the next join, and its description count.
        self.sources: list[tuple[weakref.ref[WebGPUSkeleton], int]] = []
        #: For each source skeleton: its first clip, channel row, skin joint and rest joint in the joined tables.
        self.offsets: dict[int, tuple[int, int, int, int]] = {}
        #: Counts the times the tables were joined: offsets read under an earlier count are not where the rows are.
        self.joins = 0

    def holding(self, skeletons: Sequence['WebGPUSkeleton']) -> bool:
        """Hold the tables of ``skeletons`` end to end with those of the skeletons held before, made again where one of them is not held as it is; whether they could be."""
        alive = [(ref(), described) for ref, described in self.sources]
        if all(each is not None and each.ok for each, _described in alive):
            held = {id(each): described for each, described in alive}  # noqa: OGC131 alive holds the skeletons
            if all(held.get(id(each)) == each.described for each in skeletons):  # noqa: OGC131 alive holds the skeletons
                return True
        asked = {id(each) for each in skeletons}  # noqa: OGC131 skeletons holds them
        skeletons = [*(each for each, _described in alive if each is not None and each.ok and id(each) not in asked), *skeletons]  # noqa: OGC131 skeletons holds them
        wanted = [(weakref.ref(each), each.described) for each in skeletons]
        parts: dict[str, list[np.ndarray]] = {name: [] for name in ('channel_index', 'channels', 'times', 'values', 'rest', 'joints', 'inverse_bind')}
        offsets: dict[int, tuple[int, int, int, int]] = {}
        clips = rows = keys = values = skins = rests = 0
        joints = self.skeleton.joints_per_figure
        for each in skeletons:
            host = each.host
            if any(name not in host for name in parts):
                return False
            offsets[id(each)] = (clips, rows, skins, rests)  # noqa: OGC131 the sources list holds the skeleton
            index = host['channel_index'].copy()
            index[index >= 0] += rows
            channels = host['channels'].reshape(-1, 4).copy()
            channels[:, 1] += keys
            channels[:, 2] += values
            parts['channel_index'].append(index)
            parts['channels'].append(channels)
            parts['times'].append(host['times'])
            parts['values'].append(host['values'].reshape(-1, 4))
            parts['rest'].append(host['rest'].reshape(-1, 4))
            parts['joints'].append(host['joints'])
            parts['inverse_bind'].append(host['inverse_bind'].reshape(-1, 4, 4))
            clips += len(host['channel_index']) // (joints * 3)
            rows += len(channels)
            keys += len(host['times'])
            values += len(parts['values'][-1])
            skins += len(host['joints'])
            rests += joints
        for name, arrays in parts.items():
            self.skeleton._upload(name, np.concatenate(arrays))
        self.sources, self.offsets = wanted, offsets
        self.joins += 1
        return True

    def run(self, batch: '_Batch', put: Sequence[_Put]) -> bool:
        """Blend, compose and write the palettes of every crowd of ``put`` in one set of dispatches into ``batch``'s frame; False where they do not fit one."""
        skeleton = self.skeleton
        if not self.holding(list({id(each.skeleton): each.skeleton for each in put}.values())):  # noqa: OGC131 the values are the skeletons
            return False
        joints = skeleton.joints_per_figure
        count = sum(each.figures for each in put)
        widest = max(each.widest for each in put)
        targets = sum(len(each.targets) for each in put)
        if not (skeleton._fits(count * joints) and skeleton._fits(targets * widest)):
            return False
        played, stacks, ranges, masks, tables, slots = [], [], [], [], [], []
        tracks = layers = figures = mask_rows = 0
        for each in put:
            clips, _rows, skins, rests = self.offsets[id(each.skeleton)]  # noqa: OGC131 the sources list holds the skeleton
            blend = each.blend
            rows = blend.played[:blend.tracks].copy()
            rows[:, 0] += clips
            played.append(rows)
            stack = blend.stack[:blend.layers].copy()
            stack[:, 0] += tracks
            stack[:, 2] = np.where(stack[:, 2] >= 0.0, stack[:, 2] + mask_rows, stack[:, 2])
            stacks.append(stack)
            spans = blend.ranges[:each.figures].copy()
            spans[:, 0] += layers
            spans[:, 2] = rests
            ranges.append(spans)
            masks.append(blend.masks[:blend.mask_rows])
            table = each.targets.copy()
            table[:, 0] += figures
            table[:, 1] += skins
            tables.append(table)
            slots.append(each.mesh_slots)
            tracks += blend.tracks
            layers += blend.layers
            figures += each.figures
            mask_rows += blend.mask_rows
        words = skeleton.mask_words()
        joined = _Blend(_padded(np.concatenate(played), 4, np.float32), tracks, _padded(np.concatenate(stacks), 4, np.float32), layers,
                        _padded(np.concatenate(ranges), 4, np.int32),
                        _padded(np.concatenate(masks) if mask_rows else np.zeros((0, words), np.uint32), words, np.uint32), mask_rows)
        blended = skeleton._write_blend(joined, figures)
        return skeleton._run_tables(blended, None, np.concatenate(tables), np.concatenate(slots), widest, figures,
                                    put[0].palette, frame=batch.frame_for(skeleton))


def _padded(rows: np.ndarray, width: int, dtype: Any) -> np.ndarray:
    """``rows`` as an array of ``dtype`` of ``width`` columns with at least one row, the columns past those of ``rows`` zero."""
    found = np.zeros((max(len(rows), 1), width), dtype=dtype)
    if len(rows):
        found[:len(rows), :rows.shape[1]] = rows
    return found


def joined_skeletons(device: Any) -> dict[bytes, Optional[_Merged]]:
    """The joined skeleton of each rig layout ``device`` has posed crowds of, by the layout's parent table; None for one it could not build.

    The skeletons that run the crowds of a batch together, kept by the device until it closes (:meth:`~OpenGLContext.render.device.Device.kept`).
    """
    joined: dict[bytes, Optional[_Merged]] = device.kept(_Merged, dict)
    return joined


def _merged_for(skeleton: 'WebGPUSkeleton') -> Optional[_Merged]:
    """The joined skeleton of the device and rig layout of ``skeleton``, or None where the device could not build it, which is not tried again."""
    held = joined_skeletons(skeleton.device)
    layout = skeleton.parents.tobytes()
    if layout not in held:
        made = WebGPUSkeleton(skeleton.device, skeleton.parents, skeleton.joints_per_figure)
        held[layout] = _Merged(made) if made.ok else None
    return held[layout]


def _run_together(batch: _Batch, put: list[_Put]) -> None:
    """Run the crowds put off in ``batch``: those of one rig layout and one palette together, any other by itself."""
    kinds: dict[tuple, list[_Put]] = {}
    for each in put:
        skeleton = each.skeleton
        kinds.setdefault((skeleton.joints_per_figure, skeleton.parents.tobytes(), id(each.palette)), []).append(each)  # noqa: OGC131 the entries hold the palette
    for members in kinds.values():
        if len(members) > 1:
            merged = _merged_for(members[0].skeleton)
            if merged is not None and merged.run(batch, members):
                continue
        for each in members:
            each.skeleton._run_alone(each, batch)


class _JoinedPlayer(gpuskeleton.Player):
    """A :class:`~OpenGLContext.character.gpuskeleton.Player` of the figures of several skeletons of one rig layout, posed by the joined
    skeleton (:class:`_Merged`) in one set of dispatches.

    The tables are made once, end to end, in the order of the parts.  What depends on where the joined skeleton holds each part's clips,
    rest and skins is written again where it joined its tables since the last pose (:attr:`_Merged.joins`).
    """

    def __init__(self, merged: _Merged, parts: Sequence[tuple['WebGPUSkeleton', Any, np.ndarray]]) -> None:
        self.merged = merged
        self.skeleton = merged.skeleton
        #: The parts' skeletons, which the joined one holds weakly.
        self.sources = [skeleton for skeleton, _tables, _targets in parts]
        tracks, layers, spans, masks, tables, slots = [], [], [], [], [], []
        track_count = layer_count = figure_count = mask_count = 0
        words = self.sources[0].mask_words()
        for skeleton, made, targets in parts:
            tracks.append(made.tracks)
            rows = made.layers.copy()
            rows[:, 0] += track_count
            rows[:, 2] = np.where(rows[:, 2] >= 0.0, rows[:, 2] + mask_count, rows[:, 2])
            layers.append(rows)
            own = _padded(made.spans, 4, np.int32)[:len(made.spans)]
            own[:, 0] += layer_count
            spans.append(own)
            if made.masks is not None:
                masks.append(made.masks)
                mask_count += len(made.masks)
            offsets, counts = np.asarray(skeleton.skin_offsets, dtype=np.int32), np.asarray(skeleton.skin_counts, dtype=np.int32)
            skins = targets[:, 1]
            tables.append(np.stack([targets[:, 0] + figure_count, offsets[skins], counts[skins], targets[:, 3]], axis=1).astype(np.int32))
            slots.append(targets[:, 2].astype(np.int32))
            track_count += len(made.tracks)
            layer_count += len(made.layers)
            figure_count += len(made.spans)
        self.tracks = np.concatenate(tracks)
        self.layers = np.concatenate(layers)
        self.spans = np.concatenate(spans)
        #: The masks as the blend binds them: at least one row.
        self.mask_table = _padded(np.concatenate(masks) if masks else np.zeros((0, words), np.uint32), words, np.uint32)
        self.masks = self.mask_table
        self.mask_rows = mask_count
        self.targets = np.concatenate(tables)
        self.mesh_slots = np.concatenate(slots)
        self.count = np.bincount(self.targets[:, 0], minlength=figure_count).astype(np.intp)
        self.first = np.cumsum(self.count) - self.count
        #: The widest skin of each figure.
        self.widest = np.ones(figure_count, dtype=np.int32)
        np.maximum.at(self.widest, self.targets[:, 0], self.targets[:, 2])
        # Which part each track, figure and target is of, and the clip and first skin joint it has within that part.
        numbers = np.arange(len(parts))
        self._track_part = np.repeat(numbers, [len(made.tracks) for _s, made, _t in parts])
        self._figure_part = np.repeat(numbers, [len(made.spans) for _s, made, _t in parts])
        self._target_part = np.repeat(numbers, [len(targets) for _s, _made, targets in parts])
        self._clips = self.tracks[:, 0].copy()
        self._skins = self.targets[:, 1].copy()
        self._placed = -1

    def _place(self) -> bool:
        """Point the tables at where the joined skeleton holds each part; False where it does not hold them."""
        merged = self.merged
        if not (all(each.ok for each in self.sources) and merged.holding(self.sources)):
            return False
        if self._placed == merged.joins:
            return True
        offsets = np.asarray([merged.offsets[id(each)] for each in self.sources])  # noqa: OGC131 sources holds the skeletons
        self.tracks[:, 0] = self._clips + offsets[self._track_part, 0]
        self.spans[:, 2] = offsets[self._figure_part, 3]
        self.targets[:, 1] = self._skins + offsets[self._target_part, 2]
        self._placed = merged.joins
        return True

    def pose(self, figures: np.ndarray, palette_buffer: Any) -> Optional[np.ndarray]:
        skeleton = self.merged.skeleton
        count = len(figures)
        counts = self.count[figures]
        picked = gpuskeleton.runs(self.first[figures], counts)
        if not len(picked) or not self._place():
            return None
        targets: np.ndarray = self.targets[picked]
        targets[:, 0] = np.repeat(np.arange(count), counts)
        bases: np.ndarray = targets[:, 3]
        widest = int(self.widest[figures].max())
        if not (skeleton._fits(count * skeleton.joints_per_figure) and skeleton._fits(len(targets) * widest)):
            return None
        blend = _Blend(self.tracks, len(self.tracks), self.layers, len(self.layers), self.spans[figures], self.mask_table, self.mask_rows)
        batch = _OPEN.get(skeleton.device)
        frame = None if batch is None else batch.frame_for(skeleton)
        skeleton._run_tables(skeleton._write_blend(blend, count), None, targets, self.mesh_slots[picked], widest, count, palette_buffer,
                             frame=frame)
        return bases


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

    blends_additive = True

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
        #: The tables :meth:`blend` made where a batch is open, which :meth:`run` puts off with its own or writes.
        self._pending: Optional[_Blend] = None
        #: The parent of each joint, and a copy of each table the rig's skins and clips were described with, which a batch joins.
        self.parents = np.ascontiguousarray(parents, dtype=np.int32)
        self.host: dict[str, np.ndarray] = {}
        #: Counts the descriptions of the skins and clips, so that what was joined from them is joined again.
        self.described = 0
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
            log.warning('%s skeleton unavailable (%s); staying on the CPU', self.device.api, err)
            self.release()
            return False
        return True

    def _upload(self, name: str, data: np.ndarray) -> None:
        raw = np.ascontiguousarray(data)
        self._tables[name].write(raw)
        self.host[name] = raw.copy()
        self.described += 1

    def _blend_ready(self) -> bool:
        return 'blend' in self._pipelines

    def join_key(self) -> Any:
        """The device and the rig layout, which are what the joined skeleton of a batch is made for."""
        return (self.device, self.joints_per_figure, self.parents.tobytes())

    def player(self, parts: Sequence[tuple[SkeletonCompute, Any, np.ndarray]]) -> Optional[gpuskeleton.Player]:
        if len(parts) == 1:
            return super().player(parts)
        merged = _merged_for(self)
        if merged is None:
            return None
        made = _JoinedPlayer(merged, [(cast('WebGPUSkeleton', skeleton), tables, targets) for skeleton, tables, targets in parts])
        return made if made._place() else None

    # -- the frame ---------------------------------------------------------
    def blend(self, tracks: Any, layers: Any, spans: Any, masks: Optional[np.ndarray] = None) -> bool:
        """Describe the blend of every figure's clips; the device runs it with the :meth:`run` that follows, in one frame with that run's passes.

        Within :func:`dispatch_batch` the tables are kept for that run to put off to the end of the batch.
        """
        if not self.clip_index or not self._blend_ready():
            return False
        count = len(spans)
        joints = self.joints_per_figure
        if not self._fits(count * joints):
            return False
        words = self.mask_words()
        rows = 0 if masks is None else len(masks)
        made = _Blend(_padded(np.asarray(tracks, dtype=np.float32).reshape(-1, 4), 4, np.float32), len(tracks),
                      _padded(np.asarray(layers, dtype=np.float32).reshape(-1, 4), 4, np.float32), len(layers),
                      _padded(np.asarray(spans, dtype=np.int32).reshape(-1, 2), 4, np.int32),
                      _padded(np.zeros((0, words), np.uint32) if not rows else np.asarray(masks, dtype=np.uint32), words, np.uint32), rows)
        if self.device in _OPEN:
            self._pending = made
            return True
        self._blended = self._write_blend(made, count)
        return True

    def _write_blend(self, made: _Blend, count: int) -> tuple[str, int, tuple[int, ...], int]:
        """Write the blend tables ``made`` for ``count`` figures; the blend's dispatch, which the passes of the run after it lead with."""
        joints = self.joints_per_figure
        words = self.mask_words()
        self._tables['tracks'].write(made.played)
        self._tables['layers'].write(made.stack, held=True)
        self._tables['figure_layers'].write(made.ranges, held=True)
        self._tables['masks'].write(np.ascontiguousarray(made.masks, dtype=np.uint32), held=True)
        self._tables['pose'].reserve(count * joints * 3 * 16)
        # The blend is run with the dispatches of the :meth:`run` that follows it, in one frame, so that the group is one submission.
        return ('blend', BLEND_RECORD, (joints, count, words, 0, 0), (count * joints + GROUP - 1) // GROUP)

    def run(self, pose: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]],
            targets: gpuskeleton.Targets, palette_buffer: Any, count: int = 0) -> bool:
        pending, self._pending = self._pending, None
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
        batch = _OPEN.get(self.device)
        if pending is not None and pose is None and batch is not None:
            batch.put.append(_Put(self, pending, table, mesh_slots, widest, count, palette_buffer))
            return True
        if pending is not None:
            blended = self._write_blend(pending, count)
        return self._run_tables(blended, pose, table, mesh_slots, widest, count, palette_buffer)

    def _run_alone(self, put: _Put, batch: _Batch) -> None:
        """Run the blend and palettes ``put`` off by this skeleton, by itself, into ``batch``'s frame."""
        blended = self._write_blend(put.blend, put.figures)
        self._run_tables(blended, None, put.targets, put.mesh_slots, put.widest, put.figures, put.palette, frame=batch.frame_for(self))

    def _run_tables(self, blended: Optional[tuple[str, int, tuple[int, ...], int]], pose: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]],
                    table: np.ndarray, mesh_slots: np.ndarray, widest: int, count: int, palette_buffer: Any, frame: Any = None) -> bool:
        """Write the pose (where there is one) and the targets, and dispatch the blend before them (where there is one and no pose), the worlds and the palettes."""
        joints = self.joints_per_figure
        if pose is not None:
            self._tables['pose'].write(gpuskeleton.pack_pose(pose))
        self._tables['world'].reserve(count * joints * 64)
        self._tables['targets'].write(table, held=True)
        self._tables['mesh_slots'].write(mesh_slots, held=True)
        self._dispatch(*([blended] if blended is not None and pose is None else []),
                       ('world', WORLD_RECORD, (joints, count, 0, 0, 0), (count * joints + GROUP - 1) // GROUP),
                       ('palette', PALETTE_RECORD, (joints, 0, 0, len(table), widest),
                        (len(table) * widest + GROUP - 1) // GROUP), palette=palette_buffer, frame=frame)
        return True

    @staticmethod
    def _fits(threads: int) -> bool:
        """Whether ``threads`` is within one dimension of a dispatch."""
        return (threads + GROUP - 1) // GROUP <= MAX_GROUPS

    def _dispatch(self, *passes: tuple[str, int, tuple[int, ...], int], palette: Any = None, frame: Any = None) -> None:
        """Run ``passes``, each ``(pipeline, record, values, groups)``, in one compute pass of a frame of their own, or of ``frame``."""
        assert self._records is not None
        # The records of the passes are in a row of the buffer, written together.
        first = min(record for _name, record, _values, _groups in passes)
        last = max(record for _name, record, _values, _groups in passes)
        blocks = np.zeros((last - first + 1, self._stride // 4), dtype=np.int32)
        for _name, record, values, _groups in passes:
            blocks[record - first, :len(values)] = values
        self._records.write(blocks, first * self._stride)
        batch = _OPEN.get(self.device)
        alone = frame is None and batch is None
        if frame is None:
            frame = self.device.begin_frame() if batch is None else batch.frame_for(self)
        with frame.compute_pass() as encoder:
            for name, record, _values, groups in passes:
                encoder.set_pipeline(self._pipelines[name])
                encoder.set_bind_group(0, self._group(name, palette), [record * self._stride])
                encoder.dispatch(groups)
        if alone:
            self.device.submit_with_next(frame)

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
