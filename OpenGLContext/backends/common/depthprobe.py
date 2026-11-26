"""The depth probe, shared by every GL-family backend, and its shaders, which are the same GLSL on each.

:class:`DepthProbe` samples depth texels into colour pixels that can be read back; see
:mod:`OpenGLContext.render.depthprobe`.  A backend subclasses it over its binding module.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Optional

import numpy as np

from OpenGLContext.backends.common.immediate import draw_buffers
from OpenGLContext.render.depthprobe import decode_depth

__all__ = ['FRAGMENT', 'VERTEX', 'DepthProbe']

VERTEX = """#version 330 core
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

FRAGMENT = """#version 330 core
flat in float vDepth;
out vec4 colour;
void main() {
    uint v = min(uint(clamp(vDepth, 0.0, 1.0) * 16777215.0 + 0.5), 16777215u);
    colour = vec4(float(v & 255u), float((v >> 8u) & 255u),
                  float((v >> 16u) & 255u), 255.0) / 255.0;
}
"""


def _name(name: int) -> Any:
    """A GL name as the one-value GLuint array a delete takes without copying it."""
    return np.array([name], dtype=np.uint32)


class DepthProbe:
    """Samples depth texels into colour pixels that can be read back.

    A backend subclasses it and sets ``api`` to its binding module and ``shaders`` to its module of
    ``compile_shader`` and ``compile_program``.
    """

    #: The binding module (``OpenGL.GL`` or ``OpenGL.GLES3``) the probe draws through.
    api: ClassVar[Any]
    #: The backend's shader compiling module.
    shaders: ClassVar[Any]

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
        api = self.api
        if not samples:
            return []
        count = self.draw(depth_texture, samples)
        try:
            api.glReadBuffer(api.GL_COLOR_ATTACHMENT0)
            raw = api.glReadPixels(0, 0, count, 1, api.GL_RGBA, api.GL_UNSIGNED_BYTE)
        finally:
            api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, self._saved_read)
        result = decode_depth(raw, count=count)
        assert isinstance(result, list)
        return result

    def draw(self, depth_texture: int, samples: Sequence[tuple[int, int]]) -> int:
        """Draw one pixel for each sample; the number of pixels drawn.

        The row is left as the read framebuffer, for the caller to read into
        memory or a pixel buffer; every other binding and state is put back.
        The caller restores the read framebuffer binding it had.
        """
        api = self.api
        count = len(samples)
        program, vao, buffer, target = self._ensure(count)
        self._saved_read = int(api.glGetIntegerv(api.GL_READ_FRAMEBUFFER_BINDING))
        saved = _Saved(api)
        try:
            api.glBindFramebuffer(api.GL_DRAW_FRAMEBUFFER, target)
            api.glViewport(0, 0, count, 1)
            for capability in (api.GL_DEPTH_TEST, api.GL_BLEND, api.GL_CULL_FACE,
                               api.GL_SCISSOR_TEST):
                api.glDisable(capability)
            api.glColorMask(True, True, True, True)
            api.glUseProgram(program)
            api.glUniform1i(api.glGetUniformLocation(program, 'uDepth'), 0)
            api.glUniform1i(api.glGetUniformLocation(program, 'uCount'), count)
            api.glActiveTexture(api.GL_TEXTURE0)
            api.glBindTexture(api.GL_TEXTURE_2D, depth_texture)
            api.glTexParameteri(api.GL_TEXTURE_2D, api.GL_TEXTURE_COMPARE_MODE, api.GL_NONE)
            api.glBindVertexArray(vao)
            api.glBindBuffer(api.GL_ARRAY_BUFFER, buffer)
            positions = np.ascontiguousarray(samples, dtype=np.int32).reshape(count, 2)
            api.glBufferData(api.GL_ARRAY_BUFFER, positions.nbytes, positions, api.GL_STREAM_DRAW)
            api.glDrawArrays(api.GL_POINTS, 0, count)
        finally:
            saved.restore()
        api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, target)
        return count

    def release(self) -> None:
        """Delete the GL objects; the next use makes them again."""
        api = self.api
        if self.program is not None:
            api.glDeleteProgram(self.program)
        if self.vao is not None:
            api.glDeleteVertexArrays(1, _name(self.vao))
        if self.buffer is not None:
            api.glDeleteBuffers(1, _name(self.buffer))
        if self.target is not None:
            api.glDeleteFramebuffers(1, _name(self.target))
        if self._target_texture is not None:
            api.glDeleteTextures(1, _name(self._target_texture))
        self.program = self.vao = self.buffer = self.target = self._target_texture = None
        self._width = 0

    # -- construction -------------------------------------------------------
    def _ensure(self, count: int) -> tuple[int, int, int, int]:
        """The program, vertex array, sample buffer and row target for ``count`` samples."""
        api = self.api
        shaders = self.shaders
        if self.program is None or self.vao is None or self.buffer is None:
            self.program = int(shaders.compile_program(
                shaders.compile_shader(VERTEX, api.GL_VERTEX_SHADER),
                shaders.compile_shader(FRAGMENT, api.GL_FRAGMENT_SHADER),
                validate=False))
            saved = _Saved(api)
            try:
                self.vao = int(api.glGenVertexArrays(1))
                self.buffer = int(api.glGenBuffers(1))
                api.glBindVertexArray(self.vao)
                api.glBindBuffer(api.GL_ARRAY_BUFFER, self.buffer)
                api.glEnableVertexAttribArray(0)
                api.glVertexAttribIPointer(0, 2, api.GL_INT, 0, None)
            finally:
                saved.restore()
        if self.target is None or count > self._width:
            self._resize_target(count)
        assert self.target is not None
        return self.program, self.vao, self.buffer, self.target

    def _resize_target(self, width: int) -> None:
        api = self.api
        saved = _Saved(api)
        try:
            if self.target is None:
                self.target = int(api.glGenFramebuffers(1))
            if self._target_texture is not None:
                api.glDeleteTextures(1, _name(self._target_texture))
            self._target_texture = int(api.glGenTextures(1))
            api.glBindTexture(api.GL_TEXTURE_2D, self._target_texture)
            api.glTexStorage2D(api.GL_TEXTURE_2D, 1, api.GL_RGBA8, width, 1)
            api.glBindFramebuffer(api.GL_FRAMEBUFFER, self.target)
            api.glFramebufferTexture2D(
                api.GL_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0, api.GL_TEXTURE_2D,
                self._target_texture, 0)
            api.glDrawBuffers(1, draw_buffers([api.GL_COLOR_ATTACHMENT0]))
        finally:
            saved.restore()
        self._width = width


