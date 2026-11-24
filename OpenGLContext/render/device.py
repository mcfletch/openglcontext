"""The render device interface: what the engine asks of a graphics API.

Desktop OpenGL, OpenGL ES, WebGPU and the explicit APIs (Vulkan, Metal,
Direct3D 12) draw with the same kinds of object.  A device makes buffers,
textures, samplers, programs and pipelines.  A pipeline fixes the program and
every piece of fixed-function state before a draw.  A bind group hands a
pipeline its resources.  A frame records render passes, each of which names
what it draws into and what happens to the target before and after.

This module is those objects as enums, frozen dataclasses and
:class:`typing.Protocol` classes.  It imports no graphics API and names no API
constant: formats, filters, wrap modes, blend factors, topologies and compare
functions are the enums below, and a backend (``OpenGLContext.backends``) maps
each member to its own value.  The members' string values follow WebGPU's
spellings.

Descriptions validate themselves when they are made, so a request no backend
could honour fails where it is written and not inside a driver.  A resource
protocol states what a caller can rely on; how the resource is stored is the
backend's.
"""
from __future__ import annotations

import enum
import re
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

import numpy as np

from OpenGLContext.render.capabilities import RenderCapabilities

__all__ = [
    'ALL_LAYERS', 'Attachment', 'BindGroup', 'BindingKind', 'BindingLayout', 'BlendFactor', 'BlendOperation', 'BlendState',
    'Buffer', 'BufferBinding', 'BufferHint', 'BufferUsage', 'ColorAttachment', 'ColorOps', 'CompareFunction',
    'ComputePassEncoder', 'ComputePipelineDescription', 'CullMode', 'DepthAttachment', 'DepthOps', 'DepthState', 'Device', 'DeviceClosed',
    'DeviceUnavailable', 'FilterMode', 'Frame', 'FrontFace', 'IndexFormat', 'LoadOp',
    'MipmapMode', 'Pipeline', 'PipelineDescription', 'PolygonMode', 'PrimitiveTopology', 'Program',
    'ProgramDescription', 'Readback', 'Renderbuffer', 'RenderPassDescription', 'RenderPassEncoder', 'Sampler',
    'SamplerBinding', 'SamplerDescription', 'ShaderStage', 'ShaderStageSource', 'ShaderStages', 'SourceProgram',
    'StoreOp', 'Surface', 'SurfaceCapabilities', 'SurfaceLost', 'Swizzle', 'TargetIncomplete', 'Texture', 'TextureBinding',
    'TextureDescription', 'TextureDimension', 'TextureFormat', 'TextureKind', 'TextureTarget', 'TextureUsage',
    'UniformBlockLayout', 'UniformField', 'UniformSlot', 'UniformStruct', 'UniformType', 'VertexAttribute', 'VertexFormat',
    'VertexLayout', 'VertexStep', 'WrapMode',
]


class DeviceUnavailable(RuntimeError):
    """No device of the kind asked for can be made on this machine."""


class DeviceClosed(RuntimeError):
    """A device was used after :meth:`Device.close`."""


class SurfaceLost(RuntimeError):
    """A surface could not hand out a texture: a resize outdated it, or the platform lost it."""


class TargetIncomplete(RuntimeError):
    """A render target's attachments are not a set the API can draw into.

    ``status`` names what the API reported (``'MISSING_ATTACHMENT'``, ``'UNSUPPORTED'`` and so on),
    and the message names the target and its attachments.
    """

    def __init__(self, message: str, status: str = '') -> None:
        super().__init__(message)
        self.status = status


# -- enums ---------------------------------------------------------------------------------------


class TextureFormat(enum.Enum):
    """How a texel is stored.

    The ``DEPTH24`` formats have no defined byte layout, so they are never read
    back as texels; ``texel_bytes`` refuses them.
    """

    R8_UNORM = 'r8unorm'
    RG8_UNORM = 'rg8unorm'
    RGB8_UNORM = 'rgb8unorm'
    RGBA8_UNORM = 'rgba8unorm'
    RGBA8_SRGB = 'rgba8unorm-srgb'
    BGRA8_UNORM = 'bgra8unorm'
    BGRA8_SRGB = 'bgra8unorm-srgb'
    R16_FLOAT = 'r16float'
    RG16_FLOAT = 'rg16float'
    RGB16_FLOAT = 'rgb16float'
    RGBA16_FLOAT = 'rgba16float'
    R32_FLOAT = 'r32float'
    RG32_FLOAT = 'rg32float'
    RGBA32_FLOAT = 'rgba32float'
    R32_UINT = 'r32uint'
    DEPTH16 = 'depth16unorm'
    DEPTH24 = 'depth24plus'
    DEPTH32_FLOAT = 'depth32float'
    DEPTH24_STENCIL8 = 'depth24plus-stencil8'

    @property
    def is_depth(self) -> bool:
        """Whether the format holds depth, with or without stencil."""
        return self in _DEPTH_FORMATS

    @property
    def has_stencil(self) -> bool:
        """Whether the format holds stencil."""
        return self is TextureFormat.DEPTH24_STENCIL8

    @property
    def is_srgb(self) -> bool:
        """Whether the format stores colour with the sRGB transfer curve."""
        return self in (TextureFormat.RGBA8_SRGB, TextureFormat.BGRA8_SRGB)

    @property
    def texel_bytes(self) -> int:
        """The bytes one texel takes; ``ValueError`` for a format with no defined layout."""
        size = _TEXEL_BYTES.get(self)
        if size is None:
            raise ValueError('no texel size is defined for the texture format %s' % (self.value,))
        return size


_DEPTH_FORMATS = frozenset([
    TextureFormat.DEPTH16, TextureFormat.DEPTH24, TextureFormat.DEPTH32_FLOAT, TextureFormat.DEPTH24_STENCIL8,
])

_TEXEL_BYTES = {
    TextureFormat.R8_UNORM: 1,
    TextureFormat.RG8_UNORM: 2,
    TextureFormat.RGB8_UNORM: 3,
    TextureFormat.RGBA8_UNORM: 4,
    TextureFormat.RGBA8_SRGB: 4,
    TextureFormat.BGRA8_UNORM: 4,
    TextureFormat.BGRA8_SRGB: 4,
    TextureFormat.R16_FLOAT: 2,
    TextureFormat.RG16_FLOAT: 4,
    TextureFormat.RGB16_FLOAT: 6,
    TextureFormat.RGBA16_FLOAT: 8,
    TextureFormat.R32_FLOAT: 4,
    TextureFormat.RG32_FLOAT: 8,
    TextureFormat.RGBA32_FLOAT: 16,
    TextureFormat.R32_UINT: 4,
    TextureFormat.DEPTH16: 2,
    TextureFormat.DEPTH32_FLOAT: 4,
}


