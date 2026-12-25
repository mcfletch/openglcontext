// Diffuse global illumination traced by ray query, at half resolution (passes/webgpuraygi.py): a ray from each pixel over
// the cosine-weighted hemisphere of its normal, and the light that arrives along it.  The ray is traced against the frame's ray
// scene.  A hit that was on the screen a frame ago takes the colour it had.  Any other hit is shaded where the ray meets it: its
// emission, the frame's lights with a ray toward each that casts, and the light the irradiance cache holds for what the hit receives
// from the surfaces about it, times the hit's diffuse colour.  A ray that leaves the scene, or goes farther than the range, brings
// the environment: the pixel's light is the environment's irradiance on its surface times the share of the environment's radiance,
// weighted by direction, that the rays which left carry, so that a surface nothing covers is lit as the lit colour's environment
// term lights it.  A pixel far from the eye takes the cache's light where it is, with no ray.
//
// The cache is a grid of probes about the camera whose texels this module's other entry updates, a thread a texel of it.
// rt_gi_links.slang says which probes see their neighbours, for the lookups.  A reference trace follows each ray through
// several surface hits with no cache, for the tests the bounce light is measured against.
//
// The output is the mean radiance of the rays, times the intensity, in rgb, and 1 in alpha where a pixel was traced.
// rt_gi_resolve.slang filters and accumulates it, and ssgi_apply.slang takes the image-based diffuse light out of the lit colour
// and puts the diffuse colour times this in its place.
//
// Pixels and `uv` are counted from the bottom as _gbuffer_view.slang says; the previous frame's textures are read with
// their rows turned over.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;
[[vk::binding(3, 1)]] Texture2D<float4> pyramid;
[[vk::binding(4, 1)]] Texture2D<float4> previous_colour;
[[vk::binding(5, 1)]] Texture2D<float4> previous_depth;
[[vk::binding(6, 1)]] Texture2D<float4> cache;
[[vk::binding(7, 1)]] Texture2D<float4> links;
[[vk::binding(8, 1)]] Texture2D<float4> light_cells;
// The checkerboard's traced pixels side by side (compact_trace_compute), which expand_compute puts in their places.
[[vk::binding(9, 1)]] Texture2D<float4> compact;
[[vk::binding(10, 1)]] SamplerState linear_sampler;

#include "_screen_compute.slang"
#include "_gbuffer_view.slang"
#include "_ssr.slang"
#include "_gradient_noise.slang"
#include "_frame.slang"
#include "_geometric_normal.slang"

static const float PI = 3.14159265358979;
static const float INV_PI = 0.31830988618379;

#include "_brdf_terms.slang"
// The bounce light is averaged over the frames and the pixels about it, so a hit shades fewer lights than a reflection does.
#define SELECT_TOP 2
#define SELECT_PICKS 2
#include "_rt_scene_hit.slang"

#include "_gi_view.slang"

