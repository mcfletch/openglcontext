// The metallic/roughness surface of pbr.frag in WGSL, for a WebGPU context.
//
// What it computes: the glTF GGX/Smith/Schlick specular and Lambert diffuse
// over the engine's directional, point and spot lights in eye space, a flat
// ambient fill, emissive colour, the camera exposure, the tone curve and the
// sRGB encode, with a base colour factor, vertex colours and the base colour,
// metallic-roughness, normal, occlusion, emissive and light maps (each read
// through its own coordinate set and texture transform, pbr.frag's uvFor),
// the spot, directional and point shadow maps of _shadow_inc.glsl, the
// analytic sky of pbr.frag's iblMode 1 and the prefiltered probe of its iblMode 2.
// The rest of pbr.frag (clearcoat, sheen, transmission and the other material
// extensions) is not here.
//
// Matrices arrive as the engine keeps them, row-vector, and are read by WGSL as
// the column-vector matrices that are their transposes: `m * v` is v * M.

const MAX_LIGHTS: u32 = 8u;
const PI: f32 = 3.14159265358979;
const INV_PI: f32 = 0.31830988618379;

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
    // x: the environment light, 0 off, 1 the analytic sky or 2 the prefiltered probe, y: its intensity,
    // z: the studio fill of a non-metal, w: the highest mip level of the probe's specular map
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
    // x: metallic, y: roughness, z: the maps the draw samples, a bit each (1 base colour, 2 metallic-roughness,
    // 4 normal, 8 occlusion, 16 emissive, 32 light map), w: 1 with vertex colours
    params: vec4<f32>,
    // x: 1 for an unlit surface, y: the occlusion strength, z: the normal scale, w: the alpha cut-off (0 for none)
    flags: vec4<f32>,
}
// emissive.w is the light map's strength.

// Where each map reads its texture coordinates, and the transforms (pbr.frag's channelCodes and
// uvTransformRows).  codes.x holds five bits for each channel in the order of the bits above: bits
// 0 and 1 the coordinate set, bits 2 to 4 the transform slot, 0 for none.  Slot k is rows 2k-2 and 2k-1,
// each (a, b, c) applied to (s, t, 1).
//
// The block also holds the draw's glass: x the transmission factor (0 for a draw that
// transmits nothing), y the index of refraction, z the volume's thickness in the draw's own
// units, w the dispersion; and the volume's attenuation colour with its distance in w (0 for
// no absorption).
struct Mapping {
    codes: vec4<u32>,
    rows: array<vec4<f32>, 8>,
    glass: vec4<f32>,
    attenuation: vec4<f32>,
}

@group(0) @binding(0) var<uniform> frame: Frame;
@group(1) @binding(0) var<uniform> object: Object;
@group(1) @binding(1) var<uniform> mapping: Mapping;
@group(1) @binding(2) var base_texture: texture_2d<f32>;
@group(1) @binding(3) var metallic_roughness_texture: texture_2d<f32>;
@group(1) @binding(4) var normal_texture: texture_2d<f32>;
@group(1) @binding(5) var occlusion_texture: texture_2d<f32>;
@group(1) @binding(6) var emissive_texture: texture_2d<f32>;
@group(1) @binding(7) var light_texture: texture_2d<f32>;
@group(1) @binding(8) var base_sampler: sampler;
@group(1) @binding(9) var metallic_roughness_sampler: sampler;
@group(1) @binding(10) var normal_sampler: sampler;
@group(1) @binding(11) var occlusion_sampler: sampler;
@group(1) @binding(12) var emissive_sampler: sampler;
@group(1) @binding(13) var light_sampler: sampler;
// An instanced draw has no object block of its own: its surfaces are the records of this table, one for
// each instance, read at the instance's index (the draw's first instance plus the instance's place in it).
@group(1) @binding(14) var<storage, read> instances: array<Object>;
// A shadow caster drawn instanced: its model-view in the light's view, one matrix for each instance.
@group(1) @binding(15) var<storage, read> caster_views: array<mat4x4<f32>>;

