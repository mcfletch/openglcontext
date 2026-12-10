"""The device interface's enums as Vulkan's values."""
from __future__ import annotations

from typing import Optional

import numpy as np
from OpenGL import vk

from OpenGLContext.render.device import (
    BindingKind, BlendFactor, BlendOperation, CompareFunction, CullMode, FilterMode, FrontFace, IndexFormat,
    LoadOp, MipmapMode, PrimitiveTopology, ShaderStage, ShaderStages, StoreOp, TextureFormat, VertexFormat,
    WrapMode,
)

__all__ = [
    'BINDINGS', 'BLEND_FACTORS', 'BLEND_OPERATIONS', 'COMPARE', 'CULL', 'FILTERS', 'FRONT_FACE', 'INDEX',
    'LOAD', 'MIPMAP', 'SHADER_STAGES', 'STORE', 'TEXTURES', 'TOPOLOGY', 'UNSUPPORTED', 'VERTEX', 'VIEWS', 'WRAP', 'dynamic_binding',
    'stage_flags', 'texel_layout',
]

#: The Vulkan format of each texture format; the depth formats with no defined layout are given one.
TEXTURES: dict[TextureFormat, int] = {
    TextureFormat.R8_UNORM: vk.VK_FORMAT_R8_UNORM,
    TextureFormat.RG8_UNORM: vk.VK_FORMAT_R8G8_UNORM,
    TextureFormat.RGBA8_UNORM: vk.VK_FORMAT_R8G8B8A8_UNORM,
    TextureFormat.RGBA8_SRGB: vk.VK_FORMAT_R8G8B8A8_SRGB,
    TextureFormat.BGRA8_UNORM: vk.VK_FORMAT_B8G8R8A8_UNORM,
    TextureFormat.BGRA8_SRGB: vk.VK_FORMAT_B8G8R8A8_SRGB,
    TextureFormat.R16_FLOAT: vk.VK_FORMAT_R16_SFLOAT,
    TextureFormat.RG16_FLOAT: vk.VK_FORMAT_R16G16_SFLOAT,
    TextureFormat.RGBA16_FLOAT: vk.VK_FORMAT_R16G16B16A16_SFLOAT,
    TextureFormat.R32_FLOAT: vk.VK_FORMAT_R32_SFLOAT,
    TextureFormat.RG32_FLOAT: vk.VK_FORMAT_R32G32_SFLOAT,
    TextureFormat.RGBA32_FLOAT: vk.VK_FORMAT_R32G32B32A32_SFLOAT,
    TextureFormat.R32_UINT: vk.VK_FORMAT_R32_UINT,
    TextureFormat.DEPTH16: vk.VK_FORMAT_D16_UNORM,
    TextureFormat.DEPTH24: vk.VK_FORMAT_D32_SFLOAT,
    TextureFormat.DEPTH32_FLOAT: vk.VK_FORMAT_D32_SFLOAT,
    TextureFormat.DEPTH24_STENCIL8: vk.VK_FORMAT_D24_UNORM_S8_UINT,
}

#: The texture formats of the interface that Vulkan implementations offer no sampled or attachment use of: three channels of 8 or 16 bits.
UNSUPPORTED = (TextureFormat.RGB8_UNORM, TextureFormat.RGB16_FLOAT)

_LAYOUTS: dict[TextureFormat, tuple[type, int]] = {
    TextureFormat.R8_UNORM: (np.uint8, 1),
    TextureFormat.RG8_UNORM: (np.uint8, 2),
    TextureFormat.RGB8_UNORM: (np.uint8, 3),
    TextureFormat.RGBA8_UNORM: (np.uint8, 4),
    TextureFormat.RGBA8_SRGB: (np.uint8, 4),
    TextureFormat.BGRA8_UNORM: (np.uint8, 4),
    TextureFormat.BGRA8_SRGB: (np.uint8, 4),
    TextureFormat.R16_FLOAT: (np.float16, 1),
    TextureFormat.RG16_FLOAT: (np.float16, 2),
    TextureFormat.RGB16_FLOAT: (np.float16, 3),
    TextureFormat.RGBA16_FLOAT: (np.float16, 4),
    TextureFormat.R32_FLOAT: (np.float32, 1),
    TextureFormat.RG32_FLOAT: (np.float32, 2),
    TextureFormat.RGBA32_FLOAT: (np.float32, 4),
    TextureFormat.R32_UINT: (np.uint32, 1),
    TextureFormat.DEPTH16: (np.uint16, 1),
    TextureFormat.DEPTH32_FLOAT: (np.float32, 1),
    TextureFormat.DEPTH24: (np.float32, 1),
}


