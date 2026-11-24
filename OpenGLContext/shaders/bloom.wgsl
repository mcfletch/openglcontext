// The bloom of passes/bloom.py in WGSL: the bright pass, the separable blur and the
// composite, over a full-screen triangle.  The scene is read as linear HDR; the
// composite adds the glow and writes it through the frame's tone curve, encoded to
// sRGB where the frame is.

struct Post {
    // x: the bright-pass threshold, y: the composite's strength, z: the tone curve code, w: 1 where the frame is encoded to sRGB
    settings: vec4<f32>,
    // the texel step of a blur, along one axis
    direction: vec4<f32>,
    // the texel centres a sample may reach: min.xy, max.xy
    bounds: vec4<f32>,
}

@group(0) @binding(0) var<uniform> post: Post;
@group(1) @binding(0) var image: texture_2d<f32>;
@group(1) @binding(1) var image_sampler: sampler;
@group(1) @binding(2) var glow: texture_2d<f32>;

struct Screen {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
}

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> Screen {
    var out: Screen;
    let p = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    out.uv = vec2<f32>(p.x, 1.0 - p.y);
    out.clip = vec4<f32>(p * 2.0 - 1.0, 0.0, 1.0);
    return out;
}

fn tap(source: texture_2d<f32>, at: vec2<f32>) -> vec3<f32> {
    return textureSampleLevel(source, image_sampler, clamp(at, post.bounds.xy, post.bounds.zw), 0.0).rgb;
}

@fragment
fn bright_fragment(input: Screen) -> @location(0) vec4<f32> {
    let c = tap(image, input.uv);
    let l = dot(c, vec3<f32>(0.2126, 0.7152, 0.0722));
    let k = clamp((l - post.settings.x) / max(post.settings.x, 1e-3), 0.0, 1.0);
    return vec4<f32>(c * k, 1.0);
}

const WEIGHTS = array<f32, 5>(0.227027, 0.194594, 0.121621, 0.054054, 0.016216);

@fragment
fn blur_fragment(input: Screen) -> @location(0) vec4<f32> {
    var c = tap(image, input.uv) * WEIGHTS[0];
    for (var i = 1; i < 5; i = i + 1) {
        let step = post.direction.xy * f32(i);
        c = c + tap(image, input.uv + step) * WEIGHTS[i];
        c = c + tap(image, input.uv - step) * WEIGHTS[i];
    }
    return vec4<f32>(c, 1.0);
}

fn srgb_encode(value: vec3<f32>) -> vec3<f32> {
    let c = clamp(value, vec3<f32>(0.0), vec3<f32>(1.0));
    let low = c * 12.92;
    let high = 1.055 * pow(c, vec3<f32>(1.0 / 2.4)) - vec3<f32>(0.055);
    return select(high, low, c <= vec3<f32>(0.0031308));
}

fn tone_aces_narkowicz(x: vec3<f32>) -> vec3<f32> {
    let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), vec3<f32>(0.0), vec3<f32>(1.0));
}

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
    let code = i32(post.settings.z + 0.5);
    if (code == 1) { return tone_aces_narkowicz(x); }
    if (code == 2) { return tone_aces_hill(x); }
    if (code == 3) { return tone_aces_hill(x / 0.6); }
    if (code == 4) { return tone_khronos_neutral(x); }
    return x;
}

@fragment
fn composite_fragment(input: Screen) -> @location(0) vec4<f32> {
    let hdr = textureSampleLevel(image, image_sampler, input.uv, 0.0).rgb
            + post.settings.y * tap(glow, input.uv);
    let shown = tone_curve(hdr);
    var out = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    if (post.settings.w > 0.5) { out = srgb_encode(shown); }
    return vec4<f32>(out, 1.0);
}
