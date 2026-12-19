// The traced occlusion of a frame filtered and accumulated (passes/webgpurayocclusion.py), at the rays' size.  Each pixel
// takes its neighbours weighted by their distance, depth and normal, which it reads from rt_gi_guide.slang's texture, and the
// result is blended with the frame before, found where the surface was.  A pixel the trace left out this frame (rtao.slang's
// checkerboard) holds three zeros, which no traced bent normal encodes to, and is filled from the others.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] Texture2D<float4> guide;
[[vk::binding(1, 1)]] Texture2D<float4> traced;
[[vk::binding(2, 1)]] Texture2D<float4> previous;
// The guide of the frame before, which says whether the surface the frame before shows where a pixel was is the pixel's own.
[[vk::binding(3, 1)]] Texture2D<float4> previous_guide;
[[vk::binding(4, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_half_rounding.slang"

struct Resolve {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 eye_to_previous;      // eye of this frame to the clip of the frame before
    float4 sizes;                  // xy: one texel of the scene, z: the frame's number, which the store's rounding is drawn from
    float4 history;                // x: 1 where there is a frame before, y: the weight of the new frame
};

[[vk::binding(0, 0)]] ConstantBuffer<Resolve> resolve;

static const int REACH = 3;
// How many standard deviations of its 3 x 3 neighbours the frame before may stray from their mean.
static const float HISTORY_SIGMAS = 1.5;

// The point of the eye space that is `distance` in front of the eye, in the direction of the target's pixel `pixel` (the first of its block of the frame).
float3 eye_point(int2 pixel, float distance) {
    float2 uv = (float2(pixel * 2) + 0.5) * resolve.sizes.xy;
    float4 near = mul(resolve.inverse_projection, float4(uv * 2.0 - 1.0, 0.0, 1.0));
    float3 on_ray = near.xyz / near.w;
    return on_ray * (distance / max(-on_ray.z, 1e-6));
}

// Whether the surface the guide of the frame before holds at `uv` (texture coordinates) is at the distance `expected` in front of the eye the frame
// before, which reprojecting the pixel's point gives, to within a share of it.  A pixel the frame before saw nothing of has no distance there.
bool same_surface(float2 uv, float expected) {
    // An orthographic projection has 1 for every w, which says nothing of the distance.
    if (abs(expected - 1.0) < 1e-5) return true;
    uint width, height;
    previous_guide.GetDimensions(width, height);
    int2 texel = clamp(int2(uv * float2(width, height)), int2(0), int2(int(width), int(height)) - int2(1));
    float then = previous_guide.Load(int3(texel, 0)).w;
    return then > 0.0 && abs(then - expected) <= 0.03 * expected + 0.05;
}

[shader("fragment")]
float4 resolve_fragment(Screen input) : SV_Target {
    uint width, height;
    traced.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    int2 pixel = int2(int(input.clip.x), limit.y - int(input.clip.y));
    float4 own = traced.Load(int3(pixel.x, limit.y - pixel.y, 0));
    float4 here = guide.Load(int3(pixel.x, limit.y - pixel.y, 0));
    if (here.w <= 0.0) return all(own.rgb == float3(0.0)) ? float4(0.5, 0.5, 1.0, 1.0) : own;
    float3 n = here.xyz;
    float z = here.w;
    float3 p = eye_point(pixel, z);

    float4 sum = float4(0.0);
    float total = 0.0;
    // The rays of the 3 x 3 pixels about this one, and of the 5 x 5, which the frame before is held to where a checkerboard left half
    // of them out: the 3 x 3 then holds four or five rays, too few to say how far the frame before may stray.
    float4 mean = float4(0.0);
    float4 moment = float4(0.0);
    float near = 0.0;
    float4 wider_mean = float4(0.0);
    float4 wider_moment = float4(0.0);
    float wider = 0.0;
    bool left_out = false;
    for (int dy = -REACH; dy <= REACH; dy++) {
        for (int dx = -REACH; dx <= REACH; dx++) {
            int2 at = clamp(pixel + int2(dx, dy), int2(0), limit);
            float4 other = guide.Load(int3(at.x, limit.y - at.y, 0));
            if (other.w <= 0.0) continue;
            float4 found = traced.Load(int3(at.x, limit.y - at.y, 0));
            if (all(found.rgb == float3(0.0))) {
                left_out = true;
                continue;
            }
            // The distance of the other surface from this one's plane, so that a floor seen at a slant is one surface.
            float off_plane = abs(dot(eye_point(at, other.w) - p, n));
            float weight = exp(-float(dx * dx + dy * dy) / 8.0) * exp(-off_plane / (0.01 * z + 0.01))
                           * pow(max(dot(n, other.xyz), 0.0), 16.0) + 1e-6;
            sum += weight * found;
            total += weight;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                mean += found;
                moment += found * found;
                near += 1.0;
            }
            if (abs(dx) <= 2 && abs(dy) <= 2) {
                wider_mean += found;
                wider_moment += found * found;
                wider += 1.0;
            }
        }
    }
    float4 filtered = sum / max(total, 1e-6);
    if (left_out) {
        mean = wider_mean;
        moment = wider_moment;
        near = wider;
    }
    mean = mean / max(near, 1.0);

    float4 before = mul(resolve.eye_to_previous, float4(p, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    // The point is that of the first pixel of the texel's block of the frame, and the frame before's texel is the block's centre,
    // so a point is looked for in the frame before half a pixel to the right of, and half a pixel above, where the surface is.
    float2 before_uv = float2(previous_uv.x + 0.5 * resolve.sizes.x, 1.0 - previous_uv.y - 0.5 * resolve.sizes.y);
    if (resolve.history.x > 0.5 && before.w > 0.0 && all(previous_uv >= float2(0.0)) && all(previous_uv <= float2(1.0))
        && same_surface(before_uv, before.w)) {
        float4 earlier = previous.SampleLevel(linear_sampler, before_uv, 0.0);
        // The frame before is held to the mean and spread of the rays about the pixel: what the surface has changed to is what they say.
        float4 spread = HISTORY_SIGMAS * sqrt(max(moment / max(near, 1.0) - mean * mean, float4(0.0))) + 0.02;
        earlier = clamp(earlier, mean - spread, mean + spread);
        filtered = rounded_for_half(lerp(earlier, filtered, resolve.history.y), uint2(pixel), uint(resolve.sizes.z));
    }
    return filtered;
}
