"""Uniform buffers, block binding and loose uniforms on desktop OpenGL.

See :mod:`OpenGLContext.render.uniforms`.  A block's buffer is a ``GL_UNIFORM_BUFFER``
bound at the block's binding point with ``glBindBufferRange``; a program's blocks are
pointed at their binding points once, when it is linked.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, Optional

import numpy as np
from OpenGL import GL

from OpenGLContext.backends.common import uniforms as common
from OpenGLContext.render.device import UniformBlockLayout
from OpenGLContext.render.uniforms import LOCAL_BINDINGS, BlockRegistry, UniformValues

__all__ = ['UniformBuffer', 'bind_blocks', 'foreign_setter', 'set_foreign', 'set_loose', 'set_sampler_units']

#: ``GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT`` of the context that asked first.
_alignment: Optional[int] = None


def _offset_alignment() -> int:
    global _alignment
    if _alignment is None:
        _alignment = int(GL.glGetIntegerv(GL.GL_UNIFORM_BUFFER_OFFSET_ALIGNMENT))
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
        self.name = int(GL.glGenBuffers(1))
        GL.glBindBuffer(GL.GL_UNIFORM_BUFFER, self.name)
        GL.glBufferData(GL.GL_UNIFORM_BUFFER, self.stride * records, None, GL.GL_DYNAMIC_DRAW)
        GL.glBindBuffer(GL.GL_UNIFORM_BUFFER, 0)

    def holds(self, values: UniformValues) -> bool:
        held = self._held
        return held is not None and bool(np.array_equal(held, values.data))

    def update(self, values: UniformValues) -> bool:
        if self.holds(values):
            return False
        GL.glBindBuffer(GL.GL_UNIFORM_BUFFER, self.name)
        GL.glBufferSubData(GL.GL_UNIFORM_BUFFER, 0, self.layout.size, values.pointer)
        GL.glBindBuffer(GL.GL_UNIFORM_BUFFER, 0)
        self._held = values.data.copy()
        self.writes += 1
        return True

    def bind(self, binding: int, index: int = 0) -> None:
        if self.records == 1:
            GL.glBindBufferBase(GL.GL_UNIFORM_BUFFER, binding, self.name)
        else:
            GL.glBindBufferRange(
                GL.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)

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
                GL.glBindBuffer(GL.GL_UNIFORM_BUFFER, self.name)
                GL.glBufferData(
                    GL.GL_UNIFORM_BUFFER, self.stride * self.records, None, GL.GL_DYNAMIC_DRAW)
                self._records.clear()
                self._bound = -1
            GL.glBindBuffer(GL.GL_UNIFORM_BUFFER, self.name)
            GL.glBufferSubData(
                GL.GL_UNIFORM_BUFFER, index * self.stride, self.layout.size, values.pointer)
            self._records[key] = index
            self.writes += 1
        # A shared binding point is this ring's alone, so a record bound already stays bound.
        if index != self._bound or binding >= LOCAL_BINDINGS:
            if before is not None:
                before()
            GL.glBindBufferRange(
                GL.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)
            self._bound = index
        return index

    def delete(self) -> None:
        GL.glDeleteBuffers(1, [self.name])
        self.name = 0
        self._held = None


def _block_parameter(program: int, index: int, name: int) -> int:
    """One integer parameter of the uniform block ``index`` of ``program``."""
    answer = np.zeros(1, np.int32)
    GL.glGetActiveUniformBlockiv(program, index, name, answer)
    return int(answer[0])


def bind_blocks(program: int, registry: Optional[BlockRegistry] = None) -> None:
    """Point each block of ``program`` that ``registry`` (default: the engine's) names at its binding point.

    ``RuntimeError`` where the driver gives a block a size other than its layout's.
    """
    if registry is None:
        from OpenGLContext.render import blocks
        registry = blocks.REGISTRY
    count = int(GL.glGetProgramiv(program, GL.GL_ACTIVE_UNIFORM_BLOCKS))
    for index in range(count):
        length = _block_parameter(program, index, GL.GL_UNIFORM_BLOCK_NAME_LENGTH)
        name = common.block_name(GL.glGetActiveUniformBlockName(program, index, length))
        block = registry.get(name)
        if block is None:
            continue
        size = _block_parameter(program, index, GL.GL_UNIFORM_BLOCK_DATA_SIZE)
        common.check_block_size(name, size, block.layout)
        GL.glUniformBlockBinding(program, index, block.binding)


def set_sampler_units(program: int, units: Mapping[str, int]) -> None:
    """Give each sampler of ``program`` in ``units`` its texture unit; the program in use stays as it was."""
    previous = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
    GL.glUseProgram(program)
    try:
        for name, unit in units.items():
            location = GL.glGetUniformLocation(program, name)
            if location >= 0:
                GL.glUniform1i(location, unit)
    finally:
        GL.glUseProgram(previous)


#: ``glUniform*`` by GLSL type, for the programs the engine does not write.
_FOREIGN = {
    'float': GL.glUniform1fv, 'vec2': GL.glUniform2fv, 'vec3': GL.glUniform3fv, 'vec4': GL.glUniform4fv,
    'int': GL.glUniform1iv, 'ivec2': GL.glUniform2iv, 'ivec3': GL.glUniform3iv, 'ivec4': GL.glUniform4iv,
    'uint': GL.glUniform1uiv, 'uvec2': GL.glUniform2uiv, 'uvec3': GL.glUniform3uiv,
    'uvec4': GL.glUniform4uiv,
}
_FOREIGN_MATRIX = {
    'mat2': GL.glUniformMatrix2fv, 'mat3': GL.glUniformMatrix3fv, 'mat4': GL.glUniformMatrix4fv,
    'mat2x3': GL.glUniformMatrix2x3fv, 'mat3x2': GL.glUniformMatrix3x2fv,
    'mat2x4': GL.glUniformMatrix2x4fv, 'mat4x2': GL.glUniformMatrix4x2fv,
    'mat3x4': GL.glUniformMatrix3x4fv, 'mat4x3': GL.glUniformMatrix4x3fv,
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
            upload(location, array.size // width, GL.GL_TRUE if transpose else GL.GL_FALSE, array)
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
        location = GL.glGetUniformLocation(program, name)
    if location < 0:
        return
    foreign_setter(kind)(location, value)