class TextureDimension(enum.Enum):
    """Whether a texture is addressed by two coordinates or three."""

    D2 = '2d'
    D3 = '3d'


class TextureKind(enum.Enum):
    """What a texture is addressed as: the shader's sampler type for it."""

    TEXTURE_2D = '2d'
    TEXTURE_2D_ARRAY = '2d-array'
    CUBE = 'cube'
    CUBE_ARRAY = 'cube-array'
    TEXTURE_3D = '3d'
    MULTISAMPLE_2D = '2d-multisampled'
    #: A buffer a shader reads as an array of texels (``samplerBuffer``).
    TEXEL_BUFFER = 'buffer'

    @property
    def is_layered(self) -> bool:
        """Whether the texture holds layers or faces that are written one at a time."""
        return self in (TextureKind.TEXTURE_2D_ARRAY, TextureKind.CUBE, TextureKind.CUBE_ARRAY)


class Swizzle(enum.Enum):
    """What a shader reads for one channel of a texture sample."""

    RED = 'red'
    GREEN = 'green'
    BLUE = 'blue'
    ALPHA = 'alpha'
    ZERO = 'zero'
    ONE = 'one'


class VertexFormat(enum.Enum):
    """How one vertex attribute is stored in a buffer.

    ``UNORM8X4`` is read by the shader as floats from 0 to 1.  The ``UINT`` and ``SINT``
    formats are read as integers.
    """

    FLOAT32 = 'float32'
    FLOAT32X2 = 'float32x2'
    FLOAT32X3 = 'float32x3'
    FLOAT32X4 = 'float32x4'
    UINT32 = 'uint32'
    UINT32X2 = 'uint32x2'
    UINT32X3 = 'uint32x3'
    UINT32X4 = 'uint32x4'
    SINT32 = 'sint32'
    SINT32X2 = 'sint32x2'
    UINT8X4 = 'uint8x4'
    UINT16X4 = 'uint16x4'
    UNORM8X4 = 'unorm8x4'

    @property
    def components(self) -> int:
        """How many values the attribute has."""
        return _VERTEX_SHAPE[self][0]

    @property
    def size(self) -> int:
        """The bytes the attribute takes in a vertex."""
        return _VERTEX_SHAPE[self][1]

    @property
    def is_integer(self) -> bool:
        """Whether the shader reads the attribute as integers and not as floats."""
        return self.value.startswith(('uint', 'sint'))


_VERTEX_SHAPE = {
    VertexFormat.FLOAT32: (1, 4),
    VertexFormat.FLOAT32X2: (2, 8),
    VertexFormat.FLOAT32X3: (3, 12),
    VertexFormat.FLOAT32X4: (4, 16),
    VertexFormat.UINT32: (1, 4),
    VertexFormat.UINT32X2: (2, 8),
    VertexFormat.UINT32X3: (3, 12),
    VertexFormat.UINT32X4: (4, 16),
    VertexFormat.SINT32: (1, 4),
    VertexFormat.SINT32X2: (2, 8),
    VertexFormat.UINT8X4: (4, 4),
    VertexFormat.UINT16X4: (4, 8),
    VertexFormat.UNORM8X4: (4, 4),
}


class VertexStep(enum.Enum):
    """Whether a vertex buffer advances once a vertex or once an instance."""

    VERTEX = 'vertex'
    INSTANCE = 'instance'


class IndexFormat(enum.Enum):
    """The width of an index buffer's entries."""

    UINT16 = 'uint16'
    UINT32 = 'uint32'

    @property
    def size(self) -> int:
        """The bytes one index takes."""
        return 2 if self is IndexFormat.UINT16 else 4

    @property
    def component_type(self) -> int:
        """The number a geometry names this width by: glTF's component type, 5123 or 5125, which is also the GL family's."""
        return 5123 if self is IndexFormat.UINT16 else 5125

    @classmethod
    def from_component_type(cls, code: int) -> IndexFormat:
        """The index format of a component type as glTF numbers them (and the GL family does): 5123 unsigned short, 5125 unsigned int

        ``ValueError`` for another type, which no draw reads indices as.
        """
        try:
            return _INDEX_TYPES[int(code)]
        except KeyError:
            raise ValueError('%r is not an index type: 5123 (unsigned short) or 5125 (unsigned int)' % (code,)) from None


class FilterMode(enum.Enum):
    """How a sampler reads between texels."""

    NEAREST = 'nearest'
    LINEAR = 'linear'


class MipmapMode(enum.Enum):
    """How a sampler reads between mip levels; ``NONE`` reads the base level alone."""

    NONE = 'none'
    NEAREST = 'nearest'
    LINEAR = 'linear'


class WrapMode(enum.Enum):
    """What a sampler reads outside the texture.  ``CLAMP_TO_BORDER`` needs the ``border_clamp`` capability."""

    REPEAT = 'repeat'
    CLAMP_TO_EDGE = 'clamp-to-edge'
    MIRROR_REPEAT = 'mirror-repeat'
    CLAMP_TO_BORDER = 'clamp-to-border'


class CompareFunction(enum.Enum):
    """The comparison a depth test or a comparison sampler passes on."""

    NEVER = 'never'
    LESS = 'less'
    EQUAL = 'equal'
    LESS_EQUAL = 'less-equal'
    GREATER = 'greater'
    NOT_EQUAL = 'not-equal'
    GREATER_EQUAL = 'greater-equal'
    ALWAYS = 'always'


class BlendFactor(enum.Enum):
    """What a blend multiplies the source or the destination by."""

    ZERO = 'zero'
    ONE = 'one'
    SRC_COLOR = 'src'
    ONE_MINUS_SRC_COLOR = 'one-minus-src'
    SRC_ALPHA = 'src-alpha'
    ONE_MINUS_SRC_ALPHA = 'one-minus-src-alpha'
    DST_COLOR = 'dst'
    ONE_MINUS_DST_COLOR = 'one-minus-dst'
    DST_ALPHA = 'dst-alpha'
    ONE_MINUS_DST_ALPHA = 'one-minus-dst-alpha'
    SRC_ALPHA_SATURATE = 'src-alpha-saturated'
    CONSTANT_COLOR = 'constant'
    ONE_MINUS_CONSTANT_COLOR = 'one-minus-constant'
    CONSTANT_ALPHA = 'constant-alpha'
    ONE_MINUS_CONSTANT_ALPHA = 'one-minus-constant-alpha'


