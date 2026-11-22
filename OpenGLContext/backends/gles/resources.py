"""Buffers, textures, samplers and vertex arrays on OpenGL ES; see :mod:`OpenGLContext.render.resources`."""
from __future__ import annotations

from collections.abc import Hashable

from OpenGL import GLES3, dispatch

from OpenGLContext.backends.common.resources import ResourceKit
from OpenGLContext.backends.gles import immediate

__all__ = ['KIT', 'forget_context', 'share_context']

#: The resource objects over ``OpenGL.GLES3``.
KIT = ResourceKit(GLES3, immediate.read_texture_rgba, immediate.read_buffer, fixed_function=False,
               explicit_image_size=True)


def share_context(handle: Hashable, with_handle: Hashable) -> None:
    """Tell PyOpenGL that the context ``handle`` shares its objects with the context ``with_handle``."""
    dispatch.share_context(handle, with_handle=with_handle)


def forget_context(handle: Hashable) -> None:
    """Drop what PyOpenGL holds for the context ``handle``, which is being destroyed."""
    dispatch.forget_context(handle)