// The shadow maps (webgpushadow.pack_shadows): a layer of the depth array for each
// spot light and each cascade of a directional one, and what reads them.
struct Shadows {
    // x: the lights with a map, y: the normal offset in world units, z: one texel in uv, w: 1 for soft shadows
    params: vec4<f32>,
    // each slot: x: the light's index, y: 0 spot, 1 directional or 2 point, z: intensity, w: cascades
    info: array<vec4<f32>, 4>,
    // x, y: the eye depths between which a directional shadow fades to none (y 0 for no fade), z: the slot's first
    // layer, or its cube for a point light
    fades: array<vec4<f32>, 4>,
    // the eye depth each cascade ends at
    splits: array<vec4<f32>, 4>,
    // each layer: eye space to the light's clip space
    matrices: array<mat4x4<f32>, 16>,
    // each layer: the bias terms of shadowmath.depth_bias_terms
    biases: array<vec4<f32>, 16>,
    // each cube: the light's world position and its near plane
    cube_centres: array<vec4<f32>, 4>,
    // each cube: the far plane, then the bias terms of its faces
    cube_ranges: array<vec4<f32>, 4>,
}

@group(2) @binding(0) var<uniform> shadows: Shadows;
@group(2) @binding(1) var shadow_maps: texture_depth_2d_array;
@group(2) @binding(2) var shadow_sampler: sampler_comparison;
// The faces of the point lights' cubes, six layers to a cube.
@group(2) @binding(3) var shadow_cubes: texture_depth_cube_array;

// The environment probe (webgpuibl.py): the irradiance over pi, the specular map with a mip level for each of
// 5 roughnesses, and the split-sum scale and bias at (view cosine, roughness).
@group(3) @binding(0) var irradiance_map: texture_cube_array<f32>;
@group(3) @binding(1) var prefilter_map: texture_cube_array<f32>;
@group(3) @binding(2) var brdf_table: texture_2d<f32>;
@group(3) @binding(3) var environment_sampler: sampler;
// The opaque picture of the frame with a mip chain, which a transmissive draw reads (a stand-in of one texel elsewhere).
@group(3) @binding(4) var backdrop_map: texture_2d<f32>;

struct VertexInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
}

// The second vertex buffer of a draw with a normal map or a second coordinate set.
struct MappedInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
    // xyz: the tangent, w: the handedness of the bitangent (0 for none)
    @location(4) tangent: vec4<f32>,
    @location(5) uv1: vec2<f32>,
}

struct VertexOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) eye: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
    // xyz: the unit tangent in eye space, zero where the vertex has none, w: the handedness
    @location(4) tangent: vec4<f32>,
    @location(5) uv1: vec2<f32>,
    // the record of `instances` an instanced draw's fragments read (0 for a draw of one)
    @location(6) @interpolate(flat) instance: u32,
}

fn place(input: MappedInput, surface: Object, instance: u32) -> VertexOutput {
    var out: VertexOutput;
    let placed = surface.model_view * vec4<f32>(input.position, 1.0);
    out.eye = placed.xyz;
    out.clip = frame.projection * placed;
    out.normal = (surface.normal_matrix * vec4<f32>(input.normal, 0.0)).xyz;
    out.uv = input.uv;
    out.color = input.color;
    // A tangent is a direction along the surface: it turns with the model-view, not the normal matrix.
    let tangent = (surface.model_view * vec4<f32>(input.tangent.xyz, 0.0)).xyz;
    let length_of = length(tangent);
    var unit = vec3<f32>(0.0);
    if (length_of > 0.0) { unit = tangent / length_of; }
    out.tangent = vec4<f32>(unit, input.tangent.w);
    out.uv1 = input.uv1;
    out.instance = instance;
    return out;
}

@vertex
fn vertex_main(input: VertexInput) -> VertexOutput {
    return place(MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0)),
                 object, 0u);
}

@vertex
fn vertex_mapped(input: MappedInput) -> VertexOutput {
    return place(input, object, 0u);
}

