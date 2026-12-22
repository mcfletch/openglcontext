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

// The light of the frame before at `uv` (texture coordinates): the bilinear mean of the four texels about it that show this pixel's surface,
// which is to say a distance in front of the eye the frame before within `tolerance` of `expected`, the one reprojecting the pixel's point gives.
// A texel that shows another surface (a column against the wall behind it), that the frame before saw nothing of, or that holds no light
// is left out, and the weights of the others are made to sum to one.  Alpha is 1 where any texel counted and 0 where none did.
float4 history_at(float2 uv, float expected, float tolerance) {
    uint width, height;
    previous_guide.GetDimensions(width, height);
    int2 size = int2(int(width), int(height));
    // An orthographic projection has 1 for every w, which says nothing of the distance.
    bool orthographic = abs(expected - 1.0) < 1e-5;
    float2 at = uv * float2(size) - 0.5;
    int2 base = int2(floor(at));
    float2 fraction = at - float2(base);
    float3 sum = float3(0.0);
    float total = 0.0;
    for (int i = 0; i < 4; i++) {
        int2 offset = int2(i & 1, i >> 1);
        int2 texel = base + offset;
        if (any(texel < int2(0)) || any(texel >= size)) continue;
        float then = previous_guide.Load(int3(texel, 0)).w;
        if (then <= 0.0 || (!orthographic && abs(then - expected) > tolerance)) continue;
        float4 earlier = previous.Load(int3(texel, 0));
        if (earlier.a < 0.5) continue;
        float weight = (offset.x == 1 ? fraction.x : 1.0 - fraction.x) * (offset.y == 1 ? fraction.y : 1.0 - fraction.y) + 1e-4;
        sum += weight * earlier.rgb;
        total += weight;
    }
    return total > 0.0 ? float4(sum / total, 1.0) : float4(0.0);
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
        // The light of the frame before is that of the texels that show this surface, within what one texel of the surface at its slant
        // moves the distance by and a share of the distance itself, which is far less than a column stands in front of the wall behind it.
        float footprint = length(eye_point(pixel + int2(1, 0), here.w) - p);
        float slope = min(length(n.xy) / max(abs(n.z), 0.2), 6.0);
        float4 earlier = history_at(before_uv, before.w, 0.005 * before.w + 0.02 + 1.5 * footprint * slope);
        if (earlier.a > 0.5) {
            filtered = filtered.a > 0.5 ? float4(lerp(earlier.rgb, filtered.rgb, resolve.history.y), 1.0) : earlier;
            filtered = rounded_for_half(filtered, uint2(pixel), uint(resolve.sizes.z));
        }
    }
    return filtered;
}
