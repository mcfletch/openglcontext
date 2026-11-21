// The metallic/roughness surface of pbr.frag in WGSL, for a WebGPU context.
//
// What it computes: the glTF GGX/Smith/Schlick specular and Lambert diffuse
// over the engine's directional, point and spot lights in eye space, a flat
// ambient fill, emissive colour, the camera exposure, the tone curve and the
// sRGB encode, with a base colour factor, vertex colours and a base colour
// texture, the spot and directional shadow maps of _shadow_inc.glsl and the
// analytic sky of pbr.frag's iblMode 1.  The rest of pbr.frag (point-light
// shadows, a prefiltered environment, clearcoat, sheen,
// transmission and the other material extensions) is not here.
//
// Matrices arrive as the engine keeps them, row-vector, and are read by WGSL as
// the column-vector matrices that are their transposes: `m * v` is v * M.

const MAX_LIGHTS: u32 = 8u;
const PI: f32 = 3.14159265358979;
const INV_PI: f32 = 0.31830988618379;
const DIELECTRIC_F0: f32 = 0.04;   // an index of refraction of 1.5

struct Light {
    // x: 0 off, 1 directional, 2 point, 3 spot. y: intensity. z: radius (0 for none). w: attenuation floor.
    kind: vec4<f32>,
    color: vec4<f32>,
    position: vec4<f32>,
    direction: vec4<f32>,
    // constant, linear, quadratic, range (0 for none)
    attenuation: vec4<f32>,
    // beam width, cut-off angle (radians)
    spot: vec4<f32>,
}

struct Frame {
    projection: mat4x4<f32>,
    // rgb: the flat ambient fill, w: 1 for a document, whose displayed colours are tone-mapped
    ambient: vec4<f32>,
    // x: exposure, y: tone curve code, z: 1 where colours are lit in linear light, w: lights in use
    display: vec4<f32>,
    // rgb: the fog colour, w: its density (the reciprocal of the visibility range)
    fog: vec4<f32>,
    // x: the fog mode: 0 none, 1 aerial, 2 linear, 3 exponential, yz: the target's size in pixels,
    // w: 1 where the frame is drawn as linear HDR for the bloom composite to tone-map
    extras: vec4<f32>,
    // x: the environment light, 0 off or 1 the analytic sky, y: its intensity, z: the studio fill of a non-metal
    ibl: vec4<f32>,
    // eye space to world space, which the sky is in
    eye_to_world: mat4x4<f32>,
    lights: array<Light, 8>,
}

struct Object {
    model_view: mat4x4<f32>,
    normal_matrix: mat4x4<f32>,
    // rgb: base colour factor in linear light, a: opacity
    base_color: vec4<f32>,
    emissive: vec4<f32>,
    // x: metallic, y: roughness, z: 1 with a base colour texture, w: 1 with vertex colours
    params: vec4<f32>,
    // x: 1 for an unlit surface
    flags: vec4<f32>,
}

@group(0) @binding(0) var<uniform> frame: Frame;
@group(1) @binding(0) var<uniform> object: Object;
@group(1) @binding(1) var base_texture: texture_2d<f32>;
@group(1) @binding(2) var base_sampler: sampler;

// The shadow maps (webgpushadow.pack_shadows): a layer of the depth array for each
// spot light and each cascade of a directional one, and what reads them.
struct Shadows {
    // x: the lights with a map, y: the normal offset in world units, z: one texel in uv, w: 1 for soft shadows
    params: vec4<f32>,
    // each slot: x: the light's index, y: 0 spot or 1 directional, z: intensity, w: cascades
    info: array<vec4<f32>, 4>,
    // x, y: the eye depths between which a directional shadow fades to none (y 0 for no fade), z: the slot's first layer
    fades: array<vec4<f32>, 4>,
    // the eye depth each cascade ends at
    splits: array<vec4<f32>, 4>,
    // each layer: eye space to the light's clip space
    matrices: array<mat4x4<f32>, 16>,
    // each layer: the bias terms of shadowmath.depth_bias_terms
    biases: array<vec4<f32>, 16>,
}

