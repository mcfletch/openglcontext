// The bounce light of a frame filtered and accumulated: ssgi_resolve.frag in Slang (passes/device/screenbounce.py), at the rays' size. Each estimate takes
// the neighbouring ones weighted by their distance, depth and normal, radiance and coverage together so an estimate that saw nothing
// pulls the coverage down and not the colour of its neighbours. The result is blended with the frame before, reprojected, within the
// range of the rays around the pixel.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;
[[vk::binding(3, 1)]] Texture2D<float4> traced;
[[vk::binding(4, 1)]] Texture2D<float4> previous;
[[vk::binding(5, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ssgi.slang"

[shader("fragment")]
float4 resolve_fragment(Screen input) : SV_Target {
    // This is drawn at the rays' size, counted from the bottom: the pixel stands for the corner of its 2 x 2 block of the scene.
    uint width, height;
    traced.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    int2 pixel = int2(int(input.clip.x), limit.y - int(input.clip.y));
    int2 source = pixel * 2;
    float kind = g_surface.Load(int3(flip_row(source), 0)).b * 255.0;
    float depth = depth_at(source);
    if (kind < 0.5 || depth >= 1.0) return float4(0.0);
    float3 n = view_normal_at(source);
    float z = eye_distance(depth);
    const float sigma = 1.4;
    const int reach = 2;

    float4 sum = float4(0.0);
    float total = 0.0;
    float4 low = float4(1e9);
    float4 high = float4(-1e9);
    for (int dy = -reach; dy <= reach; dy++) {
        for (int dx = -reach; dx <= reach; dx++) {
            int2 at = clamp(pixel + int2(dx, dy), int2(0), limit);
            int2 other = at * 2;
            float4 other_surface = g_surface.Load(int3(flip_row(other), 0));
            if (other_surface.b < 0.002) continue;
            float spatial = exp(-float(dx * dx + dy * dy) / (2.0 * sigma * sigma));
            float dz = abs(eye_distance(depth_at(other)) - z);
            float depth_weight = exp(-dz / (0.03 * z + 0.02));
            float normal_weight = pow(max(dot(n, view_normal_at(other)), 0.0), 8.0);
            float w = spatial * depth_weight * normal_weight + 1e-6;
            float4 ray = traced.Load(int3(at.x, limit.y - at.y, 0));
            sum = sum + w * ray;
            total = total + w;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                low = min(low, ray);
                high = max(high, ray);
            }
        }
    }
    float4 filtered = float4(0.0);
    if (total > 1e-5) filtered = sum / total;

    // The frame before, found where this surface was.
    float3 p = view_position(ssgi.inverse_projection, (float2(source) + 0.5) * ssgi.sizes.xy, depth);
    float4 before = mul(ssgi.eye_to_previous, float4(p, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (ssgi.params.z > 0.5 && before.w > 0.0 && all(previous_uv >= float2(0.0)) && all(previous_uv <= float2(1.0))) {
        float4 earlier = previous.SampleLevel(linear_sampler, float2(previous_uv.x, 1.0 - previous_uv.y), 0.0);
        float4 slack = 0.5 * (high - low) + 0.02;
        earlier = clamp(earlier, low - slack, high + slack);
        filtered = lerp(earlier, filtered, ssgi.params.w);
    }
    return filtered;
}
