// Shadows traced by ray query (passes/webgpurayshadows.py): a ray from the surface to each light that casts, against the
// frame's shadow casters, in the world.  The surfaces of a view's prepass read the mask the shadow pass traced ahead of
// them (rt_shadow_mask.slang) in place of tracing, and trace only the lights past those it holds (PAST_MASK).
#ifndef OGLC_LIT_RAYS
#define OGLC_LIT_RAYS
#include "_lit_frame.slang"

// 1 for the pipelines of the surfaces the shadow mask was traced for.
[[vk::constant_id(2)]] const uint SHADOW_MASK = 0u;

// 1 for the pipelines of a view whose pixels are shaded by a selection of the lights that reach them (light_select.slang, which sampleLightsFrom limits),
// 2 where a pixel that no block shows takes the nearest block's record (sampleLightsNearest).
[[vk::constant_id(5)]] const uint SELECTION = 0u;

// 1 for the pipelines of a frame with more lights of a ray of their own than its shadow mask holds (MASKED_LIGHTS), whose surfaces trace the
// rays of the others themselves; a pipeline without it holds no ray query.
[[vk::constant_id(6)]] const uint PAST_MASK = 0u;

[[vk::binding(0, 4)]] RaytracingAccelerationStructure ray_scene;
// The hit records, vertices, indices and textures and the sampler that reads them, bindings 6 to 10 (_ray_alpha.slang).
#define RAY_ALPHA_GROUP 4
#define RAY_ALPHA_BASE 6
#include "_ray_shadow.slang"
[[vk::binding(1, 4)]] ConstantBuffer<RayShadows> ray_shadows;
// The two textures of the shadow mask: the lights of its first MASK_CHANNELS channels, and the next.
[[vk::binding(2, 4)]] Texture2D<float4> shadow_mask;
[[vk::binding(5, 4)]] Texture2D<float4> shadow_mask_second;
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
    // A sliver narrower than a block can have no share among its four: the blocks around those four are asked too, so that it is
    // shadowed as what surrounds it is and not lit whole through what stands in front of the lights.
    if (total <= 0.0) {
        for (int dy = -1; dy < 3; dy++) {
            for (int dx = -1; dx < 3; dx++) {
                float4 found = sampled_shadow.Load(int3(clamp(base + int2(dx, dy), int2(0), limit), 0));
                if (found.a <= 0.0) continue;
                float w = exp(-abs(found.a - z) / (0.03 * z + 0.02)) + 1e-5;
                sum += w * found.rgb;
                total += w;
            }
        }
    }
    return total > 0.0 ? sum / total : float3(1.0);
}

// A bit for each light slot whose ray, which this surface traces, reaches it; clear for a light the ray meets something on the way to.  Set by
// `trace_own_rays` for the lights the shadow mask has no channel for.
static uint traced_bits = 0xFFFFFFFFu;

// Traces the rays of the lights that cast and have no channel of the shadow mask, from `eye` (eye space) with `normal` the vertex normal on the
// side the surface is seen from.  A surface that reads the mask calls this ahead of the arithmetic of its material, so that a ray query's
// registers are not held beside the material's.  A light that does not reach the surface is not traced, and its bit stays set: the lights'
// loop does not ask for its shadow.  Where the frame has translucent surfaces (RayShadows.casting.z) the ray of a surface a light reaches from the
// side the eye does not see starts on that side.
void trace_own_rays(float3 eye, float3 normal) {
    uint pending = ray_shadows.casting.x;
    for (uint channel = 0u; pending != 0u; channel++) {
        uint index = firstbitlow(pending);
        pending &= pending - 1u;
        if (channel < MASKED_LIGHTS) continue;
        Light light = view_light(index);
        float3 toward;
        if (light_attenuation(light, eye, toward) <= 0.0) continue;
        if (ray_to_light(light, frame.eye_to_world, eye, normal, ray_shadows.reach.x, ray_shadows.reach.y, ray_shadows.casting.z != 0u,
                         shadow_casts(ray_shadows.casting)) <= 0.0) traced_bits &= ~(1u << index);
    }
}

// How much of light `index` reaches the surface at `eye` (eye space): 0 where something is between them.  The shadow mask holds the side of the
// surface the light arrives from where the frame has translucent surfaces (RayShadows.casting.z), and `far_side` says a surface is lit from the side
// the eye does not see, which a frame with none has no use for.
float traced_shadow(uint index, float3 eye, float3 normal, bool far_side = false) {
    if (index >= 32u || (ray_shadows.casting.x & (1u << index)) == 0u) return 1.0;
    if (SHADOW_MASK != 0u) {
        // The mask's texel this surface covers, its rows from the top as the target's are, or the surface's own ray past the mask's lights.
        uint channel = mask_channel(ray_shadows.casting.x, index);
        if (channel >= MASKED_LIGHTS) return (traced_bits & (1u << index)) != 0u ? 1.0 : 0.0;
        float4 clip = mul(frame.projection, float4(eye, 1.0));
        uint width, height;
        shadow_mask.GetDimensions(width, height);
        int3 texel = int3(int2((clip.xy / clip.w * float2(0.5, -0.5) + 0.5) * float2(width, height)), 0);
        return channel < MASK_CHANNELS ? shadow_mask.Load(texel)[channel] : shadow_mask_second.Load(texel)[channel - MASK_CHANNELS];
    }
    return ray_to_light(view_light(index), frame.eye_to_world, eye, normal, ray_shadows.reach.x, ray_shadows.reach.y, false, shadow_casts(ray_shadows.casting));
}