@group(2) @binding(0) var<uniform> shadows: Shadows;
@group(2) @binding(1) var shadow_maps: texture_depth_2d_array;
@group(2) @binding(2) var shadow_sampler: sampler_comparison;

struct VertexInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
}

struct VertexOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) eye: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
}

@vertex
fn vertex_main(input: VertexInput) -> VertexOutput {
    var out: VertexOutput;
    let placed = object.model_view * vec4<f32>(input.position, 1.0);
    out.eye = placed.xyz;
    out.clip = frame.projection * placed;
    out.normal = (object.normal_matrix * vec4<f32>(input.normal, 0.0)).xyz;
    out.uv = input.uv;
    out.color = input.color;
    return out;
}

fn srgb_to_linear(c: vec3<f32>) -> vec3<f32> {
    let low = c / 12.92;
    let high = pow((c + vec3<f32>(0.055)) / 1.055, vec3<f32>(2.4));
    return select(high, low, c <= vec3<f32>(0.04045));
}

fn linear_to_srgb(value: vec3<f32>) -> vec3<f32> {
    let c = clamp(value, vec3<f32>(0.0), vec3<f32>(1.0));
    let low = c * 12.92;
    let high = 1.055 * pow(c, vec3<f32>(1.0 / 2.4)) - vec3<f32>(0.055);
    return select(high, low, c <= vec3<f32>(0.0031308));
}

fn tone_aces_narkowicz(x: vec3<f32>) -> vec3<f32> {
    let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), vec3<f32>(0.0), vec3<f32>(1.0));
}

// The columns of the matrices pbr.frag writes row by row, as WGSL reads them.
const ACES_INPUT = mat3x3<f32>(
    vec3<f32>(0.59719, 0.07600, 0.02840),
    vec3<f32>(0.35458, 0.90834, 0.13383),
    vec3<f32>(0.04823, 0.01566, 0.83777));
const ACES_OUTPUT = mat3x3<f32>(
    vec3<f32>(1.60475, -0.10208, -0.00327),
    vec3<f32>(-0.53108, 1.10813, -0.07276),
    vec3<f32>(-0.07367, -0.00605, 1.07602));

fn tone_aces_hill(x: vec3<f32>) -> vec3<f32> {
    let v = ACES_INPUT * x;
    let a = v * (v + vec3<f32>(0.0245786)) - vec3<f32>(0.000090537);
    let b = v * (0.983729 * v + vec3<f32>(0.4329510)) + vec3<f32>(0.238081);
    return clamp(ACES_OUTPUT * (a / b), vec3<f32>(0.0), vec3<f32>(1.0));
}

fn tone_khronos_neutral(input: vec3<f32>) -> vec3<f32> {
    let start = 0.8 - 0.04;
    let desaturation = 0.15;
    var color = input;
    let low = min(color.r, min(color.g, color.b));
    var offset = 0.04;
    if (low < 0.08) { offset = low - 6.25 * low * low; }
    color = color - vec3<f32>(offset);
    let peak = max(color.r, max(color.g, color.b));
    if (peak < start) { return color; }
    let d = 1.0 - start;
    let new_peak = 1.0 - d * d / (peak + d - start);
    color = color * (new_peak / peak);
    let g = 1.0 - 1.0 / (desaturation * (peak - new_peak) + 1.0);
    return mix(color, vec3<f32>(new_peak), g);
}

fn tone_curve(x: vec3<f32>) -> vec3<f32> {
    let code = i32(frame.display.y + 0.5);
    if (code == 1) { return tone_aces_narkowicz(x); }
    if (code == 2) { return tone_aces_hill(x); }
    if (code == 3) { return tone_aces_hill(x / 0.6); }
    if (code == 4) { return tone_khronos_neutral(x); }
    return x;
}

// The colour tone_curve takes to `y`, for y in [0, 1]: _tonemap_inc.glsl's untoneCurve.
const ACES_INPUT_INVERSE = mat3x3<f32>(
    vec3<f32>(1.764740972, -0.147027852, -0.036336830),
    vec3<f32>(-0.675777678, 1.160251512, -0.162436437),
    vec3<f32>(-0.088963294, -0.013223660, 1.198773267));
