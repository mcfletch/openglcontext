// Reflections traced by ray query, at half resolution, one ray a pixel (passes/device/rayreflections.py), in place of the
// trace of ssr_trace.slang: the ray is the same GGX visible-normal sample, and it is traced against the frame's ray
// scene.  A hit that was on the screen a frame ago takes the colour the frame before gave it.  Any other hit is shaded
// here, from the material of the placement the ray met (HitRecord) and the textures of the table: emission, the
// environment's diffuse and specular light, and the frame's lights with a ray toward each that casts.  The output is
// that of ssr_trace.slang, which ssr_resolve.slang filters and ssr_apply.slang applies: radiance multiplied by the
// coverage in rgb and the coverage in alpha: 1 for a ray traced, whether it met a surface or left the scene for the sky, and 0
// for a pixel that sends none.
//
// Where the bounce light is traced, a hit's diffuse colour is lit by the light its irradiance cache held a frame ago where the hit is
// (_gi_cache.slang), as a hit of the bounce light's own rays is, in place of the environment's diffuse and specular light: a wall of a
// room the environment does not reach is mirrored as dark as it is drawn.  A hit outside the cache's window, or a frame with no cache
// (its block all zero), takes the environment's light.
//
// With `ssr.traced.z` 1 (the definition's reflections.rayShare 2) half the pixels trace a frame, in a checkerboard that swaps each frame: the
// traced pixels of a row are written side by side into a target half as wide (compact_trace_compute) and put in their places (expand_compute), and a
// pixel the frame does not trace holds -1 in alpha, which ssr_resolve.slang fills from the pixels about it and the frames before.
//
// Pixels and `uv` are counted from the bottom as _gbuffer_view.slang says; the previous frame's textures are read with
// their rows turned over.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;
[[vk::binding(3, 1)]] Texture2D<float4> previous_colour;
[[vk::binding(4, 1)]] Texture2D<float4> previous_depth;
// The checkerboard's traced pixels side by side, which expand_compute puts in their places.
[[vk::binding(5, 1)]] Texture2D<float4> compact;
// The bounce light's irradiance cache as the frame before wrote it, and the links between its probes.
[[vk::binding(6, 1)]] Texture2D<float4> cache;
[[vk::binding(7, 1)]] Texture2D<float4> links;
[[vk::binding(8, 1)]] SamplerState linear_sampler;

#include "_screen_compute.slang"
#include "_gbuffer_view.slang"
#include "_ssr.slang"
#include "_gradient_noise.slang"
#include "_frame.slang"
#include "_geometric_normal.slang"