// What the entry run writes.
[[vk::binding(1, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> written;
// The marks the lookups of the entries that trace the pixels leave, a texel for each probe (_gi_cache.slang), which cache_compute reads.
[[vk::binding(2, 0)]] [[vk::image_format("r32f")]] RWTexture2D<float> probe_marks;
#define GI_PROBE_MARKS

// The rays each face of a probe of the cache traces a frame, over the cosine-weighted hemisphere of the face.
static const int CACHE_RAYS = 4;

// The steps of the sequence a pixel's rays follow from frame to frame.
static const float GOLDEN_X = 0.7548776662;
static const float GOLDEN_Y = 0.5698402910;

// A direction in the hemisphere of `n` with density proportional to the cosine of its angle to it, from the point `u` of the unit square.
float3 cosine_direction(float3 n, float2 u) {
    float3 up = float3(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.99) up = float3(0.0, 0.0, 1.0);
    float3 tangent = normalize(cross(up, n));
    float3 bitangent = cross(n, tangent);
    float across = sqrt(u.x);
    float turn = 2.0 * PI * u.y;
    return across * cos(turn) * tangent + across * sin(turn) * bitangent + sqrt(max(1.0 - u.x, 0.0)) * n;
}

#include "_gi_cache.slang"
#include "_half_rounding.slang"

// A surface point the bounce light shades: only what its diffuse light is made of.
struct GiPoint {
    float3 position;
    float3 eye;
    float3 n;
    float3 diffuse;
    uint scope;
    // the share of the light on the far side of the surface that passes through it, in each colour channel (diffuse transmission)
    float3 transmit;
    // the pixel whose ray this is and the mask the shadow rays of the point are traced with (HitContext)
    uint2 pixel;
    uint casts;
};

// What light `index` gives the point's diffuse surface, with a ray toward it where it casts.  A surface that lets light through is lit from its
// far side as well, by the light that passes through it, as a hit of the other rays is (light_term).
float3 gi_light_term(Light light, uint index, GiPoint p) {
    int kind = int(light.kind.x + 0.5);
    if (kind == 0 || (index < 16u && (p.scope & (1u << index)) != 0u)) return float3(0.0);
    float3 toward_eye;
    float attenuation = light_attenuation(light, p.eye, toward_eye);
    float3 l = normalize(mul(ray_view.eye_to_world, float4(toward_eye, 0.0)).xyz);
    float n_dot_l = dot(p.n, l);
    bool through = n_dot_l < 0.0 && any(p.transmit > float3(0.0));
    if (through) n_dot_l = -n_dot_l;
    if (attenuation <= 0.0 || n_dot_l <= 0.0) return float3(0.0);
    bool own_ray = index < 32u && (ray_view.casting.x & (1u << index)) != 0u;
    if (own_ray || light.spot.z > 0.5) {
        float distance = kind == 1 ? ray_view.reach.y : length(light.position.xyz - p.eye) - 2.0 * ray_view.reach.x;
        if (!lit_from(p.position + (through ? -p.n : p.n) * ray_view.reach.x, l, distance, light_casts(light, p.casts))) return float3(0.0);
    }
    return (through ? p.transmit : p.diffuse) * INV_PI * light.color.rgb * light.kind.y * attenuation * n_dot_l;
}

// How much a light that is not directional counts toward the choice among the lights for a point: its strength over the distance, with its
// range and cone left to the light's own term.
float gi_light_weight(Light light, uint index, GiPoint p) {
    if (light.kind.x < 0.5 || (index < 16u && (p.scope & (1u << index)) != 0u)) return 0.0;
    float3 toward = light.position.xyz - p.eye;
    float squared = dot(toward, toward);
    float reach = sqrt(squared);
    float3 a = light.attenuation.xyz;
    float attenuation = 1.0 / max(a.x + a.y * reach + a.z * squared, max(light.kind.w, 1e-4));
    if ((light.attenuation.w > 0.0 && reach > light.attenuation.w) || (light.kind.z > 0.0 && reach > light.kind.z)) return 0.0;
    return max(max(light.color.r, light.color.g), light.color.b) * light.kind.y * attenuation;
}

// The lights each cell of the cache's window has, in the texel of `light_cells` of the cell (lights_compute): the indices of up to
// four of the frame's lights that count most there, a directional light before any other, and -1 where there are fewer.
static const uint GI_LIGHT_SAMPLES = 1u;

// The index, in the frame's lights, that the entry `entry` of the cell `cell` of the window holds, or -1.
int cell_light(float3 cell, int entry) {
    float3 dims = gi_view.dims.xyz;
    float3 inside = clamp(cell, gi_view.window.xyz, gi_view.window.xyz + dims - 1.0);
    int3 wrapped = int3(positive_modulo(inside, dims));
    float4 held = light_cells.Load(int3(wrapped.x, wrapped.z + int(dims.z) * wrapped.y, 0));
    return int(floor(held[entry] + 0.5));
}

// The frame's lights on the point.  The lights its cell holds are the ones that count: a directional light is lit exactly, and where the
// others are few they are lit exactly too; where they are many GI_LIGHT_SAMPLES of them are chosen by systematic sampling of their weights, one
// number from 0 to 1 spread evenly among the neighbouring pixels placing the samples at equal steps along the sum, and a light that carries several
// samples is lit once for them all.
float3 gi_light_terms(uint count, GiPoint p) {
    float3 cell = floor(p.position / gi_view.params.z);
    int indices[4];
    float3 sum = float3(0.0);
    float weights[4];
    float total = 0.0;
    for (int entry = 0; entry < 4; entry++) {
        indices[entry] = cell_light(cell, entry);
        weights[entry] = 0.0;
        if (indices[entry] < 0 || uint(indices[entry]) >= count) continue;
        Light light = light_list[frame.light_info.x + uint(indices[entry])];
        if (light.kind.x > 0.5 && light.kind.x < 1.5) sum += gi_light_term(light, uint(indices[entry]), p);
        else weights[entry] = gi_light_weight(light, uint(indices[entry]), p);
        total += weights[entry];
    }
    if (total <= 0.0) return sum;
    float start = sample_noise(p.pixel, ray_view.casting.y, 0u).x;
    float step = total / float(GI_LIGHT_SAMPLES);
    float run = 0.0;
    uint placed = 0u;
    for (int entry = 0; entry < 4 && placed < GI_LIGHT_SAMPLES; entry++) {
        if (weights[entry] <= 0.0) continue;
        run += weights[entry];
        uint hits = 0u;
        while (placed < GI_LIGHT_SAMPLES && (float(placed) + start) * step <= run) {
            hits++;
            placed++;
        }
        if (hits > 0u) sum += gi_light_term(light_list[frame.light_info.x + uint(indices[entry])], uint(indices[entry]), p) * (float(hits) * step / weights[entry]);
    }
    return sum;
}

// The light the surface met at `position` sends back: its emission, which the context's `emitted_share` counts, and what the frame's lights give its
// diffuse colour, which `diffuse` is left as.  The light it receives from the surfaces about it is the cache's.
float3 gi_shade_hit(Hit hit, float3 position, float width, HitContext context, out float3 diffuse) {
    HitRecord record = hit.record;
    float exposure = frame.display.x;
    float3 albedo = record.base.rgb;
    if (record.maps.x != 0u) albedo = albedo * linear_texel(map_texel(hit, 0u, width).rgb);
    if (record.surface.z > 0.5) albedo = albedo * hit.colour.rgb;
    diffuse = float3(0.0);
    if (record.surface.y > 0.5) return frame.ambient.w > 0.5 ? albedo * exposure : albedo;
    float metallic = record.emissive.w;
    if (record.maps.y != 0u) metallic = metallic * map_texel(hit, 1u, width).b;
    float3 emitted = record.emissive.rgb;
    if (record.maps.z != 0u) emitted = emitted * linear_texel(map_texel(hit, 2u, width).rgb);
    float3 n = hit.normal;
    if (frame.weather[1].w > 0.5) {
        WetSurface wet = wet_surface(frame.weather[0], frame.weather[1], position, hit.flat_normal, n, albedo, record.surface.x, metallic, record.base.w > 0.5);
        albedo = wet.albedo;
        n = wet.normal;
    }
    diffuse = albedo * (1.0 - metallic);
    GiPoint point = { position, mul(ray_view.world_to_eye, float4(position, 1.0)).xyz, n, diffuse, record.geometry.w, hit_transmission(record), context.pixel, context.casts };
    return emitted * context.emitted_share * exposure + gi_light_terms(uint(frame.display.w + 0.5), point) * exposure;
}

// The light that arrives along the world ray of `pixel` from `origin` along `direction`, the light of what it meets: the colour the frame before
// gave it where `use_history` and it was on the screen, else what it is shaded as here (its emission, the frame's lights with a ray
// toward each that casts, and the light the cache holds for what it receives from the surfaces about it).  `escaped` says the ray met
// nothing within the range, and the light is then none: the sky's is `sky_radiance`.  The footprint a hit's textures are read at is
// `width_base` and `width_slope` a metre of the ray.  `distance` is how far the ray went and `from_back` whether it met the back of a
// surface first.
float3 radiance_along(uint2 pixel, float3 origin, float3 direction, float width_base, float width_slope, bool use_history, out float distance,
                      out bool from_back, out bool escaped) {
    distance = ssr.params.w;
    from_back = false;
    escaped = true;
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = direction;
    ray.TMin = 0.0;
    ray.TMax = ssr.params.w;
    RayQuery<ALPHA_RAY_FLAGS> query;
    // The rays are samples of an estimate that the cache and the frames average: they meet the thinned copies of the masked meshes.
    HitContext context = hit_context(pixel);
    context.seen = THINNED_SEEN;
    context.casts = THINNED_CASTS;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, context.seen, ray);
    proceed_masked(query, ALPHA_BUDGET_SECONDARY);
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return float3(0.0);
    escaped = false;
    distance = query.CommittedRayT();
    from_back = !query.CommittedTriangleFrontFace();
    float3 position = origin + direction * distance;
    float3 colour;
    // The colour a hit had on the screen holds its emission, which is not light where lamps give it: those of a shape that glows
    // as much as the lamps' threshold.
    float3 glow = records[committed_record(query)].emissive.rgb;
    bool counted = gi_view.params.w <= 0.0 || max(glow.r, max(glow.g, glow.b)) < gi_view.params.w;
    if (use_history && counted
        && drawn_before(position, side_met(committed_record(query), query.CommittedPrimitiveIndex(), query.CommittedObjectToWorld3x4(), direction), colour))
        return colour;
    Hit hit = build_hit(committed_record(query), query.CommittedPrimitiveIndex(), query.CommittedTriangleBarycentrics(),
                        query.CommittedObjectToWorld3x4(), query.CommittedWorldToObject3x4(), direction);
    context.emitted_share = counted ? 1.0 : 0.0;
    float3 diffuse;
    float3 direct = gi_shade_hit(hit, position, width_base + distance * width_slope, context, diffuse);
    // The probes are read a little off the surface, as a surface is lit a little off its own, and no farther than half way to where the ray
    // came from, measured off the surface: that space is open, and past it may be the other side of a wall.  A ray that came from
    // that near has crossed a gap narrower than the lift, and asks which probe the point can see.
    float lift = 0.3 * gi_view.params.z;
    float across = distance * abs(dot(direction, hit.normal));
    return direct + diffuse * cache_irradiance(position + hit.normal * min(lift, 0.5 * across), hit.normal, across < lift).rgb;
}

// The radiance the environment sends along the world `direction`, in the units of the lit colour: the diffuse light of a surface is its
// cosine-weighted mean over the surface's hemisphere.
float3 sky_radiance(float3 direction) {
    float3 radiance = env_radiance(direction, 0.0);
    return (ibl_mode() > 0.5 ? radiance * frame.ibl.z : radiance) * frame.display.x;
}

// The diffuse light the environment gives a surface facing the world `normal` that nothing covers: what the lit colour's ambient term is.
float3 sky_irradiance(float3 normal) {
    return env_irradiance(normal) * frame.display.x;
}

// The rays of one point and what they brought.  A ray that finds a surface brings the light of it; one that leaves brings the sky.  The
// sky's share of the light is the sky's irradiance on the surface times the fraction of the sky's radiance, weighted by the rays'
// directions, that the escaped rays carry, so that a point whose rays all leave is lit exactly as the lit colour's environment term
// lights it, with no variance, and one whose rays all meet a surface takes none of it.
struct Gathered {
    float3 surface;
    float3 sky;
    float3 sky_all;
    float count;
};

Gathered start_gathering() {
    Gathered gathered;
    gathered.surface = float3(0.0);
    gathered.sky = float3(0.0);
    gathered.sky_all = float3(0.0);
    gathered.count = 0.0;
    return gathered;
}

void gather(inout Gathered gathered, float3 world_direction, float3 light, bool escaped) {
    float3 sky = limited_sample(sky_radiance(world_direction), 32.0);
    gathered.sky_all += sky;
    if (escaped) gathered.sky += sky; else gathered.surface += limited_sample(light, 32.0);
    gathered.count += 1.0;
}

// The light, as the lit colour's ambient term has it, that the gathered rays say reaches a surface facing the world `normal`.
float3 gathered_light(Gathered gathered, float3 normal) {
    return gathered.surface / max(gathered.count, 1.0) + sky_irradiance(normal) * gathered.sky / max(gathered.sky_all, float3(1e-6));
}

uint hash_integer(uint value) {
    value = value * 747796405u + 2891336453u;
    uint word = ((value >> ((value >> 28u) + 4u)) ^ value) * 277803737u;
    return (word >> 22u) ^ word;
}

float2 hash_square(uint2 pixel, uint seed, uint salt) {
    uint a = hash_integer(pixel.x + hash_integer(pixel.y + hash_integer(seed + hash_integer(salt))));
    uint b = hash_integer(a ^ 0x9e3779b9u);
    return float2(float(a >> 8u), float(b >> 8u)) * (1.0 / 16777216.0);
}

// A path from `origin` along `direction` of up to `bounces` surface hits, each lit by the frame's lights and its emission, with the next
// ray cosine-weighted about the hit's normal, the reference the cache and the screen's light are measured against: it has no cache, no screen
// march and no history.  The light after the last hit is not counted.  `escaped` says the first ray left the scene, and the light is then
// none; the sky's light on a later segment is its radiance.
float3 path_radiance(uint2 pixel, float3 origin, float3 direction, int bounces, float width_base, float width_slope, uint seed, out bool escaped) {
    float3 weight = float3(1.0);
    float3 sum = float3(0.0);
    float travelled = 0.0;
    escaped = false;
    for (int bounce = 0; bounce <= bounces; bounce++) {
        RayDesc ray;
        ray.Origin = origin;
        ray.Direction = direction;
        ray.TMin = 0.0;
        ray.TMax = ssr.params.w;
        RayQuery<ALPHA_RAY_FLAGS> query;
        query.TraceRayInline(ray_scene, RAY_FLAG_NONE, SEEN, ray);
        proceed_masked(query, ALPHA_BUDGET_SECONDARY);
        if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) {
            if (bounce == 0) escaped = true; else sum += weight * limited_sample(sky_radiance(direction), 32.0);
            break;
        }
        float distance = query.CommittedRayT();
        travelled += distance;
        float3 position = origin + direction * distance;
        float3 glow = records[committed_record(query)].emissive.rgb;
        bool counted = gi_view.params.w <= 0.0 || max(glow.r, max(glow.g, glow.b)) < gi_view.params.w;
        Hit hit = build_hit(committed_record(query), query.CommittedPrimitiveIndex(), query.CommittedTriangleBarycentrics(),
                            query.CommittedObjectToWorld3x4(), query.CommittedWorldToObject3x4(), direction);
        HitContext context = hit_context(pixel);
        context.ambient_share = 0.0;
        context.emitted_share = counted ? 1.0 : 0.0;
        // The cache shadows the lights with a sampled shadow (gi_light_term), and the reference it is measured against does too.
        context.shadow_sampled = true;
        float3 diffuse;
        sum += weight * shade_hit(hit, position, direction, width_base + travelled * width_slope, context, diffuse);
        if (bounce == bounces) break;
        weight *= diffuse;
        float2 u = hash_square(pixel, seed, uint(bounce));
        origin = position + hit.normal * max(ray_view.reach.x, 0.001 * travelled);
        float3 next = cosine_direction(hit.normal, u);
        if (dot(next, hit.flat_normal) <= 0.0) next = reflect(next, hit.flat_normal);
        direction = next;
    }
    return sum;
}

// Whether the pixel of the half-size target at `texel` (counted from the top left) sends rays this frame: the pixels are traced in a
// checkerboard that swaps each frame, which the filter fills in, and the reference traces them all.
bool checkerboard_traces(int2 texel) {
    return gi_view.dims.w >= 0.5 || ((uint(texel.x) + uint(texel.y) + uint(ssr.params.z)) & 1u) == 0u;
}

// The light of the pixel of the half-size target whose centre is `clip`, counted from the top left: the mean of its rays where `traced`,
// the cache's where it is far from the eye, and none where it is neither.
float4 trace_at(float2 clip, bool traced) {
    int2 extent = depth_size();
    int half_height = (extent.y + 1) / 2;
    int2 pixel = int2(int(clip.x), half_height - 1 - int(clip.y)) * 2;
    float kind = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    float depth = depth_at(pixel);
    // Class 5 is a mirror, which shows its reflection alone.
    if (kind < 0.5 || kind > 4.5 || depth >= 1.0) return float4(0.0);
    float3 n = view_normal_at(pixel);
    float3 p = view_position(ssr.inverse_projection, (float2(pixel) + 0.5) * ssr.sizes.xy, depth);
    // A normal that is not a direction would send every ray of the pixel nowhere.
    if (!all(isfinite(n)) || dot(n, n) < 0.5) return float4(0.0);
    // A ray below the triangle itself, which a normal map's tilt can ask for, would start inside the surface.
    float3 flat_normal = geometric_normal(ssr.inverse_projection, ssr.sizes.xy, pixel, p, n);
    // The surface is found from the depth buffer, whose precision falls with distance, so the ray starts further off it there.
    float3 start = p + flat_normal * max(ray_view.reach.x, 0.001 * -p.z);
    float3 origin = mul(ray_view.eye_to_world, float4(start, 1.0)).xyz;
    lookup_first = gi_view.window.xyz;
    lookup_usable = true;
    lookup_marks = true;

    // A pixel far from the eye takes the light the cache holds where it is, the light of its place in the room to the cache's resolution.
    if (gi_view.dims.w < 0.5 && gi_view.far.x > 0.0 && -p.z > gi_view.far.x) {
        float3 world_normal = normalize(mul(ray_view.eye_to_world, float4(n, 0.0)).xyz);
        float3 world_at = mul(ray_view.eye_to_world, float4(p, 1.0)).xyz;
        float4 held = cache_irradiance(world_at + world_normal * (0.3 * gi_view.params.z), world_normal, true);
        if (held.a > 0.5) return float4(held.rgb * gi_view.params.y, 1.0);
    }
    if (!traced) return float4(0.0);
    uint2 traced_pixel = uint2(clip);
    float2 at = float2(clip.x, float(half_height) - clip.y);
    // The pixel's offset in the unit square, with no pattern from pixel to pixel: what error its rays leave is grain.  An offset that repeats
    // as a lattice leaves an error that does, which the filter's neighbourhoods turn into stripes across a wide picture.
    float2 spread = hash_square(uint2(clip), 0u, 0u);
    int rays = max(int(gi_view.params.x + 0.5), 1);
    int reference = max(int(gi_view.dims.w + 0.5), 0);
    Gathered gathered = start_gathering();
    for (int number = 0; number < rays; number++) {
        // The pixel's own offset, stepped along a low-discrepancy sequence by the ray's number, which no other frame of the cycle sends.
        float2 u = frac(spread + (gi_view.far.w + float(number)) * float2(GOLDEN_X, GOLDEN_Y));
        float3 direction = cosine_direction(n, u);
        if (dot(direction, flat_normal) <= 0.0) direction = reflect(direction, flat_normal);
        float3 world = normalize(mul(ray_view.eye_to_world, float4(direction, 0.0)).xyz);
        float3 light = float3(0.0);
        bool escaped = false;
        // The footprint widens with the distance from the camera, by the angle of a pixel.
        if (reference > 0) {
            light = path_radiance(traced_pixel, origin, world, reference - 1, -p.z * ray_view.reach.w, ray_view.reach.w, uint(ssr.params.z) * 16u + uint(number), escaped);
        } else {
            float distance;
            bool from_back;
            light = radiance_along(traced_pixel, origin, world, -p.z * ray_view.reach.w, ray_view.reach.w, true, distance, from_back, escaped);
        }
        gather(gathered, world, light, escaped);
    }
    float3 world_normal = normalize(mul(ray_view.eye_to_world, float4(n, 0.0)).xyz);
    return float4(gathered_light(gathered, world_normal) * gi_view.params.y, 1.0);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void trace_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(written, id.xy)) return;
    written[id.xy] = trace_at(texel_centre(id.xy), checkerboard_traces(int2(id.xy)));
}