const ACES_OUTPUT_INVERSE = mat3x3<f32>(
    vec3<f32>(0.643038249, 0.059268690, 0.005961901),
    vec3<f32>(0.311186752, 0.931436487, 0.063929016),
    vec3<f32>(0.045775457, 0.009294916, 0.930118384));

fn untone_curve(shown: vec3<f32>) -> vec3<f32> {
    var y = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    let code = i32(frame.display.y + 0.5);
    if (code == 1) {
        let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
        y = min(y, vec3<f32>(1.0 - 1e-6));
        let qa = c * y - vec3<f32>(a);
        let qb = d * y - vec3<f32>(b);
        let qc = e * y;
        return (-qb - sqrt(max(qb * qb - 4.0 * qa * qc, vec3<f32>(0.0)))) / (2.0 * qa);
    }
    if (code == 2 || code == 3) {
        let f = clamp(ACES_OUTPUT_INVERSE * y, vec3<f32>(0.0), vec3<f32>(1.0));
        let qa = vec3<f32>(1.0) - 0.983729 * f;
        let qb = vec3<f32>(0.0245786) - 0.4329510 * f;
        let qc = -(vec3<f32>(0.000090537) + 0.238081 * f);
        let v = (-qb + sqrt(max(qb * qb - 4.0 * qa * qc, vec3<f32>(0.0)))) / (2.0 * qa);
        let x = ACES_INPUT_INVERSE * v;
        if (code == 3) { return x * 0.6; }
        return x;
    }
    if (code == 4) {
        y = min(y, vec3<f32>(1.0 - 1e-6));
        let start = 0.8 - 0.04;
        let new_peak = max(y.r, max(y.g, y.b));
        var color = y;
        if (new_peak >= start) {
            let d = 1.0 - start;
            let peak = d * d / (1.0 - new_peak) - d + start;
            let g = 1.0 - 1.0 / (0.15 * (peak - new_peak) + 1.0);
            color = (y - g * new_peak) / (1.0 - g) * (peak / new_peak);
        }
        let low = max(min(color.r, min(color.g, color.b)), 0.0);
        var original = low + 0.04;
        if (low < 0.04) { original = sqrt(low / 6.25); }
        return color + vec3<f32>(original - low);
    }
    return y;
}

// The HDR colour the bloom composite turns into `shown`, a display colour in [0, 1].
fn untoned(shown: vec3<f32>) -> vec3<f32> {
    var y = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    if (frame.display.z > 0.5) { y = srgb_to_linear(y); }
    return untone_curve(y);
}

fn d_ggx(n_dot_h: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    return a2 / max(PI * d * d, 1e-7);
}

fn v_smith_ggx_correlated(n_dot_v: f32, n_dot_l: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let ggx_v = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);
    let ggx_l = n_dot_v * sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2);
    return 0.5 / max(ggx_v + ggx_l, 1e-5);
}

