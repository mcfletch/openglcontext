// Bounce light applied to a lit frame: ssgi_apply.frag in WGSL (passes/webgpugi.py). Where the filtered estimates cover a pixel, the part of
// its image-based diffuse light they cover is replaced by the colour of what it sees, which the surface's diffuse colour multiplies. What
// the environment still supplies is written for ambient occlusion to scale.
//
// The module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file; pixels are counted from the bottom as gbuffer_view.wgsl says.

struct Ssgi {
    inverse_projection: mat4x4<f32>,
    eye_to_previous: mat4x4<f32>,
    params: vec4<f32>,
    sizes: vec4<f32>,
    projection: vec4<f32>,
}

@group(0) @binding(0) var<uniform> ssgi: Ssgi;
@group(1) @binding(0) var scene: texture_2d<f32>;
@group(1) @binding(1) var scene_depth: texture_depth_2d;
@group(1) @binding(2) var g_normal: texture_2d<f32>;
@group(1) @binding(3) var g_surface: texture_2d<f32>;
@group(1) @binding(4) var g_diffuse: texture_2d<f32>;
@group(1) @binding(5) var g_colour: texture_2d<f32>;
@group(1) @binding(6) var bounce: texture_2d<f32>;

struct Applied {
    @location(0) colour: vec4<f32>,
    @location(1) diffuse: vec4<f32>,
}

fn eye_distance(depth: f32) -> f32 {
    return -view_position(ssgi.inverse_projection, vec2<f32>(0.5), depth).z;
}

@fragment
fn apply_fragment(input: Screen) -> Applied {
    let texel = vec2<i32>(input.clip.xy);
    let pixel = flip_row(texel);
    let colour = textureLoad(scene, texel, 0);
    let ambient = textureLoad(g_diffuse, texel, 0).rgb;
    let kind = textureLoad(g_surface, texel, 0).b * 255.0;
    var out: Applied;
    if (kind < 0.5) {
        out.colour = colour;
        out.diffuse = vec4<f32>(ambient, 1.0);
        return out;
    }
    let depth = depth_at(pixel);
    let n = view_normal_at(pixel);
    let z = eye_distance(depth);
    let limit = vec2<i32>(textureDimensions(bounce)) - vec2<i32>(1);
    let half_position = vec2<f32>(pixel) * 0.5;
    let base = vec2<i32>(floor(half_position));
    let f = half_position - vec2<f32>(base);
    var found = vec4<f32>(0.0);
    var total = 0.0;
    for (var dy = 0; dy < 2; dy = dy + 1) {
        for (var dx = 0; dx < 2; dx = dx + 1) {
            let at = clamp(base + vec2<i32>(dx, dy), vec2<i32>(0), limit);
            let other = at * 2;
            let bilinear = select(f.x, 1.0 - f.x, dx == 0) * select(f.y, 1.0 - f.y, dy == 0);
            let dz = abs(eye_distance(depth_at(other)) - z);
            let w = bilinear * exp(-dz / (0.03 * z + 0.02)) * pow(max(dot(n, view_normal_at(other)), 0.0), 16.0) + 1e-5;
            found = found + w * textureLoad(bounce, vec2<i32>(at.x, limit.y - at.y), 0);
            total = total + w;
        }
    }
    found = found / total;
    let coverage = clamp(found.a, 0.0, 1.0);
    let diffuse_colour = textureLoad(g_colour, texel, 0).rgb;
    let result = colour.rgb - coverage * ambient + diffuse_colour * found.rgb;
    out.colour = vec4<f32>(max(result, vec3<f32>(0.0)), colour.a);
    out.diffuse = vec4<f32>((1.0 - coverage) * ambient, 1.0);
    return out;
}
