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

from collections.abc import Sequence, Hashable, Iterable
from typing import Any, Callable, Optional, Protocol

import numpy as np

from OpenGLContext.render.device import (
    BufferHint, BufferUsage, SamplerDescription, Swizzle, TextureDescription, TextureFormat, TextureKind,
    VertexFormat, VertexLayout,
)

__all__ = [
    'ArrayBufferObject',
    'BufferObject',
    'ResourceBackend',
    'SamplerObject',
    'TextureObject',
    'VertexArrayObject',
    'active_texture_unit',
    'adopt_texture',
    'array_buffer',
    'array_buffers_available',
    'bind_buffer_base',
    'bind_texture',
    'bound_texture',
    'context_identity',
    'create_buffer',
    'create_sampler',
    'create_texture',
    'create_vertex_array',
    'delete_buffers',
    'delete_textures',
    'delete_vertex_arrays',
    'disable_attribute',
    'finish',
    'flush',
    'bind_context',
    'forget_context',
    'new_texture',
    'point_attribute',
    'select_texture_unit',
    'set_bound_attribute_divisor',
    'set_constant_attribute',
    'set_fixed_function_texturing',
    'release_current_context',
    'share_context',
    'supports_image_copy',
    'texture_deleter',
    'texture_level_size',
    'unbind_buffer',
    'unbind_vertex_array',
]


class BufferObject(Protocol):
    """A buffer of a GL-family backend: :class:`~OpenGLContext.render.device.Buffer` and the verbs a draw uses.

    Every method runs on the thread that has the buffer's context current.  ``id`` is the buffer's name,
    nonzero until :meth:`delete`.  :meth:`write`, :meth:`replace` and :meth:`read` bind the buffer to a
    copy target that no vertex array records, so they never change the vertex array that is bound.
    """

    id: int
    size: int
    usage: BufferUsage

    def bind(self) -> None:
        """Bind to the target the usage names (index, indirect, uniform, storage, pixel pack and unpack, texel, vertex; the first of those the usage has).

        After :meth:`delete` it binds no buffer, because the freed name may be another buffer's.
        """

    def unbind(self) -> None:
        """Bind no buffer to the target :meth:`bind` uses."""

    def bind_base(self, index: int, offset: int = 0, size: Optional[int] = None) -> None:
        """Bind the buffer, or ``size`` bytes of it from ``offset``, to binding point ``index`` of its uniform or storage target.

        ``ValueError`` where the usage has neither; the API's error where ``index`` is past the target's last binding point.
        """

    def write(self, data: Any, offset: int = 0) -> None:
        """Copy an array or bytes into the buffer at byte ``offset``; ``ValueError`` where it runs past the end."""

    def copy_from(self, source: 'BufferObject', size: Optional[int] = None, source_offset: int = 0, offset: int = 0) -> None:
        """Copy ``size`` bytes of ``source`` from ``source_offset`` into this buffer at ``offset``, on the GPU.

        What is left of ``source`` from ``source_offset`` where ``size`` is None; ``ValueError`` where either range leaves its buffer.
        """

    def replace(self, data: Any = None, size: Optional[int] = None, hint: Optional[BufferHint] = None) -> None:
        """Give the buffer new storage, of ``data``'s size or of ``size`` bytes where ``data`` is None.

        The size is 0 where both are None.  The name is kept, the old storage is released and a draw already
        queued keeps reading it.  ``hint`` replaces the buffer's hint for this and later calls.
        """

    def read(self, offset: int = 0, size: Optional[int] = None) -> bytes:
        """``size`` bytes from ``offset``, to the end where ``size`` is None, after the GPU has finished writing them.

        ``ValueError`` where the range leaves the buffer.
        """

    def delete(self) -> None:
        """Delete the buffer; a second call does nothing.  :meth:`write` and :meth:`read` after it raise the API's error."""


