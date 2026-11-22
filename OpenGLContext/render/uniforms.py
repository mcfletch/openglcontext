"""Uniform blocks: the values a shader reads in a buffer, and the engine's registry of them.

A program takes its uniforms from blocks (``layout(std140) uniform FogBlock { ... };``)
that a buffer holds.  This module is the API-free half.  :class:`UniformValues` is
one record of a block in memory, written by name.  :class:`BlockRegistry` names each
of the engine's blocks and the binding point that every program using it reads it at,
so a buffer bound once serves each program that declares the block.  The buffers
themselves, and the link step that points a program's blocks at their binding points,
are the current backend's: :func:`make_buffer` makes a :class:`UniformBuffer`.

A sampler is not a block member.  :func:`set_sampler_units` gives a program's samplers
their texture units, and a program written by someone else (an X3D ``ComposedShader``)
is set field by field through :func:`set_foreign` since its uniforms are its author's.
"""
from __future__ import annotations

import ctypes
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Protocol

import numpy as np

from OpenGLContext import contextresources
from OpenGLContext.render import backend as _backend
from OpenGLContext.render.device import (
    UniformBlockLayout,
    UniformField,
    UniformSlot,
    UniformType,
)

__all__ = [
    'BlockRegistry', 'BlockState', 'BlockStore', 'LOCAL_BINDINGS', 'MAX_BINDINGS', 'UniformBlock', 'UniformBuffer', 'UniformSlot', 'UniformValues',
    'bind_blocks', 'foreign_setter', 'glsl_block', 'make_buffer', 'set_foreign', 'set_sampler_units', 'shared_blocks',
]

#: The binding points every API has (OpenGL ES 3.0's floor; desktop OpenGL has 36 or more).
MAX_BINDINGS = 24

#: The first binding point a local block may use.  A block of one pass or one node is local: its
#: owner binds it before each draw it matters to, so blocks of different owners share the points
#: from here up.  A shared block (one a buffer binds once for every program) has a point of
#: its own below this.
LOCAL_BINDINGS = 16

#: Per type: the numpy dtype of its components, the components in a column and the columns.
_SHAPES = {
    UniformType.FLOAT: (np.float32, 1, 1),
    UniformType.INT: (np.int32, 1, 1),
    UniformType.UINT: (np.uint32, 1, 1),
    UniformType.BOOL: (np.int32, 1, 1),
    UniformType.VEC2: (np.float32, 2, 1),
    UniformType.VEC3: (np.float32, 3, 1),
    UniformType.VEC4: (np.float32, 4, 1),
    UniformType.IVEC4: (np.int32, 4, 1),
    UniformType.MAT2: (np.float32, 2, 2),
    UniformType.MAT3: (np.float32, 3, 3),
    UniformType.MAT4: (np.float32, 4, 4),
}

Writer = Callable[[Any], None]


