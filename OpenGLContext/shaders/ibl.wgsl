// The environment probe's passes in WGSL, for a WebGPU context: the shaders ibl_env.frag,
// ibl_equirect.frag, ibl_irradiance.frag, ibl_prefilter.frag, ibl_resample.frag and ibl_brdf.frag
// are for GL.  Each entry point draws one face of one mip level of a cube, or the BRDF table, as
// a full-screen triangle.
//
// A face texel's row j is the cube map's t of (j + 0.5) / size on both APIs, so the face's
// direction is worked out from the fragment's own position, which counts rows from the top:
// _cubemap_inc.glsl's faceDir of uv = position / size.

struct Params {
    // The columns of the turn: a direction d reads the environment at (dot(d, turn0), dot(d, turn1), dot(d, turn2)).
    turn0: vec4<f32>,
    turn1: vec4<f32>,
    turn2: vec4<f32>,
    // rgb: what each channel of the environment is multiplied by
    scale: vec4<f32>,
    // x: the face, y: the perceptual roughness, z: the side of the environment cube in texels, w: the side of the target in texels
    args: vec4<f32>,
    // x: the level of the environment cube the light's chain is read at
    lod: vec4<f32>,
}

@group(0) @binding(0) var<uniform> params: Params;
@group(1) @binding(0) var equirect_map: texture_2d<f32>;
@group(1) @binding(1) var env_sampler: sampler;
@group(1) @binding(2) var env_cube: texture_cube_array<f32>;

const PI: f32 = 3.14159265358979;
// A ceiling on one sample of the environment: an outdoor panorama's sun can be infinite.
const RADIANCE_CLAMP: f32 = 50.0;
const INV_ATAN: vec2<f32> = vec2<f32>(0.1591549, 0.3183099);

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

fn face_direction(face: i32, frag: vec4<f32>) -> vec3<f32> {
    return texel_direction(face, frag.xy, params.args.w);
}

// The direction of the point `at` (in texels from the face's top left) of a face that is `side` texels across.
fn texel_direction(face: i32, at: vec2<f32>, side: f32) -> vec3<f32> {
    let st = at / side * 2.0 - 1.0;
    var d: vec3<f32>;
    if (face == 0) { d = vec3<f32>(1.0, -st.y, -st.x); }
    else if (face == 1) { d = vec3<f32>(-1.0, -st.y, st.x); }
    else if (face == 2) { d = vec3<f32>(st.x, 1.0, st.y); }
    else if (face == 3) { d = vec3<f32>(st.x, -1.0, -st.y); }
    else if (face == 4) { d = vec3<f32>(st.x, -st.y, 1.0); }
    else { d = vec3<f32>(-st.x, -st.y, -1.0); }
    return normalize(d);
}

fn turned(d: vec3<f32>) -> vec3<f32> {
    return vec3<f32>(dot(d, params.turn0.xyz), dot(d, params.turn1.xyz), dot(d, params.turn2.xyz));
}

fn dir_to_equirect(d: vec3<f32>) -> vec2<f32> {
    return vec2<f32>(atan2(d.z, d.x) * INV_ATAN.x + 0.5, acos(clamp(d.y, -1.0, 1.0)) * INV_ATAN.y);
}

// A neutral studio: bright above, dark below, with three bright soft panels (ibl_env.frag).
fn studio_env(d: vec3<f32>) -> vec3<f32> {
    let t = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);
    let sky = vec3<f32>(0.55, 0.56, 0.58);
    let horizon = vec3<f32>(0.32, 0.32, 0.33);
    let ground = vec3<f32>(0.03, 0.03, 0.03);
    var c = mix(horizon, sky, smoothstep(0.45, 1.0, t));
    c = mix(c, ground, smoothstep(0.45, 0.0, t));
    let key = normalize(vec3<f32>(0.45, 0.75, 0.55));
    let fill = normalize(vec3<f32>(-0.75, 0.35, 0.30));
    let rim = normalize(vec3<f32>(0.15, 0.45, -0.90));
    let k = max(dot(d, key), 0.0);
    let f = max(dot(d, fill), 0.0);
    let r = max(dot(d, rim), 0.0);
    c = c + 7.0 * pow(k, 60.0) + 1.6 * pow(k, 10.0);
    c = c + 3.0 * pow(f, 40.0) + 0.7 * pow(f, 8.0);
    c = c + 4.5 * pow(r, 90.0);
    return c;
}

@fragment
fn studio_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    return vec4<f32>(studio_env(face_direction(i32(params.args.x), frag)), 1.0);
}

