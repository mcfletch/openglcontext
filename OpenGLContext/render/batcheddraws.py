"""Many draws given to a render pass in one call.

A pass draws hundreds of meshes whose pipeline, bind groups and buffers are the same from frame to frame.  It makes a plan of each once
(:class:`MeshPlan`, :class:`RunPlan`) and each frame gives the encoder the plans with a row of numbers for each draw.

:class:`BatchedDraws` is the part of :class:`~OpenGLContext.render.device.RenderPassEncoder` that takes them.  It makes each draw with the
encoder's own commands, so every backend has these methods.  A backend that can record a list in one call overrides the method: the Vulkan one
overrides :meth:`~BatchedDraws.draw_run_rows`, :meth:`~BatchedDraws.draw_mesh_rows` and :meth:`~BatchedDraws.draw_mesh_set` where the native
core is installed.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

import numpy as np

if TYPE_CHECKING:
    from OpenGLContext.render.device import BindGroup, Buffer, Pipeline

__all__ = ['BatchedDraws', 'MESH_ROW_WIDTH', 'MeshDraw', 'MeshPlan', 'MeshSet', 'RUN_ROW_WIDTH', 'RunPlan']


@dataclass(eq=False)
class RunPlan:
    """What a run of draws binds that does not change from frame to frame: see :meth:`BatchedDraws.draw_runs`."""

    pipeline: Pipeline
    group: BindGroup
    vertices: Buffer
    extras: Optional[Buffer]
    indices: Buffer
    #: The frame of the pass that last drew the plan.
    used: int = 0
    #: The joints and weights of a run of skinned meshes, bound after ``extras``; None for meshes that are not skinned.
    skin: Optional[Buffer] = None
    #: What the backend that records the plan keeps with it, in a form of its own; None until it has.
    recorded: Any = None


@dataclass(eq=False)
class MeshPlan:
    """What a draw of a mesh binds that does not change from frame to frame: see :meth:`BatchedDraws.draw_meshes`."""

    pipeline: Pipeline
    #: The group at index 1.
    group: BindGroup
    #: The vertex buffers, from slot 0.
    buffers: tuple[Buffer, ...]
    indices: Buffer
    #: What the bind groups every draw of the plan shares are kept by in a pass.
    shared_key: Any = None
    #: Whether the group at index 1 has the draw's maps and its mapping block, whose offset follows the object block's.
    mapped: bool = True
    #: The frame of the pass that last drew the plan.
    used: int = 0
    #: What the backend that records the plan keeps with it, in a form of its own; None until it has.
    recorded: Any = None


#: The columns of a row of :meth:`BatchedDraws.draw_mesh_rows`.
MESH_ROW_WIDTH = 10
#: The columns of a row of :meth:`BatchedDraws.draw_run_rows`.
RUN_ROW_WIDTH = 5


class MeshDraw(NamedTuple):
    """One draw of :meth:`BatchedDraws.draw_meshes`: the plan, which list of shared groups it reads, the dynamic offsets of its group and its arguments."""

    plan: MeshPlan
    shared: int
    offsets: tuple[int, ...]
    index_count: int
    instances: int
    first_index: int
    base_vertex: int
    first_instance: int


@dataclass(eq=False)
class MeshSet:
    """The meshes a pass draws once each from a table of templates, for :meth:`BatchedDraws.draw_mesh_set`.

    Template ``t`` is drawn with ``plans[t]``, reads the shared groups listed at ``shared[t]``, and draws ``args[t]`` = index count, first
    index and base vertex.  A set is made once for the casters of a frame and drawn by each shadow map that sees some of them.
    """

    plans: tuple[MeshPlan, ...]
    #: For each template, the index of the list of shared groups it reads.
    shared: np.ndarray
    #: ``(n, 3)`` int32: index count, first index and base vertex of each template.
    args: np.ndarray
    #: What the backend that records the set keeps with it, in a form of its own; None until it has.
    recorded: Any = None


class BatchedDraws:
    """The draws of a render pass that are given as lists, each made with the commands of the encoder this is a part of."""

    if TYPE_CHECKING:
        def set_pipeline(self, pipeline: Pipeline) -> None: ...
        def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None: ...
        def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None: ...
        def set_index_buffer(self, buffer: Buffer) -> None: ...
        def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *,
                         first_index: int = 0, base_vertex: int = 0) -> None: ...
        def draw_indexed_indirect_many(self, buffer: Buffer, offset: int, count: int) -> None: ...

    def draw_runs(self, shared: Sequence[tuple[int, BindGroup, Sequence[int]]],
                  runs: Sequence[tuple[RunPlan, int, Buffer, int, int]]) -> None:
        """Bind and draw each of ``runs``: ``(plan, mapping offset, indirect buffer, byte offset of its records, record count)``.

        ``shared`` are the bind groups every run reads, ``(index, group, dynamic offsets)``, bound each time the pipeline
        changes.  Each run binds the group of its plan at index 1 with the mapping offset as its dynamic offset, then
        the plan's vertex buffers (its vertices, its extras and the joints and weights of a skinned run, each that it has in the
        next slot) and index buffer, and makes its multi-draw.  A device records them in one command where it can.
        """
        current = None
        for plan, mapping_offset, indirect, at, count in runs:
            if plan.pipeline is not current:
                current = plan.pipeline
                self.set_pipeline(current)
                for index, group, offsets in shared:
                    self.set_bind_group(index, group, offsets)
            self.set_bind_group(1, plan.group, (mapping_offset,))
            self.set_vertex_buffer(0, plan.vertices)
            if plan.extras is not None:
                self.set_vertex_buffer(1, plan.extras)
            if plan.skin is not None:
                self.set_vertex_buffer(1 if plan.extras is None else 2, plan.skin)
            self.set_index_buffer(plan.indices)
            self.draw_indexed_indirect_many(indirect, at, count)

    def draw_run_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[RunPlan], rows: np.ndarray,
                      indirect: Buffer) -> None:
        """Draw the rows of ``rows`` (``(n, RUN_ROW_WIDTH)`` integers), one multi-draw each, in order, as :meth:`draw_runs` draws.

        A row is the position of the run's plan in ``plans``, the list of ``shared`` groups it reads, the mapping offset, and the byte offset and
        number of its records in the ``indirect`` buffer.  A device records them in one command where it can.
        """
        found: list[tuple[RunPlan, int, Buffer, int, int]] = []
        listed = -1
        for plan, wanted, mapping_offset, at, count in rows.tolist():
            if wanted != listed and found:
                self.draw_runs(shared[listed], found)
                found = []
            listed = wanted
            found.append((plans[plan], mapping_offset, indirect, at, count))
        if found:
            self.draw_runs(shared[listed], found)

    def draw_meshes(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], draws: Sequence[MeshDraw]) -> None:
        """Bind and draw each of ``draws``, one indexed draw of a mesh each, in order.

        ``shared[draw.shared]`` are the bind groups the draw reads besides its own, ``(index, group, dynamic offsets)``, bound each time the
        pipeline or the list changes.  Each draw binds the group of its plan at index 1 with its offsets, the plan's vertex buffers from slot 0
        and its index buffer.  A device records them in one command where it can.
        """
        current: Optional[Pipeline] = None
        listed = -1
        for draw in draws:
            plan = draw.plan
            if plan.pipeline is not current or draw.shared != listed:
                if plan.pipeline is not current:
                    current = plan.pipeline
                    self.set_pipeline(current)
                listed = draw.shared
                for index, group, offsets in shared[listed]:
                    self.set_bind_group(index, group, offsets)
            self.set_bind_group(1, plan.group, draw.offsets)
            for slot, buffer in enumerate(plan.buffers):
                self.set_vertex_buffer(slot, buffer)
            self.set_index_buffer(plan.indices)
            self.draw_indexed(draw.index_count, draw.instances, draw.first_instance, first_index=draw.first_index, base_vertex=draw.base_vertex)

    def draw_mesh_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[MeshPlan], rows: np.ndarray) -> None:
        """Draw the rows of ``rows`` (``(n, MESH_ROW_WIDTH)`` integers), one indexed draw each, in order, as :meth:`draw_meshes` draws.

        A row is the position of the draw's plan in ``plans``, the list of ``shared`` groups it reads, how many dynamic offsets its group has (0 to 2) and the
        two offsets, then its index count, instance count, first index, base vertex and first instance.  A device records them in one command where it can.
        """
        draws = [MeshDraw(plans[row[0]], row[1], tuple(row[3:3 + row[2]]), row[5], row[6], row[7], row[8], row[9]) for row in rows.tolist()]
        self.draw_meshes(shared, draws)

    def draw_mesh_set(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], meshes: MeshSet, members: np.ndarray,
                      first_offset: int, stride: int) -> None:
        """Draw the templates of ``meshes`` named by ``members``, one indexed draw each, in order, as :meth:`draw_meshes` draws.

        The draw at position ``i`` reads the object block of its group at the dynamic offset ``first_offset + i * stride``.
        ``shared[k]`` are the groups the templates whose ``shared`` is ``k`` read.  A device records them in one command where it can.
        """
        args = meshes.args
        draws = [MeshDraw(meshes.plans[member], int(meshes.shared[member]), (first_offset + position * stride,),
                          int(args[member, 0]), 1, int(args[member, 1]), int(args[member, 2]), 0)
                 for position, member in enumerate(members.tolist())]
        self.draw_meshes(shared, draws)