@vertex
fn vertex_instanced(input: VertexInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0)),
                 instances[instance], instance);
}

@vertex
fn vertex_instanced_mapped(input: MappedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(input, instances[instance], instance);
}

// A draw into the pick targets: the draw's index in the frame's pick table is its first instance, which
// the fragment writes as the id of the surface it is on, with the surface's window depth.  The fragment shades as a
// lit one does so that it discards where a lit one does (an alpha mask), and the colour is not kept.
@vertex
fn vertex_pick(input: VertexInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0)),
                 object, instance);
}

@vertex
fn vertex_pick_mapped(input: MappedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(input, object, instance);
}

// The coordinates a map is read at: the channel's coordinate set, through its transform.
fn uv_for(channel: u32, uv0: vec2<f32>, uv1: vec2<f32>) -> vec2<f32> {
    let code = (mapping.codes.x >> (5u * channel)) & 31u;
    var at = uv0;
    if ((code & 3u) == 1u) { at = uv1; }
    let slot = code >> 2u;
    if (slot > 0u) {
        let st = vec3<f32>(at, 1.0);
        at = vec2<f32>(dot(mapping.rows[2u * slot - 2u].xyz, st), dot(mapping.rows[2u * slot - 1u].xyz, st));
    }
    return at;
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

// A gradient sky is drawn at the opacity of its Background, which `object.base_color.a` holds.
@fragment
fn background_fragment(input: BackgroundOutput) -> @location(0) vec4<f32> {
    return vec4<f32>(displayed_x3d(input.color), object.base_color.a);
}

// A Background's image sides: a quad for each, its image's texture coordinates as X3D gives them,
// drawn at the far plane over the sky.  The base colour map is the side's image.
struct FaceOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
}

@vertex
fn face_vertex(@location(0) position: vec3<f32>, @location(1) uv: vec2<f32>) -> FaceOutput {
    var out: FaceOutput;
    let clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.clip = vec4<f32>(clip.x, clip.y, clip.w, clip.w);
    out.uv = uv;
    return out;
}

@fragment
fn face_fragment(input: FaceOutput) -> @location(0) vec4<f32> {
    let texel = textureSample(base_texture, base_sampler, input.uv);
    return vec4<f32>(displayed_x3d(texel.rgb), texel.a);
}

// An equirectangular panorama of linear radiance on a cube about the viewer: the cube's corners are
// the directions, which pbr.frag's dirToEquirect turns into the panorama's longitude and latitude.
// `object.params.x` is the exposure.
struct PanoramaOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) direction: vec3<f32>,
}

@vertex
fn panorama_vertex(@location(0) position: vec3<f32>) -> PanoramaOutput {
    var out: PanoramaOutput;
    let clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.clip = vec4<f32>(clip.x, clip.y, clip.w, clip.w);
    out.direction = position;
    return out;
}

const INV_TWO_PI: f32 = 0.1591549;

@fragment
fn panorama_fragment(input: PanoramaOutput) -> @location(0) vec4<f32> {
    let d = normalize(input.direction);
    let uv = vec2<f32>(atan2(d.z, d.x) * INV_TWO_PI + 0.5, acos(clamp(d.y, -1.0, 1.0)) * INV_PI);
    var color = textureSample(base_texture, base_sampler, uv).rgb * object.params.x;
    if (frame.extras.w <= 0.5) {
        color = tone_curve(color);
        if (frame.display.z > 0.5) { color = linear_to_srgb(color); } else { color = clamp(color, vec3<f32>(0.0), vec3<f32>(1.0)); }
    }
    return vec4<f32>(color, 1.0);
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

// A point light's shadow: the cube is read along the direction from the light to the receiver, at the depth
// a 90 degree projection over the cube's near and far planes gives that distance along its major axis.
fn cube_shadow(cube: u32, receiver: vec3<f32>) -> f32 {
    let centre = shadows.cube_centres[cube];
    let range = shadows.cube_ranges[cube];
    let world = (frame.eye_to_world * vec4<f32>(receiver, 1.0)).xyz;
    let direction = world - centre.xyz;
    let major = max(max(abs(direction.x), abs(direction.y)), abs(direction.z));
    if (major <= 0.0) { return 1.0; }
    let near = centre.w;
    let far = range.x;
    let ndc = (2.0 * far * near / major - (far + near)) / (near - far);
    let depth = 0.5 * ndc + 0.5;
    let reference = depth - (range.y * (range.z - depth) + range.w);
    if (reference < 0.0) { return 1.0; }
    return textureSampleCompareLevel(shadow_cubes, shadow_sampler, direction, i32(cube), reference);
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
        } else if (shadows.info[s].y < 1.5) {
            lit = directional_shadow(s, eye, receiver);
        } else {
            lit = cube_shadow(u32(shadows.fades[s].z + 0.5), receiver);
        }
        return mix(1.0, lit, shadows.info[s].z);
    }
    return 1.0;
}

