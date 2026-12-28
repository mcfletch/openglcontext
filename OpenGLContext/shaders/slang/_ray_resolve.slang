// What the filters of the traced samples share (ao_resolve.slang, rt_gi_resolve.slang; passes/device/rayfilter.py): the textures they read, their block,
// where a pixel's surface is and how much a neighbour counts.
#ifndef OGLC_RAY_RESOLVE
#define OGLC_RAY_RESOLVE

[[vk::binding(0, 1)]] Texture2D<float4> guide;
[[vk::binding(1, 1)]] Texture2D<float4> traced;
[[vk::binding(2, 1)]] Texture2D<float4> previous;
// The guide of the frame before, which says whether the surface the frame before shows where a pixel was is the pixel's own.
[[vk::binding(3, 1)]] Texture2D<float4> previous_guide;
[[vk::binding(4, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_history_uv.slang"
#include "_half_rounding.slang"

struct Resolve {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 eye_to_previous;      // eye of this frame to the clip of the frame before
    float4 sizes;                  // xy: one texel of the scene, z: the frame's number, which the store's rounding is drawn from
    float4 history;                // x: 1 where there is a frame before, y: the weight of the new frame, z: the pixels between the
                                   // neighbours taken, w: 1 where the result is blended with the frame before
};

[[vk::binding(0, 0)]] ConstantBuffer<Resolve> resolve;

// The point of the eye space that is `distance` in front of the eye, in the direction of the target's pixel `pixel` (the first of its block of the frame).
float3 eye_point(int2 pixel, float distance) {
    float2 uv = (float2(pixel * 2) + 0.5) * resolve.sizes.xy;
    float4 near = mul(resolve.inverse_projection, float4(uv * 2.0 - 1.0, 0.0, 1.0));
    float3 on_ray = near.xyz / near.w;
    return on_ray * (distance / max(-on_ray.z, 1e-6));
}

// What the neighbour at `at`, `offset` taps away, counts toward the pixel whose surface is at `p`: `here` and `other` are their guides, a normal and a
// distance from the eye, and `spread` is twice the square of the taps' standard deviation.
float neighbour_weight(int2 at, float4 other, float3 p, float4 here, int2 offset, float spread) {
    // The distance of the other surface from this one's plane, so that a floor seen at a slant is one surface.
    float off_plane = abs(dot(eye_point(at, other.w) - p, here.xyz));
    return exp(-float(offset.x * offset.x + offset.y * offset.y) / spread) * exp(-off_plane / (0.01 * here.w + 0.01))
           * pow(max(dot(here.xyz, other.xyz), 0.0), 16.0) + 1e-6;
}

#endif
