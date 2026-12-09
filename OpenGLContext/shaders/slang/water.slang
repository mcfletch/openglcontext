// Water sheets drawn where the opaque picture is finished (passes/webgpuwater.py): the sheet's vertices are moved by the wave field
// of _lit_waves.slang, and each fragment that is in front of the opaque surfaces is shaded from three things.
//
//   * What lies under it: the lit picture of the frame, read where the view ray bends at the surface, less what the water between
//     absorbs, with the medium's colour in its place as the depth grows.  The depth of the water is the distance along the view
//     ray from the sheet to the opaque surface behind it.
//   * What it reflects: a ray against the frame's ray scene along the reflection of the rippled normal.  A hit that was on screen
//     a frame ago takes the colour it had there, and any other is shaded where the ray meets it (_rt_scene_hit.slang).  A ray
//     that leaves the scene reads the environment.
//   * What the lights add: their specular highlight on the rippled surface, each with a ray toward it where it casts, and the
//     foam of the shoreline, where the water is shallow, lit by the environment and the lights.
//
// The two are mixed by Fresnel's equation at the water's index of refraction.  The result replaces the picture under the sheet.
//
// Pixels and `uv` are counted from the bottom where _gbuffer_view.slang counts them so, and a texture's rows run from the top.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> lit_colour;
[[vk::binding(2, 1)]] Texture2D<float4> previous_colour;
[[vk::binding(3, 1)]] Texture2D<float4> previous_depth;
[[vk::binding(4, 1)]] SamplerState linear_sampler;
// The shadow mask of the frame (rt_shadow_mask.slang), read where the sheet's pipeline says the frame has one (MASK_READ).
[[vk::binding(5, 1)]] Texture2D<float4> shadow_mask;
// The reflection traced at half the pass's size (water_reflection_fragment), read where the sheet's pipeline says so (HALF_READ): the colour, and in
// alpha 1 where the sheet covered the texel.
[[vk::binding(6, 1)]] Texture2D<float4> half_reflection;

// What the frame asks of the sheet's pipeline, set when the pipeline is made (webgpuwater.pipeline_flags) so that the code of what it does not ask
// for is not in it: bit 0 the sheet reads the shadow mask, bit 1 its rays meet the opaque copies of the masked meshes
// (OPENGLCONTEXT_RAY_ALPHA=coarse), bit 2 the pixels of a 2 x 2 quad share one reflection ray and bit 3 the reflection ray follows the swell's
// normal, the ripple applied where its hit is read from the frame before and where it meets nothing (waterReflectionRipple "shaded"), bit 4
// the reflection is read from the pass at half the size (waterReflectionScale 0.5).
[[vk::constant_id(0)]] const uint SHEET_FLAGS = 0u;
static const bool MASK_READ = (SHEET_FLAGS & 1u) != 0u;
static const bool THINNED = (SHEET_FLAGS & 2u) != 0u;
static const bool QUAD_SHARE = (SHEET_FLAGS & 4u) != 0u;
static const bool SHADED_RIPPLE = (SHEET_FLAGS & 8u) != 0u;
static const bool HALF_READ = (SHEET_FLAGS & 16u) != 0u;

#define OGLC_NO_G_NORMAL
#include "_gbuffer_view.slang"
#include "_ssr.slang"
#include "_frame.slang"

static const float PI = 3.14159265358979;
static const float INV_PI = 0.31830988618379;

#include "_brdf_terms.slang"
#include "_lit_waves.slang"
#include "_rt_scene_hit.slang"

// The view's tile lists (webgpulights.py), at the index after the hit bindings.
[[vk::binding(13, 2)]] StructuredBuffer<uint> tile_lists;
#include "_light_walk.slang"

#include "_water_sheet.slang"

// How far the scene's fog takes `colour` toward its own at `distance` from the eye.
float3 scene_fogged(float3 colour, float distance) {
    int mode = int(frame.extras.x + 0.5);
    float density = frame.fog.w;
    if (mode <= 0 || density <= 0.0) return colour;
    float reach = density * distance;
    float amount;
    if (mode == 1) {
        amount = 1.0 - exp(-reach);
    } else if (mode == 2) {
        amount = reach;
    } else {
        float clear = 1.0 - reach;
        amount = clear > 0.0 ? 1.0 - exp(-reach / max(clear, 1e-6)) : 1.0;
    }
    return lerp(colour, frame.fog.rgb, clamp(amount, 0.0, 1.0));
}