def texel_layout(format: TextureFormat) -> tuple[type, int]:
    """``(numpy type, channels)`` of a texel; ``ValueError`` where the format has no defined layout."""
    found = _LAYOUTS.get(format)
    if found is None:
        raise ValueError('the texels of %s are not read or written' % (format.value,))
    return found


VERTEX: dict[VertexFormat, int] = {
    VertexFormat.FLOAT32: vk.VK_FORMAT_R32_SFLOAT,
    VertexFormat.FLOAT32X2: vk.VK_FORMAT_R32G32_SFLOAT,
    VertexFormat.FLOAT32X3: vk.VK_FORMAT_R32G32B32_SFLOAT,
    VertexFormat.FLOAT32X4: vk.VK_FORMAT_R32G32B32A32_SFLOAT,
    VertexFormat.UINT32: vk.VK_FORMAT_R32_UINT,
    VertexFormat.UINT32X2: vk.VK_FORMAT_R32G32_UINT,
    VertexFormat.UINT32X3: vk.VK_FORMAT_R32G32B32_UINT,
    VertexFormat.UINT32X4: vk.VK_FORMAT_R32G32B32A32_UINT,
    VertexFormat.SINT32: vk.VK_FORMAT_R32_SINT,
    VertexFormat.SINT32X2: vk.VK_FORMAT_R32G32_SINT,
    VertexFormat.UINT8X4: vk.VK_FORMAT_R8G8B8A8_UINT,
    VertexFormat.UINT16X4: vk.VK_FORMAT_R16G16B16A16_UINT,
    VertexFormat.UNORM8X4: vk.VK_FORMAT_R8G8B8A8_UNORM,
}

INDEX: dict[IndexFormat, int] = {
    IndexFormat.UINT16: vk.VK_INDEX_TYPE_UINT16,
    IndexFormat.UINT32: vk.VK_INDEX_TYPE_UINT32,
}

TOPOLOGY: dict[PrimitiveTopology, int] = {
    PrimitiveTopology.POINT_LIST: vk.VK_PRIMITIVE_TOPOLOGY_POINT_LIST,
    PrimitiveTopology.LINE_LIST: vk.VK_PRIMITIVE_TOPOLOGY_LINE_LIST,
    PrimitiveTopology.LINE_STRIP: vk.VK_PRIMITIVE_TOPOLOGY_LINE_STRIP,
    PrimitiveTopology.TRIANGLE_LIST: vk.VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST,
    PrimitiveTopology.TRIANGLE_STRIP: vk.VK_PRIMITIVE_TOPOLOGY_TRIANGLE_STRIP,
}

CULL: dict[CullMode, int] = {
    CullMode.NONE: vk.VK_CULL_MODE_NONE,
    CullMode.FRONT: vk.VK_CULL_MODE_FRONT_BIT,
    CullMode.BACK: vk.VK_CULL_MODE_BACK_BIT,
}

FRONT_FACE: dict[FrontFace, int] = {
    FrontFace.CCW: vk.VK_FRONT_FACE_COUNTER_CLOCKWISE,
    FrontFace.CW: vk.VK_FRONT_FACE_CLOCKWISE,
}

COMPARE: dict[CompareFunction, int] = {
    CompareFunction.NEVER: vk.VK_COMPARE_OP_NEVER,
    CompareFunction.LESS: vk.VK_COMPARE_OP_LESS,
    CompareFunction.EQUAL: vk.VK_COMPARE_OP_EQUAL,
    CompareFunction.LESS_EQUAL: vk.VK_COMPARE_OP_LESS_OR_EQUAL,
    CompareFunction.GREATER: vk.VK_COMPARE_OP_GREATER,
    CompareFunction.NOT_EQUAL: vk.VK_COMPARE_OP_NOT_EQUAL,
    CompareFunction.GREATER_EQUAL: vk.VK_COMPARE_OP_GREATER_OR_EQUAL,
    CompareFunction.ALWAYS: vk.VK_COMPARE_OP_ALWAYS,
}

