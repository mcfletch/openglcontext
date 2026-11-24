"""Uniform buffers, block binding and loose uniforms of a GL-family binding, shared by desktop OpenGL and OpenGL ES.

:mod:`OpenGLContext.render.uniforms` describes the buffers.  :class:`UniformBuffer` is the
storage of a block as a ``GL_UNIFORM_BUFFER`` bound at the block's binding point with
``glBindBufferRange``, over the binding its subclass names; :class:`UniformKit` points a
program's blocks at their binding points when it is linked and sets loose uniforms.  The
arithmetic of where a record lies and what the driver must agree on needs no API and is in
the functions below.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, ClassVar, Optional

import numpy as np

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import UniformBlockLayout
from OpenGLContext.render.uniforms import LOCAL_BINDINGS, BlockRegistry, UniformValues

__all__ = ['RingCursor', 'UniformBuffer', 'UniformKit', 'block_name', 'check_block_size', 'offset_alignment',
           'record_stride']


def record_stride(size: int, records: int, alignment: int) -> int:
    """The bytes from one record of a block of ``size`` bytes to the next.

    A buffer bound by range starts each record at a multiple of the driver's offset
    ``alignment``.  A buffer of one record needs no padding.
    """
    if records == 1:
        return size
    return -(-size // alignment) * alignment


class RingCursor:
    """The next record of a ring of ``records``, and whether taking it wrapped to record 0."""

    __slots__ = ('records', 'next_index')

    def __init__(self, records: int) -> None:
        if records < 1:
            raise ValueError('a ring has 1 record or more, not %d' % (records,))
        self.records = records
        self.next_index = 0

    def take(self) -> tuple[int, bool]:
        """``(index, wrapped)``: the record to write, and whether the ring started again to give it."""
        wrapped = self.next_index >= self.records
        if wrapped:
            self.next_index = 0
        index = self.next_index
        self.next_index = index + 1
        return index, wrapped


def check_block_size(name: str, driver_size: int, layout: UniformBlockLayout) -> None:
    """``RuntimeError`` unless the size the driver gives the block ``name`` is the layout's.

    The driver sizes a block from its GLSL declaration, so a difference is a declaration
    whose members or their order are not the layout's.  The layout rounds the block up to 16
    bytes; a driver may report the end of the last member instead, which is less than 16
    bytes short of the layout's size.
    """
    if not layout.size - 16 < driver_size <= layout.size:
        raise RuntimeError(
            'the shader block %s is %d bytes in the driver and %d in its layout; the GLSL '
            'declaration and the UniformField list must give the same members in the same order'
            % (name, driver_size, layout.size))


def block_name(answer: Any) -> str:
    """The name PyOpenGL's ``glGetActiveUniformBlockName`` answered, as text.

    The binding answers a ``(length, characters)`` pair, the characters as a signed byte
    array ending in a zero byte; other versions answer the text.
    """
    if isinstance(answer, (list, tuple)):
        answer = answer[-1]
    if isinstance(answer, np.ndarray):
        answer = answer.astype(np.uint8).tobytes()
    if isinstance(answer, bytes):
        answer = answer.split(b'\0', 1)[0].decode('ascii')
    return str(answer)


_ALIGNMENT = 'uniform_buffer_offset_alignment'


def offset_alignment(api: Any) -> int:
    """``GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT`` of the current context of ``api``, asked once for each context."""
    table = render_backend.memo(api)
    if table is None:
        return int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT))
    alignment = table.get(_ALIGNMENT)
    if alignment is None:
        alignment = table[_ALIGNMENT] = int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT))
    return int(alignment)


class UniformBuffer:
    """The storage of one block as a ``GL_UNIFORM_BUFFER``; see :class:`OpenGLContext.render.uniforms.UniformBuffer`.

    A backend subclasses it and sets ``api`` to its binding module.
    """

    #: The binding module (``OpenGL.GL`` or ``OpenGL.GLES3``) the buffer is made and bound through.
    api: ClassVar[Any]

    def __init__(self, layout: UniformBlockLayout, records: int = 1) -> None:
        api = self.api
        self.layout = layout
        self.records = records
        self.stride = record_stride(layout.size, records, offset_alignment(api))
        self._ring = RingCursor(records)
        #: The record each content written to the ring since it last started over is in.
        self._records: dict[bytes, int] = {}
        #: Writes made to the buffer, for a caller that asks whether a push wrote.
        self.writes = 0
        #: The record :meth:`push` bound last, or -1.
        self._bound = -1
        self._held: Optional[np.ndarray] = None
        self.name = int(api.glGenBuffers(1))
        api.glBindBuffer(api.GL_UNIFORM_BUFFER, self.name)
        api.glBufferData(api.GL_UNIFORM_BUFFER, self.stride * records, None, api.GL_DYNAMIC_DRAW)
        api.glBindBuffer(api.GL_UNIFORM_BUFFER, 0)

    def holds(self, values: UniformValues) -> bool:
        held = self._held
        return held is not None and bool(np.array_equal(held, values.data))

    def update(self, values: UniformValues) -> bool:
        if self.holds(values):
            return False
        api = self.api
        api.glBindBuffer(api.GL_UNIFORM_BUFFER, self.name)
        api.glBufferSubData(api.GL_UNIFORM_BUFFER, 0, self.layout.size, values.pointer)
        api.glBindBuffer(api.GL_UNIFORM_BUFFER, 0)
        self._held = values.data.copy()
        self.writes += 1
        return True

    def bind(self, binding: int, index: int = 0) -> None:
        api = self.api
        if self.records == 1:
            api.glBindBufferBase(api.GL_UNIFORM_BUFFER, binding, self.name)
        else:
            api.glBindBufferRange(
                api.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)

    def push(self, values: UniformValues, binding: int, before: Optional[Callable[[], None]] = None) -> int:
        api = self.api
        key = values.data.tobytes()
        index = self._records.get(key)
        if index is None:
            index, wrapped = self._ring.take()
            if wrapped:
                # A new storage for the buffer: draws already issued keep reading the old one,
                # and draws not yet issued are issued first.
                if before is not None:
                    before()
                api.glBindBuffer(api.GL_UNIFORM_BUFFER, self.name)
                api.glBufferData(
                    api.GL_UNIFORM_BUFFER, self.stride * self.records, None, api.GL_DYNAMIC_DRAW)
                self._records.clear()
                self._bound = -1
            api.glBindBuffer(api.GL_UNIFORM_BUFFER, self.name)
            api.glBufferSubData(
                api.GL_UNIFORM_BUFFER, index * self.stride, self.layout.size, values.pointer)
            self._records[key] = index
            self.writes += 1
        # A shared binding point is this ring's alone, so a record bound already stays bound.
        if index != self._bound or binding >= LOCAL_BINDINGS:
            if before is not None:
                before()
            api.glBindBufferRange(
                api.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)
            self._bound = index
        return index

    def delete(self) -> None:
        self.api.glDeleteBuffers(1, np.array([self.name], dtype=np.uint32))
        self.name = 0
        self._held = None
        self._records.clear()


#: The ``glUniform*v`` call for each vector type, by GLSL type.
_VECTOR_CALLS = {
    'float': 'glUniform1fv', 'vec2': 'glUniform2fv', 'vec3': 'glUniform3fv', 'vec4': 'glUniform4fv',
    'int': 'glUniform1iv', 'ivec2': 'glUniform2iv', 'ivec3': 'glUniform3iv', 'ivec4': 'glUniform4iv',
    'uint': 'glUniform1uiv', 'uvec2': 'glUniform2uiv', 'uvec3': 'glUniform3uiv', 'uvec4': 'glUniform4uiv',
}

#: The ``glUniformMatrix*fv`` call and the floats in one element, for each matrix type.
_MATRIX_CALLS = {
    'mat2': ('glUniformMatrix2fv', 4), 'mat3': ('glUniformMatrix3fv', 9), 'mat4': ('glUniformMatrix4fv', 16),
    'mat2x3': ('glUniformMatrix2x3fv', 6), 'mat3x2': ('glUniformMatrix3x2fv', 6),
    'mat2x4': ('glUniformMatrix2x4fv', 8), 'mat4x2': ('glUniformMatrix4x2fv', 8),
    'mat3x4': ('glUniformMatrix3x4fv', 12), 'mat4x3': ('glUniformMatrix4x3fv', 12),
}


class UniformKit:
    """Block binding and loose uniforms over one binding module."""

    def __init__(self, api: Any) -> None:
        self.api = api
        self._vectors = {kind: getattr(api, call) for kind, call in _VECTOR_CALLS.items()}
        self._matrices = {kind: (getattr(api, call), width) for kind, (call, width) in _MATRIX_CALLS.items()}

    def _block_parameter(self, program: int, index: int, name: int) -> int:
        """One integer parameter of the uniform block ``index`` of ``program``."""
        answer = np.zeros(1, np.int32)
        self.api.glGetActiveUniformBlockiv(program, index, name, answer)
        return int(answer[0])

    def bind_blocks(self, program: int, registry: Optional[BlockRegistry] = None) -> None:
        """Point each block of ``program`` that ``registry`` (default: the engine's) names at its binding point.

        ``RuntimeError`` where the driver gives a block a size other than its layout's.
        """
        api = self.api
        if registry is None:
            from OpenGLContext.render import blocks
            registry = blocks.REGISTRY
        count = int(api.glGetProgramiv(program, api.GL_ACTIVE_UNIFORM_BLOCKS))
        for index in range(count):
            length = self._block_parameter(program, index, api.GL_UNIFORM_BLOCK_NAME_LENGTH)
            name = block_name(api.glGetActiveUniformBlockName(program, index, length))
            block = registry.get(name)
            if block is None:
                continue
            size = self._block_parameter(program, index, api.GL_UNIFORM_BLOCK_DATA_SIZE)
            check_block_size(name, size, block.layout)
            api.glUniformBlockBinding(program, index, block.binding)

    def set_sampler_units(self, program: int, units: Mapping[str, int]) -> None:
        """Give each sampler of ``program`` in ``units`` its texture unit; the program in use stays as it was."""
        api = self.api
        previous = int(api.glGetIntegerv(api.GL_CURRENT_PROGRAM))
        api.glUseProgram(program)
        try:
            for name, unit in units.items():
                location = api.glGetUniformLocation(program, name)
                if location >= 0:
                    api.glUniform1i(location, unit)
        finally:
            api.glUseProgram(previous)

    def foreign_setter(self, kind: str) -> Callable[..., None]:
        """A function ``set(location, value)`` that sets a loose uniform of the GLSL type ``kind`` in the program in use.

        ``value`` holds one element or an array of them; a matrix is column by column, or row by
        row where the function is called with ``transpose=True``.
        """
        api = self.api
        if kind in self._matrices:
            upload, width = self._matrices[kind]

            def set_matrix(location: int, value: Any, transpose: bool = False) -> None:
                array = np.ascontiguousarray(value, np.float32)
                upload(location, array.size // width, api.GL_TRUE if transpose else api.GL_FALSE, array)
            return set_matrix
        vector = self._vectors[kind]
        dtype = np.int32 if kind.startswith('int') or kind.startswith('ivec') else (
            np.uint32 if kind.startswith('uint') or kind.startswith('uvec') else np.float32)
        count = {'float': 1, 'int': 1, 'uint': 1}.get(kind) or int(kind[-1])

        def set_vector(location: int, value: Any) -> None:
            array = np.ascontiguousarray(value, dtype)
            vector(location, array.size // count, array)
        return set_vector

    def set_foreign(self, program: int, name: str, kind: str, value: Any, location: Optional[int] = None) -> None:
        """Set the loose uniform ``name`` of the program in use; ``value`` holds one element or an array of them."""
        if location is None:
            location = self.api.glGetUniformLocation(program, name)
        if location < 0:
            return
        self.foreign_setter(kind)(location, value)