class ArrayBufferObject(Protocol):
    """A buffer holding an array, made in each context group the first time it is bound there.

    Made with no GL call, so it can be made on any thread; the GL buffer is made and filled at the
    first ``bind`` in a context, and bound again, with nothing to copy, in any context sharing that
    one's objects.  The GL buffer is deleted when the object is collected.
    """

    #: The bytes the array holds.
    size: int
    #: Whether the GL buffer has the array's bytes.
    copied: bool
    #: The array that was last given.
    data: Any
    #: The GL target ``bind`` binds to, which :meth:`~OpenGLContext.render.resources.ResourceBackend.array_buffer` chose from the usage.
    target: int

    def bind(self) -> None:
        """Bind the buffer, making it and copying the array in the first time in this context group.

        Runs on a thread that has a context current.
        """

    def unbind(self) -> None:
        """Bind no buffer to :attr:`target`."""

    def set_array(self, array: Any) -> None:
        """Give new data, copied at the next bind.  No GL call; any thread."""

    def update(self, array: Any) -> None:
        """Give new data and write it now; the buffer is left bound.

        An array of the size the buffer stores is written into that storage.  Any other size makes new storage at the bind this call makes.
        """


class SamplerObject(Protocol):
    """A sampler of a GL-family backend: filtering and wrapping kept apart from any texture."""

    id: int
    description: SamplerDescription

    def bind(self, unit: int) -> None:
        """Use this sampler for texture unit ``unit``, whatever the texture bound there says about sampling."""

    def delete(self) -> None:
        """Delete the sampler; a second call does nothing."""


class TextureObject(Protocol):
    """A texture of a GL-family backend.

    Every method runs on the thread that has the texture's context current.  The verbs that change
    the texture bind it to the active unit and leave it bound there.  ``id`` is the texture's name,
    nonzero until :meth:`delete`; a texture made by :meth:`ResourceBackend.new_texture` or
    :meth:`ResourceBackend.adopt_texture` has width, height and format 0 and None until it is given them.
    """

    id: int
    kind: TextureKind
    width: int
    height: int
    depth: int
    layers: int
    mip_levels: int
    format: Optional[TextureFormat]
    #: The level-of-detail bias :meth:`set_lod_bias` last applied; 0 for a texture with none.
    lod_bias: float
    #: The description ``set_sampling`` last applied, which a caller compares to skip a call that would change nothing.
    sampling: Optional[SamplerDescription]

    def bind(self, unit: Optional[int] = None) -> None:
        """Make this the texture of its kind on ``unit``, or on the active unit where ``unit`` is None.

        A ``unit`` becomes the active unit and stays so.
        """

    def unbind(self, unit: Optional[int] = None) -> None:
        """Bind no texture of this kind on ``unit``, or on the active unit where ``unit`` is None."""

    def allocate(self, description: TextureDescription) -> None:
        """Give the texture immutable storage for every level of ``description``.

        The storage cannot be resized; levels are filled by :meth:`write`.  The API's error where the format cannot be stored in a texture of this kind.
        """

    def specify(self, width: int, height: int, format: TextureFormat, texels: Any = None, *, level: int = 0,
                layer: int = 0, depth: int = 1) -> None:
        """Define mip ``level`` from ``texels``, or with undefined contents where that is None.

        ``texels`` is a ``(height, width, channels)`` array of uint8, uint16, uint32, float16 or float32, or
        ``(depth, height, width, channels)`` for a 3D or array texture.  A cube map is specified a face at a
        time and ``layer`` is the face, 0 to 5.  ``ValueError`` where the channel count is not the format's or the
        dtype is not a pixel type.  A second call for a level replaces it; a texture with immutable storage from :meth:`allocate`
        raises the API's error.
        """

    def specify_compressed(self, width: int, height: int, native_format: int, data: Any, *, level: int = 0) -> None:
        """Define mip ``level`` from the bytes of a block-compressed image.

        ``native_format`` is the API's own enum for the block format.  The API's error where the context does not
        support that format.
        """

    def attach_buffer(self, buffer: BufferObject, format: TextureFormat) -> None:
        """Make the texture, which is of kind ``TEXEL_BUFFER``, the view of ``buffer`` that a shader reads as a texel buffer."""

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        """Copy a ``(height, width, channels)`` array into mip ``level`` of ``layer``, its first texel at ``(x, y)``.

        For a 3D texture the array is ``(depth, height, width, channels)`` and ``layer`` is the first slice.  For a
        cube map ``layer`` is the face.  ``ValueError`` where the texture has no storage, the channel count is not the
        format's or the dtype is not a pixel type.
        """

    def write_compressed(self, width: int, height: int, native_format: int, data: Any, *,
                         x: int = 0, y: int = 0, level: int = 0) -> None:
        """Replace a region of mip ``level`` with block-compressed bytes of the format the level has."""

    def copy_to(self, destination: TextureObject, width: int, height: int, depth: int = 1, *, level: int = 0) -> None:
        """Copy ``width`` by ``height`` by ``depth`` texels of mip ``level``, from the origin of this texture to the origin of ``destination``'s.

        The two have the same format and are on the GPU throughout.  :class:`~OpenGLContext.render.device.DeviceUnavailable`
        where :meth:`ResourceBackend.supports_image_copy` is False.
        """

    def generate_mipmaps(self) -> None:
        """Fill every level below the base from the base level; the API's error for a format that cannot be filtered."""

    def try_generate_mipmaps(self) -> bool:
        """:meth:`generate_mipmaps` that answers False in place of raising the API's error."""

    def copy_from_framebuffer(self, x: int, y: int, width: int, height: int, *, level: int = 0,
                              layer: int = 0, dest_x: int = 0, dest_y: int = 0) -> None:
        """Copy ``width`` by ``height`` pixels at ``(x, y)`` of the bound read framebuffer into mip ``level``, at ``(dest_x, dest_y)``."""

    def read(self, level: int = 0, layer: Optional[int] = None, floats: bool = True) -> np.ndarray:
        """Mip ``level`` as a ``(height, width, 4)`` array in the row order it was written, after the GPU has finished writing it.

        ``floats`` answers float32, which for an 8-bit format is the byte over 255, and otherwise the texture's own storage
        type.  ``layer`` picks the layer of an array texture or the face of a cube map.  ``RuntimeError`` where the format
        cannot be drawn to, which is also what cannot be read this way.  The read framebuffer binding is put back.
        """

    def set_sampling(self, description: SamplerDescription) -> None:
        """Set the texture's own filtering, wrapping and comparison, and record ``description`` as :attr:`sampling`; a sampler bound to the unit overrides them."""

    def set_lod_bias(self, bias: float) -> None:
        """Add ``bias`` to the level of detail lookups choose, recording it as :attr:`lod_bias`; negative reads finer levels.

        A backend with no texture LOD bias leaves :attr:`lod_bias` at 0.
        """

    def set_swizzle(self, red: Swizzle, green: Swizzle, blue: Swizzle, alpha: Swizzle) -> None:
        """Make a shader read ``red``, ``green``, ``blue`` and ``alpha`` from the channels named."""

    def set_mip_range(self, base: int, last: int) -> None:
        """Limit sampling to mip levels ``base`` to ``last``, inclusive."""

    def delete(self) -> None:
        """Delete the texture; a second call does nothing."""


