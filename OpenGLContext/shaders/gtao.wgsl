// Ground-truth ambient occlusion at half resolution, gtao.frag in WGSL (Jimenez, Wu, Pesce and Jarabo, "Practical Real-Time
// Strategies for Accurate Indirect Occlusion", 2016): two screen-space slices through each pixel, the horizon found on each
// side of each, and the cosine-weighted visible arc integrated. The output is the visibility in alpha and the bent normal
// (the cosine-weighted mean unoccluded direction, in view space) in rgb as 0.5 + 0.5 * direction.
//
// The pass's module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file. Pixels are counted from the bottom as gbuffer_view.wgsl says,
// so each texel of the target stands for the pixel the GL pass's does.

struct Ao {
    inverse_projection: mat4x4<f32>,   // eye from clip, for the projection the frame was drawn with
    params: vec4<f32>,                 // x: radius in metres, y: falloff range as a share of the radius, z: frame number
    sizes: vec4<f32>,                  // xy: one texel of the scene, zw: one texel of this target
    projection: vec4<f32>,             // x: projection[0][0], y: projection[1][1]
}

@group(0) @binding(0) var<uniform> ao: Ao;
@group(1) @binding(0) var scene_depth: texture_depth_2d;
@group(1) @binding(1) var g_normal: texture_2d<f32>;
@group(1) @binding(2) var g_surface: texture_2d<f32>;

const PI: f32 = 3.14159265;
const SLICES: i32 = 2;
const STEPS: i32 = 6;

fn gradient_noise(p: vec2<f32>) -> f32 {
    return fract(52.9829189 * fract(dot(p, vec2<f32>(0.06711056, 0.00583715))));
}

// The centre of the scene's texel that holds `at`: a depth is the depth of its texel's centre.
fn texel_centre(at: vec2<f32>) -> vec2<f32> {
    return (floor(at / ao.sizes.xy) + 0.5) * ao.sizes.xy;
}

// The depth of the scene's texel that holds `at`; the edge's texel past the edge.
fn horizon_depth(at: vec2<f32>) -> f32 {
    let extent = vec2<i32>(textureDimensions(scene_depth));
    return depth_at(clamp(vec2<i32>(floor(at / ao.sizes.xy)), vec2<i32>(0), extent - vec2<i32>(1)));
}