fn f_schlick(cos_theta: f32, f0: vec3<f32>, f90: f32) -> vec3<f32> {
    return f0 + (vec3<f32>(f90) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

fn spot_attenuation(light: Light, to_light: vec3<f32>) -> f32 {
    let spot_direction = normalize(light.direction.xyz);
    let cos_a = dot(-to_light, spot_direction);
    let cutoff = cos(light.spot.y);
    let beam = cos(light.spot.x);
    let t = clamp((cos_a - cutoff) / max(beam - cutoff, 1e-4), 0.0, 1.0);
    return t * t;
}

fn x3d_fogged(color: vec3<f32>, eye_distance: f32) -> vec3<f32> {
    let mode = i32(frame.extras.x + 0.5);
    let density = frame.fog.w;
    if (mode <= 0 || density <= 0.0) { return color; }
    let reach = density * eye_distance;
    var fog: f32;
    if (mode == 1) {
        fog = 1.0 - exp(-reach);
    } else if (mode == 2) {
        fog = reach;
    } else {
        let clear = 1.0 - reach;
        fog = select(1.0, 1.0 - exp(-reach / max(clear, 1e-6)), clear > 0.0);
    }
    return mix(color, frame.fog.rgb, clamp(fog, 0.0, 1.0));
}

// A colour as it is written out: fogged, through the tone curve where `toned`,
// and encoded to sRGB where the draw is lit in linear light, in the order pbr.frag's
// finished() has them.
fn finish(color_in: vec3<f32>, toned: bool, eye_distance: f32) -> vec3<f32> {
    let draw_linear = frame.display.z > 0.5;
    let mode = i32(frame.extras.x + 0.5);
    let hdr = frame.extras.w > 0.5;
    var color = color_in;
    if (mode == 1 || (mode > 1 && !draw_linear)) { color = x3d_fogged(color, eye_distance); }
    if (hdr && toned && mode <= 1) { return color; }   // the bloom composite tone-maps and encodes
    if (toned) { color = tone_curve(color); }
    if (draw_linear) { color = linear_to_srgb(color); } else { color = clamp(color, vec3<f32>(0.0), vec3<f32>(1.0)); }
    if (mode > 1 && draw_linear) { color = x3d_fogged(color, eye_distance); }
    if (hdr) { return untoned(color); }
    return color;
}

struct BackgroundOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) color: vec3<f32>,
}

// The sky is drawn at the far plane around the camera: `object.model_view` is the
// view with its move removed.
@vertex
fn background_vertex(@location(0) position: vec3<f32>, @location(1) color: vec3<f32>) -> BackgroundOutput {
    var out: BackgroundOutput;
    let clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.clip = vec4<f32>(clip.x, clip.y, clip.w, clip.w);
    out.color = color;
    return out;
}

// A colour X3D gives as displayed (a background, a line, a point): as it is in the
// engine's own scenes, and exposed and tone-mapped in a document (_displayed_inc.glsl).
fn displayed_x3d(color: vec3<f32>) -> vec3<f32> {
    let hdr = frame.extras.w > 0.5;
    if (frame.ambient.w > 0.5) {
        if (hdr) { return color * frame.display.x; }
        return clamp(tone_curve(color * frame.display.x), vec3<f32>(0.0), vec3<f32>(1.0));
    }
    if (hdr) { return untoned(color); }
    return color;
}

@fragment
fn background_fragment(input: BackgroundOutput) -> @location(0) vec4<f32> {
    return vec4<f32>(displayed_x3d(input.color), 1.0);
}

struct LineOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) color: vec3<f32>,
    @location(1) eye: vec3<f32>,
}

@vertex
fn line_vertex(@location(0) position: vec3<f32>, @location(1) color: vec3<f32>) -> LineOutput {
    var out: LineOutput;
    let placed = object.model_view * vec4<f32>(position, 1.0);
    out.clip = frame.projection * placed;
    out.color = color;
    out.eye = placed.xyz;
    return out;
}

const QUAD_CORNERS = array<vec2<f32>, 6>(
    vec2<f32>(-0.5, -0.5), vec2<f32>(0.5, -0.5), vec2<f32>(0.5, 0.5),
    vec2<f32>(-0.5, -0.5), vec2<f32>(0.5, 0.5), vec2<f32>(-0.5, 0.5));

// A point is a square of `size` pixels about its position, the size from
// _pointsize_inc.glsl: object.emissive holds the scale, minimum and maximum and
// object.params the attenuation.
@vertex
fn point_vertex(@builtin(vertex_index) corner: u32, @location(0) position: vec3<f32>,
                @location(1) color: vec3<f32>) -> LineOutput {
    var out: LineOutput;
    let placed = object.model_view * vec4<f32>(position, 1.0);
    var clip = frame.projection * placed;
    let distance = length(placed.xyz);
    let a = object.params.xyz;
    let divisor = a.x + a.y * distance + a.z * distance * distance;
    var size = object.emissive.z;
    if (divisor > 0.0) { size = object.emissive.x / divisor; }
    size = clamp(size, object.emissive.y, object.emissive.z);
    let offset = QUAD_CORNERS[corner] * size * 2.0 / frame.extras.yz;
    clip = vec4<f32>(clip.xy + offset * clip.w, clip.z, clip.w);
    out.clip = clip;
    out.color = color;
    out.eye = placed.xyz;
    return out;
}

