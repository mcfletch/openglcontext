// The last step of a frame in a window: the frame's colour target copied into the surface's texture.
// The two are the same size, so a texel is read by its own pixel coordinates.  `present_fragment` writes the
// display values as they are, for a surface of a format that is not sRGB; `present_srgb_fragment` takes them
// to linear light first, since a surface of an sRGB format encodes what is written to it.

@group(0) @binding(0) var frame_texture: texture_2d<f32>;

@vertex
fn present_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

fn shown(position: vec4<f32>) -> vec3<f32> {
    return textureLoad(frame_texture, vec2<i32>(position.xy), 0).rgb;
}

@fragment
fn present_fragment(@builtin(position) position: vec4<f32>) -> @location(0) vec4<f32> {
    return vec4<f32>(shown(position), 1.0);
}

@fragment
fn present_srgb_fragment(@builtin(position) position: vec4<f32>) -> @location(0) vec4<f32> {
    let c = shown(position);
    let low = c / 12.92;
    let high = pow((c + vec3<f32>(0.055)) / 1.055, vec3<f32>(2.4));
    return vec4<f32>(select(high, low, c <= vec3<f32>(0.04045)), 1.0);
}
