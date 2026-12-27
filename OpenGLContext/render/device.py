"""The render device interface: what the engine asks of a graphics API.

Desktop OpenGL, OpenGL ES, WebGPU and the explicit APIs (Vulkan, Metal,
Direct3D 12) draw with the same kinds of object.  A device makes buffers,
textures, samplers, programs and pipelines.  A pipeline fixes the program and
every piece of fixed-function state before a draw.  A bind group hands a
pipeline its resources.  A frame records render passes, each of which names
what it draws into and what happens to the target before and after.

This module is those objects as enums, frozen dataclasses and abstract
classes.  It imports no graphics API and names no API constant: formats,
filters, wrap modes, blend factors, topologies and compare functions are the
enums below, and a backend maps each member to its own value.  The members'
string values follow WebGPU's spellings.  :class:`Device` and the classes it
makes (:class:`Buffer`, :class:`Texture`, :class:`Frame` and the rest) are what
a device-driven backend implements: ``OpenGLContext.renderapi.webgpu`` is the
WebGPU one.  The GL family draws through the call-driven protocols of
``OpenGLContext.render`` and shares this module's enums and descriptions.

Descriptions validate themselves when they are made, so a request no backend
could honour fails where it is written and not inside a driver.  An abstract
class states what a caller can rely on; how the object is stored is the
backend's.
"""
from __future__ import annotations

import abc
import enum
import re
import weakref
from collections.abc import Callable, Hashable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, Protocol, TypeVar, Union

import numpy as np

if TYPE_CHECKING:
    from OpenGLContext.render.framelist import FramePass

__all__ = [
    'ALL_LAYERS', 'APIUnavailable', 'AccelerationBinding', 'Attachment', 'BindGroup', 'BindingKind', 'BindingLayout', 'BlendFactor', 'BlendOperation', 'BlendState',
    'Buffer', 'BufferBinding', 'BufferHint', 'BufferUsage', 'ColorAttachment', 'ColorOps', 'CompareFunction',
    'ComputePassEncoder', 'ComputePipelineDescription', 'CullMode', 'DepthAttachment', 'DepthOps', 'DepthState', 'Device', 'DeviceClosed',
    'DeviceUnavailable', 'FilterMode', 'Frame', 'FrontFace', 'GpuTimer', 'IndexFormat', 'JoinedRayGeometry', 'LoadOp',
    'MESH_ROW_WIDTH', 'MeshDraw', 'MeshPlan', 'MeshSet', 'MipmapMode', 'Pipeline', 'PipelineDescription', 'PolygonMode', 'PosedRayGeometry', 'PrimitiveTopology', 'Program',
    'ProgramDescription', 'RayBlock', 'RayColumns', 'RayGeometry', 'RayPlacement', 'RayScene', 'Readback', 'Renderbuffer', 'RenderPassDescription', 'RenderPassEncoder', 'RUN_ROW_WIDTH', 'Sampler',
    'SamplerBinding', 'SamplerDescription', 'ShaderStage', 'ShaderStageSource', 'ShaderStages', 'SourceProgram',
    'StoreOp', 'Surface', 'SurfaceCapabilities', 'SurfaceLost', 'SurfaceOccluded', 'Swizzle', 'TargetIncomplete', 'Texture', 'TextureBinding',
    'TextureDescription', 'TextureDimension', 'TextureFormat', 'TextureKind', 'TextureTableBinding', 'TextureTarget', 'TextureUsage',
    'UniformBlockLayout', 'UniformField', 'UniformSlot', 'UniformStruct', 'UniformType', 'VertexAttribute', 'VertexFormat',
    'VertexLayout', 'VertexStep', 'WrapMode',
]


class APIUnavailable(RuntimeError):
    """A graphics API cannot be used on this machine.

    The base of every error that says so: the API's binding or package will not
    import (:class:`DeviceUnavailable`), no adapter or driver gives it a device
    (:class:`DeviceUnavailable`), or no window system that is installed makes its
    contexts (:class:`~OpenGLContext.windowsystem.WindowSystemUnavailable`).  A
    program that prefers one API and accepts another catches this one class.
    """


class DeviceUnavailable(APIUnavailable):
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
    ``STORAGE_TEXTURE`` is a texture of :attr:`TextureUsage.STORAGE`, given as a :class:`TextureBinding`, that a compute
    shader writes texel by texel; the shader declares the texture's format.  A Vulkan device binds one, a WebGPU device
    does not.
    """

    UNIFORM = 'uniform'
    STORAGE = 'storage'
    STORAGE_READ_WRITE = 'storage-read-write'
    STORAGE_TEXTURE = 'storage-texture'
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
    #: A :class:`RayScene`, which shaders trace rays against.
    ACCELERATION_STRUCTURE = 'acceleration-structure'
    #: An array of 2D colour textures a shader picks from by an index, filled by a :class:`TextureTableBinding`.
    TEXTURE_TABLE = 'texture-table'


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
    #: The blend colour the ``CONSTANT`` factors read, None where no factor reads one.
    constant: Optional[tuple[float, float, float, float]] = None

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
    text, and a SPIR-V module every stage in one ``spirv``, which a stage given as SPIR-V has in place
    of text; each stage names its entry point.
    """

    stage: ShaderStage
    text: str
    entry: str = 'main'
    spirv: bytes = b''


@dataclass(frozen=True)
class ProgramDescription:
    """The stages of one program: vertex with optional tessellation, geometry and fragment, or compute alone."""

    stages: tuple[ShaderStageSource, ...]
    label: str = ''
    #: ``(name, id, type)`` of each constant the stages take by number (:mod:`~OpenGLContext.render.slang`);
    #: empty where the source names its constants itself.
    constant_ids: tuple[tuple[str, int, str], ...] = ()

    def numbered(self, constants: Mapping[str, float]) -> list[tuple[int, float, str]]:
        """``(id, value, type)`` of each of ``constants``; ``ValueError`` naming one the program has not."""
        known = {name: (number, kind) for name, number, kind in self.constant_ids}
        missing = sorted(set(constants) - set(known))
        if missing:
            raise ValueError('the program %s has no constant %s' % (self.label, ', '.join(missing)))
        return [(known[name][0], value, known[name][1]) for name, value in sorted(constants.items())]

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
    def of(cls, text: Union[str, bytes], vertex: Optional[str] = None, fragment: Optional[str] = None,
           compute: Optional[str] = None, label: str = '',
           constant_ids: tuple[tuple[str, int, str], ...] = ()) -> SourceProgram:
        """The program of ``text``, whose entry points are named for the stages it has: ``vertex`` and ``fragment`` for a draw, ``compute`` for a dispatch.

        ``label`` names the text in a compile error.  ``ValueError`` where the stages are not a program (see :class:`ProgramDescription`).
        """
        stages = [(ShaderStage.VERTEX, vertex), (ShaderStage.FRAGMENT, fragment), (ShaderStage.COMPUTE, compute)]
        return cls(ProgramDescription(
            tuple(ShaderStageSource(stage, '', entry, text) if isinstance(text, bytes) else ShaderStageSource(stage, text, entry)
                  for stage, entry in stages if entry is not None), label, constant_ids))


