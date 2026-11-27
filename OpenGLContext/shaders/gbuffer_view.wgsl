// Reading the G-buffer a frame left (passes/webgpugbuffer.py): view-space positions from the frame's depth and the
// shading normal, as _gbuffer_inc.glsl does. A module that includes this declares `g_normal: texture_2d<f32>`, and
// octahedral.wgsl is in the module too.
//
// A module that includes this declares `scene_depth: texture_depth_2d` as well.
//
// Pixels and `uv` here are counted from the bottom left, as the arithmetic of the GL passes counts them; a texture's rows run from the
// top, so `flip_row` turns a pixel's row over where it is loaded. A pass written this way draws the pixels the GL pass draws.

fn flip_row(pixel: vec2<i32>) -> vec2<i32> {
    return vec2<i32>(pixel.x, i32(textureDimensions(scene_depth).y) - 1 - pixel.y);
}

fn depth_at(pixel: vec2<i32>) -> f32 {
    return textureLoad(scene_depth, flip_row(pixel), 0);
}

fn view_position(inverse_projection: mat4x4<f32>, uv: vec2<f32>, depth: f32) -> vec3<f32> {
    let p = inverse_projection * vec4<f32>(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0);
    return p.xyz / p.w;
}

fn view_normal_at(pixel: vec2<i32>) -> vec3<f32> {
    return decode_normal_octahedral(textureLoad(g_normal, flip_row(pixel), 0).rg);
}
