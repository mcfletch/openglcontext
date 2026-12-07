// Which probes of the traced bounce light's irradiance cache can see their neighbours (passes/webgpuraygi.py): a texel of the atlas a probe
// has for each of its six faces holds 1 where nothing of the ray scene is between the probe's centre and the centre of its neighbour along that face's
// axis, and 0 where something is.  A lookup of the cache among the eight probes about a point reads the links of the edges between them to
// leave out the probes a wall separates from the side the point is on.
//
// spirv only

#include "_fullscreen.slang"
#include "_gi_view.slang"

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;

// The mask of the placements the rays see (rt_gi.slang's SEEN).
static const uint SEEN_MASK = 2u;

[shader("fragment")]
float4 links_fragment(Screen input) : SV_Target {
    int face;
    float3 cell = cell_of_texel(int2(input.clip.xy), face);
    float3 from = (cell + 0.5) * gi_view.params.z;
    float3 across = face_axis(face) * gi_view.params.z;
    RayDesc ray;
    ray.Origin = from;
    ray.Direction = normalize(across);
    ray.TMin = 0.0;
    ray.TMax = length(across);
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, SEEN_MASK, ray);
    query.Proceed();
    return query.CommittedStatus() == COMMITTED_NOTHING ? float4(1.0, 0.0, 0.0, 0.0) : float4(0.0);
}
