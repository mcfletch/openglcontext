// The passes the reflection atlas takes (webgpumirrors.py): a tile cleared, the atlas copied for the mirrors seen in mirrors to read,
// and its blurred levels.

@group(0) @binding(0) var source: texture_2d<f32>;
@group(0) @binding(1) var reader: sampler;

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 1.0, 1.0);
}

// A tile holds nothing, alpha 0, so that a mirror reflects the probe where its view drew nothing.
@fragment
fn clear_fragment() -> @location(0) vec4<f32> {
    return vec4<f32>(0.0);
}

// The atlas as it is.
@fragment
fn copy_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    return textureLoad(source, vec2<i32>(frag.xy), 0);
}

// One bilinear read of the level above at the middle of the output texel: the 2 by 2 average of a level of even sides.
@fragment
fn downsample_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let outs = vec2<f32>(max(vec2<i32>(textureDimensions(source)) / 2, vec2<i32>(1)));
    return textureSampleLevel(source, reader, frag.xy / outs, 0.0);
}
