// Reflections applied to a lit frame: ssr_apply.frag in WGSL (passes/webgpureflections.py). Where the filtered rays cover a pixel, the
// part of its image-based specular light they cover is replaced by what they found, which the specular lobe weights as it weights the
// environment. What is left of the image-based specular light is written for ambient occlusion to scale: a reflection of the scene
// is not occluded.
//
// The module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file; pixels are counted from the bottom as gbuffer_view.wgsl says.

struct Ssr {
    inverse_projection: mat4x4<f32>,
    projection: mat4x4<f32>,
    eye_to_previous: mat4x4<f32>,
    params: vec4<f32>,
    sizes: vec4<f32>,
    history: vec4<f32>,
}

@group(0) @binding(0) var<uniform> ssr: Ssr;
@group(1) @binding(0) var scene: texture_2d<f32>;
@group(1) @binding(1) var g_surface: texture_2d<f32>;
@group(1) @binding(2) var g_specular: texture_2d<f32>;
@group(1) @binding(3) var g_weight: texture_2d<f32>;
@group(1) @binding(4) var reflection: texture_2d<f32>;
@group(1) @binding(5) var scene_depth: texture_depth_2d;
@group(1) @binding(6) var g_normal: texture_2d<f32>;

struct Applied {
    @location(0) colour: vec4<f32>,
    @location(1) specular: vec4<f32>,
}

fn eye_distance(depth: f32) -> f32 {
    return -view_position(ssr.inverse_projection, vec2<f32>(0.5), depth).z;
}

@fragment
fn apply_fragment(input: Screen) -> Applied {
    let texel = vec2<i32>(input.clip.xy);
    let colour = textureLoad(scene, texel, 0);
    let surface = textureLoad(g_surface, texel, 0);
    let specular = textureLoad(g_specular, texel, 0).rgb;
    let kind = surface.b * 255.0;
    var out: Applied;
    if (kind < 0.5 || kind > 4.5) {
        out.colour = colour;
        out.specular = vec4<f32>(specular, 1.0);
        return out;
    }
    // Reflections fade out over the last fifth of the roughness they are asked for.
    let fade = 1.0 - smoothstep(0.8 * ssr.params.x, ssr.params.x, surface.r);
    // The reflections are half the scene's size: their four nearest texels, weighted by how near they are and how alike their surface is.
    let pixel = flip_row(texel);
    let depth = depth_at(pixel);
    let n = view_normal_at(pixel);
    let z = eye_distance(depth);
    let limit = vec2<i32>(textureDimensions(reflection)) - vec2<i32>(1);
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
            found = found + w * textureLoad(reflection, vec2<i32>(at.x, limit.y - at.y), 0);
            total = total + w;
        }
    }
    found = found / total;
    let coverage = clamp(found.a, 0.0, 1.0) * fade;
    let weight = textureLoad(g_weight, texel, 0).rgb;
    let result = colour.rgb - coverage * specular + found.rgb * fade * weight;
    out.colour = vec4<f32>(max(result, vec3<f32>(0.0)), colour.a);
    out.specular = vec4<f32>((1.0 - coverage) * specular, 1.0);
    return out;
}
