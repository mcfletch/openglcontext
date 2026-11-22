"""The immediate calls on desktop OpenGL; see :mod:`OpenGLContext.render.immediate`."""
from __future__ import annotations

import ctypes
from typing import Optional, Union

import numpy as np
from OpenGL import GL

from OpenGLContext.backends.common import immediate as common
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable, PolygonMode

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

_POLYGON_MODES = {
    PolygonMode.FILL: GL.GL_FILL, PolygonMode.LINE: GL.GL_LINE, PolygonMode.POINT: GL.GL_POINT,
}


def compatibility_context() -> bool:
    """Whether the context answers a fixed-function query: a core profile refuses ``GL_LIGHTING``."""
    try:
        GL.glIsEnabled(GL.GL_LIGHTING)
    except Exception:  # noqa: BLE001 any refusal of the query, whatever the binding raises, says there is no fixed-function pipeline
        return False
    return GL.glGetError() == GL.GL_NO_ERROR


def depth_range(near: float, far: float) -> None:
    """Set the window-space range depth maps to, in double precision: ``glDepthRangef`` is 4.1 and later."""
    GL.glDepthRange(near, far)


def select_no_colour() -> None:
    """Point the framebuffer's draw and read buffers at nothing, for a depth-only framebuffer."""
    GL.glDrawBuffers(1, [GL.GL_NONE])
    GL.glReadBuffer(GL.GL_NONE)


def draw_to_attachments(*attachments: int) -> None:
    """Draw to exactly these colour attachments of the bound framebuffer."""
    buffers = common.attachment_buffers(attachments, GL.GL_NONE, GL.GL_COLOR_ATTACHMENT0)
    GL.glDrawBuffers(len(buffers), buffers)


def read_buffer(target: int, offset: int, nbytes: int) -> bytes:
    """``nbytes`` of the buffer bound to ``target`` from ``offset``, copied out of a mapping of the range."""
    common.check_range(int(GL.glGetBufferParameteriv(target, GL.GL_BUFFER_SIZE)), offset, nbytes)
    if nbytes == 0:
        return b''
    address = GL.glMapBufferRange(target, offset, nbytes, GL.GL_MAP_READ_BIT)
    if not address:
        raise RuntimeError(
            'the driver mapped no memory for bytes %d to %d of the buffer'
            % (offset, offset + nbytes))
    try:
        return ctypes.string_at(address, nbytes)
    finally:
        GL.glUnmapBuffer(target)


def read_pixels_rgb(x: int, y: int, width: int, height: int) -> np.ndarray:
    """The colour buffer's pixels as a ``(height, width, 3)`` uint8 array, bottom row first."""
    alignment = int(GL.glGetIntegerv(GL.GL_PACK_ALIGNMENT))
    GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
    try:
        raw = GL.glReadPixels(x, y, width, height, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
    finally:
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, alignment)
    return common.rgba_to_rgb(raw, width, height)


def read_depth_pixel(x: int, y: int) -> float:
    """The depth of one pixel of the bound framebuffer, in 0 to 1."""
    return float(GL.glReadPixels(x, y, 1, 1, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT)[0][0])


def read_texture_rgba(
    texture: int, width: int, height: int, *, level: int = 0,
    target: Optional[int] = None, layer: Optional[int] = None, floats: bool = True,
) -> np.ndarray:
    """One level of a texture as ``(height, width, 4)``, read through a framebuffer of its own."""
    if target is None:
        target = int(GL.GL_TEXTURE_2D)
    saved_read = int(GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING))
    framebuffer = int(GL.glGenFramebuffers(1))
    try:
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, framebuffer)
        if layer is None:
            GL.glFramebufferTexture2D(
                GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, target, texture, level)
        else:
            GL.glFramebufferTextureLayer(
                GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, texture, level, layer)
        if GL.glCheckFramebufferStatus(GL.GL_READ_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError(
                'the texture cannot be drawn to on this device, so it cannot be read back')
        GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
        stored_as_float = int(GL.glGetFramebufferAttachmentParameteriv(
            GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
            GL.GL_FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE)) == int(GL.GL_FLOAT)
        read_floats = floats and stored_as_float
        alignment = int(GL.glGetIntegerv(GL.GL_PACK_ALIGNMENT))
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        try:
            raw = GL.glReadPixels(
                0, 0, width, height, GL.GL_RGBA,
                GL.GL_FLOAT if read_floats else GL.GL_UNSIGNED_BYTE)
        finally:
            GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, alignment)
        return common.pixels_to_float(raw, width, height, read_floats, floats)
    finally:
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, saved_read)
        GL.glDeleteFramebuffers(1, np.array([framebuffer], dtype=np.uint32))