// The most the caustics brighten the light.
static const float CAUSTIC_PEAK = 5.0;

float hash21(float2 p) {
    float3 q = frac(float3(p.x, p.y, p.x) * 0.1031);
    q = q + dot(q, q.yzx + 33.33);
    return frac((q.x + q.y) * q.z);
}

float value_noise(float2 p) {
    float2 cell = floor(p);
    float2 at = frac(p);
    float2 s = at * at * (3.0 - 2.0 * at);
    return lerp(lerp(hash21(cell), hash21(cell + float2(1.0, 0.0)), s.x),
                lerp(hash21(cell + float2(0.0, 1.0)), hash21(cell + float2(1.0, 1.0)), s.x), s.y);
}

// The foam at a point of the sheet: a pattern that drifts with the surface and stays within a shallow depth of the shore.
float foam_share(float2 surface, float depth) {
    float reach = water.surface.z;
    if (reach <= 0.0 || water.foam.y <= 0.0) return 0.0;
    float scale = max(water.foam.x, 1e-3);
    float2 drift = surface - water.wave1.yz * water.wave1.w;
    float2 at = drift / scale;
    float pattern = 0.6 * value_noise(at) + 0.4 * value_noise(at * 2.3 + float2(water.wave1.w * 0.25, 3.7));
    float edge = 1.0 - smoothstep(0.0, reach, depth);
    // The foam thins toward the open water: the pattern must stand above a threshold that rises with the depth.
    return clamp((pattern - (1.0 - edge) * 0.8) * 2.5, 0.0, 1.0) * edge * water.foam.y;
}

// The surface's films: oil, litter and the foam a current gathers.  Each is a function of the point of the sheet and the time, moves with the
// surface's drift and fades where a pixel is wider than its pattern.
static const float OIL_SCALE = 5.0;
static const float LITTER_CELL = 0.16;
static const float WINDROW_SPACING = 1.3;

float2 film_point(float2 surface) {
    return surface - water.wave1.yz * water.wave1.w;
}

// Where the water has an oil slick, 0 to 1: long patches, drawn out along the wind, with a soft edge.
float oil_share(float2 surface) {
    if (water.film.x <= 0.0) return 0.0;
    float2 at = film_point(surface) / OIL_SCALE;
    float2 warp = float2(value_noise(at * 1.7 + 11.0), value_noise(at * 1.7 + 47.0)) - 0.5;
    float patch = 0.6 * value_noise(at * float2(1.0, 2.4) + warp * 2.0) + 0.4 * value_noise(at * float2(2.3, 5.7) + warp * 3.0 + 5.0);
    return smoothstep(0.68 - 0.3 * water.film.x, 0.84 - 0.3 * water.film.x, patch);
}

// The colour of a thin film seen at `cosine` from the normal, `thickness` 0 to 1: bands that cycle through the spectrum.
float3 film_colour(float thickness, float cosine) {
    float phase = thickness * 2.2 + (1.0 - cosine) * 0.9;
    return 0.5 + 0.5 * cos(6.28318 * (phase + float3(0.0, 0.33, 0.67)));
}

struct Litter {
    float3 colour;
    float cover;
};

