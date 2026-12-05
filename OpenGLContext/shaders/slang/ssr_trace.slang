// Screen-space reflections at half resolution, one ray a pixel: ssr_trace.frag in Slang (passes/webgpureflections.py).
// The ray is a GGX visible-normal sample (Heitz 2018) reflected about the surface, traced through the nearest-depth
// pyramid (Uludag, GPU Pro 5), and the colour is the previous frame's, taken where the hit was a frame ago. The output is
// the radiance multiplied by the coverage in rgb, and the coverage in alpha: 1 for a hit, 0 for a miss, fading over the edge
// of the screen.
//
// Pixels, `uv` and the pyramid's rows are counted from the bottom as _gbuffer_view.slang says; the previous frame's textures
// are read with their rows turned over.

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;
[[vk::binding(3, 1)]] Texture2D<float4> pyramid;
[[vk::binding(4, 1)]] Texture2D<float4> previous_colour;
[[vk::binding(5, 1)]] Texture2D<float4> previous_depth;
[[vk::binding(6, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ssr.slang"
#include "_gradient_noise.slang"

static const float PI = 3.14159265;
static const int MAX_ITERATIONS = 64;

// A direction from the distribution of the normals visible from `view`, both in the surface's frame (z is the normal).
float3 sample_visible_normal(float3 view, float alpha, float2 u) {
    float3 h = normalize(float3(alpha * view.x, alpha * view.y, view.z));
    float lensq = h.x * h.x + h.y * h.y;
    float3 t1 = float3(1.0, 0.0, 0.0);
    if (lensq > 0.0) t1 = float3(-h.y, h.x, 0.0) * rsqrt(lensq);
    float3 t2 = cross(h, t1);
    float r = sqrt(u.x);
    float phi = 2.0 * PI * u.y;
    float a = r * cos(phi);
    float b = r * sin(phi);
    float s = 0.5 * (1.0 + h.z);
    b = (1.0 - s) * sqrt(max(1.0 - a * a, 0.0)) + s * b;
    float3 n = a * t1 + b * t2 + sqrt(max(1.0 - a * a - b * b, 0.0)) * h;
    return normalize(float3(alpha * n.x, alpha * n.y, max(0.0, n.z)));
}

// The scene point on the screen: uv and depth in [0, 1] of a point in the eye's space.
float3 screen_of(float3 eye) {
    float4 clip = mul(ssr.projection, float4(eye, 1.0));
    float3 ndc = clip.xyz / clip.w;
    return float3(ndc.xy * 0.5 + 0.5, ndc.z * 0.5 + 0.5);
}

float2 cell_count(int level) {
    int2 dims = depth_size();
    return float2(max(dims >> level, int2(1)));
}

// The nearest depth of a cell of the traversal's level: level 0 is the scene's depth, level n the pyramid's n - 1.
float nearest_at(int2 cell, int level) {
    if (level == 0) return depth_at(cell);
    uint width, height, levels;
    pyramid.GetDimensions(uint(level - 1), width, height, levels);
    return pyramid.Load(int3(min(cell, int2(int(width), int(height)) - int2(1)), level - 1)).r;
}

float3 to_cell_boundary(float3 o, float3 d, float2 cell, float2 cells, float2 direction) {
    float2 boundary = (cell + max(direction, float2(0.0))) / cells + direction * 1e-5;
    float2 t = (boundary - o.xy) / d.xy;
    return o + d * min(t.x, t.y);
}

[shader("fragment")]
float4 trace_fragment(Screen input) : SV_Target {
    int2 extent = depth_size();
    int half_height = (extent.y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float4 surface = g_surface.Load(int3(flip_row(pixel), 0));
    float kind = surface.b * 255.0;
    float roughness = surface.r;
    float depth = depth_at(pixel);
    if (ssr.history.x < 0.5 || kind < 0.5 || kind > 4.5 || depth >= 1.0 || roughness > ssr.params.x) return float4(0.0);
    float3 n = view_normal_at(pixel);
    float3 p = view_position(ssr.inverse_projection, (float2(pixel) + 0.5) * ssr.sizes.xy, depth);
    float3 incident = normalize(p);

    // A visible normal for this pixel's roughness, in the frame of n, and the reflection about it.
    float3 up = float3(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.99) up = float3(0.0, 0.0, 1.0);
    float3 tangent = normalize(cross(up, n));
    float3 bitangent = cross(n, tangent);
    float3 view = float3(dot(-incident, tangent), dot(-incident, bitangent), dot(-incident, n));
    float noise = ssr.params.z;
    float2 frag_pos = float2(input.clip.x, float(half_height) - input.clip.y);
    float2 u = float2(gradient_noise(frag_pos + 5.588238 * noise), gradient_noise(frag_pos.yx * 1.7 + 11.2 * noise + 3.0));
    float alpha = max(roughness * roughness, 1e-3);
    float3 h = sample_visible_normal(view, alpha, u);
    float3 r = reflect(incident, normalize(h.x * tangent + h.y * bitangent + h.z * n));
    if (dot(r, n) <= 0.0) return float4(0.0);

    // The ray as a segment on the screen, from the surface to where it leaves the reach or the near plane.
    float3 start3 = p + n * 0.01 * max(-p.z, 1.0);
    float reach = ssr.params.w;
    if (r.z > 0.0) reach = min(reach, max(-start3.z - 0.05, 0.0) / r.z);
    float3 s0 = screen_of(start3);
    float3 s1 = screen_of(start3 + r * reach);
    float3 d = s1 - s0;
    // The ray comes towards the camera or lies in the plane of the screen.
    if (d.z <= 1e-7 || reach <= 0.0) return float4(0.0);

    // Through the pyramid: into the cell the ray starts in, then across the cells it is clear of, and down
    // a level where it passes behind a cell's nearest surface.
    int top = int(ssr.history.z);
    float2 direction = float2(d.x >= 0.0 ? 1.0 : -1.0, d.y >= 0.0 ? 1.0 : -1.0);
    int level = min(2, top);
    float3 ray = to_cell_boundary(s0, d, floor(s0.xy * cell_count(level)), cell_count(level), direction);
    int iterations = int(min(ssr.history.y, float(MAX_ITERATIONS)));
    for (int i = 0; i < MAX_ITERATIONS; i++) {
        if (i >= iterations || level < 0) break;
        if (any(ray.xy < float2(0.0)) || any(ray.xy >= float2(1.0)) || ray.z >= 1.0) break;
        if (dot(ray - s1, d) > 0.0) break;
        float2 cells = cell_count(level);
        float2 old_cell = floor(ray.xy * cells);
        float nearest = nearest_at(int2(old_cell), level);
        float3 next = ray;
        if (nearest > ray.z) next = ray + d * ((nearest - ray.z) / d.z);
        float2 new_cell = floor(next.xy * cells);
        if (any(old_cell != new_cell)) {
            next = to_cell_boundary(ray, d, old_cell, cells, direction);
            level = min(top, level + 2);
        }
        ray = next;
        level = level - 1;
    }
    bool found = level < 0 && all(ray.xy >= float2(0.0)) && all(ray.xy < float2(1.0));
    if (!found) return float4(0.0);

    // A hit behind a surface by more than its thickness is the ray passing under it.
    int2 hit_pixel = clamp(int2(ray.xy * float2(extent)), int2(0), extent - int2(1));
    float surface_depth = depth_at(hit_pixel);
    if (eye_distance(min(ray.z, 0.999999)) - eye_distance(surface_depth) > ssr.params.y) return float4(0.0);

    // The colour the hit had a frame ago.
    float3 hit_eye = view_position(ssr.inverse_projection, ray.xy, surface_depth);
    float4 before = mul(ssr.eye_to_previous, float4(hit_eye, 1.0));
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (before.w <= 0.0 || any(previous_uv < float2(0.0)) || any(previous_uv > float2(1.0))) return float4(0.0);
    // What was at that place a frame ago must be the surface the hit is on, or the hit is something that has
    // since moved or been uncovered.
    // The frame before's depth is its pyramid's first level, whose rows run from the bottom.
    float2 texture_uv = float2(previous_uv.x, 1.0 - previous_uv.y);
    uint width, height;
    previous_depth.GetDimensions(width, height);
    int2 depth_extent = int2(int(width), int(height));
    float depth_then = previous_depth.Load(int3(clamp(int2(previous_uv * float2(depth_extent)), int2(0), depth_extent - int2(1)), 0)).r;
    float depth_now = before.z / before.w * 0.5 + 0.5;
    if (depth_then < 1.0 && abs(eye_distance(min(depth_now, 0.999999)) - eye_distance(depth_then)) > ssr.params.y) return float4(0.0);
    float3 radiance = previous_colour.SampleLevel(linear_sampler, texture_uv, 0.0).rgb;
    // Bright samples are clamped so a firefly does not compound through the frame to frame loop.
    float luminance = dot(radiance, float3(0.2126, 0.7152, 0.0722));
    radiance = radiance * min(1.0, 32.0 / max(luminance, 1e-4));
    float2 edge = min(ray.xy, 1.0 - ray.xy);
    float coverage = smoothstep(0.0, 0.08, min(edge.x, edge.y));
    return float4(radiance * coverage, coverage);
}
