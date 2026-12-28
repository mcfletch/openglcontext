// The light that reaches the eye through glass, followed by ray query through every surface of glass on its way (passes/device/rayrecords.py places
// the glass of a frame whose reflections are traced, rayrecords.GLASS).  The ray bends in at the fragment, bends out or is turned back
// inside at each surface it meets after it, and the picture behind the glass is read where the ray ends: at the opaque surface it meets, or in
// the direction it leaves the scene, blurred as much as the glass draws the picture together there.  Each surface adds the light it mirrors.
// A solid ball turns what is behind it round, and the wall of a vessel shows it nearly where it is.  Glass whose material has no thickness is
// a thin wall, which the ray goes straight through.
#ifndef OGLC_LIT_GLASS
#define OGLC_LIT_GLASS
#include "_lit_environment.slang"
#include "_lit_rays.slang"

// The masks of the placements of glass and of the surfaces reflections show (rayrecords.GLASS, SEEN).
static const uint GLASS_MASK = 128u;
static const uint OPAQUE_MASK = 2u;
// The surfaces of glass a ray is followed through past the fragment's own.  Two vessels, one behind the other, have 7.
static const int GLASS_SURFACES = 8;
// The level of the picture past which it is not blurred for the glass's shape: 32 pixels.
static const float WIDEST_SPREAD = 5.0;

// The eye-space place of the world point `at`: the eye-to-world matrix turns and moves, and does not scale.
float3 eye_of_world(float3 at) {
    float3 from = at - mul(frame.eye_to_world, float4(0.0, 0.0, 0.0, 1.0)).xyz;
    return mul(from, (float3x3)frame.eye_to_world);
}

// The place of the eye-space point `at` in the picture, 0 to 1 across it.
float2 place_in_picture(float3 at) {
    float4 clip = mul(frame.projection, float4(at, 1.0));
    return clip.xy / max(clip.w, 1e-6) * 0.5 + 0.5;
}

// Whether the eye-space point `at` is in the picture.
bool in_picture(float3 at) {
    float4 clip = mul(frame.projection, float4(at, 1.0));
    return clip.w > 0.0 && all(abs(clip.xy) <= float2(clip.w));
}

// Whether the picture shows the world point `at`, which is `eye` in eye space: it is in the picture with no opaque surface before it.
bool shown_in_picture(float3 at, float3 eye) {
    if (!in_picture(eye)) return false;
    // An orthographic view looks along its axis, and has a clip w of 1 everywhere.
    bool along_axis = mul(frame.projection, float4(0.0, 0.0, 0.0, 1.0)).w > 0.5;
    float3 back = mul((float3x3)frame.eye_to_world, along_axis ? float3(0.0, 0.0, 1.0) : -normalize(eye));
    float far = along_axis ? ray_shadows.reach.y : length(eye);
    RayDesc ray;
    ray.Origin = at;
    ray.Direction = back;
    ray.TMin = max(4.0 * ray_shadows.reach.x, 2e-3 * length(eye));
    ray.TMax = max(far, ray.TMin);
    RayQuery<ALPHA_RAY_FLAGS> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH, OPAQUE_MASK, ray);
    proceed_masked(query, ALPHA_BUDGET_SECONDARY);
    return query.CommittedStatus() != COMMITTED_TRIANGLE_HIT;
}

// The share of the light that a surface between glass of index `ior` and air reflects, met at a cosine of `cosine` on the air's side.
float glass_reflects(float ior, float cosine) {
    float root = (ior - 1.0) / (ior + 1.0);
    return root * root + (1.0 - root * root) * pow(clamp(1.0 - cosine, 0.0, 1.0), 5.0);
}

// The light a surface of glass mirrors at the world point `from` along `direction`: that of the opaque surface there, or the environment's.  A
// surface that the picture does not show is lit as the picture is on average, which its smallest level holds: its base colour of that light, and
// what it gives off.
float3 mirrored_in_glass(float3 from, float3 direction, float last) {
    RayDesc ray;
    ray.Origin = from;
    ray.Direction = direction;
    ray.TMin = 0.0;
    ray.TMax = ray_shadows.reach.y;
    RayQuery<ALPHA_RAY_FLAGS> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, OPAQUE_MASK, ray);
    proceed_masked(query, ALPHA_BUDGET_SECONDARY);
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return env_radiance(direction, 0.0) * frame.ibl.z;
    float3 at = from + direction * query.CommittedRayT();
    float3 seen = eye_of_world(at);
    if (shown_in_picture(at, seen)) return backdrop_at(seen, 0.0);
    uint record = committed_record(query);
    return records[record].base.rgb * backdrop_at(float3(0.0, 0.0, -1.0), last) + records[record].emissive.rgb;
}

