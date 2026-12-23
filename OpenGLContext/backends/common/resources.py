"""Buffers, textures, samplers and vertex arrays on a GL-family API, over one binding.

Desktop OpenGL and OpenGL ES make and bind these objects with the same calls under the same
names.  :class:`ResourceKit` holds those calls for one API: the backend passes it its own
binding module (``OpenGL.GL`` or ``OpenGL.GLES3``), so the logic is written once and neither
backend imports the other.  This module imports no graphics API.

The objects are thin.  A buffer, texture or vertex array holds its GL name, its shape and
the kit that made it, and each verb is the binding's calls for it, in the order GL requires.  ``Buffer.bind`` and ``VertexArray.bind`` are ready-made :class:`functools.partial`
objects, so a bind in a draw loop is the binding's own call with nothing added.  The protocols
are in :mod:`OpenGLContext.render.resources`.
"""
from __future__ import annotations

import ctypes
import functools
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import (
    BufferHint, BufferUsage, CompareFunction, DeviceUnavailable, FilterMode, MipmapMode, SamplerDescription, Swizzle,
    TextureDescription, TextureDimension, TextureFormat, TextureKind, VertexFormat, VertexLayout,
    VertexStep, WrapMode,
)

__all__ = ['Buffer', 'ResourceKit', 'Sampler', 'Texture', 'VertexArray']

#: The order a buffer's usage picks the target ``bind`` binds it to: a buffer used as an index
#: buffer binds as one wherever it is also something else.
_TARGET_ORDER = (
    BufferUsage.INDEX, BufferUsage.INDIRECT, BufferUsage.UNIFORM, BufferUsage.STORAGE,
    BufferUsage.PIXEL_PACK, BufferUsage.PIXEL_UNPACK, BufferUsage.TEXEL, BufferUsage.TRANSFORM_FEEDBACK,
    BufferUsage.VERTEX,
)

#: The usages whose buffers bind to numbered binding points, in the order ``bind_base`` picks one.
_BASE_ORDER = (BufferUsage.UNIFORM, BufferUsage.STORAGE)

#: Channels of a base pixel format, by the format's name in the binding.
_CHANNELS = {'RED': 1, 'RED_INTEGER': 1, 'RG': 2, 'RGB': 3, 'RGBA': 4, 'DEPTH_COMPONENT': 1, 'DEPTH_STENCIL': 1}

#: ``(internal format, base format)`` names of each texture format, resolved in the binding by name.
_FORMAT_NAMES = {
    TextureFormat.R8_UNORM: ('R8', 'RED'),
    TextureFormat.RG8_UNORM: ('RG8', 'RG'),
    TextureFormat.RGB8_UNORM: ('RGB8', 'RGB'),
    TextureFormat.RGBA8_UNORM: ('RGBA8', 'RGBA'),
    TextureFormat.RGBA8_SRGB: ('SRGB8_ALPHA8', 'RGBA'),
    TextureFormat.R16_FLOAT: ('R16F', 'RED'),
    TextureFormat.RG16_FLOAT: ('RG16F', 'RG'),
    TextureFormat.RGB16_FLOAT: ('RGB16F', 'RGB'),
    TextureFormat.RGBA16_FLOAT: ('RGBA16F', 'RGBA'),
    TextureFormat.R32_FLOAT: ('R32F', 'RED'),
    TextureFormat.RG32_FLOAT: ('RG32F', 'RG'),
    TextureFormat.RGBA32_FLOAT: ('RGBA32F', 'RGBA'),
    TextureFormat.R32_UINT: ('R32UI', 'RED_INTEGER'),
    TextureFormat.DEPTH16: ('DEPTH_COMPONENT16', 'DEPTH_COMPONENT'),
    TextureFormat.DEPTH24: ('DEPTH_COMPONENT24', 'DEPTH_COMPONENT'),
    TextureFormat.DEPTH32_FLOAT: ('DEPTH_COMPONENT32F', 'DEPTH_COMPONENT'),
    TextureFormat.DEPTH24_STENCIL8: ('DEPTH24_STENCIL8', 'DEPTH_STENCIL'),
}

#: The binding's name for each sample type an array's dtype stores.
_TYPE_NAMES = {
    np.dtype(np.uint8): 'UNSIGNED_BYTE',
    np.dtype(np.uint16): 'UNSIGNED_SHORT',
    np.dtype(np.uint32): 'UNSIGNED_INT',
    np.dtype(np.float32): 'FLOAT',
    np.dtype(np.float16): 'HALF_FLOAT',
}

#: The component type a level with no source pixels is specified with: the one the format's own
#: storage accepts on every API (ES refuses bytes for a float format).
_UNDEFINED_TYPE = {
    TextureFormat.R16_FLOAT: 'FLOAT', TextureFormat.RG16_FLOAT: 'FLOAT', TextureFormat.RGB16_FLOAT: 'FLOAT',
    TextureFormat.RGBA16_FLOAT: 'FLOAT', TextureFormat.R32_FLOAT: 'FLOAT', TextureFormat.RG32_FLOAT: 'FLOAT',
    TextureFormat.RGBA32_FLOAT: 'FLOAT', TextureFormat.R32_UINT: 'UNSIGNED_INT',
    TextureFormat.DEPTH16: 'UNSIGNED_SHORT', TextureFormat.DEPTH24: 'UNSIGNED_INT',
    TextureFormat.DEPTH32_FLOAT: 'FLOAT', TextureFormat.DEPTH24_STENCIL8: 'UNSIGNED_INT_24_8',
}

#: The query that names the texture bound for each kind of texture.
_BINDING_QUERIES = {
    TextureKind.TEXTURE_2D: 'GL_TEXTURE_BINDING_2D',
    TextureKind.TEXTURE_2D_ARRAY: 'GL_TEXTURE_BINDING_2D_ARRAY',
    TextureKind.CUBE: 'GL_TEXTURE_BINDING_CUBE_MAP',
    TextureKind.CUBE_ARRAY: 'GL_TEXTURE_BINDING_CUBE_MAP_ARRAY',
    TextureKind.TEXTURE_3D: 'GL_TEXTURE_BINDING_3D',
    TextureKind.MULTISAMPLE_2D: 'GL_TEXTURE_BINDING_2D_MULTISAMPLE',
    TextureKind.TEXEL_BUFFER: 'GL_TEXTURE_BINDING_BUFFER',
}

_WRAP_NAMES = {
    WrapMode.REPEAT: 'REPEAT',
    WrapMode.CLAMP_TO_EDGE: 'CLAMP_TO_EDGE',
    WrapMode.MIRROR_REPEAT: 'MIRRORED_REPEAT',
    WrapMode.CLAMP_TO_BORDER: 'CLAMP_TO_BORDER',
}

