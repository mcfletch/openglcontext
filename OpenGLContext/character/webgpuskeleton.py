"""Composing a crowd's skeletons and joint palettes on a WebGPU device.

:class:`WebGPUSkeleton` is :class:`~OpenGLContext.character.gpuskeleton.GPUSkeleton` on the WebGPU
device's compute passes: the same three dispatches over the same tables, with the shaders in WGSL
(``skeleton_world.wgsl``, ``skeleton_palette.wgsl``, ``pose_blend.wgsl``, each after
``_skeleton_inc.wgsl``).  Per frame the pose, or the clips being played, is the only thing that
crosses to the device; the palettes are written into the storage buffer of the device's
:class:`~OpenGLContext.passes.webgpuskin.SkinPalette`, which the skinned vertex stage reads.

Each call that dispatches submits its own frame, so the palette is written before the render frame
that draws it, which the device's queue runs afterwards.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.character import gpuskeleton
from OpenGLContext.character.gpuskeleton import GROUP, SkeletonCompute
from OpenGLContext.passes.shadersource import wgsl_source
from OpenGLContext.passes.webgpuskin import SkinPalette
from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferUsage, ComputePipelineDescription, ShaderStages, SourceProgram,
)

log = logging.getLogger(__name__)

__all__ = ['WebGPUSkeleton']

#: Bytes of the ``Skeleton`` record of ``_skeleton_inc.wgsl``: eight 32-bit integers.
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


#: The pipelines, by name: the entry point, the shader files, and the bind group.
_PIPELINES = {
    'world': ('compose_worlds', ('_skeleton_inc.wgsl', 'skeleton_world.wgsl'), _layout(3, (3,))),
    'palette': ('compose_palette', ('_skeleton_inc.wgsl', 'skeleton_palette.wgsl'), _layout(6, (6,))),
    'blend': ('blend_pose', ('_skeleton_inc.wgsl', 'pose_blend.wgsl'), _layout(10, (1,))),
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

    def __init__(self, device: rhi.Device) -> None:
        self._device = device
        self.buffer = device.create_buffer(_STORAGE, size=MIN_BYTES)

    def reserve(self, size: int) -> None:
        if size > self.buffer.size:
            self.buffer = self._device.create_buffer(_STORAGE, size=max(size, self.buffer.size * 2))

    def write(self, data: np.ndarray) -> None:
        raw = np.ascontiguousarray(data)
        self.reserve(raw.nbytes)
        if raw.nbytes:
            self.buffer.write(raw)


class WebGPUSkeleton(SkeletonCompute):
    """The skeleton and palette arithmetic of one crowd, run by WGSL compute passes on a device.

    Built for one rig layout and reused; :meth:`run` takes a frame's poses and the skins to write, and
    leaves the palettes on the device.
    """

    def __init__(self, device: rhi.Device, parents: np.ndarray, joints_per_figure: int) -> None:
        super().__init__(joints_per_figure)
        self.device = device
        self._pipelines: dict[str, rhi.Pipeline] = {}
        self._tables: dict[str, _Table] = {}
        self._groups: dict[str, tuple[tuple[Any, ...], rhi.BindGroup]] = {}
        self._records: Optional[rhi.Buffer] = None
        self._stride = 0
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
                entry, files, group = _PIPELINES[name]
                self._pipelines[name] = self.device.create_compute_pipeline(
                    ComputePipelineDescription(SourceProgram.of(wgsl_source(*files), compute=entry), (group,)))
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
        self._tables['layers'].write(stack)
        self._tables['figure_layers'].write(ranges)
        self._tables['masks'].write(np.ascontiguousarray(masks, dtype=np.uint32))
        self._tables['pose'].reserve(count * joints * 3 * 16)
        self._dispatch(('blend', BLEND_RECORD, (joints, count, words, 0, 0), (count * joints + GROUP - 1) // GROUP))
        return True

    def run(self, pose: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]],
            targets: Sequence[tuple[int, int, int, int]], palette_buffer: Any, count: int = 0) -> bool:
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
        self._tables['targets'].write(table)
        self._tables['mesh_slots'].write(mesh_slots)
        self._dispatch(('world', WORLD_RECORD, (joints, count, 0, 0, 0), (count * joints + GROUP - 1) // GROUP),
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
        for _name, record, values, _groups in passes:
            block = np.zeros(RECORD_BYTES // 4, dtype=np.int32)
            block[:len(values)] = values
            self._records.write(block, record * self._stride)
        frame = self.device.begin_frame()
        with frame.compute_pass() as encoder:
            for name, record, _values, groups in passes:
                encoder.set_pipeline(self._pipelines[name])
                encoder.set_bind_group(0, self._group(name, palette), [record * self._stride])
                encoder.dispatch(groups)
        self.device.submit(frame)

    def _group(self, name: str, palette: Any) -> rhi.BindGroup:
        """The bind group of pipeline ``name``, made again where a table has been replaced by a larger one."""
        buffers = tuple(palette if each == 'palette' else self._tables[each].buffer for each in _BOUND[name])
        held = self._groups.get(name)
        if held is not None and len(held[0]) == len(buffers) and all(a is b for a, b in zip(held[0], buffers)):
            return held[1]
        assert self._records is not None
        entries: list[Any] = [rhi.BufferBinding(0, self._records, RECORD_BYTES)]
        entries.extend(rhi.BufferBinding(index, buffer) for index, buffer in enumerate(buffers, start=1))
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