class UniformValues:
    """One record of a block in memory: ``data`` holds the bytes the buffer is given.

    A value is written by the name of the member it belongs to (``'fogDensity'``,
    ``'lights[2].position'``) and read back the same way.  A matrix is written in the order
    ``glUniformMatrix*`` takes it with no transpose: its columns one after another, as a
    ``(4, 4)`` array or a flat sequence.  A scalar array takes a sequence no longer than its
    count and leaves the elements after it as they were.  A name the block lacks raises
    ``KeyError``, and a value of the wrong size raises ``ValueError``.
    """

    __slots__ = ('layout', 'data', 'pointer', '_arrays', '_writers', '_transposed')

    def __init__(self, layout: UniformBlockLayout) -> None:
        self.layout = layout
        self.data = np.zeros(layout.size, np.uint8)
        #: The address of ``data``, for a buffer upload that takes a pointer.
        self.pointer = ctypes.c_void_p(self.data.ctypes.data)
        self._arrays = {
            np.float32: self.data.view(np.float32),
            np.int32: self.data.view(np.int32),
            np.uint32: self.data.view(np.uint32),
        }
        self._writers: dict[str, Writer] = {}
        self._transposed: dict[str, Writer] = {}

    def set(self, name: str, value: Any, transpose: bool = False) -> None:
        """Write ``value`` to the member ``name``; ``transpose`` reads a matrix as rows."""
        writers = self._transposed if transpose else self._writers
        writer = writers.get(name)
        if writer is None:
            writer = writers[name] = self._writer(name, transpose)
        writer(value)

    def get(self, name: str) -> np.ndarray:
        """A copy of the member ``name``: a scalar as a one-element array, a matrix as columns."""
        return np.array(self._view(self.layout.slot(name)))

    def copy(self) -> UniformValues:
        """A record of the same block holding the same bytes."""
        other = UniformValues(self.layout)
        other.data[:] = self.data
        return other

    def same_as(self, other: UniformValues) -> bool:
        """Whether ``other`` holds the same bytes."""
        return bool(np.array_equal(self.data, other.data))

    def _view(self, slot: UniformSlot) -> np.ndarray:
        """The numpy view of ``slot``: ``(rows,)``, ``(columns, rows)``, or one more axis for an array."""
        dtype, rows, columns = _SHAPES[slot.type]
        array = self._arrays[dtype]
        word = slot.offset // 4
        if slot.count == 0:
            if columns == 1:
                return array[word:word + rows]
            return array[word:word + columns * 4].reshape(columns, 4)[:, :rows]
        if columns == 1:
            elements = array[word:word + slot.count * 4].reshape(slot.count, 4)
            return elements[:, 0] if rows == 1 else elements[:, :rows]
        return array[word:word + slot.count * columns * 4].reshape(slot.count, columns, 4)[:, :, :rows]

    def _writer(self, name: str, transpose: bool) -> Writer:
        slot = self.layout.slot(name)
        dtype, rows, columns = _SHAPES[slot.type]
        view = self._view(slot)
        if slot.count:
            if transpose:
                raise ValueError('%s: an array of matrices is not written transposed' % (name,))
            per_element = rows * columns
            shape = view.shape[1:]

            def write_array(value: Any) -> None:
                values = np.asarray(value, dtype)
                count, remainder = divmod(values.size, per_element)
                if remainder or count > view.shape[0]:
                    raise ValueError('%s takes up to %d elements of %d values, not %d values'
                                     % (name, view.shape[0], per_element, values.size))
                view[:count] = values.reshape((count,) + shape)

            return write_array
        if columns > 1:
            if transpose:
                def write_transposed(value: Any) -> None:
                    view[...] = np.asarray(value, dtype).reshape(rows, columns).T
                return write_transposed

            def write_matrix(value: Any) -> None:
                view[...] = np.asarray(value, dtype).reshape(columns, rows)
            return write_matrix
        if rows == 1:
            def write_scalar(value: Any) -> None:
                view[0] = value
            return write_scalar

        def write_vector(value: Any) -> None:
            view[...] = np.asarray(value, dtype).reshape(rows)
        return write_vector


@dataclass(frozen=True)
class UniformBlock:
    """A block of the engine: its GLSL ``name``, the ``binding`` point programs read it at, its ``layout``."""

    name: str
    binding: int
    layout: UniformBlockLayout

    def new_values(self) -> UniformValues:
        """A zeroed record of the block."""
        return UniformValues(self.layout)


class BlockRegistry:
    """The blocks of a program family by name, each with its own binding point."""

    def __init__(self) -> None:
        self._by_name: dict[str, UniformBlock] = {}
        self._by_binding: dict[int, UniformBlock] = {}

    def define(self, name: str, binding: int, fields: Sequence[UniformField]) -> UniformBlock:
        """Add the block ``name`` at ``binding``; the same definition again answers the first.

        A binding point from :data:`LOCAL_BINDINGS` up is shared by every local block that
        names it.  ``ValueError`` for a name used twice, a shared point another block has, or
        a point past :data:`MAX_BINDINGS`.
        """
        layout = UniformBlockLayout.std140(fields)
        existing = self._by_name.get(name)
        if existing is not None:
            if existing.binding == binding and existing.layout == layout:
                return existing
            raise ValueError('the block name %s is already defined, at binding %d'
                             % (name, existing.binding))
        if not 0 <= binding < MAX_BINDINGS:
            raise ValueError('the binding %d of %s is outside 0 to %d, the points every API has'
                             % (binding, name, MAX_BINDINGS - 1))
        other = self._by_binding.get(binding)
        if other is not None:
            raise ValueError('the binding %d of %s is already %s\'s' % (binding, name, other.name))
        block = UniformBlock(name, binding, layout)
        self._by_name[name] = block
        if binding < LOCAL_BINDINGS:
            self._by_binding[binding] = block
        return block

    def get(self, name: str) -> Optional[UniformBlock]:
        """The block called ``name``, or None for a block the registry lacks."""
        return self._by_name.get(name)

    def binding_of(self, name: str) -> Optional[int]:
        """The binding point of the block called ``name``, or None."""
        block = self._by_name.get(name)
        return None if block is None else block.binding

    def blocks(self) -> list[UniformBlock]:
        """Every block, in binding order."""
        return sorted(self._by_name.values(), key=lambda block: block.binding)