#include "_sampled_choice.slang"
#include "_light_select.slang"
#include "_select_records.slang"

// The records light_select.slang made, a 2 x 2 block's for each pixel of the half-size grid the sampled shadows are on.
[[vk::binding(4, 4)]] StructuredBuffer<uint> selection;

// The record of the block a pixel is in, and the irradiance of the rest of the lights, taken from the four blocks nearest the pixel as
// the filtered sampled shadows are, weighted by how near they are and how near in distance from the eye.
struct BlockSelection {
    bool found;
    uint at;
    float3 rest;
    float3 rest_sampled;
    float3 rest_back;
    float3 rest_back_sampled;
};

BlockSelection block_selection(float2 pixel, float z) {
    BlockSelection result;
    result.found = false;
    result.at = 0u;
    result.rest = float3(0.0);
    result.rest_sampled = float3(0.0);
    result.rest_back = float3(0.0);
    result.rest_back_sampled = float3(0.0);
    int2 limit = int2((int(frame.area.z) + 1) / 2, (int(frame.area.w) + 1) / 2) - int2(1);
    float2 at = float2(floor(pixel.x) * 0.5, (floor(pixel.y) - 1.0) * 0.5);
    int2 base = int2(floor(at));
    float2 f = at - float2(base);
    float total = 0.0;
    float best = 0.0;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            int2 block = clamp(base + int2(dx, dy), int2(0), limit);
            uint record = (uint(block.y) * uint(limit.x + 1) + uint(block.x)) * RECORD_WORDS;
            float depth = asfloat(selection[record + AT_REST + 3u]);
            if (depth <= 0.0) continue;
            float near = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            // Where records are made for half the blocks a frame (ray_shadows.reach.w), the record of a pixel's nearest block may be a
            // frame old and of another surface, and half of those about it are this frame's.  Each of the four then weighs a little however
            // far it is, so that one at the pixel's distance is taken and the pixel does not walk every light of its tile.
            if (ray_shadows.reach.w > 0.5) near += 0.05;
            float w = near * exp(-abs(depth - z) / (0.03 * z + 0.02)) + 1e-5;
            result.rest += w * float3(asfloat(selection[record + AT_REST]), asfloat(selection[record + AT_REST + 1u]), asfloat(selection[record + AT_REST + 2u]));
            result.rest_sampled += w * float3(asfloat(selection[record + AT_REST_SAMPLED]), asfloat(selection[record + AT_REST_SAMPLED + 1u]),
                                              asfloat(selection[record + AT_REST_SAMPLED + 2u]));
            result.rest_back += w * float3(asfloat(selection[record + AT_REST_BACK]), asfloat(selection[record + AT_REST_BACK + 1u]),
                                           asfloat(selection[record + AT_REST_BACK + 2u]));
            result.rest_back_sampled += w * float3(asfloat(selection[record + AT_REST_BACK_SAMPLED]), asfloat(selection[record + AT_REST_BACK_SAMPLED + 1u]),
                                                   asfloat(selection[record + AT_REST_BACK_SAMPLED + 2u]));
            total += w;
            if (w > best) {
                best = w;
                result.at = record;
            }
        }
    }
    // A pixel whose four blocks all weigh next to nothing walks every light of its tile, unless the pipeline takes the nearest block.
    if (total <= (SELECTION == 2u ? 0.0 : 1e-4)) return result;
    result.rest /= total;
    result.rest_sampled /= total;
    result.rest_back /= total;
    result.rest_back_sampled /= total;
    result.found = true;
    return result;
}

// The `slot`th light of the block's record, the strongest and then the chosen: its index in the view's lights and the share of the rest
// it stands for; 0 where the slot holds none.
uint block_light(BlockSelection block, uint slot, out float share) {
    share = 0.0;
    if (slot < uint(SELECT_TOP)) {
        uint found = selection[block.at + AT_TOP + slot];
        if (found != NONE) share = 1.0;
        return found;
    }
    uint pick = slot - uint(SELECT_TOP);
    uint found = selection[block.at + AT_PICKS + pick];
    if (found != NONE) share = asfloat(selection[block.at + AT_PICKS + uint(SELECT_PICKS) + pick]);
    return found;
}

#endif