// Floating litter: leaves, flecks of paper and foam, one to a cell of the sheet's world-anchored grid, in patches where the surface's current has gathered them.
Litter litter_at(float2 surface, float footprint) {
    Litter none;
    none.colour = float3(0.0);
    none.cover = 0.0;
    if (water.film.y <= 0.0 || footprint > LITTER_CELL * 0.7) return none;
    float2 at = film_point(surface);
    float gathered = 0.6 * value_noise(at * 0.13 + 3.0) + 0.4 * value_noise(at * 0.37 + 21.0);
    float density = smoothstep(0.62 - 0.3 * water.film.y, 0.85 - 0.25 * water.film.y, gathered);
    if (density <= 0.0) return none;
    float2 grid = at / LITTER_CELL;
    float2 cell = floor(grid);
    float seed = hash21(cell);
    if (seed > density * 0.45) return none;
    float2 centre = 0.3 + 0.4 * float2(hash21(cell + 17.0), hash21(cell + 31.0));
    float angle = 6.28318 * hash21(cell + 5.0);
    float2 d = (frac(grid) - centre) * LITTER_CELL;
    float2 axis = float2(cos(angle), sin(angle));
    float along = dot(d, axis);
    float across = dot(d, float2(-axis.y, axis.x));
    float length_m = LITTER_CELL * (0.15 + 0.17 * hash21(cell + 9.0));
    float width_m = length_m * (0.35 + 0.3 * hash21(cell + 13.0));
    float shape = along * along / (length_m * length_m) + across * across / (width_m * width_m);
    float fade = 1.0 - smoothstep(0.35 * LITTER_CELL, 0.7 * LITTER_CELL, footprint);
    Litter result;
    float pick = hash21(cell + 23.0);
    // leaves: brown, olive and a dull yellow; and a few pale flecks of paper and foam
    float3 leaf = lerp(float3(0.07, 0.04, 0.015), float3(0.14, 0.11, 0.03), hash21(cell + 29.0));
    float3 pale = float3(0.22, 0.2, 0.17);
    float3 dark = float3(0.03, 0.045, 0.02);
    result.colour = pick < 0.7 ? leaf : (pick < 0.85 ? pale : dark);
    result.cover = (1.0 - smoothstep(0.7, 1.0, shape)) * fade;
    return result;
}

// Foam in lines along the wind: bands of bubbles a current has gathered, broken into stretches and flecked.
float scum_share(float2 surface, float footprint) {
    if (water.film.z <= 0.0 || footprint >= 0.12) return 0.0;
    float2 at = film_point(surface);
    float2 wind = water.wave1.yz;
    float speed = length(wind);
    float2 heading = speed > 1e-3 ? wind / speed : float2(1.0, 0.0);
    float along = dot(at, heading);
    float across = dot(at, float2(-heading.y, heading.x));
    float bend = value_noise(float2(along * 0.09, across * 0.25)) - 0.5 + 0.5 * (value_noise(float2(along * 0.4, across * 0.6)) - 0.5);
    float line_at = across / WINDROW_SPACING + bend * 3.5;
    float distance_to_line = abs(frac(line_at) - 0.5);
    float band_width = 0.02 + 0.07 * value_noise(float2(along * 0.31, floor(line_at) * 7.0));
    float band = 1.0 - smoothstep(band_width * 0.4, band_width, distance_to_line);
    if (band <= 0.0) return 0.0;
    float stretch = smoothstep(0.55, 0.7, value_noise(float2(along * 0.5 + floor(line_at) * 5.0, floor(line_at))));
    if (stretch <= 0.0) return 0.0;
    float flecks = smoothstep(0.35, 0.75, value_noise(at * 9.0) * 0.6 + value_noise(at * 21.0) * 0.4);
    float fade = 1.0 - smoothstep(0.03, 0.12, footprint);
    return band * stretch * flecks * water.film.z * fade * 0.8;
}

// The folds the foam of a crest starts at and is whole at: a crest's fold is 0.4 at the most for the predefined styles, where one about to break
// is 1.
static const float CREST_FOLD_FROM = 0.12;
static const float CREST_FOLD_TO = 0.30;

// The foam of a crest: the same pattern as the shore's, where the swell's plan is pinched hard enough that the crest is about to break.
float crest_foam(float2 surface, float fold) {
    float pinched = smoothstep(CREST_FOLD_FROM, CREST_FOLD_TO, fold);
    if (pinched <= 0.0 || water.foam.y <= 0.0) return 0.0;
    float scale = max(water.foam.x, 1e-3);
    float2 at = (surface - water.wave1.yz * water.wave1.w) / scale;
    float pattern = 0.6 * value_noise(at) + 0.4 * value_noise(at * 2.3 + float2(water.wave1.w * 0.25, 3.7));
    return clamp((pattern - 0.35) * 2.5, 0.0, 1.0) * pinched * water.foam.y;
}

// How much more or less light than a flat sheet's reaches a point `depth` metres under the sheet's point `at`: the light the sheet's
// swell and ripple gather or spread as they bend it.  The ray through a crest is bent toward the vertical and the one through a trough
// away from it, so the patch of the bed a patch of the surface lights is the surface's patch moved by `depth` times the bend
// of the slope, and the light it carries is divided by the area that patch has become.  The bend of the slope is the curvature of the
// height, which the waves give in closed form.
float caustic_gain(float2 at, float depth, float ior) {
    float reach = depth * (1.0 - 1.0 / ior);
    SwellTerms swell = swell_terms(at, water.wave0, water.wave1, water.wave2, water.wave3);
    RippleTerms ripple = ripple_terms(at, 0.0, water.wave0, water.wave1, water.wave2);
    float3 bend = swell.curvature + ripple.curvature;
    float determinant = (1.0 + reach * bend.x) * (1.0 + reach * bend.z) - reach * reach * bend.y * bend.y;
    return min(1.0 / max(abs(determinant), 0.1), CAUSTIC_PEAK);
}

