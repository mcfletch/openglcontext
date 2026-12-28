// What a ray against the frame's ray scene meets, and the light it sends back (passes/device/rayrecords.py): the hit's material
// and vertices, the shading of a hit from the frame's lights and environment, and the colour the frame before gave the hit
// where it was on the screen.  Shared by rt_reflect.slang and water.slang.
//
// The module that includes this declares, before it, `ssr` (_ssr.slang), `previous_colour`, `previous_depth` and `linear_sampler`
// that `drawn_before` reads, and the includes and constants of rt_reflect.slang up to `_visible_normal.slang`; it declares group 2
// of the pipeline in the layout of rayreflections._LAYOUT, which this file names the bindings of.
#ifndef OGLC_RT_SCENE_HIT
#define OGLC_RT_SCENE_HIT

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

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
[[vk::binding(1, 2)]] ConstantBuffer<RayView> ray_view;
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;
// The hit records, vertices, indices and textures, bindings 3 to 7, and the sampler that reads the textures (_ray_alpha.slang).
#define RAY_ALPHA_GROUP 2
#define RAY_ALPHA_BASE 3
[[vk::binding(8, 2)]] TextureCubeArray<float4> irradiance_map;
[[vk::binding(9, 2)]] TextureCubeArray<float4> prefilter_map;
[[vk::binding(10, 2)]] SamplerState environment_sampler;
[[vk::binding(11, 2)]] StructuredBuffer<ZoneState> zone_states;
// The frame's lights, this view's from `frame.light_info.x`.
[[vk::binding(12, 2)]] StructuredBuffer<Light> light_list;

#include "_environment.slang"
#include "_ray_shadow.slang"

// The rays' masks (rayrecords.CASTS, SEEN), and the masks the shadow rays of a hit and the rays that find it are traced with: a module whose rays are
// samples of an estimate uses THINNED_CASTS and THINNED_SEEN (_ray_alpha.slang).
static const uint CASTS = 1u;
static const uint SEEN = 2u;

// What the shading of a hit depends on besides the hit: the pixel whose ray this is, which the choice among the hit's lights is made for, the masks
// the shadow rays of the hit and the rays that find it are traced with, how much of the environment's light reaches the surface, which a caller
// that knows the surface to be enclosed lowers, the share of its emission that is counted as the light it gives (0 where lamps give it, since
// they light what is near it directly), and whether the lights with a sampled shadow (Light.spot.z) trace a shadow ray at the hit, as the
// reference trace's do; elsewhere they light it whole.  Where `sights` is set the environment's light that the surface mirrors does not
// depend on `ambient_share`: a ray along the mirror direction says whether the sky is there, and `surroundings`, the light about the
// surface times the exposure, is mirrored where it is not.
struct HitContext {
    uint2 pixel;
    uint casts;
    uint seen;
    float ambient_share;
    float emitted_share;
    bool shadow_sampled;
    bool sights;
    float3 surroundings;
};

// The context of a ray of `pixel` that meets the placements every ray meets, with the whole environment and emission counted.
HitContext hit_context(uint2 pixel) {
    HitContext context;
    context.pixel = pixel;
    context.casts = CASTS;
    context.seen = SEEN;
    context.ambient_share = 1.0;
    context.emitted_share = 1.0;
    context.shadow_sampled = false;
    context.sights = false;
    context.surroundings = float3(0.0);
    return context;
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

// Whether nothing that casts a shadow, of the placements `casts` selects, is between `origin` and a light `distance` away along `toward`, in the world.
bool lit_from(float3 origin, float3 toward, float distance, uint casts) {
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = toward;
    ray.TMin = 0.0;
    ray.TMax = max(distance, 0.0);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | ALPHA_RAY_FLAGS> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, casts, ray);
    proceed_masked(query);
    return query.CommittedStatus() == COMMITTED_NOTHING;
}

