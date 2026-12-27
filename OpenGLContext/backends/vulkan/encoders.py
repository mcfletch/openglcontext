"""The render and compute pass encoders of a Vulkan frame, and the native loop that records their runs and meshes."""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Optional, cast

import numpy as np

from OpenGLContext import nativecore
from OpenGLContext.backends.vulkan import formats
from OpenGLContext.backends.vulkan.audit import ints_of as ints_of_native
from OpenGLContext.backends.vulkan.pipelines import _VulkanBindGroup, _VulkanPipeline
from OpenGLContext.backends.vulkan.queries import _VulkanOcclusion
from OpenGLContext.backends.vulkan.resources import VulkanBuffer
from OpenGLContext.render.device import (
    BindGroup, Buffer, ComputePassEncoder, IndexFormat, MeshDraw, MeshPlan, MeshSet, OcclusionQueries, Pipeline, RenderPassEncoder, RunPlan,
)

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
        """The command buffer the pass records into, with every command of the pass so far in it."""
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


#: The native loop (``native/render_core``) that records runs and meshes, None where it is not installed or is built for another interface (:mod:`OpenGLContext.nativecore`) or ``OPENGLCONTEXT_NATIVE`` is ``off``.
NATIVE: Any = nativecore.load()


def _release_plan(number: int) -> None:
    """Give the native recorder back the plan registered as ``number``, as the plan is let go."""
    if NATIVE is not None:
        NATIVE.release_plans([number])


def _registered(plan: MeshPlan) -> int:
    """The number the native recorder keeps ``plan`` under, registered the first time it is asked and given back when the plan is let go."""
    found = plan.registered
    if found is None:
        assert NATIVE is not None
        assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup) and isinstance(plan.indices, VulkanBuffer)
        buffers = plan.buffers
        handles = [int(each.handle) for each in buffers if isinstance(each, VulkanBuffer)]
        assert len(handles) == len(buffers) <= 4
        found = plan.registered = NATIVE.register_plan(
            int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), handles, int(plan.indices.handle))
        weakref.finalize(plan, _release_plan, found).atexit = False
    return found


def _registered_run(plan: RunPlan) -> int:
    """The number the native recorder keeps the run ``plan`` under, registered the first time it is asked and given back when the plan is let go.

    A run binds its vertices, its extras and its joints and weights, each that it has in the next slot.
    """
    found = plan.registered
    if found is None:
        assert NATIVE is not None
        assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup)
        assert isinstance(plan.vertices, VulkanBuffer) and isinstance(plan.indices, VulkanBuffer)
        handles = [int(plan.vertices.handle)]
        for each in (plan.extras, plan.skin):
            if each is not None:
                assert isinstance(each, VulkanBuffer)
                handles.append(int(each.handle))
        found = plan.registered = NATIVE.register_plan(
            int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), handles, int(plan.indices.handle))
        weakref.finalize(plan, _release_plan, found).atexit = False
    return found


def _run_resources(plan: RunPlan) -> dict[Any, None]:
    """What a frame that draws the run ``plan`` keeps until it has run: the pipeline, the group, the buffers."""
    found: dict[Any, None] = plan.resources
    if found is None:
        found = plan.resources = dict.fromkeys(each for each in (plan.pipeline, plan.group, plan.vertices, plan.indices, plan.extras, plan.skin)
                                               if each is not None)
    return found


