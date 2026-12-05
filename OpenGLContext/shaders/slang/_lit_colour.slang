// How the lit surface's module writes a colour: the sRGB decode, the frame's tone curve, its undoing for the bloom composite,
// and the fog of the draw.
#ifndef OGLC_LIT_COLOUR
#define OGLC_LIT_COLOUR
#include "_display.slang"
#include "_lit_frame.slang"

float3 srgb_to_linear(float3 c) {
    float3 low = c / 12.92;
    float3 high = pow((c + float3(0.055)) / 1.055, float3(2.4));
    return select(c <= float3(0.04045), low, high);
}

float3 frame_tone_curve(float3 x) {
    return tone_curve(x, int(frame.display.y + 0.5));
}

// The HDR colour the bloom composite turns into `shown`, a display colour in [0, 1].
float3 untoned(float3 shown) {
    float3 y = clamp(shown, 0.0, 1.0);
    if (frame.display.z > 0.5) y = srgb_to_linear(y);
    return untone_curve(y, int(frame.display.y + 0.5));
}

// The fog of the draw being shaded: a LocalFog's where the draw is in one (`local_fog_mode` is its mode plus one, 0 for none),
// else the scene's.  A FogCoordinate's depth is the share of the fog colour in place of the distance's (`vertex_fog_depth`).
static float local_fog_mode = 0.0;
static float4 local_fog = float4(0.0);
static bool has_fog_depth = false;
static float vertex_fog_depth = 0.0;

int fog_mode() {
    if (local_fog_mode > 0.5) return int(local_fog_mode + 0.5) - 1;
    return int(frame.extras.x + 0.5);
}

float4 fog_colour_density() {
    if (local_fog_mode > 0.5) return local_fog;
    return frame.fog;
}

float3 x3d_fogged(float3 color, float eye_distance) {
    int mode = fog_mode();
    float4 fog_state = fog_colour_density();
    float density = fog_state.w;
    if (mode <= 0 || density <= 0.0) return color;
    if (has_fog_depth) return lerp(color, fog_state.rgb, clamp(vertex_fog_depth, 0.0, 1.0));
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
    return lerp(color, fog_state.rgb, clamp(fog, 0.0, 1.0));
}

// A colour as it is written out: fogged, through the tone curve where `toned`,
// and encoded to sRGB where the draw is lit in linear light, in the order pbr.frag's
// finished() has them.
float3 finish(float3 color_in, bool toned, float eye_distance, bool draw_linear) {
    int mode = fog_mode();
    bool hdr = frame.extras.w > 0.5;
    float3 color = color_in;
    if (mode == 1 || (mode > 1 && !draw_linear)) color = x3d_fogged(color, eye_distance);
    if (hdr && toned && draw_linear == (frame.display.z > 0.5) && mode <= 1) return color;   // the bloom composite tone-maps and encodes
    if (toned) color = frame_tone_curve(color);
    if (draw_linear) {
        color = srgb_encode(color);
    } else {
        color = clamp(color, 0.0, 1.0);
    }
    if (mode > 1 && draw_linear) color = x3d_fogged(color, eye_distance);
    if (hdr) return untoned(color);
    return color;
}

// A colour X3D gives as displayed (a background, a line, a point): as it is in the
// engine's own scenes, and exposed and tone-mapped in a document (_displayed_inc.glsl).
float3 displayed_x3d(float3 color) {
    bool hdr = frame.extras.w > 0.5;
    if (frame.ambient.w > 0.5) {
        if (hdr) return color * frame.display.x;
        return clamp(frame_tone_curve(color * frame.display.x), 0.0, 1.0);
    }
    if (hdr) return untoned(color);
    return color;
}

#endif