// What the light of the first directional light, which the caustics are made of, does to the opaque surface `depth_of_water` behind the sheet
// along the view ray through `p`, as a multiple of the lit colour: 1 where the surface is out of its light or too deep to show them.
float caustic_share(float2 pixel, float3 p, float3 v, float depth_of_water, float ior) {
    // The lights of the pixel's tile list the directional lights first.
    LightWalk walk = walk_lights(pixel);
    for (uint k = 0u; k < walk.count; k++) {
        uint i = walk_index(walk, k);
        Light light = view_light(i);
        if (int(light.kind.x + 0.5) != 1) continue;
        float3 toward = normalize(mul(ray_view.eye_to_world, float4(-normalize(light.direction.xyz), 0.0)).xyz);
        if (toward.y < 0.1) return 1.0;
        float3 surface = mul(ray_view.eye_to_world, float4(p, 1.0)).xyz;
        float3 bed = surface - mul(ray_view.eye_to_world, float4(v, 0.0)).xyz * depth_of_water;
        float depth = max(surface.y - bed.y, 0.0);
        float fade = water.foam.w * exp(-depth * 3.912 / max(2.0 * water.medium.w, 0.1));
        if (fade < 0.02) return 1.0;
        float3 crossing = bed + toward * (depth / toward.y);
        float gain = caustic_gain(mul(water.world_to_model, float4(crossing, 1.0)).xz, depth, ior);
        if (i < 32u && (ray_view.casting.x & (1u << i)) != 0u) {
            // The bed is the opaque surface the pixel shows, which the shadow mask has traced the light's ray for.
            uint channel = mask_channel(ray_view.casting.x, i);
            if (MASK_READ && channel < MASKED_LIGHTS) {
                if (shadow_mask.Load(int3(int2(pixel), 0))[channel] < 0.5) return 1.0;
            } else if (!lit_from(bed + toward * 0.05, toward, ray_view.reach.y)) {
                return 1.0;
            }
        }
        return 1.0 + fade * (gain - 1.0);
    }
    return 1.0;
}

// The point of the sheet that the lights shade, in eye space but for the two in the world.
struct SheetPoint {
    float3 eye;
    float3 n;
    float3 n_geom;
    float3 v;
    float n_dot_v;
    float alpha;
    float3 f0;
    uint unlit_by;
    float3 world;
    float3 world_normal;
};

// What the lights give the point: the highlight on the rippled surface and the light that arrives at it, which the foam and the body of the
// water are lit by.
struct LightSum {
    float3 specular;
    float3 body;
};

// What light `index` gives the point before its shadow: false where it gives none.  `strength` is the brightest channel of the highlight and the
// arriving light, which the choice among the lights weighs them by.
bool sheet_light(uint index, SheetPoint point, out Light light, out float3 lobe, out float3 body, out float3 toward_eye, out float strength) {
    light = view_light(index);
    lobe = float3(0.0);
    body = float3(0.0);
    toward_eye = float3(0.0);
    strength = 0.0;
    int kind = int(light.kind.x + 0.5);
    if (kind == 0 || scoped_out(point.unlit_by, index)) return false;
    float attenuation = light_attenuation(light, point.eye, toward_eye);
    float n_dot_l = dot(point.n, toward_eye);
    if (attenuation <= 0.0 || n_dot_l <= 0.0) return false;
    float3 radiance = light.color.rgb * light.kind.y * attenuation;
    float3 h = normalize(toward_eye + point.v);
    float3 f = f_schlick(max(dot(point.v, h), 0.0), point.f0, 1.0);
    lobe = d_ggx(max(dot(point.n, h), 0.0), point.alpha) * v_smith_ggx_correlated(point.n_dot_v, n_dot_l, point.alpha) * f * radiance * n_dot_l;
    body = radiance * max(dot(point.n_geom, toward_eye), 0.0) * INV_PI;
    strength = max(max(lobe.r, max(lobe.g, lobe.b)), max(body.r, max(body.g, body.b)));
    return strength >= 1e-4;
}