@vertex
fn shadow_vertex(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return frame.projection * object.model_view * vec4<f32>(position, 1.0);
}

@vertex
fn shadow_instanced_vertex(@location(0) position: vec3<f32>, @builtin(instance_index) instance: u32
                           ) -> @builtin(position) vec4<f32> {
    return frame.projection * caster_views[instance] * vec4<f32>(position, 1.0);
}

@fragment
fn fragment_main(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return shade(input, front, object);
}

@fragment
fn fragment_instanced(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return shade(input, front, instances[input.instance]);
}

struct PickOutput {
    @location(0) id: u32,
    @location(1) depth: f32,
}

@fragment
fn fragment_pick(input: VertexOutput, @builtin(front_facing) front: bool) -> PickOutput {
    _ = shade(input, front, object);
    var out: PickOutput;
    out.id = input.instance;
    out.depth = input.clip.z;
    return out;
}

// A transparent surface drawn into the two targets of order-independent transparency (oit.py): its colour
// times its opacity a and the weight w, with the opacity for the product of (1 - a), and a * w.  The weight is
// _oit_inc.glsl's: nearer and more opaque fragments count for more.
struct WeightedOutput {
    @location(0) accumulated: vec4<f32>,
    @location(1) weight: vec4<f32>,
}

@fragment
fn fragment_weighted(input: VertexOutput, @builtin(front_facing) front: bool) -> WeightedOutput {
    let shaded = shade(input, front, object);
    let a = shaded.a;
    let w = clamp(pow(min(1.0, a * 10.0) + 0.01, 3.0) * 1e8 * pow(1.0 - input.clip.z * 0.9, 3.0), 1e-2, 3e3);
    var out: WeightedOutput;
    out.accumulated = vec4<f32>(shaded.rgb * a * w, a);
    out.weight = vec4<f32>(a * w, 0.0, 0.0, 0.0);
    return out;
}

// The backdrop at the screen position of the eye-space point `at`, as the light the lit side was drawn with.
fn backdrop_at(at: vec3<f32>, mip: f32) -> vec3<f32> {
    let clip = frame.projection * vec4<f32>(at, 1.0);
    let ndc = clip.xy / clip.w;
    let uv = clamp(vec2<f32>(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5), vec2<f32>(0.0), vec2<f32>(1.0));
    var texel = textureSampleLevel(backdrop_map, environment_sampler, uv, mip).rgb;
    if (frame.display.z > 0.5) { texel = srgb_to_linear(texel); }
    return texel;
}

