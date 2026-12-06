// What traced shadows are traced with (passes/webgpurayshadows.py) and the ray toward a light, for the lit surface
// (_lit_rays.slang) and the shadow pass ahead of it (rt_shadow_mask.slang).  A module includes this after _frame.slang and
// after declaring `RaytracingAccelerationStructure ray_scene`.
#ifndef OGLC_RAY_SHADOW
#define OGLC_RAY_SHADOW

struct RayShadows {
    // x: the lights that cast a traced shadow, a bit each
    uint4 casting;
    // x: how far a ray starts off the surface, y: how far a ray toward a directional light goes, in world units
    float4 reach;
};

// The lights a shadow mask holds, a channel each in the order of their bits.
static const uint MASKED_LIGHTS = 4u;

// The channel of a mask light `index` has, MASKED_LIGHTS or more where the mask holds none of it.
uint mask_channel(uint casting, uint index) {
    return countbits(casting & ((1u << index) - 1u));
}

// 1 where nothing that casts (webgpurays.CASTS) is between `light` and the point `eye` (eye space) lifted `lift` along
// `normal`, 0 where something is.
float ray_to_light(Light light, float4x4 eye_to_world, float3 eye, float3 normal, float lift, float reach) {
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
    if (dot(normal, toward) < -0.05) return 0.0;
    RayDesc ray;
    ray.Origin = mul(eye_to_world, float4(eye + normal * lift, 1.0)).xyz;
    ray.Direction = normalize(mul(eye_to_world, float4(toward, 0.0)).xyz);
    ray.TMin = 0.0;
    ray.TMax = max(distance - 2.0 * lift, 0.0);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, 1u, ray);
    query.Proceed();
    return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
}

#endif
