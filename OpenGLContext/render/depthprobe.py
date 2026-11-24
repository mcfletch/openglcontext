"""Reading depth where the API has no read-back of it.

``glReadPixels`` of ``GL_DEPTH_COMPONENT`` is desktop GL's.  OpenGL ES 3 cannot read a
depth buffer, so a depth *texture* is read by drawing: one point for each sample, each
fetching its texel in the vertex shader and writing the 24-bit value as the three low
bytes of an RGBA8 pixel in a row of ``n`` pixels, which is read as colour.  The same
probe runs on desktop GL, which is how it is tested on both.

This module is the encoding of a depth in those bytes and the interface of the probe.
:meth:`OpenGLContext.render.backend.Backend.depth_probe` makes the backend's probe.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional, Protocol

import numpy as np

__all__ = ['DepthProbe', 'decode_depth', 'encode_depth']

#: The largest 24-bit depth value.
_MAX = 16777215.0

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


class DepthProbe(Protocol):
    """Samples depth texels into colour pixels that can be read back.

    A probe holds one program, one vertex array and one target for a context, made
    at its first use and given back by :meth:`release`.
    """

    def read(self, depth_texture: int, samples: Sequence[tuple[int, int]]) -> list[float]:
        """The depths at ``samples``, ``(x, y)`` texels of ``depth_texture``, each in 0 to 1."""

    def draw(self, depth_texture: int, samples: Sequence[tuple[int, int]]) -> int:
        """Draw one pixel for each sample; the number of pixels drawn.

        The row is left as the read framebuffer, for the caller to read into memory or a
        pixel buffer; every other binding and state is put back.  The caller restores the
        read framebuffer binding it had.
        """

    def release(self) -> None:
        """Delete the probe's objects; the next use makes them again."""