// Whether light `index` reaches the point: one with a ray of its own, or a sampled one, is asked of the ray scene.
bool sheet_light_reaches(Light light, uint index, float3 toward_eye, SheetPoint point) {
    bool traced = (index < 32u && (ray_view.casting.x & (1u << index)) != 0u) || light.spot.z > 0.5;
    if (!traced) return true;
    int kind = int(light.kind.x + 0.5);
    float3 l = normalize(mul(ray_view.eye_to_world, float4(toward_eye, 0.0)).xyz);
    float distance = kind == 1 ? ray_view.reach.y : length(light.position.xyz - point.eye) - SOURCE_CLEARANCE * light.spot.w - 2.0 * ray_view.reach.x;
    return lit_from(point.world + point.world_normal * ray_view.reach.x, l, distance);
}

// Every light of the walk, each with its own ray where it has one.
void light_sum_all(LightWalk walk, SheetPoint point, inout LightSum sum) {
    for (uint k = 0u; k < walk.count; k++) {
        uint i = walk_index(walk, k);
        Light light;
        float3 lobe, body, toward_eye;
        float strength;
        if (!sheet_light(i, point, light, lobe, body, toward_eye, strength)) continue;
        if (!sheet_light_reaches(light, i, toward_eye, point)) continue;
        sum.specular += lobe;
        sum.body += body;
    }
}

// The mirror of the view direction `v` in the normal `n` (eye space), kept above the sheet's plane, as a direction in the world.  The ray scene
// does not hold the water, so a ray that dips below the plane, which the far side of a wave does to a low view, would meet the bed and show it.
float3 mirrored(float3 v, float3 n) {
    float3 r = reflect(-v, n);
    float3 sheet_up = normalize(mul(water.normal_matrix, float4(0.0, 1.0, 0.0, 0.0)).xyz);
    float lift = dot(r, sheet_up);
    if (lift < 0.02) r = normalize(r + sheet_up * (0.02 - lift));
    return normalize(mul(ray_view.eye_to_world, float4(r, 0.0)).xyz);
}

// The colour of the frame before where `position` (world) was on its screen, with no test of what was there: false off its screen.
bool colour_before(float3 position, out float3 colour) {
    colour = float3(0.0);
    float3 eye = mul(ray_view.world_to_eye, float4(position, 1.0)).xyz;
    float4 before = mul(ssr.eye_to_previous, float4(eye, 1.0));
    if (before.w <= 0.0) return false;
    float2 previous_uv = before.xy / before.w * 0.5 + 0.5;
    if (any(previous_uv < float2(0.0)) || any(previous_uv > float2(1.0))) return false;
    colour = previous_colour.SampleLevel(linear_sampler, float2(previous_uv.x, 1.0 - previous_uv.y), 0.0).rgb;
    return true;
}

// What the sheet reflects at a point `p` (eye space) of the sheet with the shading normal `n`: the ray scene along the mirror direction of the
// rippled normal.  With SHADED_RIPPLE the ray follows the swell's normal `n_geom`, which the rays of neighbouring pixels share and so traverse the
// scene together; the ripple then moves where a hit the frame before showed is read, to the point at the hit's distance along the rippled
// direction, and a ray that meets nothing reads the environment along the rippled direction.
float3 reflection_along(float3 p, float3 n_geom, float3 n, float3 v, float roughness, float exposure) {
    float3 rippled = mirrored(v, n);
    RayDesc ray;
    ray.Origin = mul(ray_view.eye_to_world, float4(p + n_geom * ray_view.reach.x, 1.0)).xyz;
    ray.Direction = SHADED_RIPPLE ? mirrored(v, n_geom) : rippled;
    ray.TMin = 0.0;
    ray.TMax = ray_view.reach.z;
    Hit hit;
    float3 position;
    float distance;
    float3 reflected = float3(0.0);
    // A sheet that traces against the thinned copies of the masked meshes meets those, and lights what it meets by shadow rays that do.
    HitContext context = hit_context(hit_pixel);
    if (THINNED) {
        context.seen = THINNED_SEEN;
        context.casts = THINNED_CASTS;
    }
    if (trace_hit(ray, context.seen, hit, position, distance)) {
        if (drawn_before(position, reflected)) {
            float3 moved;
            if (SHADED_RIPPLE && colour_before(ray.Origin + rippled * distance, moved)) reflected = moved;
        } else {
            float width = (-p.z + distance) * ray_view.reach.w + distance * roughness * roughness;
            float3 diffuse;
            reflected = shade_hit(hit, position, ray.Direction, width, context, diffuse);
        }
        float luminance = dot(reflected, float3(0.2126, 0.7152, 0.0722));
        reflected = reflected * min(1.0, 64.0 / max(luminance, 1e-4));
    } else {
        reflected = env_radiance(rippled, roughness) * exposure;
    }
    return reflected;
}