@fragment
fn equirect_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let d = face_direction(i32(params.args.x), frag);
    return vec4<f32>(textureSample(equirect_map, env_sampler, dir_to_equirect(d)).rgb, 1.0);
}

// A cube drawn on the device (a GeneratedCubeMapTexture) as the environment's first level.
@fragment
fn cube_copy_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let d = face_direction(i32(params.args.x), frag);
    return vec4<f32>(textureSample(env_cube, env_sampler, d, 0).rgb, 1.0);
}

// A level of a face is the average of the four texels of the level above it that it covers.  The level above is the cube
// bound as env_cube from that level, read by the direction of each texel's centre with a nearest sampler, which answers that texel.
@fragment
fn downsample_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let face = i32(params.args.x);
    let at = floor(frag.xy) * 2.0;
    let side = params.args.w * 2.0;
    let sum = textureSampleLevel(env_cube, env_sampler, texel_direction(face, at + vec2<f32>(0.5, 0.5), side), 0, 0.0)
            + textureSampleLevel(env_cube, env_sampler, texel_direction(face, at + vec2<f32>(1.5, 0.5), side), 0, 0.0)
            + textureSampleLevel(env_cube, env_sampler, texel_direction(face, at + vec2<f32>(0.5, 1.5), side), 0, 0.0)
            + textureSampleLevel(env_cube, env_sampler, texel_direction(face, at + vec2<f32>(1.5, 1.5), side), 0, 0.0);
    return sum * 0.25;
}

// The cosine-weighted hemisphere about each direction of the environment: the diffuse irradiance over pi.
@fragment
fn irradiance_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let n = face_direction(i32(params.args.x), frag);
    var up = vec3<f32>(1.0, 0.0, 0.0);
    if (abs(n.y) < 0.999) { up = vec3<f32>(0.0, 1.0, 0.0); }
    let right = normalize(cross(up, n));
    up = normalize(cross(n, right));
    var irradiance = vec3<f32>(0.0);
    var samples = 0.0;
    let step = 0.025;
    for (var phi = 0.0; phi < 2.0 * PI; phi = phi + step) {
        for (var theta = 0.0; theta < 0.5 * PI; theta = theta + step) {
            let tangent = cos(phi) * right + sin(phi) * up;
            let sample_vector = cos(theta) * n + sin(theta) * tangent;
            let radiance = min(textureSample(env_cube, env_sampler, turned(sample_vector), 0).rgb * params.scale.rgb,
                               vec3<f32>(RADIANCE_CLAMP));
            irradiance = irradiance + radiance * cos(theta) * sin(theta);
            samples = samples + 1.0;
        }
    }
    return vec4<f32>(PI * irradiance / max(samples, 1.0), 1.0);
}

fn radical_inverse(index: u32) -> f32 {
    return f32(reverseBits(index)) * 2.3283064365386963e-10;
}

fn hammersley(index: u32, count: u32) -> vec2<f32> {
    return vec2<f32>(f32(index) / f32(count), radical_inverse(index));
}

// A half vector drawn from the GGX distribution of `alpha` (the roughness squared) about `n`.
fn importance_sample_ggx(xi: vec2<f32>, n: vec3<f32>, alpha: f32) -> vec3<f32> {
    let phi = 2.0 * PI * xi.x;
    let cos_theta = sqrt((1.0 - xi.y) / (1.0 + (alpha * alpha - 1.0) * xi.y));
    let sin_theta = sqrt(1.0 - cos_theta * cos_theta);
    let h = vec3<f32>(cos(phi) * sin_theta, sin(phi) * sin_theta, cos_theta);
    var up = vec3<f32>(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.999) { up = vec3<f32>(0.0, 0.0, 1.0); }
    let tangent = normalize(cross(up, n));
    let bitangent = cross(n, tangent);
    return normalize(tangent * h.x + bitangent * h.y + n * h.z);
}

fn d_ggx(n_dot_h: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    return a2 / max(PI * d * d, 1e-7);
}

const PREFILTER_SAMPLES: u32 = 128u;

