"""The render and compute pass encoders of a Vulkan frame, and the native loop that records their runs and meshes."""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.backends.vulkan import formats
from OpenGLContext.backends.vulkan.pipelines import _VulkanBindGroup, _VulkanPipeline
from OpenGLContext.backends.vulkan.queries import _VulkanOcclusion
from OpenGLContext.backends.vulkan.resources import VulkanBuffer
from OpenGLContext.render.device import BindGroup, Buffer, ComputePassEncoder, IndexFormat, OcclusionQueries, Pipeline, RenderPassEncoder
from OpenGLContext.render.batcheddraws import MeshPlan, MeshSet, RunPlan

if TYPE_CHECKING:
    from OpenGLContext.backends.vulkan.frame import _VulkanFrame


class _Encoder:
    """What a render pass and a compute pass both record.

    A bind group is bound at the draw that uses it, so it can be set before its pipeline and stays
    set across a change of pipeline.
    """

    def __init__(self, frame: _VulkanFrame) -> None:
        self.frame = frame
        self.pipeline: Optional[_VulkanPipeline] = None
        self.groups: dict[int, tuple[_VulkanBindGroup, tuple[int, ...]]] = {}
        self.unbound: set[int] = set()
        #: The buffers bound as vertex buffers by slot and as the index buffer, which a draw of the same mesh page does not bind again.
        self.vertex_buffers: dict[int, VulkanBuffer] = {}
        self.index_buffer: Optional[VulkanBuffer] = None
        self.index_format: Optional[IndexFormat] = None
        #: What the pass records its commands with, the frame's.
        self.record = frame.open_record()

    @property
    def commands(self) -> Any:
        """The command buffer the pass records into."""
        return self.frame.recording()

    def set_pipeline(self, pipeline: Pipeline) -> None:
        assert isinstance(pipeline, _VulkanPipeline)
        if pipeline is self.pipeline:
            return
        self.pipeline = pipeline
        self.unbound = set(self.groups)
        self.frame.kept[pipeline] = None
        self.record.bind_pipeline(pipeline.point, pipeline.handle)

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        assert isinstance(group, _VulkanBindGroup)
        self.frame.hold_group(group)
        self.groups[index] = (group, tuple(offsets))
        self.unbound.add(index)

    def bind(self) -> None:
        """Bind the groups the pipeline reads that are not bound under it yet."""
        pipeline = self.pipeline
        if pipeline is None:
            raise ValueError('a draw is made after a pipeline is set')
        if not self.unbound:
            return
        for index in sorted(self.unbound):
            if index < len(pipeline.bind_groups):
                group, offsets = self.groups[index]
                self.record.bind_group(pipeline.point, pipeline.layout, index, group.set, offsets)
        self.unbound.clear()


class _Recorded(NamedTuple):
    """What a mesh or run plan's ``recorded`` holds once the native recorder has the plan."""

    #: The number the native recorder keeps the plan under.
    number: int
    #: What a frame that draws the plan keeps until it has run: the pipeline, the group, the buffers.
    resources: dict[Any, None]


class _RecordedSet:
    """What a mesh set's ``recorded`` holds: the arrays the native recorder takes of its templates and what their plans keep alive."""

    __slots__ = ('alive', 'args', 'frame', 'lists', 'numbers')

    def __init__(self, native: Any, meshes: MeshSet) -> None:
        plans = [_recorded_mesh(native, plan) for plan in meshes.plans]
        self.numbers = np.asarray([plan.number for plan in plans], dtype=np.uint32)
        self.lists = np.ascontiguousarray(meshes.shared, dtype=np.uint32)
        self.args = np.ascontiguousarray(meshes.args, dtype=np.int32)
        self.alive: dict[Any, None] = {}
        for plan in plans:
            self.alive.update(plan.resources)
        #: The last frame that was given ``alive`` to keep.
        self.frame: Optional[weakref.ref[_VulkanFrame]] = None