// The pixels the checkerboard traces this frame, those of a row of the half-size target side by side, so that every pixel of this target sends
// its rays: a dispatch over the full target would leave half the lanes of each wave idle while the others trace.
float4 compact_trace_at(float2 clip) {
    int2 texel = int2(clip);
    int x = 2 * texel.x + int((uint(texel.y) + uint(ssr.params.z)) & 1u);
    if (x >= (depth_size().x + 1) / 2) return float4(0.0);
    return trace_at(float2(float(x) + 0.5, clip.y), true);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void compact_trace_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(written, id.xy)) return;
    written[id.xy] = compact_trace_at(texel_centre(id.xy));
}

// The half-size target as trace_compute writes it, from what compact_trace_compute traced.
float4 expand_at(float2 clip) {
    int2 texel = int2(clip);
    if (checkerboard_traces(texel)) return compact.Load(int3(texel.x / 2, texel.y, 0));
    return trace_at(clip, false);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void expand_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(written, id.xy)) return;
    written[id.xy] = expand_at(texel_centre(id.xy));
}

// Whether a lookup of a pixel's rays or of a reflection's read the probe of `cell` lately: a lookup marks the first of the eight probes it reads,
// and the probe is one of the eight of any mark a cell or less before it on each axis.
bool in_use(float3 cell) {
    if (gi_view.marking.y <= 0.0) return true;
    for (int corner = 0; corner < 8; corner++) {
        float3 first = cell - float3(float(corner & 1), float((corner >> 1) & 1), float((corner >> 2) & 1));
        float since = gi_view.marking.x - probe_marks[mark_texel(first)];
        if (since < 0.0) since += gi_view.marking.w;
        if (since <= gi_view.marking.y) return true;
    }
    return false;
}