@dataclass(frozen=True)
class BindingLayout:
    """One slot of a bind group a pipeline reads.

    A ``dynamic`` buffer binding takes an offset at each draw, so one buffer holds every draw's block.
    ``count`` is how many textures a ``TEXTURE_TABLE`` slot holds, at most the device's
    :attr:`~Device.texture_table_size`; every other slot holds one thing.
    """

    index: int
    kind: BindingKind
    visibility: ShaderStages
    dynamic: bool = False
    count: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.kind, BindingKind):
            raise TypeError('a binding kind is a BindingKind, not %r' % (self.kind,))
        if not isinstance(self.visibility, ShaderStages):
            raise TypeError('binding visibility is a set of ShaderStages, not %r' % (self.visibility,))
        if self.count < 1 or (self.count > 1 and self.kind is not BindingKind.TEXTURE_TABLE):
            raise ValueError('a %s slot holds one thing and a texture table one or more, not %d' % (self.kind.value, self.count))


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


@dataclass(frozen=True, eq=False)
class RayGeometry:
    """Triangles rays can meet: ``(N, 3)`` positions and ``(T, 3)`` indices, in their own frame.

    A device builds what it traces them with once, and keeps it while this object is.
    """

    positions: np.ndarray
    indices: np.ndarray

    def __post_init__(self) -> None:
        object.__setattr__(self, 'positions', np.ascontiguousarray(self.positions, dtype=np.float32).reshape(-1, 3))
        object.__setattr__(self, 'indices', np.ascontiguousarray(self.indices, dtype=np.uint32).reshape(-1, 3))
        if not len(self.indices):
            raise ValueError('a geometry has at least one triangle')
        if int(self.indices.max()) >= len(self.positions):
            raise ValueError('an index of the geometry names no position')


@dataclass(frozen=True, eq=False)
class PosedRayGeometry(RayGeometry):
    """Triangles whose positions the device writes: ``indices`` into the positions of three floats that ``vertices`` holds from position ``first``.

    ``vertices`` is a buffer of :meth:`RayScene.posed_buffer`, which a compute pass writes (a skinned figure's pose); ``positions`` are
    the positions at rest, which say how many there are.  A scene builds the structure of the geometry from what the buffer holds when it is
    first placed, and :meth:`RayScene.refit` makes it again over what the buffer holds then.
    """

    vertices: Buffer = field(kw_only=True)
    first: int = field(default=0, kw_only=True)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.first < 0:
            raise ValueError('the first position of a posed geometry is at least 0, not %d' % (self.first,))
        held = self.vertices.size // 12
        if self.first + len(self.positions) > held:
            raise ValueError('a buffer that holds %d positions has none past %d for %d from %d' % (held, held - 1, len(self.positions), self.first))


class JoinedRayGeometry:
    """Two :class:`RayGeometry` or more, in one frame, that a device builds one structure over and one placement places.

    Rays meet it faster than the same parts placed one by one where the parts overlap.  A shader tells which part a ray met by the
    geometry index of the hit, the part's place in ``parts``; the primitive index counts the triangles of that part.
    """

    __slots__ = ('parts', '__weakref__')

    def __init__(self, parts: Sequence[RayGeometry]) -> None:
        found = tuple(parts)
        if len(found) < 2:
            raise ValueError('a joined geometry has two parts or more')
        if any(isinstance(part, PosedRayGeometry) for part in found):
            raise ValueError('a posed geometry is placed by itself')
        self.parts = found


@dataclass(frozen=True, eq=False)
class RayPlacement:
    """A :class:`RayGeometry` or :class:`JoinedRayGeometry` placed in the world by the row-vector 4x4 ``transform``.

    ``data`` (24 bits) is what a shader reads of the placement a ray hits. ``mask`` (8 bits) says which rays meet it:
    those whose own mask shares a bit with it.  A ``masked`` placement is not opaque: a ray query offers each of its triangles
    as a candidate, which the shader commits or passes over (an alpha-tested leaf card); any other placement is opaque and its
    triangles commit as they are met.
    """

    geometry: RayGeometry | JoinedRayGeometry
    transform: np.ndarray
    data: int = 0
    mask: int = 0xFF
    masked: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.data < 1 << 24:
            raise ValueError('the data of a placement is 24 bits, not %d' % (self.data,))
        if not 0 <= self.mask <= 0xFF:
            raise ValueError('the mask of a placement is 8 bits, not %d' % (self.mask,))


class RayBlock:
    """Placements that a scene keeps what it made of while it is given the same block again.

    A caller whose scene is mostly placements that do not change from frame to frame makes one block of them, and gives it to
    :meth:`RayScene.set` beside the few that do.  Where some of them arrive or leave, :meth:`extended` makes the block that follows
    from this one, and a scene that holds what it made of this one makes only what arrived.
    """

    __slots__ = ('added', 'parent', 'placements', 'removed', '__weakref__')

    def __init__(self, placements: Sequence['RayPlacement']) -> None:
        self.placements = tuple(placements)
        #: The block this one was extended from, held weakly, and the placements it adds to that block's and takes from them; None and empty for a
        #: block made whole.
        self.parent: Optional[weakref.ref[RayBlock]] = None
        self.added: tuple[RayPlacement, ...] = ()
        self.removed: tuple[RayPlacement, ...] = ()

    def __len__(self) -> int:
        return len(self.placements)

    def extended(self, added: Sequence['RayPlacement'], removed: Sequence['RayPlacement']) -> 'RayBlock':
        """The block of this block's placements but ``removed``, with ``added`` after them.

        ``removed`` are placements of this block, by identity; ``ValueError`` where one is not.
        """
        held = dict.fromkeys(self.placements)
        for each in removed:
            if each not in held:
                raise ValueError('a placement removed from a block is one of its placements')
            del held[each]
        made = RayBlock([*held, *added])
        made.parent, made.added, made.removed = weakref.ref(self), tuple(added), tuple(removed)
        return made


