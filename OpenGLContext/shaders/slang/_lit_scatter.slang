// KHR_materials_volume_scatter (pbr.frag's subsurfaceLight): the light the scattering draws left in the scatter buffer,
// gathered around a fragment.
#ifndef OGLC_LIT_SCATTER
#define OGLC_LIT_SCATTER
#include "_lit_frame.slang"
#include "_lit_brdf.slang"

// The buffer the scattering draws were drawn into holds the light in rgb and the distance in front of the eye in a; its rows run
// down where `uv` has GL's, which run up.
float4 scatter_load(float2 uv) {
    uint width, height;
    scatter_buffer.GetDimensions(width, height);
    float2 at = frame.area.xy + float2(uv.x, 1.0 - uv.y) * frame.area.zw;
    return scatter_buffer.Load(int3(clamp(int2(floor(at)), int2(0), int2(int(width), int(height)) - int2(1)), 0));
}

// The eye-space point at buffer position `uv` and `in_front` of the eye, through the projection the buffer was drawn with.
float3 scatter_view_position(float2 uv, float in_front) {
    float2 ndc = uv * 2.0 - float2(1.0);
    float z = -in_front;
    float4x4 p = frame.projection;
    float w = p[3][2] * z + p[3][3];
    return float3((ndc.x * w - p[0][2] * z - p[0][3]) / p[0][0], (ndc.y * w - p[1][2] * z - p[1][3]) / p[1][1], z);
}

// The light scattered many times that reaches the fragment at `eye` from around it, tinted by `diffuse_color`: the buffer read at
// the offsets of `scatter_samples`, weighted by the Burley profile over the distance between the points.
float3 subsurface_light(float3 multiscatter, float3 diffuse_color, float3 eye, float distance_scale) {
    float3 scatter_distance = distance_scale * multiscatter;
    float max_color = max(max(scatter_distance.r, scatter_distance.g), scatter_distance.b);
    float4 clip = mul(frame.projection, float4(eye, 1.0));
    float2 uv = clip.xy / clip.w * 0.5 + float2(0.5);
    float2 texel = 1.0 / frame.area.zw;
    float4 center = scatter_load(uv);
    if (center.a <= 0.0) return float3(0.0);
    float3 here = scatter_view_position(uv, center.a);
    // The offset is a texel in clip space, half a texel in the buffer, as X_ITE measures it.
    float metres_per_pixel = distance(here, scatter_view_position(uv + float2(0.5 * texel.x, 0.0), center.a));
    float reach = max_color / max(metres_per_pixel, 1e-8);
    if (reach <= 1.0) return center.rgb * diffuse_color;
    float3 d = burley_setup(max(float3(scatter_samples.taps[55].x), scatter_distance / max_color) * max_color);
    float3 total_weight = float3(0.0);
    float3 total = float3(0.0);
    for (uint i = 0u; i < 55u; i++) {
        float4 tap = scatter_samples.taps[i];
        float2 at = uv + float2(cos(tap.x), sin(tap.x)) * (tap.y * reach * texel.x);
        float4 found = scatter_load(at);
        if (found.a <= 0.0) continue;
        float3 weight = burley_eval(d, distance(scatter_view_position(at, found.a), here)) * tap.z;
        total_weight = total_weight + weight;
        total = total + weight * found.rgb;
    }
    return total / max(total_weight, float3(1e-4)) * diffuse_color;
}

#endif
