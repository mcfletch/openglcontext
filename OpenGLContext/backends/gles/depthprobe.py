"""The depth probe on OpenGL ES; see :mod:`OpenGLContext.render.depthprobe`."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy as np
from OpenGL import GLES3

from OpenGLContext.backends.common.depthprobe import FRAGMENT, VERTEX
from OpenGLContext.backends.gles import shaders
from OpenGLContext.render.depthprobe import decode_depth

__all__ = ['DepthProbe']


def _name(name: int) -> Any:
    """A GL name as the one-value GLuint array a delete takes without copying it."""
    return np.array([name], dtype=np.uint32)


class DepthProbe:
    """Samples depth texels into colour pixels that can be read back."""

    def __init__(self) -> None:
        #: The program, the vertex array of sample positions and its buffer,
        #: and the row target, each ``None`` until the first draw.
        self.program: Optional[int] = None
        self.vao: Optional[int] = None
        self.buffer: Optional[int] = None
        self.target: Optional[int] = None
        self._target_texture: Optional[int] = None
        self._width = 0
        self._saved_read = 0

    # -- the work -----------------------------------------------------------
    def read(self, depth_texture: int, samples: Sequence[tuple[int, int]]) -> list[float]:
        """The depths at ``samples``, ``(x, y)`` texels of ``depth_texture``."""
        if not samples:
            return []
        count = self.draw(depth_texture, samples)
        try:
            GLES3.glReadBuffer(GLES3.GL_COLOR_ATTACHMENT0)
            raw = GLES3.glReadPixels(0, 0, count, 1, GLES3.GL_RGBA, GLES3.GL_UNSIGNED_BYTE)
        finally:
            GLES3.glBindFramebuffer(GLES3.GL_READ_FRAMEBUFFER, self._saved_read)
        result = decode_depth(raw, count=count)
        assert isinstance(result, list)
        return result

    def draw(self, depth_texture: int, samples: Sequence[tuple[int, int]]) -> int:
        """Draw one pixel for each sample and answer how many.

        The row is left as the read framebuffer, for the caller to read into
        memory or a pixel buffer; every other binding and state is put back.
        The caller restores the read framebuffer binding it had.
        """
        count = len(samples)
        program, vao, buffer, target = self._ensure(count)
        self._saved_read = int(GLES3.glGetIntegerv(GLES3.GL_READ_FRAMEBUFFER_BINDING))
        saved = _Saved()
        try:
            GLES3.glBindFramebuffer(GLES3.GL_DRAW_FRAMEBUFFER, target)
            GLES3.glViewport(0, 0, count, 1)
            for capability in (GLES3.GL_DEPTH_TEST, GLES3.GL_BLEND, GLES3.GL_CULL_FACE,
                               GLES3.GL_SCISSOR_TEST):
                GLES3.glDisable(capability)
            GLES3.glColorMask(True, True, True, True)
            GLES3.glUseProgram(program)
            GLES3.glUniform1i(GLES3.glGetUniformLocation(program, 'uDepth'), 0)
            GLES3.glUniform1i(GLES3.glGetUniformLocation(program, 'uCount'), count)
            GLES3.glActiveTexture(GLES3.GL_TEXTURE0)
            GLES3.glBindTexture(GLES3.GL_TEXTURE_2D, depth_texture)
            GLES3.glTexParameteri(GLES3.GL_TEXTURE_2D, GLES3.GL_TEXTURE_COMPARE_MODE, GLES3.GL_NONE)
            GLES3.glBindVertexArray(vao)
            GLES3.glBindBuffer(GLES3.GL_ARRAY_BUFFER, buffer)
            positions = np.ascontiguousarray(samples, dtype=np.int32).reshape(count, 2)
            GLES3.glBufferData(GLES3.GL_ARRAY_BUFFER, positions.nbytes, positions, GLES3.GL_STREAM_DRAW)
            GLES3.glDrawArrays(GLES3.GL_POINTS, 0, count)
        finally:
            saved.restore()
        GLES3.glBindFramebuffer(GLES3.GL_READ_FRAMEBUFFER, target)
        return count

    def release(self) -> None:
        """Delete the GL objects; the next use makes them again."""
        if self.program is not None:
            GLES3.glDeleteProgram(self.program)
        if self.vao is not None:
            GLES3.glDeleteVertexArrays(1, _name(self.vao))
        if self.buffer is not None:
            GLES3.glDeleteBuffers(1, _name(self.buffer))
        if self.target is not None:
            GLES3.glDeleteFramebuffers(1, _name(self.target))
        if self._target_texture is not None:
            GLES3.glDeleteTextures(1, _name(self._target_texture))
        self.program = self.vao = self.buffer = self.target = self._target_texture = None
        self._width = 0

    # -- construction -------------------------------------------------------
    def _ensure(self, count: int) -> tuple[int, int, int, int]:
        """The program, vertex array, sample buffer and row target for ``count`` samples."""
        if self.program is None or self.vao is None or self.buffer is None:
            self.program = int(shaders.compile_program(
                shaders.compile_shader(VERTEX, GLES3.GL_VERTEX_SHADER),
                shaders.compile_shader(FRAGMENT, GLES3.GL_FRAGMENT_SHADER),
                validate=False))
            saved = _Saved()
            try:
                self.vao = int(GLES3.glGenVertexArrays(1))
                self.buffer = int(GLES3.glGenBuffers(1))
                GLES3.glBindVertexArray(self.vao)
                GLES3.glBindBuffer(GLES3.GL_ARRAY_BUFFER, self.buffer)
                GLES3.glEnableVertexAttribArray(0)
                GLES3.glVertexAttribIPointer(0, 2, GLES3.GL_INT, 0, None)
            finally:
                saved.restore()
        if self.target is None or count > self._width:
            self._resize_target(count)
        assert self.target is not None
        return self.program, self.vao, self.buffer, self.target

    def _resize_target(self, width: int) -> None:
        saved = _Saved()
        try:
            if self.target is None:
                self.target = int(GLES3.glGenFramebuffers(1))
            if self._target_texture is not None:
                GLES3.glDeleteTextures(1, _name(self._target_texture))
            self._target_texture = int(GLES3.glGenTextures(1))
            GLES3.glBindTexture(GLES3.GL_TEXTURE_2D, self._target_texture)
            GLES3.glTexStorage2D(GLES3.GL_TEXTURE_2D, 1, GLES3.GL_RGBA8, width, 1)
            GLES3.glBindFramebuffer(GLES3.GL_FRAMEBUFFER, self.target)
            GLES3.glFramebufferTexture2D(
                GLES3.GL_FRAMEBUFFER, GLES3.GL_COLOR_ATTACHMENT0, GLES3.GL_TEXTURE_2D,
                self._target_texture, 0)
            GLES3.glDrawBuffers(1, [GLES3.GL_COLOR_ATTACHMENT0])
        finally:
            saved.restore()
        self._width = width


class _Saved:
    """The bindings and switches a probe draw changes, put back by :meth:`restore`."""

    _SWITCHES = (GLES3.GL_DEPTH_TEST, GLES3.GL_BLEND, GLES3.GL_CULL_FACE, GLES3.GL_SCISSOR_TEST)

    def __init__(self) -> None:
        self.draw = int(GLES3.glGetIntegerv(GLES3.GL_DRAW_FRAMEBUFFER_BINDING))
        self.read = int(GLES3.glGetIntegerv(GLES3.GL_READ_FRAMEBUFFER_BINDING))
        self.viewport = [int(v) for v in GLES3.glGetIntegerv(GLES3.GL_VIEWPORT)]
        self.program = int(GLES3.glGetIntegerv(GLES3.GL_CURRENT_PROGRAM))
        self.vao = int(GLES3.glGetIntegerv(GLES3.GL_VERTEX_ARRAY_BINDING))
        self.buffer = int(GLES3.glGetIntegerv(GLES3.GL_ARRAY_BUFFER_BINDING))
        self.unit = int(GLES3.glGetIntegerv(GLES3.GL_ACTIVE_TEXTURE))
        self.texture = int(GLES3.glGetIntegerv(GLES3.GL_TEXTURE_BINDING_2D))
        self.mask = [bool(v) for v in GLES3.glGetBooleanv(GLES3.GL_COLOR_WRITEMASK)]
        self.switches = {c: bool(GLES3.glIsEnabled(c)) for c in self._SWITCHES}

    def restore(self) -> None:
        GLES3.glBindFramebuffer(GLES3.GL_DRAW_FRAMEBUFFER, self.draw)
        GLES3.glBindFramebuffer(GLES3.GL_READ_FRAMEBUFFER, self.read)
        GLES3.glViewport(*self.viewport)
        GLES3.glUseProgram(self.program)
        GLES3.glBindVertexArray(self.vao)
        GLES3.glBindBuffer(GLES3.GL_ARRAY_BUFFER, self.buffer)
        GLES3.glActiveTexture(self.unit)
        GLES3.glBindTexture(GLES3.GL_TEXTURE_2D, self.texture)
        GLES3.glColorMask(*self.mask)
        for capability, on in self.switches.items():
            (GLES3.glEnable if on else GLES3.glDisable)(capability)
