"""Buffers, textures, samplers and vertex arrays: what the engine asks of the current backend.

:class:`~OpenGLContext.render.device.Buffer`, :class:`~OpenGLContext.render.device.Texture`
and :class:`~OpenGLContext.render.device.Sampler` are the objects every API shares: made from a
description, written, read back, deleted.  A GL-family backend (desktop OpenGL and OpenGL ES)
is driven by calls on the current context, so its objects also carry the verbs a draw loop
needs: ``bind``, ``unbind`` and the setters that change a texture's sampling.  The protocols
below add those verbs.  A WebGPU backend binds through bind groups and has no use for them.

The module-level functions make an object on the current backend
(:func:`OpenGLContext.render.backend.current_gl`).  Code that holds a context asks
``context.backend`` and calls the same methods on it.  Formats, filters, wrap modes and usages
are the enums of :mod:`OpenGLContext.render.device`; each backend maps them to its own values.

This module imports no graphics API.
"""
from __future__ import annotations

from collections.abc import Hashable, Iterable
from typing import Any, Callable, Optional, Protocol

import numpy as np

from OpenGLContext.render.device import (
    BufferHint, BufferUsage, SamplerDescription, Swizzle, TextureDescription, TextureFormat, TextureKind,
    VertexFormat, VertexLayout,
)

__all__ = [
    'BufferObject', 'ResourceBackend', 'SamplerObject', 'TextureObject', 'VertexArrayObject',
    'create_buffer', 'create_sampler', 'create_texture', 'create_vertex_array', 'delete_buffers',
    'delete_textures', 'delete_vertex_arrays', 'finish', 'forget_context', 'new_texture', 'share_context',
    'set_fixed_function_texturing', 'texture_deleter', 'unbind_vertex_array',
]


class BufferObject(Protocol):
    """A buffer of a GL-family backend: :class:`~OpenGLContext.render.device.Buffer` and the verbs a draw uses."""

    id: int
    size: int
    usage: BufferUsage

    def bind(self) -> None:
        """Bind to the target the usage names (index, uniform, storage, pixel pack and unpack, texel, vertex)."""

    def unbind(self) -> None: ...

    def bind_base(self, index: int, offset: int = 0, size: Optional[int] = None) -> None:
        """Bind the buffer, or ``size`` bytes of it from ``offset``, to binding point ``index``."""

    def write(self, data: Any, offset: int = 0) -> None:
        """Copy an array or bytes into the buffer at byte ``offset``; ``ValueError`` where it runs past the end."""

    def replace(self, data: Any = None, size: Optional[int] = None, hint: Optional[BufferHint] = None) -> None:
        """Give the buffer new storage, of ``data``'s size or of ``size`` bytes where ``data`` is None."""

    def read(self, offset: int = 0, size: Optional[int] = None) -> bytes: ...
    def delete(self) -> None: ...


class SamplerObject(Protocol):
    """A sampler of a GL-family backend."""

    id: int
    description: SamplerDescription

    def bind(self, unit: int) -> None: ...
    def delete(self) -> None: ...


class TextureObject(Protocol):
    """A texture of a GL-family backend.

    The verbs that change the texture bind it to the active unit and leave it bound there.
    """

    id: int
    kind: TextureKind
    width: int
    height: int
    depth: int
    layers: int
    mip_levels: int
    format: Optional[TextureFormat]

    def bind(self, unit: Optional[int] = None) -> None: ...
    def unbind(self, unit: Optional[int] = None) -> None: ...
    def allocate(self, description: TextureDescription) -> None: ...

    def specify(self, width: int, height: int, format: TextureFormat, texels: Any = None, *, level: int = 0,
                layer: int = 0, depth: int = 1) -> None:
        """Define mip ``level`` from ``texels``, or with undefined contents where that is None."""

    def specify_compressed(self, width: int, height: int, native_format: int, data: Any, *, level: int = 0) -> None: ...
    def attach_buffer(self, buffer: BufferObject, format: TextureFormat) -> None: ...
    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None: ...

    def write_compressed(self, width: int, height: int, native_format: int, data: Any, *,
                         x: int = 0, y: int = 0, level: int = 0) -> None: ...

    def generate_mipmaps(self) -> None: ...

    def copy_from_framebuffer(self, x: int, y: int, width: int, height: int, *, level: int = 0,
                              layer: int = 0, dest_x: int = 0, dest_y: int = 0) -> None: ...

    def read(self, level: int = 0, layer: Optional[int] = None, floats: bool = True) -> np.ndarray: ...
    def set_sampling(self, description: SamplerDescription) -> None: ...
    def set_swizzle(self, red: Swizzle, green: Swizzle, blue: Swizzle, alpha: Swizzle) -> None: ...
    def set_mip_range(self, base: int, last: int) -> None: ...
    def delete(self) -> None: ...


