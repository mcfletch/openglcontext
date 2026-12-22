// The traced bounce light of a frame filtered and accumulated (passes/webgpuraygi.py), at the rays' size.  A pixel has the light of at most
// one ray, and of none in the frames its checkerboard square is not traced, so each takes a wide neighbourhood, over three draws of this
// shader.  Each draw takes the 5 x 5 pixels about a pixel, a number of pixels apart (webgpuraygi.STRIDES), of what the draw before left, and
// weighs a neighbour that was traced by its distance, depth and normal, which it reads from rt_gi_guide.slang's texture.  The last draw
// blends with the frame before, found where the surface was.  The alpha of the result is 0 where the pixel has no light and otherwise the
// frames its own history holds, which it averages evenly until they weigh less than the view's frames do: a pixel that has been uncovered
// starts at 1 whatever the rest of the view has gathered.  The last draw takes its neighbours only for a pixel of few frames, whose own
// average is still grainy, and leaves the others what the draws before made of them.  ao_resolve.slang is the two-draw form of this over a
// smaller neighbourhood, for occlusion.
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
#include "_history_uv.slang"
#include "_half_rounding.slang"
#include "_surface_history.slang"

struct Resolve {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 eye_to_previous;      // eye of this frame to the clip of the frame before
    float4 sizes;                  // xy: one texel of the scene, z: the frame's number, which the store's rounding is drawn from
    float4 history;                // x: 1 where there is a frame before, y: the weight of the new frame, z: the pixels between the
                                   // neighbours taken, w: 1 where the result is blended with the frame before
};

[[vk::binding(0, 0)]] ConstantBuffer<Resolve> resolve;

// The neighbours taken each way from the pixel.
static const int REACH = 2;

// The most frames a pixel counts, which is the frames a still view averages (webgpurayfilter.SETTLED_FRAME).
static const float COUNTED = 64.0;
// The frames from which the last draw takes no neighbours of its own, fading them out as a pixel reaches it.
static const float YOUNG = 16.0;

// The point of the eye space that is `distance` in front of the eye, in the direction of the target's pixel `pixel` (the first of its block of the frame).
float3 eye_point(int2 pixel, float distance) {
    float2 uv = (float2(pixel * 2) + 0.5) * resolve.sizes.xy;
    float4 near = mul(resolve.inverse_projection, float4(uv * 2.0 - 1.0, 0.0, 1.0));
    float3 on_ray = near.xyz / near.w;
    return on_ray * (distance / max(-on_ray.z, 1e-6));
}

// The weighted mean of the traced pixels of the 5 x 5 about `pixel`, `stride` apart, and 1 in alpha; 0 where none of them was traced.
float4 gathered(int2 pixel, int stride, float4 here, float3 p) {
    uint width, height;
    traced.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float3 n = here.xyz;
    float3 sum = float3(0.0);
    float total = 0.0;
    for (int dy = -REACH; dy <= REACH; dy++) {
        for (int dx = -REACH; dx <= REACH; dx++) {
            int2 at = clamp(pixel + int2(dx, dy) * stride, int2(0), limit);
            float4 found = traced.Load(int3(at.x, limit.y - at.y, 0));
            if (found.a < 0.5) continue;
            float4 other = guide.Load(int3(at.x, limit.y - at.y, 0));
            if (other.w <= 0.0) continue;
            // The distance of the other surface from this one's plane, so that a floor seen at a slant is one surface.
            float off_plane = abs(dot(eye_point(at, other.w) - p, n));
            float weight = exp(-float(dx * dx + dy * dy) / 3.0) * exp(-off_plane / (0.01 * here.w + 0.01))
                           * pow(max(dot(n, other.xyz), 0.0), 16.0) + 1e-6;
            sum += weight * found.rgb;
            total += weight;
        }
    }
    return total > 1e-5 ? float4(sum / total, 1.0) : float4(0.0);
}

[shader("fragment")]
float4 resolve_fragment(Screen input) : SV_Target {
    uint width, height;
    traced.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    int2 pixel = int2(int(input.clip.x), limit.y - int(input.clip.y));
    float4 own = traced.Load(int3(pixel.x, limit.y - pixel.y, 0));
    float4 here = guide.Load(int3(pixel.x, limit.y - pixel.y, 0));
    if (here.w <= 0.0) return own;
    int stride = int(resolve.history.z + 0.5);
    float3 p = eye_point(pixel, here.w);
    // A draw before the last takes its neighbours; a pixel none of whose neighbours was traced keeps what it had.
    if (resolve.history.w < 0.5) return gathered(pixel, stride, here, p);

    float3 n = here.xyz;
    float4 earlier = float4(0.0);
    bool found = false;
    float4 before = mul(resolve.eye_to_previous, float4(p, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (resolve.history.x > 0.5 && before.w > 0.0 && all(previous_uv >= float2(0.0)) && all(previous_uv <= float2(1.0))) {
        uint2 held;
        previous.GetDimensions(held.x, held.y);
        float2 before_uv = history_uv(previous_uv, resolve.sizes.xy, held);
        // The light of the frame before is that of the texels that show this surface.
        float footprint = length(eye_point(pixel + int2(1, 0), here.w) - p);
        earlier = history_at(before_uv, before.w, history_tolerance(before.w, footprint, n), 0.5, found);
    }
    float frames = found ? earlier.a : 0.0;

    float4 filtered = own;
    if (frames < YOUNG) {
        float4 wide = gathered(pixel, stride, here, p);
        if (wide.a > 0.5) filtered = own.a > 0.5 ? float4(lerp(wide.rgb, own.rgb, frames / YOUNG), 1.0) : wide;
    }
    if (!found) return float4(filtered.rgb, filtered.a > 0.5 ? 1.0 : 0.0);
    float weight = filtered.a > 0.5 ? max(resolve.history.y, 1.0 / (frames + 1.0)) : 0.0;
    float4 blended = rounded_for_half(float4(lerp(earlier.rgb, filtered.rgb, weight), 1.0), uint2(pixel), uint(resolve.sizes.z));
    blended.a = filtered.a > 0.5 ? min(frames + 1.0, COUNTED) : frames;
    return blended;
}