// The cache, a thread a texel of it: the probe's cell from the texel, one ray over the cosine-weighted hemisphere of the face, blended
// into what the texel held where its cell was in the window a frame before.  The alpha is whether the probe is outside geometry, which a ray
// that meets the back of a surface first says it is not.
float4 cache_at(float2 clip) {
    int2 texel = int2(clip);
    int face;
    float3 cell_at = cell_of_texel(texel, face);
    float3 inside_before = cell_at - gi_view.before.xyz;
    bool kept = gi_view.window.w > 0.5 && all(inside_before >= float3(0.0)) && all(inside_before < gi_view.dims.xyz);
    float4 old = kept ? cache.Load(int3(texel, 0)) : float4(0.0);
    old = float4(finite(old.rgb), old.a);
    // A probe in the window keeps what it held in the frames that are not its group's: the groups are eight rows of the atlas, a workgroup.
    if (kept && gi_view.far.y > 1.5 && (uint(texel.y / 8) + uint(gi_view.far.z)) % uint(gi_view.far.y) != 0u) return old;
    float share = gi_view.before.w;
    // A probe nothing on the screen reads gives its light to the probes that are read, so it is updated one frame in some, by the frame's weight
    // for each of the frames it stands for.
    if (kept && !in_use(cell_at)) {
        if ((uint(texel.y / 8) + uint(gi_view.marking.x)) % uint(gi_view.marking.z) != 0u) return old;
        share = 1.0 - pow(1.0 - share, gi_view.marking.z);
    }

    float3 axis = face_axis(face);
    float3 centre = (cell_at + 0.5) * gi_view.params.z;
    float2 spread = float2(gradient_noise(float2(texel)), gradient_noise(float2(texel).yx * 1.7 + 11.0));
    lookup_first = gi_view.before.xyz;
    lookup_usable = gi_view.window.w > 0.5;
    Gathered gathered = start_gathering();
    float behind = 0.0;
    for (int number = 0; number < CACHE_RAYS; number++) {
        // The face's own offset, stepped along a low-discrepancy sequence by the frame's number and the ray's.
        float2 u = frac(spread + (ssr.params.z * float(CACHE_RAYS) + float(number)) * float2(GOLDEN_X, GOLDEN_Y));
        float distance;
        bool from_back;
        bool escaped;
        float3 direction = cosine_direction(axis, u);
        float3 light = radiance_along(uint2(texel), centre, direction, 0.0, 0.5, false, distance, from_back, escaped);
        gather(gathered, direction, light, escaped);
        if (from_back) behind += 1.0;
    }
    // A probe whose rays meet the backs of surfaces is inside geometry, which its alpha says to the lookups.
    float4 sample = float4(gathered_light(gathered, axis), 1.0 - behind / float(CACHE_RAYS));
    // The blend moves a settled probe by less than a half float's step, so it is rounded to keep it on average.
    return kept ? rounded_for_half(lerp(old, sample, share), uint2(texel), uint(ssr.params.z)) : sample;
}