_COMPARE_NAMES = {
    CompareFunction.NEVER: 'NEVER',
    CompareFunction.LESS: 'LESS',
    CompareFunction.EQUAL: 'EQUAL',
    CompareFunction.LESS_EQUAL: 'LEQUAL',
    CompareFunction.GREATER: 'GREATER',
    CompareFunction.NOT_EQUAL: 'NOTEQUAL',
    CompareFunction.GREATER_EQUAL: 'GEQUAL',
    CompareFunction.ALWAYS: 'ALWAYS',
}

_MIN_FILTER_NAMES = {
    (FilterMode.NEAREST, MipmapMode.NONE): 'NEAREST',
    (FilterMode.LINEAR, MipmapMode.NONE): 'LINEAR',
    (FilterMode.NEAREST, MipmapMode.NEAREST): 'NEAREST_MIPMAP_NEAREST',
    (FilterMode.NEAREST, MipmapMode.LINEAR): 'NEAREST_MIPMAP_LINEAR',
    (FilterMode.LINEAR, MipmapMode.NEAREST): 'LINEAR_MIPMAP_NEAREST',
    (FilterMode.LINEAR, MipmapMode.LINEAR): 'LINEAR_MIPMAP_LINEAR',
}

_SWIZZLE_NAMES = {
    Swizzle.RED: 'RED', Swizzle.GREEN: 'GREEN', Swizzle.BLUE: 'BLUE', Swizzle.ALPHA: 'ALPHA',
    Swizzle.ZERO: 'ZERO', Swizzle.ONE: 'ONE',
}

#: ``(binding type, normalised, read as integers)`` of each vertex format's component type.
_VERTEX_TYPES = {
    VertexFormat.FLOAT32: ('FLOAT', False, False),
    VertexFormat.FLOAT32X2: ('FLOAT', False, False),
    VertexFormat.FLOAT32X3: ('FLOAT', False, False),
    VertexFormat.FLOAT32X4: ('FLOAT', False, False),
    VertexFormat.UINT32: ('UNSIGNED_INT', False, True),
    VertexFormat.UINT32X2: ('UNSIGNED_INT', False, True),
    VertexFormat.UINT32X3: ('UNSIGNED_INT', False, True),
    VertexFormat.UINT32X4: ('UNSIGNED_INT', False, True),
    VertexFormat.SINT32: ('INT', False, True),
    VertexFormat.SINT32X2: ('INT', False, True),
    VertexFormat.UINT8X4: ('UNSIGNED_BYTE', False, True),
    VertexFormat.UINT16X4: ('UNSIGNED_SHORT', False, True),
    VertexFormat.UNORM8X4: ('UNSIGNED_BYTE', True, False),
}


def _names(ids: Iterable[int]) -> np.ndarray:
    """GL object names as the array the delete calls take."""
    return np.array(list(ids), dtype=np.uint32)


def _bytes_view(data: Any) -> tuple[Any, int]:
    """``data`` as an array the binding takes, and its size in bytes."""
    if isinstance(data, (bytes, bytearray, memoryview)):
        view = np.frombuffer(data, dtype=np.uint8)
        return view, view.nbytes
    array = np.ascontiguousarray(data)
    return array, array.nbytes


