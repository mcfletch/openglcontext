// The normal of the triangle a pixel shows, from the depth about it: the shading normal tilts away from it where a
// normal map or a smoothed vertex normal does, and a ray that starts off a surface has to start off the triangle.  A
// module includes this after _gbuffer_view.slang.
#ifndef OGLC_GEOMETRIC_NORMAL
#define OGLC_GEOMETRIC_NORMAL

// The spacing of the depth buffer's 32-bit values at its far end, which bounds the error of a position found from them.
static const float DEPTH_STEP = 5.9604645e-8;
// Whether the depth buffer places adjacent pixels closely enough to show the slope between them, `pixel` being at `p`.  It does not where
// one step of the buffer moves a point by an eighth or more of the spacing of the pixels: far from the camera, or with many pixels to
// a degree.
bool depth_resolves(float4x4 inverse_projection, float2 texel, int2 pixel, float3 p) {
    float2 uv = (float2(pixel) + 0.5) * texel;
    float depth = depth_at(pixel);
    float unsure = length(view_position(inverse_projection, uv, depth - DEPTH_STEP) - p);
    float spacing = length(view_position(inverse_projection, uv + float2(texel.x, 0.0), depth) - p);
    return 8.0 * unsure < spacing;
}

// The step from `p`, the eye-space point of `pixel`, to its neighbour along `step`, from whichever side of the pixel is
// nearer in depth, so that an edge beside it is not taken for the surface.
float3 surface_step(float4x4 inverse_projection, float2 texel, int2 pixel, int2 step, float3 p) {
    int2 limit = depth_size() - int2(1);
    int2 ahead = clamp(pixel + step, int2(0), limit);
    int2 behind = clamp(pixel - step, int2(0), limit);
    float3 forward = view_position(inverse_projection, (float2(ahead) + 0.5) * texel, depth_at(ahead)) - p;
    float3 backward = p - view_position(inverse_projection, (float2(behind) + 0.5) * texel, depth_at(behind));
    if (all(ahead == pixel)) return backward;
    if (all(behind == pixel)) return forward;
    return abs(forward.z) < abs(backward.z) ? forward : backward;
}

// The triangle's normal at `pixel`, turned to the side `shading` is on; `shading` where the depth gives none.
float3 geometric_normal(float4x4 inverse_projection, float2 texel, int2 pixel, float3 p, float3 shading) {
    float3 across = surface_step(inverse_projection, texel, pixel, int2(1, 0), p);
    float3 up = surface_step(inverse_projection, texel, pixel, int2(0, 1), p);
    float3 found = cross(across, up);
    if (dot(found, found) < 1e-20) return shading;
    found = normalize(found);
    return dot(found, shading) < 0.0 ? -found : found;
}

// geometric_normal() for a caller whose `shading` is the surface's own normal, which is the answer where the depth buffer cannot resolve
// the slope between adjacent pixels.  A caller with only the direction it sees the surface from takes geometric_normal().
float3 resolved_normal(float4x4 inverse_projection, float2 texel, int2 pixel, float3 p, float3 shading) {
    if (!depth_resolves(inverse_projection, texel, pixel, p)) return shading;
    return geometric_normal(inverse_projection, texel, pixel, p, shading);
}

#endif