class VertexArrayObject(Protocol):
    """A vertex array of a GL-family backend: which buffers feed which shader inputs, and the index buffer.

    Vertex arrays belong to the one context that made them; they are not shared between contexts of a group.
    The verbs that change one bind it first and leave it bound.
    """

    id: int

    def bind(self) -> None:
        """Bind this vertex array."""

    def unbind(self) -> None:
        """Bind no vertex array."""

    def attribute(self, location: int, buffer: BufferObject | ArrayBufferObject, format: VertexFormat, stride: int = 0,
                  offset: int = 0, divisor: int = 0) -> None:
        """Feed shader input ``location`` from ``buffer`` and enable it.

        ``stride`` is the bytes between entries (0 for packed), ``offset`` the bytes to the first, and ``divisor`` 1 to advance once
        an instance, 0 once a vertex.  An array buffer is made in this context if it has not been.
        """

    def layout(self, buffer: BufferObject, layout: VertexLayout, base_offset: int = 0) -> None:
        """Feed every attribute of ``layout`` from ``buffer``, starting ``base_offset`` bytes in; an instance layout advances once an instance."""

    def set_divisor(self, location: int, divisor: int) -> None:
        """Advance input ``location`` once every ``divisor`` instances, or once a vertex where that is 0."""

    def disable(self, location: int) -> None:
        """Stop feeding shader input ``location`` from a buffer."""

    def set_index_buffer(self, buffer: BufferObject | ArrayBufferObject) -> None:
        """Take indices from ``buffer`` in draws through this array; an array buffer is made in this context if it has not been."""

    def delete(self) -> None:
        """Delete the vertex array; a second call does nothing."""