// What the entry run writes.
[[vk::binding(1, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> reflected;
// The marks the lookups of the bounce light's cache leave of the probes they read (_gi_cache.slang).
[[vk::binding(2, 0)]] [[vk::image_format("r32f")]] RWTexture2D<float> probe_marks;
#define GI_PROBE_MARKS

static const float PI = 3.14159265358979;
static const float INV_PI = 0.31830988618379;

#include "_brdf_terms.slang"
#include "_visible_normal.slang"
// A reflection of a light is as sharp as the surface is smooth, so a hit shades more of its lights than the bounce light does.
#define SELECT_TOP 3
#define SELECT_PICKS 2
// A hit weighs the lights of its cell of the light grid (passes/device/raylightgrid.py).
#define HIT_LIGHT_GRID
#include "_rt_scene_hit.slang"

// The GiView block of the cache, after the light grid of group 2.
#define GI_VIEW_BINDING 14
#include "_gi_view.slang"
#include "_gi_cache.slang"

// Whether there is room about `position`: whether any of five rays, along `normal` and 60 degrees from it on four sides, goes a cell of the
// cache without meeting anything.
bool has_room(float3 position, float3 normal) {
    float3 tangent = normalize(cross(normal, abs(normal.y) < 0.9 ? float3(0.0, 1.0, 0.0) : float3(1.0, 0.0, 0.0)));
    float3 bitangent = cross(normal, tangent);
    float3 rays[5] = { normal,
                       0.5 * normal + 0.866 * tangent, 0.5 * normal - 0.866 * tangent,
                       0.5 * normal + 0.866 * bitangent, 0.5 * normal - 0.866 * bitangent };
    float3 origin = position + normal * ray_view.reach.x;
    for (int ray = 0; ray < 5; ray++) {
        if (lit_from(origin, rays[ray], gi_view.params.z)) return true;
    }
    return false;
}

// The roughness from which a reflection is a sample of an estimate: the rays of a lobe that wide are filtered over 5 or more rays.
static const float THINNED_ROUGHNESS = 0.25;

// `r`, or its mirror image in the plane of `normal` where it points into that plane: every pixel that traces sends a ray.  A
// pixel without one keeps the environment's specular light, which nothing occludes in the traced view.
float3 above(float3 r, float3 normal) {
    float below = dot(r, normal);
    return below > 0.0 ? r : normalize(r + normal * (0.001 - 2.0 * below));
}

// The reflection of the pixel of the half-size target whose centre is `clip`, counted from the top left.
float4 trace_at(float2 clip) {
    int2 extent = depth_size();
    int half_height = (extent.y + 1) / 2;
    int2 pixel = int2(int(clip.x), half_height - 1 - int(clip.y)) * 2;
    float4 surface = g_surface.Load(int3(flip_row(pixel), 0));
    float kind = surface.b * 255.0;
    float roughness = surface.r;
    float depth = depth_at(pixel);
    if (kind < 0.5 || kind > 4.5 || depth >= 1.0 || roughness > ssr.params.x) return float4(0.0);
    float3 n = view_normal_at(pixel);
    float3 p = view_position(ssr.inverse_projection, (float2(pixel) + 0.5) * ssr.sizes.xy, depth);
    float3 incident = normalize(p);
    float2 frag_pos = float2(clip.x, float(half_height) - clip.y);
    HitContext context = hit_context(uint2(clip));
    // A lobe too wide to show the shape of a leaf meets the thinned copies of the masked meshes, which have none.
    if (roughness >= THINNED_ROUGHNESS) {
        context.seen = THINNED_SEEN;
        context.casts = THINNED_CASTS;
    }
    float3 r = above(sample_reflection(incident, n, roughness, frag_pos, ssr.params.z), n);

    // A ray below the triangle itself, which a normal map's tilt can ask for, would start inside the surface.
    float3 flat_normal = resolved_normal(ssr.inverse_projection, ssr.sizes.xy, pixel, p, n);
    r = above(r, flat_normal);
    // The surface is found from the depth buffer, whose precision falls with distance, so the ray starts further off it there.
    float3 start = p + flat_normal * max(ray_view.reach.x, 0.001 * -p.z);
    RayDesc ray;
    ray.Origin = mul(ray_view.eye_to_world, float4(start, 1.0)).xyz;
    ray.Direction = normalize(mul(ray_view.eye_to_world, float4(r, 0.0)).xyz);
    ray.TMin = 0.0;
    ray.TMax = ray_view.reach.z;
    RayQuery<ALPHA_RAY_FLAGS> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, context.seen, ray);
    proceed_masked(query, ALPHA_BUDGET_SECONDARY);
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) {
        // A ray that leaves the scene brings the sky in its own direction.  The surface's environment light, which is the
        // sky averaged over the whole lobe, includes the directions the scene blocks.
        clear_zone();
        float3 sky = env_radiance(ray.Direction, 0.0);
        if (ibl_mode() > 0.5) sky *= frame.ibl.z;
        return float4(limited_sample(sky * frame.display.x, 12.0), 1.0);
    }

    float distance = query.CommittedRayT();
    float3 position = ray.Origin + ray.Direction * distance;

    float3 radiance;
    float3 side = side_met(committed_record(query), query.CommittedPrimitiveIndex(), query.CommittedObjectToWorld3x4(), ray.Direction);
    if (!drawn_before(position, side, radiance)) {
        Hit hit = build_hit(committed_record(query), query.CommittedPrimitiveIndex(), query.CommittedTriangleBarycentrics(),
                            query.CommittedObjectToWorld3x4(), query.CommittedWorldToObject3x4(), ray.Direction);
        // The footprint widens with the distance from the camera, by the angle of a pixel and by the lobe of the roughness.
        float width = (-p.z + distance) * ray_view.reach.w + distance * roughness * roughness;
        float4 held = float4(0.0);
        if (gi_view.dims.x > 0.5) {
            lookup_first = gi_view.window.xyz;
            lookup_usable = true;
            lookup_marks = true;
            // The probes are read a little off the hit.  Where that point is behind the surface that reflects, as under the floor is for the
            // underside of a sofa, and the hit has no room about it, the probe is to be one in sight of the hit itself.  A hit with
            // room, as inside a hubcap, keeps the probes in sight of the point they are read at.
            float3 lifted = position + hit.normal * (0.3 * gi_view.params.z);
            bool behind = dot(lifted - ray.Origin, mul(ray_view.eye_to_world, float4(flat_normal, 0.0)).xyz) < 0.0;
            bool enclosed = behind && !has_room(position, hit.normal);
            held = cache_irradiance(lifted, hit.normal, true, enclosed ? position + hit.normal * ray_view.reach.x : lifted);
        }
        if (held.a > 0.5) context.ambient_share = 0.0;
        // A hit no probe is in sight of takes the environment where it has room about it, as inside a hubcap, and none where it has not, as
        // under a sofa.
        if (held.a < 0.0 && !has_room(position, hit.normal)) context.ambient_share = 0.0;
        // A hit in stored light mirrors the sky where it can see it and that light where it cannot, as metal within a hubcap does.
        context.sights = context.ambient_share < 1.0;
        if (held.a > 0.5) context.surroundings = held.rgb;
        float3 diffuse;
        radiance = shade_hit(hit, position, ray.Direction, width, context, diffuse);
        if (held.a > 0.5) radiance += diffuse * held.rgb;
    }
    radiance = limited_sample(radiance, 12.0);
    return float4(radiance, 1.0);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void trace_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(reflected, id.xy)) return;
    reflected[id.xy] = trace_at(texel_centre(id.xy));
}

// Whether the pixel of the half-size target at `texel` (counted from the top left) traces this frame, in a checkerboard that swaps each frame.
bool checkerboard_traces(int2 texel) {
    return ((uint(texel.x) + uint(texel.y) + uint(ssr.params.z)) & 1u) == 0u;
}

// The pixels the checkerboard traces this frame, those of a row of the half-size target side by side, so that every lane of a wave traces.
float4 compact_trace_at(float2 clip) {
    int2 texel = int2(clip);
    int x = 2 * texel.x + int((uint(texel.y) + uint(ssr.params.z)) & 1u);
    if (x >= (depth_size().x + 1) / 2) return float4(0.0);
    return trace_at(float2(float(x) + 0.5, clip.y));
}

[shader("compute")]
[numthreads(8, 8, 1)]
void compact_trace_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(reflected, id.xy)) return;
    reflected[id.xy] = compact_trace_at(texel_centre(id.xy));
}

// The half-size target from what compact_trace_compute traced, -1 in alpha where the frame traces nothing.
[shader("compute")]
[numthreads(8, 8, 1)]
void expand_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(reflected, id.xy)) return;
    int2 texel = int2(id.xy);
    reflected[id.xy] = checkerboard_traces(texel) ? compact.Load(int3(texel.x / 2, texel.y, 0)) : float4(0.0, 0.0, 0.0, -1.0);
}
