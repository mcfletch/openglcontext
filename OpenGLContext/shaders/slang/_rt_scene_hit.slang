// What a ray against the frame's ray scene meets, and the light it sends back (passes/webgpurays.py): the hit's material
// and vertices, the shading of a hit from the frame's lights and environment, and the colour the frame before gave the hit
// where it was on the screen.  Shared by rt_reflect.slang and water.slang.
//
// The module that includes this declares, before it, `ssr` (_ssr.slang), `previous_colour`, `previous_depth` and `linear_sampler`
// that `drawn_before` reads, and the includes and constants of rt_reflect.slang up to `_visible_normal.slang`; it declares group 2
// of the pipeline in the layout of webgpurayreflections._LAYOUT, which this file names the bindings of.
#ifndef OGLC_RT_SCENE_HIT
#define OGLC_RT_SCENE_HIT

#define HIT_TEXTURES 1024

#include "_weather.slang"

// The camera of the rays, and how far they go.
struct RayView {
    float4x4 world_to_eye;
    float4x4 eye_to_world;
    // x: the lights that cast a traced shadow of their own, a bit each, y: the frame's number
    uint4 casting;
    // x: how far a ray starts off a surface, y: how far a ray toward a directional light goes, z: how far a reflected
    // ray goes, all in world units, w: the angle a traced pixel covers, in radians
    float4 reach;
};

// The material and vertices of what a ray met, by the data of its placement (passes/webgpurays.py).
struct HitRecord {
    // rgb: the base colour factor, linear, w: 1 for a material the weather does not wet
    float4 base;
    // rgb: the emissive colour at its strength, w: metallic
    float4 emissive;
    // x: roughness, y: 1 for an unlit surface, z: 1 with vertex colours, w: 1 outside the scope of the environment light
    float4 surface;
    // the table's place plus one of the base colour, metallic-roughness and emissive maps, 0 for none
    uint4 maps;
    // x: the record's first vertex in `hit_vertices`, y: its first index in `hit_indices`, z: the zones that reach
    // the surface, their place in `zone_states`, w: the lights that do not light it, a bit each
    uint4 geometry;
    // the coordinate set each map reads, in the order of `maps`
    uint4 sets;
    // two rows a map, each (a, b, c) applied to (s, t, 1)
    float4 rows[6];
};

// A vertex of `hit_vertices`: position, normal, first coordinates, colour, second coordinates.
static const uint VERTEX_FLOATS = 14u;

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
[[vk::binding(1, 2)]] ConstantBuffer<RayView> ray_view;
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;
[[vk::binding(3, 2)]] StructuredBuffer<HitRecord> records;
[[vk::binding(4, 2)]] StructuredBuffer<float> hit_vertices;
[[vk::binding(5, 2)]] StructuredBuffer<uint> hit_indices;
[[vk::binding(6, 2)]] Texture2D<float4> hit_textures[HIT_TEXTURES];
[[vk::binding(7, 2)]] SamplerState hit_sampler;
[[vk::binding(8, 2)]] TextureCubeArray<float4> irradiance_map;
[[vk::binding(9, 2)]] TextureCubeArray<float4> prefilter_map;
[[vk::binding(10, 2)]] SamplerState environment_sampler;
[[vk::binding(11, 2)]] StructuredBuffer<ZoneState> zone_states;
// The frame's lights, this view's from `frame.light_info.x`.
[[vk::binding(12, 2)]] StructuredBuffer<Light> light_list;

#include "_environment.slang"
#include "_ray_shadow.slang"

// The rays' masks (webgpurays.CASTS, SEEN).
static const uint CASTS = 1u;
static const uint SEEN = 2u;

struct Vertex {
    float3 position;
    float3 normal;
    float2 uv0;
    float4 colour;
    float2 uv1;
};

float3 floats3(uint at) {
    return float3(hit_vertices[at], hit_vertices[at + 1u], hit_vertices[at + 2u]);
}