class ResourceBackend(Protocol):
    """What a GL-family backend makes resources with, and the calls on the context's resource bindings.

    Threading and context: every method runs on the thread that has the API's context current and acts on that
    context.  ``array_buffer`` and ``array_buffers_available`` need no context.  ``share_context``,
    ``context_identity``, ``forget_context``, ``bind_context`` and ``release_current_context`` concern contexts
    and not resources; the window system and the :class:`~OpenGLContext.context.Context` make them.  An object
    made in one context is used in another only where the two share objects (``share_context``), and vertex arrays
    are never shared.

    Errors: a call the API refuses raises :attr:`~OpenGLContext.render.backend.GLFamilyBackend.api_error`, which
    PyOpenGL raises where its error checking is on.  A call the API cannot make at all raises
    :class:`~OpenGLContext.render.device.DeviceUnavailable`.  A caller's mistake the backend checks itself (an array
    of the wrong shape, a write past the end) raises ``ValueError``.

    The caller guarantees the context is current and that names passed as ``int`` belong to it.  The backend
    guarantees an object it returns is usable at once and that ``delete`` is safe to call twice.  Making or changing a
    texture binds it to the active unit, and writing a buffer binds it to a copy target that no vertex array records.
    """

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None,
                      hint: BufferHint = BufferHint.STATIC) -> BufferObject:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``; ``data`` is an array or bytes.

        ``usage`` picks the target it binds to; ``hint`` says how often its contents change.  Its contents are undefined where
        ``data`` is None.
        """

    def array_buffer(self, data: Any, usage: BufferUsage = BufferUsage.VERTEX,
                     hint: BufferHint = BufferHint.STATIC) -> ArrayBufferObject:
        """An array held for the GPU: no GL call is made until its first ``bind``, so any thread may make it.

        :class:`~OpenGLContext.render.device.DeviceUnavailable` where :meth:`array_buffers_available` is False.
        """

    def array_buffers_available(self) -> bool:
        """Whether the driver has buffer objects, which :meth:`array_buffer` needs; no context is needed."""

    def new_texture(self, kind: TextureKind = TextureKind.TEXTURE_2D) -> TextureObject:
        """A texture of ``kind`` with no storage; its levels are given by :meth:`TextureObject.specify`."""

    def adopt_texture(self, name: int, kind: TextureKind = TextureKind.TEXTURE_2D) -> TextureObject:
        """An object for the existing texture of GL name ``name``, made by another library.

        The object has no size or format until it is given them, and its ``delete`` deletes the texture.
        """

    def create_texture(self, description: TextureDescription) -> TextureObject:
        """A texture with immutable storage for every level of ``description``; contents are undefined until written."""

    def create_sampler(self, description: SamplerDescription) -> SamplerObject:
        """A sampler object that reads textures as ``description`` says."""

    def create_vertex_array(self) -> VertexArrayObject:
        """A vertex array with no attributes and no index buffer."""

    def delete_buffers(self, names: Iterable[int]) -> None:
        """Delete the buffers the names identify, for code that holds names and no objects.

        An empty iterable makes no call, and 0 and a name that is no buffer are ignored.
        """

    def delete_textures(self, names: Iterable[int]) -> None:
        """Delete the textures the names identify; empty, 0 and unknown names are ignored as for :meth:`delete_buffers`."""

    def delete_vertex_arrays(self, names: Iterable[int]) -> None:
        """Delete the vertex arrays the names identify; empty, 0 and unknown names are ignored as for :meth:`delete_buffers`."""

    def texture_deleter(self, name: int) -> Callable[[Any], None]:
        """A function of one argument (the dead reference) that deletes texture ``name``, for a ``weakref`` callback.

        Calling it needs the texture's context current, and it does nothing where the binding no longer has ``glDeleteTextures``.
        """

    def unbind_vertex_array(self) -> None:
        """Bind no vertex array."""

    def finish(self) -> None:
        """Wait until the driver has finished every command issued on the current context."""

    def flush(self) -> None:
        """Send every command issued on the current context to the GPU, without waiting for it to finish them."""

    def supports_image_copy(self) -> bool:
        """Whether the current context copies texels between textures on the GPU, which :meth:`TextureObject.copy_to` needs."""

    def bind_texture(self, kind: TextureKind, name: int, unit: Optional[int] = None) -> None:
        """Bind the texture of GL name ``name`` (0 for none) as ``kind`` to ``unit``, or to the active unit where that is None.

        A ``unit`` becomes the active unit.
        """

    def select_texture_unit(self, unit: int) -> None:
        """Make texture unit ``unit`` the one binds and texture changes apply to; the API's error past its last unit."""

    def texture_level_size(self, kind: TextureKind, name: int, level: int = 0) -> tuple[int, int]:
        """The ``(width, height)`` in texels of mip ``level`` of the texture of GL name ``name``, as the driver holds it.

        The call leaves no texture of ``kind`` bound to the active unit, whatever was bound before.  A name that is no
        texture raises the API's error on desktop OpenGL and answers ``(0, 0)`` on OpenGL ES.
        """

    def active_texture_unit(self) -> int:
        """The number of the texture unit that binds and texture changes apply to; 0 for the first."""

    def bound_texture(self, kind: TextureKind) -> int:
        """The GL name of the texture of ``kind`` bound to the active unit, 0 for none."""

    def bind_buffer_base(self, usage: BufferUsage, index: int, name: int) -> None:
        """Bind the buffer of GL name ``name`` to binding point ``index`` of the target ``usage`` names, which is uniform or storage.

        The API's error for any other usage, or an ``index`` past the target's last binding point.
        """

    def set_bound_attribute_divisor(self, location: int, divisor: int) -> None:
        """Advance input ``location`` of the bound vertex array once every ``divisor`` instances, or once a vertex where that is 0."""

    def set_constant_attribute(self, location: int, values: Sequence[float]) -> None:
        """Give shader input ``location`` the same ``values``, one to four floats, for every vertex of a draw that feeds it from no buffer.

        The count of ``values`` is not checked: any other count raises ``KeyError``.
        """

    def set_fixed_function_texturing(self, kind: TextureKind, enabled: bool) -> None:
        """Switch the fixed-function texture unit's sampling of a texture of ``kind`` on or off.

        Only a compatibility context has the unit.  On OpenGL ES this raises :class:`~OpenGLContext.render.device.DeviceUnavailable`;
        on desktop OpenGL a core context raises the API's error.
        """

    def point_attribute(self, location: int, format: VertexFormat, stride: int = 0, offset: int = 0,
                        divisor: int = 0) -> None:
        """Feed shader input ``location`` of the bound vertex array from the buffer bound to the vertex target, and enable it.

        The caller binds the vertex array and the buffer; :meth:`VertexArrayObject.attribute` binds both.  ``stride`` and
        ``offset`` are in bytes.
        """

    def disable_attribute(self, location: int) -> None:
        """Stop feeding shader input ``location`` of the bound vertex array from a buffer."""

    def unbind_buffer(self, usage: BufferUsage) -> None:
        """Bind no buffer to the target ``usage`` names.  The index target belongs to the bound vertex array, which the caller binds first."""

    def share_context(self, handle: Hashable, with_handle: Hashable) -> None:
        """Say that the context ``handle`` shares its objects with the context ``with_handle``.

        Call it after both exist, from any thread, for contexts made to share.  A name made in one is then the same object
        in the other, and :meth:`context_identity` answers the same value in both.  The group outlives each member.
        """

    def context_identity(self) -> Hashable:
        """An object that names the group of contexts sharing the current one's objects: equal for contexts that share, and unique to one that does not.

        None where no context is current.  It stays the same while the context lives, unlike the handle, which the
        driver reuses; code that holds a name stores the identity beside it.
        """

    def forget_context(self, handle: Hashable) -> None:
        """Drop what the binding holds for the context ``handle``, which is being destroyed.

        Called as the context is destroyed, with its handle.  A context made later at the same address gets a new
        :meth:`context_identity`.
        """

    def bind_context(self, handle: Hashable) -> None:
        """Say that the calling thread now draws through the context ``handle``, so the binding resolves entry points through that context's own table.

        Called each time a context is made current on a thread, with the handle that context has.  A ``handle`` of None means no context.
        """

    def release_current_context(self) -> bool:
        """Make no context current on the calling thread, through the platform the binding loaded; True where one was released.

        Objects of the released context are not usable until it is made current again, here or on another thread.
        """