class ResourceKit:
    """Makes and deletes the resource objects of one GL-family binding.

    ``api`` is the binding module.  ``read_rgba`` and ``read_buffer`` are the backend's
    ``read_texture_rgba`` and ``read_buffer``, which :meth:`Texture.read` and :meth:`Buffer.read`
    call.  ``fixed_function`` says whether the API has the fixed-function pipeline,
    ``api_error`` is the exception class the binding raises for an API error, and
    ``explicit_image_size`` says whether its compressed-upload calls take the byte count of the data
    as an argument (OpenGL ES's do; PyOpenGL's desktop calls work it out).  ``vbo_module`` is
    PyOpenGL's ``OpenGL.arrays.vbo``, whose buffer class :meth:`array_buffer` builds on.  ``copies_add_alpha``
    says whether a framebuffer copy may add the alpha a framebuffer has none of (desktop GL's may, OpenGL ES's
    may not).  ``tex_buffer`` attaches a buffer to a buffer texture where that is not ``api.glTexBuffer``.  The name tables are resolved against ``api`` once, here.
    """

    def __init__(self, api: Any, read_rgba: Callable[..., np.ndarray],
                 read_buffer: Callable[[int, int, int], bytes], fixed_function: bool = True,
                 explicit_image_size: bool = False, vbo_module: Any = None,
                 api_error: type[Exception] = RuntimeError, copies_add_alpha: bool = True,
                 tex_buffer: Optional[Callable[[int, int, int], Any]] = None) -> None:
        self.api = api
        self._tex_buffer = tex_buffer
        self.copies_add_alpha = copies_add_alpha
        self.api_error = api_error
        self.vbo = vbo_module
        self.array_buffer_class: Any = None if vbo_module is None else type(
            'ArrayBuffer', (_ArrayBufferMethods, vbo_module.VBO), {'_api': api})
        self.explicit_image_size = explicit_image_size
        self.fixed_function = fixed_function
        #: Called with each texture :meth:`Texture.set_sampling` gives a mip filter; answers the LOD bias it takes.
        self.lod_bias_hook: Optional[Callable[[Texture], float]] = None
        self.read_rgba = read_rgba
        self.read_buffer = read_buffer
        self.buffer_targets = {
            usage: getattr(api, name) for usage, name in (
                (BufferUsage.VERTEX, 'GL_ARRAY_BUFFER'), (BufferUsage.INDEX, 'GL_ELEMENT_ARRAY_BUFFER'),
                (BufferUsage.UNIFORM, 'GL_UNIFORM_BUFFER'), (BufferUsage.STORAGE, 'GL_SHADER_STORAGE_BUFFER'),
                (BufferUsage.INDIRECT, 'GL_DRAW_INDIRECT_BUFFER'), (BufferUsage.PIXEL_PACK, 'GL_PIXEL_PACK_BUFFER'),
                (BufferUsage.PIXEL_UNPACK, 'GL_PIXEL_UNPACK_BUFFER'), (BufferUsage.TEXEL, 'GL_TEXTURE_BUFFER'),
                (BufferUsage.TRANSFORM_FEEDBACK, 'GL_TRANSFORM_FEEDBACK_BUFFER'),
            ) if hasattr(api, name)
        }
        self.hints = {
            BufferHint.STATIC: api.GL_STATIC_DRAW,
            BufferHint.DYNAMIC: api.GL_DYNAMIC_DRAW,
            BufferHint.STREAM: api.GL_STREAM_DRAW,
            BufferHint.READBACK: api.GL_STREAM_READ,
        }
        self.formats = {fmt: (getattr(api, 'GL_' + internal), getattr(api, 'GL_' + base), _CHANNELS[base])
                        for fmt, (internal, base) in _FORMAT_NAMES.items() if hasattr(api, 'GL_' + internal)}
        self.undefined_types = {fmt: getattr(api, 'GL_' + name) for fmt, name in _UNDEFINED_TYPE.items()}
        self.types = {dtype: getattr(api, 'GL_' + name) for dtype, name in _TYPE_NAMES.items()}
        self.wraps = {mode: getattr(api, 'GL_' + name) for mode, name in _WRAP_NAMES.items()
                      if hasattr(api, 'GL_' + name)}
        self.compares = {mode: getattr(api, 'GL_' + name) for mode, name in _COMPARE_NAMES.items()}
        self.min_filters = {key: getattr(api, 'GL_' + name) for key, name in _MIN_FILTER_NAMES.items()}
        self.mag_filters = {FilterMode.NEAREST: api.GL_NEAREST, FilterMode.LINEAR: api.GL_LINEAR}
        self.swizzles = {swizzle: getattr(api, 'GL_' + name) for swizzle, name in _SWIZZLE_NAMES.items()}
        self.vertex_types = {fmt: (getattr(api, 'GL_' + name), normalised, integer)
                             for fmt, (name, normalised, integer) in _VERTEX_TYPES.items()}
        #: Target and (for a cube map) first face of each texture kind.
        self.texture_targets = {
            TextureKind.TEXTURE_2D: api.GL_TEXTURE_2D,
            TextureKind.TEXTURE_2D_ARRAY: api.GL_TEXTURE_2D_ARRAY,
            TextureKind.CUBE: api.GL_TEXTURE_CUBE_MAP,
            TextureKind.TEXTURE_3D: api.GL_TEXTURE_3D,
        }
        for kind, name in ((TextureKind.CUBE_ARRAY, 'GL_TEXTURE_CUBE_MAP_ARRAY'),
                           (TextureKind.MULTISAMPLE_2D, 'GL_TEXTURE_2D_MULTISAMPLE'),
                           (TextureKind.TEXEL_BUFFER, 'GL_TEXTURE_BUFFER')):
            if hasattr(api, name):
                self.texture_targets[kind] = getattr(api, name)
        self.anisotropy = getattr(api, 'GL_TEXTURE_MAX_ANISOTROPY_EXT', None)
        #: The texture parameter that biases the level of detail; None on OpenGL ES 3, which has none.
        self.lod_bias_parameter = getattr(api, 'GL_TEXTURE_LOD_BIAS', None)
        self.sampler_params = (api.GL_TEXTURE_MIN_FILTER, api.GL_TEXTURE_MAG_FILTER,
                               api.GL_TEXTURE_WRAP_S, api.GL_TEXTURE_WRAP_T, api.GL_TEXTURE_WRAP_R)
        self.swizzle_params = (api.GL_TEXTURE_SWIZZLE_R, api.GL_TEXTURE_SWIZZLE_G,
                               api.GL_TEXTURE_SWIZZLE_B, api.GL_TEXTURE_SWIZZLE_A)
        self.unbind_vertex_array = functools.partial(api.glBindVertexArray, 0)

    # -- making

    def tex_buffer(self, target: int, internalformat: int, buffer: int) -> None:
        """Make the buffer texture bound at ``target`` the view of ``buffer`` in ``internalformat``."""
        (self._tex_buffer or self.api.glTexBuffer)(target, internalformat, buffer)

    def array_buffer(self, data: Any, usage: BufferUsage = BufferUsage.VERTEX,
                     hint: BufferHint = BufferHint.STATIC) -> Any:
        """A buffer that holds ``data`` and makes its GL buffer in each context group the first time it is bound there.

        No GL call is made until ``bind``, so the object can be made on a thread with no context and
        bound once on an upload thread and again on the render thread of a context sharing its
        objects, with nothing to copy the second time.  The GL buffer is deleted when the object is
        collected.  ``bind()``, ``unbind()``, ``set_array(array)`` (new data for the next bind),
        ``update(array)`` (new data, written now into the bound buffer), ``size``, ``copied`` and
        ``data`` are what callers use.
        """
        if self.array_buffer_class is None:
            raise DeviceUnavailable('this backend has no lazily made buffers')
        target = next(self.buffer_targets[candidate] for candidate in _TARGET_ORDER
                      if candidate in usage and candidate in self.buffer_targets)
        return self.array_buffer_class(data, usage=self.hints[hint], target=target)

    def array_buffers_available(self) -> bool:
        """Whether the driver has buffer objects, which :meth:`array_buffer` needs."""
        return self.vbo is not None and bool(self.vbo.get_implementation())

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None,
                      hint: BufferHint = BufferHint.STATIC) -> Buffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``."""
        buffer = Buffer(self, usage, hint)
        buffer.replace(data, size)
        return buffer

    def new_texture(self, kind: TextureKind = TextureKind.TEXTURE_2D) -> Texture:
        """A texture of ``kind`` with no storage; its levels are given by :meth:`Texture.specify`."""
        return Texture(self, kind)

    def adopt_texture(self, name: int, kind: TextureKind = TextureKind.TEXTURE_2D) -> Texture:
        """An object for the existing texture of GL name ``name``, made elsewhere (a decoder, another library).

        The object has no size or format until it is given them; its :meth:`Texture.delete`
        deletes the GL texture.
        """
        return Texture(self, kind, name)

    def create_texture(self, description: TextureDescription) -> Texture:
        """A texture with immutable storage for every level of ``description``."""
        texture = Texture(self, description.kind)
        texture.allocate(description)
        return texture

    def create_sampler(self, description: SamplerDescription) -> Sampler:
        """A sampler object that reads textures as ``description`` says."""
        return Sampler(self, description)

    def create_vertex_array(self) -> VertexArray:
        """A vertex array with no attributes."""
        return VertexArray(self)

    # -- deleting by name, for code that holds a GL name and no object

    def delete_buffers(self, names: Iterable[int]) -> None:
        """Delete the buffers named ``names``."""
        names = _names(names)
        if len(names):
            self.api.glDeleteBuffers(len(names), names)

    def delete_textures(self, names: Iterable[int]) -> None:
        """Delete the textures named ``names``."""
        names = _names(names)
        if len(names):
            self.api.glDeleteTextures(len(names), names)

    def delete_vertex_arrays(self, names: Iterable[int]) -> None:
        """Delete the vertex arrays named ``names``."""
        names = _names(names)
        if len(names):
            self.api.glDeleteVertexArrays(len(names), names)

    def delete_samplers(self, names: Iterable[int]) -> None:
        """Delete the samplers named ``names``."""
        names = _names(names)
        if len(names):
            self.api.glDeleteSamplers(len(names), names)

    def texture_deleter(self, name: int) -> Callable[[Any], None]:
        """A function that deletes texture ``name`` where the binding still has its call, for a weak reference's callback."""
        api = self.api

        def cleanup(_reference: Any) -> None:
            if getattr(api, 'glDeleteTextures', None):
                api.glDeleteTextures(1, np.array([name], dtype=np.uint32))

        return cleanup

    def bind_texture(self, kind: TextureKind, name: int, unit: Optional[int] = None) -> None:
        """Bind the texture of GL name ``name`` (0 for none) as ``kind`` to ``unit``, or the active unit where that is None.

        For code that holds a GL name and no object; a texture object's own ``bind`` does the same.
        """
        api = self.api
        if unit is not None:
            api.glActiveTexture(api.GL_TEXTURE0 + unit)
        api.glBindTexture(self.texture_targets[kind], name)

    def bind_buffer_base(self, usage: BufferUsage, index: int, name: int) -> None:
        """Bind the buffer of GL name ``name`` to binding point ``index`` of the target ``usage`` names (uniform or storage).

        For code that holds a GL name and no object; a buffer object's own ``bind_base`` does the same.
        """
        self.api.glBindBufferBase(self.buffer_targets[usage], index, name)

    def texture_level_size(self, kind: TextureKind, name: int, level: int = 0) -> tuple[int, int]:
        """The ``(width, height)`` of mip ``level`` of the texture of GL name ``name``, as the driver holds it.

        For code that holds a GL name and no object.  The texture is left unbound.
        """
        api = self.api
        target = self.texture_targets[kind]
        api.glBindTexture(target, name)
        try:
            return (int(api.glGetTexLevelParameteriv(target, level, api.GL_TEXTURE_WIDTH)),
                    int(api.glGetTexLevelParameteriv(target, level, api.GL_TEXTURE_HEIGHT)))
        finally:
            api.glBindTexture(target, 0)

    def select_texture_unit(self, unit: int) -> None:
        """Make texture unit ``unit`` the one binds and texture changes apply to."""
        self.api.glActiveTexture(self.api.GL_TEXTURE0 + unit)

    def active_texture_unit(self) -> int:
        """The number of the texture unit that binds and texture changes apply to."""
        api = self.api
        return int(api.glGetIntegerv(api.GL_ACTIVE_TEXTURE)) - int(api.GL_TEXTURE0)

    def bound_texture(self, kind: TextureKind) -> int:
        """The GL name of the texture of ``kind`` bound to the active unit, 0 for none."""
        name = _BINDING_QUERIES[kind]
        return int(self.api.glGetIntegerv(getattr(self.api, name)))

    def set_fixed_function_texturing(self, kind: TextureKind, enabled: bool) -> None:
        """Switch the fixed-function texture unit's sampling of a texture of ``kind`` on or off.

        Only a compatibility context has the unit; ``DeviceUnavailable`` where the API has no
        fixed-function pipeline.
        """
        if not self.fixed_function:
            raise DeviceUnavailable('this API has no fixed-function texturing')
        (self.api.glEnable if enabled else self.api.glDisable)(self.texture_targets[kind])

    def set_constant_attribute(self, location: int, values: Sequence[float]) -> None:
        """Give shader input ``location`` the same ``values`` (1 to 4 of them) for every vertex of a draw that feeds it from no buffer."""
        call = {1: self.api.glVertexAttrib1f, 2: self.api.glVertexAttrib2f,
                3: self.api.glVertexAttrib3f, 4: self.api.glVertexAttrib4f}[len(values)]
        call(location, *values)

    def point_attribute(self, location: int, format: VertexFormat, stride: int = 0, offset: int = 0,
                        divisor: int = 0) -> None:
        """Feed shader input ``location`` of the bound vertex array from the buffer bound to the vertex target, and enable it.

        For code that binds the array and the buffer itself; :meth:`VertexArray.attribute` binds both.
        """
        api = self.api
        component, normalised, integer = self.vertex_types[format]
        pointer = ctypes.c_void_p(offset)
        if integer:
            api.glVertexAttribIPointer(location, format.components, component, stride, pointer)
        else:
            api.glVertexAttribPointer(location, format.components, component, normalised, stride, pointer)
        api.glEnableVertexAttribArray(location)
        if divisor:
            api.glVertexAttribDivisor(location, divisor)

    def disable_attribute(self, location: int) -> None:
        """Stop feeding shader input ``location`` of the bound vertex array from a buffer."""
        self.api.glDisableVertexAttribArray(location)

    def unbind_buffer(self, usage: BufferUsage) -> None:
        """Bind no buffer to the target ``usage`` names."""
        self.api.glBindBuffer(self.buffer_targets[usage], 0)

    def set_bound_attribute_divisor(self, location: int, divisor: int) -> None:
        """Advance input ``location`` of the bound vertex array once every ``divisor`` instances."""
        self.api.glVertexAttribDivisor(location, divisor)

    def supports_image_copy(self) -> bool:
        """Whether the current context copies texels between textures on the GPU (:meth:`Texture.copy_to`)."""
        return bool(getattr(self.api, 'glCopyImageSubData', None))

    def finish(self) -> None:
        """Wait until the driver has finished every command issued on the current context."""
        self.api.glFinish()

    def flush(self) -> None:
        """Send every command issued on the current context to the GPU, without waiting for it to finish them."""
        self.api.glFlush()


