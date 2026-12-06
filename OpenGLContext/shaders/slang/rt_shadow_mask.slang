// The shadows of a view traced after its prepass and ahead of its colour passes (passes/webgpurayshadows.py): a ray from
// each surface the prepass drew to each of the first four lights that cast, a channel a light in the order of their bits.
// The lit surface reads the mask where it would trace (_lit_rays.slang), so a surface traces once however often its
// pixel is drawn over.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_geometric_normal.slang"
#include "_frame.slang"

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
#include "_ray_shadow.slang"

struct MaskView {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame is drawn with
    float4 sizes;                  // xy: one texel of the scene
};

[[vk::binding(0, 0)]] ConstantBuffer<MaskView> mask_view;
[[vk::binding(1, 2)]] ConstantBuffer<RayShadows> ray_shadows;
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;

[shader("fragment")]
float4 mask_fragment(Screen input) : SV_Target {
    int2 pixel = int2(int(input.clip.x), depth_size().y - 1 - int(input.clip.y));
    float depth = depth_at(pixel);
    float4 lit = float4(1.0);
    if (g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0 < 0.5 || depth >= 1.0) return lit;
    float3 p = view_position(mask_view.inverse_projection, (float2(pixel) + 0.5) * mask_view.sizes.xy, depth);
    float3 n = geometric_normal(mask_view.inverse_projection, mask_view.sizes.xy, pixel, p, view_normal_at(pixel));
    // The surface is found from the depth buffer, whose precision falls with distance, so the rays start further off it there.
    float lift = max(ray_shadows.reach.x, 0.001 * -p.z);
    uint channel = 0u;
    for (uint index = 0u; index < 8u && channel < MASKED_LIGHTS; index++) {
        if ((ray_shadows.casting.x & (1u << index)) == 0u) continue;
        lit[channel] = ray_to_light(frame.lights[index], frame.eye_to_world, p, n, lift, ray_shadows.reach.y);
        channel += 1u;
    }
    return lit;
}