class BlendOperation(enum.Enum):
    """How the two blend terms combine."""

    ADD = 'add'
    SUBTRACT = 'subtract'
    REVERSE_SUBTRACT = 'reverse-subtract'
    MIN = 'min'
    MAX = 'max'


class PrimitiveTopology(enum.Enum):
    """How a draw's vertices make primitives.

    ``LINE_LOOP``, ``TRIANGLE_FAN`` and ``PATCH_LIST`` (tessellation patches) are the GL family's
    alone: a WebGPU pipeline has no such topology, and a draw that names one raises
    :class:`DeviceUnavailable` there.
    """

    POINT_LIST = 'point-list'
    LINE_LIST = 'line-list'
    LINE_STRIP = 'line-strip'
    LINE_LOOP = 'line-loop'
    TRIANGLE_LIST = 'triangle-list'
    TRIANGLE_STRIP = 'triangle-strip'
    TRIANGLE_FAN = 'triangle-fan'
    PATCH_LIST = 'patch-list'

    @classmethod
    def from_mode(cls, mode: int) -> PrimitiveTopology:
        """The topology of a primitive ``mode`` as glTF numbers them (and the GL family does): 0 points to 6 triangle fan, 14 patches

        ``ValueError`` for a number that names no primitive.
        """
        try:
            return _PRIMITIVE_MODES[int(mode)]
        except KeyError:
            raise ValueError('%r is not a primitive mode' % (mode,)) from None

    @property
    def mode(self) -> int:
        """The number a geometry names this topology by: glTF's primitive mode, which is also the GL family's."""
        return _MODE_NUMBERS[self]


_PRIMITIVE_MODES = {
    0: PrimitiveTopology.POINT_LIST, 1: PrimitiveTopology.LINE_LIST, 2: PrimitiveTopology.LINE_LOOP,
    3: PrimitiveTopology.LINE_STRIP, 4: PrimitiveTopology.TRIANGLE_LIST, 5: PrimitiveTopology.TRIANGLE_STRIP,
    6: PrimitiveTopology.TRIANGLE_FAN, 14: PrimitiveTopology.PATCH_LIST,
}

_MODE_NUMBERS = {topology: number for number, topology in _PRIMITIVE_MODES.items()}

_INDEX_TYPES = {5123: IndexFormat.UINT16, 5125: IndexFormat.UINT32}


class CullMode(enum.Enum):
    """Which faces a pipeline discards."""

    NONE = 'none'
    FRONT = 'front'
    BACK = 'back'


class FrontFace(enum.Enum):
    """The winding of a front-facing triangle."""

    CCW = 'ccw'
    CW = 'cw'


class PolygonMode(enum.Enum):
    """How the faces of triangles are rasterised: filled, as their edges, or as their vertices.

    A GL-family API sets it as state; ES draws filled faces only and WebGPU takes it from the
    pipeline's topology.
    """

    FILL = 'fill'
    LINE = 'line'
    POINT = 'point'


class LoadOp(enum.Enum):
    """What a render pass does with an attachment's contents at its start.

    ``CLEAR`` writes the clear value, ``LOAD`` keeps what the attachment held and ``DONT_CARE``
    leaves the contents undefined, which tiled GPUs use to skip a copy in.
    """

    CLEAR = 'clear'
    LOAD = 'load'
    DONT_CARE = 'dont-care'


class StoreOp(enum.Enum):
    """What a render pass does with an attachment's contents at its end; ``DISCARD`` leaves them undefined."""

    STORE = 'store'
    DISCARD = 'discard'


class ShaderStage(enum.Enum):
    """One programmable stage of a program."""

    VERTEX = 'vertex'
    FRAGMENT = 'fragment'
    GEOMETRY = 'geometry'
    TESS_CONTROL = 'tess_control'
    TESS_EVALUATION = 'tess_evaluation'
    COMPUTE = 'compute'


class ShaderStages(enum.Flag):
    """A set of shader stages, for the visibility of a binding."""

    VERTEX = enum.auto()
    FRAGMENT = enum.auto()
    GEOMETRY = enum.auto()
    COMPUTE = enum.auto()
    GRAPHICS = VERTEX | FRAGMENT


class BufferUsage(enum.Flag):
    """What a buffer is used for.

    ``PIXEL_PACK`` receives pixels read back from a target, ``PIXEL_UNPACK`` supplies pixels to a
    texture upload and ``TEXEL`` is read by a shader as an array of texels (a texel buffer).
    """

    VERTEX = enum.auto()
    INDEX = enum.auto()
    UNIFORM = enum.auto()
    STORAGE = enum.auto()
    INDIRECT = enum.auto()
    COPY_SRC = enum.auto()
    COPY_DST = enum.auto()
    PIXEL_PACK = enum.auto()
    PIXEL_UNPACK = enum.auto()
    TEXEL = enum.auto()
    TRANSFORM_FEEDBACK = enum.auto()


class BufferHint(enum.Enum):
    """How often a buffer's contents change, which lets a driver place it.

    ``STATIC`` is written once and read many times, ``DYNAMIC`` is rewritten now and then and
    ``STREAM`` is rewritten every frame.  ``READBACK`` is written by the GPU and read by the CPU.
    """

    STATIC = 'static'
    DYNAMIC = 'dynamic'
    STREAM = 'stream'
    READBACK = 'readback'


class TextureUsage(enum.Flag):
    """What a texture is used for."""

    SAMPLED = enum.auto()
    RENDER = enum.auto()
    STORAGE = enum.auto()
    COPY_SRC = enum.auto()
    COPY_DST = enum.auto()


