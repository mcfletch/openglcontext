// Ambient occlusion applied to a lit frame, ao_apply.frag in WGSL (passes/webgpuambientocclusion.py). The G-buffer pass kept the
// image-based diffuse and specular light each surface reflects before any occlusion; this takes the part of each the
// occlusion hides out of the colour. Diffuse is scaled by the visibility with Jimenez's multi-bounce approximation,
// specular by the overlap of the visibility cone around the bent normal and the cone of the specular lobe around the
// reflection (Oat and Sander, "Ambient Aperture Lighting", 2007).
//
// The pass's module is fullscreen.wgsl, octahedral.wgsl, gbuffer_view.wgsl and this file. Pixels are counted from the bottom as gbuffer_view.wgsl says.

struct Ao {
    inverse_projection: mat4x4<f32>,
    params: vec4<f32>,                 // x: radius in metres, y: falloff range, z: frame number, w: intensity
    sizes: vec4<f32>,                  // xy: one texel of the scene, zw: one texel of the occlusion target
    projection: vec4<f32>,
}

@group(0) @binding(0) var<uniform> ao: Ao;
@group(1) @binding(0) var scene: texture_2d<f32>;
@group(1) @binding(1) var scene_depth: texture_depth_2d;
@group(1) @binding(2) var g_normal: texture_2d<f32>;
@group(1) @binding(3) var g_surface: texture_2d<f32>;
@group(1) @binding(4) var g_diffuse: texture_2d<f32>;
@group(1) @binding(5) var g_specular: texture_2d<f32>;
@group(1) @binding(6) var occlusion: texture_2d<f32>;

const PI: f32 = 3.14159265;

fn multi_bounce(visibility: f32, albedo: f32) -> f32 {
    let a = 2.0404 * albedo - 0.3324;
    let b = -4.7951 * albedo + 0.6417;
    let c = 2.7552 * albedo + 0.6903;
    return max(visibility, ((visibility * a + b) * visibility + c) * visibility);
}

// The area of the overlap of two caps of half-angles a and b, their axes delta apart, as a share of a cap of half-angle b.
fn cap_overlap(a: f32, b: f32, delta: f32) -> f32 {
    let low = abs(a - b);
    let whole = 2.0 * PI * (1.0 - cos(min(a, b)));
    if (delta >= a + b) { return 0.0; }
    var t = 0.0;
    if (delta > low) { t = (delta - low) / max(a + b - low, 1e-4); }
    let share = smoothstep(0.0, 1.0, 1.0 - t);
    return share * whole / max(2.0 * PI * (1.0 - cos(b)), 1e-4);
}

fn eye_distance(depth: f32) -> f32 {
    return -view_position(ao.inverse_projection, vec2<f32>(0.5), depth).z;
}

@fragment
fn apply_fragment(input: Screen) -> @location(0) vec4<f32> {
    let texel = vec2<i32>(input.clip.xy);
    let pixel = flip_row(texel);
    let colour = textureLoad(scene, texel, 0);
    let surface = textureLoad(g_surface, texel, 0);
    let kind = surface.b * 255.0;
    let depth = textureLoad(scene_depth, texel, 0);
    if (kind < 0.5 || depth >= 1.0) { return colour; }
    let n = view_normal_at(pixel);
    let z = eye_distance(depth);

    // The occlusion target is half the scene's size: its four nearest texels, weighted by how near they are
    // and how alike their surface is, so the occlusion does not bleed across a depth edge.
    let limit = vec2<i32>(textureDimensions(occlusion)) - vec2<i32>(1);
    let half_position = vec2<f32>(pixel) * 0.5;
    let base = vec2<i32>(floor(half_position));
    let f = half_position - vec2<f32>(base);
    var visibility = 0.0;
    var bent = vec3<f32>(0.0);
    var total = 0.0;
    for (var dy = 0; dy < 2; dy = dy + 1) {
        for (var dx = 0; dx < 2; dx = dx + 1) {
            let at = clamp(base + vec2<i32>(dx, dy), vec2<i32>(0), limit);
            let source = at * 2;
            let bilinear = select(f.x, 1.0 - f.x, dx == 0) * select(f.y, 1.0 - f.y, dy == 0);
            let dz = abs(eye_distance(depth_at(source)) - z);
            let depth_weight = exp(-dz / (0.03 * z + 0.02));
            let normal_weight = pow(max(dot(n, view_normal_at(source)), 0.0), 16.0);
            let w = bilinear * depth_weight * normal_weight + 1e-5;
            let taken = textureLoad(occlusion, vec2<i32>(at.x, limit.y - at.y), 0);
            visibility = visibility + w * taken.a;
            bent = bent + w * (taken.rgb * 2.0 - 1.0);
            total = total + w;
        }
    }
    visibility = pow(clamp(visibility / total, 0.0, 1.0), ao.params.w);
    if (dot(bent, bent) > 1e-8) { bent = normalize(bent); } else { bent = n; }
    // A surface seen edge on has too little of its area in a pixel for the search to read: its occlusion
    // fades out as the angle between its normal and the view closes to a right angle.
    let centre = (vec2<f32>(pixel) + 0.5) * ao.sizes.xy;
    let position = view_position(ao.inverse_projection, centre, depth);
    visibility = mix(1.0, visibility, smoothstep(0.0, 0.12, dot(n, normalize(-position))));
    // Where nothing occludes, the bent normal is the normal; it leans only as far as the occlusion says.
    bent = normalize(mix(n, bent, smoothstep(0.0, 0.3, 1.0 - visibility)));

    let diffuse_visible = multi_bounce(visibility, surface.a);
    var specular_visible = 1.0;
    if (kind < 4.5) {
        let r = reflect(normalize(position), n);
        let lobe = clamp(0.5 * PI * surface.r, 0.05, 0.5 * PI);
        let cone = asin(sqrt(clamp(visibility, 0.0, 1.0)));
        let delta = acos(clamp(dot(bent, r), -1.0, 1.0));
        // Against what the lobe overlaps of an open hemisphere: the part of a lobe that points below the
        // surface is not occlusion.
        let open_overlap = cap_overlap(0.5 * PI, lobe, acos(clamp(dot(n, r), -1.0, 1.0)));
        specular_visible = clamp(cap_overlap(cone, lobe, delta) / max(open_overlap, 1e-3), 0.0, 1.0);
    }
    let diffuse = textureLoad(g_diffuse, texel, 0).rgb;
    let specular = textureLoad(g_specular, texel, 0).rgb;
    let result = colour.rgb - (1.0 - diffuse_visible) * diffuse - (1.0 - specular_visible) * specular;
    return vec4<f32>(max(result, vec3<f32>(0.0)), colour.a);
}
