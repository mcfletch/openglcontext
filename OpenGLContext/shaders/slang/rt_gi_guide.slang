// What the filters of the half-size passes weigh neighbours by (passes/device/rayfilter.py), read once for the target's size.
// `guide_fragment` writes, for each pixel of the half-size target, the shading normal in xyz and the distance in front of the eye in w, of the
// first pixel of its 2 x 2 block of the frame, w being 0 where that pixel is not a surface the rays are traced for: a filter reads one texel of
// this for each neighbour in place of the depth, the normal and the surface class of the G-buffer.  `guides_fragment` writes it and the surface
// guide beside it.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"

struct Resolve {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 eye_to_previous;      // not read
    float4 sizes;                  // xy: one texel of the scene
    float4 history;                // not read
};

[[vk::binding(0, 0)]] ConstantBuffer<Resolve> resolve;

[shader("fragment")]
float4 guide_fragment(Screen input) : SV_Target {
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float depth = depth_at(pixel);
    float kind = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    if (kind < 0.5 || depth >= 1.0) return float4(0.0);
    float3 n = view_normal_at(pixel);
    float distance = -view_position(resolve.inverse_projection, (float2(pixel) + 0.5) * resolve.sizes.xy, depth).z;
    return float4(n, max(distance, 1e-4));
}

// The guides of the passes that filter at the target's size, in two targets: the shading guide of `guide_fragment`, and the surface guide, the roughness in x
// and the surface class in y, which the reflections' filter weighs rays by.
struct Guides {
    float4 shading : SV_Target0;
    float4 surface_guide : SV_Target1;
};

[shader("fragment")]
Guides guides_fragment(Screen input) {
    Guides result;
    result.shading = float4(0.0);
    result.surface_guide = float4(0.0);
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float depth = depth_at(pixel);
    if (depth >= 1.0) return result;
    float4 surface = g_surface.Load(int3(flip_row(pixel), 0));
    float kind = surface.b * 255.0;
    if (kind < 0.5) return result;
    float3 n = view_normal_at(pixel);
    float distance = max(-view_position(resolve.inverse_projection, (float2(pixel) + 0.5) * resolve.sizes.xy, depth).z, 1e-4);
    result.shading = float4(n, distance);
    result.surface_guide = float4(surface.r, kind, 0.0, 0.0);
    return result;
}