def _current() -> ResourceBackend:
    """The current backend; its module imports this one for the protocol, so it is found at the call."""
    from OpenGLContext.render.backend import current_gl

    return current_gl()


def array_buffer(data: Any, usage: BufferUsage = BufferUsage.VERTEX,
                 hint: BufferHint = BufferHint.STATIC) -> ArrayBufferObject:
    """An array held for the GPU on the current backend: no GL call until its first ``bind``."""
    return _current().array_buffer(data, usage, hint)


def array_buffers_available() -> bool:
    """Whether the current driver has buffer objects."""
    return _current().array_buffers_available()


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


def flush() -> None:
    """Send every command issued on the current context to the GPU, without waiting for it to finish them."""
    _current().flush()


def share_context(handle: Hashable, with_handle: Hashable) -> None:
    """Tell the binding that the context ``handle`` shares its objects with the context ``with_handle``."""
    _current().share_context(handle, with_handle)


def point_attribute(location: int, format: VertexFormat, stride: int = 0, offset: int = 0,
                    divisor: int = 0) -> None:
    """Feed shader input ``location`` of the bound vertex array from the buffer bound to the vertex target, and enable it."""
    _current().point_attribute(location, format, stride, offset, divisor)


def disable_attribute(location: int) -> None:
    """Stop feeding shader input ``location`` of the bound vertex array from a buffer."""
    _current().disable_attribute(location)