class BlockState:
    """One block's values and its buffer, owned by a pass, a node or a program object.

    ``values`` is written by name (:meth:`UniformValues.set`) and :meth:`commit` makes the buffer
    hold them and binds it at the block's binding point, so the draws that follow read them.
    A state of one record writes only when a value changed.  A state of several records is a ring
    that takes a new record at each commit, for values that change every draw.  The buffer is made
    at the first commit, with the context current, and :meth:`release` frees it.
    """

    __slots__ = ('block', 'values', 'records', 'buffer', 'bound')

    def __init__(self, block: UniformBlock, records: int = 1) -> None:
        self.block = block
        self.values = block.new_values()
        self.records = records
        self.buffer: Optional[UniformBuffer] = None
        #: Whether the buffer has been bound at a binding point no other block uses, which keeps it.
        self.bound = False

    def set(self, name: str, value: Any, transpose: bool = False) -> None:
        """Write ``value`` to the member ``name`` of the values; see :meth:`UniformValues.set`."""
        self.values.set(name, value, transpose)

    def commit(self, before: Optional[Callable[[], None]] = None) -> bool:
        """Bind a buffer holding the values at the block's binding point; answers whether it wrote.

        ``before`` is called ahead of a change to what the draws that follow read, so a caller
        that holds draws made with the old values can issue them first: a write to a buffer of
        one record, a different record of a ring bound, and a ring starting over.  A commit that
        changes nothing calls nothing.
        """
        buffer = self.buffer
        if buffer is None:
            buffer = self.buffer = make_buffer(self.block.layout, self.records)
            self.bound = False
        wrote = False
        if self.records == 1:
            if not buffer.holds(self.values):
                if before is not None:
                    before()
                buffer.update(self.values)
                wrote = True
            # A shared block has a binding point of its own, so it is bound once.
            if not self.bound or self.block.binding >= LOCAL_BINDINGS:
                buffer.bind(self.block.binding)
                self.bound = True
        else:
            writes = buffer.writes
            buffer.push(self.values, self.block.binding, before)
            wrote = buffer.writes != writes
        return wrote

    def release(self) -> None:
        """Free the buffer, with the context it was made in current; a later commit makes it again."""
        buffer, self.buffer = self.buffer, None
        self.bound = False
        if buffer is not None:
            buffer.delete()


class BlockStore:
    """The shared blocks of one context, one :class:`BlockState` each.

    A shared block has a binding point of its own, so every program that declares it reads the
    one buffer, whoever wrote it: the frame's display, fog, clip planes and the like are set once
    for all of a context's programs.  Writing and committing a block is the owner's work, and the
    buffers are freed when the context is.
    """

    def __init__(self) -> None:
        self._states: dict[str, BlockState] = {}

    def state(self, block: UniformBlock, records: int = 1) -> BlockState:
        """The state of ``block``, made at the first ask with ``records`` records."""
        found = self._states.get(block.name)
        if found is None:
            found = self._states[block.name] = BlockState(block, records)
        return found

    def release(self) -> None:
        """Free every buffer, with the context current."""
        for state in self._states.values():
            state.release()
        self._states.clear()


_STORES: dict[Any, BlockStore] = {}
_STORES_LOCK = threading.Lock()


def shared_blocks() -> BlockStore:
    """The current context's :class:`BlockStore`, made at the first ask."""
    key = contextresources.context_key()
    store = _STORES.get(key)
    if store is None:
        with _STORES_LOCK:
            store = _STORES.setdefault(key, BlockStore())
    return store


@contextresources.on_context_lost
def _release_stores() -> None:
    """Free the context's shared blocks as it is torn down."""
    with _STORES_LOCK:
        store = _STORES.pop(contextresources.context_key(), None)
    if store is not None:
        if contextresources.deletable():
            store.release()
        else:
            store._states.clear()


