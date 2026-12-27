// The weight of a texel of a half-size traced signal toward a pixel of the frame, for the joint bilateral upsample of the passes that
// apply one (ssr_apply.slang, ao_apply.slang): the texel's surface is the pixel's where it lies in the pixel's plane and the triangle
// it belongs to faces as the pixel's does, both from the depth, so that the tilt of a normal map does not tell one surface from two.
// A module includes this after _gbuffer_view.slang and _geometric_normal.slang.
#ifndef OGLC_UPSAMPLE
#define OGLC_UPSAMPLE
#include "_screen_constants.slang"

// A pixel of the frame as the upsample sees it: where it is in the eye's space, the normal of its triangle and its distance.
struct UpsampleCentre {
    float3 position;
    float3 flat_normal;
    float distance;
};

UpsampleCentre upsample_centre(float4x4 inverse_projection, float2 texel, int2 pixel, float3 shading) {
    UpsampleCentre centre;
    float depth = depth_at(pixel);
    centre.position = view_position(inverse_projection, (float2(pixel) + 0.5) * texel, depth);
    centre.flat_normal = resolved_normal(inverse_projection, texel, pixel, centre.position, shading);
    centre.distance = -centre.position.z;
    return centre;
}

// How alike the surface of the frame's pixel `other` is to `centre`'s: its distance from the centre's plane, and the angle between the
// triangles' normals.
float upsample_weight(UpsampleCentre centre, float4x4 inverse_projection, float2 texel, int2 other) {
    float3 position = view_position(inverse_projection, (float2(other) + 0.5) * texel, depth_at(other));
    float off_plane = abs(dot(position - centre.position, centre.flat_normal));
    float3 other_flat = resolved_normal(inverse_projection, texel, other, position, view_normal_at(other));
    float plane = exp(-off_plane / (UPSAMPLE_PLANE_SHARE * centre.distance + UPSAMPLE_PLANE_METRES));
    return plane * pow(max(dot(centre.flat_normal, other_flat), 0.0), UPSAMPLE_NORMAL_POWER);
}

#endif