Vertex vertex_at(uint number) {
    uint at = number * VERTEX_FLOATS;
    Vertex found;
    found.position = floats3(at);
    found.normal = floats3(at + 3u);
    found.uv0 = float2(hit_vertices[at + 6u], hit_vertices[at + 7u]);
    found.colour = float4(floats3(at + 8u), hit_vertices[at + 11u]);
    found.uv1 = float2(hit_vertices[at + 12u], hit_vertices[at + 13u]);
    return found;
}

// What a ray met, in the world.
struct Hit {
    HitRecord record;
    float3 normal;
    // the triangle's own normal, toward the ray's origin
    float3 flat_normal;
    float2 uv0;
    float2 uv1;
    float4 colour;
    // half the logarithm of the texture area a unit of the triangle's world area covers, for a texture of one texel
    float density;
};

float2 map_uv(Hit hit, uint map) {
    float2 at = hit.record.sets[map] == 1u ? hit.uv1 : hit.uv0;
    float3 st = float3(at, 1.0);
    return float2(dot(hit.record.rows[2u * map].xyz, st), dot(hit.record.rows[2u * map + 1u].xyz, st));
}

// The texel of map `map` at the hit, at the level a footprint of `width` world units across reads; white where the
// material has no such map.
float4 map_texel(Hit hit, uint map, float width) {
    uint held = hit.record.maps[map];
    if (held == 0u) return float4(1.0);
    uint slot = NonUniformResourceIndex(held - 1u);
    uint w, h, levels;
    hit_textures[slot].GetDimensions(0, w, h, levels);
    float level = hit.density + 0.5 * log2(float(w) * float(h)) + log2(max(width, 1e-6));
    return hit_textures[slot].SampleLevel(hit_sampler, map_uv(hit, map), clamp(level, 0.0, float(levels - 1u)));
}

float3 linear_texel(float3 texel) {
    return frame.display.z > 0.5 ? srgb_to_linear(texel) : texel;
}

// Whether nothing that casts a shadow is between `origin` and a light `distance` away along `toward`, in the world.
bool lit_from(float3 origin, float3 toward, float distance) {
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = toward;
    ray.TMin = 0.0;
    ray.TMax = max(distance, 0.0);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, CASTS, ray);
    query.Proceed();
    return query.CommittedStatus() == COMMITTED_NOTHING;
}

// A surface point a hit's lights are summed over.
struct LitPoint {
    float3 position;
    float3 eye;
    float3 n;
    float3 v;
    float3 albedo;
    float3 f0;
    float metallic;
    float roughness;
    float n_dot_v;
    uint scope;
};

// A hit with at most this many lights is lit by all of them; one with more by a selection of them (sampled_light_terms).
static const uint EXACT_LIGHTS = 8u;
// The lights a hit shades as they are and the lights chosen among the rest; the module that includes this may define them first.
#ifndef SELECT_TOP
#define SELECT_TOP 4
#endif
#ifndef SELECT_PICKS
#define SELECT_PICKS 4
#endif
#include "_light_select.slang"

// What light `index` gives the point, its own ray tested where it has one or is sampled.
float3 light_term(Light light, uint index, LitPoint p) {
    int kind = int(light.kind.x + 0.5);
    if (kind == 0 || (index < 16u && (p.scope & (1u << index)) != 0u)) return float3(0.0);
    float3 toward_eye;
    float attenuation = light_attenuation(light, p.eye, toward_eye);
    float3 l = normalize(mul(ray_view.eye_to_world, float4(toward_eye, 0.0)).xyz);
    float n_dot_l = dot(p.n, l);
    if (attenuation <= 0.0 || n_dot_l <= 0.0) return float3(0.0);
    bool own_ray = index < 32u && (ray_view.casting.x & (1u << index)) != 0u;
    if (own_ray || light.spot.z > 0.5) {
        float distance = kind == 1 ? ray_view.reach.y : length(light.position.xyz - p.eye) - SOURCE_CLEARANCE * light.spot.w - 2.0 * ray_view.reach.x;
        if (!lit_from(p.position + p.n * ray_view.reach.x, l, distance)) return float3(0.0);
    }
    float3 h = normalize(l + p.v);
    float alpha = p.roughness * p.roughness;
    float3 f = f_schlick(max(dot(p.v, h), 0.0), p.f0, 1.0);
    float3 specular = d_ggx(max(dot(p.n, h), 0.0), alpha) * v_smith_ggx_correlated(p.n_dot_v, n_dot_l, alpha) * f;
    float3 diffuse = (float3(1.0) - f) * (1.0 - p.metallic) * p.albedo * INV_PI;
    return (diffuse + specular) * light.color.rgb * light.kind.y * attenuation * n_dot_l;
}

