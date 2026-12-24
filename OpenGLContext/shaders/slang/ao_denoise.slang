// The filter of the half-size ambient occlusion, ao_denoise.frag in Slang (passes/webgpuambientocclusion.py). The search turns
// its two slices by a pattern that repeats every few texels, so one texel of it is a rough estimate; this averages the 4 x 4
// texels about each, weighting each by how alike its surface is to the texel's (_upsample.slang).
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> searched;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;
[[vk::binding(2, 1)]] Texture2D<float4> g_normal;
[[vk::binding(3, 1)]] Texture2D<float4> g_surface;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ao.slang"
#include "_geometric_normal.slang"
#include "_upsample.slang"

[shader("fragment")]
float4 denoise_fragment(Screen input) : SV_Target {
    uint width, height;
    searched.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    int2 texel = int2(int(input.clip.x), limit.y - int(input.clip.y));
    int2 pixel = texel * 2;
    float surface = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    if (surface < 0.5 || depth_at(pixel) >= 1.0) return searched.Load(int3(int2(input.clip.xy), 0));
    UpsampleCentre here = upsample_centre(ao.inverse_projection, ao.sizes.xy, pixel, view_normal_at(pixel));
    float4 sum = float4(0.0);
    float total = 0.0;
    for (int dy = -1; dy <= 2; dy++) {
        for (int dx = -1; dx <= 2; dx++) {
            int2 at = clamp(texel + int2(dx, dy), int2(0), limit);
            float w = upsample_weight(here, ao.inverse_projection, ao.sizes.xy, at * 2) + 1e-5;
            sum = sum + w * searched.Load(int3(at.x, limit.y - at.y, 0));
            total += w;
        }
    }
    return sum / total;
}