// Lines and points: fogged, then displayed as X3D displays a given colour
// (vrml97_line.frag, vrml97_point.frag).
@fragment
fn line_fragment(input: LineOutput) -> @location(0) vec4<f32> {
    return vec4<f32>(displayed_x3d(x3d_fogged(input.color, length(input.eye))), 1.0);
}

// --- The analytic sky: pbr.frag's envColor, envBRDFApprox and iblMode 1 ----------

// A neutral studio: bright above, dark below, so a metal reflects a bright-on-dark sky.
fn env_color(dir: vec3<f32>) -> vec3<f32> {
    let t = clamp(dir.y * 0.5 + 0.5, 0.0, 1.0);
    let sky = vec3<f32>(0.55, 0.56, 0.58);
    let horizon = vec3<f32>(0.32, 0.32, 0.33);
    let ground = vec3<f32>(0.03, 0.03, 0.03);
    var c = mix(horizon, sky, smoothstep(0.45, 1.0, t));
    c = mix(c, ground, smoothstep(0.45, 0.0, t));
    return c;
}

// Karis' approximation of the split-sum scale and bias.
fn env_brdf_approx(n_dot_v: f32, rough: f32) -> vec2<f32> {
    let c0 = vec4<f32>(-1.0, -0.0275, -0.572, 0.022);
    let c1 = vec4<f32>(1.0, 0.0425, 1.04, -0.04);
    let r = rough * c0 + c1;
    let a004 = min(r.x * r.x, exp2(-9.28 * n_dot_v)) * r.x + r.y;
    return vec2<f32>(-1.04, 1.04) * a004 + r.zw;
}

fn to_world(direction: vec3<f32>) -> vec3<f32> {
    return normalize((frame.eye_to_world * vec4<f32>(direction, 0.0)).xyz);
}

// --- Shadows: _shadow_inc.glsl -------------------------------------------------
// A map is drawn with its rows from the top, so its v is 1 - the GL v.

const PCSS_SEARCH_SCALE: f32 = 300.0;
const PCSS_PENUMBRA_SCALE: f32 = 3000.0;
const PCF_MAX_RADIUS_TEXELS: f32 = 12.0;
const SHADOW_LIGHT_SIZE: f32 = 0.02;

fn map_uv(p: vec3<f32>) -> vec2<f32> {
    return vec2<f32>(p.x, 1.0 - p.y);
}

fn depth_bias(layer: i32, depth: f32) -> f32 {
    let k = shadows.biases[layer].xyz;
    return k.x * (k.y - depth) + k.z;
}

// A kernel of 3 by 3 taps for a hard shadow and 5 by 5 for a soft one, each a
// hardware-filtered comparison.
fn pcf(uv: vec2<f32>, layer: i32, reference: f32, radius_texels: f32) -> f32 {
    let r = i32(clamp(ceil(radius_texels * 0.5), 1.0, 2.0));
    let spacing = radius_texels / f32(r);
    var sum = 0.0;
    var count = 0.0;
    for (var x = -r; x <= r; x = x + 1) {
        for (var y = -r; y <= r; y = y + 1) {
            let offset = vec2<f32>(f32(x), f32(y)) * spacing * shadows.params.z;
            sum = sum + textureSampleCompareLevel(shadow_maps, shadow_sampler, uv + offset, layer, reference);
            count = count + 1.0;
        }
    }
    return sum / count;
}