[shader("compute")]
[numthreads(8, 8, 1)]
void cache_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(written, id.xy)) return;
    written[id.xy] = cache_at(texel_centre(id.xy));
}

// The light cells, a thread a texel of them: the cell's four lights that count most at its centre, by the weight of a light there (its strength
// over the distance, the nearest a light is taken to be half a cell), a directional light counting for more than any other.
float4 lights_at(float2 clip) {
    int2 texel = int2(clip);
    float3 dims = gi_view.dims.xyz;
    int rows = int(dims.z);
    float3 wrapped = float3(float(texel.x), float(texel.y / rows), float(texel.y % rows));
    float3 first = gi_view.window.xyz;
    float3 cell_at = first + positive_modulo(wrapped - first, dims);
    float3 world = (cell_at + 0.5) * gi_view.params.z;
    GiPoint centre = { world, mul(ray_view.world_to_eye, float4(world, 1.0)).xyz, float3(0.0, 1.0, 0.0), float3(0.0), 0u, float3(0.0), uint2(0u, 0u), CASTS };
    uint count = uint(frame.display.w + 0.5);
    float best_weight[4] = { 0.0, 0.0, 0.0, 0.0 };
    int best_light[4] = { -1, -1, -1, -1 };
    for (uint i = 0u; i < count; i++) {
        Light light = light_list[frame.light_info.x + i];
        float weight = 0.0;
        if (light.kind.x > 0.5 && light.kind.x < 1.5) {
            weight = 1e9;
        } else {
            float3 toward = light.position.xyz - centre.eye;
            float reach = max(length(toward), 0.5 * gi_view.params.z);
            float3 a = light.attenuation.xyz;
            float squared = reach * reach;
            float attenuation = 1.0 / max(a.x + a.y * reach + a.z * squared, max(light.kind.w, 1e-4));
            bool beyond = (light.attenuation.w > 0.0 && reach > light.attenuation.w) || (light.kind.z > 0.0 && reach > light.kind.z);
            weight = light.kind.x < 0.5 || beyond ? 0.0 : max(max(light.color.r, light.color.g), light.color.b) * light.kind.y * attenuation;
        }
        if (weight <= best_weight[3]) continue;
        // Insert into the sorted four.
        int at = 3;
        while (at > 0 && weight > best_weight[at - 1]) {
            best_weight[at] = best_weight[at - 1];
            best_light[at] = best_light[at - 1];
            at--;
        }
        best_weight[at] = weight;
        best_light[at] = int(i);
    }
    return float4(float(best_light[0]), float(best_light[1]), float(best_light[2]), float(best_light[3]));
}

[shader("compute")]
[numthreads(8, 8, 1)]
void lights_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(written, id.xy)) return;
    written[id.xy] = lights_at(texel_centre(id.xy));
}