// The environment filtered by the GGX lobe of one roughness, the level of the specular chain it is drawn into.
@fragment
fn prefilter_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let n = face_direction(i32(params.args.x), frag);
    let v = n;
    let roughness = params.args.y;
    let alpha = roughness * roughness;
    var prefiltered = vec3<f32>(0.0);
    var total = 0.0;
    for (var i = 0u; i < PREFILTER_SAMPLES; i = i + 1u) {
        let xi = hammersley(i, PREFILTER_SAMPLES);
        let h = importance_sample_ggx(xi, n, alpha);
        let l = normalize(2.0 * dot(v, h) * h - v);
        let n_dot_l = max(dot(n, l), 0.0);
        if (n_dot_l > 0.0) {
            let n_dot_h = max(dot(n, h), 0.0);
            let d = d_ggx(n_dot_h, alpha);
            let pdf = d * n_dot_h / (4.0 * max(dot(h, v), 1e-4)) + 1e-4;
            let texel_solid_angle = 4.0 * PI / (6.0 * params.args.z * params.args.z);
            let sample_solid_angle = 1.0 / (f32(PREFILTER_SAMPLES) * pdf);
            var mip = 0.0;
            if (roughness != 0.0) { mip = 0.5 * log2(sample_solid_angle / texel_solid_angle); }
            let radiance = min(textureSampleLevel(env_cube, env_sampler, turned(l), 0, mip).rgb * params.scale.rgb,
                               vec3<f32>(RADIANCE_CLAMP));
            prefiltered = prefiltered + radiance * n_dot_l;
            total = total + n_dot_l;
        }
    }
    return vec4<f32>(prefiltered / max(total, 1e-4), 1.0);
}

// A level of the specular chain read from an image-based light's own chain at a fractional level.
@fragment
fn resample_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let n = face_direction(i32(params.args.x), frag);
    return vec4<f32>(textureSampleLevel(env_cube, env_sampler, turned(n), 0, params.lod.x).rgb * params.scale.rgb, 1.0);
}

const LUT_SAMPLES: u32 = 512u;

// The IBL form of Smith's geometry term: k = alpha / 2.
fn geometry_schlick_ggx(n_dot_v: f32, roughness: f32) -> f32 {
    let k = (roughness * roughness) / 2.0;
    return n_dot_v / (n_dot_v * (1.0 - k) + k);
}

// The directional albedo of the sheen lobe of KHR_materials_sheen at a view cosine and a sheen roughness: the lobe
// times the cosine, integrated over the hemisphere by uniform sampling, as ibl_brdf.frag does.
fn integrate_charlie(n_dot_v: f32, roughness: f32) -> f32 {
    let v = vec3<f32>(sqrt(1.0 - n_dot_v * n_dot_v), 0.0, n_dot_v);
    var total = 0.0;
    for (var i = 0u; i < LUT_SAMPLES; i = i + 1u) {
        let xi = hammersley(i, LUT_SAMPLES);
        let cos_t = xi.y;
        let sin_t = sqrt(max(1.0 - cos_t * cos_t, 0.0));
        let phi = 2.0 * PI * xi.x;
        let l = vec3<f32>(cos(phi) * sin_t, sin(phi) * sin_t, cos_t);
        if (l.z > 0.0) {
            let h = normalize(v + l);
            total = total + d_charlie(roughness, max(h.z, 0.0)) * v_sheen(l.z, n_dot_v, roughness) * l.z;
        }
    }
    return total * 2.0 * PI / f32(LUT_SAMPLES);
}

// The split-sum scale and bias of F0 for a view cosine (the table's s) and a perceptual roughness (its t).
@fragment
fn brdf_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let uv = frag.xy / params.args.w;
    let n_dot_v = max(uv.x, 1e-3);
    let roughness = max(uv.y, 1e-3);
    let v = vec3<f32>(sqrt(1.0 - n_dot_v * n_dot_v), 0.0, n_dot_v);
    let n = vec3<f32>(0.0, 0.0, 1.0);
    let alpha = roughness * roughness;
    var a = 0.0;
    var b = 0.0;
    for (var i = 0u; i < LUT_SAMPLES; i = i + 1u) {
        let xi = hammersley(i, LUT_SAMPLES);
        let h = importance_sample_ggx(xi, n, alpha);
        let l = normalize(2.0 * dot(v, h) * h - v);
        let n_dot_l = max(l.z, 0.0);
        let n_dot_h = max(h.z, 0.0);
        let v_dot_h = max(dot(v, h), 0.0);
        if (n_dot_l > 0.0) {
            let g = geometry_schlick_ggx(n_dot_l, roughness) * geometry_schlick_ggx(n_dot_v, roughness);
            let g_vis = (g * v_dot_h) / max(n_dot_h * n_dot_v, 1e-6);
            let fc = pow(1.0 - v_dot_h, 5.0);
            a = a + (1.0 - fc) * g_vis;
            b = b + fc * g_vis;
        }
    }
    return vec4<f32>(a / f32(LUT_SAMPLES), b / f32(LUT_SAMPLES), integrate_charlie(n_dot_v, roughness), 1.0);
}
