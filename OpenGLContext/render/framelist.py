"""A frame as a list of its passes, made before a command of it is recorded.

:class:`FrameList` is a :class:`~OpenGLContext.render.device.Frame` over a device's frame. A pass opened on it yields an encoder that keeps the
commands it is given, and closing the pass adds a :class:`FramePass` to :attr:`FrameList.passes`: its attachments, its commands, and so the
textures it reads and writes. :meth:`FrameList.play` then records the whole list into the device's frame, which is submitted as any other::

    frame = FrameList(device.begin_frame())
    with frame.render_pass(picture, depth) as encoder:
        encoder.set_pipeline(pipeline)
        encoder.draw(3)
    frame.play()
    device.submit(frame.frame)

The body of a pass runs where it is written: what is put off is the recording. A pass reads what its bind groups show
(:meth:`~OpenGLContext.render.device.BindGroup.textures`) and what its attachments are loaded with, so nothing is declared beside the commands.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from types import CodeType, TracebackType
from typing import Any, Optional
from weakref import WeakKeyDictionary

import numpy as np

from OpenGLContext.render.device import (
    BindGroup, Buffer, ComputePassEncoder, Frame, GpuTimer, IndexFormat, MeshDraw, MeshPlan, MeshSet, OcclusionQueries, Pipeline, Readback,
    RenderPassEncoder, RunPlan, Texture,
)

__all__ = ['ComputeCapture', 'FrameList', 'FramePass', 'RenderCapture', 'caller']

#: Functions that only open a pass for their caller, which is named in their place.
OPENERS = frozenset({'begin_pass'})

#: A command of a pass: the encoder's method, and what it is called with.
Command = tuple[str, tuple[Any, ...], dict[str, Any]]
#: Bind groups with the index and the dynamic offsets of each.
Shared = Sequence[tuple[int, BindGroup, Sequence[int]]]


#: The name of each function that has opened a pass, by its code.
_NAMES: 'WeakKeyDictionary[CodeType, str]' = WeakKeyDictionary()


def caller(depth: int) -> str:
    """The module and function ``depth`` frames up (``webgpuscreenpass.run``), past the helpers that only open a pass."""
    frame = sys._getframe(depth)
    while frame.f_back is not None and frame.f_code.co_name in OPENERS:
        frame = frame.f_back
    code = frame.f_code
    name = _NAMES.get(code)
    if name is None:
        name = _NAMES[code] = '%s.%s' % (os.path.basename(code.co_filename)[:-3], code.co_name)
    return name


@dataclass(eq=False, slots=True)
class FramePass:
    """One render or compute pass of a frame."""

    #: ``'render'`` or ``'compute'``.
    kind: str
    #: The module and function that opened the pass.
    recorder: str
    #: What the device's ``render_pass`` or ``compute_pass`` is called with.
    given: tuple[Any, ...]
    named: dict[str, Any]
    commands: list[Command] = field(default_factory=list)

    @property
    def color(self) -> Optional[Texture]:
        """The first colour attachment of a render pass, None where it has none."""
        found: Optional[Texture] = self.given[0] if self.kind == 'render' else None
        return found

    @property
    def depth(self) -> Optional[Texture]:
        """The depth attachment of a render pass, None where it has none."""
        found: Optional[Texture] = self.given[1] if self.kind == 'render' else None
        return found

    def _colours(self) -> Iterator[tuple[Texture, bool]]:
        """Each colour attachment and whether it keeps what it held."""
        clear = self.named.get('clear', ())
        if self.color is not None:
            yield self.color, clear is None
        clears = self.named.get('extra_clears', ())
        for number, texture in enumerate(self.named.get('extra_colors', ())):
            yield texture, (clears[number] if number < len(clears) else clear) is None

    def writes(self) -> tuple[Texture, ...]:
        """The textures the pass draws into, or that a compute pass names as written."""
        if self.kind == 'compute':
            return tuple(dict.fromkeys(self.named.get('writes', ())))
        found = dict.fromkeys(texture for texture, _kept in self._colours())
        if self.depth is not None and not self.named.get('depth_read_only'):
            found[self.depth] = None
        return tuple(found)

    def reads(self) -> tuple[Texture, ...]:
        """The textures the pass binds, and the attachments it keeps or tests against; a compute pass writes the textures it names as written."""
        found: dict[Texture, None] = {}
        if self.kind == 'render':
            found.update((texture, None) for texture, kept in self._colours() if kept)
            if self.depth is not None and (self.named.get('keep_depth') or self.named.get('depth_read_only')):
                found[self.depth] = None
        for group in self.groups():
            found.update(dict.fromkeys(group.textures()))
        if self.kind == 'compute':
            for texture in self.writes():
                found.pop(texture, None)
        return tuple(found)

    def groups(self) -> Iterator[BindGroup]:
        """The bind groups the commands name, those of the plans they draw among them."""
        for name, given, _named in self.commands:
            if name == 'set_bind_group':
                yield given[1]
            elif name == 'draw_runs':
                yield from (group for _index, group, _offsets in given[0])
                yield from (run[0].group for run in given[1])
            elif name in _LISTED:
                yield from (group for each in given[0] for _index, group, _offsets in each)
                yield from (plan.group for plan in _plans(name, given[1]))

    def key(self) -> Optional[tuple[Any, ...]]:
        """What the pass is, for a frame that keeps what it recorded of one: equal for two passes that record the same commands with the same resources.

        None for a pass that draws lists made for its frame (those of :meth:`~OpenGLContext.render.device.RenderPassEncoder.draw_run_rows`
        and its like).  A key has no hash where a command was given something that has none.
        """
        commands = self.commands
        for each in commands:
            if each[0] in _DRAWS_LISTS:
                return None
        return (self.kind, self.given, tuple(self.named.items()),
                tuple([(name, given, tuple(named.items())) if named else (name, given) for name, given, named in commands]))

    def play(self, frame: Frame) -> None:
        """Record the pass into ``frame``."""
        opened = frame.render_pass if self.kind == 'render' else frame.compute_pass
        with opened(*self.given, **self.named) as encoder:
            for name, given, named in self.commands:
                if named:
                    getattr(encoder, name)(*given, **named)
                else:
                    getattr(encoder, name)(*given)


#: The commands given lists of bind groups.
_LISTED = frozenset({'draw_run_rows', 'draw_meshes', 'draw_mesh_rows', 'draw_mesh_set'})


#: The commands a key cannot name.
_DRAWS_LISTS = _LISTED | {'draw_runs'}

def _own(value: Any) -> Any:
    """``value`` with each list and array in it as a tuple, which its giver cannot change."""
    if isinstance(value, np.ndarray):
        value = value.tolist()
    return tuple([_own(each) for each in value]) if isinstance(value, (list, tuple)) else value


def _plans(name: str, given: Any) -> Sequence[Any]:
    """The plans of the second argument of the command ``name``."""
    if name == 'draw_mesh_set':
        plans: Sequence[Any] = given.plans
        return plans
    return [each.plan for each in given] if name == 'draw_meshes' else given


class RenderCapture(RenderPassEncoder):
    """The encoder of a render pass of a :class:`FrameList`, which keeps its commands."""

    def __init__(self, commands: list[Command], hold: Callable[[BindGroup], None]) -> None:
        self._commands = commands
        self._hold = hold

    def _add(self, name: str, *given: Any, **named: Any) -> None:
        self._commands.append((name, given, named))

    def _hold_all(self, shared: Sequence[Shared]) -> None:
        for each in shared:
            for _index, group, _offsets in each:
                self._hold(group)

    def set_area(self, x: int, y: int, width: int, height: int) -> None:
        self._add('set_area', x, y, width, height)

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        self._add('set_viewport', x, y, width, height)

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        self._add('set_scissor', x, y, width, height)

    def set_shading_rate(self, width: int, height: int) -> None:
        self._add('set_shading_rate', width, height)

    def set_pipeline(self, pipeline: Pipeline) -> None:
        self._add('set_pipeline', pipeline)

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        self._hold(group)
        self._add('set_bind_group', index, group, tuple(offsets))

    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        self._add('set_vertex_buffer', slot, buffer)

    def set_index_buffer(self, buffer: Buffer, format: IndexFormat = IndexFormat.UINT32) -> None:
        self._add('set_index_buffer', buffer, format)

    def draw(self, vertex_count: int, instance_count: int = 1, first_instance: int = 0, *, first_vertex: int = 0) -> None:
        self._add('draw', vertex_count, instance_count, first_instance, first_vertex=first_vertex)

    def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *, first_index: int = 0,
                     base_vertex: int = 0) -> None:
        self._add('draw_indexed', index_count, instance_count, first_instance, first_index=first_index, base_vertex=base_vertex)

    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        self._add('draw_indirect', buffer, offset, indexed)

    def draw_indexed_indirect_many(self, buffer: Buffer, offset: int, count: int) -> None:
        self._add('draw_indexed_indirect_many', buffer, offset, count)

    # The lists are copied: the pass that gives them fills the same ones again for its next call.

    def draw_runs(self, shared: Shared, runs: Sequence[tuple[RunPlan, int, Buffer, int, int]]) -> None:
        self._hold_all([shared])
        self._add('draw_runs', list(shared), list(runs))

    def draw_run_rows(self, shared: Sequence[Shared], plans: Sequence[RunPlan], rows: np.ndarray, indirect: Buffer) -> None:
        self._hold_all(shared)
        self._add('draw_run_rows', list(shared), list(plans), rows, indirect)

    def draw_meshes(self, shared: Sequence[Shared], draws: Sequence[MeshDraw]) -> None:
        self._hold_all(shared)
        self._add('draw_meshes', list(shared), list(draws))

    def draw_mesh_rows(self, shared: Sequence[Shared], plans: Sequence[MeshPlan], rows: np.ndarray) -> None:
        self._hold_all(shared)
        self._add('draw_mesh_rows', list(shared), list(plans), rows)

    def draw_mesh_set(self, shared: Sequence[Shared], meshes: MeshSet, members: np.ndarray, first_offset: int, stride: int) -> None:
        self._hold_all(shared)
        self._add('draw_mesh_set', list(shared), meshes, members, first_offset, stride)

    def begin_occlusion(self, queries: OcclusionQueries, index: int) -> None:
        self._add('begin_occlusion', queries, index)

    def end_occlusion(self, queries: OcclusionQueries, index: int) -> None:
        self._add('end_occlusion', queries, index)


class ComputeCapture(ComputePassEncoder):
    """The encoder of a compute pass of a :class:`FrameList`, which keeps its commands."""

    def __init__(self, commands: list[Command], hold: Callable[[BindGroup], None]) -> None:
        self._commands = commands
        self._hold = hold

    def set_pipeline(self, pipeline: Pipeline) -> None:
        self._commands.append(('set_pipeline', (pipeline,), {}))

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        self._hold(group)
        self._commands.append(('set_bind_group', (index, group, tuple(offsets)), {}))

    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        self._commands.append(('dispatch', (x, y, z), {}))


class _Open:
    """The ``with`` block of a pass being listed."""

    def __init__(self, frame: 'FrameList', listed: FramePass, encoder: Any) -> None:
        self.frame, self.listed, self.encoder = frame, listed, encoder

    def __enter__(self) -> Any:
        return self.encoder

    def __exit__(self, kind: Optional[type[BaseException]], error: Optional[BaseException], trace: Optional[TracebackType]) -> None:
        if kind is None:
            self.frame.steps.append(self.listed)


class _LaterReadback(Readback):
    """The texels a list reads back: the device's, once the list is played."""

    def __init__(self) -> None:
        self.found: Optional[Readback] = None
        self.released = False

    def ready(self) -> bool:
        return self.found is not None and self.found.ready()

    def result(self) -> list[np.ndarray]:
        if self.found is None:
            raise RuntimeError('the frame that reads the texels has not been played')
        return self.found.result()

    def release(self) -> None:
        self.released = True
        if self.found is not None:
            self.found.release()

    def played(self, found: Readback) -> None:
        """The device's read-back is ``found``."""
        self.found = found
        if self.released:
            found.release()


