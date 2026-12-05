// The display and fog of a layer node (terrain, vegetation, particles, splats): the frame's exposure,
// tone curve and fog as the node's own uniform block holds them (passes/webgpunodes.display_block), and
// the order the GL layer shaders finish a colour in.
#ifndef OGLC_LAYER_DISPLAY
#define OGLC_LAYER_DISPLAY
#include "_display.slang"

struct LayerDisplay {
    // x: exposure, y: tone curve code, z: 1 where colours are written encoded to sRGB, w: 1 for a document
    float4 display;
    // rgb: the fog colour, w: its density (the reciprocal of the visibility range)
    float4 fog;
    // x: the fog mode: 0 none, 1 aerial, 2 linear, 3 exponential; y: 1 where the frame is linear HDR for the bloom composite to tone-map
    float4 fog_mode;
};

float3 ld_tone_curve(float3 x, LayerDisplay display) {
    return tone_curve(x, int(display.display.y + 0.5));
}

float3 ld_fogged(float3 color, float eye_distance, LayerDisplay display) {
    int mode = int(display.fog_mode.x + 0.5);
    float density = display.fog.w;
    if (mode <= 0 || density <= 0.0) return color;
    float reach = density * eye_distance;
    float fog;
    if (mode == 1) {
        fog = 1.0 - exp(-reach);
    } else if (mode == 2) {
        fog = reach;
    } else {
        float clear = 1.0 - reach;
        fog = clear > 0.0 ? 1.0 - exp(-reach / max(clear, 1e-6)) : 1.0;
    }
    return lerp(color, display.fog.rgb, clamp(fog, 0.0, 1.0));
}

float3 ld_srgb_to_linear(float3 value) {
    float3 c = clamp(value, 0.0, 1.0);
    float3 low = c / 12.92;
    float3 high = pow((c + 0.055) / 1.055, float3(2.4));
    return select(c <= float3(0.04045), low, high);
}

// Each row of these is a column of the matrix, which a colour multiplies from the left.
static const float3x3 LD_ACES_INPUT_INVERSE = float3x3(
    1.764740972, -0.147027852, -0.036336830,
    -0.675777678, 1.160251512, -0.162436437,
    -0.088963294, -0.013223660, 1.198773267);
static const float3x3 LD_ACES_OUTPUT_INVERSE = float3x3(
    0.643038249, 0.059268690, 0.005961901,
    0.311186752, 0.931436487, 0.063929016,
    0.045775457, 0.009294916, 0.930118384);

// The colour ld_tone_curve takes to `shown`, for shown in [0, 1]: _tonemap_inc.glsl's untoneCurve.
float3 ld_untone_curve(float3 shown, LayerDisplay display) {
    float3 y = clamp(shown, 0.0, 1.0);
    int code = int(display.display.y + 0.5);
    if (code == 1) {
        const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
        y = min(y, float3(1.0 - 1e-6));
        float3 qa = c * y - a;
        float3 qb = d * y - b;
        float3 qc = e * y;
        return (-qb - sqrt(max(qb * qb - 4.0 * qa * qc, float3(0.0)))) / (2.0 * qa);
    }
    if (code == 2 || code == 3) {
        float3 f = clamp(mul(y, LD_ACES_OUTPUT_INVERSE), 0.0, 1.0);
        float3 qa = 1.0 - 0.983729 * f;
        float3 qb = 0.0245786 - 0.4329510 * f;
        float3 qc = -(0.000090537 + 0.238081 * f);
        float3 v = (-qb + sqrt(max(qb * qb - 4.0 * qa * qc, float3(0.0)))) / (2.0 * qa);
        float3 x = mul(v, LD_ACES_INPUT_INVERSE);
        if (code == 3) return x * 0.6;
        return x;
    }
    if (code == 4) {
        y = min(y, float3(1.0 - 1e-6));
        const float start = 0.8 - 0.04;
        float new_peak = max(y.r, max(y.g, y.b));
        float3 color = y;
        if (new_peak >= start) {
            float d = 1.0 - start;
            float peak = d * d / (1.0 - new_peak) - d + start;
            float g = 1.0 - 1.0 / (0.15 * (peak - new_peak) + 1.0);
            color = (y - g * new_peak) / (1.0 - g) * (peak / new_peak);
        }
        float low = max(min(color.r, min(color.g, color.b)), 0.0);
        float original = low + 0.04;
        if (low < 0.04) original = sqrt(low / 6.25);
        return color + (original - low);
    }
    return y;
}

// The linear HDR colour the bloom composite (the tone curve, then the sRGB encoding where the frame is encoded) turns into
// `shown`, a display colour in [0, 1]: what a colour X3D gives as displayed is written as where bloom is on.
float3 ld_untoned(float3 shown, LayerDisplay display) {
    float3 y = clamp(shown, 0.0, 1.0);
    if (display.display.z > 0.5) y = ld_srgb_to_linear(y);
    return ld_untone_curve(y, display);
}

// A lit colour as the layer shaders write it: the aerial haze mixed in linear light, the exposure and the tone
// curve, a gamma of 2.2, and X3D's Fog mixed into the colour as displayed.
float3 ld_finish(float3 color_in, float eye_distance, LayerDisplay display) {
    int mode = int(display.fog_mode.x + 0.5);
    float3 color = color_in;
    if (mode == 1) color = ld_fogged(color, eye_distance, display);
    float3 shown = pow(max(ld_tone_curve(color * display.display.x, display), float3(0.0)), float3(1.0 / 2.2));
    if (mode > 1) shown = ld_fogged(shown, eye_distance, display);
    if (display.fog_mode.y > 0.5) shown = ld_untoned(shown, display);
    return shown;
}

#endif
