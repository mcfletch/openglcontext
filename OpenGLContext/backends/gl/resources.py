"""Buffers, textures, samplers and vertex arrays on desktop OpenGL; see :mod:`OpenGLContext.render.resources`."""
from __future__ import annotations

from collections.abc import Hashable

from OpenGL import GL, dispatch
from OpenGL.error import GLError
from OpenGL.arrays import vbo

from OpenGLContext.backends.common.resources import ResourceKit
from OpenGLContext.backends.gl import immediate

__all__ = ['KIT', 'context_identity', 'forget_context', 'share_context']

#: The resource objects over ``OpenGL.GL``.
KIT = ResourceKit(GL, immediate.read_texture_rgba, immediate.read_buffer, vbo_module=vbo, api_error=GLError)


def share_context(handle: Hashable, with_handle: Hashable) -> None:
    """Tell PyOpenGL that the context ``handle`` shares its objects with the context ``with_handle``."""
    dispatch.share_context(handle, with_handle=with_handle)


def forget_context(handle: Hashable) -> None:
    """Drop what PyOpenGL holds for the context ``handle``, which is being destroyed."""
    dispatch.forget_context(handle)


def context_identity() -> Hashable:
    """What names the group of contexts sharing the current context's objects: equal for two that share, and for one that does not, its own."""
    return dispatch.context_identity()  # type: ignore[no-any-return]  # PyOpenGL's dispatch is untyped