// The mean depth of what is nearer the light than the receiver, or -1 where nothing is.
fn blocker_depth(uv: vec2<f32>, layer: i32, receiver: f32, bias: f32) -> f32 {
    let size = f32(textureDimensions(shadow_maps).x);
    let search = max(2.0, SHADOW_LIGHT_SIZE * PCSS_SEARCH_SCALE);
    var sum = 0.0;
    var count = 0.0;
    for (var x = -2; x <= 2; x = x + 1) {
        for (var y = -2; y <= 2; y = y + 1) {
            let at = uv + vec2<f32>(f32(x), f32(y)) * (search * 0.5) * shadows.params.z;
            let texel = clamp(vec2<i32>(floor(at * size)), vec2<i32>(0), vec2<i32>(i32(size) - 1));
            let d = textureLoad(shadow_maps, texel, layer, 0);
            if (d < receiver - bias) {
                sum = sum + d;
                count = count + 1.0;
            }
        }
    }
    if (count > 0.0) { return sum / count; }
    return -1.0;
}

fn in_map(p: vec3<f32>) -> bool {
    return p.x >= 0.0 && p.x <= 1.0 && p.y >= 0.0 && p.y <= 1.0 && p.z <= 1.0;
}

fn light_clip(layer: i32, eye: vec3<f32>) -> vec3<f32> {
    let lc = shadows.matrices[layer] * vec4<f32>(eye, 1.0);
    if (lc.w <= 0.0) { return vec3<f32>(-1.0); }
    return (lc.xyz / lc.w) * 0.5 + 0.5;
}

fn spot_shadow(layer: i32, eye: vec3<f32>) -> f32 {
    let p = light_clip(layer, eye);
    if (!in_map(p)) { return 1.0; }
    let reference = p.z - depth_bias(layer, p.z);
    let uv = map_uv(p);
    if (shadows.params.w > 0.5) {
        let blocker = blocker_depth(uv, layer, p.z, depth_bias(layer, p.z));
        if (blocker < 0.0) { return 1.0; }
        let penumbra = max(p.z - blocker, 0.0);
        let radius = clamp(3.0 + penumbra * SHADOW_LIGHT_SIZE * PCSS_PENUMBRA_SCALE, 3.0, PCF_MAX_RADIUS_TEXELS);
        return pcf(uv, layer, reference, radius);
    }
    return pcf(uv, layer, reference, 2.0);
}

fn directional_shadow(slot: u32, eye: vec3<f32>, receiver: vec3<f32>) -> f32 {
    let cascades = i32(shadows.info[slot].w + 0.5);
    let first = i32(shadows.fades[slot].z + 0.5);
    var cascade = cascades - 1;
    let depth = -eye.z;
    for (var i = 0; i < cascades; i = i + 1) {
        if (depth <= shadows.splits[slot][i]) {
            cascade = i;
            break;
        }
    }
    let layer = first + cascade;
    let p = light_clip(layer, receiver);
    if (!in_map(p)) { return 1.0; }
    let reference = p.z - depth_bias(layer, p.z);
    var radius = 1.0;
    if (shadows.params.w > 0.5) { radius = 4.0; }
    var lit = pcf(map_uv(p), layer, reference, radius);
    let fade = shadows.fades[slot].xy;
    if (fade.y > 0.0) {
        lit = mix(lit, 1.0, smoothstep(fade.x, fade.y, depth));
    }
    return lit;
}

// How much of light `index` reaches the surface at `eye`: 1 where it casts no shadow.
fn shadow_factor(index: u32, eye: vec3<f32>, normal: vec3<f32>) -> f32 {
    let receiver = eye + normal * shadows.params.y;
    let slots = u32(shadows.params.x + 0.5);
    for (var s = 0u; s < slots; s = s + 1u) {
        if (u32(shadows.info[s].x + 0.5) != index) { continue; }
        var lit = 1.0;
        if (shadows.info[s].y < 0.5) {
            lit = spot_shadow(i32(shadows.fades[s].z + 0.5), receiver);
        } else {
            lit = directional_shadow(s, eye, receiver);
        }
        return mix(1.0, lit, shadows.info[s].z);
    }
    return 1.0;
}

@vertex
fn shadow_vertex(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return frame.projection * object.model_view * vec4<f32>(position, 1.0);
}

