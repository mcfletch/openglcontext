"""The parts of the immediate calls that need no graphics API, shared by every backend.

:mod:`OpenGLContext.render.immediate` describes the calls.  A backend does the API
calls itself and uses these for the arithmetic around them: the draw-buffer list,
the range check on a mapped read and the pixel conversions.  The reads that differ between
backends only in the binding module they call, which is the first argument, are here too.
"""
from __future__ import annotations

import ctypes
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

__all__ = [
    'attachment_buffers',
    'draw_buffers',
    'check_range',
    'pixels_to_float',
    'read_buffer',
    'read_pixels_rgb',
    'read_texture_rgba',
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


def draw_buffers(names: Sequence[int]) -> np.ndarray:
    """``names`` as the ``GLenum`` array ``glDrawBuffers`` takes.

    An array is what PyOpenGL uses as it is; a list is copied into one, which
    ``OpenGL.ERROR_ON_COPY`` makes an error.
    """
    return np.asarray(names, dtype=np.uint32)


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


def read_buffer(api: Any, target: int, offset: int, nbytes: int) -> bytes:
    """``nbytes`` of the buffer bound to ``target`` from ``offset``, copied out of a mapping of the range."""
    check_range(int(api.glGetBufferParameteriv(target, api.GL_BUFFER_SIZE)), offset, nbytes)
    if nbytes == 0:
        return b''
    address = api.glMapBufferRange(target, offset, nbytes, api.GL_MAP_READ_BIT)
    if not address:
        raise RuntimeError(
            'the driver mapped no memory for bytes %d to %d of the buffer'
            % (offset, offset + nbytes))
    try:
        return ctypes.string_at(address, nbytes)
    finally:
        api.glUnmapBuffer(target)


def read_pixels_rgb(api: Any, x: int, y: int, width: int, height: int) -> np.ndarray:
    """The colour buffer's pixels as a ``(height, width, 3)`` uint8 array, bottom row first."""
    alignment = int(api.glGetIntegerv(api.GL_PACK_ALIGNMENT))
    api.glPixelStorei(api.GL_PACK_ALIGNMENT, 1)
    try:
        raw = api.glReadPixels(x, y, width, height, api.GL_RGBA, api.GL_UNSIGNED_BYTE)
    finally:
        api.glPixelStorei(api.GL_PACK_ALIGNMENT, alignment)
    return rgba_to_rgb(raw, width, height)


def read_texture_rgba(
    api: Any, texture: int, width: int, height: int, *, level: int = 0,
    target: Optional[int] = None, layer: Optional[int] = None, floats: bool = True,
) -> np.ndarray:
    """One level of a texture as ``(height, width, 4)``, read through a framebuffer of its own."""
    if target is None:
        target = int(api.GL_TEXTURE_2D)
    saved_read = int(api.glGetIntegerv(api.GL_READ_FRAMEBUFFER_BINDING))
    framebuffer = int(api.glGenFramebuffers(1))
    try:
        api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, framebuffer)
        if layer is None:
            api.glFramebufferTexture2D(
                api.GL_READ_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0, target, texture, level)
        else:
            api.glFramebufferTextureLayer(
                api.GL_READ_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0, texture, level, layer)
        if api.glCheckFramebufferStatus(api.GL_READ_FRAMEBUFFER) != api.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError(
                'the texture cannot be drawn to on this device, so it cannot be read back')
        api.glReadBuffer(api.GL_COLOR_ATTACHMENT0)
        stored_as_float = int(api.glGetFramebufferAttachmentParameteriv(
            api.GL_READ_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0,
            api.GL_FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE)) == int(api.GL_FLOAT)
        read_floats = floats and stored_as_float
        alignment = int(api.glGetIntegerv(api.GL_PACK_ALIGNMENT))
        api.glPixelStorei(api.GL_PACK_ALIGNMENT, 1)
        try:
            raw = api.glReadPixels(
                0, 0, width, height, api.GL_RGBA,
                api.GL_FLOAT if read_floats else api.GL_UNSIGNED_BYTE)
        finally:
            api.glPixelStorei(api.GL_PACK_ALIGNMENT, alignment)
        return pixels_to_float(raw, width, height, read_floats, floats)
    finally:
        api.glBindFramebuffer(api.GL_READ_FRAMEBUFFER, saved_read)
        api.glDeleteFramebuffers(1, np.array([framebuffer], dtype=np.uint32))
