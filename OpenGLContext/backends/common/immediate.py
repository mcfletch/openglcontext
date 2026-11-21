"""The parts of the immediate calls that need no graphics API, shared by every backend.

:mod:`OpenGLContext.render.immediate` describes the calls.  A backend does the API
calls itself and uses these for the arithmetic around them: the draw-buffer list,
the range check on a mapped read and the pixel conversions.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

__all__ = [
    'attachment_buffers',
    'check_range',
    'pixels_to_float',
    'rgba_to_rgb',
]

def attachment_buffers(attachments: Sequence[int], none: int, color0: int) -> list[int]:
    """The draw-buffer list that draws to exactly these colour attachments.

    Each entry must be ``none`` or the attachment whose number is its own position,
    on every API: drawing to attachment 1 alone is ``[none, color0 + 1]``.  ``none`` and
    ``color0`` are the binding's ``GL_NONE`` and ``GL_COLOR_ATTACHMENT0``.
    """
    if not attachments:
        raise ValueError('draw_to_attachments needs at least one attachment')
    wanted = set(attachments)
    return [int(color0) + index if index in wanted else int(none)
            for index in range(max(wanted) + 1)]


def check_range(size: int, offset: int, nbytes: int) -> None:
    """``ValueError`` where bytes ``offset`` to ``offset + nbytes`` leave a ``size``-byte buffer."""
    if offset < 0 or nbytes < 0 or offset + nbytes > size:
        raise ValueError(
            'bytes %d to %d are outside the %d-byte buffer'
            % (offset, offset + nbytes, size))


def rgba_to_rgb(raw: Any, width: int, height: int) -> np.ndarray:
    """RGBA bytes as a contiguous ``(height, width, 3)`` uint8 array, the alpha dropped."""
    rgba = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 4)
    return np.ascontiguousarray(rgba[..., :3])


def pixels_to_float(raw: Any, width: int, height: int, stored_as_float: bool, floats: bool) -> np.ndarray:
    """A ``(height, width, 4)`` read of RGBA as the caller asked for it.

    ``stored_as_float`` says ``raw`` holds float32 texels; otherwise it holds bytes.
    ``floats`` asks for float32, which is the bytes over 255 where they were read as bytes.
    """
    pixels = np.frombuffer(
        raw, dtype=np.float32 if stored_as_float else np.uint8).reshape(height, width, 4)
    if floats and not stored_as_float:
        return pixels.astype(np.float32) / 255.0
    return pixels.copy()
