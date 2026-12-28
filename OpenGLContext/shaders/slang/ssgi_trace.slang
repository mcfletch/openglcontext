// Screen-space diffuse bounce light at half resolution: ssgi_trace.frag in Slang (passes/device/screenbounce.py). Two slices through each pixel, a
// search along each side of them as ambient occlusion's: a sample above the horizon found so far is a surface the pixel sees, and it
// lends its colour from the frame before, taken where it was a frame ago, weighted by the cosine of the angle it makes with the normal
// and by a falloff with distance. The output is the mean radiance of what the pixel sees, multiplied by the share of its
// cosine-weighted hemisphere that was seen (the coverage), in rgb, and the coverage in alpha.
//
// Pixels and `uv` are counted from the bottom as _gbuffer_view.slang says, and the previous frame's colour is read with its rows
// turned over.

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;
[[vk::binding(3, 1)]] Texture2D<float4> previous_colour;
[[vk::binding(4, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ssgi.slang"
#include "_finite.slang"
#include "_gradient_noise.slang"

static const float PI = 3.14159265;
static const int SLICES = 2;
static const int STEPS = 5;

float2 texel_centre(float2 at) {
    return (floor(at / ssgi.sizes.xy) + 0.5) * ssgi.sizes.xy;
}

// The scene's texel that holds `at`; the edge's texel past the edge.
int2 texel_at(float2 at) {
    int2 extent = depth_size();
    return clamp(int2(floor(at / ssgi.sizes.xy)), int2(0), extent - int2(1));
}

[shader("fragment")]
float4 trace_fragment(Screen input) : SV_Target {
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float kind = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    float depth = depth_at(pixel);
    if (ssgi.params.z < 0.5 || kind < 0.5 || depth >= 1.0) return float4(0.0);
    float3 n = view_normal_at(pixel);
    float2 centre = (float2(pixel) + 0.5) * ssgi.sizes.xy;
    float3 p = view_position(ssgi.inverse_projection, centre, depth);
    float3 v = normalize(-p);
    float radius = ssgi.params.x;
    float pixel_radius = clamp(radius * ssgi.projection.y * 0.5 / max(-p.z, 1e-3) / ssgi.sizes.y, 2.0, 160.0);
    float noise = gradient_noise(float2(input.clip.x, float(half_height) - input.clip.y) + 5.588238 * ssgi.params.y);
    float noise_step = frac(noise * 3.0 + 0.5 * ssgi.params.y);

    float3 gathered = float3(0.0);
    float seen = 0.0;
    float possible = 0.0;
    for (int slice = 0; slice < SLICES; slice++) {
        float phi = (float(slice) + noise) * PI / float(SLICES);
        float2 omega = float2(cos(phi), sin(phi));
        for (int side = 0; side < 2; side++) {
            float direction = side == 0 ? 1.0 : -1.0;
            float horizon = -1.0;
            for (int tap = 0; tap < STEPS; tap++) {
                float s = (float(tap) + noise_step) / float(STEPS);
                s = s * s + 0.01;
                float2 at = texel_centre(centre + direction * omega * s * pixel_radius * ssgi.sizes.xy);
                float d = depth_at(texel_at(at));
                float weight_possible = max(dot(n, normalize(float3(omega * direction, 0.0))), 0.15) * (1.0 - s);
                possible = possible + weight_possible;
                if (d >= 1.0 || any(at < float2(0.0)) || any(at > float2(1.0))) continue;
                float3 delta = view_position(ssgi.inverse_projection, at, d) - p;
                float dist = length(delta);
                if (dist < 1e-3 || dist > radius) continue;
                float3 l = delta / dist;
                float cos_horizon = dot(l, v);
                // behind a surface already found on this side
                if (cos_horizon <= horizon) continue;
                horizon = cos_horizon;
                float cos_n = dot(n, l);
                float3 ns = view_normal_at(texel_at(at));
                float cos_s = dot(ns, -l);
                if (cos_n <= 0.0 || cos_s <= 0.0) continue;
                float w = cos_n * cos_s * (1.0 - dist / radius);
                float4 before = mul(ssgi.eye_to_previous, float4(p + delta, 1.0));
                float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
                if (before.w <= 0.0 || any(previous_uv < float2(0.0)) || any(previous_uv > float2(1.0))) continue;
                float3 radiance = finite_colour(previous_colour.SampleLevel(linear_sampler, float2(previous_uv.x, 1.0 - previous_uv.y), 0.0).rgb);
                radiance = radiance * min(1.0, 16.0 / max(dot(radiance, float3(0.2126, 0.7152, 0.0722)), 1e-4));
                gathered = gathered + w * radiance;
                seen = seen + w;
            }
        }
    }
    float coverage = clamp(seen / max(possible, 1e-4), 0.0, 1.0);
    float3 mean = float3(0.0);
    if (seen > 1e-5) mean = gathered / seen;
    return float4(mean * coverage, coverage);
}
