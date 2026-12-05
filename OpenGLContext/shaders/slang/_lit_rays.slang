// Shadows traced by ray query (passes/webgpurayshadows.py): a ray from the surface to each light that casts, against the
// frame's shadow casters, in the world.
#ifndef OGLC_LIT_RAYS
#define OGLC_LIT_RAYS
#include "_lit_frame.slang"

struct RayShadows {
    // x: the lights that cast a traced shadow, a bit each
    uint4 casting;
    // x: how far a ray starts off the surface, y: how far a ray toward a directional light goes, in world units
    float4 reach;
};

[[vk::binding(0, 4)]] RaytracingAccelerationStructure ray_scene;
[[vk::binding(1, 4)]] ConstantBuffer<RayShadows> ray_shadows;

// How much of light `index` reaches the surface at `eye` (eye space): 0 where something is between them.
float traced_shadow(uint index, float3 eye, float3 normal) {
    if ((ray_shadows.casting.x & (1u << index)) == 0u) return 1.0;
    Light light = frame.lights[index];
    float3 toward;
    float distance;
    if (int(light.kind.x + 0.5) == 1) {
        toward = normalize(-light.direction.xyz);
        distance = ray_shadows.reach.y;
    } else {
        float3 away = light.position.xyz - eye;
        distance = length(away);
        toward = away / max(distance, 1e-4);
    }
    RayDesc ray;
    ray.Origin = mul(frame.eye_to_world, float4(eye + normal * ray_shadows.reach.x, 1.0)).xyz;
    ray.Direction = normalize(mul(frame.eye_to_world, float4(toward, 0.0)).xyz);
    ray.TMin = 0.0;
    ray.TMax = max(distance - 2.0 * ray_shadows.reach.x, 0.0);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_FORCE_OPAQUE> query;
    // The mask of the placements that cast (webgpurays.CASTS).
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, 1u, ray);
    query.Proceed();
    return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
}

#endif