def _register(native: Any, plan: MeshPlan | RunPlan, buffers: Sequence[Optional[Buffer]]) -> _Recorded:
    """Give ``plan``, which binds ``buffers`` from slot 0, to the native recorder; its number is given back when the plan is let go."""
    pipeline, group, indices = plan.pipeline, plan.group, plan.indices
    assert isinstance(pipeline, _VulkanPipeline) and isinstance(group, _VulkanBindGroup) and isinstance(indices, VulkanBuffer)
    bound = [each for each in buffers if isinstance(each, VulkanBuffer)]
    assert len(bound) == sum(each is not None for each in buffers) <= 4
    number = native.register_plan(int(pipeline.handle), int(pipeline.layout), int(group.set), [int(each.handle) for each in bound], int(indices.handle))
    weakref.finalize(plan, native.release_plans, [number]).atexit = False
    found = plan.recorded = _Recorded(number, dict.fromkeys((pipeline, group, indices, *bound)))
    return found


def _recorded_mesh(native: Any, plan: MeshPlan) -> _Recorded:
    """What the native recorder has of ``plan``, registered the first time it is asked."""
    found: Optional[_Recorded] = plan.recorded
    return _register(native, plan, plan.buffers) if found is None else found


def _recorded_run(native: Any, plan: RunPlan) -> _Recorded:
    """What the native recorder has of the run ``plan``, which binds its vertices, its extras and its joints and weights, each that it has in the next slot."""
    found: Optional[_Recorded] = plan.recorded
    return _register(native, plan, (plan.vertices, plan.extras, plan.skin)) if found is None else found