// How strongly light `index` lights the point, ignoring its shadow and the surface's response: what the choice among the lights weighs them by.
// `n_eye` is the point's normal in eye space, where the lights are.
float light_weight(Light light, uint index, LitPoint p, float3 n_eye) {
    int kind = int(light.kind.x + 0.5);
    if (kind == 0 || (index < 16u && (p.scope & (1u << index)) != 0u)) return 0.0;
    float3 toward_eye;
    float attenuation = light_attenuation(light, p.eye, toward_eye);
    float n_dot_l = dot(n_eye, toward_eye);
    if (attenuation <= 0.0 || n_dot_l <= 0.0) return 0.0;
    return dot(light.color.rgb, float3(0.3, 0.59, 0.11)) * light.kind.y * attenuation * n_dot_l;
}

// The pixel whose ray this is, which the lights of a hit are chosen for.
static uint2 hit_pixel = uint2(0u, 0u);

// A traced sample made fit to accumulate: one that is not a number is none, and one past what a half float of the frame's colour holds
// is as much as that.  Clamping the brightness of an infinite sample alone would scale it by nothing and make it not a number.  A sample
// brighter than `limit` is then scaled to it, so that a firefly does not compound through the frame to frame loop.
float3 limited_sample(float3 radiance, float limit) {
    radiance = select(isnan(radiance), float3(0.0), radiance);
    radiance = clamp(radiance, float3(0.0), float3(65000.0));
    float luminance = dot(radiance, float3(0.2126, 0.7152, 0.0722));
    return radiance * min(1.0, limit / max(luminance, 1e-4));
}

// How much of the environment's light reaches the surface being shaded, which a caller that knows the surface to be enclosed lowers.
static float ambient_share = 1.0;

// The share of a surface's emission that `shade_hit` counts as the light it gives: 0 where lamps give it, since they light what is near it directly.
static float emitted_share = 1.0;

// What `shade_hit` leaves of the surface it shaded: its diffuse colour, which the light the surface receives from others multiplies.
static float3 hit_diffuse = float3(0.0);

// The point lit by the strongest SELECT_TOP of the `count` lights and SELECT_PICKS chosen among the rest by their weights, each standing for its
// share of the rest (_light_select.slang): where the lights that matter are few the sum is the lights' own, and where they are many it is
// a sample of them whose error the filter and the frames average out.
float3 sampled_light_terms(uint count, LitPoint p) {
    float3 n_eye = normalize(mul(ray_view.world_to_eye, float4(p.n, 0.0)).xyz);
    LightSelection selection = begin_selection(hit_pixel, ray_view.casting.y);
    for (uint i = 0u; i < count; i++) offer_to_selection(selection, i, light_weight(light_list[frame.light_info.x + i], i, p, n_eye));
    // The chosen lights stand for the rest, which is a small part of the light where a few lights dominate: a chosen light is then lit with
    // the chance that the rest is of the whole and its share is raised to match, so that the expected light is the same.
    float keep = selection.total > 0.0 ? min(4.0 * selection.rest / selection.total, 1.0) : 1.0;
    float3 sum = float3(0.0);
    for (uint slot = 0u; slot < uint(SELECT_TOP + SELECT_PICKS); slot++) {
        float share;
        uint i = selected_light(selection, slot, share);
        if (share <= 0.0) continue;
        if (slot >= uint(SELECT_TOP)) {
            if (pick_noise(selection.seed, i, 31u + slot) >= keep) continue;
            share /= keep;
        }
        sum += light_term(light_list[frame.light_info.x + i], i, p) * share;
    }
    return sum;
}

