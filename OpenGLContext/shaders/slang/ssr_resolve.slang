// The reflection rays of a frame filtered and accumulated: ssr_resolve.frag in Slang (passes/webgpureflections.py), at the rays' size. Each
// ray takes the neighbouring rays weighted by their distance, depth, normal and roughness (radius growing with roughness), radiance and
// coverage together so a ray that missed pulls the coverage down and not the colour of its neighbours; the weights are read from rt_gi_guide.slang's
// textures, a texel for each ray. The result is blended with the frame before, reprojected, within the range of the rays around the pixel.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> guide;
[[vk::binding(1, 1)]] Texture2D<float4> surfaces;
[[vk::binding(2, 1)]] Texture2D<float4> traced;
[[vk::binding(3, 1)]] Texture2D<float4> previous;
// The guide of the frame before, which says whether the surface the frame before shows where a pixel was is the pixel's own.
[[vk::binding(4, 1)]] Texture2D<float4> previous_guide;
[[vk::binding(5, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_history_uv.slang"
#include "_ssr.slang"
#include "_surface_history.slang"

// How many standard deviations of the 3 x 3 rays about a pixel the frame before may stray from their mean.
static const float HISTORY_SIGMAS = 1.5;
// The rays taken to have met nothing, and as many taken to have met what the others did, beside those about a pixel of a rough surface:
// the rays of a rough lobe that all met something do not show that every ray would.
static const float UNSEEN_RAYS = 2.0;
// The roughness below which a surface is a mirror, whose ray is the same every frame, and above which its rays are samples of a lobe.
static const float MIRROR_ROUGHNESS = 0.08;
static const float LOBE_ROUGHNESS = 0.2;

// The point of the eye space that is `distance` in front of the eye, in the direction of the target's pixel `pixel` (the first of its block of the frame).
float3 eye_point(int2 pixel, float distance) {
    float2 uv = (float2(pixel * 2) + 0.5) * ssr.sizes.xy;
    float4 near = mul(ssr.inverse_projection, float4(uv * 2.0 - 1.0, 0.0, 1.0));
    float3 on_ray = near.xyz / near.w;
    return on_ray * (distance / max(-on_ray.z, 1e-6));
}

[shader("fragment")]
float4 resolve_fragment(Screen input) : SV_Target {
    // This is drawn at the rays' size, counted from the bottom: the pixel stands for the corner of its 2 x 2 block of the scene.
    uint width, height;
    traced.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    int2 pixel = int2(int(input.clip.x), limit.y - int(input.clip.y));
    float4 here = guide.Load(int3(pixel.x, limit.y - pixel.y, 0));
    float2 own_surface = surfaces.Load(int3(pixel.x, limit.y - pixel.y, 0)).xy;
    float roughness = own_surface.x;
    float kind = own_surface.y;
    if (here.w <= 0.0 || kind > 4.5 || roughness > ssr.params.x) return float4(0.0);
    float3 n = here.xyz;
    float z = here.w;
    if (ssr.traced.y < 0.5) return traced.Load(int3(pixel.x, limit.y - pixel.y, 0));
    float rough_share = clamp(roughness / max(ssr.params.x, 1e-3), 0.0, 1.0);
    float sigma = lerp(0.6, 2.2, rough_share);
    int reach = 2;
    if (rough_share < 0.25) reach = 1;
    if (rough_share > 0.35) reach = 3;

    // The mean brightness of the rays about the pixel, which a ray far brighter than it is held to: a small bright thing in a rough lobe is
    // found by a ray in a few, and a pixel that found it stands out from its neighbours by far more than the light it stands for.
    float mean_luminance = 0.0;
    float valid = 0.0;
    for (int dy = -reach; dy <= reach; dy++) {
        for (int dx = -reach; dx <= reach; dx++) {
            int2 at = clamp(pixel + int2(dx, dy), int2(0), limit);
            if (guide.Load(int3(at.x, limit.y - at.y, 0)).w <= 0.0) continue;
            float4 ray = traced.Load(int3(at.x, limit.y - at.y, 0));
            // A pixel the frame did not trace (rt_reflect.slang's checkerboard) holds -1 in alpha and is filled from the others.
            if (ray.a < 0.0) continue;
            mean_luminance += dot(ray.rgb, float3(0.2126, 0.7152, 0.0722));
            valid += 1.0;
        }
    }
    mean_luminance = mean_luminance / max(valid, 1.0);

    float4 sum = float4(0.0);
    float total = 0.0;
    float4 mean = float4(0.0);
    float4 moment = float4(0.0);
    float near = 0.0;
    float hits = 0.0;
    for (int dy = -reach; dy <= reach; dy++) {
        for (int dx = -reach; dx <= reach; dx++) {
            int2 at = clamp(pixel + int2(dx, dy), int2(0), limit);
            float4 other = guide.Load(int3(at.x, limit.y - at.y, 0));
            if (other.w <= 0.0) continue;
            float4 ray = traced.Load(int3(at.x, limit.y - at.y, 0));
            if (ray.a < 0.0) continue;
            float spatial = exp(-float(dx * dx + dy * dy) / (2.0 * sigma * sigma));
            float dz = abs(other.w - z);
            float depth_weight = exp(-dz / (0.03 * z + 0.02));
            float normal_weight = pow(max(dot(n, other.xyz), 0.0), 8.0);
            float rough_weight = exp(-abs(surfaces.Load(int3(at.x, limit.y - at.y, 0)).x - roughness) * 8.0);
            float w = spatial * depth_weight * normal_weight * rough_weight + 1e-6;
            float brightness = dot(ray.rgb, float3(0.2126, 0.7152, 0.0722));
            float held = 2.0 * mean_luminance + 0.03;
            w = w / (1.0 + (brightness * brightness) / (held * held));
            sum = sum + w * ray;
            total = total + w;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                mean += ray;
                moment += ray * ray;
                near += 1.0;
                hits += ray.a;
            }
        }
    }
    float4 filtered = total > 0.0 ? sum / total : float4(0.0);

    // How much of a lobe the surface's rays are samples of: 0 for a mirror.
    float lobe = smoothstep(MIRROR_ROUGHNESS, LOBE_ROUGHNESS, roughness);
    float4 hit_colour = float4(mean.rgb / max(hits, 1.0), 1.0);
    float unseen = lobe * UNSEEN_RAYS;
    float counted = max(near + 2.0 * unseen, 1.0);
    mean = (mean + unseen * hit_colour) / counted;
    moment = (moment + unseen * hit_colour * hit_colour) / counted;

    // The frame before, found where this surface was.
    float3 p = eye_point(pixel, z);
    float4 before = mul(ssr.eye_to_previous, float4(p, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (ssr.history.x > 0.5 && before.w > 0.0 && all(previous_uv >= float2(0.0)) && all(previous_uv <= float2(1.0))) {
        uint2 held;
        previous.GetDimensions(held.x, held.y);
        float2 before_uv = history_uv(previous_uv, ssr.sizes.xy, held);
        bool still = ssr.traced.w > 0.5 && ssr.traced.w < 1.5;
        bool anchored = ssr.traced.w > 1.5;
        float4 earlier;
        bool found = true;
        if (still) {
            // In a still view the frame before is the average of the frames so far, taken as it is.
            earlier = previous.SampleLevel(linear_sampler, before_uv, 0.0);
        } else {
            float footprint = length(eye_point(pixel + int2(1, 0), z) - p);
            earlier = history_at(before_uv, before.w, history_tolerance(before.w, footprint, n), 0.0, found);
            // Where only the camera has moved, a rough surface reflects what it did: its history is kept.  A mirror's reflection
            // slides with the camera, and anything's changes with the world: there it is held to the mean and spread of the rays
            // about the pixel.
            float loose = anchored ? lobe : 0.0;
            if (found && loose < 1.0) {
                float4 spread = HISTORY_SIGMAS * sqrt(max(moment - mean * mean, float4(0.0))) + 0.02;
                earlier = lerp(clamp(earlier, mean - spread, mean + spread), earlier, loose);
            }
        }
        if (found) filtered = total > 0.0 ? lerp(earlier, filtered, ssr.history.w) : earlier;
    }
    return filtered;
}
