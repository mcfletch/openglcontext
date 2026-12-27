"""Where each instance of an instanced group was a frame ago, for the motion a resolved frame is drawn with.

A group's instances are drawn from per-instance vertex attributes, and every attribute location the vertex
shader has is taken, so the modelview an instance had a frame ago cannot be one more attribute. It is read
instead from a texel buffer, four RGBA32F texels to a matrix in the order the instances are drawn, through
``gl_InstanceID`` (``instanceBefore`` in ``pbr.vert``).

:class:`InstanceMotionBuffer` is that buffer. One serves every group of a pass: each group that moved appends
its matrices after the ones the groups before it wrote in the frame, and says where they begin. A group that
did not move writes nothing and is drawn without motion of its own.

See ``docs/lighting-pipeline.rst``.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import numpy as np
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureKind

__all__ = ['INSTANCE_MOTION_UNIT', 'InstanceMotionBuffer', 'instance_motion_supported']

log = logging.getLogger(__name__)

#: The texture unit the vertex shader reads the matrices from: above the units the material, shadow, IBL, layer and
#: probe-grid samplers take, and the joint palettes' (``scenegraph.skinning``).
INSTANCE_MOTION_UNIT = 40

#: Bytes in one matrix: sixteen floats.
MATRIX_BYTES = 64

#: Texels in one matrix, which a texel buffer's size limit counts.
MATRIX_TEXELS = 4

#: Matrices the buffer holds before it grows, and the most it is grown to where the driver does not report a limit
#: (the least a GL 3.3 driver allows, 65536 texels).
INITIAL_MATRICES = 1024
DEFAULT_LIMIT_TEXELS = 65536


def instance_motion_supported() -> bool:
    """Whether this driver has a texture unit for the matrices of the frame before."""
    combined = RenderCapabilities.detect().limit('max_combined_texture_units')
    return combined is not None and combined > INSTANCE_MOTION_UNIT


class InstanceMotionBuffer:
    """A growable texel buffer of instance modelviews, filled once each frame and left bound to its unit."""

    def __init__(self, limit: Optional[int] = None) -> None:
        texels = limit if limit is not None else RenderCapabilities.detect().limit(
            'max_texture_buffer_size', DEFAULT_LIMIT_TEXELS)
        #: The most matrices the buffer will hold: what the driver lets a texel buffer address.
        self.limit = max(int(texels or DEFAULT_LIMIT_TEXELS) // MATRIX_TEXELS, 1)
        self.capacity = min(INITIAL_MATRICES, self.limit)
        #: The matrices written this frame, which is where the next group's begin.
        self.cursor = 0
        self._frame: Any = None
        self._buffer = resources.create_buffer(BufferUsage.TEXEL, self.capacity * MATRIX_BYTES, hint=BufferHint.DYNAMIC)
        self._texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
        self._texture.bind(INSTANCE_MOTION_UNIT)
        self._texture.attach_buffer(self._buffer, TextureFormat.RGBA32_FLOAT)
        resources.select_texture_unit(0)

    @property
    def buffer(self) -> Any:
        """The buffer object the matrices are in."""
        return self._buffer

    @property
    def texture(self) -> Any:
        """The texture object the vertex shader reads the buffer through."""
        return self._texture

    def write(self, frame: Any, matrices: np.ndarray) -> Optional[int]:
        """Append ``matrices``, an ``(n, 4, 4)`` array of the frame numbered ``frame``; the index of the first, or None where they do not fit.

        The first write of a frame starts again from the front, on new storage, so a draw of the frame before
        that has not finished keeps the matrices it reads. A buffer that is full grows by doubling up to
        :attr:`limit`; a group that would pass the limit is not written and is drawn without motion of its own.
        """
        count = len(matrices)
        if frame != self._frame:
            self._frame = frame
            self.cursor = 0
            self._buffer.replace(size=self.capacity * MATRIX_BYTES)
        end = self.cursor + count
        if end > self.limit:
            return None
        if end > self.capacity:
            self.capacity = min(max(self.capacity * 2, end), self.limit)
            self._buffer.replace(size=self.capacity * MATRIX_BYTES)
        self._buffer.write(np.ascontiguousarray(matrices, dtype=np.float32), self.cursor * MATRIX_BYTES)
        first, self.cursor = self.cursor, end
        return first

    def release(self) -> None:
        """Delete the buffer and its texture. Needs the owning context current."""
        for held in (self._texture, self._buffer):
            try:
                held.delete()
            except Exception as err:  # noqa: BLE001 a release goes on to the object after a failed one
                log.debug('Deleting the instance motion buffer failed: %s', err)