class _Saved:
    """The bindings and switches a probe draw changes, put back by :meth:`restore`."""

    _SWITCHES = ('GL_DEPTH_TEST', 'GL_BLEND', 'GL_CULL_FACE', 'GL_SCISSOR_TEST')

    def __init__(self, api: Any) -> None:
        self.api = api
        self.draw = int(api.glGetIntegerv(api.GL_DRAW_FRAMEBUFFER_BINDING))
        self.read = int(api.glGetIntegerv(api.GL_READ_FRAMEBUFFER_BINDING))
        self.viewport = [int(v) for v in api.glGetIntegerv(api.GL_VIEWPORT)]
        self.program = int(api.glGetIntegerv(api.GL_CURRENT_PROGRAM))
        self.vao = int(api.glGetIntegerv(api.GL_VERTEX_ARRAY_BINDING))
        self.buffer = int(api.glGetIntegerv(api.GL_ARRAY_BUFFER_BINDING))
        self.unit = int(api.glGetIntegerv(api.GL_ACTIVE_TEXTURE))
        self.texture = int(api.glGetIntegerv(api.GL_TEXTURE_BINDING_2D))
        self.mask = [bool(v) for v in api.glGetBooleanv(api.GL_COLOR_WRITEMASK)]
        self.switches = {c: bool(api.glIsEnabled(c)) for c in (getattr(api, name) for name in self._SWITCHES)}

    def restore(self) -> None:
        api = self.api
        api.glBindFramebuffer(api.GL_DRAW_FRAMEBUFFER, self.draw)
        api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, self.read)
        api.glViewport(*self.viewport)
        api.glUseProgram(self.program)
        api.glBindVertexArray(self.vao)
        api.glBindBuffer(api.GL_ARRAY_BUFFER, self.buffer)
        api.glActiveTexture(self.unit)
        api.glBindTexture(api.GL_TEXTURE_2D, self.texture)
        api.glColorMask(*self.mask)
        for capability, on in self.switches.items():
            (api.glEnable if on else api.glDisable)(capability)
