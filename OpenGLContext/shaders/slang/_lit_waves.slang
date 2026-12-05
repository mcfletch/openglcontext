// The wave field of _wave_inc.glsl: the swell that moves water's vertices and the fine ripple that tilts its normal.
#ifndef OGLC_LIT_WAVES
#define OGLC_LIT_WAVES
#include "_lit_frame.slang"

// Three crossing trains read from the position in the sheet's own x and z: each train's turn from the style's heading, its share of
// the amplitude and how much longer its wavelength is.
static const float3 WAVE_TRAINS[3] = {float3(0.0, 1.0, 1.0), float3(0.62, 0.55, 0.61), float3(-1.13, 0.34, 1.47)};
static const float TWO_PI = 6.283185307179586;

float wave_heading(float2 flow) {
    if (flow.x != 0.0 || flow.y != 0.0) return atan2(flow.y, flow.x);
    return 0.0;
}

struct Waved {
    float3 position;
    float3 normal;
};

// A model-space position displaced by the wave and the normal re-derived from its slopes.
Waved waved(float3 position, float3 normal, float4 wave0, float4 wave1) {
    Waved result = {position, normal};
    if (wave0.y <= 0.0) return result;
    float heading = wave_heading(wave1.yz);
    float height = 0.0;
    float2 slope = float2(0.0);
    for (uint i = 0u; i < 3u; i++) {
        float angle = heading + WAVE_TRAINS[i].x;
        float amplitude = wave0.x * WAVE_TRAINS[i].y;
        float number = TWO_PI / max(wave0.y * WAVE_TRAINS[i].z, 1e-6);
        float along = position.x * cos(angle) + position.z * sin(angle);
        float phase = number * along - number * wave0.z * wave1.w;
        height = height + amplitude * sin(phase);
        float rate = amplitude * number * cos(phase);
        slope = slope + rate * float2(cos(angle), sin(angle));
    }
    result.position.y = position.y + height;
    result.normal = normalize(float3(-slope.x, 1.0, -slope.y));
    return result;
}

// The fine ripple: six trains, each one's turn from the heading, its share of the steepness and its wavelength as a share of
// the style's ripple scale.
static const float3 RIPPLE_TRAINS[6] = {
    float3(0.0, 1.0, 1.0), float3(0.9, 0.8, 0.73), float3(-0.7, 0.6, 0.53),
    float3(2.1, 0.5, 1.37), float3(-1.9, 0.45, 0.41), float3(0.35, 0.35, 1.83)};
static const float WAVE_GRAVITY = 9.81;
// The gusts the ripple's strength varies with: a turn from the heading and a length in multiples of the ripple scale.
static const float2 GUST_TRAINS[2] = {float2(0.4, 23.0), float2(-1.3, 37.0)};
static const float GUST_CALM = 0.1;
static const float GUST_PEAK = 1.6;
static const float GUST_DRIFT = 0.6;
// A train fades out as its wavelength falls from this many pixels across to half as many.
static const float PIXELS_PER_WAVE = 4.0;

float wave_gust(float2 at, float heading, float when, float scale, float speed) {
    float drift = speed * GUST_DRIFT * when;
    float total = 0.0;
    for (uint i = 0u; i < 2u; i++) {
        float angle = heading + GUST_TRAINS[i].x;
        float along = at.x * cos(angle) + at.y * sin(angle) - drift;
        total = total + sin(TWO_PI * along / (scale * GUST_TRAINS[i].y));
    }
    return GUST_CALM + (GUST_PEAK - GUST_CALM) * (0.5 + 0.25 * total);
}

// The ripple's slopes at a point of the sheet, ``footprint`` metres of surface to a pixel.
float2 wave_ripple(float2 surface, float footprint, float4 wave0, float4 wave1) {
    if (wave0.y <= 0.0 || wave0.w <= 0.0) return float2(0.0);
    float2 flow = wave1.yz;
    bool flowing = flow.x != 0.0 || flow.y != 0.0;
    bool moving = (wave0.x != 0.0 && wave0.z != 0.0) || flowing;
    float when = 0.0;
    if (moving) when = wave1.w;
    float2 drift = surface - flow * when;
    float heading = wave_heading(flow);
    float scale = max(wave1.x, 1e-6);
    float strength = wave0.w * wave_gust(drift, heading, when, scale, wave0.z);
    float2 slope = float2(0.0);
    for (uint i = 0u; i < 6u; i++) {
        float wavelength = scale * RIPPLE_TRAINS[i].z;
        float shown = 1.0;
        if (footprint > 0.0) {
            shown = clamp((wavelength / footprint - PIXELS_PER_WAVE * 0.5) / (PIXELS_PER_WAVE * 0.5), 0.0, 1.0);
        }
        float angle = heading + RIPPLE_TRAINS[i].x;
        float number = TWO_PI / wavelength;
        float along = drift.x * cos(angle) + drift.y * sin(angle);
        float tilt = strength * RIPPLE_TRAINS[i].y * shown * cos(number * along - sqrt(WAVE_GRAVITY * number) * when);
        slope = slope + tilt * float2(cos(angle), sin(angle));
    }
    return slope;
}

#endif