class _ArrayBufferMethods:
    """What :meth:`ResourceKit.array_buffer`'s objects add to the binding's lazily made buffer."""

    _api: Any

    def update(self, array: Any) -> None:
        """Replace the contents with ``array`` and leave the buffer bound.

        An array of the size the buffer already stores is written into that store; any other size
        makes new storage at the next bind.
        """
        data = np.ascontiguousarray(array)
        buffer: Any = self  # the binding's buffer class supplies the rest
        if buffer.copied and buffer.size == data.nbytes:
            buffer.set_array(data)
            buffer.copied = True
            buffer.bind()
            self._api.glBufferSubData(buffer.target, 0, data.nbytes, data)
        else:
            buffer.set_array(data)
            buffer.bind()


class Buffer:
    """A GL buffer object.

    ``bind()`` binds it to the target its usage names (index, indirect, uniform, storage, pixel
    pack and unpack, texel or vertex, in that order of precedence where it has several) and is the
    binding's own call.  ``bind_base`` binds it to a uniform or storage binding point.  The other verbs bind it to ``GL_COPY_WRITE_BUFFER`` or
    ``GL_COPY_READ_BUFFER``, which no vertex array records, so a write never changes the
    vertex array that is bound.
    """

    __slots__ = ('_kit', 'bind', 'hint', 'id', 'size', 'target', 'usage')

    def __init__(self, kit: ResourceKit, usage: BufferUsage, hint: BufferHint = BufferHint.STATIC) -> None:
        self._kit = kit
        self.usage = usage
        self.hint = hint
        self.size = 0
        self.id = int(kit.api.glGenBuffers(1))
        for candidate in _TARGET_ORDER:
            if candidate in usage and candidate in kit.buffer_targets:
                self.target = kit.buffer_targets[candidate]
                break
        else:
            self.target = kit.api.GL_COPY_WRITE_BUFFER
        self.bind = functools.partial(kit.api.glBindBuffer, self.target, self.id)

    def __repr__(self) -> str:
        return '<Buffer %d, %d bytes, %s>' % (self.id, self.size, self.usage)

    def unbind(self) -> None:
        """Bind nothing to this buffer's target."""
        self._kit.api.glBindBuffer(self.target, 0)

    def bind_base(self, index: int, offset: int = 0, size: Optional[int] = None) -> None:
        """Bind the buffer, or ``size`` bytes of it from ``offset``, to binding point ``index`` of its target."""
        api = self._kit.api
        for usage in _BASE_ORDER:
            if usage in self.usage:
                target = self._kit.buffer_targets[usage]
                break
        else:
            raise ValueError('a buffer of %s has no binding points' % (self.usage,))
        if offset == 0 and size is None:
            api.glBindBufferBase(target, index, self.id)
        else:
            api.glBindBufferRange(target, index, self.id, offset, self.size - offset if size is None else size)

    def write(self, data: Any, offset: int = 0) -> None:
        """Copy ``data``, an array or bytes, into the buffer at byte ``offset``."""
        array, nbytes = _bytes_view(data)
        if offset < 0 or offset + nbytes > self.size:
            raise ValueError('writing %d bytes at %d runs past the %d-byte buffer' % (nbytes, offset, self.size))
        api = self._kit.api
        api.glBindBuffer(api.GL_COPY_WRITE_BUFFER, self.id)
        api.glBufferSubData(api.GL_COPY_WRITE_BUFFER, offset, nbytes, array)

    def copy_from(self, source: 'Buffer', size: Optional[int] = None, source_offset: int = 0, offset: int = 0) -> None:
        """Copy ``size`` bytes of ``source`` from ``source_offset`` into this buffer at ``offset``, on the GPU.

        ``size`` is what is left of ``source`` from ``source_offset`` where it is None.
        """
        count = source.size - source_offset if size is None else size
        if count < 0 or source_offset + count > source.size or offset + count > self.size:
            raise ValueError('copying %d bytes from %d of a %d-byte buffer to %d of a %d-byte one runs past an end'
                             % (count, source_offset, source.size, offset, self.size))
        api = self._kit.api
        api.glBindBuffer(api.GL_COPY_READ_BUFFER, source.id)
        api.glBindBuffer(api.GL_COPY_WRITE_BUFFER, self.id)
        api.glCopyBufferSubData(api.GL_COPY_READ_BUFFER, api.GL_COPY_WRITE_BUFFER, source_offset, offset, count)

    def replace(self, data: Any = None, size: Optional[int] = None, hint: Optional[BufferHint] = None) -> None:
        """Give the buffer new storage of ``data``'s size, or of ``size`` bytes where ``data`` is None.

        The old storage is released; a draw already queued keeps reading it.  Calling this each
        frame with ``data`` None and then :meth:`write` is the way to start a frame's upload on
        fresh storage.
        """
        if hint is not None:
            self.hint = hint
        api = self._kit.api
        api.glBindBuffer(api.GL_COPY_WRITE_BUFFER, self.id)
        if data is None:
            self.size = int(size or 0)
            api.glBufferData(api.GL_COPY_WRITE_BUFFER, self.size, None, self._kit.hints[self.hint])
        else:
            array, nbytes = _bytes_view(data)
            self.size = nbytes
            api.glBufferData(api.GL_COPY_WRITE_BUFFER, nbytes, array, self._kit.hints[self.hint])

    def read(self, offset: int = 0, size: Optional[int] = None) -> bytes:
        """``size`` bytes from ``offset``, to the end where ``size`` is None; waits for the GPU to finish writing them."""
        nbytes = self.size - offset if size is None else size
        api = self._kit.api
        api.glBindBuffer(api.GL_COPY_READ_BUFFER, self.id)
        return self._kit.read_buffer(api.GL_COPY_READ_BUFFER, offset, nbytes)

    def delete(self) -> None:
        """Delete the GL buffer; calling it again does nothing.  :meth:`bind` then binds no buffer, since the name may be another buffer's."""
        if self.id:
            self._kit.delete_buffers([self.id])
            self.id = 0
            self.bind = functools.partial(self._kit.api.glBindBuffer, self.target, 0)


