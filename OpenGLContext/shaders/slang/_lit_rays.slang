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

// How much of light `index` reaches the surface at `eye` (eye space): 0 where something is between them.
float traced_shadow(uint index, float3 eye, float3 normal) {
    if ((ray_shadows.casting.x & (1u << index)) == 0u) return 1.0;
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
    return ray_to_light(frame.lights[index], frame.eye_to_world, eye, normal, ray_shadows.reach.x, ray_shadows.reach.y);
}

#endif
