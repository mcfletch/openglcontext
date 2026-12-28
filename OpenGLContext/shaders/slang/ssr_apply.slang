// Reflections applied to a lit frame: ssr_apply.frag in Slang (passes/device/screenreflections.py). Where the filtered rays cover a pixel, the
// part of its image-based specular light they cover is replaced by what they found, which the specular lobe weights as it weights the
// environment. What is left of the image-based specular light is written for ambient occlusion to scale: a reflection of the scene
// is not occluded.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] Texture2D<float4> g_surface;
[[vk::binding(2, 1)]] Texture2D<float4> g_specular;
[[vk::binding(3, 1)]] Texture2D<float4> g_weight;
[[vk::binding(4, 1)]] Texture2D<float4> reflection;
[[vk::binding(5, 1)]] DepthTexture2D scene_depth;
[[vk::binding(6, 1)]] Texture2D<float4> g_normal;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ssr.slang"
#include "_geometric_normal.slang"
#include "_upsample.slang"
#include "_half_taps.slang"
#include "_reflection_fade.slang"

struct Applied {
    float4 colour : SV_Target0;
    float4 specular : SV_Target1;
};

[shader("fragment")]
Applied apply_fragment(Screen input) {
    int2 texel = int2(input.clip.xy);
    float4 colour = scene.Load(int3(texel, 0));
    float4 surface = g_surface.Load(int3(texel, 0));
    float4 environment = g_specular.Load(int3(texel, 0));
    float3 specular = environment.rgb;
    float kind = surface.b * 255.0;
    Applied applied;
    if (kind < 0.5 || kind > 4.5) {
        applied.colour = colour;
        applied.specular = environment;
        return applied;
    }
    float fade = reflection_fade(surface.r, ssr.params.x, ssr.traced.x > 0.5);
    // The reflections are half the scene's size: their four nearest texels, weighted by how near they are and how alike their surface is.
    int2 pixel = flip_row(texel);
    float depth = depth_at(pixel);
    float3 n = view_normal_at(pixel);
    float z = eye_distance(depth);
    UpsampleCentre centre = upsample_centre(ssr.inverse_projection, ssr.sizes.xy, pixel, n);
    HalfTaps taps = half_taps(reflection, pixel);
    float4 found = float4(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            HalfTap tap = half_tap(taps, dx, dy);
            // How alike the texel's surface is (the plane and the triangle's normal), and its roughness, which a rougher lobe's
            // reflection does not borrow a sharper one's by.
            float rough_weight = exp(-abs(g_surface.Load(int3(flip_row(tap.pixel), 0)).r - surface.r) * SSR_ROUGHNESS_FALLOFF);
            float w = tap.bilinear * upsample_weight(centre, ssr.inverse_projection, ssr.sizes.xy, tap.pixel) * rough_weight + 1e-5;
            found = found + w * reflection.Load(tap.texel);
            total = total + w;
        }
    }
    found = found / total;
    applied.colour = float4(reflected_light(colour.rgb, specular, found, fade, g_weight.Load(int3(texel, 0)).rgb), colour.a);
    applied.specular = float4(unreflected(found, fade, ssr.traced.x > 0.5) * specular, environment.a);
    return applied;
}
