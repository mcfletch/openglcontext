// The lights that shade each 2 x 2 pixels of a view (passes/device/lightselection.py), chosen once for the block from its lights in the
// tile lists, after the prepass: the block's record in a storage buffer holds
//
//  - the SELECT_TOP strongest lights that have no ray of their own, the SELECT_PICKS lights chosen among the rest by their strength and
//    the share of the rest each stands for (_light_select.slang), for the lit surface to shade;
//  - the irradiance of the rest, which the lit surface gives its diffuse colour, and the part of it that comes from sampled lights
//    (Light.spot.z), whose shadow the filtered sampled shadows take away;
//  - what the sampled shadow pass traces: its two strongest sampled lights, one chosen among the others, and the sums that scale them
//    (rt_shadow_sampled.slang).
//
// A block's strengths are those of its corner pixel with the triangle's normal, from the depth about it, and no material: a light's
// strength is the brightness it gives a rough surface of any colour.  The lit surface shades each of the lights it is given with its
// own normal and material.  A work group of 8 x 8 blocks lies inside one tile of the tile lists, so the group reads one list.
//
// The record's words are RECORD_WORDS of them: see the offsets below, which passes/device/lightselection.py names too.
//
// Blocks are counted from the top as the target's rows are, as the pass that fills the sampled shadows counts them.
//
// spirv only

#define OGLC_NO_G_NORMAL
#include "_gbuffer_view.slang"
#include "_geometric_normal.slang"
#include "_frame.slang"

static const float PI = 3.14159265358979;
#include "_brdf_terms.slang"

[[vk::binding(0, 2)]] DepthTexture2D scene_depth;

struct SelectView {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame is drawn with
    float4 sizes;                  // xy: one texel of the scene, zw: the blocks across and down
};

struct SelectBlock {
    // x: the lights that have a ray of their own, a bit each of the first 32, y: the frame's number
    uint4 casting;
};

[[vk::binding(0, 0)]] ConstantBuffer<SelectView> select_view;
[[vk::binding(1, 0)]] RWStructuredBuffer<uint> records;
[[vk::binding(0, 1)]] ConstantBuffer<SelectBlock> select_block;
[[vk::binding(1, 1)]] ConstantBuffer<Frame> frame;
[[vk::binding(2, 1)]] StructuredBuffer<Light> light_list;
[[vk::binding(3, 1)]] StructuredBuffer<uint> tile_lists;

#include "_light_walk.slang"
#include "_light_select.slang"

#include "_select_records.slang"

// Which blocks the pass chooses for (``lights.sampleShare`` 2): 0 every block, 1 or 2 one half of a checkerboard, whose dispatch is half
// as wide.  A block passed over keeps the record the frame before made.
[[vk::constant_id(10)]] const uint HALF = 0u;

static const uint SAMPLED_TOP = 2u;

float weight_of(float3 irradiance) {
    return dot(irradiance, float3(0.3, 0.59, 0.11));
}

// Two lights that are traced and one that stands for the others of the sampled lights.
struct SampledChoice {
    float total;
    float rest;
    float top_weight[SAMPLED_TOP];
    uint top_index[SAMPLED_TOP];
    float pick_weight;
    uint pick_index;
    float3 irradiance;
};

void offer_sampled(inout SampledChoice s, uint index, float weight, uint seed) {
    s.total += weight;
    uint weakest = 0u;
    if (s.top_weight[1] < s.top_weight[0]) weakest = 1u;
    float least = weakest == 0u ? s.top_weight[0] : s.top_weight[1];
    if (weight > least) {
        uint displaced = weakest == 0u ? s.top_index[0] : s.top_index[1];
        if (weakest == 0u) {
            s.top_weight[0] = weight;
            s.top_index[0] = index;
        } else {
            s.top_weight[1] = weight;
            s.top_index[1] = index;
        }
        if (least <= 0.0) return;
        weight = least;
        index = displaced;
    }
    s.rest += weight;
    if (pick_noise(seed, index, 7u) * s.rest < weight) {
        s.pick_weight = weight;
        s.pick_index = index;
    }
}

