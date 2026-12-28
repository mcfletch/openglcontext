// The corrections of a lit frame applied in one draw: ssr_apply.slang and ao_apply.slang over the same pixels, and ssgi_apply.slang between
// them where OGLC_BOUNCED is defined (passes/device/screencorrections.py). They read the G-buffer and the depth about each pixel and weigh the
// four nearest texels of a half-size signal by how alike their surface is; here the surface is weighed once for the reflections and the
// occlusion. The colour one leaves and the image-based light it leaves uncovered pass to the next as values, not through textures.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] Texture2D<float4> g_surface;
[[vk::binding(2, 1)]] Texture2D<float4> g_specular;
[[vk::binding(3, 1)]] Texture2D<float4> g_weight;
[[vk::binding(4, 1)]] Texture2D<float4> reflection;
[[vk::binding(5, 1)]] DepthTexture2D scene_depth;
[[vk::binding(6, 1)]] Texture2D<float4> g_normal;
[[vk::binding(7, 1)]] Texture2D<float4> g_diffuse;
[[vk::binding(8, 1)]] Texture2D<float4> occlusion;
#ifdef OGLC_BOUNCED
[[vk::binding(9, 1)]] Texture2D<float4> bounce;
[[vk::binding(10, 1)]] Texture2D<float4> g_colour;
#endif

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_geometric_normal.slang"
#include "_upsample.slang"
#include "_half_taps.slang"
#include "_reflection_fade.slang"
#include "_ao_terms.slang"
#include "_bounce_terms.slang"

struct ScreenApply {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4 params;                 // x: roughness above which there is no reflection, y: 1 where the rays are traced by ray query, z: occlusion intensity,
                                   // w: 1 where the bounce light is traced and scales the specular light
    float4 sizes;                  // xy: one texel of the scene
};

[[vk::binding(0, 0)]] ConstantBuffer<ScreenApply> apply;

// The colour of the frame at a pixel with the corrections applied.
float4 screen_applied(Screen input) {
    int2 texel = int2(input.clip.xy);
    float4 colour = scene.Load(int3(texel, 0));
    float4 surface = g_surface.Load(int3(texel, 0));
    float kind = surface.b * 255.0;
    float depth = scene_depth.Load(int3(texel, 0));
    bool reflected = kind >= 0.5 && kind <= 4.5;
    bool occluded = kind >= 0.5 && depth < 1.0;
#ifdef OGLC_BOUNCED
    bool bounced = kind >= 0.5;
#else
    bool bounced = false;
#endif
    if (!reflected && !occluded && !bounced) return colour;

    int2 pixel = flip_row(texel);
    float3 n = view_normal_at(pixel);
    UpsampleCentre here = upsample_centre(apply.inverse_projection, apply.sizes.xy, pixel, n);

    // The signals are half the scene's size: their four nearest texels, weighted by how near they are and how alike their surface is.
    HalfTaps taps = half_taps(reflection, pixel);
    float4 found = float4(0.0);
    float found_total = 0.0;
    float visibility = 0.0;
    float3 bent = float3(0.0);
    float visible_total = 0.0;
#ifdef OGLC_BOUNCED
    float z = -here.position.z;
    float4 light = float4(0.0);
    float light_total = 0.0;
#endif
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            HalfTap tap = half_tap(taps, dx, dy);
            float alike = tap.bilinear * upsample_weight(here, apply.inverse_projection, apply.sizes.xy, tap.pixel);
            if (reflected) {
                // A rougher lobe's reflection does not borrow a sharper one's.
                float rough_weight = exp(-abs(g_surface.Load(int3(flip_row(tap.pixel), 0)).r - surface.r) * 8.0);
                float w = alike * rough_weight + 1e-5;
                found = found + w * reflection.Load(tap.texel);
                found_total = found_total + w;
            }
            if (occluded) {
                float w = alike + 1e-5;
                float4 taken = occlusion.Load(tap.texel);
                visibility = visibility + w * taken.a;
                bent = bent + w * (taken.rgb * 2.0 - 1.0);
                visible_total = visible_total + w;
            }
#ifdef OGLC_BOUNCED
            float other_z = -view_position(apply.inverse_projection, float2(0.5), depth_at(tap.pixel)).z;
            float w = tap.bilinear * bounce_weight(z, other_z, n, view_normal_at(tap.pixel)) + 1e-5;
            light = light + w * bounce_estimate(bounce.Load(tap.texel));
            light_total = light_total + w;
#endif
        }
    }

    float4 environment = g_specular.Load(int3(texel, 0));
    float3 specular = environment.rgb;
    float4 diffuse_light = g_diffuse.Load(int3(texel, 0));
    float3 diffuse = diffuse_light.rgb;
    float3 lit = colour.rgb;
    if (reflected) {
        found = found / found_total;
        float fade = reflection_fade(surface.r, apply.params.x, apply.params.y > 0.5);
        lit = reflected_light(lit, specular, found, fade, g_weight.Load(int3(texel, 0)).rgb);
        specular = unreflected(found, fade, apply.params.y > 0.5) * specular;
    }
#ifdef OGLC_BOUNCED
    light = light / light_total;
    float3 diffuse_colour = g_colour.Load(int3(texel, 0)).rgb;
    bool traced = apply.params.w > 0.5;
    float stored = stored_share(diffuse_light, traced);
    float replaced = replaced_share(diffuse_light, diffuse_colour, environment.a, stored);
    float keep = bounce_keep(light, environment.a, stored, traced);
    lit = bounce_lit(lit, light, diffuse_light, diffuse_colour, specular, keep, stored, replaced);
    diffuse = (1.0 - replaced * bounce_coverage(light)) * diffuse;
    specular = keep * specular;
#endif
    if (!occluded) return float4(lit, colour.a);

    visibility = pow(clamp(visibility / visible_total, 0.0, 1.0), apply.params.z);
    float3 lost = occluded_light(visibility, bent, n, here.position, surface.r, surface.a, kind, diffuse, specular);
    return float4(max(lit - lost, float3(0.0)), colour.a);
}
