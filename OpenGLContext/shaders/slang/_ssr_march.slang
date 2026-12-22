// A ray traced through the nearest-depth pyramid of the frame's depth (Uludag, GPU Pro 5), for the passes that find what a
// ray meets on the screen: ssr_trace.slang and rt_gi.slang.  A module declares `scene_depth` and `pyramid`, and includes
// _gbuffer_view.slang and _ssr.slang before this; `MAX_ITERATIONS` is the most steps a trace takes.
#ifndef OGLC_SSR_MARCH
#define OGLC_SSR_MARCH

static const int MAX_ITERATIONS = 64;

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

// Walks the segment from the screen point `s0` to `s1` (uv and depth in [0, 1]) through the pyramid, into the cell the ray starts in,
// then across the cells it is clear of, and down a level where it passes behind a cell's nearest surface.  True where it ends
// inside a cell of the full-size depth that the ray is behind, with `ray` the screen point there; whether that surface is one the
// ray hits is for the caller to say.
bool march_pyramid(float3 s0, float3 s1, int iterations, out float3 ray) {
    float3 d = s1 - s0;
    int top = int(ssr.history.z);
    float2 direction = float2(d.x >= 0.0 ? 1.0 : -1.0, d.y >= 0.0 ? 1.0 : -1.0);
    int level = min(2, top);
    ray = to_cell_boundary(s0, d, floor(s0.xy * cell_count(level)), cell_count(level), direction);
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
    return level < 0 && all(ray.xy >= float2(0.0)) && all(ray.xy < float2(1.0));
}

#endif