// The light through the glass at `eye` (eye space) with the shading normal `n`, seen along `-v`, and the vertices' normal `outward`: what
// transmitted_light answers, with the ray followed through the glass of the ray scene.  False, and `through` is no answer, where the ray meets no
// glass after the fragment, as of a sheet with one side and of glass the scene does not hold, and where the fragment is of a thin wall.
bool followed_light(float3 n, float3 v, float3 eye, float3 outward, float3 albedo, float roughness, float3 f0, float f90, float n_dot_v,
                    out float3 through) {
    through = float3(0.0);
    if (mapping.glass.z <= 0.0) return false;
    float ior = max(mapping.glass.y, 1.0);
    float3 sigma = mapping.attenuation.w > 0.0
        ? -log(clamp(mapping.attenuation.rgb, float3(1e-4), float3(1.0))) / mapping.attenuation.w : float3(0.0);
    float3x3 turn = (float3x3)frame.eye_to_world;
    float3 position = mul(frame.eye_to_world, float4(eye, 1.0)).xyz;
    // Far enough past a surface not to meet it again in single precision, and not past the far side of a wall a millimetre thick.
    float3 extent = abs(position);
    float lift = 2e-5 * max(length(eye), max(extent.x, max(extent.y, extent.z)));
    position -= mul(turn, normalize(outward)) * lift;
    float3 direction = normalize(mul(turn, refract(-v, n, 1.0 / max(ior, 1.0001))));
    float3 share = float3(1.0);
    bool inside = true;
    float3 end = float3(0.0);
    float3 mirrored = float3(0.0);
    bool left = true;
    bool met_any = false;
    uint width, height, levels;
    backdrop_map.GetDimensions(0, width, height, levels);
    float last = float(levels - 1u);
    for (int surface = 0; surface <= GLASS_SURFACES; surface++) {
        RayDesc ray;
        ray.Origin = position;
        ray.Direction = direction;
        ray.TMin = 0.0;
        ray.TMax = ray_shadows.reach.y;
        RayQuery<ALPHA_RAY_FLAGS> query;
        query.TraceRayInline(ray_scene, RAY_FLAG_NONE, surface == GLASS_SURFACES ? OPAQUE_MASK : GLASS_MASK | OPAQUE_MASK, ray);
        proceed_masked(query, ALPHA_BUDGET_SECONDARY);
        if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) break;
        met_any = true;
        float met = query.CommittedRayT();
        if (inside) share *= exp(-sigma * met);
        end = position + direction * met;
        uint record = committed_record(query);
        if (records[record].rows[5].w < 0.5) {
            left = false;
            break;
        }
        uint2 where = records[record].geometry.xy;
        uint first = where.y + 3u * query.CommittedPrimitiveIndex();
        HitVertex a = hit_vertex_at(where.x + hit_indices[first]);
        HitVertex b = hit_vertex_at(where.x + hit_indices[first + 1u]);
        HitVertex c = hit_vertex_at(where.x + hit_indices[first + 2u]);
        float2 weights = query.CommittedTriangleBarycentrics();
        float3x4 placed = query.CommittedObjectToWorld3x4();
        float3x4 unplaced = query.CommittedWorldToObject3x4();
        float3 flat = normalize(cross(mul(placed, float4(b.position - a.position, 0.0)), mul(placed, float4(c.position - a.position, 0.0))));
        float3 smooth = a.normal * (1.0 - weights.x - weights.y) + b.normal * weights.x + c.normal * weights.y;
        float3 normal = normalize(smooth.x * unplaced[0].xyz + smooth.y * unplaced[1].xyz + smooth.z * unplaced[2].xyz);
        // The vertices' normals say which side is outside.  A surface that leads into glass the ray is in already, or out of glass it is not in, is
        // the one the ray starts from, met again: by the rays of the pixels beside an edge, which start off the surface, and by rounding.
        bool leaving = dot(dot(flat, normal) < 0.0 ? -flat : flat, direction) > 0.0;
        if (leaving != inside && records[record].rows[5].w < 1.5) {
            position = end + direction * lift;
            continue;
        }
        // Both normals toward where the ray comes from.
        if (dot(flat, direction) > 0.0) flat = -flat;
        if (dot(normal, flat) < 0.0) normal = -normal;
        if (dot(normal, direction) > -1e-3) normal = flat;
        float cosine = -dot(normal, direction);
        float met_ior = max(records[record].rows[4].w, 1.0001);
        if (records[record].rows[5].w > 1.5) {
            // Both sides of the wall reflect, and what goes to and fro between them.
            float side = glass_reflects(met_ior, cosine);
            float wall = 2.0 * side / (1.0 + side);
            mirrored += share * wall * mirrored_in_glass(end + flat * lift, reflect(direction, normal), last);
            share *= 1.0 - wall;
            position = end - flat * lift;
            continue;
        }
        float3 bent = refract(direction, normal, inside ? met_ior : 1.0 / met_ior);
        if (dot(bent, bent) < 0.5) {
            direction = reflect(direction, normal);
            position = end + flat * lift;
            continue;
        }
        bent = normalize(bent);
        float back = glass_reflects(met_ior, inside ? -dot(normal, bent) : cosine);
        mirrored += share * back * mirrored_in_glass(end + flat * lift, reflect(direction, normal), last);
        share *= 1.0 - back;
        direction = bent;
        position = end - flat * lift;
        inside = !inside;
        if (inside) sigma = records[record].rows[4].xyz;
    }
    float3 seen = eye_of_world(left ? position + direction * ray_shadows.reach.y : end);
    // Where the glass draws the picture together, a pixel of it covers as many of the picture's as neighbouring pixels are apart there.
    float2 place = place_in_picture(seen) * float2(float(width), float(height));
    float spread = max(length(ddx(place)), length(ddy(place)));
    float mip = max(roughness * clamp(ior * 2.0 - 2.0, 0.0, 1.0) * last, min(log2(max(spread, 1.0)), WIDEST_SPREAD));
    float3 behind;
    if (left && !in_picture(seen)) {
        behind = env_radiance(direction, roughness) * frame.ibl.z;
    } else {
        // What something hides from the eye there is taken to be as bright as what is straight behind the glass, as a surface behind the eye is,
        // and a surface out of the picture as the picture's edge toward it.
        bool hidden = !left && in_picture(seen) && !shown_in_picture(end, seen);
        behind = backdrop_at(seen.z < 0.0 && !hidden ? seen : eye, mip);
    }
    float2 table = env_brdf_approx(n_dot_v, roughness);
    through = (behind * share + mirrored) * albedo * (float3(1.0) - (f0 * table.x + f90 * table.y));
    return met_any;
}

#endif
