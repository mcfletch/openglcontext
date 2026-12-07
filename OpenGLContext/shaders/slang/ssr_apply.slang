// Reflections applied to a lit frame: ssr_apply.frag in Slang (passes/webgpureflections.py). Where the filtered rays cover a pixel, the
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

struct Applied {
    float4 colour : SV_Target0;
    float4 specular : SV_Target1;
};

[shader("fragment")]
Applied apply_fragment(Screen input) {
    int2 texel = int2(input.clip.xy);
    float4 colour = scene.Load(int3(texel, 0));
    float4 surface = g_surface.Load(int3(texel, 0));
    float3 specular = g_specular.Load(int3(texel, 0)).rgb;
    float kind = surface.b * 255.0;
    Applied applied;
    if (kind < 0.5 || kind > 4.5) {
        applied.colour = colour;
        applied.specular = float4(specular, 1.0);
        return applied;
    }
    // Reflections fade out over the last fifth of the roughness they are asked for.
    float fade = 1.0 - smoothstep(0.8 * ssr.params.x, ssr.params.x, surface.r);
    // The reflections are half the scene's size: their four nearest texels, weighted by how near they are and how alike their surface is.
    int2 pixel = flip_row(texel);
    float depth = depth_at(pixel);
    float3 n = view_normal_at(pixel);
    float z = eye_distance(depth);
    float3 position = view_position(ssr.inverse_projection, (float2(pixel) + 0.5) * ssr.sizes.xy, depth);
    uint width, height;
    reflection.GetDimensions(width, height);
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
            // The other texel's distance from this pixel's plane, so that a floor seen at a slant is one surface, and how alike its
            // roughness is, which a rougher lobe's reflection does not borrow a sharper one's by.
            float3 there = view_position(ssr.inverse_projection, (float2(other) + 0.5) * ssr.sizes.xy, depth_at(other));
            float off_plane = abs(dot(there - position, n));
            float rough_weight = exp(-abs(g_surface.Load(int3(flip_row(other), 0)).r - surface.r) * 8.0);
            float w = bilinear * exp(-off_plane / (0.01 * z + 0.01)) * rough_weight * pow(max(dot(n, view_normal_at(other)), 0.0), 16.0) + 1e-5;
            found = found + w * reflection.Load(int3(at.x, limit.y - at.y, 0));
            total = total + w;
        }
    }
    found = found / total;
    float coverage = clamp(found.a, 0.0, 1.0) * fade;
    float3 weight = g_weight.Load(int3(texel, 0)).rgb;
    float3 result = colour.rgb - coverage * specular + found.rgb * fade * weight;
    applied.colour = float4(max(result, float3(0.0)), colour.a);
    // What ambient occlusion may still hide of the environment's light: what no ray found, and where the rays are traced,
    // only the share of a surface too rough for one, since a traced ray that found nothing saw the environment.
    float untraced = ssr.traced.x > 0.5 ? 1.0 - fade : 1.0 - coverage;
    applied.specular = float4(untraced * specular, 1.0);
    return applied;
}