@fragment
fn search_fragment(input: Screen) -> @location(0) vec4<f32> {
    // The pixel the target's texel stands for is the corner of its 2 x 2 block, so its depth is read there and its position is that pixel's own.
    let half_height = (i32(textureDimensions(scene_depth).y) + 1) / 2;
    let pixel = vec2<i32>(i32(input.clip.x), half_height - 1 - i32(input.clip.y)) * 2;
    let centre = (vec2<f32>(pixel) + 0.5) * ao.sizes.xy;
    let depth = depth_at(pixel);
    let surface = textureLoad(g_surface, flip_row(pixel), 0).b * 255.0;
    if (surface < 0.5 || depth >= 1.0) { return vec4<f32>(0.5, 0.5, 1.0, 1.0); }
    let n = view_normal_at(pixel);
    let p = view_position(ao.inverse_projection, centre, depth);
    let v = normalize(-p);
    let radius = ao.params.x;
    let falloff_from = radius * (1.0 - ao.params.y);
    let falloff_mul = -1.0 / max(radius - falloff_from, 1e-4);
    let falloff_add = radius / max(radius - falloff_from, 1e-4);

    // The radius on the screen in pixels, from the vertical scale of the projection.
    let pixel_radius = clamp(radius * ao.projection.y * 0.5 / max(-p.z, 1e-3) / ao.sizes.y, 2.0, 96.0);
    let noise = gradient_noise(vec2<f32>(input.clip.x, f32(half_height) - input.clip.y) + 5.588238 * ao.params.z);
    let noise_step = fract(noise * 3.0 + 0.5 * ao.params.z);

    var visibility = 0.0;
    var bent = vec3<f32>(0.0);
    var bent_open = vec3<f32>(0.0);
    for (var slice = 0; slice < SLICES; slice = slice + 1) {
        let phi = (f32(slice) + noise) * PI / f32(SLICES);
        let omega = vec2<f32>(cos(phi), sin(phi));
        let direction = vec3<f32>(omega, 0.0);
        let ortho = direction - dot(direction, v) * v;
        let axis = normalize(cross(ortho, v));
        let projected_n = n - axis * dot(n, axis);
        var projected_length = length(projected_n);
        let sign_n = sign(dot(ortho, projected_n));
        let cos_n = clamp(dot(projected_n, v) / max(projected_length, 1e-4), 0.0, 1.0);
        let angle_n = sign_n * acos(cos_n);
        let low0 = cos(angle_n + PI * 0.5);
        let low1 = cos(angle_n - PI * 0.5);
        var horizon0 = low0;
        var horizon1 = low1;
        for (var tap = 0; tap < STEPS; tap = tap + 1) {
            var s = (f32(tap) + noise_step) / f32(STEPS);
            s = s * s + 0.01;
            let offset = omega * s * pixel_radius * ao.sizes.xy;
            let at0 = texel_centre(centre + offset);
            let at1 = texel_centre(centre - offset);
            let d0 = horizon_depth(at0);
            let d1 = horizon_depth(at1);
            var delta0 = vec3<f32>(0.0);
            if (d0 < 1.0) { delta0 = view_position(ao.inverse_projection, at0, d0) - p; }
            let dist0 = length(delta0);
            // A sample in the pixel's own texel is the surface itself and says nothing of its horizon.
            if (dist0 > 1e-3) {
                var shc = dot(delta0 / dist0, v);
                shc = mix(low0, shc, clamp(dist0 * falloff_mul + falloff_add, 0.0, 1.0));
                horizon0 = max(horizon0, shc);
            }
            var delta1 = vec3<f32>(0.0);
            if (d1 < 1.0) { delta1 = view_position(ao.inverse_projection, at1, d1) - p; }
            let dist1 = length(delta1);
            if (dist1 > 1e-3) {
                var shc = dot(delta1 / dist1, v);
                shc = mix(low1, shc, clamp(dist1 * falloff_mul + falloff_add, 0.0, 1.0));
                horizon1 = max(horizon1, shc);
            }
        }
        // Too dark at grazing angles without this, as in the reference
        projected_length = mix(projected_length, 1.0, 0.05);
        var h0 = -acos(clamp(horizon1, -1.0, 1.0));
        var h1 = acos(clamp(horizon0, -1.0, 1.0));
        h0 = angle_n + clamp(h0 - angle_n, -PI * 0.5, PI * 0.5);
        h1 = angle_n + clamp(h1 - angle_n, -PI * 0.5, PI * 0.5);
        let arc0 = (cos_n + 2.0 * h0 * sin(angle_n) - cos(2.0 * h0 - angle_n)) * 0.25;
        let arc1 = (cos_n + 2.0 * h1 * sin(angle_n) - cos(2.0 * h1 - angle_n)) * 0.25;
        visibility = visibility + projected_length * (arc0 + arc1);

        // The cosine-weighted direction over the visible arc [h0, h1], in the plane of v and the slice.
        let tangent = normalize(ortho);
        let along_v = 0.5 * (0.5 * (sin(2.0 * h1 - angle_n) - sin(2.0 * h0 - angle_n)) + (h1 - h0) * cos(angle_n));
        let along_t = 0.5 * (-0.5 * (cos(2.0 * h1 - angle_n) - cos(2.0 * h0 - angle_n)) + (h1 - h0) * sin(angle_n));
        bent = bent + projected_length * (along_v * v + along_t * tangent);
        bent_open = bent_open + projected_length * (0.5 * PI) * (cos(angle_n) * v + sin(angle_n) * tangent);
    }
    visibility = clamp(visibility / f32(SLICES), 0.0, 1.0);
    // Slices through v see the normal's projection, which leans towards v; what the occluders take away
    // from an open hemisphere is added to the normal instead of the sum being used as it is.
    bent = normalize(n + (bent - bent_open) / (f32(SLICES) * 0.5 * PI));
    return vec4<f32>(bent * 0.5 + 0.5, visibility);
}