def polygon_mode(mode: Union[PolygonMode, int]) -> bool:
    """Draw front and back faces as ``mode``, a :class:`PolygonMode` or ``GL_FILL``, ``GL_LINE`` or ``GL_POINT``; always done."""
    GL.glPolygonMode(GL.GL_FRONT_AND_BACK, _POLYGON_MODES.get(mode, mode))  # type: ignore[arg-type]  # an int falls through to the binding
    return True


def disable_attachment_blend(attachment: int) -> bool:
    """Switch blending off for colour attachment ``attachment`` (``glDisablei``, GL 3.0 and later)."""
    GL.glDisablei(GL.GL_BLEND, attachment)
    return True


def set_srgb_framebuffer(enabled: bool) -> bool:
    """Switch the sRGB conversion of framebuffer writes on or off; ``False`` where the context has no switch."""
    if not RenderCapabilities.detect().has('srgb_framebuffer_toggle'):
        return False
    (GL.glEnable if enabled else GL.glDisable)(GL.GL_FRAMEBUFFER_SRGB)
    return True


def set_viewport_array(rectangles: np.ndarray) -> None:
    """Set viewports and scissor rectangles 0 to ``n - 1`` to the rows of ``rectangles`` (``glViewportArrayv``, GL 4.1)."""
    if RenderCapabilities.detect().limit('max_viewports') is None:
        raise DeviceUnavailable('this context has no viewport arrays')
    rows = np.ascontiguousarray(rectangles, dtype=np.float32)
    GL.glViewportArrayv(0, len(rows), rows)
    GL.glScissorArrayv(0, len(rows), rows.astype(np.int32))


def set_clip_distances(count: int, previous: int = 0) -> None:
    """Enable ``GL_CLIP_DISTANCE0`` to ``count - 1`` and disable those up to ``previous - 1``."""
    for index in range(max(count, previous)):
        (GL.glEnable if index < count else GL.glDisable)(GL.GL_CLIP_DISTANCE0 + index)


def set_depth_clamp(enabled: bool) -> bool:
    """Switch depth clamping on or off; ``False`` where the context lacks it (before 3.2 without ``ARB_depth_clamp``)."""
    if not RenderCapabilities.detect().has('depth_clamp'):
        return False
    (GL.glEnable if enabled else GL.glDisable)(GL.GL_DEPTH_CLAMP)
    return True


def set_patch_vertices(count: int) -> bool:
    """Make patches of ``count`` vertices the input of the tessellation stages; always ``True``."""
    GL.glPatchParameteri(GL.GL_PATCH_VERTICES, count)
    return True


def set_program_point_size(enabled: bool) -> bool:
    """Let the vertex shader's ``gl_PointSize`` set the size of a point, or stop it; always ``True``."""
    if RenderCapabilities.detect().has('program_point_size'):
        (GL.glEnable if enabled else GL.glDisable)(GL.GL_PROGRAM_POINT_SIZE)
    return True


def set_seamless_cube_maps(enabled: bool) -> bool:
    """Filter across the edges of a cube map's faces, or stop; answers whether they are seamless now."""
    if RenderCapabilities.detect().has('seamless_cube_toggle'):
        (GL.glEnable if enabled else GL.glDisable)(GL.GL_TEXTURE_CUBE_MAP_SEAMLESS)
        return enabled
    return True
