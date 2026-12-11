// The shadows of a view traced after its prepass and ahead of its colour passes (passes/webgpurayshadows.py): a ray from
// each surface the prepass drew to each light that has a ray of its own and reaches it, a channel a light in the order of their bits, the
// first four in the first target and the next four in the second.
// The first lights (RayShadows.reach.z of them) are traced from the depth alone: a surface's normal is its triangle's, from the depth about
// it, turned toward the eye.  The lights after them are traced as the lit surface would trace them, off its vertex normal on the side it is
// seen from, which the prepass writes for a frame that has such lights (pbr_lit.slang, fragment_depth_normal).
// The lit surface reads the mask where it would trace (_lit_rays.slang), so a surface traces once however often its
// pixel is drawn over.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
// The vertex normal of the surface of each pixel, octahedral; read for a frame with lights past those traced from the depth.
[[vk::binding(1, 1)]] Texture2D<float2> surface_normals;

#define OGLC_NO_G_NORMAL
#include "_screen_compute.slang"
#include "_gbuffer_view.slang"
#include "_geometric_normal.slang"
#include "_frame.slang"
#include "_octahedral.slang"

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
// The hit records, vertices, indices and textures and the sampler that reads them, bindings 4 to 8 (_ray_alpha.slang).
#define RAY_ALPHA_GROUP 2
#define RAY_ALPHA_BASE 4
#include "_ray_shadow.slang"

struct MaskView {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame is drawn with
    float4 sizes;                  // xy: one texel of the scene
};

[[vk::binding(0, 0)]] ConstantBuffer<MaskView> mask_view;
[[vk::binding(1, 2)]] ConstantBuffer<RayShadows> ray_shadows;
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;
[[vk::binding(3, 2)]] StructuredBuffer<Light> light_list;

[[vk::binding(1, 0)]] [[vk::image_format("rgba8")]] RWTexture2D<float4> first_mask;
[[vk::binding(2, 0)]] [[vk::image_format("rgba8")]] RWTexture2D<float4> second_mask;

struct Masks {
    float4 first;
    float4 second;
};

// The spacing of the depth buffer's 32-bit values at its far end, which bounds the error of a position found from them.
static const float DEPTH_STEP = 5.9604645e-8;

Masks mask_at(float2 clip) {
    int2 pixel = int2(int(clip.x), depth_size().y - 1 - int(clip.y));
    float depth = depth_at(pixel);
    Masks masks;
    masks.first = float4(1.0);
    masks.second = float4(1.0);
    if (depth >= 1.0) return masks;
    float2 uv = (float2(pixel) + 0.5) * mask_view.sizes.xy;
    float3 p = view_position(mask_view.inverse_projection, uv, depth);
    uint casting = ray_shadows.casting.x;
    uint from_depth = depth_lights(ray_shadows);
    float3 n = float3(0.0);
    float lift = 0.0;
    if (from_depth > 0u && casting != 0u) {
        n = geometric_normal(mask_view.inverse_projection, mask_view.sizes.xy, pixel, p, -normalize(p));
        // The surface is found from the depth buffer, whose precision falls with distance, so the rays start further off it there.
        lift = max(ray_shadows.reach.x, 0.001 * -p.z);
    }
    // The lights past those start where the lit surface's own rays would, further off it only where the depth cannot place it that closely.
    float3 vertex_normal = float3(0.0);
    float surface_lift = 0.0;
    if (countbits(casting) > from_depth) {
        vertex_normal = decode_normal_octahedral(surface_normals.Load(int3(int2(clip), 0)));
        float error = abs(view_position(mask_view.inverse_projection, uv, depth - DEPTH_STEP).z - p.z);
        surface_lift = max(ray_shadows.reach.x, 4.0 * error);
    }
    uint channel = 0u;
    for (uint index = 0u; index < 32u && channel < MASKED_LIGHTS; index++) {
        if ((casting & (1u << index)) == 0u) continue;
        bool shallow = channel < from_depth;
        Light light = light_list[frame.light_info.x + index];
        // A light whose attenuation at the surface is zero is not traced, since the lit surface weighs its shadow by that attenuation.  The
        // attenuation is taken at a point part of the way to the light, because the position found from the depth differs from the
        // surface's own, so that a surface just outside the light's reach keeps its ray.
        float3 toward;
        float3 nearer = light.position.xyz + (p - light.position.xyz) * (shallow ? 0.9 : 0.99);
        if (int(light.kind.x + 0.5) == 1 || light_attenuation(light, nearer, toward) > 0.0) {
            float reaches = ray_to_light(light, frame.eye_to_world, p, shallow ? n : vertex_normal, shallow ? lift : surface_lift,
                                         ray_shadows.reach.y, ray_shadows.casting.z != 0u, shadow_casts(ray_shadows.casting));
            if (channel < MASK_CHANNELS) masks.first[channel] = reaches;
            else masks.second[channel - MASK_CHANNELS] = reaches;
        }
        channel += 1u;
    }
    return masks;
}

[shader("compute")]
[numthreads(8, 8, 1)]
void mask_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(first_mask, id.xy)) return;
    Masks masks = mask_at(texel_centre(id.xy));
    first_mask[id.xy] = masks.first;
    second_mask[id.xy] = masks.second;
}