class RayColumns:
    """Placements whose geometry, mask and data stay while their places are written in place, one 4x4 row-vector transform each.

    A caller whose scene holds placements that move every frame (a swaying tree, a car) makes one set of columns for as long as the placements
    stay as they are and writes the places of the frame with :meth:`place`, which names whether any differs from the places it holds.  A scene
    given the columns by :meth:`RayScene.set` writes the instance records of the placements from the arrays, with no object made for any of them.
    """

    __slots__ = ('data', 'geometries', 'masked', 'masks', 'transforms', 'version', '__weakref__')

    def __init__(self, geometries: Sequence['RayGeometry | JoinedRayGeometry'], masks: Sequence[int] | np.ndarray, data: Sequence[int] | np.ndarray,
                 masked: Sequence[bool] | np.ndarray | None = None) -> None:
        count = len(geometries)
        if len(masks) != count or len(data) != count or (masked is not None and len(masked) != count):
            raise ValueError('every placement has one geometry, one mask, one datum and one masked flag')
        self.geometries = tuple(geometries)
        self.masks = np.asarray(masks, dtype=np.int64)
        self.data = np.asarray(data, dtype=np.int64)
        if count and (self.data.min() < 0 or self.data.max() >= 1 << 24):
            raise ValueError('the data of a placement is 24 bits')
        if count and (self.masks.min() < 0 or self.masks.max() > 0xFF):
            raise ValueError('the mask of a placement is 8 bits')
        self.masked = np.zeros(count, dtype=bool) if masked is None else np.asarray(masked, dtype=bool)
        #: The places written last, ``(n, 4, 4)`` float32 (each one the identity before it is written), and how many writes changed them.
        self.transforms = np.tile(np.eye(4, dtype=np.float32), (count, 1, 1))
        self.version = 0

    def __len__(self) -> int:
        return len(self.geometries)

    def place(self, transforms: np.ndarray) -> bool:
        """Write the places of the placements, ``(n, 4, 4)``; True where any differs from the places held."""
        found = np.asarray(transforms, dtype=np.float32).reshape(-1, 4, 4)
        if found.shape != self.transforms.shape:
            raise ValueError('there are %d placements and %d places' % (len(self), len(found)))
        if np.array_equal(found, self.transforms):
            return False
        self.transforms[...] = found
        self.version += 1
        return True


class RayScene(abc.ABC):
    """Geometry placed in the world, which shaders trace rays against through an :class:`AccelerationBinding`."""

    #: The seconds one :meth:`set` may spend making the structures of geometry that has none yet, counted from the first it makes; None for no limit.  A placement whose
    #: structure is not made in time is left out of the scene and counted in :attr:`pending`, and a later :meth:`set` makes it.
    build_seconds: Optional[float] = None
    #: How many placements of the last :meth:`set` were left out for want of their structures.
    pending = 0
    #: Counts the changes of what the scene holds, whether or not they make it another structure.
    version = 0

    def built(self, geometry: JoinedRayGeometry) -> bool:
        """Whether the structure of ``geometry`` is made, so that a :meth:`set` that places it makes none."""
        return False

    def prepare(self, geometries: Sequence[JoinedRayGeometry]) -> int:
        """Make the structures of ``geometries`` ahead of a :meth:`set` that places them, within :attr:`build_seconds`; how many are left to make.

        A scene that builds no joined geometry makes none.
        """
        return len(geometries)

    @abc.abstractmethod
    def set(self, placements: Sequence[RayPlacement], fixed: Optional[RayBlock] = None, moving: Optional[RayColumns] = None) -> bool:
        """Place the scene's geometry: those of ``fixed``, those of ``moving`` and then ``placements``; True where the scene is another structure than it was, after which bind groups naming the scene are made again.

        :attr:`version` counts every change of what the scene holds.  A ``fixed`` block :meth:`RayBlock.extended` from the block the scene was
        last set with may be placed by making only what it adds; the order of the instances of a scene is not part of what it holds.
        """

    def compact(self) -> int:
        """Copy the structures of geometry the scene has built into the room they need, where the device can say how much that is; how many were copied.

        The device is asked what room a structure needs after it is built, and answers once the work that builds it has run, so a structure is copied by a
        call some frames after the one that built it.  The scene holds the same geometry afterwards and :attr:`version` is as it was.
        """
        return 0

    def posed_buffer(self, count: int) -> Buffer:
        """A storage buffer of ``count`` positions of three floats, which a compute pass writes and :class:`PosedRayGeometry` is built from."""
        raise DeviceUnavailable('%s builds no posed geometry' % (type(self).__name__,))

    def refit(self, geometries: Sequence[PosedRayGeometry], rebuild: Sequence[PosedRayGeometry] = ()) -> None:
        """Make the structures of the posed ``geometries`` again over the positions their buffers hold now, keeping each one's tree of triangles,
        and build those of ``rebuild`` anew; the next :meth:`set` builds the scene over them, whatever it places.

        A geometry the scene has not placed is built by the :meth:`set` that places it.  The work runs ahead of the next frame, after what
        the device was given before it, so a compute pass submitted before this call has written the positions.
        """
        raise DeviceUnavailable('%s builds no posed geometry' % (type(self).__name__,))


@dataclass(frozen=True)
class AccelerationBinding:
    """A :class:`RayScene`, as it is set, in slot ``index`` of a bind group."""

    index: int
    scene: RayScene


@dataclass(frozen=True)
class TextureTableBinding:
    """The textures of the table in slot ``index`` of a bind group, at the places a shader reads them by.

    A table given fewer textures than its slot's ``count`` reads the first in the places left over.
    """

    index: int
    textures: tuple[Texture, ...]

    def __post_init__(self) -> None:
        if not self.textures:
            raise ValueError('a texture table is given at least one texture')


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


class Program(Protocol):
    """Compiled shader stages; made from a :class:`ProgramDescription` and shared by any pipelines."""

    @property
    def description(self) -> ProgramDescription:
        """The stages the program was made from."""


# -- resources and commands, which a device implements -------------------------------------------


class Buffer(abc.ABC):
    """A block of device memory."""

    size: int

    @abc.abstractmethod
    def write(self, data: Any, offset: int = 0) -> None:
        """Copy ``data``, an array or bytes, into the buffer at byte ``offset``."""


class Texture(abc.ABC):
    """A device image."""

    width: int
    height: int
    format: TextureFormat
    #: What the texture was made to be used as.
    usage: TextureUsage
    #: The array layers, or 0 for a plain 2D texture.
    layers: int
    #: Whether a bind group presents the layers as cube maps, six to a cube, in the order +x, -x, +y, -y, +z, -z.
    cube: bool
    #: The mip levels, each half the size of the one before (1 for no chain).
    mip_levels: int
    #: The slices of a 3D texture, or 0 for a texture that is not one.
    depth: int

    @abc.abstractmethod
    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        """Copy a ``(height, width, channels)`` array into mip ``level`` of ``layer``, its first texel at ``(x, y)``.

        ``ValueError`` where the array does not fit the level or its format, or the level is past the chain,
        or the layer is past the array.  A level is ``max(size >> level, 1)`` texels on each side.  A 3D
        texture is written a slice at a time, ``layer`` naming the slice.
        """


