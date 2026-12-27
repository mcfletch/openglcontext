// The frame before, read from the texels that show the pixel's own surface.  A module includes this after declaring the textures `previous`
// (what the frame before wrote) and `previous_guide` (its guide, whose w is the distance in front of the eye, 0 for no surface).
#ifndef OGLC_SURFACE_HISTORY
#define OGLC_SURFACE_HISTORY
#include "_screen_constants.slang"

// How far a texel's distance may be from the one expected: what one texel of the surface at its slant (the eye-space normal `n`, a texel
// `footprint` metres wide) moves the distance by, and a share of the distance, which is far less than a column stands in front of the wall behind it.
float history_tolerance(float expected, float footprint, float3 n) {
    float slope = min(length(n.xy) / max(abs(n.z), 0.2), HISTORY_STEEPEST);
    return HISTORY_SHARE * expected + HISTORY_METRES + HISTORY_SLANT * footprint * slope;
}

// The frame before's value at `uv` (texture coordinates): the bilinear mean of the four texels about it that show this pixel's surface,
// which is to say a distance in front of the eye the frame before within `tolerance` of `expected`, the one reprojecting the pixel's point gives.
// A texel that shows another surface (a column against the wall behind it), that the frame before saw nothing of, or that holds no value
// is left out, and the weights of the others are made to sum to one.  `least_alpha` leaves out texels of less alpha, and `found` says whether any texel counted.
float4 history_at(float2 uv, float expected, float tolerance, float least_alpha, out bool found) {
    uint width, height;
    previous_guide.GetDimensions(width, height);
    int2 size = int2(int(width), int(height));
    // An orthographic projection has 1 for every w, which says nothing of the distance.
    bool orthographic = abs(expected - 1.0) < 1e-5;
    float2 at = uv * float2(size) - 0.5;
    int2 base = int2(floor(at));
    float2 fraction = at - float2(base);
    float4 sum = float4(0.0);
    float total = 0.0;
    for (int i = 0; i < 4; i++) {
        int2 offset = int2(i & 1, i >> 1);
        int2 texel = base + offset;
        if (any(texel < int2(0)) || any(texel >= size)) continue;
        float then = previous_guide.Load(int3(texel, 0)).w;
        if (then <= 0.0 || (!orthographic && abs(then - expected) > tolerance)) continue;
        float4 earlier = previous.Load(int3(texel, 0));
        if (earlier.a < least_alpha) continue;
        float weight = (offset.x == 1 ? fraction.x : 1.0 - fraction.x) * (offset.y == 1 ? fraction.y : 1.0 - fraction.y) + 1e-4;
        sum += weight * earlier;
        total += weight;
    }
    found = total > 0.0;
    return found ? sum / total : float4(0.0);
}

#endif
