// The block the shadow maps' lookups read (webgpushadow.pack_shadows), declared once for the lit surfaces (_lit_frame.slang) and the
// fog's cells (fog_inject.slang), and the depth a point light's cube is read at.  It declares no binding.
#ifndef OGLC_SHADOWS_BLOCK
#define OGLC_SHADOWS_BLOCK

// A layer of the depth array for each spot light and each cascade of a directional one.
struct Shadows {
    // x: the lights with a map, y: the normal offset in world units, z: one texel in uv, w: 1 for soft shadows
    float4 params;
    // each slot: x: the light's index, y: 0 spot, 1 directional or 2 point, z: intensity, w: cascades
    float4 info[8];
    // x, y: the eye depths between which a directional shadow fades to none (y 0 for no fade), z: the slot's first
    // layer, or its cube for a point light; w: 1 for a view the cascades were not fitted to, which takes the first
    // cascade whose map holds a point and fades none
    float4 fades[8];
    // the eye depth each cascade ends at
    float4 splits[8];
    // each layer: eye space to the light's clip space
    float4x4 matrices[32];
    // each layer: the bias terms of shadowmath.depth_bias_terms
    float4 biases[32];
    // each cube: the light's world position and its near plane
    float4 cube_centres[8];
    // each cube: the far plane, then the bias terms of its faces
    float4 cube_ranges[8];
    // each cube: x the radius of its light's source (0 for one read), y the reads spread across it
    float4 cube_sources[8];
};

// The first layer of a slot's maps, or its cube.  The block holds a whole number exactly, so no half is added before it is truncated:
// NVIDIA's compiler (580.196) takes float(int(x + 0.5)) for x + 0.5, and a sampler given that as an array layer rounds 1.5 to 2.
int slot_layer(Shadows held, uint slot) {
    return int(held.fades[slot].z);
}

// The depth the faces of a point light's cube hold along `direction`, from the light: a 90 degree projection over the planes of `centre` and
// `range` (Shadows.cube_centres and cube_ranges) at the distance along the major axis.  A `direction` of no length has none.
float cube_depth(float3 direction, float4 centre, float4 range) {
    float major = max(max(abs(direction.x), abs(direction.y)), abs(direction.z));
    float near_plane = centre.w;
    float far_plane = range.x;
    float ndc = (2.0 * far_plane * near_plane / major - (far_plane + near_plane)) / (near_plane - far_plane);
    return 0.5 * ndc + 0.5;
}

// What the cube is compared with for a receiver at `depth`: the depth less the bias of its faces.
float cube_reference(float depth, float4 range) {
    return depth - (range.y * (range.z - depth) + range.w);
}

#endif
