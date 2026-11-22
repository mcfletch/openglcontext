"""The immediate calls on OpenGL ES; see :mod:`OpenGLContext.render.immediate`."""
from __future__ import annotations

import ctypes
from typing import Optional, Union

import numpy as np
from OpenGL import GLES3

from OpenGLContext.backends.common import immediate as common
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable, PolygonMode
from OpenGLContext.render.immediate import report_once

#: ``GL_FILL``, which ``OpenGL.GLES3`` has no name for: ES has no polygon mode and this is the value a
#: caller written for desktop OpenGL passes for filled surfaces.
_FILL = 0x1B02

#: ``GL_CLIP_DISTANCE0_EXT``, the first enable of ``EXT_clip_cull_distance``, which ``OpenGL.GLES3`` does not export.
_CLIP_DISTANCE0 = 0x3000

#: ``GL_DEPTH_CLAMP_EXT``, the enable of ``EXT_depth_clamp``, which ``OpenGL.GLES3`` does not export.
_DEPTH_CLAMP = 0x864F

#: ``GL_FRAMEBUFFER_SRGB_EXT``, the enable of ``EXT_sRGB_write_control``, which ``OpenGL.GLES3`` does not export.
_FRAMEBUFFER_SRGB = 0x8DB9

__all__ = [
    'compatibility_context',
    'depth_range',
    'disable_attachment_blend',
    'draw_to_attachments',
    'polygon_mode',
    'read_buffer',
    'read_depth_pixel',
    'read_pixels_rgb',
    'read_texture_rgba',
    'select_no_colour',
    'set_clip_distances',
    'set_depth_clamp',
    'set_patch_vertices',
    'set_program_point_size',
    'set_seamless_cube_maps',
    'set_srgb_framebuffer',
    'set_viewport_array',
]


def compatibility_context() -> bool:
    """Always ``False``: OpenGL ES has no fixed-function pipeline."""
    return False


def depth_range(near: float, far: float) -> None:
    """Set the window-space range depth maps to; ES names the call ``glDepthRangef``."""
    GLES3.glDepthRangef(near, far)


def select_no_colour() -> None:
    """Point the framebuffer's draw and read buffers at nothing, for a depth-only framebuffer."""
    GLES3.glDrawBuffers(1, [GLES3.GL_NONE])
    GLES3.glReadBuffer(GLES3.GL_NONE)


def draw_to_attachments(*attachments: int) -> None:
    """Draw to exactly these colour attachments of the bound framebuffer."""
    buffers = common.attachment_buffers(attachments, GLES3.GL_NONE, GLES3.GL_COLOR_ATTACHMENT0)
    GLES3.glDrawBuffers(len(buffers), buffers)


def read_buffer(target: int, offset: int, nbytes: int) -> bytes:
    """``nbytes`` of the buffer bound to ``target`` from ``offset``, copied out of a mapping of the range."""
    common.check_range(int(GLES3.glGetBufferParameteriv(target, GLES3.GL_BUFFER_SIZE)), offset, nbytes)
    if nbytes == 0:
        return b''
    address = GLES3.glMapBufferRange(target, offset, nbytes, GLES3.GL_MAP_READ_BIT)
    if not address:
        raise RuntimeError(
            'the driver mapped no memory for bytes %d to %d of the buffer'
            % (offset, offset + nbytes))
    try:
        return ctypes.string_at(address, nbytes)
    finally:
        GLES3.glUnmapBuffer(target)


def read_pixels_rgb(x: int, y: int, width: int, height: int) -> np.ndarray:
    """The colour buffer's pixels as a ``(height, width, 3)`` uint8 array, bottom row first."""
    alignment = int(GLES3.glGetIntegerv(GLES3.GL_PACK_ALIGNMENT))
    GLES3.glPixelStorei(GLES3.GL_PACK_ALIGNMENT, 1)
    try:
        raw = GLES3.glReadPixels(x, y, width, height, GLES3.GL_RGBA, GLES3.GL_UNSIGNED_BYTE)
    finally:
        GLES3.glPixelStorei(GLES3.GL_PACK_ALIGNMENT, alignment)
    return common.rgba_to_rgb(raw, width, height)


def read_depth_pixel(x: int, y: int) -> float:
    """1.0, the far plane: ES cannot read a depth buffer, and says so once.

    A framebuffer of the engine's own reads its depth through the backend's depth probe.
    """
    report_once(RenderCapabilities.detect(), 'reading the default framebuffer depth')
    return 1.0


