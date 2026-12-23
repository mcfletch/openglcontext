"""Buffers, textures, samplers and vertex arrays on OpenGL ES; see :mod:`OpenGLContext.render.resources`."""
from __future__ import annotations

from collections.abc import Callable, Hashable
from typing import Any

from OpenGL import GLES3, dispatch, platform
from OpenGL.arrays import vbo
from OpenGL.error import GLError
from OpenGL.GLES2.EXT.texture_buffer import glTexBufferEXT
from OpenGL.GLES2.OES.texture_buffer import glTexBufferOES

from OpenGLContext.backends.common.resources import ResourceKit
from OpenGLContext.backends.gles import immediate
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['KIT', 'bind_context', 'context_identity', 'forget_context', 'release_current_context', 'share_context', 'tex_buffer']


def tex_buffer(capabilities: RenderCapabilities) -> Callable[[int, int, int], Any]:
    """The call that makes a buffer texture's view of a buffer on a context of ``capabilities``.

    ``glTexBuffer`` from ES 3.2, and below it the extension's ``glTexBufferEXT`` or
    ``glTexBufferOES``.  ``DeviceUnavailable`` where the context has no buffer textures.
    """
    if capabilities.version >= (3, 2):
        return GLES3.glTexBuffer
    if capabilities.has_extension('GL_EXT_texture_buffer'):
        return glTexBufferEXT
    if capabilities.has_extension('GL_OES_texture_buffer'):
        return glTexBufferOES
    raise DeviceUnavailable('OpenGL ES %d.%d without GL_EXT_texture_buffer has no buffer textures' % capabilities.version)


def _attach_texel_buffer(target: int, internalformat: int, buffer: int) -> None:
    tex_buffer(RenderCapabilities.detect())(target, internalformat, buffer)


#: The resource objects over ``OpenGL.GLES3``.
KIT = ResourceKit(GLES3, immediate.read_texture_rgba, immediate.read_buffer, fixed_function=False,
               explicit_image_size=True, vbo_module=vbo, api_error=GLError,
                  copies_add_alpha=False, tex_buffer=_attach_texel_buffer)


def share_context(handle: Hashable, with_handle: Hashable) -> None:
    """Tell PyOpenGL that the context ``handle`` shares its objects with the context ``with_handle``."""
    dispatch.share_context(handle, with_handle=with_handle)


def forget_context(handle: Hashable) -> None:
    """Drop what PyOpenGL holds for the context ``handle``, which is being destroyed."""
    dispatch.forget_context(handle)


def bind_context(handle: Hashable) -> None:
    """Dispatch the calling thread through PyOpenGL's table of entry points for the context ``handle``, an ES one."""
    dispatch.make_current(handle, api='GLES3')


def release_current_context() -> bool:
    """Make no context current on the calling thread, through the platform PyOpenGL loaded; ``True`` where one was released."""
    return bool(platform.PLATFORM.releaseCurrentContext())


def context_identity() -> Hashable:
    """What names the group of contexts sharing the current context's objects: equal for two that share, and for one that does not, its own."""
    return dispatch.context_identity()  # type: ignore[no-any-return]  # PyOpenGL's dispatch is untyped
