// The shadow of the lights that have no ray of their own (passes/device/rayshadows.py), as the lit surface and the sampled shadow pass
// (rt_shadow_sampled.slang) trace it.  A module declares `ray_scene`, `ray_shadows` and `frame`, and includes _ray_shadow.slang and
// _light_walk.slang, and then includes this.
#ifndef OGLC_SAMPLED_CHOICE
#define OGLC_SAMPLED_CHOICE

// How far off the surface at `eye` a ray starts: the surface is found from the depth buffer, whose precision falls with distance, so the
// rays start further off it there (rt_shadow_mask.slang lifts the rays of the lights that have their own the same way).
float ray_lift(float3 eye) {
    return max(ray_shadows.reach.x, 0.001 * -eye.z);
}

// How much of a sampled light reaches the surface at `eye`: one ray toward a point of its source, placed by the pixel and the frame.
float sampled_visibility(Light light, float3 eye, float3 normal, float2 pixel, uint salt) {
    float2 noise = sample_noise(uint2(pixel), ray_shadows.casting.y, salt);
    return ray_to_source(light, frame.eye_to_world, eye, normal, ray_lift(eye), ray_shadows.reach.y, noise);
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
    if (independent_noise(uint2(pixel), ray_shadows.casting.y, index) * choice.total < weight) {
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