class Sampler:
    """How a shader reads a texture: filtering and edge behaviour."""


class Pipeline:
    """Shaders and fixed-function state, compiled once."""


class BindGroup:
    """The resources one group of a pipeline reads."""

    def textures(self) -> tuple[Texture, ...]:
        """The textures the group shows, those of a texture table left out."""
        return ()


class RenderPassEncoder(abc.ABC):
    """The commands of one render pass."""

    @abc.abstractmethod
    def set_area(self, x: int, y: int, width: int, height: int) -> None:
        """Draw into the rectangle ``(x, y, width, height)`` of the target, counted in pixels from its top left.

        The viewport and the scissor rectangle are both set to it: clip space maps onto the rectangle, and nothing is
        written outside it.  A pass draws into the whole target until this is called.
        """

    @abc.abstractmethod
    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space onto the rectangle ``(x, y, width, height)`` of the target, counted in pixels from its top left."""

    @abc.abstractmethod
    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        """Write nothing outside the rectangle ``(x, y, width, height)`` of the target, counted in pixels from its top left."""

    def set_shading_rate(self, width: int, height: int) -> None:
        """Run the fragment stage once for each ``width`` by ``height`` pixels of the draws from here.

        Which pixels a triangle covers and the depth test stay pixel by pixel, and the one colour is written to each pixel covered.  A
        fragment stage that discards does so for every pixel of its block.  A pass starts at 1 by 1.  A device with
        :attr:`Device.coarse_shading` takes 2 by 1 and 2 by 2; :class:`DeviceUnavailable` is raised for a rate other than 1 by 1
        where it has not.
        """
        if (width, height) != (1, 1):
            raise DeviceUnavailable('this device shades every pixel')

    @abc.abstractmethod
    def set_pipeline(self, pipeline: Pipeline) -> None:
        """Draw with ``pipeline`` from here."""

    @abc.abstractmethod
    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        """Give group ``index`` of the pipeline ``group``.

        ``offsets`` are the byte offsets into the group's dynamic buffers, in
        slot order, each a multiple of :attr:`Device.uniform_alignment`.
        """

    @abc.abstractmethod
    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        """Read vertex buffer ``slot`` from ``buffer``."""

    @abc.abstractmethod
    def set_index_buffer(self, buffer: Buffer, format: IndexFormat = IndexFormat.UINT32) -> None:
        """Read indices of ``format`` from ``buffer``."""

    @abc.abstractmethod
    def draw(self, vertex_count: int, instance_count: int = 1, first_instance: int = 0, *,
             first_vertex: int = 0) -> None:
        """Draw ``vertex_count`` vertices from ``first_vertex``, ``instance_count`` times.

        A shader's instance index starts at ``first_instance`` and counts up from there.
        """

    @abc.abstractmethod
    def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *,
                     first_index: int = 0, base_vertex: int = 0) -> None:
        """Draw ``index_count`` indices of the bound index buffer from ``first_index``, ``instance_count`` times from ``first_instance``.

        ``base_vertex`` is added to each index before it reads a vertex.
        """

    @abc.abstractmethod
    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        """Draw with the arguments held in an ``INDIRECT`` buffer at byte ``offset``: four 32-bit words, or five where ``indexed``."""

    def draw_runs(self, shared: Sequence[tuple[int, BindGroup, Sequence[int]]],
                  runs: Sequence[tuple['RunPlan', int, Buffer, int, int]]) -> None:
        """Bind and draw each of ``runs``: ``(plan, mapping offset, indirect buffer, byte offset of its records, record count)``.

        ``shared`` are the bind groups every run reads, ``(index, group, dynamic offsets)``, bound each time the pipeline
        changes.  Each run binds the group of its plan at index 1 with the mapping offset as its dynamic offset, then
        the plan's vertex buffers (its vertices, its extras and the joints and weights of a skinned run, each that it has in the
        next slot) and index buffer, and makes its multi-draw.  A device records them in one command where it can.
        """
        current = None
        for plan, mapping_offset, indirect, at, count in runs:
            if plan.pipeline is not current:
                current = plan.pipeline
                self.set_pipeline(current)
                for index, group, offsets in shared:
                    self.set_bind_group(index, group, offsets)
            self.set_bind_group(1, plan.group, (mapping_offset,))
            self.set_vertex_buffer(0, plan.vertices)
            if plan.extras is not None:
                self.set_vertex_buffer(1, plan.extras)
            if plan.skin is not None:
                self.set_vertex_buffer(1 if plan.extras is None else 2, plan.skin)
            self.set_index_buffer(plan.indices)
            self.draw_indexed_indirect_many(indirect, at, count)

    def draw_run_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence['RunPlan'], rows: np.ndarray,
                      indirect: Buffer) -> None:
        """Draw the rows of ``rows`` (``(n, RUN_ROW_WIDTH)`` integers), one multi-draw each, in order, as :meth:`draw_runs` draws.

        A row is the position of the run's plan in ``plans``, the list of ``shared`` groups it reads, the mapping offset, and the byte offset and
        number of its records in the ``indirect`` buffer.  A device records them in one command where it can.
        """
        found: list[tuple[RunPlan, int, Buffer, int, int]] = []
        listed = -1
        for plan, wanted, mapping_offset, at, count in rows.tolist():
            if wanted != listed and found:
                self.draw_runs(shared[listed], found)
                found = []
            listed = wanted
            found.append((plans[plan], mapping_offset, indirect, at, count))
        if found:
            self.draw_runs(shared[listed], found)

    def draw_meshes(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], draws: Sequence['MeshDraw']) -> None:
        """Bind and draw each of ``draws``, one indexed draw of a mesh each, in order.

        ``shared[draw.shared]`` are the bind groups the draw reads besides its own, ``(index, group, dynamic offsets)``, bound each time the
        pipeline or the list changes.  Each draw binds the group of its plan at index 1 with its offsets, the plan's vertex buffers from slot 0
        and its index buffer.  A device records them in one command where it can.
        """
        current: Optional[Pipeline] = None
        listed = -1
        for draw in draws:
            plan = draw.plan
            if plan.pipeline is not current or draw.shared != listed:
                if plan.pipeline is not current:
                    current = plan.pipeline
                    self.set_pipeline(current)
                listed = draw.shared
                for index, group, offsets in shared[listed]:
                    self.set_bind_group(index, group, offsets)
            self.set_bind_group(1, plan.group, draw.offsets)
            for slot, buffer in enumerate(plan.buffers):
                self.set_vertex_buffer(slot, buffer)
            self.set_index_buffer(plan.indices)
            self.draw_indexed(draw.index_count, draw.instances, draw.first_instance, first_index=draw.first_index, base_vertex=draw.base_vertex)

    def draw_mesh_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence['MeshPlan'], rows: np.ndarray) -> None:
        """Draw the rows of ``rows`` (``(n, MESH_ROW_WIDTH)`` integers), one indexed draw each, in order, as :meth:`draw_meshes` draws.

        A row is the position of the draw's plan in ``plans``, the list of ``shared`` groups it reads, how many dynamic offsets its group has (0 to 2) and the
        two offsets, then its index count, instance count, first index, base vertex and first instance.  A device records them in one command where it can.
        """
        draws = [MeshDraw(plans[row[0]], row[1], tuple(row[3:3 + row[2]]), row[5], row[6], row[7], row[8], row[9]) for row in rows.tolist()]
        self.draw_meshes(shared, draws)

    def draw_mesh_set(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], meshes: 'MeshSet', members: np.ndarray,
                      first_offset: int, stride: int) -> None:
        """Draw the templates of ``meshes`` named by ``members``, one indexed draw each, in order, as :meth:`draw_meshes` draws.

        The draw at position ``i`` reads the object block of its group at the dynamic offset ``first_offset + i * stride``.
        ``shared[k]`` are the groups the templates whose ``shared`` is ``k`` read.  A device records them in one command where it can.
        """
        args = meshes.args
        draws = [MeshDraw(meshes.plans[member], int(meshes.shared[member]), (first_offset + position * stride,),
                          int(args[member, 0]), 1, int(args[member, 1]), int(args[member, 2]), 0)
                 for position, member in enumerate(members.tolist())]
        self.draw_meshes(shared, draws)

    def begin_occlusion(self, queries: 'OcclusionQueries', index: int) -> None:
        """Count into query ``index`` of ``queries`` the samples the draws from here pass the depth test with."""
        raise DeviceUnavailable('this device has no occlusion queries')

    def end_occlusion(self, queries: 'OcclusionQueries', index: int) -> None:
        """Stop counting into query ``index`` of ``queries``."""
        raise DeviceUnavailable('this device has no occlusion queries')

    def draw_indexed_indirect_many(self, buffer: Buffer, offset: int, count: int) -> None:
        """Make ``count`` indexed draws from the five-word records packed end to end in ``buffer`` from byte ``offset``.

        A record is the index count, instance count, first index, base vertex and first instance of a draw.  One
        command on a device whose :attr:`~Device.multi_draw` is True, a command a record on the others.
        """
        for number in range(count):
            self.draw_indirect(buffer, offset + 20 * number, indexed=True)


class ComputePassEncoder(abc.ABC):
    """The commands of one compute pass."""

    @abc.abstractmethod
    def set_pipeline(self, pipeline: Pipeline) -> None:
        """Dispatch with ``pipeline`` from here."""

    @abc.abstractmethod
    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        """Give group ``index`` of the pipeline ``group``; ``offsets`` are as :meth:`RenderPassEncoder.set_bind_group`'s."""

    @abc.abstractmethod
    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        """Run ``x`` by ``y`` by ``z`` workgroups."""