def read_texture_rgba(
    texture: int, width: int, height: int, *, level: int = 0,
    target: Optional[int] = None, layer: Optional[int] = None, floats: bool = True,
) -> np.ndarray:
    """One level of a texture as ``(height, width, 4)``, read through a framebuffer of its own."""
    if target is None:
        target = int(GLES3.GL_TEXTURE_2D)
    saved_read = int(GLES3.glGetIntegerv(GLES3.GL_READ_FRAMEBUFFER_BINDING))
    framebuffer = int(GLES3.glGenFramebuffers(1))
    try:
        GLES3.glBindFramebuffer(GLES3.GL_READ_FRAMEBUFFER, framebuffer)
        if layer is None:
            GLES3.glFramebufferTexture2D(
                GLES3.GL_READ_FRAMEBUFFER, GLES3.GL_COLOR_ATTACHMENT0, target, texture, level)
        else:
            GLES3.glFramebufferTextureLayer(
                GLES3.GL_READ_FRAMEBUFFER, GLES3.GL_COLOR_ATTACHMENT0, texture, level, layer)
        if GLES3.glCheckFramebufferStatus(GLES3.GL_READ_FRAMEBUFFER) != GLES3.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError(
                'the texture cannot be drawn to on this device, so it cannot be read back')
        GLES3.glReadBuffer(GLES3.GL_COLOR_ATTACHMENT0)
        stored_as_float = int(GLES3.glGetFramebufferAttachmentParameteriv(
            GLES3.GL_READ_FRAMEBUFFER, GLES3.GL_COLOR_ATTACHMENT0,
            GLES3.GL_FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE)) == int(GLES3.GL_FLOAT)
        read_floats = floats and stored_as_float
        alignment = int(GLES3.glGetIntegerv(GLES3.GL_PACK_ALIGNMENT))
        GLES3.glPixelStorei(GLES3.GL_PACK_ALIGNMENT, 1)
        try:
            raw = GLES3.glReadPixels(
                0, 0, width, height, GLES3.GL_RGBA,
                GLES3.GL_FLOAT if read_floats else GLES3.GL_UNSIGNED_BYTE)
        finally:
            GLES3.glPixelStorei(GLES3.GL_PACK_ALIGNMENT, alignment)
        return common.pixels_to_float(raw, width, height, read_floats, floats)
    finally:
        GLES3.glBindFramebuffer(GLES3.GL_READ_FRAMEBUFFER, saved_read)
        GLES3.glDeleteFramebuffers(1, np.array([framebuffer], dtype=np.uint32))


def polygon_mode(mode: Union[PolygonMode, int]) -> bool:
    """Draw front and back faces as ``mode``; ES draws filled surfaces only.

    Answers ``True`` for fill, which is all ES draws, and ``False`` for line and point after
    saying once that surfaces stay filled.
    """
    if mode is PolygonMode.FILL or mode == _FILL:
        return True
    report_once(RenderCapabilities.detect(), 'wireframe and point polygon mode')
    return False


def set_clip_distances(count: int, previous: int = 0) -> None:
    """Enable clip distance 0 to ``count - 1`` and disable those up to ``previous - 1`` through ``EXT_clip_cull_distance``; nothing where the device lacks it."""
    if not RenderCapabilities.detect().has('clip_distance'):
        return
    for index in range(max(count, previous)):
        (GLES3.glEnable if index < count else GLES3.glDisable)(_CLIP_DISTANCE0 + index)


def set_depth_clamp(enabled: bool) -> bool:
    """Switch depth clamping on or off through ``EXT_depth_clamp``; ``False`` where the device lacks it."""
    if not RenderCapabilities.detect().has('depth_clamp'):
        return False
    (GLES3.glEnable if enabled else GLES3.glDisable)(_DEPTH_CLAMP)
    return True


def set_patch_vertices(count: int) -> bool:
    """Make patches of ``count`` vertices the input of the tessellation stages; ``False`` below ES 3.2, which has none."""
    if not RenderCapabilities.detect().has('tessellation'):
        return False
    GLES3.glPatchParameteri(GLES3.GL_PATCH_VERTICES, count)
    return True


def set_program_point_size(enabled: bool) -> bool:
    """Always ``True``: ES reads ``gl_PointSize`` in the vertex shader and has no switch for it."""
    return True


def set_seamless_cube_maps(enabled: bool) -> bool:
    """Always ``True``: ES filters across cube map edges and has no switch for it."""
    return True


def disable_attachment_blend(attachment: int) -> bool:
    """Switch blending off for colour attachment ``attachment``; ``False`` below ES 3.2, which has no indexed enables."""
    if RenderCapabilities.detect().version < (3, 2):
        return False
    GLES3.glDisablei(GLES3.GL_BLEND, attachment)
    return True


def set_srgb_framebuffer(enabled: bool) -> bool:
    """Switch the sRGB conversion of framebuffer writes on or off; ``False`` where the context has no switch."""
    if not RenderCapabilities.detect().has('srgb_framebuffer_toggle'):
        return False
    (GLES3.glEnable if enabled else GLES3.glDisable)(_FRAMEBUFFER_SRGB)
    return True


def set_viewport_array(rectangles: np.ndarray) -> None:
    """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: the ES binding has no viewport arrays."""
    raise DeviceUnavailable('OpenGL ES has no viewport arrays')
