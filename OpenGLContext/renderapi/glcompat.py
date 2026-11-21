"""One call for each thing desktop GL and OpenGL ES spell differently.

Each function here does the same job on both APIs, by the call that API has, and
asks the current context's :class:`~OpenGLContext.renderapi.capabilities.RenderCapabilities`
which that is.  A caller writes the job (``depth_range``, ``read_buffer``) and
never branches on the API.

Where ES has no equivalent at all, the function answers ``False`` and calls
nothing, and says once per device that the feature is absent; the caller carries
on without it.  :func:`polygon_mode` is the case: ES draws filled triangles
only.
"""
from __future__ import annotations

import ctypes
import logging

from typing import Optional

import numpy as np
from OpenGL import GL

from OpenGLContext.renderapi.capabilities import RenderCapabilities

log = logging.getLogger(__name__)

__all__ = [
    'depth_range',
    'draw_to_attachments',
    'polygon_mode',
    'read_buffer',
    'read_depth_pixel',
    'read_pixels_rgb',
    'read_texture_rgba',
    'reset_warnings',
    'select_no_colour',
    'set_depth_clamp',
    'set_program_point_size',
    'set_seamless_cube_maps',
]

#: What has been reported already, as ``(api, version, what)``.
_REPORTED: set[tuple] = set()


def reset_warnings() -> None:
    """Report what is absent again the next time it is asked for."""
    _REPORTED.clear()


def _report_once(device: RenderCapabilities, what: str) -> None:
    key = (device.api, device.version, what)
    if key in _REPORTED:
        return
    _REPORTED.add(key)
    log.warning(
        '%s is not available on OpenGL ES %d.%d; drawing without it',
        what, device.version[0], device.version[1])


def depth_range(near: float, far: float) -> None:
    """Set the window-space range the depth values map to.

    ES names it ``glDepthRangef``; desktop GL has the double-precision
    ``glDepthRange`` everywhere and ``glDepthRangef`` only from 4.1.
    """
    if RenderCapabilities.detect().api == 'gles':
        GL.glDepthRangef(near, far)
    else:
        GL.glDepthRange(near, far)


def select_no_colour() -> None:
    """Point the framebuffer's draw and read buffers at nothing.

    For a depth-only framebuffer, which is incomplete otherwise.  A one-entry
    ``glDrawBuffers`` is the form both APIs have; ES has no ``glDrawBuffer``.
    """
    GL.glDrawBuffers(1, [GL.GL_NONE])
    GL.glReadBuffer(GL.GL_NONE)


def draw_to_attachments(*attachments: int) -> None:
    """Draw to exactly these colour attachments of the bound framebuffer.

    Each ``glDrawBuffers`` entry must be ``GL_NONE`` or the attachment whose
    number is its own position, on both APIs: drawing to attachment 1 alone is
    ``[GL_NONE, GL_COLOR_ATTACHMENT1]``, and the list ``[GL_COLOR_ATTACHMENT1]``
    is an error on ES.
    """
    if not attachments:
        raise ValueError('draw_to_attachments needs at least one attachment')
    wanted = set(attachments)
    buffers = [int(GL.GL_COLOR_ATTACHMENT0) + index if index in wanted else int(GL.GL_NONE)
               for index in range(max(wanted) + 1)]
    GL.glDrawBuffers(len(buffers), buffers)


def read_buffer(target: int, offset: int, nbytes: int) -> bytes:
    """``nbytes`` of the buffer bound to ``target`` from ``offset``, copied out.

    The range is mapped for reading and copied, which both APIs support and
    which waits for the GPU to finish writing it; the caller issues the memory
    barrier a compute shader's writes need first.  ``ValueError`` where the
    range runs past the buffer, since mapping it would be a GL error.
    """
    size = int(GL.glGetBufferParameteriv(target, GL.GL_BUFFER_SIZE))
    if offset < 0 or nbytes < 0 or offset + nbytes > size:
        raise ValueError(
            'bytes %d to %d are outside the %d-byte buffer'
            % (offset, offset + nbytes, size))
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


def read_pixels_rgb(x: int, y: int, width: int, height: int) -> 'np.ndarray':
    """The colour buffer's pixels as a ``(height, width, 3)`` uint8 array, bottom row first.

    ES guarantees ``GL_RGBA`` with ``GL_UNSIGNED_BYTE`` for a read and leaves
    other formats to the implementation, so both APIs are read as RGBA and the
    alpha dropped.  The row order is GL's: the first row is at ``y``.
    """
    alignment = int(GL.glGetIntegerv(GL.GL_PACK_ALIGNMENT))
    GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
    try:
        raw = GL.glReadPixels(x, y, width, height, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
    finally:
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, alignment)
    rgba = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 4)
    return np.ascontiguousarray(rgba[..., :3])


