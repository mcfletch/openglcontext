"""What more than one test module takes from ``tests/unit/backends/vulkan/test_vulkan_device.py``."""

import numpy as np

from OpenGLContext.render.device import BindingKind, BindingLayout, BufferBinding, BufferUsage, PipelineDescription, ProgramDescription, ShaderStage, ShaderStageSource, ShaderStages, SourceProgram, TextureFormat, VertexAttribute, VertexFormat, VertexLayout


VERTEX = """#version 450
layout(location = 0) in vec3 position;
layout(location = 1) in vec4 colour;
layout(location = 2) in vec2 uv;
layout(location = 0) out vec4 shade;
layout(location = 1) out vec2 at;
void main() { gl_Position = vec4(position, 1.0); shade = colour; at = uv; }
"""

FLAT = """#version 450
layout(set = 0, binding = 0) uniform Frame { vec4 tint; } frame;
layout(location = 0) in vec4 shade;
layout(location = 0) out vec4 result;
void main() { result = shade * frame.tint; }
"""

DOUBLE = """#version 450
layout(local_size_x = 4) in;
layout(set = 0, binding = 0, std430) buffer Values { uint values[]; };
void main() { values[gl_GlobalInvocationID.x] *= 2u; }
"""


def program(fragment):
    return SourceProgram(ProgramDescription((
        ShaderStageSource(ShaderStage.VERTEX, VERTEX), ShaderStageSource(ShaderStage.FRAGMENT, fragment))))


def vertices(*rows):
    return np.array(rows, dtype=np.float32)


def quad(z, colour):
    return vertices((-1, -1, z, *colour, 0, 1), (1, -1, z, *colour, 1, 1),
                    (1, 1, z, *colour, 1, 0), (-1, 1, z, *colour, 0, 0))


INDICES = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
LAYOUT = VertexLayout(stride=36, attributes=(
    VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
    VertexAttribute(VertexFormat.FLOAT32X4, 12, 1),
    VertexAttribute(VertexFormat.FLOAT32X2, 28, 2),
))

GROUPS = (
    (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),
    (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
     BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)),
)


def pipeline_of(device, fragment=FLAT, groups=GROUPS[:1], **named):
    return device.create_pipeline(PipelineDescription(
        program=program(fragment), vertex_layouts=(LAYOUT,), bind_groups=groups,
        color_formats=(TextureFormat.RGBA8_UNORM,), depth_format=TextureFormat.DEPTH24, **named))


def tint(device, pipeline, colour=(1, 1, 1, 1)):
    buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array(colour, np.float32))
    return device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)])