BLEND_FACTORS: dict[BlendFactor, int] = {
    BlendFactor.ZERO: vk.VK_BLEND_FACTOR_ZERO,
    BlendFactor.ONE: vk.VK_BLEND_FACTOR_ONE,
    BlendFactor.SRC_COLOR: vk.VK_BLEND_FACTOR_SRC_COLOR,
    BlendFactor.ONE_MINUS_SRC_COLOR: vk.VK_BLEND_FACTOR_ONE_MINUS_SRC_COLOR,
    BlendFactor.SRC_ALPHA: vk.VK_BLEND_FACTOR_SRC_ALPHA,
    BlendFactor.ONE_MINUS_SRC_ALPHA: vk.VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
    BlendFactor.DST_COLOR: vk.VK_BLEND_FACTOR_DST_COLOR,
    BlendFactor.ONE_MINUS_DST_COLOR: vk.VK_BLEND_FACTOR_ONE_MINUS_DST_COLOR,
    BlendFactor.DST_ALPHA: vk.VK_BLEND_FACTOR_DST_ALPHA,
    BlendFactor.ONE_MINUS_DST_ALPHA: vk.VK_BLEND_FACTOR_ONE_MINUS_DST_ALPHA,
    BlendFactor.SRC_ALPHA_SATURATE: vk.VK_BLEND_FACTOR_SRC_ALPHA_SATURATE,
    BlendFactor.CONSTANT_COLOR: vk.VK_BLEND_FACTOR_CONSTANT_COLOR,
    BlendFactor.ONE_MINUS_CONSTANT_COLOR: vk.VK_BLEND_FACTOR_ONE_MINUS_CONSTANT_COLOR,
    BlendFactor.CONSTANT_ALPHA: vk.VK_BLEND_FACTOR_CONSTANT_ALPHA,
    BlendFactor.ONE_MINUS_CONSTANT_ALPHA: vk.VK_BLEND_FACTOR_ONE_MINUS_CONSTANT_ALPHA,
}

BLEND_OPERATIONS: dict[BlendOperation, int] = {
    BlendOperation.ADD: vk.VK_BLEND_OP_ADD,
    BlendOperation.SUBTRACT: vk.VK_BLEND_OP_SUBTRACT,
    BlendOperation.REVERSE_SUBTRACT: vk.VK_BLEND_OP_REVERSE_SUBTRACT,
    BlendOperation.MIN: vk.VK_BLEND_OP_MIN,
    BlendOperation.MAX: vk.VK_BLEND_OP_MAX,
}

FILTERS: dict[FilterMode, int] = {
    FilterMode.NEAREST: vk.VK_FILTER_NEAREST,
    FilterMode.LINEAR: vk.VK_FILTER_LINEAR,
}

MIPMAP: dict[MipmapMode, int] = {
    MipmapMode.NONE: vk.VK_SAMPLER_MIPMAP_MODE_NEAREST,
    MipmapMode.NEAREST: vk.VK_SAMPLER_MIPMAP_MODE_NEAREST,
    MipmapMode.LINEAR: vk.VK_SAMPLER_MIPMAP_MODE_LINEAR,
}

WRAP: dict[WrapMode, int] = {
    WrapMode.REPEAT: vk.VK_SAMPLER_ADDRESS_MODE_REPEAT,
    WrapMode.CLAMP_TO_EDGE: vk.VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
    WrapMode.MIRROR_REPEAT: vk.VK_SAMPLER_ADDRESS_MODE_MIRRORED_REPEAT,
    WrapMode.CLAMP_TO_BORDER: vk.VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_BORDER,
}

LOAD: dict[LoadOp, int] = {
    LoadOp.CLEAR: vk.VK_ATTACHMENT_LOAD_OP_CLEAR,
    LoadOp.LOAD: vk.VK_ATTACHMENT_LOAD_OP_LOAD,
    LoadOp.DONT_CARE: vk.VK_ATTACHMENT_LOAD_OP_DONT_CARE,
}