def read_depth_pixel(x: int, y: int) -> float:
    """The depth of one pixel of the bound framebuffer, in 0 to 1; 1.0 on ES.

    ES cannot read a depth buffer, and the default framebuffer's depth cannot
    be sampled either, so there the answer is 1.0 (the far plane) after saying
    once that depth is not available.  A framebuffer of the engine's own reads
    its depth through :class:`~OpenGLContext.renderapi.depthprobe.DepthProbe`.
    """
    device = RenderCapabilities.detect()
    if not device.has('read_depth'):
        _report_once(device, 'reading the default framebuffer depth')
        return 1.0
    return float(GL.glReadPixels(x, y, 1, 1, GL.GL_DEPTH_COMPONENT, GL.GL_FLOAT)[0][0])


def read_texture_rgba(
    texture: int, width: int, height: int, *, level: int = 0,
    target: int = GL.GL_TEXTURE_2D, layer: Optional[int] = None, floats: bool = True,
) -> 'np.ndarray':
    """One level of a texture, 2D, one cube face or one array layer, as ``(height, width, 4)``.

    ES has no ``glGetTexImage``, so the level is attached to a framebuffer of
    its own and read as pixels, on both APIs.  ``target`` is
    ``GL_TEXTURE_2D``, a cube face (``GL_TEXTURE_CUBE_MAP_POSITIVE_X + n``), or
    an array texture's with ``layer`` naming the layer, where a cube map array
    counts six faces to a layer.  ``floats`` answers float32 (the texel as the
    shader sees it) and otherwise uint8.  ``RuntimeError`` where the texture's
    format cannot be drawn to, which is also what cannot be read this way.
    The read framebuffer binding is put back.
    """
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
        # ES reads floats only from a floating-point attachment; a normalised
        # one is read as bytes, and a float answer is those bytes over 255.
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
        pixels = np.frombuffer(
            raw, dtype=np.float32 if read_floats else np.uint8).reshape(height, width, 4)
        if floats and not read_floats:
            return pixels.astype(np.float32) / 255.0
        return pixels.copy()
    finally:
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, saved_read)
        GL.glDeleteFramebuffers(1, np.array([framebuffer], dtype=np.uint32))


def polygon_mode(mode: int) -> bool:
    """Draw front and back faces as ``mode`` (``GL_FILL``, ``GL_LINE`` or ``GL_POINT``).

    Answers whether it was done.  ES has no polygon mode, so there it answers
    ``True`` for ``GL_FILL``, which is all ES draws, and ``False`` for the rest
    after saying once that surfaces stay filled.
    """
    device = RenderCapabilities.detect()
    if device.has('polygon_mode'):
        GL.glPolygonMode(GL.GL_FRONT_AND_BACK, mode)
        return True
    if int(mode) == int(GL.GL_FILL):
        return True
    _report_once(device, 'wireframe and point polygon mode')
    return False


def set_depth_clamp(enabled: bool) -> bool:
    """Switch depth clamping on or off, answering whether the device has it.

    Without it a caller that needs geometry past the near plane (a shadow
    caster behind the camera) clamps the depth in its vertex shader instead.
    """
    if not RenderCapabilities.detect().has('depth_clamp'):
        return False
    (GL.glEnable if enabled else GL.glDisable)(GL.GL_DEPTH_CLAMP)
    return True


def set_program_point_size(enabled: bool) -> bool:
    """Let the vertex shader's ``gl_PointSize`` set the size of a point, or stop it.

    Desktop core contexts need ``GL_PROGRAM_POINT_SIZE`` enabled.  ES always
    reads ``gl_PointSize`` and refuses the enable, so there is nothing to
    switch.  Always answers ``True``: while enabled, the shader decides the size.
    """
    if RenderCapabilities.detect().has('program_point_size'):
        (GL.glEnable if enabled else GL.glDisable)(GL.GL_PROGRAM_POINT_SIZE)
    return True


def set_seamless_cube_maps(enabled: bool) -> bool:
    """Filter across the edges of a cube map's faces, or stop.

    Desktop GL makes it a switch; ES 3 filters across edges always and has no
    switch.  Answers ``True`` where cube maps are seamless once the call
    returns, which is every device when ``enabled`` is true.
    """
    if RenderCapabilities.detect().has('seamless_cube_toggle'):
        (GL.glEnable if enabled else GL.glDisable)(GL.GL_TEXTURE_CUBE_MAP_SEAMLESS)
        return enabled
    return True