class Readback(abc.ABC):
    """Texels a frame copies out of textures, to be read once the GPU has finished the frame.

    :meth:`Frame.read_texels` records the copies; the device starts the read when the frame is submitted.
    The CPU does not wait for the GPU until :meth:`result` is called, so a caller polls :meth:`ready`
    on the frames that follow, or asks for the result at once where it must have it.
    """

    @abc.abstractmethod
    def ready(self) -> bool:
        """Whether :meth:`result` returns without waiting for the GPU."""

    @abc.abstractmethod
    def result(self) -> list[np.ndarray]:
        """For each read of :meth:`Frame.read_texels`, a ``(points, channels)`` array of its texels, waiting if need be.

        8-bit formats read as ``uint8``, float formats as ``float32`` and 32-bit integer formats as
        ``uint32``.  The staging memory goes back to the device, so the result is asked for once.
        """

    @abc.abstractmethod
    def release(self) -> None:
        """Give the staging memory back without reading it; safe after :meth:`result`."""


class GpuTimer(abc.ABC):
    """The GPU time of the passes a frame records between two timestamps, read a frame or more late.

    A frame is timed by :meth:`Frame.stamp` at index 0 before the passes and at index 1 after them, and :meth:`Frame.resolve` after both; the
    answer is ready once the GPU has finished the frame, and :meth:`poll` collects it with no wait.  A timer holds one measurement at a time:
    while one is outstanding (:attr:`idle` false) a frame is not timed.  Made by :meth:`Device.create_timer`.
    """

    #: The newest measurement in milliseconds, or None before the first.
    milliseconds: Optional[float] = None
    #: How many measurements have been read; 0 before the first.
    reading = 0
    #: The ``tag`` the newest measurement's frame was resolved with: the setting that frame was drawn at.
    tag: Any = None

    @property
    @abc.abstractmethod
    def idle(self) -> bool:
        """Whether no measurement is outstanding, so that the next frame may be timed."""

    @abc.abstractmethod
    def poll(self) -> None:
        """Collect the outstanding measurement if the GPU has finished it, without waiting."""

    @abc.abstractmethod
    def wait(self) -> None:
        """Collect the outstanding measurement, waiting for the GPU, and return at once where there is none."""


@dataclass(eq=False)
class RunPlan:
    """What a run of draws binds that does not change from frame to frame: see :meth:`RenderPassEncoder.draw_runs`."""

    pipeline: Pipeline
    group: BindGroup
    vertices: Buffer
    extras: Optional[Buffer]
    indices: Buffer
    #: The frame of the pass that last drew the plan.
    used: int = 0
    #: What a device keeps of the plan, made for itself.
    prepared: Any = None
    #: The joints and weights of a run of skinned meshes, bound after ``extras``; None for meshes that are not skinned.
    skin: Optional[Buffer] = None
    #: The number a device that records runs natively registered the plan under.
    registered: Optional[int] = None
    #: What a frame that draws the plan keeps alive, which a device that records natively has made once.
    resources: Any = None


