"""Reading depth where the API has no read-back of it.

``glReadPixels`` of ``GL_DEPTH_COMPONENT`` is desktop GL's.  OpenGL ES 3 cannot
read a depth buffer, so a depth *texture* is read by drawing: one point for each
sample, each fetching its texel in the vertex shader and writing the 24-bit
value as the three low bytes of an RGBA8 pixel in a row of ``n`` pixels, which
is read as colour.  The same probe runs on desktop GL, which is how it is tested
on both.

A :class:`DepthProbe` holds one program, one vertex array and one target for a
GL context, made at its first use and given back by :meth:`~DepthProbe.release`.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy as np
from OpenGL import GL

from OpenGLContext.renderapi import shaders

__all__ = ['DepthProbe', 'decode_depth', 'encode_depth']

#: The largest 24-bit depth value.
_MAX = 16777215.0

_VERTEX = """#version 330 core
layout(location = 0) in ivec2 aSample;
uniform sampler2D uDepth;
uniform int uCount;
flat out float vDepth;
void main() {
    float x = (float(gl_VertexID) + 0.5) / float(uCount) * 2.0 - 1.0;
    gl_Position = vec4(x, 0.0, 0.0, 1.0);
    gl_PointSize = 1.0;
    vDepth = texelFetch(uDepth, aSample, 0).r;
}
"""

_FRAGMENT = """#version 330 core
flat in float vDepth;
out vec4 colour;
void main() {
    uint v = min(uint(clamp(vDepth, 0.0, 1.0) * 16777215.0 + 0.5), 16777215u);
    colour = vec4(float(v & 255u), float((v >> 8u) & 255u),
                  float((v >> 16u) & 255u), 255.0) / 255.0;
}
"""


def encode_depth(depth: float) -> bytes:
    """The four RGBA8 bytes the probe writes for a depth in 0 to 1."""
    value = int(min(max(float(depth), 0.0), 1.0) * _MAX + 0.5)
    return bytes([value & 255, (value >> 8) & 255, (value >> 16) & 255, 255])


def decode_depth(pixels: Any, count: Optional[int] = None) -> Any:
    """The depth in 0 to 1 that RGBA8 pixel bytes hold.

    One pixel answers a float; ``count`` pixels answer a list of them.
    """
    data = np.frombuffer(bytes(pixels), dtype=np.uint8).reshape(-1, 4)
    values = (data[:, 0].astype(np.uint32) | (data[:, 1].astype(np.uint32) << 8)
              | (data[:, 2].astype(np.uint32) << 16)) / _MAX
    if count is None:
        return float(values[0])
    return [float(value) for value in values[:count]]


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
            GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
            raw = GL.glReadPixels(0, 0, count, 1, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
        finally:
            GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self._saved_read)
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
        self._saved_read = int(GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING))
        saved = _Saved()
        try:
            GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, target)
            GL.glViewport(0, 0, count, 1)
            for capability in (GL.GL_DEPTH_TEST, GL.GL_BLEND, GL.GL_CULL_FACE,
                               GL.GL_SCISSOR_TEST):
                GL.glDisable(capability)
            GL.glColorMask(True, True, True, True)
            GL.glUseProgram(program)
            GL.glUniform1i(GL.glGetUniformLocation(program, 'uDepth'), 0)
            GL.glUniform1i(GL.glGetUniformLocation(program, 'uCount'), count)
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, depth_texture)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_COMPARE_MODE, GL.GL_NONE)
            GL.glBindVertexArray(vao)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
            positions = np.ascontiguousarray(samples, dtype=np.int32).reshape(count, 2)
            GL.glBufferData(GL.GL_ARRAY_BUFFER, positions.nbytes, positions, GL.GL_STREAM_DRAW)
            GL.glDrawArrays(GL.GL_POINTS, 0, count)
        finally:
            saved.restore()
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, target)
        return count

    def release(self) -> None:
        """Delete the GL objects; the next use makes them again."""
        if self.program is not None:
            GL.glDeleteProgram(self.program)
        if self.vao is not None:
            GL.glDeleteVertexArrays(1, _name(self.vao))
        if self.buffer is not None:
            GL.glDeleteBuffers(1, _name(self.buffer))
        if self.target is not None:
            GL.glDeleteFramebuffers(1, _name(self.target))
        if self._target_texture is not None:
            GL.glDeleteTextures(1, _name(self._target_texture))
        self.program = self.vao = self.buffer = self.target = self._target_texture = None
        self._width = 0

    # -- construction -------------------------------------------------------
    def _ensure(self, count: int) -> tuple[int, int, int, int]:
        """The program, vertex array, sample buffer and row target for ``count`` samples."""
        if self.program is None or self.vao is None or self.buffer is None:
            self.program = int(shaders.compileProgram(
                shaders.compileShader(_VERTEX, GL.GL_VERTEX_SHADER),
                shaders.compileShader(_FRAGMENT, GL.GL_FRAGMENT_SHADER),
                validate=False))
            saved = _Saved()
            try:
                self.vao = int(GL.glGenVertexArrays(1))
                self.buffer = int(GL.glGenBuffers(1))
                GL.glBindVertexArray(self.vao)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.buffer)
                GL.glEnableVertexAttribArray(0)
                GL.glVertexAttribIPointer(0, 2, GL.GL_INT, 0, None)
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
                self.target = int(GL.glGenFramebuffers(1))
            if self._target_texture is not None:
                GL.glDeleteTextures(1, _name(self._target_texture))
            self._target_texture = int(GL.glGenTextures(1))
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._target_texture)
            GL.glTexStorage2D(GL.GL_TEXTURE_2D, 1, GL.GL_RGBA8, width, 1)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.target)
            GL.glFramebufferTexture2D(
                GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D,
                self._target_texture, 0)
            GL.glDrawBuffers(1, [GL.GL_COLOR_ATTACHMENT0])
        finally:
            saved.restore()
        self._width = width


class _Saved:
    """The bindings and switches a probe draw changes, put back by :meth:`restore`."""

    _SWITCHES = (GL.GL_DEPTH_TEST, GL.GL_BLEND, GL.GL_CULL_FACE, GL.GL_SCISSOR_TEST)

    def __init__(self) -> None:
        self.draw = int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING))
        self.read = int(GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING))
        self.viewport = [int(v) for v in GL.glGetIntegerv(GL.GL_VIEWPORT)]
        self.program = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
        self.vao = int(GL.glGetIntegerv(GL.GL_VERTEX_ARRAY_BINDING))
        self.buffer = int(GL.glGetIntegerv(GL.GL_ARRAY_BUFFER_BINDING))
        self.unit = int(GL.glGetIntegerv(GL.GL_ACTIVE_TEXTURE))
        self.texture = int(GL.glGetIntegerv(GL.GL_TEXTURE_BINDING_2D))
        self.mask = [bool(v) for v in GL.glGetBooleanv(GL.GL_COLOR_WRITEMASK)]
        self.switches = {c: bool(GL.glIsEnabled(c)) for c in self._SWITCHES}

    def restore(self) -> None:
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, self.draw)
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self.read)
        GL.glViewport(*self.viewport)
        GL.glUseProgram(self.program)
        GL.glBindVertexArray(self.vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.buffer)
        GL.glActiveTexture(self.unit)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self.texture)
        GL.glColorMask(*self.mask)
        for capability, on in self.switches.items():
            (GL.glEnable if on else GL.glDisable)(capability)
