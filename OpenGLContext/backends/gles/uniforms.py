"""Uniform buffers, block binding and loose uniforms on OpenGL ES.

See :mod:`OpenGLContext.render.uniforms`.  A block's buffer is a ``GL_UNIFORM_BUFFER``
bound at the block's binding point with ``glBindBufferRange``; a program's blocks are
pointed at their binding points once, when it is linked.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, Optional

import numpy as np
from OpenGL import GLES3

from OpenGLContext.backends.common import uniforms as common
from OpenGLContext.render.device import UniformBlockLayout
from OpenGLContext.render.uniforms import LOCAL_BINDINGS, BlockRegistry, UniformValues

__all__ = ['UniformBuffer', 'bind_blocks', 'foreign_setter', 'set_foreign', 'set_loose', 'set_sampler_units']

#: ``GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT`` of the context that asked first.
_alignment: Optional[int] = None


def _offset_alignment() -> int:
    global _alignment
    if _alignment is None:
        _alignment = int(GLES3.glGetIntegerv(GLES3.GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT))
    return _alignment


class UniformBuffer:
    """The storage of one block as a ``GL_UNIFORM_BUFFER``; see :class:`OpenGLContext.render.uniforms.UniformBuffer`."""

    def __init__(self, layout: UniformBlockLayout, records: int = 1) -> None:
        self.layout = layout
        self.records = records
        self.stride = common.record_stride(layout.size, records, _offset_alignment())
        self._ring = common.RingCursor(records)
        #: The record each content written to the ring since it last started over is in.
        self._records: dict[bytes, int] = {}
        #: Writes made to the buffer, for a caller that asks whether a push wrote.
        self.writes = 0
        #: The record :meth:`push` bound last, or -1.
        self._bound = -1
        self._held: Optional[np.ndarray] = None
        self.name = int(GLES3.glGenBuffers(1))
        GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, self.name)
        GLES3.glBufferData(GLES3.GL_UNIFORM_BUFFER, self.stride * records, None, GLES3.GL_DYNAMIC_DRAW)
        GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, 0)

    def holds(self, values: UniformValues) -> bool:
        held = self._held
        return held is not None and bool(np.array_equal(held, values.data))

    def update(self, values: UniformValues) -> bool:
        if self.holds(values):
            return False
        GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, self.name)
        GLES3.glBufferSubData(GLES3.GL_UNIFORM_BUFFER, 0, self.layout.size, values.pointer)
        GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, 0)
        self._held = values.data.copy()
        self.writes += 1
        return True

    def bind(self, binding: int, index: int = 0) -> None:
        if self.records == 1:
            GLES3.glBindBufferBase(GLES3.GL_UNIFORM_BUFFER, binding, self.name)
        else:
            GLES3.glBindBufferRange(
                GLES3.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)

    def push(self, values: UniformValues, binding: int, before: Optional[Callable[[], None]] = None) -> int:
        key = values.data.tobytes()
        index = self._records.get(key)
        if index is None:
            index, wrapped = self._ring.take()
            if wrapped:
                # A new storage for the buffer: draws already issued keep reading the old one,
                # and draws not yet issued are issued first.
                if before is not None:
                    before()
                GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, self.name)
                GLES3.glBufferData(
                    GLES3.GL_UNIFORM_BUFFER, self.stride * self.records, None, GLES3.GL_DYNAMIC_DRAW)
                self._records.clear()
                self._bound = -1
            GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, self.name)
            GLES3.glBufferSubData(
                GLES3.GL_UNIFORM_BUFFER, index * self.stride, self.layout.size, values.pointer)
            self._records[key] = index
            self.writes += 1
        # A shared binding point is this ring's alone, so a record bound already stays bound.
        if index != self._bound or binding >= LOCAL_BINDINGS:
            if before is not None:
                before()
            GLES3.glBindBufferRange(
                GLES3.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)
            self._bound = index
        return index

    def delete(self) -> None:
        GLES3.glDeleteBuffers(1, [self.name])
        self.name = 0
        self._held = None
        self._records.clear()


def _block_parameter(program: int, index: int, name: int) -> int:
    """One integer parameter of the uniform block ``index`` of ``program``."""
    answer = np.zeros(1, np.int32)
    GLES3.glGetActiveUniformBlockiv(program, index, name, answer)
    return int(answer[0])


def bind_blocks(program: int, registry: Optional[BlockRegistry] = None) -> None:
    """Point each block of ``program`` that ``registry`` (default: the engine's) names at its binding point.

    ``RuntimeError`` where the driver gives a block a size other than its layout's.
    """
    if registry is None:
        from OpenGLContext.render import blocks
        registry = blocks.REGISTRY
    count = int(GLES3.glGetProgramiv(program, GLES3.GL_ACTIVE_UNIFORM_BLOCKS))
    for index in range(count):
        length = _block_parameter(program, index, GLES3.GL_UNIFORM_BLOCK_NAME_LENGTH)
        name = common.block_name(GLES3.glGetActiveUniformBlockName(program, index, length))
        block = registry.get(name)
        if block is None:
            continue
        size = _block_parameter(program, index, GLES3.GL_UNIFORM_BLOCK_DATA_SIZE)
        common.check_block_size(name, size, block.layout)
        GLES3.glUniformBlockBinding(program, index, block.binding)


def set_sampler_units(program: int, units: Mapping[str, int]) -> None:
    """Give each sampler of ``program`` in ``units`` its texture unit; the program in use stays as it was."""
    previous = int(GLES3.glGetIntegerv(GLES3.GL_CURRENT_PROGRAM))
    GLES3.glUseProgram(program)
    try:
        for name, unit in units.items():
            location = GLES3.glGetUniformLocation(program, name)
            if location >= 0:
                GLES3.glUniform1i(location, unit)
    finally:
        GLES3.glUseProgram(previous)


#: ``glUniform*`` by GLSL type, for the programs the engine does not write.
_FOREIGN = {
    'float': GLES3.glUniform1fv, 'vec2': GLES3.glUniform2fv, 'vec3': GLES3.glUniform3fv, 'vec4': GLES3.glUniform4fv,
    'int': GLES3.glUniform1iv, 'ivec2': GLES3.glUniform2iv, 'ivec3': GLES3.glUniform3iv, 'ivec4': GLES3.glUniform4iv,
    'uint': GLES3.glUniform1uiv, 'uvec2': GLES3.glUniform2uiv, 'uvec3': GLES3.glUniform3uiv,
    'uvec4': GLES3.glUniform4uiv,
}
_FOREIGN_MATRIX = {
    'mat2': GLES3.glUniformMatrix2fv, 'mat3': GLES3.glUniformMatrix3fv, 'mat4': GLES3.glUniformMatrix4fv,
    'mat2x3': GLES3.glUniformMatrix2x3fv, 'mat3x2': GLES3.glUniformMatrix3x2fv,
    'mat2x4': GLES3.glUniformMatrix2x4fv, 'mat4x2': GLES3.glUniformMatrix4x2fv,
    'mat3x4': GLES3.glUniformMatrix3x4fv, 'mat4x3': GLES3.glUniformMatrix4x3fv,
}

#: The floats in one element of each matrix type.
_MATRIX_WIDTH = {
    'mat2': 4, 'mat3': 9, 'mat4': 16, 'mat2x3': 6, 'mat3x2': 6, 'mat2x4': 8, 'mat4x2': 8,
    'mat3x4': 12, 'mat4x3': 12,
}


def foreign_setter(kind: str) -> Callable[..., None]:
    """A function ``set(location, value)`` that sets a loose uniform of the GLSL type ``kind`` in the program in use.

    ``value`` holds one element or an array of them; a matrix is column by column, or row by
    row where the function is called with ``transpose=True``.
    """
    if kind in _FOREIGN_MATRIX:
        upload = _FOREIGN_MATRIX[kind]
        width = _MATRIX_WIDTH[kind]

        def set_matrix(location: int, value: Any, transpose: bool = False) -> None:
            array = np.ascontiguousarray(value, np.float32)
            upload(location, array.size // width, GLES3.GL_TRUE if transpose else GLES3.GL_FALSE, array)
        return set_matrix
    vector = _FOREIGN[kind]
    dtype = np.int32 if kind.startswith('int') or kind.startswith('ivec') else (
        np.uint32 if kind.startswith('uint') or kind.startswith('uvec') else np.float32)
    width = {'float': 1, 'int': 1, 'uint': 1}.get(kind) or int(kind[-1])

    def set_vector(location: int, value: Any) -> None:
        array = np.ascontiguousarray(value, dtype)
        vector(location, array.size // width, array)
    return set_vector


_SETTERS: dict[str, Callable[..., None]] = {}


def set_loose(kind: str, location: int, value: Any, transpose: bool = False) -> None:
    """Set the loose uniform at ``location`` of the program in use, of the GLSL type ``kind``."""
    setter = _SETTERS.get(kind)
    if setter is None:
        setter = _SETTERS[kind] = foreign_setter(kind)
    if transpose:
        setter(location, value, True)
    else:
        setter(location, value)


def set_foreign(program: int, name: str, kind: str, value: Any, location: Optional[int] = None) -> None:
    """Set the loose uniform ``name`` of the program in use; ``value`` holds one element or an array of them."""
    if location is None:
        location = GLES3.glGetUniformLocation(program, name)
    if location < 0:
        return
    foreign_setter(kind)(location, value)