@dataclass(eq=False)
class MeshPlan:
    """What a draw of a mesh binds that does not change from frame to frame: see :meth:`RenderPassEncoder.draw_meshes`."""

    pipeline: Pipeline
    #: The group at index 1.
    group: BindGroup
    #: The vertex buffers, from slot 0.
    buffers: tuple[Buffer, ...]
    indices: Buffer
    #: What the bind groups every draw of the plan shares are kept by in a pass.
    shared_key: Any = None
    #: Whether the group at index 1 has the draw's maps and its mapping block, whose offset follows the object block's.
    mapped: bool = True
    #: The frame of the pass that last drew the plan.
    used: int = 0
    #: What a device keeps of the plan, made for itself.
    prepared: Any = None
    #: The number a device that records sets of meshes natively registered the plan under.
    registered: Optional[int] = None
    #: What a frame that draws the plan keeps alive, which a device that records natively has made once.
    resources: Any = None


#: The columns of a row of :meth:`RenderPassEncoder.draw_mesh_rows`.
MESH_ROW_WIDTH = 10
#: The columns of a row of :meth:`RenderPassEncoder.draw_run_rows`.
RUN_ROW_WIDTH = 5


class MeshDraw(NamedTuple):
    """One draw of :meth:`RenderPassEncoder.draw_meshes`: the plan, which list of shared groups it reads, the dynamic offsets of its group and its arguments."""

    plan: MeshPlan
    shared: int
    offsets: tuple[int, ...]
    index_count: int
    instances: int
    first_index: int
    base_vertex: int
    first_instance: int


@dataclass(eq=False)
class MeshSet:
    """The meshes a pass draws once each from a table of templates, for :meth:`RenderPassEncoder.draw_mesh_set`.

    Template ``t`` is drawn with ``plans[t]``, reads the shared groups listed at ``shared[t]``, and draws ``args[t]`` = index count, first
    index and base vertex.  A set is made once for the casters of a frame and drawn by each shadow map that sees some of them.
    """

    plans: tuple[MeshPlan, ...]
    #: For each template, the index of the list of shared groups it reads.
    shared: np.ndarray
    #: ``(n, 3)`` int32: index count, first index and base vertex of each template.
    args: np.ndarray
    #: What a device keeps of the set, made for itself, and a weak reference to the frame whose resources the set has been given to keep alive.
    prepared: Any = None
    kept_in: Any = None


class OcclusionQueries(abc.ABC):
    """Whether any sample passed the depth test in each of a run of draws, read a frame or more late.

    Made by :meth:`Device.create_occlusion_queries`.  A frame measures it while it is :attr:`idle`:
    :meth:`Frame.reset_occlusion` before its passes, :meth:`RenderPassEncoder.begin_occlusion` and
    :meth:`~RenderPassEncoder.end_occlusion` about each query's draws, and :meth:`Frame.resolve_occlusion` after.
    :meth:`poll` collects the answer with no wait, once the GPU has finished the frame.
    """

    #: How many queries there are.
    count: int
    #: For each query of the newest answer, whether anything passed; None before the first.
    seen: Optional[tuple[bool, ...]] = None
    #: How many answers have been read; 0 before the first.
    reading = 0
    #: The ``tag`` the newest answer's frame was resolved with.
    tag: Any = None

    @property
    @abc.abstractmethod
    def idle(self) -> bool:
        """Whether no answer is outstanding, so that the next frame may measure."""

    @abc.abstractmethod
    def poll(self) -> None:
        """Collect the outstanding answer if the GPU has finished it, without waiting."""

    @abc.abstractmethod
    def wait(self) -> None:
        """Collect the outstanding answer, waiting for the GPU, and return at once where there is none."""


class Frame(abc.ABC):
    """The commands recorded for one submission."""

    #: The module and function that opened the pass being recorded, where another object records it for them (:class:`~OpenGLContext.render.framelist.FrameList`).
    recorder: str = ''
    #: Whether something replaces :meth:`render_pass` and :meth:`compute_pass` to see each pass opened (:mod:`OpenGLContext.debug.passlog`).
    watched: bool = False

    def replay(self, listed: 'FramePass') -> None:
        """Record ``listed``, a pass of a :class:`~OpenGLContext.render.framelist.FrameList`.

        A device may play it from what it kept of an equal pass, unless the frame is :attr:`watched`.
        """
        listed.play(self)

    def hold(self, group: BindGroup) -> None:
        """Count ``group`` as in use by this frame, before a command names it: a device that writes a group in place then leaves it as it is."""
        return None

    def abandon(self) -> None:
        """Give up a frame that will not be submitted: its commands are dropped, and a timer or occlusion query it was to measure is free to measure the next frame.

        The Vulkan device does this for a frame that is collected without being submitted (a frame whose recording raised), at the next :meth:`Device.begin_frame`.
        A device with nothing outstanding for a frame that is dropped leaves this as it is.
        """
        return None

    def reset_occlusion(self, queries: OcclusionQueries) -> None:
        """Ready ``queries`` to be measured by the passes recorded after this."""
        raise DeviceUnavailable('this device has no occlusion queries')

    def resolve_occlusion(self, queries: OcclusionQueries, used: int, tag: Any = None) -> None:
        """Make the first ``used`` queries of ``queries`` an answer, read once the frame is submitted; ``tag`` is kept with it."""
        raise DeviceUnavailable('this device has no occlusion queries')

    def compute_pass(self, writes: Sequence[Texture] = ()) -> AbstractContextManager[ComputePassEncoder]:
        """A compute pass of this frame, as a ``with`` block that yields its :class:`ComputePassEncoder`.

        A buffer or texture a compute pass writes can be read by a render pass recorded after it.  ``writes`` names the
        textures the pass writes: the pass is recorded the same whatever they are, and a log of the frame's passes
        (:mod:`OpenGLContext.debug.passlog`) gives the pass the size and format of the first.  A device with no compute
        raises :class:`DeviceUnavailable`.
        """
        raise DeviceUnavailable('this device has no compute passes')

    @abc.abstractmethod
    def stamp(self, timer: GpuTimer, index: int) -> None:
        """Write timestamp ``index`` (0 or 1) of ``timer`` where the GPU reaches this point of the frame."""

    @abc.abstractmethod
    def resolve(self, timer: GpuTimer, tag: Any = None) -> None:
        """Make the two timestamps of ``timer`` a measurement, read once the frame is submitted; ``tag`` is kept with it."""

    @abc.abstractmethod
    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        """Copy single texels out of textures, after the passes recorded so far.

        Each read is a texture and the ``(x, y)`` texels of its level 0, first row at the top.  The
        texels must be inside the texture and of a 4-byte format, and the texture must be a copy
        source.  Nothing is read until the frame is submitted; see :class:`Readback`.
        """

    def copy_buffer(self, source: Buffer, destination: Buffer, size: int, source_offset: int = 0,
                    destination_offset: int = 0) -> None:
        """Copy ``size`` bytes of ``source`` from ``source_offset`` to ``destination`` at ``destination_offset``, after the passes recorded so far.

        The source is a copy source, and the size and both offsets are multiples of 4 inside their buffers.
        """
        raise DeviceUnavailable('this device has no buffer copies')

    @abc.abstractmethod
    def copy_texture(self, source: Texture, destination: Texture, width: int, height: int,
                     source_origin: tuple[int, int] = (0, 0), destination_origin: tuple[int, int] = (0, 0),
                     source_level: int = 0, destination_level: int = 0) -> None:
        """Copy ``width`` by ``height`` texels of ``source`` to ``destination``, after the passes recorded so far.

        Both textures have the same format and the rectangles are inside them; the source is a copy source and
        the destination a copy destination.  Origins are in texels from the top left.
        """

    def generate_mipmaps(self, texture: Texture) -> None:
        """Fill every mip level of ``texture`` below the first as :meth:`Device.generate_mipmaps` does, after the passes recorded so far.

        :class:`DeviceUnavailable` where :attr:`Device.generates_mipmaps` is False.
        """
        raise DeviceUnavailable('this device makes no mip levels')

    @abc.abstractmethod
    def render_pass(
        self, color: Optional[Texture], depth: Optional[Texture] = None,
        clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), depth_layer: int = 0,
        color_layer: int = 0, color_level: int = 0, keep_depth: bool = False,
        extra_colors: Sequence[Texture] = (), extra_clears: Sequence[Optional[Sequence[float]]] = (),
        depth_clear: float = 1.0, depth_read_only: bool = False,
    ) -> AbstractContextManager[RenderPassEncoder]:
        """A pass drawing into ``color`` and ``depth``, cleared first.

        ``clear`` is the colour the target starts as, and ``None`` keeps what
        it held.  Depth, where there is a texture, starts at 1 and is
        layer ``depth_layer`` of an array.  ``color`` may be None for a pass
        that writes depth alone; a pass has a colour or a depth target.  A colour
        texture of layers or mip levels is drawn into at ``color_layer`` and
        ``color_level``, and the pass is the size of that level.  With ``keep_depth`` the depth
        texture keeps what it held, as the colour does for a ``clear`` of None.  ``extra_colors``
        are further plain 2D colour targets of the same size, drawn into beside ``color``; each is
        cleared to the entry of ``extra_clears`` at its position (None keeps it) and, where there is no
        such entry, is cleared and kept with ``color``.  The depth starts as ``depth_clear``.  With ``depth_read_only``
        the depth keeps what it held, is tested against and not written, and a draw of the pass may bind the same texture
        as a sampled texture.  Use as a ``with`` block; the pass ends when it does.
        """