class _VulkanRenderEncoder(_Encoder, RenderPassEncoder):
    def set_area(self, x: int, y: int, width: int, height: int) -> None:
        self.set_viewport(x, y, width, height)
        self.set_scissor(x, y, width, height)

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        self.record.viewport(x, y, width, height)

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        self.record.scissor(x, y, width, height)

    def set_shading_rate(self, width: int, height: int) -> None:
        if not self.frame.device.coarse_shading:
            super().set_shading_rate(width, height)
            return
        # The rate set here is the whole of it: no rate a primitive or an attachment names changes it.
        self.record.shading_rate(width, height)

    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        assert isinstance(buffer, VulkanBuffer)
        if self.vertex_buffers.get(slot) is buffer:
            return
        self.vertex_buffers[slot] = buffer
        self.frame.kept[buffer] = None
        self.record.vertex_buffer(slot, buffer.handle)

    def set_index_buffer(self, buffer: Buffer, format: IndexFormat = IndexFormat.UINT32) -> None:
        assert isinstance(buffer, VulkanBuffer)
        if self.index_buffer is buffer and self.index_format is format:
            return
        self.index_buffer, self.index_format = buffer, format
        self.frame.kept[buffer] = None
        self.record.index_buffer(buffer.handle, formats.INDEX[IndexFormat(format)])

    def draw(self, vertex_count: int, instance_count: int = 1, first_instance: int = 0, *,
             first_vertex: int = 0) -> None:
        self.bind()
        self.record.draw(vertex_count, instance_count, first_vertex, first_instance)

    def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *,
                     first_index: int = 0, base_vertex: int = 0) -> None:
        self.bind()
        self.record.draw_indexed(index_count, instance_count, first_index, base_vertex, first_instance)

    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        assert isinstance(buffer, VulkanBuffer)
        self.frame.kept[buffer] = None
        self.bind()
        self.record.draw_indirect(buffer.handle, offset, 1, indexed)

    def _listed(self, groups: Sequence[tuple[int, BindGroup, Sequence[int]]]) -> list[tuple[int, int, list[int]]]:
        """``(index, descriptor set, dynamic offsets)`` of each of ``groups``, as the native loop takes them; the frame holds the groups."""
        listed = []
        for index, group, offsets in groups:
            assert isinstance(group, _VulkanBindGroup)
            listed.append((index, int(group.set), list(offsets)))
            self.frame.hold_group(group)
        return listed

    def draw_run_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[RunPlan], rows: np.ndarray,
                      indirect: Buffer) -> None:
        native = self.frame.device.native
        if native is None or not len(rows) or self.frame.device.audit is not None:
            super().draw_run_rows(shared, plans, rows, indirect)
            return
        assert isinstance(indirect, VulkanBuffer)
        frame = self.frame
        device = frame.device
        kept, planned = frame.kept, frame.planned
        numbers = []
        for plan in plans:
            recorded = _recorded_run(native, plan)
            numbers.append(recorded.number)
            if plan not in planned:
                planned.add(plan)
                kept.update(recorded.resources)
        kept[indirect] = None
        common = [self._listed(each) for each in shared]
        native.record_run_rows(int(device.instance), int(device.handle), int(self.commands), common, np.asarray(numbers, dtype=np.uint32),
                               np.ascontiguousarray(rows, dtype=np.int64), int(indirect.handle), device.most_draws)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_mesh_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[MeshPlan], rows: np.ndarray) -> None:
        native = self.frame.device.native
        if native is None or not len(rows) or self.frame.device.audit is not None:
            super().draw_mesh_rows(shared, plans, rows)
            return
        frame = self.frame
        kept, planned = frame.kept, frame.planned
        numbers = []
        for plan in plans:
            recorded = _recorded_mesh(native, plan)
            numbers.append(recorded.number)
            if plan not in planned:
                planned.add(plan)
                kept.update(recorded.resources)
        common = [self._listed(each) for each in shared]
        native.record_mesh_rows(int(frame.device.instance), int(frame.device.handle), int(self.commands), common, np.asarray(numbers, dtype=np.uint32),
                                np.ascontiguousarray(rows, dtype=np.int64))
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_mesh_set(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], meshes: MeshSet, members: np.ndarray,
                      first_offset: int, stride: int) -> None:
        native = self.frame.device.native
        if native is None or not len(members):
            super().draw_mesh_set(shared, meshes, members, first_offset, stride)
            return
        recorded: Optional[_RecordedSet] = meshes.recorded
        if recorded is None:
            recorded = meshes.recorded = _RecordedSet(native, meshes)
        if recorded.frame is None or recorded.frame() is not self.frame:
            self.frame.kept.update(recorded.alive)
            recorded.frame = weakref.ref(self.frame)
        common = [self._listed(each) for each in shared]
        audit = self.frame.device.audit
        if audit is not None:
            audit.uses_resources(self.commands, [group for each in shared for _index, group, _offsets in each])
            audit.uses_resources(self.commands, recorded.alive)
        native.record_mesh_set(int(self.frame.device.instance), int(self.frame.device.handle), int(self.commands), common,
                               recorded.numbers, recorded.lists, recorded.args, np.ascontiguousarray(members, dtype=np.uint32), first_offset, stride)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def begin_occlusion(self, queries: OcclusionQueries, index: int) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        self.record.begin_query(queries.queries, index)

    def end_occlusion(self, queries: OcclusionQueries, index: int) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        self.record.end_query(queries.queries, index)

    def draw_indexed_indirect_many(self, buffer: Buffer, offset: int, count: int) -> None:
        assert isinstance(buffer, VulkanBuffer)
        if not self.frame.device.multi_draw:
            super().draw_indexed_indirect_many(buffer, offset, count)
            return
        self.frame.kept[buffer] = None
        self.bind()
        most = self.frame.device.most_draws
        for at in range(0, count, most):
            self.record.draw_indirect(buffer.handle, offset + 20 * at, min(most, count - at), True)


class _VulkanComputeEncoder(_Encoder, ComputePassEncoder):
    #: Whether the pass has dispatched.
    dispatched = False

    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        self.bind()
        if self.dispatched:
            # What one dispatch writes, the next of the pass reads.
            self.record.barrier([], True)
        self.dispatched = True
        self.record.dispatch(x, y, z)
