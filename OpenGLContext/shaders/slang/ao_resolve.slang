// The traced occlusion of a frame filtered and accumulated (passes/webgpurayocclusion.py), at the rays' size.  Each pixel
// takes its neighbours weighted by their distance, depth and normal, and the result is blended with the frame before,
// found where the surface was, within the range of the pixels around it.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;
[[vk::binding(3, 1)]] Texture2D<float4> traced;
[[vk::binding(4, 1)]] Texture2D<float4> previous;
[[vk::binding(5, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"

struct Resolve {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 eye_to_previous;      // eye of this frame to the clip of the frame before
    float4 sizes;                  // xy: one texel of the scene
    float4 history;                // x: 1 where there is a frame before, y: the weight of the new frame
};

[[vk::binding(0, 0)]] ConstantBuffer<Resolve> resolve;

static const int REACH = 3;
// How many standard deviations of its 3 x 3 neighbours the frame before may stray from their mean.
static const float HISTORY_SIGMAS = 1.5;

float eye_distance(float depth) {
    return -view_position(resolve.inverse_projection, float2(0.5), depth).z;
}

[shader("fragment")]
float4 resolve_fragment(Screen input) : SV_Target {
    uint width, height;
    traced.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    int2 pixel = int2(int(input.clip.x), limit.y - int(input.clip.y));
    int2 source = pixel * 2;
    float depth = depth_at(source);
    float4 own = traced.Load(int3(pixel.x, limit.y - pixel.y, 0));
    if (g_surface.Load(int3(flip_row(source), 0)).b < 0.002 || depth >= 1.0) return own;
    float3 n = view_normal_at(source);
    float z = eye_distance(depth);
    float3 p = view_position(resolve.inverse_projection, (float2(source) + 0.5) * resolve.sizes.xy, depth);

    float4 sum = float4(0.0);
    float total = 0.0;
    float4 mean = float4(0.0);
    float4 moment = float4(0.0);
    float near = 0.0;
    for (int dy = -REACH; dy <= REACH; dy++) {
        for (int dx = -REACH; dx <= REACH; dx++) {
            int2 at = clamp(pixel + int2(dx, dy), int2(0), limit);
            int2 other = at * 2;
            if (g_surface.Load(int3(flip_row(other), 0)).b < 0.002) continue;
            float other_depth = depth_at(other);
            // The distance of the other surface from this one's plane, so that a floor seen at a slant is one surface.
            float3 there = view_position(resolve.inverse_projection, (float2(other) + 0.5) * resolve.sizes.xy, other_depth);
            float off_plane = abs(dot(there - p, n));
            float weight = exp(-float(dx * dx + dy * dy) / 8.0) * exp(-off_plane / (0.01 * z + 0.01))
                           * pow(max(dot(n, view_normal_at(other)), 0.0), 16.0) + 1e-6;
            float4 found = traced.Load(int3(at.x, limit.y - at.y, 0));
            sum += weight * found;
            total += weight;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                mean += found;
                moment += found * found;
                near += 1.0;
            }
        }
    }
    float4 filtered = sum / max(total, 1e-6);
    mean = mean / max(near, 1.0);

    float4 before = mul(resolve.eye_to_previous, float4(p, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (resolve.history.x > 0.5 && before.w > 0.0 && all(previous_uv >= float2(0.0)) && all(previous_uv <= float2(1.0))) {
        float4 earlier = previous.SampleLevel(linear_sampler, float2(previous_uv.x, 1.0 - previous_uv.y), 0.0);
        // The frame before is held to the mean and spread of the 3 x 3 rays about the pixel: what the surface has changed to is what they say.
        float4 spread = HISTORY_SIGMAS * sqrt(max(moment / max(near, 1.0) - mean * mean, float4(0.0))) + 0.02;
        earlier = clamp(earlier, mean - spread, mean + spread);
        filtered = lerp(earlier, filtered, resolve.history.y);
    }
    return filtered;
}