class UniformBuffer(Protocol):
    """The GPU storage of one block: one record, or a ring of them for values that change each draw."""

    layout: UniformBlockLayout
    #: The records the buffer holds.
    records: int

    def holds(self, values: UniformValues) -> bool:
        """Whether record 0 is what :meth:`update` last wrote and ``values`` equal it."""

    def update(self, values: UniformValues) -> bool:
        """Write ``values`` as record 0 unless the buffer already holds them; answers whether it wrote."""

    def bind(self, binding: int, index: int = 0) -> None:
        """Make record ``index`` the one programs read their block at ``binding`` from."""

    #: Writes the buffer has made, which a caller compares to learn whether a push wrote.
    writes: int

    def push(self, values: UniformValues, binding: int, before: Optional[Callable[[], None]] = None) -> int:
        """Bind a record of the ring holding ``values`` at ``binding`` and answer its index.

        A record that already holds the same bytes is bound as it is, so a frame that repeats
        the last one's draws writes nothing.  Otherwise ``values`` go to the next record, after
        ``before`` is called.  The ring starts again at record 0 after the last one with new
        storage, and the records of draws already issued keep their contents.
        """

    def delete(self) -> None:
        """Free the buffer; it is not used again."""


def make_buffer(layout: UniformBlockLayout, records: int = 1) -> UniformBuffer:
    """A buffer of ``records`` records of ``layout`` on the current context."""
    buffer: UniformBuffer = _backend.current_gl().make_uniform_buffer(layout, records)
    return buffer  


def bind_blocks(program: int, registry: Optional[BlockRegistry] = None) -> None:
    """Point the blocks of ``program`` that ``registry`` (default: the engine's) names at their binding points.

    A backend does this when it links a program (:func:`OpenGLContext.render.shading.compileProgram`),
    so a caller needs it only for a registry of its own.  ``RuntimeError`` where the driver gives a
    block a size other than its layout's.
    """
    _backend.current_gl().bind_uniform_blocks(program, registry)


def glsl_block(name: str, layout: UniformBlockLayout) -> str:
    """The GLSL declaration of the block ``name`` with the members of ``layout``, in order.

    For a program whose block is made from a plan (the members are known when the program is
    written); a struct member is not supported.
    """
    lines = ['layout(std140) uniform %s {' % (name,)]
    for item in layout.fields:
        if not isinstance(item.type, UniformType):
            raise ValueError('%s: a struct member is declared by hand' % (item.name,))
        lines.append('    %s %s%s;' % (item.type.value, item.name,
                                       '[%d]' % item.count if item.count > 1 else ''))
    lines.append('};')
    return '\n'.join(lines) + '\n'


def set_sampler_units(program: int, units: Mapping[str, int]) -> None:
    """Give the samplers ``units`` (name to texture unit) of ``program`` their units.

    A sampler cannot be a block member and the GLSL ``binding`` qualifier is not in the
    versions every API has, so the unit is set on the program.  Names the program lacks
    are skipped.  The program is left in use.
    """
    _backend.current_gl().set_sampler_units(program, units)


def foreign_setter(kind: str) -> Callable[..., None]:
    """A function ``set(location, value)`` that sets a loose uniform of the GLSL type ``kind``.

    For the uniforms that cannot be block members: a sampler's unit, and a program someone else
    wrote.  The program is in use and ``location`` is its own.  A matrix type's function takes
    ``transpose=True`` to read the matrix by rows.  The function sets the uniform through the
    backend of the context current when it is called, so it can be made once.
    """
    resolved: list[Any] = [None, None]

    def set_uniform(location: int, value: Any, transpose: bool = False) -> None:
        backend = _backend.current()
        if resolved[0] is not backend:
            resolved[0], resolved[1] = backend, _backend.current_gl().foreign_setter(kind)
        if transpose:
            resolved[1](location, value, True)
        else:
            resolved[1](location, value)

    return set_uniform


def set_foreign(program: int, name: str, kind: str, value: Any, location: Optional[int] = None) -> None:
    """Set the loose uniform ``name`` of a program someone else wrote; the program is in use.

    ``kind`` is the GLSL type (``'float'``, ``'vec3'``, ``'mat4'``, ``'int'`` and so on).  The
    engine's own programs use blocks and never call this.
    """
    _backend.current_gl().set_foreign(program, name, kind, value, location)
