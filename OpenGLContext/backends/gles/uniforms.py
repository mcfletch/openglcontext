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
from OpenGLContext.render.uniforms import BlockRegistry, UniformValues

__all__ = ['UniformBuffer', 'bind_blocks', 'set_foreign', 'set_sampler_units']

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
            if before is not None:
                before()
            index, wrapped = self._ring.take()
            if wrapped:
                # A new storage for the buffer: draws already issued keep reading the old one.
                GLES3.glBindBuffer(GLES3.GL_UNIFORM_BUFFER, self.name)
                GLES3.glBufferData(
                    GLES3.GL_UNIFORM_BUFFER, self.stride * self.records, None, GLES3.GL_DYNAMIC_DRAW)
                self._records.clear()
            GLES3.glBindBufferRange(
                GLES3.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)
            GLES3.glBufferSubData(
                GLES3.GL_UNIFORM_BUFFER, index * self.stride, self.layout.size, values.pointer)
            self._records[key] = index
            self.writes += 1
        else:
            GLES3.glBindBufferRange(
                GLES3.GL_UNIFORM_BUFFER, binding, self.name, index * self.stride, self.layout.size)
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
_FOREIGN_MATRIX = {'mat2': GLES3.glUniformMatrix2fv, 'mat3': GLES3.glUniformMatrix3fv, 'mat4': GLES3.glUniformMatrix4fv}


def set_foreign(program: int, name: str, kind: str, value: Any, location: Optional[int] = None) -> None:
    """Set the loose uniform ``name`` of the program in use; ``value`` holds one element or an array of them."""
    if location is None:
        location = GLES3.glGetUniformLocation(program, name)
    if location < 0:
        return
    dtype = np.int32 if kind.startswith('int') or kind.startswith('ivec') else (
        np.uint32 if kind.startswith('uint') or kind.startswith('uvec') else np.float32)
    array = np.ascontiguousarray(value, dtype)
    if kind in _FOREIGN_MATRIX:
        width = {'mat2': 4, 'mat3': 9, 'mat4': 16}[kind]
        _FOREIGN_MATRIX[kind](location, array.size // width, GLES3.GL_FALSE, array)
        return
    width = {'float': 1, 'int': 1, 'uint': 1}.get(kind) or int(kind[-1])
    _FOREIGN[kind](location, array.size // width, array)