@dataclass(eq=False)
class _Call:
    """A command of the frame between its passes."""

    name: str
    given: tuple[Any, ...]
    named: dict[str, Any]
    answer: Optional[_LaterReadback] = None

    def play(self, frame: Frame) -> None:
        found = getattr(frame, self.name)(*self.given, **self.named)
        if self.answer is not None:
            self.answer.played(found)


class FrameList(Frame):
    """The passes of a frame, and the copies and measurements between them, in order; ``frame`` is the device's, which :meth:`play` records them into."""

    def __init__(self, frame: Frame) -> None:
        self.frame = frame
        self.steps: list[FramePass | _Call] = []
        self._played = False
        self._held: set[BindGroup] = set()

    @property
    def passes(self) -> list[FramePass]:
        """The render and compute passes, in order."""
        return [each for each in self.steps if isinstance(each, FramePass)]

    def play(self) -> None:
        """Record the list into the device's frame, once."""
        self._open()
        self._played = True
        for each in self.steps:
            if isinstance(each, FramePass):
                self.frame.recorder = each.recorder
                self.frame.replay(each)
            else:
                each.play(self.frame)
        self.frame.recorder = ''

    def _open(self) -> None:
        if self._played:
            raise ValueError('the list has been played already')

    # -- what the passes are to each other ---------------------------------------------------

    def _touched(self) -> Iterator[tuple[int, tuple[Texture, ...], tuple[Texture, ...]]]:
        """``(position, textures read, textures written)`` of each step that names textures."""
        for at, each in enumerate(self.steps):
            if isinstance(each, FramePass):
                yield at, each.reads(), each.writes()
            elif each.name == 'copy_texture':
                yield at, (each.given[0],), (each.given[1],)
            elif each.name == 'generate_mipmaps':
                yield at, (each.given[0],), (each.given[0],)
            elif each.name == 'read_texels':
                yield at, tuple(texture for texture, _points in each.given[0]), ()

    def carried(self) -> set[Texture]:
        """The textures the list writes and reads first: they hold what a frame before this one wrote."""
        written: set[Texture] = set()
        early: set[Texture] = set()
        for _at, reads, writes in self._touched():
            early.update(each for each in reads if each not in written)
            written.update(writes)
        return early & written

    def lives(self) -> dict[Texture, tuple[int, int]]:
        """The positions in :attr:`steps` of the first and last step that touches each texture the list writes, those of :meth:`carried` left out.

        Two targets whose lives do not meet hold nothing of each other's while they are in use.
        """
        carried = self.carried()
        found: dict[Texture, tuple[int, int]] = {}
        for at, reads, writes in self._touched():
            for each in (*writes, *reads):
                if each in found:
                    found[each] = (found[each][0], at)
                elif each in writes and each not in carried:
                    found[each] = (at, at)
        return found

    # -- the frame's own interface -----------------------------------------------------------

    def hold(self, group: BindGroup) -> None:
        """Hold ``group`` in the device's frame, once however often the list names it; recording a command holds it again."""
        if group not in self._held:
            self._held.add(group)
            self.frame.hold(group)

    def abandon(self) -> None:
        self.frame.abandon()

    def render_pass(self, color: Optional[Texture], depth: Optional[Texture] = None, *given: Any, **named: Any) -> AbstractContextManager[RenderPassEncoder]:
        self._open()
        if given:
            raise TypeError('what a pass is besides its colour and its depth is given by name')
        for name, value in named.items():
            if isinstance(value, (list, np.ndarray)):
                named[name] = _own(value)
        listed = FramePass('render', caller(2), (color, depth), named)
        return _Open(self, listed, RenderCapture(listed.commands, self.hold))

    def compute_pass(self, writes: Sequence[Texture] = ()) -> AbstractContextManager[ComputePassEncoder]:
        self._open()
        listed = FramePass('compute', caller(2), (), {'writes': tuple(writes)})
        return _Open(self, listed, ComputeCapture(listed.commands, self.hold))

    def _call(self, name: str, *given: Any, **named: Any) -> _Call:
        self._open()
        made = _Call(name, given, named)
        self.steps.append(made)
        return made

    def reset_occlusion(self, queries: OcclusionQueries) -> None:
        self._call('reset_occlusion', queries)

    def resolve_occlusion(self, queries: OcclusionQueries, used: int, tag: Any = None) -> None:
        self._call('resolve_occlusion', queries, used, tag=tag)

    def stamp(self, timer: GpuTimer, index: int) -> None:
        self._call('stamp', timer, index)

    def resolve(self, timer: GpuTimer, tag: Any = None) -> None:
        self._call('resolve', timer, tag)

    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        answer = self._call('read_texels', reads).answer = _LaterReadback()
        return answer

    def copy_buffer(self, source: Buffer, destination: Buffer, size: int, source_offset: int = 0, destination_offset: int = 0) -> None:
        self._call('copy_buffer', source, destination, size, source_offset, destination_offset)

    def copy_texture(self, source: Texture, destination: Texture, width: int, height: int, source_origin: tuple[int, int] = (0, 0),
                     destination_origin: tuple[int, int] = (0, 0), source_level: int = 0, destination_level: int = 0) -> None:
        self._call('copy_texture', source, destination, width, height, source_origin, destination_origin, source_level, destination_level)

    def generate_mipmaps(self, texture: Texture) -> None:
        self._call('generate_mipmaps', texture)
