// The froxel grid of volumetric fog as its three shaders read it (passes/fogvolume.py, passes/device/fogpasses.py): the block, the cells
// and how a depth and a slice map to each other.  A cell is a float4.  A module includes this after declaring its own bindings.
//
// A cell is a column of the view, from the left at x = 0 and from the bottom at y = 0, and a slice of its depth.  Slice k covers the
// depths slice_depth(k) to slice_depth(k + 1) along the view axis, spaced exponentially from `near` to `range`.
#ifndef OGLC_FOG_GRID
#define OGLC_FOG_GRID
#include "_frame.slang"

static const float FOG_PI = 3.14159265358979;
static const uint FOG_LIGHTS = 16u;

struct FogParams {
    // eye space to world space, and the clip space of the projection the grid is laid over to eye space
    float4x4 eye_to_world;
    float4x4 inverse_projection;
    // world space to the clip space the frame before laid the grid over
    float4x4 world_to_previous;
    // columns, rows, slices, and 1 where the history is read
    float4 dims;
    // x: the depth of the first slice, y: the natural log of the range over it, z: the range, w: the frame's exposure
    float4 depths;
    // x: the extinction in 1/m, y: the anisotropy, z: how fast the extinction falls above the base height in 1/m, w: the base height
    float4 medium;
    // rgb: the colour the medium scatters, w: the weight of this frame against the history
    float4 colour;
    // rgb: the radiance scattered evenly from every direction
    float4 ambient;
    // xyz: where in its cell a frame samples, w: the frame's number
    float4 jitter;
    // x: how far a ray starts off a point, y: how far a ray toward a directional light goes, z and w: the projection's third and
    // third-row terms that turn a depth buffer value into a depth along the view axis, P[3][2] and P[2][2]
    float4 reach;
    // x: how many lights, y: a bit for each whose visibility is traced
    uint4 counts;
    // each light's index among the frame's lamps, which the shadow maps are named by, or 0xFFFFFFFF for a light that is no lamp
    uint4 origins[4];
    Light lights[16];
};

int3 grid_size(FogParams params) {
    return int3(int(params.dims.x + 0.5), int(params.dims.y + 0.5), int(params.dims.z + 0.5));
}

uint cell_index(FogParams params, int3 cell) {
    int3 size = grid_size(params);
    return uint((cell.z * size.y + cell.y) * size.x + cell.x);
}

// The depth along the view axis `slice` slices from the eye.
float slice_depth(FogParams params, float slice) {
    return params.depths.x * exp(params.depths.y * slice / params.dims.z);
}

// The inverse of slice_depth, 0 for a depth nearer than the first slice.
float depth_slice(FogParams params, float depth) {
    return max(0.0, params.dims.z * log(max(depth, params.depths.x) / params.depths.x) / params.depths.y);
}

// The eye-space ray through the point `uv` of the view (0 to 1 from the bottom left), scaled to be one metre along the view axis: its
// length is how much farther a ray goes through a slice than the slice is thick.
float3 eye_ray(float4x4 inverse_projection, float2 uv) {
    float4 p = mul(inverse_projection, float4(uv * 2.0 - 1.0, 1.0, 1.0));
    float3 direction = p.xyz / p.w;
    return direction / -direction.z;
}

#endif
