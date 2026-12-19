// The traced bounce light of a frame filtered and accumulated (passes/webgpuraygi.py), at the rays' size.  A pixel has the light of at most
// one ray, and of none in the frames its checkerboard square is not traced, so each takes a wide neighbourhood, over two draws of this
// shader: the first takes the 5 x 5 pixels about it, the second the 5 x 5 about it that are three pixels apart, of what the first left.
// Each weighs a neighbour that was traced by its distance, depth and normal, which it reads from rt_gi_guide.slang's texture.  The second also
// blends its result with the frame before, found where the surface was.  ao_resolve.slang is the same over a smaller neighbourhood, for occlusion.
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
    float4 history;                // x: 1 where there is a frame before, y: the weight of the new frame, z: the pixels between the
                                   // neighbours taken, w: 1 where the result is blended with the frame before
};

[[vk::binding(0, 0)]] ConstantBuffer<Resolve> resolve;

// The neighbours taken each way from the pixel.
static const int REACH = 2;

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
    if (here.w <= 0.0) return own;
    float3 n = here.xyz;
    float3 p = eye_point(pixel, here.w);

    float3 sum = float3(0.0);
    float total = 0.0;
    int stride = int(resolve.history.z + 0.5);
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
    // A pixel none of whose neighbours was traced keeps what it had.
    float4 filtered = total > 1e-5 ? float4(sum / total, 1.0) : float4(0.0);

    float4 before = mul(resolve.eye_to_previous, float4(p, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (resolve.history.w > 0.5 && resolve.history.x > 0.5 && before.w > 0.0 && all(previous_uv >= float2(0.0)) && all(previous_uv <= float2(1.0))) {
        // A pixel of this target is the sample of the first pixel of its 2 x 2 block in this order, which is the second row of the block from the top,
        // so a point is looked for in the frame before half a pixel to the right of, and half a pixel above, where the surface is.
        float2 before_uv = float2(previous_uv.x + 0.5 * resolve.sizes.x, 1.0 - previous_uv.y - 0.5 * resolve.sizes.y);
        // A pixel that shows what was out of sight a frame ago has no history: the frame before holds another surface there.
        if (same_surface(before_uv, before.w)) {
            float4 earlier = previous.SampleLevel(linear_sampler, before_uv, 0.0);
            filtered = filtered.a > 0.5 ? lerp(earlier, filtered, resolve.history.y) : earlier;
            filtered = rounded_for_half(filtered, uint2(pixel), uint(resolve.sizes.z));
        }
    }
    return filtered;
}
