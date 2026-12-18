// Ambient occlusion traced by ray query, at half resolution (passes/webgpurayocclusion.py), in place of the horizon
// search of gtao.slang: rays from each pixel over its hemisphere, weighted by the cosine of their angle to the normal,
// each against the frame's ray scene as far as the occlusion radius.  An occluder counts whole as far as the share of
// the radius gtao.slang's falloff leaves, and then fades to nothing at the radius.  The output is gtao.slang's:
// visibility in alpha and the bent normal, the mean open direction in view space, in rgb as 0.5 + 0.5 * direction.
// ao_resolve.slang filters the grain of so few rays.
//
// `checkerboard_compute` traces half the pixels a frame, in a checkerboard that swaps each frame: a thread traces one pixel of a pair
// side by side in a row and writes UNTRACED to the other, which ao_resolve.slang fills from the pixels about it and the frames before.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;

#include "_screen_compute.slang"
#include "_gbuffer_view.slang"
#include "_ao.slang"
#include "_gradient_noise.slang"
#include "_geometric_normal.slang"

struct OcclusionRays {
    float4x4 eye_to_world;
    // x: how far a ray starts off a surface, in world units
    float4 reach;
};

[[vk::binding(0, 2)]] RaytracingAccelerationStructure ray_scene;
[[vk::binding(1, 2)]] ConstantBuffer<OcclusionRays> occlusion_rays;
// The hit records, vertices, indices and textures and the sampler that reads them, bindings 2 to 6 (_ray_alpha.slang).
#define RAY_ALPHA_GROUP 2
#define RAY_ALPHA_BASE 2
#include "_ray_alpha.slang"

static const int RAYS = 1;
// The surfaces that occlude: those the rays that are samples of an estimate meet (_ray_alpha.slang, webgpurays.THINNED_SEEN).
static const uint SEEN = THINNED_SEEN;
static const float GOLDEN = 0.618034;
// What a pixel the checkerboard does not trace this frame holds: no bent normal of unit length encodes to three zeros.
static const float4 UNTRACED = float4(0.0, 0.0, 0.0, 0.0);

[[vk::binding(1, 0)]] [[vk::image_format("rgba8")]] RWTexture2D<float4> occlusion;

// The rays of the pixel of the half-size target at `clip`, whose directions are drawn from the noise at `noise_at` in the frame
// `frame_noise` of the sequence: a pixel's own place and frame where every pixel traces, and where a checkerboard does, its place
// among the pixels that trace and the count of the frames it has traced, so that they draw from the noise as a whole grid would.
float4 trace_at(float2 clip, float2 noise_at, float frame_noise) {
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(clip.x), half_height - 1 - int(clip.y)) * 2;
    float depth = depth_at(pixel);
    float kind = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    if (kind < 0.5 || depth >= 1.0) return float4(0.5, 0.5, 1.0, 1.0);
    float3 n = view_normal_at(pixel);
    float3 p = view_position(ao.inverse_projection, (float2(pixel) + 0.5) * ao.sizes.xy, depth);
    // The triangle's own normal: a ray below it would start inside the surface, which a normal map's tilt asks for.
    float3 flat_normal = geometric_normal(ao.inverse_projection, ao.sizes.xy, pixel, p, n);
    float radius = ao.params.x;
    float falloff_from = radius * (1.0 - ao.params.y);

    float3 up = float3(1.0, 0.0, 0.0);
    if (abs(n.z) < 0.99) up = float3(0.0, 0.0, 1.0);
    float3 tangent = normalize(cross(up, n));
    float3 bitangent = cross(n, tangent);
    float2 start = float2(gradient_noise(noise_at + 5.588238 * frame_noise), gradient_noise(noise_at.yx * 1.3 + 7.31 * frame_noise + 19.0));

    // The surface is found from the depth buffer, whose precision falls with distance, so the rays start further off it there.
    float3 origin_eye = p + flat_normal * max(occlusion_rays.reach.x, 0.001 * -p.z);
    float3 origin = mul(occlusion_rays.eye_to_world, float4(origin_eye, 1.0)).xyz;
    float hidden = 0.0;
    float3 open_sum = float3(0.0);
    for (int number = 0; number < RAYS; number++) {
        float2 u = float2(frac(start.x + float(number) / float(RAYS)), frac(start.y + GOLDEN * float(number)));
        float across = sqrt(u.x);
        float turn = 2.0 * PI * u.y;
        float3 direction = across * cos(turn) * tangent + across * sin(turn) * bitangent + sqrt(max(1.0 - u.x, 0.0)) * n;
        float taken = 0.0;
        if (dot(direction, flat_normal) > 0.0) {
            RayDesc ray;
            ray.Origin = origin;
            ray.Direction = normalize(mul(occlusion_rays.eye_to_world, float4(direction, 0.0)).xyz);
            ray.TMin = 0.0;
            ray.TMax = radius;
            RayQuery<ALPHA_RAY_FLAGS> query;
            query.TraceRayInline(ray_scene, RAY_FLAG_NONE, SEEN, ray);
            proceed_masked(query, ALPHA_BUDGET_SECONDARY);
            if (query.CommittedStatus() == COMMITTED_TRIANGLE_HIT) {
                taken = clamp((radius - query.CommittedRayT()) / max(radius - falloff_from, 1e-4), 0.0, 1.0);
            }
        }
        hidden += taken;
        open_sum += (1.0 - taken) * direction;
    }
    float visibility = 1.0 - hidden / float(RAYS);
    float3 bent = n;
    if (dot(open_sum, open_sum) > 1e-6) bent = normalize(open_sum);
    return float4(bent * 0.5 + 0.5, visibility);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void trace_compute(uint3 id : SV_DispatchThreadID) {
    if (outside(occlusion, id.xy)) return;
    float2 clip = texel_centre(id.xy);
    occlusion[id.xy] = trace_at(clip, float2(clip.x, float((depth_size().y + 1) / 2) - clip.y), ao.params.z);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void checkerboard_compute(uint3 id : SV_DispatchThreadID) {
    uint width, height;
    occlusion.GetDimensions(width, height);
    if (id.y >= height) return;
    uint parity = (id.y + uint(ao.params.z)) & 1u;
    uint2 traced = uint2(2u * id.x + parity, id.y);
    uint2 skipped = uint2(2u * id.x + 1u - parity, id.y);
    if (traced.x < width) occlusion[traced] = trace_at(texel_centre(traced), float2(texel_centre(id.xy).x, float(height) - texel_centre(id.xy).y), floor(ao.params.z * 0.5));
    if (skipped.x < width) occlusion[skipped] = UNTRACED;
}
