"""What the WebGPU screen-space tests build a frame from: textures of a device made from the NumPy buffers of ``test_ambient_occlusion``.

Those buffers run from the bottom row up, as GL textures do, and a device texture runs from the top, so each helper turns the rows over
on the way in and the way out. A depth texture is written by drawing, since a device has no upload for one.
"""
import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import gbuffer, normalcoding
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, CompareFunction, DepthState, ShaderStages, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render.state import PipelineState

USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST

#: A full-screen draw whose depth is a texture's value.
DEPTH_FROM_TEXTURE = '''
@group(0) @binding(0) var values: texture_2d<f32>;
struct Out { @builtin(frag_depth) depth: f32 }
@vertex fn depth_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let p = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(p * 2.0 - 1.0, 0.0, 1.0);
}
@fragment fn depth_fragment(@builtin(position) at: vec4<f32>) -> Out {
    return Out(textureLoad(values, vec2<i32>(at.xy), 0).r);
}
'''


def depth_texture(device, depth):
    """A depth texture holding ``depth``, an array of rows from the bottom."""
    height, width = depth.shape
    texture = device.create_texture(width, height, TextureFormat.DEPTH32_FLOAT, USAGE)
    values = device.create_texture(width, height, TextureFormat.R32_FLOAT, USAGE)
    values.write(depth.astype('f4')[::-1, :, None])
    pipeline = device.create_pipeline(pipelines.description(
        PipelineState(depth=DepthState(True, CompareFunction.ALWAYS)), shader=DEPTH_FROM_TEXTURE, vertex_entry='depth_vertex',
        fragment_entry='depth_fragment', bind_groups=((BindingLayout(0, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),),),
        color_format=None, depth_format=TextureFormat.DEPTH32_FLOAT))
    group = device.create_bind_group(pipeline, 0, [TextureBinding(0, values)])
    commands = device.begin_frame()
    with commands.render_pass(None, texture) as encoder:
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, group)
        encoder.draw(3)
    device.submit(commands)
    return texture


def colour_texture(device, image):
    """An RGBA16F texture of ``image`` (rows from the bottom, 3 channels or 4; alpha 1 where there are 3)."""
    height, width = image.shape[:2]
    if image.shape[2] == 3:
        image = np.concatenate([image, np.ones((height, width, 1))], axis=-1)
    texture = device.create_texture(width, height, TextureFormat.RGBA16_FLOAT, USAGE)
    texture.write(image.astype('f2')[::-1])
    return texture


def gbuffer_textures(device, normal, hit, roughness, diffuse=None, specular=None, weight=1.0):
    """A G-buffer of the surfaces ``hit`` marks, with the image-based light ``diffuse`` and ``specular`` (arrays, or None for none)."""
    height, width = hit.shape
    buffers = GBufferTextures(device, (width, height), writable=True)
    codes = normalcoding.encode(normal.reshape(-1, 3)).reshape(height, width, 2)
    buffers.normal.write(np.where(hit[..., None], codes, 0.0).astype('f2')[::-1])
    surface = np.zeros((height, width, 4), 'f')
    surface[..., 0] = roughness
    surface[..., 2] = np.where(hit, gbuffer.SURFACE_OPAQUE / 255.0, 0.0)
    surface[..., 3] = 0.8
    buffers.surface.write(np.rint(surface * 255.0).astype('u1')[::-1])
    for texture, light in ((buffers.ambient_diffuse, diffuse), (buffers.ambient_specular, specular)):
        texture.write((np.zeros((height, width, 4)) if light is None else light).astype('f2')[::-1])
    buffers.specular_weight.write(np.full((height, width, 4), int(weight * 255), 'u1'))
    buffers.diffuse_colour.write(np.zeros((height, width, 4), 'u1'))
    return buffers


def read(device, texture):
    """The texture as floats, an 8-bit one as the 0 to 1 a shader wrote, with its first row at the bottom."""
    texels = device.read_texture(texture)
    return (texels.astype('d') / 255.0 if texels.dtype == np.uint8 else texels.astype('d'))[::-1]