// The light's strength for a surface with the triangle's normal: its irradiance and the lobe of a rough surface toward the eye.
float strength(float3 irradiance, float3 toward, float3 n, float3 v, float n_dot_v) {
    float cosine = max(dot(n, toward), 1e-4);
    float3 half_way = normalize(toward + v);
    float lobe = d_ggx(max(dot(n, half_way), 0.0), 0.16) * v_smith_ggx_correlated(n_dot_v, cosine, 0.16) * 0.04;
    return weight_of(irradiance) * (0.1 + lobe);
}

// The weights of the lights of `walk` at the surface point `p` of normal `n`, offered to the sampled lights' choice and, where `selecting`, to the lit surface's.
void scan_lights(LightWalk walk, float3 p, float3 n, float3 view, float n_dot_v, bool selecting, inout LightSelection selection,
                 inout SampledChoice sampled, inout float3 rest, inout float3 rest_sampled, inout float3 rest_back, inout float3 rest_back_sampled) {
    for (uint k = 0u; k < walk.count; k++) {
        uint i = walk_index(walk, k);
        Light light = view_light(i);
        if (int(light.kind.x + 0.5) == 0) continue;
        float3 toward;
        float attenuation = light_attenuation(light, p, toward);
        float across = dot(n, toward);
        float cosine = max(across, 0.0);
        float behind = max(-across, 0.0);
        if (attenuation <= 0.0 || (cosine <= 0.0 && behind <= 0.0)) continue;
        float3 given = light.color.rgb * (light.kind.y * attenuation);
        float3 irradiance = given * cosine;
        float weight = weight_of(irradiance);
        bool is_sampled = light.spot.z > 0.5;
        if (weight > 0.0 && is_sampled) {
            sampled.irradiance += irradiance;
            offer_sampled(sampled, i, weight, selection.seed);
        }
        bool own = i < 32u && (select_block.casting.x & (1u << i)) != 0u;
        if (selecting && !own) {
            // Light that reaches the far side of the surface counts a quarter as much as light that reaches the near side, for the
            // surfaces that let it through.
            float3 transmitted = given * behind;
            rest += irradiance;
            rest_back += transmitted;
            if (is_sampled) {
                rest_sampled += irradiance;
                rest_back_sampled += transmitted;
            }
            float strong = strength(irradiance, toward, n, view, n_dot_v) + 0.25 * weight_of(transmitted);
            if (strong > 0.0) offer_to_selection(selection, i, strong);
        }
    }
}