// KHR_materials_transmission: what a ray through the surface brings, the backdrop read where the
// refracted ray leaves a volume of the draw's thickness (in world units: the draw's own scale), blurred by roughness
// and the index of refraction, tinted by the albedo and the volume's Beer-Lambert absorption, and weighted by the
// light the surface did not reflect.
fn transmitted_light(n: vec3<f32>, v: vec3<f32>, eye: vec3<f32>, albedo: vec3<f32>, roughness: f32,
                     f0: vec3<f32>, f90: f32, n_dot_v: f32, surface: Object) -> vec3<f32> {
    let ior = mapping.glass.y;
    let scale = (length(surface.model_view[0].xyz) + length(surface.model_view[1].xyz)
                 + length(surface.model_view[2].xyz)) / 3.0;
    let thickness = mapping.glass.z * scale;
    var absorption = vec3<f32>(1.0);
    if (mapping.attenuation.w > 0.0) {
        let sigma = -log(clamp(mapping.attenuation.rgb, vec3<f32>(1e-4), vec3<f32>(1.0))) / mapping.attenuation.w;
        absorption = exp(-sigma * thickness);
    }
    let mip = roughness * clamp(ior * 2.0 - 2.0, 0.0, 1.0) * f32(textureNumLevels(backdrop_map) - 1u);
    var behind: vec3<f32>;
    let dispersion = mapping.glass.w;
    if (dispersion > 0.0) {
        let half_spread = (ior - 1.0) * 0.025 * dispersion;
        let iors = vec3<f32>(ior - half_spread, ior, ior + half_spread);
        for (var c = 0; c < 3; c = c + 1) {
            let refracted = refract(-v, n, 1.0 / max(iors[c], 1.0001));
            behind[c] = backdrop_at(eye + refracted * max(thickness, 1e-3), mip)[c];
        }
    } else {
        let refracted = refract(-v, n, 1.0 / max(ior, 1.0001));
        behind = backdrop_at(eye + refracted * max(thickness, 1e-3), mip);
    }
    let table = env_brdf_approx(n_dot_v, roughness);
    let reflected = f0 * table.x + f90 * table.y;
    return behind * albedo * absorption * (vec3<f32>(1.0) - reflected);
}