class SurfaceOccluded(RuntimeError):
    """A surface has nothing to show this frame (its window is hidden or covered): the frame is skipped and the surface stays configured."""


class Surface(abc.ABC):
    """Where a window's frames are presented: a texture to draw into for each frame, and a swap.

    A surface is configured with a format, a size and a present mode (``fifo`` waits for the display's
    refresh, ``mailbox`` presents the newest frame at the refresh, ``immediate`` presents at once), asked
    for the texture of the next frame, and told to present it.  It is configured again when the window's
    size changes or the present mode does.
    """

    @abc.abstractmethod
    def capabilities(self) -> SurfaceCapabilities:
        """The formats and present modes this surface supports."""

    #: The extent the textures were given by :meth:`configure`, where the platform fixes a window's and it is not the size asked for; None
    #: where they are the size asked for.  A frame is drawn at this extent: a frame of another size is copied texel for texel and cut off.
    extent: Optional[tuple[int, int]] = None

    @abc.abstractmethod
    def configure(self, format: TextureFormat, size: tuple[int, int], present_mode: str) -> None:
        """Make the textures the surface hands out ``format``, ``size`` pixels, presented in ``present_mode``."""

    @abc.abstractmethod
    def acquire(self) -> Texture:
        """The texture of the next frame, a render target; :class:`SurfaceLost` where there is none."""

    @abc.abstractmethod
    def present(self) -> None:
        """Show the texture last acquired."""

    @abc.abstractmethod
    def close(self) -> None:
        """Let the surface go."""


_Kept = TypeVar('_Kept')