// The light the surface met at `position` sends back along `-direction`, a world ray whose footprint is `width` wide there.
float3 shade_hit(Hit hit, float3 position, float3 direction, float width) {
    HitRecord record = hit.record;
    bool document = frame.ambient.w > 0.5;
    float exposure = frame.display.x;
    float3 albedo = record.base.rgb;
    if (record.maps.x != 0u) albedo = albedo * linear_texel(map_texel(hit, 0u, width).rgb);
    if (record.surface.z > 0.5) albedo = albedo * hit.colour.rgb;
    if (record.surface.y > 0.5) return document ? albedo * exposure : albedo;

    float metallic = record.emissive.w;
    float roughness = record.surface.x;
    if (record.maps.y != 0u) {
        float4 texel = map_texel(hit, 1u, width);
        roughness = roughness * texel.g;
        metallic = metallic * texel.b;
    }
    roughness = clamp(roughness, 0.04, 1.0);
    float3 emitted = record.emissive.rgb;
    if (record.maps.z != 0u) emitted = emitted * linear_texel(map_texel(hit, 2u, width).rgb);

    float3 n = hit.normal;
    // The weather wets what the ray meets as it wets the surfaces on screen: the colour, the roughness and, in a puddle, the normal.
    if (frame.weather[1].w > 0.5) {
        WetSurface wet = wet_surface(frame.weather[0], frame.weather[1], position, hit.flat_normal, n, albedo, roughness, metallic, record.base.w > 0.5);
        albedo = wet.albedo;
        roughness = max(wet.roughness, 0.04);
        n = wet.normal;
    }
    float3 v = -direction;
    float n_dot_v = max(dot(n, v), 1e-4);
    hit_diffuse = albedo * (1.0 - metallic);
    float3 f0 = lerp(float3(0.04), albedo, metallic);
    float2 table = env_brdf_approx(n_dot_v, roughness);
    // The environment as the surface's own draw reads it: its zones, and whether the environment light reaches it.
    environment_scoped_out = record.surface.w > 0.5;
    zone_slot = record.geometry.z;
    if (zone_slot > 0u) zone_shares(position, frame.ibl.x > 1.5);
    float3 colour = emitted * emitted_share + ambient_share * (env_irradiance(n) * albedo * (1.0 - metallic)
                    + env_radiance(reflect(direction, n), roughness) * lerp(frame.ibl.z, 1.0, metallic) * (f0 * table.x + float3(table.y)));

    // The frame's lights are in eye space, so the surface is taken there to be lit.
    float3 eye = mul(ray_view.world_to_eye, float4(position, 1.0)).xyz;
    LitPoint lit = { position, eye, n, v, albedo, f0, metallic, roughness, n_dot_v, record.geometry.w };
    uint count = uint(frame.display.w + 0.5);
    if (count <= EXACT_LIGHTS) {
        for (uint i = 0u; i < count; i++) colour = colour + light_term(light_list[frame.light_info.x + i], i, lit);
    } else {
        colour = colour + sampled_light_terms(count, lit);
    }
    return colour * exposure;
}

