"""Calls made on the current context at once, one for each job the graphics APIs do by different calls.

A render pass writes the job (``depth_range``, ``read_buffer``) and the backend whose
context is current does it by the call its API has.  Callers never branch on the API.
The functions here are commands applied immediately to the current context, as opposed
to the commands a :class:`~OpenGLContext.render.device.Frame` records.

Where an API has no equivalent at all, the function answers ``False`` and calls
nothing, and says once per device that the feature is absent; the caller carries on
without it.  :func:`polygon_mode` is the case: OpenGL ES draws filled triangles only.
"""
from __future__ import annotations

import logging
from typing import Optional, Union

import numpy as np

from OpenGLContext.render import backend as _backend
from OpenGLContext.render.device import PolygonMode
from OpenGLContext.render.capabilities import RenderCapabilities

log = logging.getLogger(__name__)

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
    'report_once',
    'reset_warnings',
    'select_no_colour',
    'set_clip_distances',
    'set_depth_clamp',
    'set_patch_vertices',
    'set_program_point_size',
    'set_seamless_cube_maps',
    'set_srgb_framebuffer',
    'set_viewport_array',
]


#: What has been reported already, as ``(api, version, renderer, what)``.
_REPORTED: set[tuple] = set()


def reset_warnings() -> None:
    """Report what is absent again the next time it is asked for."""
    _REPORTED.clear()


def report_once(device: RenderCapabilities, what: str) -> None:
    """Log once for each API, version and renderer that ``what`` is not available and the draw goes without it.  For backends."""
    key = (device.api, device.version, device.renderer, what)
    if key in _REPORTED:
        return
    _REPORTED.add(key)
    log.warning(
        '%s is not available on %s %d.%d; drawing without it',
        what, 'OpenGL ES' if device.api == 'gles' else 'OpenGL', device.version[0], device.version[1])


def compatibility_context() -> bool:
    """Whether the current context has the fixed-function pipeline: a desktop compatibility profile."""
    return _backend.current_gl().compatibility_context()


def depth_range(near: float, far: float) -> None:
    """Set the window-space range the depth values map to."""
    _backend.current_gl().depth_range(near, far)


def select_no_colour() -> None:
    """Point the framebuffer's draw and read buffers at nothing, for a depth-only framebuffer, which is incomplete otherwise."""
    _backend.current_gl().select_no_colour()


def draw_to_attachments(*attachments: int) -> None:
    """Draw to exactly these colour attachments, by number, of the bound framebuffer; at least one."""
    _backend.current_gl().draw_to_attachments(*attachments)


def read_buffer(target: int, offset: int, nbytes: int) -> bytes:
    """``nbytes`` of the buffer bound to ``target`` from ``offset``, copied out.

    The range is mapped for reading and copied, which waits for the GPU to finish writing
    it; the caller issues the memory barrier a compute shader's writes need first.
    ``ValueError`` where the range runs past the buffer.
    """
    return _backend.current_gl().read_buffer(target, offset, nbytes)


def read_pixels_rgb(x: int, y: int, width: int, height: int) -> np.ndarray:
    """The colour buffer's pixels as a ``(height, width, 3)`` uint8 array, the first row at ``y``."""
    return _backend.current_gl().read_pixels_rgb(x, y, width, height)


def read_depth_pixel(x: int, y: int) -> float:
    """The depth of one pixel of the bound framebuffer, in 0 to 1; 1.0 where the API cannot read depth."""
    return _backend.current_gl().read_depth_pixel(x, y)


def read_texture_rgba(
    texture: int, width: int, height: int, *, level: int = 0,
    target: Optional[int] = None, layer: Optional[int] = None, floats: bool = True,
) -> np.ndarray:
    """One level of a texture, 2D, one cube face or one array layer, as ``(height, width, 4)``.

    ``target`` is the binding's 2D texture target where it is None, a cube face
    (``GL_TEXTURE_CUBE_MAP_POSITIVE_X + n``), or an array texture's with ``layer``
    naming the layer, where a cube map array counts six faces to a layer.  ``floats``
    answers float32 (the texel as the shader sees it) and otherwise uint8.
    ``RuntimeError`` where the texture's format cannot be drawn to, which is also what
    cannot be read this way.  The read framebuffer binding is put back.
    """
    return _backend.current_gl().read_texture_rgba(
        texture, width, height, level=level, target=target, layer=layer, floats=floats)


def polygon_mode(mode: Union[PolygonMode, int]) -> bool:
    """Draw front and back faces as ``mode``; answers whether it was done.

    ``mode`` is a :class:`~OpenGLContext.render.device.PolygonMode`, or the binding's own
    ``GL_FILL``, ``GL_LINE`` or ``GL_POINT`` for a caller written for desktop OpenGL.
    """
    return _backend.current_gl().polygon_mode(mode)


def disable_attachment_blend(attachment: int) -> bool:
    """Stop blending into colour attachment ``attachment`` and leave the others as they are.

    Switching blending on again, by pipeline state or by the API's own call, switches it on for
    every attachment.  Answers ``False`` where the device has no per-attachment blend enable, and
    blending then stays as it was.
    """
    return _backend.current_gl().disable_attachment_blend(attachment)


def set_srgb_framebuffer(enabled: bool) -> bool:
    """Switch the conversion of written colour to sRGB for sRGB framebuffers on or off; answers whether the device has the switch.

    A context that hands the engine an sRGB-capable default framebuffer with the conversion on
    would encode colour a second time, so a frame turns it off.
    """
    return _backend.current_gl().set_srgb_framebuffer(enabled)


def set_viewport_array(rectangles: np.ndarray) -> None:
    """Make viewport ``i`` and scissor rectangle ``i`` the row ``i`` of ``rectangles``, ``(x, y, width, height)`` each.

    ``rectangles`` is an ``(n, 4)`` array; the rows are the views a geometry stage routes
    primitives to.  :class:`~OpenGLContext.render.device.DeviceUnavailable` where the device has
    no viewport arrays (its ``max_viewports`` limit is absent).
    """
    _backend.current_gl().set_viewport_array(rectangles)


def set_clip_distances(count: int, previous: int = 0) -> None:
    """Enable clip distances 0 to ``count - 1`` and disable those from ``count`` to ``previous - 1``.

    The vertex stage's ``gl_ClipDistance[i]`` clips a primitive only while distance ``i`` is
    enabled.  ``previous`` is how many the caller had enabled.  A device without clip distances
    does nothing.
    """
    _backend.current_gl().set_clip_distances(count, previous)


def set_depth_clamp(enabled: bool) -> bool:
    """Switch depth clamping on or off, answering whether the device has it.

    Without it a caller that needs geometry past the near plane (a shadow caster behind
    the camera) clamps the depth in its vertex shader instead.
    """
    return _backend.current_gl().set_depth_clamp(enabled)


def set_patch_vertices(count: int) -> bool:
    """Make patches of ``count`` vertices the input of the tessellation stages; ``False`` where the device has none."""
    return _backend.current_gl().set_patch_vertices(count)


def set_program_point_size(enabled: bool) -> bool:
    """Let the vertex shader's ``gl_PointSize`` set the size of a point, or stop it; always ``True``."""
    return _backend.current_gl().set_program_point_size(enabled)


def set_seamless_cube_maps(enabled: bool) -> bool:
    """Filter across the edges of a cube map's faces, or stop; answers whether cube maps are seamless now."""
    return _backend.current_gl().set_seamless_cube_maps(enabled)