class Sampler:
    """A GL sampler object: filtering and wrapping kept apart from any texture."""

    __slots__ = ('_kit', 'description', 'id')

    def __init__(self, kit: ResourceKit, description: SamplerDescription) -> None:
        self._kit = kit
        self.description = description
        api = kit.api
        self.id = int(api.glGenSamplers(1))
        for parameter, value in _sampling_values(kit, description):
            api.glSamplerParameteri(self.id, parameter, value)
        if description.border_color is not None:
            api.glSamplerParameterfv(self.id, api.GL_TEXTURE_BORDER_COLOR, list(description.border_color))

    def bind(self, unit: int) -> None:
        """Use this sampler for texture unit ``unit``."""
        self._kit.api.glBindSampler(unit, self.id)

    def delete(self) -> None:
        """Delete the GL sampler; calling it again does nothing."""
        if self.id:
            self._kit.delete_samplers([self.id])
            self.id = 0


def _sampling_values(kit: ResourceKit, description: SamplerDescription) -> list[tuple[int, int]]:
    """The ``(parameter, value)`` pairs a texture or a sampler object takes for ``description``."""
    api = kit.api
    min_param, mag_param, wrap_s, wrap_t, wrap_r = kit.sampler_params
    values = [
        (min_param, kit.min_filters[description.min_filter, description.mipmap]),
        (mag_param, kit.mag_filters[description.mag_filter]),
        (wrap_s, kit.wraps[description.wrap_s]),
        (wrap_t, kit.wraps[description.wrap_t]),
        (wrap_r, kit.wraps[description.wrap_r]),
    ]
    if description.compare is not None:
        values.append((api.GL_TEXTURE_COMPARE_MODE, api.GL_COMPARE_REF_TO_TEXTURE))
        values.append((api.GL_TEXTURE_COMPARE_FUNC, kit.compares[description.compare]))
    if description.max_anisotropy > 1 and kit.anisotropy is not None:
        values.append((kit.anisotropy, description.max_anisotropy))
    return values


