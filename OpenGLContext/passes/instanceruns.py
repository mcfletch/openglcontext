"""Neighbouring instanced groups drawn with one call.

An instanced group is one mesh drawn once for each of its members. A scene of many props has many groups of
a few members each, and a group made of its own call costs the state it sets (textures, the material array,
the motion and instance buffers) however few members it has. Groups whose state is the same and whose meshes
are in one :class:`~OpenGLContext.scenegraph.meshpool.MeshPool` set that state once and are drawn by a
multi-draw call over one buffer of instances: each command names a mesh of the pool, how many instances to draw
and where in the buffer they begin (``baseInstance``), so the instance attributes and
``gl_BaseInstanceARB`` find each draw's own.

This module holds the parts that need no GL (which groups are neighbours of one run, the material array they
share, the commands of the call) and :class:`RunBuffers`, the buffers and vertex arrays a pass draws them with.
"""
from __future__ import annotations

import weakref
from collections.abc import Hashable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render import draws, resources
from OpenGLContext.render.device import BufferHint, BufferUsage, IndexFormat, PrimitiveTopology

__all__ = ['COMMAND_WORDS', 'RunBuffers', 'commands', 'merge_tables', 'run_bounds']

#: Words in one indexed indirect command: index count, instance count, first index, base vertex, first instance.
COMMAND_WORDS = 5


def run_bounds(keys: Sequence[Optional[Hashable]], materials: Sequence[int], limit: int) -> list[tuple[int, int]]:
    """The ``(start, stop)`` of each run of the groups in order, the ones with no run of their own among them

    Neighbouring groups with an equal ``keys`` entry that is not None are one run, which ends before the group
    that would take its materials (``materials`` is how many each group has) past ``limit``. A group with no key,
    or with more materials than ``limit``, is a run of itself. The runs cover every group once.
    """
    runs: list[tuple[int, int]] = []
    start = 0
    held: Any = None
    used = 0
    for at, (key, wants) in enumerate(zip(keys, materials, strict=True)):
        joins = (at > start and key is not None and key == held and used + wants <= limit and wants <= limit)
        if joins:
            used += wants
            continue
        if at > start:
            runs.append((start, at))
        start, held, used = at, key, wants
    if len(keys) > start:
        runs.append((start, len(keys)))
    return runs


def merge_tables(tables: Sequence[tuple[list[Any], Sequence[int]]]) -> tuple[list[Any], list[np.ndarray]]:
    """The materials of the groups of a run as one table, and for each group its members' indices into it

    ``tables`` are the ``(materials, indices)`` each group answers
    (:func:`~OpenGLContext.passes.instancing.group_material_table`).
    """
    materials: list[Any] = []
    indices: list[np.ndarray] = []
    for table, each in tables:
        indices.append(np.asarray(each, dtype=np.uint32) + len(materials))
        materials.extend(table)
    return materials, indices


def commands(slots: Sequence[Any], instances: Sequence[int]) -> np.ndarray:
    """The ``(n, 5)`` ``uint32`` array of the indirect commands that draw each group's mesh for its instances

    ``slots`` are the :class:`~OpenGLContext.scenegraph.meshpool.PoolSlot` of each group's mesh and ``instances``
    how many instances each draws, which are consecutive in the run's instance buffer.
    """
    found = np.zeros((len(slots), COMMAND_WORDS), dtype=np.uint32)
    first = 0
    for row, (slot, count) in enumerate(zip(slots, instances, strict=True)):
        found[row] = (slot.index_count, count, slot.first_index, slot.base_vertex, first)
        first += count
    return found


class RunBuffers:
    """The instances and commands of the runs a pass draws, and a vertex array for each mesh pool they draw from

    One buffer holds the per-instance attributes of every group of a run, written once and drawn from by
    each command at its own ``baseInstance``; another holds the commands. A buffer is written only where what it is
    given differs from what it holds, so a frame that draws what the one before did uploads nothing.
    """

    def __init__(self) -> None:
        self._instances: Optional[resources.BufferObject] = None
        self._commands: Optional[resources.BufferObject] = None
        self._held_instances: Optional[np.ndarray] = None
        self._held_commands: Optional[np.ndarray] = None
        self._meshes: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()

    def write(self, instances: np.ndarray, found: np.ndarray) -> None:
        """Hold ``instances`` (:func:`~OpenGLContext.passes.instancing.pack_instance_buffer`) and the ``found`` commands for the next draw"""
        if self._instances is None:
            self._instances = resources.create_buffer(BufferUsage.VERTEX, data=instances, hint=BufferHint.DYNAMIC)
        elif not _same(self._held_instances, instances):
            self._instances.replace(instances)
        self._held_instances = instances
        if self._commands is None:
            self._commands = resources.create_buffer(BufferUsage.INDIRECT, data=found, hint=BufferHint.DYNAMIC)
        elif not _same(self._held_commands, found):
            self._commands.replace(found)
        self._held_commands = found

    def draw(self, pool: Any, count: int) -> None:
        """Draw the first ``count`` commands written, each a mesh of ``pool``, with the context current"""
        assert self._instances is not None and self._commands is not None
        mesh = self._meshes.get(pool)
        if mesh is None:
            from OpenGLContext.passes.instancing import INSTANCE_LAYOUT
            mesh = self._meshes[pool] = draws.create_mesh(
                PrimitiveTopology.TRIANGLE_LIST, [*pool.vertex_inputs(), (self._instances, INSTANCE_LAYOUT)], 0, pool.index_buffer)
        mesh.bind()
        try:
            draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, count, 0, IndexFormat.UINT32, self._commands)
        finally:
            mesh.unbind()

    def release(self) -> None:
        """Delete the vertex arrays and buffers, with the context current"""
        for mesh in list(self._meshes.values()):
            try:
                mesh.delete()
            except Exception:  # noqa: BLE001 a release goes on to the object after a failed one
                pass
        self._meshes.clear()
        for buffer in (self._instances, self._commands):
            if buffer is not None:
                try:
                    buffer.delete()
                except Exception:  # noqa: BLE001 a release goes on to the object after a failed one
                    pass
        self._instances = self._commands = None
        self._held_instances = self._held_commands = None


def _same(held: Optional[np.ndarray], found: np.ndarray) -> bool:
    """Whether ``found`` is what ``held`` holds"""
    return held is not None and (held is found or (held.shape == found.shape and bool(np.array_equal(held, found))))
