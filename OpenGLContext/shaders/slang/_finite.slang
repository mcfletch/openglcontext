// A colour that is not finite (a glint from a surface lit far past the range of a half float) is black: a NaN or an infinity
// in the scene would enter the history and the filters that read it, and stay there.
#ifndef OGLC_FINITE
#define OGLC_FINITE

#include "_screen_constants.slang"

float3 finite_colour(float3 c) {
    return select(isfinite(c), clamp(c, 0.0, FINITE_LIMIT), float3(0.0));
}

float4 finite_colour(float4 c) {
    return float4(finite_colour(c.rgb), isfinite(c.a) ? c.a : 0.0);
}

#endif