class BindingKind(enum.Enum):
    """What one slot of a bind group holds.

    ``STORAGE`` is a buffer a shader reads and ``STORAGE_READ_WRITE`` one it also writes.
    ``TEXTURE_UNFILTERABLE`` is a texture a shader reads texel by texel, a 32-bit float one.
    """

    UNIFORM = 'uniform'
    STORAGE = 'storage'
    STORAGE_READ_WRITE = 'storage-read-write'
    TEXTURE = 'texture'
    TEXTURE_ARRAY = 'texture-array'
    TEXTURE_3D = 'texture-3d'
    TEXTURE_CUBE = 'texture-cube'
    TEXTURE_CUBE_ARRAY = 'texture-cube-array'
    TEXTURE_UNFILTERABLE = 'texture-unfilterable'
    DEPTH_TEXTURE = 'depth-texture'
    DEPTH_TEXTURE_ARRAY = 'depth-texture-array'
    DEPTH_CUBE_ARRAY = 'depth-cube-array'
    SAMPLER = 'sampler'
    COMPARISON_SAMPLER = 'comparison-sampler'


class UniformType(enum.Enum):
    """The shader types a uniform block field takes."""

    FLOAT = 'float'
    INT = 'int'
    UINT = 'uint'
    BOOL = 'bool'
    VEC2 = 'vec2'
    VEC3 = 'vec3'
    VEC4 = 'vec4'
    IVEC4 = 'ivec4'
    MAT2 = 'mat2'
    MAT3 = 'mat3'
    MAT4 = 'mat4'


# -- uniform blocks ------------------------------------------------------------------------------

#: ``(base alignment, size, array stride)`` of each type in a std140 block: arrays of a scalar or
#: a vector round their element up to 16 bytes, and a matrix is an array of column vectors.
_STD140 = {
    UniformType.FLOAT: (4, 4, 16),
    UniformType.INT: (4, 4, 16),
    UniformType.UINT: (4, 4, 16),
    UniformType.BOOL: (4, 4, 16),
    UniformType.VEC2: (8, 8, 16),
    UniformType.VEC3: (16, 12, 16),
    UniformType.VEC4: (16, 16, 16),
    UniformType.IVEC4: (16, 16, 16),
    UniformType.MAT2: (16, 32, 32),
    UniformType.MAT3: (16, 48, 48),
    UniformType.MAT4: (16, 64, 64),
}


@dataclass(frozen=True)
class UniformStruct:
    """A GLSL ``struct`` as a block member: its ``fields`` in declaration order."""

    fields: tuple[UniformField, ...]

    def __post_init__(self) -> None:
        if not self.fields:
            raise ValueError('a uniform struct has no members')


@dataclass(frozen=True)
class UniformField:
    """One member of a uniform block: its ``name``, its ``type`` and, for an array, its ``count``.

    ``type`` is a :class:`UniformType` or a :class:`UniformStruct`.  A ``count`` above 1 is an
    array.  A ``count`` of 1 is a single value unless ``array`` is true, which makes it a GLSL
    array of one element (``float x[1]``): its elements are 16 bytes apart under std140 and its
    element is named ``x[0]``.
    """

    name: str
    type: UniformType | UniformStruct
    count: int = 1
    array: bool = False

    def __post_init__(self) -> None:
        if self.count < 1:
            raise ValueError('the array count of %r is %d; it is 1 or more' % (self.name, self.count))

    @property
    def is_array(self) -> bool:
        """Whether the member is an array: it has several elements or was declared as one."""
        return self.array or self.count > 1


@dataclass(frozen=True)
class UniformSlot:
    """Where one settable value lies in a block: ``offset`` in bytes, its leaf ``type``, ``count`` and ``stride``.

    ``count`` is 0 for a single value and the length of the array for a whole array; ``stride``
    is the bytes between the elements of an array and 0 for a single value.
    """

    offset: int
    type: UniformType
    count: int
    stride: int


