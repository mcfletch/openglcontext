// The corner of the one triangle that covers the target, for the passes whose fragments read their own pixel
// coordinates and no texture coordinate.
#ifndef OGLC_COVER
#define OGLC_COVER

float4 covering_corner(uint index, float depth) {
    float2 corner = float2(float((index << 1u) & 2u), float(index & 2u));
    return float4(corner * 2.0 - 1.0, depth, 1.0);
}

#endif
