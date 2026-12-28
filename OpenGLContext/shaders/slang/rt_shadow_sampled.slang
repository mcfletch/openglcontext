// The shadows of the lights that have no ray of their own, traced once for each 2 x 2 pixels after the prepass (passes/device/rayshadows.py): for each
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
#include "_screen_compute.slang"
#include "_gbuffer_view.slang"
#include "_geometric_normal.slang"
#include "_frame.slang"

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
// The hit records, vertices, indices and textures and the sampler that reads them, bindings 6 to 10 (_ray_alpha.slang).
#define RAY_ALPHA_GROUP 2
#define RAY_ALPHA_BASE 6
#define THINNED_SHADOWS
#include "_ray_shadow.slang"

struct SampleView {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame is drawn with
    float4 sizes;                  // xy: one texel of the scene, zw: the blocks across and down
};

[[vk::binding(0, 0)]] ConstantBuffer<SampleView> sample_view;
[[vk::binding(1, 2)]] ConstantBuffer<RayShadows> ray_shadows;
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;
[[vk::binding(3, 2)]] StructuredBuffer<Light> light_list;
[[vk::binding(4, 2)]] StructuredBuffer<uint> tile_lists;
// The records light_select.slang made, a block's for each pixel of this half-size target.
[[vk::binding(5, 2)]] StructuredBuffer<uint> selection_records;
#include "_light_walk.slang"
#include "_sampled_choice.slang"
#include "_light_select.slang"
#include "_select_records.slang"

static const uint SAMPLED_TOP = 2u;

[[vk::binding(1, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> sampled_visible;
[[vk::binding(2, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> sampled_normal;

struct Sampled {
    float4 visibility;
    float4 normal;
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

Sampled sample_at(float2 clip) {
    Sampled result;
    result.visibility = float4(1.0, 1.0, 1.0, 0.0);
    result.normal = float4(0.0);
    // This is made at half the frame's size, counted from the bottom: the pixel stands for the corner of its 2 x 2 block of the frame.
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(clip.x), half_height - 1 - int(clip.y)) * 2;
    float depth = depth_at(pixel);
    if (depth >= 1.0) return result;
    float3 p = view_position(sample_view.inverse_projection, (float2(pixel) + 0.5) * sample_view.sizes.xy, depth);
    float3 n = geometric_normal(sample_view.inverse_projection, sample_view.sizes.xy, pixel, p, -normalize(p));
    result.normal = float4(n, 0.0);
    result.visibility.a = -p.z;
    // The lights that are traced, from the block's record (light_select.slang): the two strongest and one chosen among the others.
    uint at = (uint(clip.y) * uint(sample_view.sizes.z) + uint(clip.x)) * RECORD_WORDS + AT_SAMPLED;
    float weights = asfloat(selection_records[at + 6u]);
    if (weights <= 0.0) {
        result.visibility.a = 0.0;
        return result;
    }
    float3 total = float3(asfloat(selection_records[at + 8u]), asfloat(selection_records[at + 9u]), asfloat(selection_records[at + 10u]));
    float rest = asfloat(selection_records[at + 7u]);
    float top_weight[SAMPLED_TOP] = { asfloat(selection_records[at + 2u]), asfloat(selection_records[at + 3u]) };
    uint top_index[SAMPLED_TOP] = { selection_records[at], selection_records[at + 1u] };

    float3 blocked = float3(0.0);
    float2 at_pixel = float2(clip);
    for (uint t = 0u; t < SAMPLED_TOP; t++) {
        if (top_index[t] == NONE) continue;
        uint i = top_index[t];
        float shut = 1.0 - sampled_visibility(view_light(i), p, n, at_pixel, i);
        blocked += sampled_light(view_light(i), p, n) * shut;
    }
    uint pick = selection_records[at + 4u];
    float pick_weight = asfloat(selection_records[at + 5u]);
    if (pick != NONE && pick_weight > 0.0) {
        float shut = 1.0 - sampled_visibility(view_light(pick), p, n, at_pixel, pick);
        blocked += sampled_light(view_light(pick), p, n) * shut * (rest / pick_weight);
    }
    float amplitude = rest / weights;
    amplitude *= amplitude;
    for (uint t = 0u; t < SAMPLED_TOP; t++) {
        if (top_index[t] != NONE && view_light(top_index[t]).spot.w > 0.0) amplitude += (top_weight[t] / weights) * (top_weight[t] / weights);
    }
    result.normal.a = 0.5 * sqrt(amplitude);
    if (!any(total > float3(1e-6))) result.visibility.a = 0.0;
    result.visibility.rgb = select(total > float3(1e-6), clamp(float3(1.0) - blocked / max(total, float3(1e-6)), 0.0, 1.0), float3(1.0));
    return result;
}

[shader("compute")]
[numthreads(8, 8, 1)]
void sample_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(sampled_visible, id.xy)) return;
    Sampled result = sample_at(texel_centre(id.xy));
    sampled_visible[id.xy] = result.visibility;
    sampled_normal[id.xy] = result.normal;
}