STORE: dict[StoreOp, int] = {
    StoreOp.STORE: vk.VK_ATTACHMENT_STORE_OP_STORE,
    StoreOp.DISCARD: vk.VK_ATTACHMENT_STORE_OP_DONT_CARE,
}

SHADER_STAGES: dict[ShaderStage, int] = {
    ShaderStage.VERTEX: vk.VK_SHADER_STAGE_VERTEX_BIT,
    ShaderStage.FRAGMENT: vk.VK_SHADER_STAGE_FRAGMENT_BIT,
    ShaderStage.GEOMETRY: vk.VK_SHADER_STAGE_GEOMETRY_BIT,
    ShaderStage.TESS_CONTROL: vk.VK_SHADER_STAGE_TESSELLATION_CONTROL_BIT,
    ShaderStage.TESS_EVALUATION: vk.VK_SHADER_STAGE_TESSELLATION_EVALUATION_BIT,
    ShaderStage.COMPUTE: vk.VK_SHADER_STAGE_COMPUTE_BIT,
}

_VISIBILITY = {
    ShaderStages.VERTEX: vk.VK_SHADER_STAGE_VERTEX_BIT,
    ShaderStages.FRAGMENT: vk.VK_SHADER_STAGE_FRAGMENT_BIT,
    ShaderStages.GEOMETRY: vk.VK_SHADER_STAGE_GEOMETRY_BIT,
    ShaderStages.COMPUTE: vk.VK_SHADER_STAGE_COMPUTE_BIT,
}


def stage_flags(visibility: ShaderStages) -> int:
    """The ``VkShaderStageFlags`` of a binding's visibility."""
    flags = 0
    for stage, bit in _VISIBILITY.items():
        if visibility & stage:
            flags |= bit
    return flags


#: The descriptor type of each binding kind; a depth or unfilterable texture is a sampled image.
BINDINGS: dict[BindingKind, int] = {
    BindingKind.UNIFORM: vk.VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER,
    BindingKind.STORAGE: vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
    BindingKind.STORAGE_READ_WRITE: vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
    BindingKind.STORAGE_TEXTURE: vk.VK_DESCRIPTOR_TYPE_STORAGE_IMAGE,
    BindingKind.TEXTURE: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.TEXTURE_ARRAY: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.TEXTURE_3D: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.TEXTURE_CUBE: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.TEXTURE_CUBE_ARRAY: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.TEXTURE_UNFILTERABLE: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.DEPTH_TEXTURE: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.DEPTH_TEXTURE_ARRAY: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.DEPTH_CUBE_ARRAY: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
    BindingKind.SAMPLER: vk.VK_DESCRIPTOR_TYPE_SAMPLER,
    BindingKind.COMPARISON_SAMPLER: vk.VK_DESCRIPTOR_TYPE_SAMPLER,
    BindingKind.ACCELERATION_STRUCTURE: vk.VK_DESCRIPTOR_TYPE_ACCELERATION_STRUCTURE_KHR,
    BindingKind.TEXTURE_TABLE: vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,
}


#: The image view each texture binding reads; a kind not here reads the texture as it is made.
VIEWS: dict[BindingKind, int] = {
    BindingKind.TEXTURE_ARRAY: vk.VK_IMAGE_VIEW_TYPE_2D_ARRAY,
    BindingKind.DEPTH_TEXTURE_ARRAY: vk.VK_IMAGE_VIEW_TYPE_2D_ARRAY,
    BindingKind.TEXTURE_3D: vk.VK_IMAGE_VIEW_TYPE_3D,
    BindingKind.TEXTURE_CUBE: vk.VK_IMAGE_VIEW_TYPE_CUBE,
    BindingKind.TEXTURE_CUBE_ARRAY: vk.VK_IMAGE_VIEW_TYPE_CUBE_ARRAY,
    BindingKind.DEPTH_CUBE_ARRAY: vk.VK_IMAGE_VIEW_TYPE_CUBE_ARRAY,
}


def dynamic_binding(kind: BindingKind) -> Optional[int]:
    """The descriptor type of a buffer binding given an offset at each draw, or None where ``kind`` is no buffer."""
    if kind is BindingKind.UNIFORM:
        return int(vk.VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC)
    if kind in (BindingKind.STORAGE, BindingKind.STORAGE_READ_WRITE):
        return int(vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER_DYNAMIC)
    return None