class Texture:
    """A GL texture object of one :class:`~OpenGLContext.render.device.TextureKind`.

    ``bind(unit)`` makes it the texture of ``unit`` (the active unit where ``unit`` is None).  The
    verbs that change it (:meth:`write`, :meth:`specify`, :meth:`set_sampling` and the rest) bind
    it to the active unit and leave it bound there.
    """

    __slots__ = ('__weakref__', '_kit', 'cube', 'depth', 'format', 'id', 'kind', 'layers', 'lod_bias', 'mip_levels',
                 'samples', 'sampling', 'size', 'target', 'width', 'height')

    def __init__(self, kit: ResourceKit, kind: TextureKind, name: Optional[int] = None) -> None:
        self._kit = kit
        self.kind = kind
        #: The description :meth:`set_sampling` last applied; None for a texture it has not set.
        self.sampling: Optional[SamplerDescription] = None
        #: The LOD bias the texture was last given; 0 for a texture that has none.
        self.lod_bias = 0.0
        self.target = kit.texture_targets[kind]
        self.id = int(kit.api.glGenTextures(1)) if name is None else int(name)
        self.width = self.height = 0
        self.depth = 1
        self.layers = 0
        self.cube = kind in (TextureKind.CUBE, TextureKind.CUBE_ARRAY)
        self.mip_levels = 0
        self.samples = 1
        self.format: Optional[TextureFormat] = None
        self.size = (0, 0, 0)

    def __repr__(self) -> str:
        return '<Texture %d %s %dx%d %s>' % (self.id, self.kind.value, self.width, self.height,
                                            None if self.format is None else self.format.value)

    # -- binding

    def bind(self, unit: Optional[int] = None) -> None:
        """Make this the texture of ``unit``, or of the active unit where ``unit`` is None."""
        api = self._kit.api
        if unit is not None:
            api.glActiveTexture(api.GL_TEXTURE0 + unit)
        api.glBindTexture(self.target, self.id)

    def unbind(self, unit: Optional[int] = None) -> None:
        """Bind no texture of this kind to ``unit``, or to the active unit where ``unit`` is None."""
        api = self._kit.api
        if unit is not None:
            api.glActiveTexture(api.GL_TEXTURE0 + unit)
        api.glBindTexture(self.target, 0)

    # -- storage

    def allocate(self, description: TextureDescription) -> None:
        """Give the texture immutable storage for every level of ``description``."""
        api = self._kit.api
        internal = self._kit.formats[description.format][0]
        self.width, self.height, self.depth = description.width, description.height, description.depth
        self.layers, self.mip_levels, self.samples = description.layers, description.mip_levels, description.samples
        self.format = description.format
        self.size = (self.width, self.height, max(self.depth, self.layers, 1))
        kind = description.kind
        self.bind()
        if kind is TextureKind.TEXTURE_2D:
            api.glTexStorage2D(self.target, self.mip_levels, internal, self.width, self.height)
        elif kind is TextureKind.CUBE:
            api.glTexStorage2D(self.target, self.mip_levels, internal, self.width, self.height)
        elif kind is TextureKind.MULTISAMPLE_2D:
            api.glTexStorage2DMultisample(self.target, self.samples, internal, self.width, self.height, True)
        elif kind is TextureKind.TEXTURE_3D:
            api.glTexStorage3D(self.target, self.mip_levels, internal, self.width, self.height, self.depth)
        else:
            api.glTexStorage3D(self.target, self.mip_levels, internal, self.width, self.height, self.layers)

    def specify(self, width: int, height: int, format: TextureFormat, texels: Any = None, *, level: int = 0,
                layer: int = 0, depth: int = 1) -> None:
        """Define mip ``level`` with the texture's contents, from ``texels`` or undefined where that is None.

        ``texels`` is a ``(height, width, channels)`` array, or ``(depth, height, width, channels)``
        for a 3D texture or an array texture.  A cube map is specified a face at a time: ``layer``
        is the face, 0 to 5.  The level has no storage until this is called, and a call for the
        same level again replaces it.
        """
        kit = self._kit
        api = kit.api
        internal, base, channels = kit.formats[format]
        self.format = format
        pixel_type, data = self._pixels(texels, channels)
        if texels is None:
            pixel_type = kit.undefined_types.get(format, api.GL_UNSIGNED_BYTE)
        self.bind()
        if level == 0:
            self.width, self.height = width, height
            self.depth = depth if self.kind is TextureKind.TEXTURE_3D else 1
            if self.kind is TextureKind.TEXTURE_2D_ARRAY:
                self.layers = depth
            self.size = (width, height, depth)
        self.mip_levels = max(self.mip_levels, level + 1)
        api.glPixelStorei(api.GL_UNPACK_ALIGNMENT, 1)
        if self.kind in (TextureKind.TEXTURE_3D, TextureKind.TEXTURE_2D_ARRAY):
            api.glTexImage3D(self.target, level, internal, width, height, depth, 0, base, pixel_type, data)
        else:
            target = api.GL_TEXTURE_CUBE_MAP_POSITIVE_X + layer if self.kind is TextureKind.CUBE else self.target
            api.glTexImage2D(target, level, internal, width, height, 0, base, pixel_type, data)

    def specify_compressed(self, width: int, height: int, native_format: int, data: Any, *, level: int = 0) -> None:
        """Define mip ``level`` from the bytes of a block-compressed image.

        ``native_format`` is the GL enum the transcoder names the block format with
        (:class:`~OpenGLContext.loaders.basisu.Level`'s ``internal_format``).
        """
        api = self._kit.api
        self.bind()
        if level == 0:
            self.width, self.height = width, height
        self.mip_levels = max(self.mip_levels, level + 1)
        api.glPixelStorei(api.GL_UNPACK_ALIGNMENT, 1)
        extra = (np.asarray(data).nbytes,) if self._kit.explicit_image_size else ()
        api.glCompressedTexImage2D(self.target, level, native_format, width, height, 0, *extra, data)

    def attach_buffer(self, buffer: Any, format: TextureFormat) -> None:
        """Make the texture the view of ``buffer`` that a shader reads as a texel buffer."""
        self.bind()
        name = getattr(buffer, 'id', None)
        if name is None:
            buffer.bind()       # an array buffer makes its GL buffer here if it has not been made
            name = int(buffer)
            buffer.unbind()
        self._kit.tex_buffer(self.target, self._kit.formats[format][0], name)
        self.format = format

    def _pixels(self, texels: Any, channels: int) -> tuple[int, Any]:
        """The binding's component type and the array ``texels`` is, checked against the format's channels."""
        if texels is None:
            return self._kit.api.GL_UNSIGNED_BYTE, None
        array = np.ascontiguousarray(texels)
        if array.shape[-1] != channels:
            raise ValueError('the format takes %d channels and the array has %d' % (channels, array.shape[-1]))
        try:
            return self._kit.types[array.dtype], array
        except KeyError:
            raise ValueError('an array of %s is not a pixel type' % (array.dtype,)) from None

    # -- contents

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        """Copy a ``(height, width, channels)`` array into mip ``level`` of ``layer``, its first texel at ``(x, y)``.

        For a 3D texture the array is ``(depth, height, width, channels)`` and ``layer`` is the first
        slice.  For a cube map ``layer`` is the face, and for a cube map array ``6 * cube + face``.
        ``ValueError`` where the array does not fit the format.
        """
        kit = self._kit
        api = kit.api
        if self.format is None:
            raise ValueError('the texture has no storage to write to')
        _internal, base, channels = kit.formats[self.format]
        pixel_type, data = self._pixels(texels, channels)
        self.bind()
        api.glPixelStorei(api.GL_UNPACK_ALIGNMENT, 1)
        if self.kind is TextureKind.TEXTURE_3D:
            depth, height, width = data.shape[:3]
            api.glTexSubImage3D(self.target, level, x, y, layer, width, height, depth, base, pixel_type, data)
        elif self.kind in (TextureKind.TEXTURE_2D_ARRAY, TextureKind.CUBE_ARRAY):
            height, width = data.shape[:2]
            api.glTexSubImage3D(self.target, level, x, y, layer, width, height, 1, base, pixel_type, data)
        else:
            height, width = data.shape[:2]
            target = api.GL_TEXTURE_CUBE_MAP_POSITIVE_X + layer if self.kind is TextureKind.CUBE else self.target
            api.glTexSubImage2D(target, level, x, y, width, height, base, pixel_type, data)

    def write_compressed(self, width: int, height: int, native_format: int, data: Any, *,
                         x: int = 0, y: int = 0, level: int = 0) -> None:
        """Replace a region of mip ``level`` with block-compressed bytes of the same format."""
        api = self._kit.api
        self.bind()
        extra = (np.asarray(data).nbytes,) if self._kit.explicit_image_size else ()
        api.glCompressedTexSubImage2D(self.target, level, x, y, width, height, native_format, *extra, data)

    def copy_to(self, destination: Texture, width: int, height: int, depth: int = 1, *, level: int = 0) -> None:
        """Copy ``width`` by ``height`` by ``depth`` texels of mip ``level`` from the origin of this texture into ``destination``'s.

        The two have the same format; for a cube map array ``depth`` counts faces.  Entirely on the
        GPU.  ``DeviceUnavailable`` where the context has no image copy.
        """
        api = self._kit.api
        if not self._kit.supports_image_copy():
            raise DeviceUnavailable('this context has no copy between images')
        api.glCopyImageSubData(self.id, self.target, level, 0, 0, 0,
                               destination.id, destination.target, level, 0, 0, 0, width, height, depth)

    def generate_mipmaps(self) -> None:
        """Fill every level below the base from the base level."""
        self.bind()
        self._kit.api.glGenerateMipmap(self.target)

    def try_generate_mipmaps(self) -> bool:
        """Fill every level below the base from the base level; False where the format cannot be (a compressed one)."""
        try:
            self.generate_mipmaps()
        except self._kit.api_error:
            return False
        return True

    def copy_from_framebuffer(self, x: int, y: int, width: int, height: int, *, level: int = 0,
                              layer: int = 0, dest_x: int = 0, dest_y: int = 0) -> None:
        """Copy ``width`` by ``height`` pixels at ``(x, y)`` of the bound read framebuffer into mip ``level``.

        A texture with alpha copied from a framebuffer without it is given an alpha of one.
        """
        api = self._kit.api
        if not self._kit.copies_add_alpha and self._lacks_alpha_to_copy():
            self._blit_from_framebuffer(x, y, width, height, level=level, layer=layer, dest_x=dest_x, dest_y=dest_y)
            return
        self.bind()
        if self.kind in (TextureKind.TEXTURE_3D, TextureKind.TEXTURE_2D_ARRAY):
            api.glCopyTexSubImage3D(self.target, level, dest_x, dest_y, layer, x, y, width, height)
        else:
            target = api.GL_TEXTURE_CUBE_MAP_POSITIVE_X + layer if self.kind is TextureKind.CUBE else self.target
            api.glCopyTexSubImage2D(target, level, dest_x, dest_y, x, y, width, height)

    def _lacks_alpha_to_copy(self) -> bool:
        """Whether this texture has an alpha channel and the buffer being read has none."""
        if self.format is None or self._kit.formats[self.format][2] < 4:
            return False
        api = self._kit.api
        attachment = (int(api.glGetIntegerv(api.GL_READ_BUFFER))
                      if int(api.glGetIntegerv(api.GL_READ_FRAMEBUFFER_BINDING)) else api.GL_BACK)
        return not int(api.glGetFramebufferAttachmentParameteriv(
            api.GL_READ_FRAMEBUFFER, attachment, api.GL_FRAMEBUFFER_ATTACHMENT_ALPHA_SIZE))

    def _blit_from_framebuffer(self, x: int, y: int, width: int, height: int, *, level: int,
                               layer: int, dest_x: int, dest_y: int) -> None:
        """:meth:`copy_from_framebuffer` through a framebuffer around this texture, which converts the components."""
        api = self._kit.api
        before = int(api.glGetIntegerv(api.GL_DRAW_FRAMEBUFFER_BINDING))
        scissored = api.glIsEnabled(api.GL_SCISSOR_TEST)
        framebuffer = api.glGenFramebuffers(1)
        try:
            api.glBindFramebuffer(api.GL_DRAW_FRAMEBUFFER, framebuffer)
            if self.kind in (TextureKind.TEXTURE_3D, TextureKind.TEXTURE_2D_ARRAY):
                api.glFramebufferTextureLayer(api.GL_DRAW_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0, self.id, level, layer)
            else:
                target = api.GL_TEXTURE_CUBE_MAP_POSITIVE_X + layer if self.kind is TextureKind.CUBE else self.target
                api.glFramebufferTexture2D(api.GL_DRAW_FRAMEBUFFER, api.GL_COLOR_ATTACHMENT0, target, self.id, level)
            if scissored:
                api.glDisable(api.GL_SCISSOR_TEST)
            api.glBlitFramebuffer(x, y, x + width, y + height, dest_x, dest_y, dest_x + width, dest_y + height,
                                  api.GL_COLOR_BUFFER_BIT, api.GL_NEAREST)
        finally:
            if scissored:
                api.glEnable(api.GL_SCISSOR_TEST)
            api.glBindFramebuffer(api.GL_DRAW_FRAMEBUFFER, before)
            api.glDeleteFramebuffers(1, np.array([framebuffer], dtype=np.uint32))

    def read(self, level: int = 0, layer: Optional[int] = None, floats: bool = True) -> np.ndarray:
        """Mip ``level`` as a ``(height, width, 4)`` array, first stored row first.

        ``floats`` returns float32 (bytes over 255); otherwise the texture's own storage, bytes or floats.
        ``layer`` picks the layer of an array texture or the face of a cube map.
        """
        width, height = max(self.width >> level, 1), max(self.height >> level, 1)
        api = self._kit.api
        if self.kind is TextureKind.CUBE and layer is not None:
            return self._kit.read_rgba(self.id, width, height, level=level, floats=floats,
                                       target=api.GL_TEXTURE_CUBE_MAP_POSITIVE_X + layer)
        return self._kit.read_rgba(self.id, width, height, level=level, floats=floats,
                                   target=self.target if layer is None else None, layer=layer)

    # -- how it is sampled

    def set_sampling(self, description: SamplerDescription) -> None:
        """Set the texture's own filtering, wrapping and comparison; a bound sampler object overrides them."""
        api = self._kit.api
        self.sampling = description
        self.bind()
        for parameter, value in _sampling_values(self._kit, description):
            api.glTexParameteri(self.target, parameter, value)
        if description.border_color is not None:
            api.glTexParameterfv(self.target, api.GL_TEXTURE_BORDER_COLOR, list(description.border_color))
        if description.mip_levels is not None:
            api.glTexParameteri(self.target, api.GL_TEXTURE_MAX_LEVEL, description.mip_levels - 1)
        hook = self._kit.lod_bias_hook
        if hook is not None and description.mipmap is not MipmapMode.NONE and self._kit.lod_bias_parameter is not None:
            bias = hook(self)
            if bias != self.lod_bias:
                self.set_lod_bias(bias)

    def set_lod_bias(self, bias: float) -> None:
        """Add ``bias`` to the level of detail a shader's lookups choose: negative reads finer levels.

        Applies where the driver has a texture LOD bias (desktop OpenGL; OpenGL ES 3 has none and
        keeps the bias at 0).
        """
        parameter = self._kit.lod_bias_parameter
        if parameter is None:
            return
        self.lod_bias = float(bias)
        self.bind()
        self._kit.api.glTexParameterf(self.target, parameter, self.lod_bias)

    def set_swizzle(self, red: Swizzle, green: Swizzle, blue: Swizzle, alpha: Swizzle) -> None:
        """Make a shader read ``red``, ``green``, ``blue`` and ``alpha`` from the channels named."""
        api = self._kit.api
        self.bind()
        for parameter, source in zip(self._kit.swizzle_params, (red, green, blue, alpha)):
            api.glTexParameteri(self.target, parameter, self._kit.swizzles[source])

    def set_mip_range(self, base: int, last: int) -> None:
        """Limit sampling to mip levels ``base`` to ``last``."""
        api = self._kit.api
        self.bind()
        api.glTexParameteri(self.target, api.GL_TEXTURE_BASE_LEVEL, base)
        api.glTexParameteri(self.target, api.GL_TEXTURE_MAX_LEVEL, last)

    def delete(self) -> None:
        """Delete the GL texture; calling it again does nothing."""
        if self.id:
            self._kit.delete_textures([self.id])
            self.id = 0


