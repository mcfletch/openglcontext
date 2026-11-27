// Screen-space reflections at half resolution, one ray a pixel: ssr_trace.frag in WGSL (passes/webgpureflections.py).
// The ray is a GGX visible-normal sample (Heitz 2018) reflected about the surface, traced through the nearest-depth
// pyramid (Uludag, GPU Pro 5), and the colour is the previous frame's, taken where the hit was a frame ago. The output is
// the radiance multiplied by the coverage in rgb, and the coverage in alpha: 1 for a hit, 0 for a miss, fading over the edge
// of the screen.
//
// The module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file. Pixels, `uv` and the pyramid's rows are counted from
// the bottom as gbuffer_view.wgsl says; the previous frame's textures are read with their rows turned over.

struct Ssr {
    inverse_projection: mat4x4<f32>,   // eye from clip, for the projection the frame was drawn with
    projection: mat4x4<f32>,           // clip from eye
    eye_to_previous: mat4x4<f32>,      // eye of this frame to the clip of the frame before
    params: vec4<f32>,                 // x: roughness above which there is no reflection, y: thickness in metres, z: frame, w: reach in metres
    sizes: vec4<f32>,                  // xy: one texel of the scene, zw: one texel of this target
    history: vec4<f32>,                // x: 1 where there is a frame before, y: iterations the trace may take, z: the top level of the traversal
}

@group(0) @binding(0) var<uniform> ssr: Ssr;
@group(1) @binding(0) var scene_depth: texture_depth_2d;
@group(1) @binding(1) var g_normal: texture_2d<f32>;
@group(1) @binding(2) var g_surface: texture_2d<f32>;
@group(1) @binding(3) var pyramid: texture_2d<f32>;
@group(1) @binding(4) var previous_colour: texture_2d<f32>;
@group(1) @binding(5) var previous_depth: texture_2d<f32>;
@group(1) @binding(6) var linear: sampler;

const PI: f32 = 3.14159265;
const MAX_ITERATIONS: i32 = 64;

fn gradient_noise(p: vec2<f32>) -> f32 {
    return fract(52.9829189 * fract(dot(p, vec2<f32>(0.06711056, 0.00583715))));
}

// A direction from the distribution of the normals visible from `view`, both in the surface's frame (z is the normal).
fn sample_visible_normal(view: vec3<f32>, alpha: f32, u: vec2<f32>) -> vec3<f32> {
    let h = normalize(vec3<f32>(alpha * view.x, alpha * view.y, view.z));
    let lensq = h.x * h.x + h.y * h.y;
    var t1 = vec3<f32>(1.0, 0.0, 0.0);
    if (lensq > 0.0) { t1 = vec3<f32>(-h.y, h.x, 0.0) * inverseSqrt(lensq); }
    let t2 = cross(h, t1);
    let r = sqrt(u.x);
    let phi = 2.0 * PI * u.y;
    let a = r * cos(phi);
    var b = r * sin(phi);
    let s = 0.5 * (1.0 + h.z);
    b = (1.0 - s) * sqrt(max(1.0 - a * a, 0.0)) + s * b;
    let n = a * t1 + b * t2 + sqrt(max(1.0 - a * a - b * b, 0.0)) * h;
    return normalize(vec3<f32>(alpha * n.x, alpha * n.y, max(0.0, n.z)));
}

// The scene point on the screen: uv and depth in [0, 1] of a point in the eye's space.
fn screen_of(eye: vec3<f32>) -> vec3<f32> {
    let clip = ssr.projection * vec4<f32>(eye, 1.0);
    let ndc = clip.xyz / clip.w;
    return vec3<f32>(ndc.xy * 0.5 + 0.5, ndc.z * 0.5 + 0.5);
}

fn cell_count(level: i32) -> vec2<f32> {
    let dims = textureDimensions(scene_depth);
    let shift = vec2<u32>(u32(level));
    return vec2<f32>(max(dims >> shift, vec2<u32>(1u)));
}

// The nearest depth of a cell of the traversal's level: level 0 is the scene's depth, level n the pyramid's n - 1.
fn nearest_at(cell: vec2<i32>, level: i32) -> f32 {
    if (level == 0) { return depth_at(cell); }
    return textureLoad(pyramid, min(cell, vec2<i32>(textureDimensions(pyramid, level - 1)) - vec2<i32>(1)), level - 1).r;
}

fn to_cell_boundary(o: vec3<f32>, d: vec3<f32>, cell: vec2<f32>, cells: vec2<f32>, direction: vec2<f32>) -> vec3<f32> {
    let boundary = (cell + max(direction, vec2<f32>(0.0))) / cells + direction * 1e-5;
    let t = (boundary - o.xy) / d.xy;
    return o + d * min(t.x, t.y);
}

fn eye_depth(depth: f32) -> f32 {
    return -view_position(ssr.inverse_projection, vec2<f32>(0.5), depth).z;
}