[shader("compute")]
[numthreads(8, 8, 1)]
void select_lights(uint3 thread : SV_DispatchThreadID) {
    uint2 counts = uint2(select_view.sizes.zw);
    uint2 block = thread.xy;
    if (HALF != 0u) block.x = thread.x * 2u + ((thread.y + HALF) & 1u);
    if (block.x >= counts.x || block.y >= counts.y) return;
    uint at = (block.y * counts.x + block.x) * RECORD_WORDS;
    // The block stands for the corner of its 2 x 2 pixels, and is counted from the top as the sampled shadows are.
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(block.x), half_height - 1 - int(block.y)) * 2;
    float depth = depth_at(pixel);
    if (depth >= 1.0) {
        // A block with no surface has no eye distance, which the lit surface takes for a record to leave out, and no sampled light.
        records[at + AT_REST + 3u] = 0u;
        records[at + AT_SAMPLED + 6u] = 0u;
        return;
    }
    float3 p = view_position(select_view.inverse_projection, (float2(pixel) + 0.5) * select_view.sizes.xy, depth);
    float3 view = -normalize(p);
    float3 n = geometric_normal(select_view.inverse_projection, select_view.sizes.xy, pixel, p, view);
    float n_dot_v = max(dot(n, view), 1e-4);
    LightWalk walk = walk_lights(float2(pixel.x, depth_size().y - 1 - pixel.y));
    bool selecting = selects_from(frame.light_info.w, walk.listed);
    LightSelection selection = begin_selection(block.xy, frame.light_info.w);
    SampledChoice sampled = {};
    float3 rest = float3(0.0);
    float3 rest_sampled = float3(0.0);
    float3 rest_back = float3(0.0);
    float3 rest_back_sampled = float3(0.0);
    // A group of blocks that lies in one tile reads the tile's list through addresses all its threads share, which are read once for all of them.
    uint first = WaveReadLaneFirst(walk.list);
    if (WaveActiveAllTrue(walk.list == first && walk.count == WaveReadLaneFirst(walk.count))) {
        LightWalk shared_walk;
        shared_walk.list = first;
        shared_walk.count = WaveReadLaneFirst(walk.count);
        shared_walk.listed = WaveReadLaneFirst(walk.listed);
        scan_lights(shared_walk, p, n, view, n_dot_v, selecting, selection, sampled, rest, rest_sampled, rest_back, rest_back_sampled);
    } else {
        scan_lights(walk, p, n, view, n_dot_v, selecting, selection, sampled, rest, rest_sampled, rest_back, rest_back_sampled);
    }
    if (selecting) {
        // The top lights leave the rest's irradiance, which is what the lit surface adds as diffuse light without shading each.
        for (uint t = 0u; t < SELECT_TOP; t++) {
            uint i = selection.top_index[t];
            if (selection.top_weight[t] <= 0.0) {
                records[at + AT_TOP + t] = NONE;
                continue;
            }
            Light light = view_light(i);
            float3 toward;
            float attenuation = light_attenuation(light, p, toward);
            float3 given = light.color.rgb * (light.kind.y * attenuation);
            float across = dot(n, toward);
            rest -= given * max(across, 0.0);
            rest_back -= given * max(-across, 0.0);
            if (light.spot.z > 0.5) {
                rest_sampled -= given * max(across, 0.0);
                rest_back_sampled -= given * max(-across, 0.0);
            }
            records[at + AT_TOP + t] = i;
        }
        for (uint q = 0u; q < SELECT_PICKS; q++) {
            bool held = selection.pick_weight[q] > 0.0;
            records[at + AT_PICKS + q] = held ? selection.pick_index[q] : NONE;
            records[at + AT_PICKS + SELECT_PICKS + q] = held ? asuint(selection.rest / (float(SELECT_PICKS) * selection.pick_weight[q])) : 0u;
        }
        rest = max(rest, float3(0.0));
        rest_sampled = max(rest_sampled, float3(0.0));
        rest_back = max(rest_back, float3(0.0));
        rest_back_sampled = max(rest_back_sampled, float3(0.0));
    }
    if (selecting) {
        records[at + AT_REST] = asuint(rest.x);
        records[at + AT_REST + 1u] = asuint(rest.y);
        records[at + AT_REST + 2u] = asuint(rest.z);
        records[at + AT_REST + 3u] = asuint(-p.z);
        records[at + AT_REST_SAMPLED] = asuint(rest_sampled.x);
        records[at + AT_REST_SAMPLED + 1u] = asuint(rest_sampled.y);
        records[at + AT_REST_SAMPLED + 2u] = asuint(rest_sampled.z);
        records[at + AT_REST_BACK] = asuint(rest_back.x);
        records[at + AT_REST_BACK + 1u] = asuint(rest_back.y);
        records[at + AT_REST_BACK + 2u] = asuint(rest_back.z);
        records[at + AT_REST_BACK_SAMPLED] = asuint(rest_back_sampled.x);
        records[at + AT_REST_BACK_SAMPLED + 1u] = asuint(rest_back_sampled.y);
        records[at + AT_REST_BACK_SAMPLED + 2u] = asuint(rest_back_sampled.z);
    } else {
        // A block of a tile that is not selected from is left out of the lit surface's average of the blocks about it.
        records[at + AT_REST + 3u] = 0u;
    }
    uint s = at + AT_SAMPLED;
    if (sampled.total <= 0.0) {
        records[s + 6u] = 0u;
    } else {
        records[s] = sampled.top_weight[0] > 0.0 ? sampled.top_index[0] : NONE;
        records[s + 1u] = sampled.top_weight[1] > 0.0 ? sampled.top_index[1] : NONE;
        records[s + 2u] = asuint(sampled.top_weight[0]);
        records[s + 3u] = asuint(sampled.top_weight[1]);
        records[s + 4u] = sampled.pick_weight > 0.0 ? sampled.pick_index : NONE;
        records[s + 5u] = asuint(sampled.pick_weight);
        records[s + 6u] = asuint(sampled.total);
        records[s + 7u] = asuint(sampled.rest);
        records[s + 8u] = asuint(sampled.irradiance.x);
        records[s + 9u] = asuint(sampled.irradiance.y);
        records[s + 10u] = asuint(sampled.irradiance.z);
    }
}