// The same for the shadow rays that every ray meets.
bool lit_from(float3 origin, float3 toward, float distance) {
    return lit_from(origin, toward, distance, CASTS);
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
    // the share of the light on the far side of the surface that passes through it, in each colour channel (diffuse transmission)
    float3 transmit;
    // the pixel whose ray this is, the mask the shadow rays of the point are traced with, and whether a light with a sampled shadow traces one (HitContext)
    uint2 pixel;
    uint casts;
    bool shadow_sampled;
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

// The light of one lamp as it arrives at a surface: the direction to it, the cosine to that direction and the share of its radiance left by
// distance, cone and shadow, 0 for none; `through` where it arrives on the far side of a surface that lets it through.
struct Arriving {
    float3 l;
    float n_dot_l;
    float attenuation;
    bool through;
};

// What arrives of light `index` at a surface of normal `n` at `position`, `eye` in eye space.  `scope` has a bit for each light that does not light
// the surface, `translucent` whether it lets light through, `sampled` whether a light with no ray of its own is tested for its shadow too, and
// `casts` the mask of the shadow ray.
Arriving light_arriving(Light light, uint index, float3 position, float3 eye, float3 n, uint scope, bool translucent, bool sampled, uint casts) {
    Arriving found;
    found.l = float3(0.0);
    found.n_dot_l = 0.0;
    found.attenuation = 0.0;
    found.through = false;
    int kind = int(light.kind.x + 0.5);
    if (kind == 0 || (index < 16u && (scope & (1u << index)) != 0u)) return found;
    float3 toward_eye;
    float attenuation = light_attenuation(light, eye, toward_eye);
    found.l = normalize(mul(ray_view.eye_to_world, float4(toward_eye, 0.0)).xyz);
    found.n_dot_l = dot(n, found.l);
    // A surface that lets light through is lit from its far side as well, by the light that passes through it.
    found.through = found.n_dot_l < 0.0 && translucent;
    if (found.through) found.n_dot_l = -found.n_dot_l;
    if (attenuation <= 0.0 || found.n_dot_l <= 0.0) return found;
    bool own_ray = index < 32u && (ray_view.casting.x & (1u << index)) != 0u;
    if (own_ray || (sampled && light.spot.z > 0.5)) {
        float distance = kind == 1 ? ray_view.reach.y : length(light.position.xyz - eye) - 2.0 * ray_view.reach.x;
        if (!lit_from(position + (found.through ? -n : n) * ray_view.reach.x, found.l, distance, light_casts(light, casts))) return found;
    }
    found.attenuation = attenuation;
    return found;
}

// What light `index` gives the point, its own ray tested where it has one or is sampled.
float3 light_term(Light light, uint index, LitPoint p) {
    // A sampled light lights a hit whole unless the point asks for its shadow: the shadow is a ray more for each hit, and the shape of a reflected
    // light's shadow does not show.
    Arriving found = light_arriving(light, index, p.position, p.eye, p.n, p.scope, any(p.transmit > float3(0.0)), p.shadow_sampled, p.casts);
    if (found.attenuation <= 0.0) return float3(0.0);
    float3 l = found.l;
    float n_dot_l = found.n_dot_l;
    float attenuation = found.attenuation;
    if (found.through) return p.transmit * INV_PI * light.color.rgb * light.kind.y * attenuation * n_dot_l;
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
    if (any(p.transmit > float3(0.0))) n_dot_l = abs(n_dot_l);
    if (attenuation <= 0.0 || n_dot_l <= 0.0) return 0.0;
    return dot(light.color.rgb, float3(0.3, 0.59, 0.11)) * light.kind.y * attenuation * n_dot_l;
}

#ifdef HIT_LIGHT_GRID
#include "_light_grid.slang"
// The grid of the view's lights (light_grid.slang), where HIT_LIGHT_GRID is defined by the module that includes this.
[[vk::binding(13, 2)]] StructuredBuffer<uint> light_grid;
#endif

// The pixel of the water pass's thread, which `shade_hit` without a context takes for the pixel whose ray this is.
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

// Light `index` offered to the choice among the lights of the point.
void offer_hit_light(inout LightSelection selection, uint index, LitPoint p, float3 n_eye) {
    offer_to_selection(selection, index, light_weight(light_list[frame.light_info.x + index], index, p, n_eye));
}

// The lights that can reach the point, offered in the order of the light buffer: those of its cell of the view's light grid where there is one,
// and otherwise all `count`.  A light the grid leaves out of a cell weighs nothing there, so the choice is the same either way.
void offer_hit_lights(inout LightSelection selection, uint count, LitPoint p, float3 n_eye) {
#ifdef HIT_LIGHT_GRID
    uint words = light_grid[GRID_WORDS];
    if (words != 0u) {
        float3 origin = asfloat(uint3(light_grid[GRID_ORIGIN], light_grid[GRID_ORIGIN + 1u], light_grid[GRID_ORIGIN + 2u]));
        float3 scale = asfloat(uint3(light_grid[GRID_SCALE], light_grid[GRID_SCALE + 1u], light_grid[GRID_SCALE + 2u]));
        int3 dims = int3(int(light_grid[GRID_DIMS]), int(light_grid[GRID_DIMS + 1u]), int(light_grid[GRID_DIMS + 2u]));
        int3 at = clamp(int3(floor((p.eye - origin) * scale)), int3(0), dims - int3(1));
        uint first = GRID_HEADER + uint((at.z * dims.y + at.y) * dims.x + at.x) * words;
        // The threads that are here together step through the lights of all their cells and each takes its own cell's, so that a light is read
        // through an address they share.
        for (uint word = 0u; word < words; word++) {
            uint mine = light_grid[first + word];
            for (uint bits = WaveActiveBitOr(mine); bits != 0u; bits &= bits - 1u) {
                uint bit = firstbitlow(bits);
                if ((mine & (1u << bit)) != 0u) offer_hit_light(selection, word * 32u + bit, p, n_eye);
            }
        }
        return;
    }
#endif
    for (uint i = 0u; i < count; i++) offer_hit_light(selection, i, p, n_eye);
}

// The point lit by the strongest SELECT_TOP of the `count` lights and SELECT_PICKS chosen among the rest by their weights, each standing for its
// share of the rest (_light_select.slang): where the lights that matter are few the sum is the lights' own, and where they are many it is
// a sample of them whose error the filter and the frames average out.
float3 sampled_light_terms(uint count, LitPoint p) {
    float3 n_eye = normalize(mul(ray_view.world_to_eye, float4(p.n, 0.0)).xyz);
    LightSelection selection = begin_selection(p.pixel, ray_view.casting.y);
    offer_hit_lights(selection, count, p, n_eye);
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

// The share of the light on the far side of the surface its record describes that passes through it, in each colour channel (diffuse transmission):
// the factor is the top byte of the record's maps.w and the tint the three below it (rayrecords.transmission_word).
float3 hit_transmission(HitRecord record) {
    uint passes = record.maps.w;
    return float3(float((passes >> 16u) & 255u), float((passes >> 8u) & 255u), float(passes & 255u)) * (float(passes >> 24u) / (255.0 * 255.0));
}

// The least reflectance of a surface for which a ray looks for the sky it mirrors (HitContext.sights); one that reflects less mirrors its surroundings.
static const float SIGHTED_REFLECTANCE = 0.1;

// The light the surface met at `position` sends back along `-direction`, a world ray whose footprint is `width` wide there.  `diffuse` is left as the
// surface's diffuse colour, which the light the surface receives from others multiplies, and none for a surface that is unlit.
float3 shade_hit(Hit hit, float3 position, float3 direction, float width, HitContext context, out float3 diffuse) {
    HitRecord record = hit.record;
    diffuse = float3(0.0);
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
    diffuse = albedo * (1.0 - metallic);
    float3 f0 = lerp(float3(0.04), albedo, metallic);
    float2 table = env_brdf_approx(n_dot_v, roughness);
    // The environment as the surface's own draw reads it: its zones, and whether the environment light reaches it.
    environment_scoped_out = record.surface.w > 0.5;
    zone_slot = record.geometry.z;
    if (zone_slot > 0u) zone_shares(position, frame.ibl.x > 1.5);
    float3 leaving = reflect(direction, n);
    float3 reflectance = f0 * table.x + float3(table.y);
    float3 mirrored = env_radiance(leaving, roughness) * lerp(frame.ibl.z, 1.0, metallic);
    if (context.sights) {
        bool open = max(reflectance.x, max(reflectance.y, reflectance.z)) > SIGHTED_REFLECTANCE && dot(leaving, hit.flat_normal) > 0.0
                    && lit_from(position + hit.flat_normal * ray_view.reach.x, leaving, ray_view.reach.z, context.seen);
        if (!open) mirrored = context.surroundings / max(exposure, 1e-6);
    } else {
        mirrored = mirrored * context.ambient_share;
    }
    float3 colour = emitted * context.emitted_share + context.ambient_share * env_irradiance(n) * albedo * (1.0 - metallic) + mirrored * reflectance;

    // The frame's lights are in eye space, so the surface is taken there to be lit.
    float3 eye = mul(ray_view.world_to_eye, float4(position, 1.0)).xyz;
    LitPoint lit = { position, eye, n, v, albedo, f0, metallic, roughness, n_dot_v, record.geometry.w, hit_transmission(record), context.pixel, context.casts, context.shadow_sampled };
    uint count = uint(frame.display.w + 0.5);
    if (count <= EXACT_LIGHTS) {
        for (uint i = 0u; i < count; i++) colour = colour + light_term(light_list[frame.light_info.x + i], i, lit);
    } else {
        colour = colour + sampled_light_terms(count, lit);
    }
    // The next surface to be shaded sets its own zones, and the pixel's environment is read as no zone's.
    clear_zone();
    return colour * exposure;
}

// The same for a ray of the pixel `hit_pixel`, which every ray meets the placements of and which counts all the environment and the emission.
float3 shade_hit(Hit hit, float3 position, float3 direction, float width) {
    float3 diffuse;
    return shade_hit(hit, position, direction, width, hit_context(hit_pixel), diffuse);
}

// The cosine of the angle from the line of sight past which a side is seen too nearly edge on to take its colour from the screen (76 degrees).
static const float LEAST_FACING = 0.25;

// The world normal of the triangle `primitive` of the record `instance`, placed by `placed`, on the side a ray along `direction` met.
float3 side_met(uint instance, uint primitive, float3x4 placed, float3 direction) {
    HitRecord record = records[instance];
    uint first = record.geometry.y + 3u * primitive;
    float3 a = hit_vertex_at(record.geometry.x + hit_indices[first]).position;
    float3 b = hit_vertex_at(record.geometry.x + hit_indices[first + 1u]).position;
    float3 c = hit_vertex_at(record.geometry.x + hit_indices[first + 2u]).position;
    float3 n = normalize(cross(mul(placed, float4(b - a, 0.0)), mul(placed, float4(c - a, 0.0))));
    return dot(n, direction) > 0.0 ? -n : n;
}

// The colour the frame before gave the world point `position`, where that point was on the screen and is what was there.  `side` is the
// world normal of the side of the surface asked about: the screen has no colour for a side that faces away from the eye, however near
// behind the side it shows.
bool drawn_before(float3 position, float3 side, out float3 colour) {
    colour = float3(0.0);
    if (ssr.history.x < 0.5) return false;
    float3 eye = mul(ray_view.world_to_eye, float4(position, 1.0)).xyz;
    float4 before = mul(ssr.eye_to_previous, float4(eye, 1.0));
    if (before.w <= 0.0) return false;
    float3 ndc = before.xyz / before.w;
    float2 previous_uv = ndc.xy * 0.5 + 0.5;
    if (any(previous_uv < float2(0.0)) || any(previous_uv > float2(1.0))) return false;
    // Toward the near plane along the line of sight, which a perspective and an orthographic camera both have.
    float3 toward_eye = view_position(ssr.inverse_projection, previous_uv, 0.0) - eye;
    // A side seen nearly edge on covers a sliver of the screen, and the colour read there is that of what lies beside it.
    if (dot(mul(ray_view.world_to_eye, float4(side, 0.0)).xyz, normalize(toward_eye)) <= LEAST_FACING) return false;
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


// What the ray query met, in the world: the record `instance` (committed_record), triangle `primitive` and barycentric
// coordinates `weights`, with the matrices of the placement, for a ray along `direction`.  The normals face the ray.
Hit build_hit(uint instance, uint primitive, float2 weights, float3x4 placed, float3x4 unplaced, float3 direction) {
    Hit hit;
    hit.record = records[instance];
    uint first = hit.record.geometry.y + 3u * primitive;
    HitVertex a = hit_vertex_at(hit.record.geometry.x + hit_indices[first]);
    HitVertex b = hit_vertex_at(hit.record.geometry.x + hit_indices[first + 1u]);
    HitVertex c = hit_vertex_at(hit.record.geometry.x + hit_indices[first + 2u]);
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

// What a ray query committed to: the hit record, the triangle and the barycentric coordinates of the hit with the matrices of the placement,
// how far along the ray it is and where in the world.  A hit whose colour the frame before gives (drawn_before) needs no more; build_hit
// reads the rest for a hit that is shaded.
struct Committed {
    uint instance;
    uint primitive;
    float2 weights;
    float3x4 placed;
    float3x4 unplaced;
    float distance;
    float3 position;
};

// The hit `met` of a ray along `direction`, as build_hit makes it.
Hit build_hit(Committed met, float3 direction) {
    return build_hit(met.instance, met.primitive, met.weights, met.placed, met.unplaced, direction);
}

// The nearest surface of the placements `mask` selects that `ray` meets, as `met`.
bool trace_hit(RayDesc ray, uint mask, out Committed met) {
    met = (Committed)0;
    RayQuery<ALPHA_RAY_FLAGS> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, mask, ray);
    proceed_masked(query, ALPHA_BUDGET_SECONDARY);
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return false;
    met.instance = committed_record(query);
    met.primitive = query.CommittedPrimitiveIndex();
    met.weights = query.CommittedTriangleBarycentrics();
    met.placed = query.CommittedObjectToWorld3x4();
    met.unplaced = query.CommittedWorldToObject3x4();
    met.distance = query.CommittedRayT();
    met.position = ray.Origin + ray.Direction * met.distance;
    return true;
}

#endif