def unbind_buffer(usage: BufferUsage) -> None:
    """Bind no buffer to the target ``usage`` names."""
    _current().unbind_buffer(usage)


def context_identity() -> Hashable:
    """What names the group of contexts that share objects with the current one: equal for contexts that share."""
    return _current().context_identity()


def forget_context(handle: Hashable) -> None:
    """Drop what the binding holds for the context ``handle``, which is being destroyed."""
    _current().forget_context(handle)


def bind_context(handle: Hashable) -> None:
    """Tell the binding that the calling thread now draws through the context ``handle``, so it resolves entry points for that context."""
    _current().bind_context(handle)


def release_current_context() -> bool:
    """Make no context current on the calling thread; ``True`` where a context was released."""
    return _current().release_current_context()


def set_fixed_function_texturing(kind: TextureKind, enabled: bool) -> None:
    """Switch fixed-function texturing of a texture of ``kind`` on or off; ``DeviceUnavailable`` on an API without that pipeline."""
    _current().set_fixed_function_texturing(kind, enabled)


def set_bound_attribute_divisor(location: int, divisor: int) -> None:
    """Advance input ``location`` of the bound vertex array once every ``divisor`` instances (0 for once a vertex)."""
    _current().set_bound_attribute_divisor(location, divisor)


def bind_texture(kind: TextureKind, name: int, unit: Optional[int] = None) -> None:
    """Bind the texture of GL name ``name`` (0 for none) as ``kind`` to ``unit``, or to the active unit where that is None."""
    _current().bind_texture(kind, name, unit)


def select_texture_unit(unit: int) -> None:
    """Make texture unit ``unit`` the one binds and texture changes apply to."""
    _current().select_texture_unit(unit)


def adopt_texture(name: int, kind: TextureKind = TextureKind.TEXTURE_2D) -> TextureObject:
    """An object for the existing texture of GL name ``name``, made by another library; its ``delete`` deletes it."""
    return _current().adopt_texture(name, kind)


def supports_image_copy() -> bool:
    """Whether the current context copies texels between textures on the GPU."""
    return _current().supports_image_copy()


def bind_buffer_base(usage: BufferUsage, index: int, name: int) -> None:
    """Bind the buffer of GL name ``name`` to binding point ``index`` of the target ``usage`` names."""
    _current().bind_buffer_base(usage, index, name)


def set_constant_attribute(location: int, values: Sequence[float]) -> None:
    """Give shader input ``location`` the same ``values`` (1 to 4) for every vertex of a draw that feeds it from no buffer."""
    _current().set_constant_attribute(location, values)


def active_texture_unit() -> int:
    """The number of the texture unit that binds and texture changes apply to."""
    return _current().active_texture_unit()


def bound_texture(kind: TextureKind) -> int:
    """The GL name of the texture of ``kind`` bound to the active unit, 0 for none."""
    return _current().bound_texture(kind)


def texture_level_size(kind: TextureKind, name: int, level: int = 0) -> tuple[int, int]:
    """The ``(width, height)`` of mip ``level`` of the texture of GL name ``name``; the texture is left unbound."""
    return _current().texture_level_size(kind, name, level)