def _round_up(value: int, multiple: int) -> int:
    return -(-value // multiple) * multiple


def _measure(item: UniformField) -> tuple[int, int, int]:
    """``(alignment, size of one element, stride between elements)`` of a field under std140."""
    kind = item.type
    if isinstance(kind, UniformStruct):
        _, size = _struct_offsets(kind)
        size = _round_up(size, 16)
        return 16, size, size
    return _STD140[kind]


def _struct_offsets(struct: UniformStruct) -> tuple[tuple[int, ...], int]:
    """The byte offset of each member of ``struct`` and the unrounded end of its last."""
    offsets = []
    cursor = 0
    for item in struct.fields:
        alignment, size, stride = _measure(item)
        if item.is_array:
            alignment = max(alignment, 16)
            cursor = _round_up(cursor, alignment)
            offsets.append(cursor)
            cursor += stride * item.count
        else:
            cursor = _round_up(cursor, alignment)
            offsets.append(cursor)
            cursor += size
    return tuple(offsets), cursor


_PATH = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?')


@dataclass(frozen=True)
class UniformBlockLayout:
    """Where each field of a uniform block lies, in bytes, under the std140 rules.

    std140 is the layout every API's uniform buffers can be given: a scalar aligns
    to 4 bytes, a two-component vector to 8, three- and four-component vectors to 16;
    an array element or a matrix column takes a multiple of 16; a struct aligns to 16
    and its size is a multiple of 16; the block's size is a multiple of 16.  A struct
    member is named by a path: ``lights[2].position``.
    """

    fields: tuple[UniformField, ...]
    offsets: tuple[int, ...]
    size: int

    @classmethod
    def std140(cls, fields: Sequence[UniformField]) -> UniformBlockLayout:
        """The layout of ``fields`` in order; ``ValueError`` for none, or for a name used twice."""
        if not fields:
            raise ValueError('a uniform block has no fields')
        names = [item.name for item in fields]
        for name in names:
            if names.count(name) > 1:
                raise ValueError('the uniform %r appears twice in the block' % (name,))
        offsets, end = _struct_offsets(UniformStruct(tuple(fields)))
        return cls(tuple(fields), offsets, _round_up(end, 16))

    def _index(self, name: str) -> int:
        for index, item in enumerate(self.fields):
            if item.name == name:
                return index
        raise KeyError(name)

    def offset(self, name: str) -> int:
        """The byte offset of the field ``name``; ``KeyError`` for one the block lacks."""
        return self.offsets[self._index(name)]

    def stride(self, name: str) -> int:
        """The bytes between the elements of the array field ``name``."""
        return _measure(self.fields[self._index(name)])[2]

    def slot(self, path: str) -> UniformSlot:
        """The slot ``path`` names: ``name``, ``name[i]``, ``name[i].member`` and so on.

        ``KeyError`` for a name the block lacks or a struct, which is set by its members, and
        ``IndexError`` for an index past the end of an array.
        """
        members: Sequence[UniformField] = self.fields
        member_offsets: Sequence[int] = self.offsets
        base = 0
        parts = path.split('.')
        for number, part in enumerate(parts):
            found = _PATH.fullmatch(part)
            if found is None:
                raise KeyError(path)
            name, index = found.group(1), found.group(2)
            position = next((i for i, member in enumerate(members) if member.name == name), None)
            if position is None:
                raise KeyError(path)
            item = members[position]
            offset = base + member_offsets[position]
            stride = _measure(item)[2]
            if index is not None:
                if not item.is_array:
                    raise KeyError('%s: %s is not an array' % (path, name))
                if int(index) >= item.count:
                    raise IndexError('%s: the array has %d elements' % (path, item.count))
                offset += int(index) * stride
            last = number == len(parts) - 1
            if isinstance(item.type, UniformStruct):
                if last:
                    raise KeyError('%s is a struct, set by its members' % (path,))
                if item.is_array and index is None:
                    raise KeyError('%s is an array of structs, set by element and member' % (path,))
                members, member_offsets, base = item.type.fields, _struct_offsets(item.type)[0], offset
                continue
            if not last:
                raise KeyError('%s: %s has no members' % (path, name))
            if index is not None or not item.is_array:
                return UniformSlot(offset, item.type, 0, 0)
            return UniformSlot(offset, item.type, item.count, stride)
        raise KeyError(path)


# -- descriptions --------------------------------------------------------------------------------


@dataclass(frozen=True)
class TextureDescription:
    """A texture to make.

    ``dimension`` ``D3`` is a volume of ``depth`` slices and has no layers.  A
    positive ``layers`` makes an array of that many, and with ``cube`` the layers
    are cube maps, six each: six layers are one cube map, and ``array`` makes a
    cube map array of them.  ``mip_levels`` levels are allocated, each half the size
    of the one before.  A texture with ``samples`` above 1 is multisampled and has
    one level.  :attr:`kind` is the sampler type the description makes.
    """

    width: int
    height: int
    format: TextureFormat
    usage: TextureUsage
    dimension: TextureDimension = TextureDimension.D2
    depth: int = 1
    layers: int = 0
    cube: bool = False
    mip_levels: int = 1
    samples: int = 1
    label: str = ''
    array: bool = False

    @property
    def kind(self) -> TextureKind:
        """The sampler type of the texture this describes."""
        if self.dimension is TextureDimension.D3:
            return TextureKind.TEXTURE_3D
        if self.cube:
            return TextureKind.CUBE_ARRAY if self.array or self.layers > 6 else TextureKind.CUBE
        if self.samples > 1:
            return TextureKind.MULTISAMPLE_2D
        return TextureKind.TEXTURE_2D_ARRAY if self.layers else TextureKind.TEXTURE_2D

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1 or self.depth < 1:
            raise ValueError('a texture has a size of 1 or more on each side, not %dx%dx%d'
                             % (self.width, self.height, self.depth))
        if self.dimension is TextureDimension.D3 and self.layers:
            raise ValueError('a 3D texture has depth and no layers; got %d layers' % (self.layers,))
        if self.dimension is TextureDimension.D2 and self.depth != 1:
            raise ValueError('only a 3D texture has a depth; got %d' % (self.depth,))
        if self.cube and (self.layers < 6 or self.layers % 6):
            raise ValueError('a cube map array has layers in sixes, not %d' % (self.layers,))
        if self.samples > 1 and self.mip_levels != 1:
            raise ValueError('a multisampled texture has one mip level, not %d' % (self.mip_levels,))
        if self.samples < 1:
            raise ValueError('a texture has 1 or more samples, not %d' % (self.samples,))
        longest = max(self.width, self.height, self.depth)
        if not 1 <= self.mip_levels <= longest.bit_length():
            raise ValueError('a %d-texel texture has 1 to %d mip levels, not %d'
                             % (longest, longest.bit_length(), self.mip_levels))


@dataclass(frozen=True)
class SamplerDescription:
    """How a shader reads a texture.

    ``compare`` makes a comparison sampler for a depth texture: the lookup is 1 where the
    comparison passes and 0 where it does not, filtered between texels.  ``mip_levels``
    limits the levels read, so 1 reads the base level alone, and None reads all of them.
    ``border_color`` is the RGBA a ``CLAMP_TO_BORDER`` wrap reads outside the texture; None leaves
    the API's transparent black.
    """

    mag_filter: FilterMode = FilterMode.LINEAR
    min_filter: FilterMode = FilterMode.LINEAR
    mipmap: MipmapMode = MipmapMode.NONE
    wrap_s: WrapMode = WrapMode.REPEAT
    wrap_t: WrapMode = WrapMode.REPEAT
    wrap_r: WrapMode = WrapMode.REPEAT
    compare: Optional[CompareFunction] = None
    max_anisotropy: int = 1
    mip_levels: Optional[int] = None
    border_color: Optional[tuple[float, float, float, float]] = None

    def __post_init__(self) -> None:
        if self.max_anisotropy < 1:
            raise ValueError('the anisotropy is 1 or more, not %d' % (self.max_anisotropy,))


@dataclass(frozen=True)
class VertexAttribute:
    """One vertex input: its ``format``, its byte ``offset`` in the vertex and its shader ``location``."""

    format: VertexFormat
    offset: int
    location: int


@dataclass(frozen=True)
class VertexLayout:
    """One vertex buffer's layout: the bytes between entries and the attributes in each."""

    stride: int
    attributes: tuple[VertexAttribute, ...]
    step: VertexStep = VertexStep.VERTEX

    def __post_init__(self) -> None:
        locations = [attribute.location for attribute in self.attributes]
        if len(set(locations)) != len(locations):
            raise ValueError('two attributes of one vertex buffer share a location: %s' % (locations,))
        for attribute in self.attributes:
            if attribute.offset + attribute.format.size > self.stride:
                raise ValueError(
                    'the attribute at location %d ends at byte %d, past the stride of %d'
                    % (attribute.location, attribute.offset + attribute.format.size, self.stride))


@dataclass(frozen=True)
class BlendState:
    """How a fragment combines with the pixel under it.

    The alpha channel has its own factors and operation; their defaults keep the
    destination's alpha under the source's.
    """

    source: BlendFactor
    destination: BlendFactor
    operation: BlendOperation = BlendOperation.ADD
    alpha_source: BlendFactor = BlendFactor.ONE
    alpha_destination: BlendFactor = BlendFactor.ONE_MINUS_SRC_ALPHA
    alpha_operation: BlendOperation = BlendOperation.ADD

    @classmethod
    def alpha_over(cls) -> BlendState:
        """Straight alpha over what is there: ``src * a + dst * (1 - a)``."""
        return cls(BlendFactor.SRC_ALPHA, BlendFactor.ONE_MINUS_SRC_ALPHA)

    @classmethod
    def same(cls, source: BlendFactor, destination: BlendFactor,
             operation: BlendOperation = BlendOperation.ADD) -> BlendState:
        """``source`` and ``destination`` for the alpha channel as well as the colour, as ``glBlendFunc`` sets them."""
        return cls(source, destination, operation, source, destination, operation)


@dataclass(frozen=True)
class DepthState:
    """Depth testing: whether the pass writes depth, and the comparison that passes.

    ``bias`` is added to every fragment's depth as that many smallest steps of the format, plus
    ``slope_bias`` times the polygon's depth slope.
    """

    write: bool = True
    compare: CompareFunction = CompareFunction.LESS
    bias: float = 0
    slope_bias: float = 0.0


@dataclass(frozen=True)
class ShaderStageSource:
    """The source of one stage: its ``text`` in the language the device takes, and its ``entry`` point.

    GLSL stages are separate texts whose entry is ``main``.  A WGSL module holds every stage in one
    text and each stage names its entry point.
    """

    stage: ShaderStage
    text: str
    entry: str = 'main'


@dataclass(frozen=True)
class ProgramDescription:
    """The stages of one program: vertex with optional tessellation, geometry and fragment, or compute alone."""

    stages: tuple[ShaderStageSource, ...]
    label: str = ''

    def __post_init__(self) -> None:
        kinds = [item.stage for item in self.stages]
        for kind in kinds:
            if kinds.count(kind) > 1:
                raise ValueError('the %s stage appears twice in the program' % (kind.value,))
        if ShaderStage.COMPUTE in kinds:
            if len(kinds) > 1:
                raise ValueError('a compute program has the compute stage alone')
        elif self.stages and ShaderStage.VERTEX not in kinds:
            raise ValueError('a graphics program has a vertex stage')

    def stage(self, kind: ShaderStage) -> Optional[ShaderStageSource]:
        """The source of stage ``kind``, or None where the program has none."""
        for item in self.stages:
            if item.stage is kind:
                return item
        return None


@dataclass(frozen=True)
class SourceProgram:
    """A program that is its sources: the :class:`Program` of a device that compiles when it makes a pipeline.

    WebGPU compiles a module for each distinct source text when a pipeline names it, so its
    program holds the text and the entry points and nothing more.  :meth:`of` makes one from a
    text that holds every entry point.
    """

    description: ProgramDescription

    @classmethod
    def of(cls, text: str, vertex: Optional[str] = None, fragment: Optional[str] = None,
           compute: Optional[str] = None, label: str = '') -> SourceProgram:
        """The program of ``text``, whose entry points are named for the stages it has: ``vertex`` and ``fragment`` for a draw, ``compute`` for a dispatch.

        ``label`` names the text in a compile error.  ``ValueError`` where the stages are not a program (see :class:`ProgramDescription`).
        """
        stages = [(ShaderStage.VERTEX, vertex), (ShaderStage.FRAGMENT, fragment), (ShaderStage.COMPUTE, compute)]
        return cls(ProgramDescription(
            tuple(ShaderStageSource(stage, text, entry) for stage, entry in stages if entry is not None), label))


@dataclass(frozen=True)
class BindingLayout:
    """One slot of a bind group a pipeline reads.

    A ``dynamic`` buffer binding takes an offset at each draw, so one buffer holds every draw's block.
    """

    index: int
    kind: BindingKind
    visibility: ShaderStages
    dynamic: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.kind, BindingKind):
            raise TypeError('a binding kind is a BindingKind, not %r' % (self.kind,))
        if not isinstance(self.visibility, ShaderStages):
            raise TypeError('binding visibility is a set of ShaderStages, not %r' % (self.visibility,))


