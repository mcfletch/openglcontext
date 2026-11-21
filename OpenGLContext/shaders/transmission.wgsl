// The backdrop of a transmissive draw on WebGPU: the opaque picture of the frame copied
// into level 0 of an 8-bit texture, and each further level the 2 by 2 average of the one
// above it (transmission.py's TransmissionBuffer does the same with a copy and glGenerateMipmap).

@group(0) @binding(0) var source: texture_2d<f32>;
@group(0) @binding(1) var reader: sampler;

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

// The picture as it is, to the target's 8 bits: a linear HDR frame is clamped to 0 to 1.
@fragment
fn copy_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    return vec4<f32>(textureLoad(source, vec2<i32>(frag.xy), 0).rgb, 1.0);
}

// One bilinear read of the level above at the middle of the output texel: the average of the four texels under
// it where a side is even, and a blend that favours the middle texels where it is odd, which is how a GPU
// blit makes a mip level and so how glGenerateMipmap's levels of a side that is not a power of two come out.
@fragment
fn downsample_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let outs = vec2<f32>(max(vec2<i32>(textureDimensions(source)) / 2, vec2<i32>(1)));
    return vec4<f32>(textureSampleLevel(source, reader, frag.xy / outs, 0.0).rgb, 1.0);
}