class VertexArrayObject(Protocol):
    """A vertex array of a GL-family backend."""

    id: int

    def bind(self) -> None: ...
    def unbind(self) -> None: ...

    def attribute(self, location: int, buffer: BufferObject, format: VertexFormat, stride: int = 0,
                  offset: int = 0, divisor: int = 0) -> None:
        """Feed shader input ``location`` from ``buffer`` and enable it."""

    def layout(self, buffer: BufferObject, layout: VertexLayout, base_offset: int = 0) -> None: ...
    def set_divisor(self, location: int, divisor: int) -> None: ...
    def disable(self, location: int) -> None: ...
    def set_index_buffer(self, buffer: BufferObject) -> None: ...
    def delete(self) -> None: ...


class ResourceBackend(Protocol):
    """What a GL-family backend makes resources with."""

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None,
                      hint: BufferHint = BufferHint.STATIC) -> BufferObject: ...

    def new_texture(self, kind: TextureKind = TextureKind.TEXTURE_2D) -> TextureObject: ...
    def create_texture(self, description: TextureDescription) -> TextureObject: ...
    def create_sampler(self, description: SamplerDescription) -> SamplerObject: ...
    def create_vertex_array(self) -> VertexArrayObject: ...
    def delete_buffers(self, names: Iterable[int]) -> None: ...
    def delete_textures(self, names: Iterable[int]) -> None: ...
    def delete_vertex_arrays(self, names: Iterable[int]) -> None: ...
    def texture_deleter(self, name: int) -> Callable[[Any], None]: ...
    def unbind_vertex_array(self) -> None: ...
    def finish(self) -> None: ...
    def set_fixed_function_texturing(self, kind: TextureKind, enabled: bool) -> None: ...
    def share_context(self, handle: Hashable, with_handle: Hashable) -> None: ...
    def forget_context(self, handle: Hashable) -> None: ...


def _current() -> ResourceBackend:
    """The current backend; its module imports this one for the protocol, so it is found at the call."""
    from OpenGLContext.render.backend import current_gl

    return current_gl()


def create_buffer(usage: BufferUsage, size: int = 0, data: Any = None,
                  hint: BufferHint = BufferHint.STATIC) -> BufferObject:
    """A buffer on the current backend, of ``size`` bytes or of ``data``'s size holding ``data``."""
    return _current().create_buffer(usage, size, data, hint)


def new_texture(kind: TextureKind = TextureKind.TEXTURE_2D) -> TextureObject:
    """A texture on the current backend with no storage; give its levels with ``specify``."""
    return _current().new_texture(kind)


def create_texture(description: TextureDescription) -> TextureObject:
    """A texture on the current backend with storage for every level of ``description``."""
    return _current().create_texture(description)


def create_sampler(description: SamplerDescription) -> SamplerObject:
    """A sampler on the current backend."""
    return _current().create_sampler(description)


def create_vertex_array() -> VertexArrayObject:
    """A vertex array on the current backend."""
    return _current().create_vertex_array()


def delete_buffers(names: Iterable[int]) -> None:
    """Delete the buffers the GL names ``names`` identify, for code that holds names and no objects."""
    _current().delete_buffers(names)


def delete_textures(names: Iterable[int]) -> None:
    """Delete the textures the GL names ``names`` identify."""
    _current().delete_textures(names)


def delete_vertex_arrays(names: Iterable[int]) -> None:
    """Delete the vertex arrays the GL names ``names`` identify."""
    _current().delete_vertex_arrays(names)


def texture_deleter(name: int) -> Callable[[Any], None]:
    """A weak-reference callback that deletes texture ``name`` where the binding still has its call."""
    return _current().texture_deleter(name)


def unbind_vertex_array() -> None:
    """Bind no vertex array."""
    _current().unbind_vertex_array()


def finish() -> None:
    """Wait until the driver has finished every command issued on the current context."""
    _current().finish()


def share_context(handle: Hashable, with_handle: Hashable) -> None:
    """Tell the binding that the context ``handle`` shares its objects with the context ``with_handle``."""
    _current().share_context(handle, with_handle)


def forget_context(handle: Hashable) -> None:
    """Drop what the binding holds for the context ``handle``, which is being destroyed."""
    _current().forget_context(handle)


def set_fixed_function_texturing(kind: TextureKind, enabled: bool) -> None:
    """Switch fixed-function texturing of a texture of ``kind`` on or off; ``DeviceUnavailable`` on an API without that pipeline."""
    _current().set_fixed_function_texturing(kind, enabled)
