// The sampled shadows of a view filtered (passes/webgpurayshadows.py): one step of an a-trous filter over the shares of light that reach
// each pixel (rt_shadow_sampled.slang).  A pixel takes the 3 by 3 pixels that lie `step` pixels apart about it, weighted by the kernel
// 1 2 1, by how far each is from the pixel's plane, by how alike its normal is, and by how far its share is from the pixel's against how far the
// two can be by chance (the alpha of the normals, which the sampled pass writes), so that a shadow edge the rays found with no chance in it is kept;
// a pixel of another surface, and the sky, count for nothing.
// Four steps of 1, 2, 4 and 8 pixels reach 15 of them about a pixel, 30 of the frame's.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> visibility;
[[vk::binding(2, 1)]] Texture2D<float4> normals;

#define OGLC_NO_G_NORMAL
#include "_fullscreen.slang"
#include "_gbuffer_view.slang"

struct FilterView {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame is drawn with
    float4 sizes;                  // xy: one texel of the scene
    float4 params;                 // x: the pixels between the taps
};

[[vk::binding(0, 0)]] ConstantBuffer<FilterView> filter_block;

[shader("fragment")]
float4 filter_fragment(Screen input) : SV_Target {
    // Drawn at half the frame's size, counted from the bottom: a pixel stands for the corner of its 2 x 2 block of the frame.
    uint width, height;
    visibility.GetDimensions(width, height);
    int2 size = int2(int(width), int(height));
    int2 top = int2(input.clip.xy);
    float4 own = visibility.Load(int3(top, 0));
    if (own.a <= 0.0) return own;
    float4 own_normal = normals.Load(int3(top, 0));
    float3 n = own_normal.xyz;
    int2 own_pixel = int2(top.x, size.y - 1 - top.y) * 2;
    float3 p = view_position(filter_block.inverse_projection, (float2(own_pixel) + 0.5) * filter_block.sizes.xy, depth_at(own_pixel));
    int step = int(filter_block.params.x);
    float3 sum = float3(0.0);
    float total = 0.0;
    for (int dy = -1; dy <= 1; dy++) {
        for (int dx = -1; dx <= 1; dx++) {
            int2 at = clamp(top + int2(dx, dy) * step, int2(0), size - int2(1));
            float4 other = visibility.Load(int3(at, 0));
            if (other.a <= 0.0) continue;
            int2 other_pixel = int2(at.x, size.y - 1 - at.y) * 2;
            float3 there = view_position(filter_block.inverse_projection, (float2(other_pixel) + 0.5) * filter_block.sizes.xy, depth_at(other_pixel));
            float off_plane = abs(dot(there - p, n));
            float kernel = float((2 - abs(dx)) * (2 - abs(dy)));
            float4 other_normal = normals.Load(int3(at, 0));
            float differs = max(abs(other.r - own.r), max(abs(other.g - own.g), abs(other.b - own.b)));
            float chance = 3.0 * max(own_normal.a, other_normal.a) + 0.01;
            float weight = kernel * exp(-off_plane / (0.01 * -p.z + 0.01)) * pow(max(dot(n, other_normal.xyz), 0.0), 32.0) * exp(-differs / chance) + 1e-6;
            sum += weight * other.rgb;
            total += weight;
        }
    }
    return float4(sum / max(total, 1e-6), own.a);
}
