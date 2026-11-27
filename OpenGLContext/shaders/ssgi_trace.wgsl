// Screen-space diffuse bounce light at half resolution: ssgi_trace.frag in WGSL (passes/webgpugi.py). Two slices through each pixel, a
// search along each side of them as ambient occlusion's: a sample above the horizon found so far is a surface the pixel sees, and it
// lends its colour from the frame before, taken where it was a frame ago, weighted by the cosine of the angle it makes with the normal
// and by a falloff with distance. The output is the mean radiance of what the pixel sees, multiplied by the share of its
// cosine-weighted hemisphere that was seen (the coverage), in rgb, and the coverage in alpha.
//
// The module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file; pixels and `uv` are counted from the bottom as
// gbuffer_view.wgsl says, and the previous frame's colour is read with its rows turned over.

struct Ssgi {
    inverse_projection: mat4x4<f32>,
    eye_to_previous: mat4x4<f32>,      // eye of this frame to the clip of the frame before
    params: vec4<f32>,                 // x: radius in metres, y: frame number, z: 1 where there is a frame before
    sizes: vec4<f32>,                  // xy: one texel of the scene, zw: one texel of this target
    projection: vec4<f32>,             // x: projection[0][0], y: projection[1][1]
}

@group(0) @binding(0) var<uniform> ssgi: Ssgi;
@group(1) @binding(0) var scene_depth: texture_depth_2d;
@group(1) @binding(1) var g_normal: texture_2d<f32>;
@group(1) @binding(2) var g_surface: texture_2d<f32>;
@group(1) @binding(3) var previous_colour: texture_2d<f32>;
@group(1) @binding(4) var linear: sampler;

const PI: f32 = 3.14159265;
const SLICES: i32 = 2;
const STEPS: i32 = 5;

fn gradient_noise(p: vec2<f32>) -> f32 {
    return fract(52.9829189 * fract(dot(p, vec2<f32>(0.06711056, 0.00583715))));
}

fn texel_centre(at: vec2<f32>) -> vec2<f32> {
    return (floor(at / ssgi.sizes.xy) + 0.5) * ssgi.sizes.xy;
}

// The scene's texel that holds `at`; the edge's texel past the edge.
fn texel_at(at: vec2<f32>) -> vec2<i32> {
    let extent = vec2<i32>(textureDimensions(scene_depth));
    return clamp(vec2<i32>(floor(at / ssgi.sizes.xy)), vec2<i32>(0), extent - vec2<i32>(1));
}

@fragment
fn trace_fragment(input: Screen) -> @location(0) vec4<f32> {
    let half_height = (i32(textureDimensions(scene_depth).y) + 1) / 2;
    let pixel = vec2<i32>(i32(input.clip.x), half_height - 1 - i32(input.clip.y)) * 2;
    let kind = textureLoad(g_surface, flip_row(pixel), 0).b * 255.0;
    let depth = depth_at(pixel);
    if (ssgi.params.z < 0.5 || kind < 0.5 || depth >= 1.0) { return vec4<f32>(0.0); }
    let n = view_normal_at(pixel);
    let centre = (vec2<f32>(pixel) + 0.5) * ssgi.sizes.xy;
    let p = view_position(ssgi.inverse_projection, centre, depth);
    let v = normalize(-p);
    let radius = ssgi.params.x;
    let pixel_radius = clamp(radius * ssgi.projection.y * 0.5 / max(-p.z, 1e-3) / ssgi.sizes.y, 2.0, 160.0);
    let noise = gradient_noise(vec2<f32>(input.clip.x, f32(half_height) - input.clip.y) + 5.588238 * ssgi.params.y);
    let noise_step = fract(noise * 3.0 + 0.5 * ssgi.params.y);

    var gathered = vec3<f32>(0.0);
    var seen = 0.0;
    var possible = 0.0;
    for (var slice = 0; slice < SLICES; slice = slice + 1) {
        let phi = (f32(slice) + noise) * PI / f32(SLICES);
        let omega = vec2<f32>(cos(phi), sin(phi));
        for (var side = 0; side < 2; side = side + 1) {
            let direction = select(-1.0, 1.0, side == 0);
            var horizon = -1.0;
            for (var tap = 0; tap < STEPS; tap = tap + 1) {
                var s = (f32(tap) + noise_step) / f32(STEPS);
                s = s * s + 0.01;
                let at = texel_centre(centre + direction * omega * s * pixel_radius * ssgi.sizes.xy);
                let d = depth_at(texel_at(at));
                let weight_possible = max(dot(n, normalize(vec3<f32>(omega * direction, 0.0))), 0.15) * (1.0 - s);
                possible = possible + weight_possible;
                if (d >= 1.0 || any(at < vec2<f32>(0.0)) || any(at > vec2<f32>(1.0))) { continue; }
                let delta = view_position(ssgi.inverse_projection, at, d) - p;
                let dist = length(delta);
                if (dist < 1e-3 || dist > radius) { continue; }
                let l = delta / dist;
                let cos_horizon = dot(l, v);
                // behind a surface already found on this side
                if (cos_horizon <= horizon) { continue; }
                horizon = cos_horizon;
                let cos_n = dot(n, l);
                let ns = view_normal_at(texel_at(at));
                let cos_s = dot(ns, -l);
                if (cos_n <= 0.0 || cos_s <= 0.0) { continue; }
                let w = cos_n * cos_s * (1.0 - dist / radius);
                let before = ssgi.eye_to_previous * vec4<f32>(p + delta, 1.0);
                let previous_uv = before.xy / before.w * 0.5 + 0.5;
                if (before.w <= 0.0 || any(previous_uv < vec2<f32>(0.0)) || any(previous_uv > vec2<f32>(1.0))) { continue; }
                var radiance = textureSampleLevel(previous_colour, linear, vec2<f32>(previous_uv.x, 1.0 - previous_uv.y), 0.0).rgb;
                radiance = radiance * min(1.0, 16.0 / max(dot(radiance, vec3<f32>(0.2126, 0.7152, 0.0722)), 1e-4));
                gathered = gathered + w * radiance;
                seen = seen + w;
            }
        }
    }
    let coverage = clamp(seen / max(possible, 1e-4), 0.0, 1.0);
    var mean = vec3<f32>(0.0);
    if (seen > 1e-5) { mean = gathered / seen; }
    return vec4<f32>(mean * coverage, coverage);
}