@fragment
fn fragment_main(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    let draw_linear = frame.display.z > 0.5;
    let exposure = frame.display.x;

    var albedo = object.base_color.rgb;
    var alpha = object.base_color.a;
    if (object.params.z > 0.5) {
        let texel = textureSample(base_texture, base_sampler, input.uv);
        var rgb = texel.rgb;
        if (draw_linear) { rgb = srgb_to_linear(rgb); }
        albedo = albedo * rgb;
        alpha = alpha * texel.a;
    }
    if (object.params.w > 0.5) {
        albedo = albedo * input.color.rgb;
        alpha = alpha * input.color.a;
    }

    let eye_distance = length(input.eye);
    if (object.flags.x > 0.5) {
        return vec4<f32>(finish(albedo, false, eye_distance), alpha);
    }

    var n = normalize(input.normal);
    if (!front) { n = -n; }
    let v = normalize(-input.eye);
    let n_dot_v = max(dot(n, v), 1e-4);

    let metallic = object.params.x;
    let roughness = clamp(object.params.y, 0.04, 1.0);
    let alpha_r = roughness * roughness;
    let f0 = mix(vec3<f32>(DIELECTRIC_F0), albedo, metallic);
    let f90 = 1.0;

    var diffuse_sum = vec3<f32>(0.0);
    var specular_sum = vec3<f32>(0.0);
    let count = min(u32(frame.display.w + 0.5), MAX_LIGHTS);
    for (var i = 0u; i < count; i = i + 1u) {
        let light = frame.lights[i];
        let kind = i32(light.kind.x + 0.5);
        if (kind == 0) { continue; }
        var l: vec3<f32>;
        var attenuation = 1.0;
        if (kind == 1) {
            l = normalize(-light.direction.xyz);
        } else {
            let to_light = light.position.xyz - input.eye;
            let dist = length(to_light);
            l = to_light / max(dist, 1e-4);
            let a = light.attenuation.xyz;
            attenuation = 1.0 / max(a.x + a.y * dist + a.z * dist * dist, max(light.kind.w, 1e-4));
            if (light.attenuation.w > 0.0) {
                attenuation = attenuation * clamp(1.0 - pow(dist / light.attenuation.w, 4.0), 0.0, 1.0);
            }
            if (light.kind.z > 0.0 && dist > light.kind.z) { attenuation = 0.0; }
            if (kind == 3) { attenuation = attenuation * spot_attenuation(light, l); }
        }
        let n_dot_l = max(dot(n, l), 0.0);
        if (attenuation <= 0.0 || n_dot_l <= 0.0) { continue; }
        var shadow = 1.0;
        if (shadows.params.x > 0.5) { shadow = shadow_factor(i, input.eye, normalize(input.normal)); }
        let radiance = light.color.rgb * light.kind.y * attenuation * n_dot_l * shadow;
        let h = normalize(l + v);
        let n_dot_h = max(dot(n, h), 0.0);
        let v_dot_h = max(dot(h, v), 0.0);
        let d = d_ggx(n_dot_h, alpha_r);
        let vis = v_smith_ggx_correlated(n_dot_v, n_dot_l, alpha_r);
        let f = f_schlick(v_dot_h, f0, f90);
        let kd = (vec3<f32>(1.0) - f) * (1.0 - metallic);
        diffuse_sum = diffuse_sum + kd * albedo * INV_PI * radiance;
        specular_sum = specular_sum + d * vis * f * radiance;
    }

    var ambient = frame.ambient.rgb * albedo * (1.0 - metallic);
    var reflection = vec3<f32>(0.0);
    if (frame.ibl.x > 0.5) {
        let intensity = frame.ibl.y;
        let fill = frame.ibl.z;
        ambient = env_color(to_world(n)) * intensity * fill * albedo * (1.0 - metallic);
        let radiance = mix(env_color(to_world(reflect(-v, n))), vec3<f32>(0.5, 0.52, 0.55), roughness * 0.8)
                       * intensity * mix(fill, 1.0, metallic);
        let ab = env_brdf_approx(n_dot_v, roughness);
        reflection = radiance * (f0 * ab.x + f90 * ab.y);
    }
    var color = ambient + reflection + diffuse_sum + specular_sum + object.emissive.rgb;
    color = color * exposure;
    return vec4<f32>(finish(color, true, eye_distance), alpha);
}
