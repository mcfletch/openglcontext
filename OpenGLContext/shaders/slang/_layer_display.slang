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

// The linear HDR colour the bloom composite (the tone curve, then the sRGB encoding where the frame is encoded) turns into
// `shown`, a display colour in [0, 1]: what a colour X3D gives as displayed is written as where bloom is on.
float3 ld_untoned(float3 shown, LayerDisplay display) {
    float3 y = clamp(shown, 0.0, 1.0);
    if (display.display.z > 0.5) y = ld_srgb_to_linear(y);
    return untone_curve(y, int(display.display.y + 0.5));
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
