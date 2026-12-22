// The block the shadow maps' lookups read (webgpushadow.pack_shadows), declared once for the lit surfaces (_lit_frame.slang) and the
// fog's cells (fog_inject.slang).  It declares no binding.
#ifndef OGLC_SHADOWS_BLOCK
#define OGLC_SHADOWS_BLOCK

// A layer of the depth array for each spot light and each cascade of a directional one.
struct Shadows {
    // x: the lights with a map, y: the normal offset in world units, z: one texel in uv, w: 1 for soft shadows
    float4 params;
    // each slot: x: the light's index, y: 0 spot, 1 directional or 2 point, z: intensity, w: cascades
    float4 info[4];
    // x, y: the eye depths between which a directional shadow fades to none (y 0 for no fade), z: the slot's first
    // layer, or its cube for a point light
    float4 fades[4];
    // the eye depth each cascade ends at
    float4 splits[4];
    // each layer: eye space to the light's clip space
    float4x4 matrices[16];
    // each layer: the bias terms of shadowmath.depth_bias_terms
    float4 biases[16];
    // each cube: the light's world position and its near plane
    float4 cube_centres[4];
    // each cube: the far plane, then the bias terms of its faces
    float4 cube_ranges[4];
};

#endif
