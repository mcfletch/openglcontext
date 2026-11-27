// The reflection rays of a frame filtered and accumulated: ssr_resolve.frag in WGSL (passes/webgpureflections.py), at the rays' size. Each
// ray takes the neighbouring rays weighted by their distance, depth, normal and roughness (radius growing with roughness), radiance and
// coverage together so a ray that missed pulls the coverage down and not the colour of its neighbours. The result is blended with the
// frame before, reprojected, within the range of the rays around the pixel.
//
// The module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file; pixels are counted from the bottom as gbuffer_view.wgsl says.

struct Ssr {
    inverse_projection: mat4x4<f32>,
    projection: mat4x4<f32>,
    eye_to_previous: mat4x4<f32>,
    params: vec4<f32>,
    sizes: vec4<f32>,
    history: vec4<f32>,                // x: 1 where there is a frame before, y: iterations, z: top level, w: weight of the new frame
}

@group(0) @binding(0) var<uniform> ssr: Ssr;
@group(1) @binding(0) var scene_depth: texture_depth_2d;
@group(1) @binding(1) var g_normal: texture_2d<f32>;
@group(1) @binding(2) var g_surface: texture_2d<f32>;
@group(1) @binding(3) var traced: texture_2d<f32>;
@group(1) @binding(4) var previous: texture_2d<f32>;
@group(1) @binding(5) var linear: sampler;

fn eye_distance(depth: f32) -> f32 {
    return -view_position(ssr.inverse_projection, vec2<f32>(0.5), depth).z;
}

@fragment
fn resolve_fragment(input: Screen) -> @location(0) vec4<f32> {
    // This is drawn at the rays' size, counted from the bottom: the pixel stands for the corner of its 2 x 2 block of the scene.
    let traced_size = vec2<i32>(textureDimensions(traced));
    let limit = traced_size - vec2<i32>(1);
    let pixel = vec2<i32>(i32(input.clip.x), limit.y - i32(input.clip.y));
    let source = pixel * 2;
    let surface = textureLoad(g_surface, flip_row(source), 0);
    let kind = surface.b * 255.0;
    let depth = depth_at(source);
    if (kind < 0.5 || kind > 4.5 || depth >= 1.0 || surface.r > ssr.params.x) { return vec4<f32>(0.0); }
    let n = view_normal_at(source);
    let z = eye_distance(depth);
    let roughness = surface.r;
    let sigma = mix(0.6, 1.6, clamp(roughness / max(ssr.params.x, 1e-3), 0.0, 1.0));
    var reach = 2;
    if (roughness < 0.25 * ssr.params.x) { reach = 1; }

    var sum = vec4<f32>(0.0);
    var total = 0.0;
    var low = vec4<f32>(1e9);
    var high = vec4<f32>(-1e9);
    for (var dy = -reach; dy <= reach; dy = dy + 1) {
        for (var dx = -reach; dx <= reach; dx = dx + 1) {
            let at = clamp(pixel + vec2<i32>(dx, dy), vec2<i32>(0), limit);
            let other = at * 2;
            let other_surface = textureLoad(g_surface, flip_row(other), 0);
            if (other_surface.b < 0.002) { continue; }
            let spatial = exp(-f32(dx * dx + dy * dy) / (2.0 * sigma * sigma));
            let dz = abs(eye_distance(depth_at(other)) - z);
            let depth_weight = exp(-dz / (0.03 * z + 0.02));
            let normal_weight = pow(max(dot(n, view_normal_at(other)), 0.0), 8.0);
            let rough_weight = exp(-abs(other_surface.r - roughness) * 8.0);
            let w = spatial * depth_weight * normal_weight * rough_weight + 1e-6;
            let ray = textureLoad(traced, vec2<i32>(at.x, limit.y - at.y), 0);
            sum = sum + w * ray;
            total = total + w;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                low = min(low, ray);
                high = max(high, ray);
            }
        }
    }
    var filtered = vec4<f32>(0.0);
    if (total > 1e-5) { filtered = sum / total; }

    // The frame before, found where this surface was.
    let p = view_position(ssr.inverse_projection, (vec2<f32>(source) + 0.5) * ssr.sizes.xy, depth);
    let before = ssr.eye_to_previous * vec4<f32>(p, 1.0);
    let previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (ssr.history.x > 0.5 && before.w > 0.0 && all(previous_uv >= vec2<f32>(0.0)) && all(previous_uv <= vec2<f32>(1.0))) {
        var earlier = textureSampleLevel(previous, linear, vec2<f32>(previous_uv.x, 1.0 - previous_uv.y), 0.0);
        let slack = 0.5 * (high - low) + 0.02;
        earlier = clamp(earlier, low - slack, high + slack);
        filtered = mix(earlier, filtered, ssr.history.w);
    }
    return filtered;
}
