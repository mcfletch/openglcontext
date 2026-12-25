// Bounce light applied to a lit frame: ssgi_apply.frag in Slang (passes/webgpugi.py). Where the filtered estimates cover a pixel, the part of
// its image-based diffuse light they cover is replaced by the colour of what it sees in front of it, which the surface's diffuse colour and
// the share of its diffuse light that comes from in front (the G-buffer's diffuse light's alpha, over 1 where a translucent surface takes light
// from behind) multiply. What the environment still supplies is written for ambient occlusion to scale.
//
// Where the estimates are traced (the block's projection.z), they also say how much light reaches the surface, which the environment's
// specular light does not: a room whose walls hide the sky reflects less of it.  The image-based specular light left by the reflections
// is scaled by the traced light over the environment's irradiance on the surface (the alpha of the specular light, which the lit pass
// writes), by luminance, held to 0 to 1 and eased in by the coverage, and is written for ambient occlusion to scale with the rest.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;
[[vk::binding(2, 1)]] Texture2D<float4> g_normal;
[[vk::binding(3, 1)]] Texture2D<float4> g_surface;
[[vk::binding(4, 1)]] Texture2D<float4> g_diffuse;
[[vk::binding(5, 1)]] Texture2D<float4> g_colour;
[[vk::binding(6, 1)]] Texture2D<float4> bounce;
[[vk::binding(7, 1)]] Texture2D<float4> ambient_specular;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ssgi.slang"
#include "_bounce_terms.slang"

struct Applied {
    float4 colour : SV_Target0;
    float4 diffuse : SV_Target1;
    float4 specular : SV_Target2;
};

[shader("fragment")]
Applied apply_fragment(Screen input) {
    int2 texel = int2(input.clip.xy);
    int2 pixel = flip_row(texel);
    float4 colour = scene.Load(int3(texel, 0));
    float4 diffuse_light = g_diffuse.Load(int3(texel, 0));
    float3 ambient = diffuse_light.rgb;
    float4 environment = ambient_specular.Load(int3(texel, 0));
    float3 left = environment.rgb;
    float kind = g_surface.Load(int3(texel, 0)).b * 255.0;
    Applied applied;
    if (kind < 0.5) {
        applied.colour = colour;
        applied.diffuse = float4(ambient, 1.0);
        applied.specular = environment;
        return applied;
    }
    float depth = depth_at(pixel);
    float3 n = view_normal_at(pixel);
    float z = eye_distance(depth);
    uint width, height;
    bounce.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float2 half_position = float2(pixel) * 0.5;
    int2 base = int2(floor(half_position));
    float2 f = half_position - float2(base);
    float4 found = float4(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            int2 at = clamp(base + int2(dx, dy), int2(0), limit);
            int2 other = at * 2;
            float bilinear = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            float w = bilinear * bounce_weight(z, eye_distance(depth_at(other)), n, view_normal_at(other)) + 1e-5;
            found = found + w * bounce_estimate(bounce.Load(int3(at.x, limit.y - at.y, 0)));
            total = total + w;
        }
    }
    found = found / total;
    float3 diffuse_colour = g_colour.Load(int3(texel, 0)).rgb;
    float keep = bounce_keep(found, environment.a, ssgi.projection.z > 0.5);
    applied.colour = float4(bounce_lit(colour.rgb, found, diffuse_light, diffuse_colour, left, keep), colour.a);
    applied.diffuse = float4((1.0 - bounce_coverage(found)) * ambient, 1.0);
    applied.specular = float4(keep * left, environment.a);
    return applied;
}