@dataclass(frozen=True)
class PipelineDescription:
    """Everything a draw fixes before it starts: program, vertex inputs, state, target formats.

    ``bind_groups`` declares each group's slots in group order.  ``color_formats`` and
    ``depth_format`` are the formats of the render pass the pipeline is used in; a pipeline with no
    colour formats writes depth alone, and a ``depth_format`` of None is a pass with no depth buffer.
    ``blend`` applies to every colour target.  ``constants`` are the values of the shader's pipeline-overridable
    constants (WGSL ``override``) by name, which the stages are compiled with, so a branch on one that is not
    taken costs the draw nothing.
    """

    program: Program
    vertex_layouts: Sequence[VertexLayout] = ()
    bind_groups: Sequence[Sequence[BindingLayout]] = ()
    topology: PrimitiveTopology = PrimitiveTopology.TRIANGLE_LIST
    cull: CullMode = CullMode.NONE
    front_face: FrontFace = FrontFace.CCW
    blend: Optional[BlendState] = None
    depth: Optional[DepthState] = None
    color_formats: tuple[TextureFormat, ...] = (TextureFormat.RGBA8_UNORM,)
    depth_format: Optional[TextureFormat] = None
    samples: int = 1
    constants: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for colour in self.color_formats:
            if colour.is_depth:
                raise ValueError('%s is a depth format, not a colour format' % (colour.value,))
        if self.depth_format is not None and not self.depth_format.is_depth:
            raise ValueError('%s is not a depth format' % (self.depth_format.value,))
        if self.depth is not None and self.depth_format is None:
            raise ValueError('a depth test needs a depth_format')
        if not self.color_formats and self.depth_format is None:
            raise ValueError('a pipeline writes a target: a colour format, a depth format, or both')


@dataclass(frozen=True)
class ComputePipelineDescription:
    """A compute shader's pipeline: its ``program`` (a compute stage alone) and the slots of each bind group.

    ``constants`` are the values of the shader's pipeline-overridable constants (WGSL ``override``), by name.
    """

    program: Program
    bind_groups: Sequence[Sequence[BindingLayout]] = ()
    constants: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.program.description.stage(ShaderStage.COMPUTE) is None:
            raise ValueError('a compute pipeline needs a program with a compute stage')


class Attachment(Protocol):
    """What a pass draws into, a :class:`Texture` or a :class:`Renderbuffer`: the size is what every one has."""

    width: int
    height: int


#: The ``layer`` of a :class:`TextureTarget` that attaches every layer of an array at once.
ALL_LAYERS = -1