class VertexArray:
    """A GL vertex array object: which buffers feed which shader inputs, and the index buffer.

    ``bind()`` binds it and ``unbind()`` binds no vertex array; both are the binding's own call.
    """

    __slots__ = ('_kit', 'bind', 'id', 'unbind')

    def __init__(self, kit: ResourceKit) -> None:
        self._kit = kit
        self.id = int(kit.api.glGenVertexArrays(1))
        self.bind: Callable[[], None] = functools.partial(kit.api.glBindVertexArray, self.id)
        self.unbind: Callable[[], None] = kit.unbind_vertex_array

    def __repr__(self) -> str:
        return '<VertexArray %d>' % (self.id,)

    def attribute(self, location: int, buffer: Buffer, format: VertexFormat, stride: int = 0, offset: int = 0,
                  divisor: int = 0) -> None:
        """Feed shader input ``location`` from ``buffer`` and enable it, binding this array first.

        ``stride`` is the bytes between entries, 0 for entries packed one after the other, and
        ``offset`` the bytes from the start of the buffer to the first.  A ``divisor`` of 1 advances the
        input once an instance and 0 once a vertex.  ``buffer`` is a buffer, or an array buffer
        (:meth:`ResourceKit.array_buffer`), which is made in this context if it has not been.
        """
        api = self._kit.api
        api.glBindVertexArray(self.id)
        name = getattr(buffer, 'id', None)
        if name is None:
            buffer.bind()       # an array buffer makes and binds its own GL buffer
        else:
            api.glBindBuffer(api.GL_ARRAY_BUFFER, name)
        self._kit.point_attribute(location, format, stride, offset, divisor)

    def layout(self, buffer: Buffer, layout: VertexLayout, base_offset: int = 0) -> None:
        """Feed every attribute of ``layout`` from ``buffer``, starting ``base_offset`` bytes in."""
        divisor = 1 if layout.step is VertexStep.INSTANCE else 0
        for attribute in layout.attributes:
            self.attribute(attribute.location, buffer, attribute.format, layout.stride,
                           base_offset + attribute.offset, divisor)

    def set_divisor(self, location: int, divisor: int) -> None:
        """Advance input ``location`` once every ``divisor`` instances, or once a vertex where that is 0."""
        api = self._kit.api
        api.glBindVertexArray(self.id)
        api.glVertexAttribDivisor(location, divisor)

    def disable(self, location: int) -> None:
        """Stop feeding shader input ``location`` from a buffer."""
        api = self._kit.api
        api.glBindVertexArray(self.id)
        api.glDisableVertexAttribArray(location)

    def set_index_buffer(self, buffer: Buffer) -> None:
        """Take indices from ``buffer`` in draws through this array.

        ``buffer`` is a buffer, or an index array buffer (:meth:`ResourceKit.array_buffer`), which is
        made in this context if it has not been.
        """
        api = self._kit.api
        api.glBindVertexArray(self.id)
        name = getattr(buffer, 'id', None)
        if name is None:
            buffer.bind()
        else:
            api.glBindBuffer(api.GL_ELEMENT_ARRAY_BUFFER, name)

    def delete(self) -> None:
        """Delete the GL vertex array; calling it again does nothing."""
        if self.id:
            self._kit.delete_vertex_arrays([self.id])
            self.id = 0
