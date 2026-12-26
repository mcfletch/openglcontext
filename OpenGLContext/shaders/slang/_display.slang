// How a linear colour is shown: the tone curves of passes/tonemapping.py and the sRGB encoding, and the curves of a scene's Fog.
#ifndef OGLC_DISPLAY
#define OGLC_DISPLAY

float3 srgb_encode(float3 value) {
    float3 c = clamp(value, 0.0, 1.0);
    float3 low = c * 12.92;
    float3 high = 1.055 * pow(c, float3(1.0 / 2.4)) - 0.055;
    return select(c <= float3(0.0031308), low, high);
}

float3 tone_aces_narkowicz(float3 x) {
    const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

// Each row of these is a column of the matrix, which a colour multiplies from the left.
static const float3x3 ACES_INPUT = float3x3(
    0.59719, 0.07600, 0.02840,
    0.35458, 0.90834, 0.13383,
    0.04823, 0.01566, 0.83777);
static const float3x3 ACES_OUTPUT = float3x3(
    1.60475, -0.10208, -0.00327,
    -0.53108, 1.10813, -0.07276,
    -0.07367, -0.00605, 1.07602);

float3 tone_aces_hill(float3 x) {
    float3 v = mul(x, ACES_INPUT);
    float3 a = v * (v + 0.0245786) - 0.000090537;
    float3 b = v * (0.983729 * v + 0.4329510) + 0.238081;
    return clamp(mul(a / b, ACES_OUTPUT), 0.0, 1.0);
}

float3 tone_khronos_neutral(float3 input) {
    const float start = 0.8 - 0.04;
    const float desaturation = 0.15;
    float3 color = input;
    float low = min(color.r, min(color.g, color.b));
    float offset = 0.04;
    if (low < 0.08) offset = low - 6.25 * low * low;
    color -= offset;
    float peak = max(color.r, max(color.g, color.b));
    if (peak < start) return color;
    float d = 1.0 - start;
    float new_peak = 1.0 - d * d / (peak + d - start);
    color *= new_peak / peak;
    float g = 1.0 - 1.0 / (desaturation * (peak - new_peak) + 1.0);
    return lerp(color, float3(new_peak), g);
}

float3 tone_curve(float3 x, int code) {
    if (code == 1) return tone_aces_narkowicz(x);
    if (code == 2) return tone_aces_hill(x);
    if (code == 3) return tone_aces_hill(x / 0.6);
    if (code == 4) return tone_khronos_neutral(x);
    return x;
}

// Each row of these is a column of the matrix, which a colour multiplies from the left.
static const float3x3 ACES_INPUT_INVERSE = float3x3(
    1.764740972, -0.147027852, -0.036336830,
    -0.675777678, 1.160251512, -0.162436437,
    -0.088963294, -0.013223660, 1.198773267);
static const float3x3 ACES_OUTPUT_INVERSE = float3x3(
    0.643038249, 0.059268690, 0.005961901,
    0.311186752, 0.931436487, 0.063929016,
    0.045775457, 0.009294916, 0.930118384);

// The colour tone_curve takes to `shown`, for shown in [0, 1]: _tonemap_inc.glsl's untoneCurve.
float3 untone_curve(float3 shown, int code) {
    float3 y = clamp(shown, 0.0, 1.0);
    if (code == 1) {
        const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
        y = min(y, float3(1.0 - 1e-6));
        float3 qa = c * y - a;
        float3 qb = d * y - b;
        float3 qc = e * y;
        return (-qb - sqrt(max(qb * qb - 4.0 * qa * qc, float3(0.0)))) / (2.0 * qa);
    }
    if (code == 2 || code == 3) {
        float3 f = clamp(mul(y, ACES_OUTPUT_INVERSE), 0.0, 1.0);
        float3 qa = 1.0 - 0.983729 * f;
        float3 qb = 0.0245786 - 0.4329510 * f;
        float3 qc = -(0.000090537 + 0.238081 * f);
        float3 v = (-qb + sqrt(max(qb * qb - 4.0 * qa * qc, float3(0.0)))) / (2.0 * qa);
        float3 x = mul(v, ACES_INPUT_INVERSE);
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

// The share of a surface's colour the fog takes at `reach`, the distance over the visibility range, by the fog's mode: 1 aerial, 2 linear,
// 3 exponential.
float fog_share(int mode, float reach) {
    float fog;
    if (mode == 1) {
        fog = 1.0 - exp(-reach);
    } else if (mode == 2) {
        fog = reach;
    } else {
        float clear = 1.0 - reach;
        fog = clear > 0.0 ? 1.0 - exp(-reach / max(clear, 1e-6)) : 1.0;
    }
    return clamp(fog, 0.0, 1.0);
}

#endif
