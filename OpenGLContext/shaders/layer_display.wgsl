// The display and fog of a layer node in WGSL, for the volume shaders: the frame's exposure, tone curve and
// fog as the node's own uniform block holds them (passes/device/nodedrawers.display_block), and the order the GL
// layer shaders finish a colour in.  _layer_display.slang is the same for the Slang modules, and the tone
// curves are those of pbr_lit.slang's.
struct LayerDisplay {
    // x: exposure, y: tone curve code, z: 1 where colours are written encoded to sRGB, w: 1 for a document
    display: vec4<f32>,
    // rgb: the fog colour, w: its density (the reciprocal of the visibility range)
    fog: vec4<f32>,
    // x: the fog mode: 0 none, 1 aerial, 2 linear, 3 exponential; y: 1 where the frame is linear HDR for the bloom composite to tone-map
    fog_mode: vec4<f32>,
}

fn ld_tone_aces_narkowicz(x: vec3<f32>) -> vec3<f32> {
    let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), vec3<f32>(0.0), vec3<f32>(1.0));
}

const LD_ACES_INPUT = mat3x3<f32>(
    vec3<f32>(0.59719, 0.07600, 0.02840),
    vec3<f32>(0.35458, 0.90834, 0.13383),
    vec3<f32>(0.04823, 0.01566, 0.83777));
const LD_ACES_OUTPUT = mat3x3<f32>(
    vec3<f32>(1.60475, -0.10208, -0.00327),
    vec3<f32>(-0.53108, 1.10813, -0.07276),
    vec3<f32>(-0.07367, -0.00605, 1.07602));

fn ld_tone_aces_hill(x: vec3<f32>) -> vec3<f32> {
    let v = LD_ACES_INPUT * x;
    let a = v * (v + vec3<f32>(0.0245786)) - vec3<f32>(0.000090537);
    let b = v * (0.983729 * v + vec3<f32>(0.4329510)) + vec3<f32>(0.238081);
    return clamp(LD_ACES_OUTPUT * (a / b), vec3<f32>(0.0), vec3<f32>(1.0));
}

fn ld_tone_khronos_neutral(input: vec3<f32>) -> vec3<f32> {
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

fn ld_tone_curve(x: vec3<f32>, display: LayerDisplay) -> vec3<f32> {
    let code = i32(display.display.y + 0.5);
    if (code == 1) { return ld_tone_aces_narkowicz(x); }
    if (code == 2) { return ld_tone_aces_hill(x); }
    if (code == 3) { return ld_tone_aces_hill(x / 0.6); }
    if (code == 4) { return ld_tone_khronos_neutral(x); }
    return x;
}

fn ld_fogged(color: vec3<f32>, eye_distance: f32, display: LayerDisplay) -> vec3<f32> {
    let mode = i32(display.fog_mode.x + 0.5);
    let density = display.fog.w;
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
    return mix(color, display.fog.rgb, clamp(fog, 0.0, 1.0));
}

// A lit colour as the layer shaders write it: the aerial haze mixed in linear light, the exposure and the tone
// curve, a gamma of 2.2, and X3D's Fog mixed into the colour as displayed.
fn ld_finish(color_in: vec3<f32>, eye_distance: f32, display: LayerDisplay) -> vec3<f32> {
    let mode = i32(display.fog_mode.x + 0.5);
    var color = color_in;
    if (mode == 1) { color = ld_fogged(color, eye_distance, display); }
    var shown = pow(max(ld_tone_curve(color * display.display.x, display), vec3<f32>(0.0)), vec3<f32>(1.0 / 2.2));
    if (mode > 1) { shown = ld_fogged(shown, eye_distance, display); }
    if (display.fog_mode.y > 0.5) { shown = ld_untoned(shown, display); }
    return shown;
}

fn ld_srgb_to_linear(value: vec3<f32>) -> vec3<f32> {
    let c = clamp(value, vec3<f32>(0.0), vec3<f32>(1.0));
    let low = c / 12.92;
    let high = pow((c + vec3<f32>(0.055)) / 1.055, vec3<f32>(2.4));
    return select(high, low, c <= vec3<f32>(0.04045));
}

const LD_ACES_INPUT_INVERSE = mat3x3<f32>(
    vec3<f32>(1.764740972, -0.147027852, -0.036336830),
    vec3<f32>(-0.675777678, 1.160251512, -0.162436437),
    vec3<f32>(-0.088963294, -0.013223660, 1.198773267));
const LD_ACES_OUTPUT_INVERSE = mat3x3<f32>(
    vec3<f32>(0.643038249, 0.059268690, 0.005961901),
    vec3<f32>(0.311186752, 0.931436487, 0.063929016),
    vec3<f32>(0.045775457, 0.009294916, 0.930118384));

// The colour ld_tone_curve takes to `shown`, for shown in [0, 1]: _tonemap_inc.glsl's untoneCurve.
fn ld_untone_curve(shown: vec3<f32>, display: LayerDisplay) -> vec3<f32> {
    var y = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    let code = i32(display.display.y + 0.5);
    if (code == 1) {
        let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
        y = min(y, vec3<f32>(1.0 - 1e-6));
        let qa = c * y - vec3<f32>(a);
        let qb = d * y - vec3<f32>(b);
        let qc = e * y;
        return (-qb - sqrt(max(qb * qb - 4.0 * qa * qc, vec3<f32>(0.0)))) / (2.0 * qa);
    }
    if (code == 2 || code == 3) {
        let f = clamp(LD_ACES_OUTPUT_INVERSE * y, vec3<f32>(0.0), vec3<f32>(1.0));
        let qa = vec3<f32>(1.0) - 0.983729 * f;
        let qb = vec3<f32>(0.0245786) - 0.4329510 * f;
        let qc = -(vec3<f32>(0.000090537) + 0.238081 * f);
        let v = (-qb + sqrt(max(qb * qb - 4.0 * qa * qc, vec3<f32>(0.0)))) / (2.0 * qa);
        let x = LD_ACES_INPUT_INVERSE * v;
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

// The linear HDR colour the bloom composite (the tone curve, then the sRGB encoding where the frame is encoded) turns into
// `shown`, a display colour in [0, 1]: what a colour X3D gives as displayed is written as where bloom is on.
fn ld_untoned(shown: vec3<f32>, display: LayerDisplay) -> vec3<f32> {
    var y = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    if (display.display.z > 0.5) { y = ld_srgb_to_linear(y); }
    return ld_untone_curve(y, display);
}