// As reflection_along, with one pixel of each 2 x 2 quad tracing the ray and the others taking what it found: the pixel the frame's number names,
// or the next that is `covered`.  Every pixel of the quad calls this, the ones that are not covered included.
float3 shared_reflection(bool covered, int2 pixel, float3 p, float3 n_geom, float3 n, float3 v, float roughness, float exposure) {
    uint quad_lane = uint(pixel.x & 1) + 2u * uint(pixel.y & 1);
    uint votes = 0u;
    for (uint lane = 0u; lane < 4u; lane++) votes |= QuadReadLaneAt(covered ? 1u : 0u, lane) << lane;
    uint leader = quad_lane;
    for (uint turn = 0u; turn < 4u; turn++) {
        uint lane = (ray_view.casting.y + turn) & 3u;
        if ((votes & (1u << lane)) != 0u) {
            leader = lane;
            break;
        }
    }
    float3 reflected = float3(0.0);
    if (covered && quad_lane == leader) reflected = reflection_along(p, n_geom, n, v, roughness, exposure);
    return QuadReadLaneAt(reflected, leader);
}

// The normals of the sheet at `input` seen along `v`: the swell's `n_geom`, turned to face the eye, and `n`, the swell's with the ripple on it
// where `rippled`, calmed by an oil slick whose share is `slick`.  The ripple keeps the waves wider than a few of the pixels of a target
// `pixel_scale` times the size of the one drawn into.
void sheet_normals(WaterVertex input, float3 v, bool rippled, float pixel_scale, out float3 n_geom, out float3 n, out float slick) {
    // A swell's interpolated normal can face away from a camera that is low over the water, on the far side of a crest the triangle is still
    // front-facing on: the shading normal is turned to face it.
    n_geom = normalize(input.normal);
    float facing = dot(n_geom, v);
    if (facing < 0.02) n_geom = normalize(n_geom + v * (0.02 - facing));
    float footprint = length(fwidth(input.surface)) * pixel_scale;
    n = n_geom;
    slick = 0.0;
    if (rippled) {
        float2 ripple = wave_ripple(input.surface, footprint, water.wave0, water.wave1, water.wave2);
        // An oil slick calms the ripple it lies on.
        slick = oil_share(input.surface);
        ripple = ripple * (1.0 - 0.7 * slick);
        if (ripple.x != 0.0 || ripple.y != 0.0) {
            float3 surface_x = mul(water.normal_matrix, float4(1.0, 0.0, 0.0, 0.0)).xyz;
            float3 surface_z = mul(water.normal_matrix, float4(0.0, 0.0, 1.0, 0.0)).xyz;
            n = normalize(n - ripple.x * surface_x - ripple.y * surface_z);
        }
    }
}

// The reflection at the pixel whose centre is `at` (framebuffer pixels) from the pass at half the size: the four nearest texels weighed
// bilinearly, each only where the sheet covered it, so that what lies beside the sheet does not bleed into it.  None covered, the environment
// along `direction`.
float3 half_reflection_at(float2 at, float3 direction, float roughness, float exposure) {
    uint width, height;
    half_reflection.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float2 texel = at * 0.5 - 0.5;
    int2 corner = int2(floor(texel));
    float2 f = texel - float2(corner);
    float4 sum = float4(0.0);
    for (int k = 0; k < 4; k++) {
        int2 offset = int2(k & 1, k >> 1);
        float4 found = half_reflection.Load(int3(clamp(corner + offset, int2(0), limit), 0));
        float weight = (offset.x == 1 ? f.x : 1.0 - f.x) * (offset.y == 1 ? f.y : 1.0 - f.y) * found.a;
        sum += float4(found.rgb * weight, weight);
    }
    if (sum.a > 1e-4) return sum.rgb / sum.a;
    return env_radiance(direction, roughness) * exposure;
}