// The colour the frame before gave the world point `position`, where that point was on the screen and is what was there.
bool drawn_before(float3 position, out float3 colour) {
    colour = float3(0.0);
    if (ssr.history.x < 0.5) return false;
    float3 eye = mul(ray_view.world_to_eye, float4(position, 1.0)).xyz;
    float4 before = mul(ssr.eye_to_previous, float4(eye, 1.0));
    if (before.w <= 0.0) return false;
    float3 ndc = before.xyz / before.w;
    float2 previous_uv = ndc.xy * 0.5 + 0.5;
    if (any(previous_uv < float2(0.0)) || any(previous_uv > float2(1.0))) return false;
    uint width, height;
    previous_depth.GetDimensions(width, height);
    int2 extent = int2(int(width), int(height));
    // The frame before's depth is its pyramid's first level, the nearest of each 2 x 2 block, whose rows run from the bottom.
    float depth_then = previous_depth.Load(int3(clamp(int2(previous_uv * float2(extent)), int2(0), extent - int2(1)), 0)).r;
    if (depth_then >= 1.0) return false;
    float depth_there = ndc.z * 0.5 + 0.5;
    if (abs(eye_distance(min(depth_there, 0.999999)) - eye_distance(depth_then)) > ssr.params.y) return false;
    colour = previous_colour.SampleLevel(linear_sampler, float2(previous_uv.x, 1.0 - previous_uv.y), 0.0).rgb;
    return true;
}


// What the ray query met, in the world: the placement `instance` (its custom index), triangle `primitive` and barycentric
// coordinates `weights`, with the matrices of the placement, for a ray along `direction`.  The normals face the ray.
Hit build_hit(uint instance, uint primitive, float2 weights, float3x4 placed, float3x4 unplaced, float3 direction) {
    Hit hit;
    hit.record = records[instance];
    uint first = hit.record.geometry.y + 3u * primitive;
    Vertex a = vertex_at(hit.record.geometry.x + hit_indices[first]);
    Vertex b = vertex_at(hit.record.geometry.x + hit_indices[first + 1u]);
    Vertex c = vertex_at(hit.record.geometry.x + hit_indices[first + 2u]);
    float3 share = float3(1.0 - weights.x - weights.y, weights.x, weights.y);
    float3 local_normal = a.normal * share.x + b.normal * share.y + c.normal * share.z;
    // A normal is carried to the world by the transpose of the matrix that carries points from it.
    float3 world_normal = local_normal.x * unplaced[0].xyz + local_normal.y * unplaced[1].xyz + local_normal.z * unplaced[2].xyz;
    hit.normal = normalize(world_normal);
    if (dot(hit.normal, direction) > 0.0) hit.normal = -hit.normal;
    hit.uv0 = a.uv0 * share.x + b.uv0 * share.y + c.uv0 * share.z;
    hit.uv1 = a.uv1 * share.x + b.uv1 * share.y + c.uv1 * share.z;
    hit.colour = a.colour * share.x + b.colour * share.y + c.colour * share.z;
    float3 edge1 = mul(placed, float4(b.position - a.position, 0.0));
    float3 edge2 = mul(placed, float4(c.position - a.position, 0.0));
    hit.flat_normal = normalize(cross(edge1, edge2));
    if (dot(hit.flat_normal, direction) > 0.0) hit.flat_normal = -hit.flat_normal;
    float2 span1 = b.uv0 - a.uv0;
    float2 span2 = c.uv0 - a.uv0;
    hit.density = 0.5 * log2(max(abs(span1.x * span2.y - span1.y * span2.x), 1e-12) / max(length(cross(edge1, edge2)), 1e-12));
    return hit;
}

// The nearest surface of the placements `mask` selects that `ray` meets, with what the shading of it reads.  `position` is where
// the ray meets it in the world and `distance` how far along the ray.
bool trace_hit(RayDesc ray, uint mask, out Hit hit, out float3 position, out float distance) {
    hit = (Hit)0;
    position = float3(0.0);
    distance = 0.0;
    RayQuery<RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, mask, ray);
    query.Proceed();
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return false;
    distance = query.CommittedRayT();
    position = ray.Origin + ray.Direction * distance;
    hit = build_hit(query.CommittedInstanceID(), query.CommittedPrimitiveIndex(), query.CommittedTriangleBarycentrics(),
                    query.CommittedObjectToWorld3x4(), query.CommittedWorldToObject3x4(), ray.Direction);
    return true;
}

#endif
