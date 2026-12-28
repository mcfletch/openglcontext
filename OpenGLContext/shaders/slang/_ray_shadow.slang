// A module whose shadows are samples of a soft shadow that the filter and the frames average (rt_shadow_sampled.slang) defines THINNED_SHADOWS before it
// includes this, and its rays meet what the rays that are samples of an estimate do (_ray_alpha.slang).
// What traced shadows are traced with (passes/device/rayshadows.py) and the ray toward a light, for the lit surface
// (_lit_rays.slang) and the shadow pass ahead of it (rt_shadow_mask.slang).  A module includes this after _frame.slang and
// after declaring `RaytracingAccelerationStructure ray_scene` and defining RAY_ALPHA_GROUP and RAY_ALPHA_BASE (_ray_alpha.slang).
#ifndef OGLC_RAY_SHADOW
#define OGLC_RAY_SHADOW
#include "_gradient_noise.slang"
#include "_ray_alpha.slang"

// The records are made for half the blocks a frame (lights.sampleShare 2).
static const uint SELECTION_SHARED = 1u;
// A pixel that no block shows takes the nearest block's record (lights.sampleNearest).
static const uint SELECTION_NEAREST = 2u;

struct RayShadows {
    // x: the lights that cast a traced shadow of their own, a bit each of the first 32, y: the frame's number, which the choice
    // of the light a pixel traces its sampled shadow toward is made with, z: 1 where the frame has translucent surfaces, whose far side the
    // shadow mask traces from where the light is
    uint4 casting;
    // x: how far a ray starts off the surface, y: how far a ray toward a directional light goes, in world units, z: the lights the shadow mask
    // traces from the depth alone, at most MASKED_LIGHTS (shadowing.maskLights); it traces the ones after from the surfaces' normals,
    // w: how a pixel reads the records of the lights each block of pixels chose, the sum of the SELECTION_ values that hold
    float4 reach;
};

// The placements a ray toward a light meets: those that cast, or where the block's casting.w is 1 the copies of the masked meshes in their place (rayrecords.THINNED_CASTS),
// which are whole opaque cards and are not tested one at a time.
uint shadow_casts(uint4 casting) {
    return casting.w != 0u ? THINNED_CASTS : 1u;
}

// The lights a shadow mask holds, a channel each in the order of their bits: the first MASK_CHANNELS in its first texture and the rest in its
// second.
static const uint MASKED_LIGHTS = 8u;
static const uint MASK_CHANNELS = 4u;

// The lights the shadow mask traces from the depth alone, its first channels.
uint depth_lights(RayShadows shadows) {
    return min(uint(shadows.reach.z + 0.5), MASKED_LIGHTS);
}

// The channel of a mask light `index` has, MASKED_LIGHTS or more where the mask holds none of it.
uint mask_channel(uint casting, uint index) {
    return countbits(casting & ((1u << index) - 1u));
}

// 1 where nothing that casts (rayrecords.CASTS) and passes its alpha test is between `light` and the point `eye` (eye space) lifted `lift` along
// `normal`, 0 where something is.  A ray toward the light of a glowing shape meets what casts and does not glow (light_casts), so that the
// shape does not shadow its own light.
// A surface facing away from the light is in the shadow of itself, unless `through` says the light reaches the far side of such a surface (it is
// translucent): the ray then starts on that side.
float ray_to_light(Light light, float4x4 eye_to_world, float3 eye, float3 normal, float lift, float reach, bool through = false, uint casts = 1u) {
    float3 toward;
    float distance;
    if (int(light.kind.x + 0.5) == 1) {
        toward = normalize(-light.direction.xyz);
        distance = reach;
    } else {
        float3 away = light.position.xyz - eye;
        distance = length(away);
        toward = away / max(distance, 1e-4);
    }
    // A surface facing away from the light is in the shadow of itself: the ray would meet the surface it starts on.
    if (dot(normal, toward) < -0.05) {
        if (!through) return 0.0;
        normal = -normal;
    }
    RayDesc ray;
    ray.Origin = mul(eye_to_world, float4(eye + normal * lift, 1.0)).xyz;
    ray.Direction = normalize(mul(eye_to_world, float4(toward, 0.0)).xyz);
    ray.TMin = 0.0;
    ray.TMax = max(distance - 2.0 * lift, 0.0);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | ALPHA_RAY_FLAGS> query;
#ifdef THINNED_SHADOWS
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, light_casts(light, THINNED_CASTS), ray);
#else
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, light_casts(light, casts), ray);
#endif
    proceed_masked(query);
    return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
}

// An independent number from 0 to 1 for a pixel, frame and `salt`: a PCG hash, for the choices made one light after another as a pixel's
// lights are met.
uint pcg_hash(uint v) {
    uint state = v * 747796405u + 2891336453u;
    uint word = ((state >> ((state >> 28u) + 4u)) ^ state) * 277803737u;
    return (word >> 22u) ^ word;
}

float independent_noise(uint2 pixel, uint seed, uint salt) {
    return float(pcg_hash(pixel.x + pcg_hash(pixel.y + pcg_hash(seed + pcg_hash(salt)))) >> 8) * (1.0 / 16777216.0);
}

// The point of a light's source a ray is aimed at, and the light a pixel's sampled shadow is traced toward, are chosen from numbers that
// are uniform over the pixels and spread evenly among neighbouring ones: interleaved gradient noise, which `seed` moves from frame to
// frame, turned by a different fraction of a turn for each `salt` (the golden ratio's, and the plastic number's for the second number).
float2 sample_noise(uint2 pixel, uint seed, uint salt) {
    float2 moved = float2(pixel) + 5.588238 * float(seed & 63u);
    float turn = float(salt & 4095u);
    float x = frac(gradient_noise(moved) + 0.6180339887 * turn);
    float y = frac(gradient_noise(moved + float2(37.0, 17.0)) + 0.7548776662 * turn);
    return float2(x, y);
}

// As ray_to_light, toward a point of the light's source: a point of the disc of the light's source radius (Light.spot.w) that
// faces the surface, placed by `noise`.  A light with no source radius is a point.
float ray_to_source(Light light, float4x4 eye_to_world, float3 eye, float3 normal, float lift, float reach, float2 noise) {
    if (int(light.kind.x + 0.5) != 1 && light.spot.w > 0.0) {
        float3 axis = normalize(light.position.xyz - eye);
        float3 side = normalize(cross(axis, abs(axis.y) < 0.9 ? float3(0.0, 1.0, 0.0) : float3(1.0, 0.0, 0.0)));
        float3 up = cross(axis, side);
        float angle = 6.2831853 * noise.y;
        light.position.xyz = light.position.xyz + (side * cos(angle) + up * sin(angle)) * (light.spot.w * sqrt(noise.x));
    }
    return ray_to_light(light, eye_to_world, eye, normal, lift, reach);
}

#endif