@dataclass(frozen=True)
class TextureTarget:
    """One level of one layer of a texture or renderbuffer, which a pass draws into or a read takes texels from.

    ``layer`` is :data:`ALL_LAYERS` for a target of every layer of an array, which a clear takes in one
    operation. The GL family makes it where the API has ``glFramebufferTexture`` (the
    ``framebuffer_texture`` feature) and raises :class:`DeviceUnavailable` otherwise.
    """

    texture: Attachment
    level: int = 0
    layer: int = 0

    @property
    def size(self) -> tuple[int, int]:
        """The ``(width, height)`` of the level in texels."""
        return (max(self.texture.width >> self.level, 1), max(self.texture.height >> self.level, 1))


@dataclass(frozen=True)
class ColorAttachment:
    """A colour target of a render pass and what the pass does with it."""

    target: TextureTarget
    load: LoadOp = LoadOp.CLEAR
    store: StoreOp = StoreOp.STORE
    clear: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)


@dataclass(frozen=True)
class DepthAttachment:
    """The depth target of a render pass and what the pass does with it."""

    target: TextureTarget
    load: LoadOp = LoadOp.CLEAR
    store: StoreOp = StoreOp.STORE
    clear: float = 1.0


@dataclass(frozen=True)
class ColorOps:
    """What a pass does with one colour attachment of the target it begins: the ops of a :class:`ColorAttachment`.

    ``clear`` is the RGBA a ``CLEAR`` load writes.  ``DONT_CARE`` as the load leaves the contents
    undefined and ``DISCARD`` as the store leaves them undefined after the pass.
    """

    load: LoadOp = LoadOp.CLEAR
    store: StoreOp = StoreOp.STORE
    clear: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)


@dataclass(frozen=True)
class DepthOps:
    """What a pass does with the depth attachment of the target it begins: the ops of a :class:`DepthAttachment`.

    ``clear`` is the depth a ``CLEAR`` load writes, and ``stencil_clear`` is the stencil value written
    with it where the attachment's format has stencil; None leaves the stencil as it is.  With ``read_only`` the
    pass tests against the depth it holds and writes none, and may sample the same texture; only the WebGPU
    backend has the mode, where it takes the place of a copy of the depth.
    """

    load: LoadOp = LoadOp.CLEAR
    store: StoreOp = StoreOp.STORE
    clear: float = 1.0
    stencil_clear: Optional[int] = None
    read_only: bool = False


@dataclass(frozen=True)
class RenderPassDescription:
    """The targets of a render pass, colour in the order a fragment shader writes them."""

    colors: Sequence[ColorAttachment] = ()
    depth: Optional[DepthAttachment] = None
    label: str = ''

    def __post_init__(self) -> None:
        if not self.colors and self.depth is None:
            raise ValueError('a render pass has at least one attachment')


@dataclass(frozen=True)
class BufferBinding:
    """A buffer in slot ``index`` of a bind group; ``size`` is the bytes a draw reads, all of it where None."""

    index: int
    buffer: Buffer
    size: Optional[int] = None


@dataclass(frozen=True)
class TextureBinding:
    """A texture in slot ``index`` of a bind group; ``levels`` is ``(first, count)`` of the mips shown, all where None."""

    index: int
    texture: Texture
    levels: Optional[tuple[int, int]] = None


@dataclass(frozen=True)
class SamplerBinding:
    """A sampler in slot ``index`` of a bind group."""

    index: int
    sampler: Sampler


@dataclass(frozen=True)
class SurfaceCapabilities:
    """What a surface can be configured with: its texture ``formats`` and the ``present_modes`` it offers."""

    formats: tuple[TextureFormat, ...]
    present_modes: tuple[str, ...]


# -- resources -----------------------------------------------------------------------------------


class Buffer(Protocol):
    """A block of device memory."""

    size: int

    def write(self, data: Any, offset: int = 0) -> None:
        """Copy ``data``, an array or bytes, into the buffer at byte ``offset``."""

    def read(self, offset: int = 0, size: Optional[int] = None) -> bytes:
        """``size`` bytes from ``offset``, to the end where ``size`` is None; waits for the GPU to finish writing them."""

    def delete(self) -> None:
        """Free the buffer's memory; calling it again does nothing."""


class Texture(Protocol):
    """A device image."""

    width: int
    height: int
    format: TextureFormat
    #: The array layers, 0 for a plain 2D texture.
    layers: int
    cube: bool
    mip_levels: int
    depth: int
    samples: int

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        """Copy a ``(height, width, channels)`` array into mip ``level`` of ``layer``, its first texel at ``(x, y)``.

        ``ValueError`` where the array does not fit the level or the format, or the level or layer
        does not exist.
        """

    def read(self, level: int = 0, layer: Optional[int] = None, floats: bool = True) -> np.ndarray:
        """Mip ``level`` of ``layer`` as a ``(height, width, 4)`` array of RGBA, first stored row first.

        A format with fewer channels reads as (red, 0, 0, 1) for one and (red, green, 0, 1) for two.
        ``floats`` returns float32, where an 8-bit format is its byte over 255.
        """

    def delete(self) -> None:
        """Free the texture's memory; calling it again does nothing."""


class Renderbuffer(Protocol):
    """Storage a pass draws into that no shader samples: a depth buffer, or colour that is only read back or blitted.

    It answers the shape of a :class:`Texture`, so a :class:`TextureTarget` takes either.  A backend
    where every attachment is a texture makes a texture with the ``RENDER`` usage alone.
    """

    width: int
    height: int
    format: TextureFormat
    samples: int
    layers: int
    mip_levels: int
    cube: bool
    depth: int

    def delete(self) -> None:
        """Free the storage; calling it again does nothing."""


class Sampler(Protocol):
    """How a shader reads a texture; made from a :class:`SamplerDescription`."""

    description: SamplerDescription


class Program(Protocol):
    """Compiled shader stages; made from a :class:`ProgramDescription` and shared by any pipelines."""

    @property
    def description(self) -> ProgramDescription:
        """The stages the program was made from."""


class Pipeline(Protocol):
    """A program and the fixed-function state it draws with; immutable once made."""

    description: PipelineDescription


class BindGroup(Protocol):
    """The resources one group of a pipeline reads."""