class Device(abc.ABC):
    """A graphics device: makes resources, records frames, submits them."""

    #: The API this device is: ``'webgpu'`` or ``'vulkan'``.
    api: str
    #: A line naming the adapter, for a log.
    description: str
    #: Whether the adapter is a CPU rasteriser.
    software: bool = False
    #: What :mod:`~OpenGLContext.render.slang` translates a module to for this device: ``wgsl`` or ``spirv``.
    shader_language: str = 'wgsl'
    #: The multiple a dynamic uniform offset has to be.
    uniform_alignment: int
    #: The most bytes of one storage buffer a bind group can show a shader.
    storage_limit: int
    #: The most storage buffers the bind groups of one shader stage can show it; the 8 every WebGPU device has.
    storage_stage_limit: int = 8
    #: The most sampled textures the bind groups of one shader stage can show it; the 16 every WebGPU device has.
    texture_stage_limit: int = 16
    #: Whether a shader can read one texel of a depth texture without a sampler, which wgpu's OpenGL backend cannot.
    depth_texel_reads: bool = True
    #: Whether shaders trace rays against a :class:`RayScene` (ray queries).
    ray_queries: bool = False
    #: The most textures a ``TEXTURE_TABLE`` slot holds, indexed by any value a shader computes; 0 where the device binds no table.
    texture_table_size: int = 0
    #: Whether :meth:`generate_mipmaps`, and :meth:`Frame.generate_mipmaps`, make a texture's mip levels on the device.
    generates_mipmaps: bool = False
    #: Whether :meth:`RenderPassEncoder.draw_indexed_indirect_many` is one command, whose records may name a first instance.
    multi_draw: bool = False
    #: Whether :meth:`RenderPassEncoder.set_shading_rate` takes a rate other than 1 by 1.
    coarse_shading: bool = False

    #: What :meth:`kept` holds, by key; None until something is kept.
    _kept: Optional[dict[Hashable, Any]] = None

    def kept(self, key: Hashable, make: Callable[[], _Kept]) -> _Kept:
        """What ``make()`` made for ``key`` on this device: made at the first ask, and let go of by :meth:`close`.

        For an object of the device's own resources that every pass drawing on the device shares.  The device holds it,
        rather than a table keyed on the device, since such an object holds the device and would keep a table's key alive.
        """
        kept = self._kept
        if kept is None:
            kept = self._kept = {}
        try:
            found: _Kept = kept[key]
        except KeyError:
            found = kept[key] = make()
        return found

    def has_kept(self, key: Hashable) -> bool:
        """Whether :meth:`kept` holds something for ``key``."""
        return self._kept is not None and key in self._kept

    def release_kept(self) -> None:
        """Let go of what :meth:`kept` holds, calling the ``release`` of each object that has one; :meth:`close` calls it."""
        kept, self._kept = self._kept, None
        for held in (kept or {}).values():
            release = getattr(held, 'release', None)
            if release is not None:
                release()

    @property
    def lost(self) -> Optional[str]:
        """Why the driver took the device away, or None while it is usable.

        Every call on a lost device raises :class:`DeviceClosed`; a window system makes another device and the pass
        starts its resources again.
        """
        return None

    def can_render_to(self, format: TextureFormat) -> bool:
        """Whether a texture of ``format`` can be a colour target of a pass and be sampled."""
        return True

    def create_compute_pipeline(self, description: ComputePipelineDescription) -> Pipeline:
        """A compute pipeline; :class:`DeviceUnavailable` where the device has no compute."""
        raise DeviceUnavailable('this device has no compute pipelines')

    @abc.abstractmethod
    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None) -> Buffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``."""

    @abc.abstractmethod
    def create_texture(self, width: int, height: int, format: TextureFormat, usage: TextureUsage,
                       layers: int = 0, mip_levels: int = 1, cube: bool = False, depth: int = 0) -> Texture:
        """A 2D texture; with ``layers`` of 1 or more, an array of that many, which a bind group binds whole.

        With ``depth`` of 1 or more the texture is 3D, ``depth`` slices of ``width`` by ``height`` texels,
        with one mip level and no layers.

        With ``cube`` the layers are cube maps, six each, and a bind group binds an array of cubes; a pass
        still draws into one layer at a time.  ``ValueError`` where the layers are not a multiple of six.

        ``mip_levels`` levels are allocated, and each is written with :meth:`Texture.write`.
        """

    @abc.abstractmethod
    def create_sampler(self, filter: str = 'linear', wrap: str = 'repeat',
                       compare: Optional[str] = None, *, min_filter: Optional[str] = None,
                       mipmap: Optional[str] = None, wrap_t: Optional[str] = None,
                       mip_levels: Optional[int] = None, wrap_r: Optional[str] = None) -> Sampler:
        """A sampler: ``filter`` is ``nearest`` or ``linear``, ``wrap`` is ``repeat``, ``clamp`` or ``mirror``.

        ``filter`` is the magnification filter and, unless ``min_filter`` names another, the
        minification one.  ``mipmap`` is the filter between mip levels and defaults to ``filter``;
        ``mip_levels`` is how many levels the sampler reads, so 1 reads level 0 alone.  ``wrap``
        is the edge behaviour along s, and along t too unless ``wrap_t`` names another; ``wrap_r`` is the
        behaviour along the depth of a 3D texture, ``wrap`` where it is None.
        ``compare`` makes a comparison sampler for depth textures, with the
        comparison that passes (``less-equal``): the lookup is 1 where it does,
        and 0 where it does not, filtered between texels.
        """

    @abc.abstractmethod
    def create_pipeline(self, description: PipelineDescription) -> Pipeline:
        """Compile a pipeline."""

    @abc.abstractmethod
    def create_bind_group(self, pipeline: Pipeline, index: int, entries: Sequence[Any]) -> BindGroup:
        """Group ``index`` of ``pipeline`` filled with ``entries``, which are bindings."""

    def update_texture_table(self, group: BindGroup, index: int, places: Mapping[int, Texture]) -> BindGroup:
        """``group`` with the texture of each place of ``places`` in the table of slot ``index``, a texture by its position in the table.

        The group itself where no frame still reads it, and otherwise a copy of it that has the new textures, so that
        a frame in flight, or one being recorded that has bound the group, reads what it was recorded with.  A device
        with a :attr:`texture_table_size` of 0 has no tables to update, and raises :class:`DeviceUnavailable`.
        """
        raise DeviceUnavailable('%s binds no texture tables' % type(self).__name__)

    @abc.abstractmethod
    def begin_frame(self) -> Frame:
        """Start recording commands."""

    @abc.abstractmethod
    def submit(self, frame: Frame, *, counted: bool = True) -> None:
        """Run what ``frame`` recorded.

        A device that limits how far the host runs ahead of it counts each submission among the frames in flight and makes the host wait for
        the oldest when there are too many.  ``counted`` False leaves a submission out of that count, for work that is not a frame of the
        picture, so that it does not make the host wait for a picture the host has not started.  The scene's frame is counted.  Not counted
        are the submissions of the skin palette (the poses of the frame and the copy that fills a grown buffer), of a crowd's skeleton
        compute passes and of a window's present copy, which the frame they belong to paces.
        """

    def submit_with_next(self, frame: Frame) -> None:
        """Run what ``frame`` recorded no later than the next submission, and before what is submitted or written after it.

        The frame is not one of the picture (it is submitted as :meth:`submit` does with ``counted`` False) and what the next
        submission reads is written by it: the skeleton and ray-geometry compute passes.  A device that can runs it inside
        the next submission, which spares the host a submission of its own; a read of what it wrote, or a wait for the device, runs it.
        """
        self.submit(frame, counted=False)

    @abc.abstractmethod
    def read_texture(self, texture: Texture, layer: int = 0, level: int = 0,
                     region: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
        """Mip ``level`` of ``layer`` of ``texture`` as a ``(height, width, channels)`` array, top row first.

        ``region`` is ``(x, y, width, height)`` of the level to read, the whole level where it is None.
        8-bit formats read as ``uint8``, float formats as ``float32`` and 32-bit integer formats as ``uint32``.
        """

    def generate_mipmaps(self, texture: Texture) -> None:
        """Fill every mip level of ``texture`` below the first, in every layer, each from the level above through a linear filter.

        The levels are made ahead of the next frame submitted, from what has been written to level 0 by then.
        :class:`DeviceUnavailable` where :attr:`generates_mipmaps` is False; ``ValueError`` for a 3D or a depth
        texture, or one of a format the device cannot filter into.
        """
        raise DeviceUnavailable('this device makes no mip levels')

    def create_ray_scene(self) -> RayScene:
        """A scene for shaders to trace rays against; :class:`DeviceUnavailable` where :attr:`ray_queries` is False."""
        raise DeviceUnavailable('this device traces no rays')

    def create_occlusion_queries(self, count: int) -> Optional[OcclusionQueries]:
        """``count`` occlusion queries, or None where the device has none."""
        return None

    def create_timer(self) -> Optional[GpuTimer]:
        """A timer for the GPU time of a stretch of a frame, or None where the adapter has no timestamp queries."""
        return None

    @abc.abstractmethod
    def close(self) -> None:
        """Release the device and what :meth:`kept` holds (:meth:`release_kept`); later use raises :class:`DeviceClosed`."""