def _resources_of(plan: MeshPlan) -> dict[Any, None]:
    """What a frame that draws ``plan`` keeps until it has run: the pipeline, the group, the buffers."""
    found: dict[Any, None] = plan.resources
    if found is None:
        found = plan.resources = dict.fromkeys((plan.pipeline, plan.group, plan.indices, *plan.buffers))
    return found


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

    def draw_runs(self, shared: Sequence[tuple[int, BindGroup, Sequence[int]]],
                  runs: Sequence[tuple[RunPlan, int, Buffer, int, int]]) -> None:
        device = self.frame.device
        # A native loop that binds two vertex buffers a run records the runs that bind no joints and weights.
        joints = getattr(NATIVE, 'RUN_BUFFERS', 2) >= 3
        if NATIVE is None or not device.multi_draw or not runs or (not joints and any(each[0].skin is not None for each in runs)):
            super().draw_runs(shared, runs)
            return
        kept = self.frame.kept
        made = []
        for plan, mapping_offset, indirect, at, count in runs:
            held = plan.prepared
            if held is None:
                assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup)
                assert isinstance(plan.vertices, VulkanBuffer) and isinstance(plan.indices, VulkanBuffer)
                extras, skin = plan.extras, plan.skin
                assert extras is None or isinstance(extras, VulkanBuffer)
                assert skin is None or isinstance(skin, VulkanBuffer)
                held = plan.prepared = (
                    (int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), int(plan.vertices.handle),
                     0 if extras is None else int(extras.handle), int(plan.indices.handle), 0 if skin is None else int(skin.handle)),
                    dict.fromkeys(each for each in (plan.pipeline, plan.group, plan.vertices, plan.indices, extras, skin) if each is not None))
            assert isinstance(indirect, VulkanBuffer)
            handles = held[0]
            row = (handles[0], handles[1], handles[2], mapping_offset, handles[3], handles[4], handles[5], int(indirect.handle), at, count)
            made.append((*row, handles[6]) if joints else row)
            kept.update(held[1])
            kept[indirect] = None
        common = []
        for index, group, offsets in shared:
            assert isinstance(group, _VulkanBindGroup)
            common.append((index, int(group.set), list(offsets)))
            self.frame.hold_group(group)
        if device.audit is not None:
            device.audit.uses(self.commands, ints_of_native(made, common))
        NATIVE.record_runs(int(device.instance), int(device.handle), int(self.commands), common, made, device.most_draws)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_run_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[RunPlan], rows: np.ndarray,
                      indirect: Buffer) -> None:
        record = getattr(NATIVE, 'record_run_rows', None)
        if record is None or not len(rows) or self.frame.device.audit is not None:
            super().draw_run_rows(shared, plans, rows, indirect)
            return
        assert isinstance(indirect, VulkanBuffer)
        frame = self.frame
        device = frame.device
        kept, planned = frame.kept, frame.planned
        numbers = []
        for plan in plans:
            number = plan.registered
            numbers.append(_registered_run(plan) if number is None else number)
            if plan not in planned:
                planned.add(plan)
                kept.update(_run_resources(plan))
        kept[indirect] = None
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                frame.hold_group(group)
            common.append(listed)
        record(int(device.instance), int(device.handle), int(self.commands), common, np.asarray(numbers, dtype=np.uint32),
               np.ascontiguousarray(rows, dtype=np.int64), int(indirect.handle), device.most_draws)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_meshes(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], draws: Sequence[MeshDraw]) -> None:
        record = getattr(NATIVE, 'record_meshes', None)
        if record is None or not draws:
            super().draw_meshes(shared, draws)
            return
        kept = self.frame.kept
        made = []
        for draw in draws:
            plan = draw.plan
            held = plan.prepared
            if held is None:
                assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup) and isinstance(plan.indices, VulkanBuffer)
                buffers = plan.buffers
                vertex_handles = [int(each.handle) for each in buffers if isinstance(each, VulkanBuffer)]
                assert len(vertex_handles) == len(buffers)
                held = plan.prepared = (
                    (int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), vertex_handles, int(plan.indices.handle)),
                    dict.fromkeys((plan.pipeline, plan.group, plan.indices, *buffers)))
            handles = held[0]
            made.append((handles[0], handles[1], handles[2], draw.offsets, handles[3], handles[4], draw.index_count, draw.instances,
                         draw.first_index, draw.base_vertex, draw.first_instance, draw.shared))
            kept.update(held[1])
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                self.frame.hold_group(group)
            common.append(listed)
        if self.frame.device.audit is not None:
            self.frame.device.audit.uses(self.commands, ints_of_native(made, common))
        record(int(self.frame.device.instance), int(self.frame.device.handle), int(self.commands), common, made)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def _prepared_set(self, meshes: MeshSet) -> tuple[tuple[np.ndarray, np.ndarray, np.ndarray], dict[Any, None]]:
        """What the native recorder is given of ``meshes``: the number of each template's plan, its list of shared groups and its arguments, and what the plans keep alive.

        Made once for the set; the plans' numbers are given back when the set is let go.
        """
        held: Any = meshes.prepared
        if held is not None:
            return cast(tuple[tuple[np.ndarray, np.ndarray, np.ndarray], dict[Any, None]], held)
        numbers = []
        alive: dict[Any, None] = {}
        for plan in meshes.plans:
            numbers.append(_registered(plan))
            alive.update(_resources_of(plan))
        made = ((np.asarray(numbers, dtype=np.uint32), np.ascontiguousarray(meshes.shared, dtype=np.uint32),
                 np.ascontiguousarray(meshes.args, dtype=np.int32)), alive)
        meshes.prepared = made
        return made

    def draw_mesh_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[MeshPlan], rows: np.ndarray) -> None:
        record = getattr(NATIVE, 'record_mesh_rows', None)
        if record is None or not len(rows) or self.frame.device.audit is not None:
            super().draw_mesh_rows(shared, plans, rows)
            return
        frame = self.frame
        kept, planned = frame.kept, frame.planned
        numbers = []
        for plan in plans:
            numbers.append(_registered(plan))
            if plan not in planned:
                planned.add(plan)
                kept.update(_resources_of(plan))
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                frame.hold_group(group)
            common.append(listed)
        record(int(frame.device.instance), int(frame.device.handle), int(self.commands), common, np.asarray(numbers, dtype=np.uint32),
               np.ascontiguousarray(rows, dtype=np.int64))
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_mesh_set(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], meshes: MeshSet, members: np.ndarray,
                      first_offset: int, stride: int) -> None:
        record = getattr(NATIVE, 'record_mesh_set', None)
        if record is None or not len(members):
            super().draw_mesh_set(shared, meshes, members, first_offset, stride)
            return
        (plan, lists, args), alive = self._prepared_set(meshes)
        kept = self.frame.kept
        if meshes.kept_in is None or meshes.kept_in() is not self.frame:
            kept.update(alive)
            meshes.kept_in = weakref.ref(self.frame)
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                self.frame.hold_group(group)
                if self.frame.device.audit is not None:
                    self.frame.device.audit.uses_resources(self.commands, [group])
            common.append(listed)
        if self.frame.device.audit is not None:
            self.frame.device.audit.uses_resources(self.commands, alive)
        record(int(self.frame.device.instance), int(self.frame.device.handle), int(self.commands), common, plan, lists, args,
               np.ascontiguousarray(members, dtype=np.uint32), first_offset, stride)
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