class Readback(Protocol):
    """Texels a frame copies out of textures, read once the GPU has finished the frame.

    The CPU does not wait for the GPU until :meth:`result` is called, so a caller polls
    :meth:`ready` on later frames, or asks for the result at once where it must have it.
    """

    def ready(self) -> bool:
        """Whether :meth:`result` returns without waiting for the GPU."""

    def result(self) -> list[np.ndarray]:
        """For each read, a ``(points, channels)`` array of its texels, waiting if need be.

        8-bit formats read as ``uint8``, float formats as ``float32`` and 32-bit integer formats as
        ``uint32``.  Asked for once.
        """

    def release(self) -> None:
        """Give the staging memory back without reading it; safe after :meth:`result`."""


# -- commands ------------------------------------------------------------------------------------


class RenderPassEncoder(Protocol):
    """The commands of one render pass."""

    def set_pipeline(self, pipeline: Pipeline) -> None:
        """Draw with ``pipeline`` from here."""

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        """Give group ``index`` of the pipeline ``group``.

        ``offsets`` are byte offsets into the group's dynamic buffers in slot order, each a multiple of
        :attr:`Device.uniform_alignment`.
        """

    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        """Read vertex buffer ``slot`` from ``buffer``."""

    def set_index_buffer(self, buffer: Buffer, format: IndexFormat = IndexFormat.UINT32) -> None:
        """Read indices of ``format`` from ``buffer``."""

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space to this rectangle of the target, in texels, origin at the lower left."""

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        """Discard fragments outside this rectangle, in texels, origin at the lower left."""

    def draw(self, vertex_count: int, instance_count: int = 1, first_vertex: int = 0,
             first_instance: int = 0) -> None:
        """Draw ``vertex_count`` vertices from ``first_vertex``, ``instance_count`` times.

        A shader's instance index starts at ``first_instance``.
        """

    def draw_indexed(self, index_count: int, instance_count: int = 1, first_index: int = 0,
                     base_vertex: int = 0, first_instance: int = 0) -> None:
        """Draw ``index_count`` indices of the bound index buffer from ``first_index``.

        ``base_vertex`` is added to each index before it reads a vertex.  Needs the ``base_vertex``
        capability where it is not 0.
        """

    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        """Draw with the arguments held in ``buffer`` at byte ``offset``.  Needs the ``indirect_draw`` capability."""


class ComputePassEncoder(Protocol):
    """The commands of one compute pass.  Needs the ``compute`` capability."""

    def set_pipeline(self, pipeline: Pipeline) -> None:
        """Dispatch with ``pipeline`` from here."""

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        """Give group ``index`` of the pipeline ``group``."""

    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        """Run ``x * y * z`` workgroups."""


class Frame(Protocol):
    """The commands recorded for one submission."""

    def render_pass(self, description: RenderPassDescription) -> AbstractContextManager[RenderPassEncoder]:
        """A pass drawing into the description's attachments; the pass ends with the ``with`` block."""

    def compute_pass(self) -> AbstractContextManager[ComputePassEncoder]:
        """A compute pass; ends with the ``with`` block."""

    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        """Copy single texels out of textures, after the passes recorded so far.

        Each read is a texture and the ``(x, y)`` texels of its level 0, first row at the top.  The
        texels are inside the texture, its format is one with a texel size and it is a copy source.
        Nothing is read until the frame is submitted.
        """


class Surface(Protocol):
    """Where a window's frames are presented: a texture to draw into for each frame, and a swap.

    A surface is configured with a format, a size and a present mode (``fifo`` waits for the display's
    refresh, ``mailbox`` presents the newest frame at the refresh, ``immediate`` presents at once), asked
    for the texture of the next frame, and told to present it.
    """

    def capabilities(self) -> SurfaceCapabilities:
        """The formats and present modes this surface supports."""

    def configure(self, format: TextureFormat, size: tuple[int, int], present_mode: str) -> None:
        """Make the textures the surface hands out ``format``, ``size`` texels, presented in ``present_mode``."""

    def acquire(self) -> Texture:
        """The texture of the next frame, a render target; :class:`SurfaceLost` where there is none."""

    def present(self) -> None:
        """Show the texture last acquired."""

    def close(self) -> None:
        """Let the surface go."""


class Device(Protocol):
    """A graphics device: makes resources, records frames, submits them.

    A caller can rely on :attr:`capabilities` naming every optional feature the device has, on a
    description that the device cannot honour failing with ``ValueError`` or
    :class:`DeviceUnavailable` when it is made, and on a closed device raising :class:`DeviceClosed`.
    """

    #: The API this device is: ``'gl'``, ``'gles'`` or ``'webgpu'``.
    api: str
    #: A line naming the adapter, for a log.
    description: str
    #: Whether the adapter is a CPU rasteriser.
    software: bool
    capabilities: RenderCapabilities
    #: The multiple a dynamic uniform offset has to be.
    uniform_alignment: int
    #: The most bytes of one storage buffer a bind group can show a shader.
    storage_limit: int

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None) -> Buffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``."""

    def create_texture(self, description: TextureDescription) -> Texture:
        """A texture of the described shape; each mip level is written with :meth:`Texture.write`."""

    def create_sampler(self, description: SamplerDescription) -> Sampler:
        """A sampler."""

    def create_program(self, description: ProgramDescription) -> Program:
        """Compile and link the stages; the error names the stage and carries the compiler's log."""

    def create_pipeline(self, description: PipelineDescription) -> Pipeline:
        """A pipeline from the description."""

    def create_bind_group(self, pipeline: Pipeline, index: int,
                          entries: Sequence[BufferBinding | TextureBinding | SamplerBinding]) -> BindGroup:
        """Group ``index`` of ``pipeline`` filled with ``entries``."""

    def begin_frame(self) -> Frame:
        """Start recording commands."""

    def submit(self, frame: Frame) -> None:
        """Run what ``frame`` recorded."""

    def read_texture(self, target: TextureTarget,
                     region: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
        """The level ``target`` names as a ``(height, width, channels)`` array, top row first.

        ``region`` is ``(x, y, width, height)`` of the level, the whole level where it is None.
        8-bit formats read as ``uint8``, float formats as ``float32`` and 32-bit integer formats as ``uint32``.
        """

    def read_buffer(self, buffer: Buffer, offset: int = 0, size: Optional[int] = None) -> bytes:
        """``size`` bytes of ``buffer`` from ``offset``, to the end where ``size`` is None.

        Waits for the GPU to finish writing them; ``ValueError`` where the range leaves the buffer.
        """

    def close(self) -> None:
        """Release the device; later use raises :class:`DeviceClosed`."""
