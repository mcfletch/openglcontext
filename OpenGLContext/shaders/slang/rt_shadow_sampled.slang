// The shadows of the lights that have no ray of their own, traced once for each 2 x 2 pixels after the prepass (passes/webgpurayshadows.py): for each
// the share of the light of the sampled lights (Light.spot.z) that reaches it, in each colour channel, and the pixel's normal.  The light a
// pixel's lights give it is weighed without the surface's material, from its normal (the triangle's, from the depth about it) alone.  The two
// brightest lights are traced; the others are one choice, made by the inverse of their summed weights at a number that is spread evenly among
// neighbouring pixels, and traced, its share scaled up to stand for them.  The shadow filter (rt_shadow_filter.slang) averages the result
// among pixels of one surface, and the lit surface applies it to the light its own sampled lights give.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;

#define OGLC_NO_G_NORMAL
#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_geometric_normal.slang"
#include "_frame.slang"

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
#include "_ray_shadow.slang"

struct SampleView {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame is drawn with
    float4 sizes;                  // xy: one texel of the scene
};

[[vk::binding(0, 0)]] ConstantBuffer<SampleView> sample_view;
[[vk::binding(1, 2)]] ConstantBuffer<RayShadows> ray_shadows;
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;
[[vk::binding(3, 2)]] StructuredBuffer<Light> light_list;
[[vk::binding(4, 2)]] StructuredBuffer<uint> tile_lists;
#include "_light_walk.slang"
#include "_sampled_choice.slang"

struct Sampled {
    float4 visibility : SV_Target0;
    float4 normal : SV_Target1;
};

// What a sampled light gives a surface at `p` with normal `n`, before its shadow; zero for a light that is not sampled.
float3 sampled_light(Light light, float3 p, float3 n) {
    if (light.spot.z < 0.5 || int(light.kind.x + 0.5) == 0) return float3(0.0);
    float3 l;
    float attenuation = light_attenuation(light, p, l);
    return light.color.rgb * light.kind.y * attenuation * max(dot(n, l), 0.0);
}

float weight_of(float3 light) {
    return dot(light, float3(0.3, 0.59, 0.11));
}

[shader("fragment")]
Sampled sample_fragment(Screen input) {
    Sampled result;
    result.visibility = float4(1.0, 1.0, 1.0, 0.0);
    result.normal = float4(0.0);
    // This is drawn at half the frame's size, counted from the bottom: the pixel stands for the corner of its 2 x 2 block of the frame.
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float depth = depth_at(pixel);
    if (depth >= 1.0) return result;
    float3 p = view_position(sample_view.inverse_projection, (float2(pixel) + 0.5) * sample_view.sizes.xy, depth);
    float3 n = geometric_normal(sample_view.inverse_projection, sample_view.sizes.xy, pixel, p, -normalize(p));
    result.normal = float4(n, 0.0);
    result.visibility.a = -p.z;
    LightWalk walk = walk_lights(float2(pixel.x, depth_size().y - 1 - pixel.y));
    float3 total = float3(0.0);
    float weights = 0.0;
    float top_weight[TOP_LIGHTS];
    uint top_index[TOP_LIGHTS];
    float3 top_light[TOP_LIGHTS];
    for (uint t = 0u; t < TOP_LIGHTS; t++) {
        top_weight[t] = 0.0;
        top_index[t] = 0u;
        top_light[t] = float3(0.0);
    }
    for (uint k = 0u; k < walk.count; k++) {
        uint i = walk_index(walk, k);
        float3 given = sampled_light(view_light(i), p, n);
        float weight = weight_of(given);
        if (weight <= 0.0) continue;
        total += given;
        weights += weight;
        uint weakest = 0u;
        for (uint t = 1u; t < TOP_LIGHTS; t++) {
            if (top_weight[t] < top_weight[weakest]) weakest = t;
        }
        if (weight > top_weight[weakest]) {
            top_weight[weakest] = weight;
            top_index[weakest] = i;
            top_light[weakest] = given;
        }
    }
    if (weights <= 0.0) return result;

    float3 blocked = float3(0.0);
    float rest = weights;
    float2 at = float2(input.clip.xy);
    for (uint t = 0u; t < TOP_LIGHTS; t++) {
        if (top_weight[t] <= 0.0) continue;
        rest -= top_weight[t];
        float shut = 1.0 - sampled_visibility(view_light(top_index[t]), p, n, at, top_index[t]);
        blocked += top_light[t] * shut;
    }
    if (rest > 1e-6 * weights) {
        // The inverse of the summed weights of the lights that are not among the brightest, at a number spread among the neighbouring pixels.
        float wanted = sample_noise(uint2(at), ray_shadows.casting.y, 0u).x * rest;
        float run = 0.0;
        for (uint k = 0u; k < walk.count; k++) {
            uint i = walk_index(walk, k);
            bool brightest = false;
            for (uint t = 0u; t < TOP_LIGHTS; t++) {
                if (top_weight[t] > 0.0 && top_index[t] == i) brightest = true;
            }
            if (brightest) continue;
            float3 given = sampled_light(view_light(i), p, n);
            float weight = weight_of(given);
            if (weight <= 0.0) continue;
            run += weight;
            if (run >= wanted) {
                float shut = 1.0 - sampled_visibility(view_light(i), p, n, at, i);
                blocked += given * shut * (rest / weight);
                break;
            }
        }
    }
    float amplitude = rest / weights;
    amplitude *= amplitude;
    for (uint t = 0u; t < TOP_LIGHTS; t++) {
        if (top_weight[t] > 0.0 && view_light(top_index[t]).spot.w > 0.0) amplitude += (top_weight[t] / weights) * (top_weight[t] / weights);
    }
    result.normal.a = 0.5 * sqrt(amplitude);
    result.visibility.rgb = select(total > float3(1e-6), clamp(float3(1.0) - blocked / max(total, float3(1e-6)), 0.0, 1.0), float3(1.0));
    return result;
}
