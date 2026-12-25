// The corrections of a lit frame applied in one draw: ssr_apply.slang and ao_apply.slang over the same pixels, and ssgi_apply.slang between
// them where OGLC_BOUNCED is defined (passes/webgpuscreenapply.py). They read the G-buffer and the depth about each pixel and weigh the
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
    uint width, height;
    reflection.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float2 half_position = float2(pixel) * 0.5;
    int2 base = int2(floor(half_position));
    float2 f = half_position - float2(base);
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
            int2 at = clamp(base + int2(dx, dy), int2(0), limit);
            int2 other = at * 2;
            float bilinear = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            float alike = bilinear * upsample_weight(here, apply.inverse_projection, apply.sizes.xy, other);
            int3 tap = int3(at.x, limit.y - at.y, 0);
            if (reflected) {
                // A rougher lobe's reflection does not borrow a sharper one's.
                float rough_weight = exp(-abs(g_surface.Load(int3(flip_row(other), 0)).r - surface.r) * 8.0);
                float w = alike * rough_weight + 1e-5;
                found = found + w * reflection.Load(tap);
                found_total = found_total + w;
            }
            if (occluded) {
                float w = alike + 1e-5;
                float4 taken = occlusion.Load(tap);
                visibility = visibility + w * taken.a;
                bent = bent + w * (taken.rgb * 2.0 - 1.0);
                visible_total = visible_total + w;
            }
#ifdef OGLC_BOUNCED
            float other_z = -view_position(apply.inverse_projection, float2(0.5), depth_at(other)).z;
            float w = bilinear * bounce_weight(z, other_z, n, view_normal_at(other)) + 1e-5;
            light = light + w * bounce_estimate(bounce.Load(tap));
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
        float coverage = clamp(found.a, 0.0, 1.0) * fade;
        float3 weight = g_weight.Load(int3(texel, 0)).rgb;
        lit = max(colour.rgb - coverage * specular + found.rgb * fade * weight, float3(0.0));
        // What ambient occlusion may still hide of the environment's light: what no ray found, and where the rays are traced,
        // only the share of a surface too rough for one, since a traced ray that found nothing saw the environment.
        float untraced = apply.params.y > 0.5 ? 1.0 - fade : 1.0 - coverage;
        specular = untraced * specular;
    }
#ifdef OGLC_BOUNCED
    light = light / light_total;
    float3 diffuse_colour = g_colour.Load(int3(texel, 0)).rgb;
    float keep = bounce_keep(light, environment.a, apply.params.w > 0.5);
    lit = bounce_lit(lit, light, diffuse_light, diffuse_colour, specular, keep);
    diffuse = (1.0 - bounce_coverage(light)) * diffuse;
    specular = keep * specular;
#endif
    if (!occluded) return float4(lit, colour.a);

    visibility = pow(clamp(visibility / visible_total, 0.0, 1.0), apply.params.z);
    if (dot(bent, bent) > 1e-8) bent = normalize(bent);
    else bent = n;
    // A surface seen edge on has too little of its area in a pixel for the search to read: its occlusion
    // fades out as the angle between its normal and the view closes to a right angle.
    float3 position = here.position;
    visibility = lerp(1.0, visibility, smoothstep(0.0, 0.12, dot(n, normalize(-position))));
    // Where nothing occludes, the bent normal is the normal; it leans only as far as the occlusion says.
    bent = normalize(lerp(n, bent, smoothstep(0.0, 0.3, 1.0 - visibility)));

    float diffuse_visible = multi_bounce(visibility, surface.a);
    float specular_visible = 1.0;
    if (kind < 4.5) {
        float3 r = reflect(normalize(position), n);
        float lobe = clamp(0.5 * AO_PI * surface.r, 0.05, 0.5 * AO_PI);
        float cone = asin(sqrt(clamp(visibility, 0.0, 1.0)));
        float delta = acos(clamp(dot(bent, r), -1.0, 1.0));
        // Against what the lobe overlaps of an open hemisphere: the part of a lobe that points below the
        // surface is not occlusion.
        float open_overlap = cap_overlap(0.5 * AO_PI, lobe, acos(clamp(dot(n, r), -1.0, 1.0)));
        specular_visible = clamp(cap_overlap(cone, lobe, delta) / max(open_overlap, 1e-3), 0.0, 1.0);
    }
    float3 result = lit - (1.0 - diffuse_visible) * diffuse - (1.0 - specular_visible) * specular;
    return float4(max(result, float3(0.0)), colour.a);
}