// The lit colour of a fragment of `surface`: a draw's own block, or one instance's record.
fn shade(input: VertexOutput, front: bool, surface: Object) -> vec4<f32> {
    let draw_linear = frame.display.z > 0.5;
    let exposure = frame.display.x;
    let maps = u32(surface.params.z + 0.5);

    // Every map is read here, where the control flow depends on the uniform block alone.
    var base_texel = vec4<f32>(1.0);
    if ((maps & 1u) != 0u) {
        base_texel = textureSample(base_texture, base_sampler, uv_for(0u, input.uv, input.uv1));
    }
    var mr_texel = vec4<f32>(1.0);
    if ((maps & 2u) != 0u) {
        mr_texel = textureSample(metallic_roughness_texture, metallic_roughness_sampler, uv_for(1u, input.uv, input.uv1));
    }
    var normal_texel = vec3<f32>(0.5, 0.5, 1.0);
    if ((maps & 4u) != 0u) {
        normal_texel = textureSample(normal_texture, normal_sampler, uv_for(2u, input.uv, input.uv1)).xyz;
    }
    var shade = 1.0;
    if ((maps & 8u) != 0u) {
        let occluded = textureSample(occlusion_texture, occlusion_sampler, uv_for(3u, input.uv, input.uv1)).r;
        shade = 1.0 + surface.flags.y * (occluded - 1.0);
    }
    var glow = vec3<f32>(1.0);
    if ((maps & 16u) != 0u) {
        glow = textureSample(emissive_texture, emissive_sampler, uv_for(4u, input.uv, input.uv1)).rgb;
        if (draw_linear) { glow = srgb_to_linear(glow); }
    }
    var baked = vec3<f32>(0.0);
    if ((maps & 32u) != 0u) {
        baked = textureSample(light_texture, light_sampler, uv_for(5u, input.uv, input.uv1)).rgb * surface.emissive.w;
    }

    var albedo = surface.base_color.rgb;
    var alpha = surface.base_color.a;
    if ((maps & 1u) != 0u) {
        var rgb = base_texel.rgb;
        if (draw_linear) { rgb = srgb_to_linear(rgb); }
        albedo = albedo * rgb;
        alpha = alpha * base_texel.a;
    }
    if (surface.params.w > 0.5) {
        albedo = albedo * input.color.rgb;
        alpha = alpha * input.color.a;
    }

    if (alpha < surface.flags.w) { discard; }

    let eye_distance = length(input.eye);
    if (surface.flags.x > 0.5) {
        return vec4<f32>(finish(albedo, false, eye_distance), alpha);
    }

    var n = normalize(input.normal);
    if (!front) { n = -n; }
    if ((maps & 4u) != 0u && length(input.tangent.xyz) > 0.0) {
        let t = normalize(input.tangent.xyz - n * dot(n, input.tangent.xyz));
        var handedness = input.tangent.w;
        if (handedness == 0.0) { handedness = 1.0; }
        let b = cross(n, t) * handedness;
        let tangent_normal = normal_texel * 2.0 - vec3<f32>(1.0);
        n = normalize(mat3x3<f32>(t, b, n) * vec3<f32>(tangent_normal.xy * surface.flags.z, tangent_normal.z));
    }
    let v = normalize(-input.eye);
    let n_dot_v = max(dot(n, v), 1e-4);

    var metallic = surface.params.x;
    var roughness_factor = surface.params.y;
    if ((maps & 2u) != 0u) {
        roughness_factor = roughness_factor * mr_texel.g;
        metallic = metallic * mr_texel.b;
    }
    let roughness = clamp(roughness_factor, 0.04, 1.0);
    let alpha_r = roughness * roughness;
    let ior = mapping.glass.y;
    let ior_f0 = pow((ior - 1.0) / (ior + 1.0), 2.0);
    let f0 = mix(vec3<f32>(ior_f0), albedo, metallic);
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

    var ambient = frame.ambient.rgb * albedo * (1.0 - metallic) * shade;
    var reflection = vec3<f32>(0.0);
    if (frame.ibl.x > 1.5) {
        let intensity = frame.ibl.y;
        let fill = frame.ibl.z;
        let irradiance = textureSampleLevel(irradiance_map, environment_sampler, to_world(n), 0, 0.0).rgb;
        ambient = irradiance * intensity * fill * albedo * (1.0 - metallic) * shade;
        let radiance = textureSampleLevel(prefilter_map, environment_sampler, to_world(reflect(-v, n)), 0,
                                          roughness * frame.ibl.w).rgb
                       * intensity * mix(fill, 1.0, metallic);
        let ab = textureSampleLevel(brdf_table, environment_sampler, vec2<f32>(n_dot_v, roughness), 0.0).rg;
        reflection = radiance * (f0 * ab.x + f90 * ab.y) * shade;
    } else if (frame.ibl.x > 0.5) {
        let intensity = frame.ibl.y;
        let fill = frame.ibl.z;
        ambient = env_color(to_world(n)) * intensity * fill * albedo * (1.0 - metallic) * shade;
        let radiance = mix(env_color(to_world(reflect(-v, n))), vec3<f32>(0.5, 0.52, 0.55), roughness * 0.8)
                       * intensity * mix(fill, 1.0, metallic);
        let ab = env_brdf_approx(n_dot_v, roughness);
        reflection = radiance * (f0 * ab.x + f90 * ab.y) * shade;
    }
    if ((maps & 32u) != 0u) {
        let baked_ab = env_brdf_approx(n_dot_v, roughness);
        ambient = ambient + baked * albedo * (1.0 - metallic) * shade;
        reflection = reflection + baked * (f0 * baked_ab.x + f90 * baked_ab.y) * shade;
    }
    let emitted = surface.emissive.rgb * glow;
    var diffuse_term = ambient + diffuse_sum;
    let transmission = mapping.glass.x;
    if (transmission > 0.0) {
        diffuse_term = mix(diffuse_term, transmitted_light(n, v, input.eye, albedo, roughness, f0, f90, n_dot_v, surface),
                           transmission);
    }
    var color = diffuse_term + reflection + specular_sum + emitted;
    color = color * exposure;
    return vec4<f32>(finish(color, true, eye_distance), alpha);
}