@fragment
fn trace_fragment(input: Screen) -> @location(0) vec4<f32> {
    let extent = vec2<i32>(textureDimensions(scene_depth));
    let half_height = (extent.y + 1) / 2;
    let pixel = vec2<i32>(i32(input.clip.x), half_height - 1 - i32(input.clip.y)) * 2;
    let surface = textureLoad(g_surface, flip_row(pixel), 0);
    let kind = surface.b * 255.0;
    let roughness = surface.r;
    let depth = depth_at(pixel);
    if (ssr.history.x < 0.5 || kind < 0.5 || kind > 4.5 || depth >= 1.0 || roughness > ssr.params.x) { return vec4<f32>(0.0); }
    let n = view_normal_at(pixel);
    let p = view_position(ssr.inverse_projection, (vec2<f32>(pixel) + 0.5) * ssr.sizes.xy, depth);
    let incident = normalize(p);

    // A visible normal for this pixel's roughness, in the frame of n, and the reflection about it.
    var up = vec3<f32>(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.99) { up = vec3<f32>(0.0, 0.0, 1.0); }
    let tangent = normalize(cross(up, n));
    let bitangent = cross(n, tangent);
    let view = vec3<f32>(dot(-incident, tangent), dot(-incident, bitangent), dot(-incident, n));
    let noise = ssr.params.z;
    let frag_pos = vec2<f32>(input.clip.x, f32(half_height) - input.clip.y);
    let u = vec2<f32>(gradient_noise(frag_pos + 5.588238 * noise), gradient_noise(frag_pos.yx * 1.7 + 11.2 * noise + 3.0));
    let alpha = max(roughness * roughness, 1e-3);
    let h = sample_visible_normal(view, alpha, u);
    let r = reflect(incident, normalize(h.x * tangent + h.y * bitangent + h.z * n));
    if (dot(r, n) <= 0.0) { return vec4<f32>(0.0); }

    // The ray as a segment on the screen, from the surface to where it leaves the reach or the near plane.
    let start3 = p + n * 0.01 * max(-p.z, 1.0);
    var reach = ssr.params.w;
    if (r.z > 0.0) { reach = min(reach, max(-start3.z - 0.05, 0.0) / r.z); }
    let s0 = screen_of(start3);
    let s1 = screen_of(start3 + r * reach);
    let d = s1 - s0;
    // The ray comes towards the camera or lies in the plane of the screen.
    if (d.z <= 1e-7 || reach <= 0.0) { return vec4<f32>(0.0); }

    // Through the pyramid: into the cell the ray starts in, then across the cells it is clear of, and down
    // a level where it passes behind a cell's nearest surface.
    let top = i32(ssr.history.z);
    let direction = vec2<f32>(select(-1.0, 1.0, d.x >= 0.0), select(-1.0, 1.0, d.y >= 0.0));
    var level = min(2, top);
    var ray = to_cell_boundary(s0, d, floor(s0.xy * cell_count(level)), cell_count(level), direction);
    let iterations = i32(min(ssr.history.y, f32(MAX_ITERATIONS)));
    for (var i = 0; i < MAX_ITERATIONS; i = i + 1) {
        if (i >= iterations || level < 0) { break; }
        if (any(ray.xy < vec2<f32>(0.0)) || any(ray.xy >= vec2<f32>(1.0)) || ray.z >= 1.0) { break; }
        if (dot(ray - s1, d) > 0.0) { break; }
        let cells = cell_count(level);
        let old_cell = floor(ray.xy * cells);
        let nearest = nearest_at(vec2<i32>(old_cell), level);
        var next = ray;
        if (nearest > ray.z) { next = ray + d * ((nearest - ray.z) / d.z); }
        let new_cell = floor(next.xy * cells);
        if (any(old_cell != new_cell)) {
            next = to_cell_boundary(ray, d, old_cell, cells, direction);
            level = min(top, level + 2);
        }
        ray = next;
        level = level - 1;
    }
    let found = level < 0 && all(ray.xy >= vec2<f32>(0.0)) && all(ray.xy < vec2<f32>(1.0));
    if (!found) { return vec4<f32>(0.0); }

    // A hit behind a surface by more than its thickness is the ray passing under it.
    let hit_pixel = clamp(vec2<i32>(ray.xy * vec2<f32>(extent)), vec2<i32>(0), extent - vec2<i32>(1));
    let surface_depth = depth_at(hit_pixel);
    if (eye_depth(min(ray.z, 0.999999)) - eye_depth(surface_depth) > ssr.params.y) { return vec4<f32>(0.0); }

    // The colour the hit had a frame ago.
    let hit_eye = view_position(ssr.inverse_projection, ray.xy, surface_depth);
    let before = ssr.eye_to_previous * vec4<f32>(hit_eye, 1.0);
    let previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (before.w <= 0.0 || any(previous_uv < vec2<f32>(0.0)) || any(previous_uv > vec2<f32>(1.0))) { return vec4<f32>(0.0); }
    // What was at that place a frame ago must be the surface the hit is on, or the hit is something that has
    // since moved or been uncovered.
    // The frame before's depth is its pyramid's first level, whose rows run from the bottom.
    let texture_uv = vec2<f32>(previous_uv.x, 1.0 - previous_uv.y);
    let depth_extent = vec2<i32>(textureDimensions(previous_depth, 0));
    let depth_then = textureLoad(previous_depth, clamp(vec2<i32>(previous_uv * vec2<f32>(depth_extent)), vec2<i32>(0), depth_extent - vec2<i32>(1)), 0).r;
    let depth_now = before.z / before.w * 0.5 + 0.5;
    if (depth_then < 1.0 && abs(eye_depth(min(depth_now, 0.999999)) - eye_depth(depth_then)) > ssr.params.y) { return vec4<f32>(0.0); }
    var radiance = textureSampleLevel(previous_colour, linear, texture_uv, 0.0).rgb;
    // Bright samples are clamped so a firefly does not compound through the frame to frame loop.
    let luminance = dot(radiance, vec3<f32>(0.2126, 0.7152, 0.0722));
    radiance = radiance * min(1.0, 32.0 / max(luminance, 1e-4));
    let edge = min(ray.xy, 1.0 - ray.xy);
    let coverage = smoothstep(0.0, 0.08, min(edge.x, edge.y));
    return vec4<f32>(radiance * coverage, coverage);
}