// The colour of a fragment of the sheet, which ends the fragment where the sheet does not cover the pixel.
float4 sheet_colour(WaterVertex input, bool front) {
    int2 extent = depth_size();
    int2 pixel = int2(input.clip.xy);
    hit_pixel = uint2(pixel);
    float scene = scene_depth.Load(int3(pixel, 0));
    // A fragment is behind an opaque surface where the sheet is not in front of it, and a camera under the surface looks up through it, which
    // this pass does not draw: the sheet's triangles wind to face up.  Pixels that share a reflection ray stay until the pixels of their quad
    // have exchanged it, and every other pixel that is not covered ends here.
    bool covered = input.clip.z < scene && front;
    if (!QUAD_SHARE && !covered) discard;
    bool alive = !QUAD_SHARE || covered;

    float3 p = input.eye;
    float3 v = normalize(-p);
    float3 n_geom, n;
    float slick;
    sheet_normals(input, v, alive, 1.0, n_geom, n, slick);
    float footprint = length(fwidth(input.surface));
    float n_dot_v = max(dot(n, v), 1e-3);
    float exposure = frame.display.x;
    float ior = max(water.surface.x, 1.0001);
    float roughness = clamp(water.surface.y, 0.02, 1.0);
    float3 reflected = float3(0.0);
    if (QUAD_SHARE) reflected = shared_reflection(covered, pixel, p, n_geom, n, v, roughness, exposure);
    // A pixel that is not covered shades nothing: where the lanes of a quad exchange values, a lane that is discarded stays alive for the others
    // and would run what follows.
    if (alive) {
        // What is behind the sheet: the opaque surface's distance from the eye along the same ray, and how deep the water is there.
        float2 uv_here = (float2(pixel) + 0.5) / float2(extent);
        float depth_of_water = 40.0 * water.medium.w;
        if (scene < 1.0) {
            float3 behind = view_position(ssr.inverse_projection, float2(uv_here.x, 1.0 - uv_here.y), scene);
            depth_of_water = max(length(behind) - length(p), 0.0);
        }
        float vertical = depth_of_water * n_dot_v;

        // The view ray bent at the surface lands on the bed at a point that is read from the lit picture, unless that point is in front
        // of the water or off the screen.
        float3 bent = refract(-v, n, 1.0 / ior);
        float3 bed_point = p + bent * min(depth_of_water, 20.0);
        float4 bed_clip = mul(ssr.projection, float4(bed_point, 1.0));
        float2 seen_at = uv_here;
        if (bed_clip.w > 0.0) {
            float2 ndc = bed_clip.xy / bed_clip.w;
            float2 moved = float2(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
            if (all(moved > float2(0.0)) && all(moved < float2(1.0))) {
                float other = scene_depth.Load(int3(int2(moved * float2(extent)), 0));
                if (other >= 1.0 || eye_distance(other) > -p.z) seen_at = moved;
            }
        }
        float3 bed = lit_colour.SampleLevel(linear_sampler, seen_at, 0.0).rgb;
        if (scene < 1.0 && water.foam.w > 0.0) bed = bed * caustic_share(input.clip.xy, p, v, depth_of_water, ior);

        // Beer-Lambert absorption in the medium: the visibility is the distance over which green is taken to a fiftieth, and red goes
        // sooner.  What is not transmitted is the medium's own light.
        float visibility = max(water.medium.w, 0.05);
        float3 transmitted = exp(-(3.912 * depth_of_water / visibility) * water.absorb.xyz);

        // The light arriving at the water from the environment and the lights, as a multiple of what a white diffuse surface would give back.
        float3 arriving = env_irradiance(float3(0.0, 1.0, 0.0));
        float3 specular = float3(0.0);
        float3 f0 = float3(pow((ior - 1.0) / (ior + 1.0), 2.0));
        float alpha = roughness * roughness;
        // The lights of the tile the fragment is in, as the lit surfaces walk them.
        LightWalk walk = walk_lights(input.clip.xy);
        SheetPoint point;
        point.eye = p;
        point.n = n;
        point.n_geom = n_geom;
        point.v = v;
        point.n_dot_v = n_dot_v;
        point.alpha = alpha;
        point.f0 = f0;
        point.unlit_by = uint(water.surface.w + 0.5);
        point.world = mul(ray_view.eye_to_world, float4(p, 1.0)).xyz;
        point.world_normal = normalize(mul(ray_view.eye_to_world, float4(n_geom, 0.0)).xyz);
        LightSum sum;
        sum.specular = float3(0.0);
        sum.body = float3(0.0);
        light_sum_all(walk, point, sum);
        specular = sum.specular;
        arriving = arriving + sum.body;

        if (HALF_READ) reflected = half_reflection_at(input.clip.xy, mirrored(v, n), roughness, exposure);
        else if (!QUAD_SHARE) reflected = reflection_along(p, n_geom, n, v, roughness, exposure);

        // The body and the films are lit by the sky and by what the surroundings give back, which is some light even where the sun is not.
        float3 body_light = water.medium.rgb * water.foam.z * max(arriving, float3(0.25)) * exposure;
        float3 under = bed * transmitted + body_light * (float3(1.0) - transmitted);
        float fresnel = f0.r + (1.0 - f0.r) * pow(clamp(1.0 - n_dot_v, 0.0, 1.0), 5.0);
        // A film of oil reflects more, in the colours of its thickness.
        if (slick > 0.0) {
            float3 sheen = lerp(float3(1.0), film_colour(value_noise(film_point(input.surface) * 0.9), n_dot_v), 0.3);
            reflected = lerp(reflected, reflected * sheen * 1.25, 0.6 * slick);
            fresnel = lerp(fresnel, max(fresnel, 0.06) * 1.3, slick);
        }
        float3 colour = under * (1.0 - fresnel) + reflected * fresnel + specular * exposure;

        float foam = max(foam_share(input.surface, vertical), crest_foam(input.surface, input.fold));
        colour = lerp(colour, float3(0.9) * arriving * exposure, foam);
        // Floating litter and the foam in lines lie on the surface, lit by what arrives at it.
        Litter litter = litter_at(input.surface, footprint);
        float3 film_light = max(arriving, float3(0.5)) * exposure;
        colour = lerp(colour, litter.colour * film_light, litter.cover);
        colour = lerp(colour, float3(0.78, 0.74, 0.62) * film_light, 0.85 * scum_share(input.surface, footprint));
        return float4(scene_fogged(colour, length(p)), 1.0);
    }
    discard;
    return float4(0.0);
}

[shader("fragment")]
float4 water_fragment(WaterVertex input, bool front : SV_IsFrontFace) : SV_Target {
    return sheet_colour(input, front);
}

// The sheet's colour and, in the G-buffer's surface attachment (passes/webgpugbuffer.py), surface class 0 over the pixels it covers: the
// G-buffer there holds the bed under the water, which the screen-space passes would otherwise trace for and correct the water's colour with.
struct SheetTargets {
    float4 colour : SV_Target0;
    float4 surface : SV_Target1;
};

[shader("fragment")]
SheetTargets water_gbuffer_fragment(WaterVertex input, bool front : SV_IsFrontFace) {
    SheetTargets targets;
    targets.colour = sheet_colour(input, front);
    targets.surface = float4(0.0);
    return targets;
}

// The reflection of the sheet at half the size of the water pass (waterReflectionScale 0.5), which the pass reads with half_reflection_at: one
// ray for each 2 x 2 pixels, in waves of pixels that all trace, along the ripple the pass's own pixels have.  A texel is covered where the sheet is in front of the opaque surface at any of
// the four pixels it stands for; alpha is 1 there and the texel keeps the clear of 0 elsewhere.
[shader("fragment")]
float4 water_reflection_fragment(WaterVertex input, bool front : SV_IsFrontFace) : SV_Target {
    int2 pixel = int2(input.clip.xy) * 2;
    hit_pixel = uint2(pixel);
    int2 limit = depth_size() - int2(1);
    float nearest = 0.0;
    for (int k = 0; k < 4; k++) nearest = max(nearest, scene_depth.Load(int3(min(pixel + int2(k & 1, k >> 1), limit), 0)));
    if (!front || input.clip.z >= nearest) discard;
    float3 p = input.eye;
    float3 v = normalize(-p);
    float3 n_geom, n;
    float slick;
    sheet_normals(input, v, true, 0.5, n_geom, n, slick);
    float roughness = clamp(water.surface.y, 0.02, 1.0);
    return float4(reflection_along(p, n_geom, n, v, roughness, frame.display.x), 1.0);
}
