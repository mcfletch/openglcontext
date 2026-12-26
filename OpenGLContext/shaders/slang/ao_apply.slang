// Ambient occlusion applied to a lit frame, ao_apply.frag in Slang (passes/webgpuambientocclusion.py). The G-buffer pass kept the
// image-based diffuse and specular light each surface reflects before any occlusion; this takes the part of each the
// occlusion hides out of the colour. Diffuse is scaled by the visibility with Jimenez's multi-bounce approximation,
// specular by the overlap of the visibility cone around the bent normal and the cone of the specular lobe around the
// reflection (Oat and Sander, "Ambient Aperture Lighting", 2007).
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;
[[vk::binding(2, 1)]] Texture2D<float4> g_normal;
[[vk::binding(3, 1)]] Texture2D<float4> g_surface;
[[vk::binding(4, 1)]] Texture2D<float4> g_diffuse;
[[vk::binding(5, 1)]] Texture2D<float4> g_specular;
[[vk::binding(6, 1)]] Texture2D<float4> occlusion;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ao.slang"
#include "_geometric_normal.slang"
#include "_upsample.slang"
#include "_half_taps.slang"
#include "_ao_terms.slang"

[shader("fragment")]
float4 apply_fragment(Screen input) : SV_Target {
    int2 texel = int2(input.clip.xy);
    int2 pixel = flip_row(texel);
    float4 colour = scene.Load(int3(texel, 0));
    float4 surface = g_surface.Load(int3(texel, 0));
    float kind = surface.b * 255.0;
    float depth = scene_depth.Load(int3(texel, 0));
    if (kind < 0.5 || depth >= 1.0) return colour;
    float3 n = view_normal_at(pixel);
    UpsampleCentre here = upsample_centre(ao.inverse_projection, ao.sizes.xy, pixel, n);

    // The occlusion target is half the scene's size: its four nearest texels, weighted by how near they are
    // and how alike their surface is, so the occlusion does not bleed across a depth edge.
    HalfTaps taps = half_taps(occlusion, pixel);
    float visibility = 0.0;
    float3 bent = float3(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            HalfTap tap = half_tap(taps, dx, dy);
            float w = tap.bilinear * upsample_weight(here, ao.inverse_projection, ao.sizes.xy, tap.pixel) + 1e-5;
            float4 taken = occlusion.Load(tap.texel);
            visibility = visibility + w * taken.a;
            bent = bent + w * (taken.rgb * 2.0 - 1.0);
            total = total + w;
        }
    }
    visibility = pow(clamp(visibility / total, 0.0, 1.0), ao.params.w);
    float3 lost = occluded_light(visibility, bent, n, here.position, surface.r, surface.a, kind, g_diffuse.Load(int3(texel, 0)).rgb,
                                 g_specular.Load(int3(texel, 0)).rgb);
    return float4(max(colour.rgb - lost, float3(0.0)), colour.a);
}
