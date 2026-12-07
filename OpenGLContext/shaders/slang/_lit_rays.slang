// Shadows traced by ray query (passes/webgpurayshadows.py): a ray from the surface to each light that casts, against the
// frame's shadow casters, in the world.  The surfaces of a view's prepass read the mask the shadow pass traced ahead of
// them (rt_shadow_mask.slang) in place of tracing again.
#ifndef OGLC_LIT_RAYS
#define OGLC_LIT_RAYS
#include "_lit_frame.slang"

// 1 for the pipelines of the surfaces the shadow mask was traced for.
[[vk::constant_id(2)]] const uint SHADOW_MASK = 0u;

[[vk::binding(0, 4)]] RaytracingAccelerationStructure ray_scene;
#include "_ray_shadow.slang"
[[vk::binding(1, 4)]] ConstantBuffer<RayShadows> ray_shadows;
[[vk::binding(2, 4)]] Texture2D<float4> shadow_mask;
// The filtered shares of the light of the sampled lights that reach each pixel (rt_shadow_sampled.slang), where SHADOW_MASK is 1.
[[vk::binding(3, 4)]] Texture2D<float4> sampled_shadow;

// The share of the light of the sampled lights that reaches the pixel at `pixel` (target pixels, rows from the top) of eye distance `z`.  The
// shares are at half the size of the frame, each standing for the corner of a 2 x 2 block (the last row of it), so the pixel takes the four
// nearest, weighted by how near they are and how near in distance from the eye.
float3 filtered_sampled_shadow(float2 pixel, float z) {
    uint width, height;
    sampled_shadow.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float2 at = float2(floor(pixel.x) * 0.5, (floor(pixel.y) - 1.0) * 0.5);
    int2 base = int2(floor(at));
    float2 f = at - float2(base);
    float3 sum = float3(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            float4 found = sampled_shadow.Load(int3(clamp(base + int2(dx, dy), int2(0), limit), 0));
            if (found.a <= 0.0) continue;
            float w = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y) * exp(-abs(found.a - z) / (0.03 * z + 0.02)) + 1e-5;
            sum += w * found.rgb;
            total += w;
        }
    }
    return total > 1e-4 ? sum / total : float3(1.0);
}

// How much of light `index` reaches the surface at `eye` (eye space): 0 where something is between them.
float traced_shadow(uint index, float3 eye, float3 normal) {
    if (index >= 32u || (ray_shadows.casting.x & (1u << index)) == 0u) return 1.0;
    if (SHADOW_MASK != 0u) {
        uint channel = mask_channel(ray_shadows.casting.x, index);
        if (channel < MASKED_LIGHTS) {
            // The mask's texel this surface covers, its rows from the top as the target's are.
            float4 clip = mul(frame.projection, float4(eye, 1.0));
            uint width, height;
            shadow_mask.GetDimensions(width, height);
            float2 uv = clip.xy / clip.w * float2(0.5, -0.5) + 0.5;
            return shadow_mask.Load(int3(int2(uv * float2(width, height)), 0))[channel];
        }
    }
    return ray_to_light(view_light(index), frame.eye_to_world, eye, normal, ray_shadows.reach.x, ray_shadows.reach.y);
}

#include "_sampled_choice.slang"

#endif
