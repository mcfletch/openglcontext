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

// How much of a sampled light reaches the surface at `eye`: one ray toward a point of its source, placed by the pixel and the frame.
float sampled_visibility(Light light, float3 eye, float3 normal, float2 pixel, uint salt) {
    float2 noise = sample_noise(uint2(pixel), ray_shadows.casting.y, salt);
    return ray_to_source(light, frame.eye_to_world, eye, normal, ray_shadows.reach.x, ray_shadows.reach.y, noise);
}

// The sampled lights that reach a pixel are shadowed as they are met.  The TOP_LIGHTS strongest each have a ray of their own, so that
// the lights that decide the pixel's colour are not noise; the rest are one choice, made as they are met (weighted reservoir
// sampling), whose ray stands for all of them.  A light is kept in the choice in place of the one held with the chance of its weight
// in the sum so far, and a light that a stronger one displaces from the strongest is offered to the choice then.  `diffuse` and
// `specular` are what a light gives the pixel before its shadow.
static const uint TOP_LIGHTS = 2u;

struct SampledChoice {
    float total;
    float weight;
    uint index;
    float3 diffuse;
    float3 specular;
    float top_weight[TOP_LIGHTS];
    uint top_index[TOP_LIGHTS];
    float3 top_diffuse[TOP_LIGHTS];
    float3 top_specular[TOP_LIGHTS];
};

SampledChoice no_choice() {
    SampledChoice none = {};
    return none;
}

void offer_to_choice(inout SampledChoice choice, uint index, float weight, float3 diffuse, float3 specular, float2 pixel) {
    choice.total += weight;
    if (sample_noise(uint2(pixel), ray_shadows.casting.y, index + 0x9e3779b9u).x * choice.total < weight) {
        choice.weight = weight;
        choice.index = index;
        choice.diffuse = diffuse;
        choice.specular = specular;
    }
}

void offer_light(inout SampledChoice choice, uint index, float weight, float3 diffuse, float3 specular, float2 pixel) {
    if (weight <= 0.0) return;
    uint weakest = 0u;
    for (uint t = 1u; t < TOP_LIGHTS; t++) {
        if (choice.top_weight[t] < choice.top_weight[weakest]) weakest = t;
    }
    if (weight > choice.top_weight[weakest]) {
        if (choice.top_weight[weakest] > 0.0) {
            offer_to_choice(choice, choice.top_index[weakest], choice.top_weight[weakest], choice.top_diffuse[weakest],
                            choice.top_specular[weakest], pixel);
        }
        choice.top_weight[weakest] = weight;
        choice.top_index[weakest] = index;
        choice.top_diffuse[weakest] = diffuse;
        choice.top_specular[weakest] = specular;
    } else {
        offer_to_choice(choice, index, weight, diffuse, specular, pixel);
    }
}

// What the shadows of the sampled lights take from the sums of the unshadowed lights: each of the strongest lights' share where its
// ray meets something, and the chosen light's share scaled up to stand for the rest where its does.
struct Blocked {
    float3 diffuse;
    float3 specular;
};

Blocked choice_blocked(SampledChoice choice, float3 eye, float3 normal, float2 pixel) {
    Blocked blocked = {};
    for (uint t = 0u; t < TOP_LIGHTS; t++) {
        if (choice.top_weight[t] <= 0.0) continue;
        float shut = 1.0 - sampled_visibility(view_light(choice.top_index[t]), eye, normal, pixel, choice.top_index[t]);
        blocked.diffuse += choice.top_diffuse[t] * shut;
        blocked.specular += choice.top_specular[t] * shut;
    }
    if (choice.total > 0.0) {
        float shut = (1.0 - sampled_visibility(view_light(choice.index), eye, normal, pixel, choice.index)) * choice.total / choice.weight;
        blocked.diffuse += choice.diffuse * shut;
        blocked.specular += choice.specular * shut;
    }
    return blocked;
}

#endif
