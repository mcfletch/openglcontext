// The passes a generated texture takes after it is drawn (webgpugenerated.py): the mip levels of a cube, one face at a
// time, and the depth of a picture as a grey picture.

@group(0) @binding(0) var faces: texture_2d_array<f32>;
@group(0) @binding(1) var reader: sampler;
@group(0) @binding(2) var depths: texture_depth_2d;

struct FaceVertex {
    @builtin(position) clip: vec4<f32>,
    // the face the instance draws, which is the layer of `faces` the level above is read from
    @location(0) @interpolate(flat) face: u32,
}

// A triangle that covers the target, once for each face: the instance index is the face.
@vertex
fn face_vertex(@builtin(vertex_index) index: u32, @builtin(instance_index) face: u32) -> FaceVertex {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    var out: FaceVertex;
    out.clip = vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
    out.face = face;
    return out;
}

// One bilinear read of the level above at the middle of the output texel, as a GPU blit makes a level: the average of the
// four texels under it where a side is even.  `faces` shows the level above as its level 0.
@fragment
fn face_downsample_fragment(input: FaceVertex) -> @location(0) vec4<f32> {
    let outs = vec2<f32>(max(vec2<i32>(textureDimensions(faces)) / 2, vec2<i32>(1)));
    return textureSampleLevel(faces, reader, input.clip.xy / outs, input.face, 0.0);
}

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

// The depth buffer's value in every colour channel with an opaque alpha, as GL reads a depth texture swizzled to luminance.
@fragment
fn depth_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let depth = textureLoad(depths, vec2<i32>(frag.xy), 0);
    return vec4<f32>(depth, depth, depth, 1.0);
}
