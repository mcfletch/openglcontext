// Diffuse global illumination traced by ray query, at half resolution (passes/webgpuraygi.py): a ray from each pixel over
// the cosine-weighted hemisphere of its normal, and the light that arrives along it.  A ray is first walked through the
// nearest-depth pyramid of the frame's depth; where it meets the front of a surface the screen shows, the colour the frame
// before gave that surface is the light.  A ray that leaves the screen, finds only the back of what the screen shows or
// passes behind it is traced against the frame's ray scene.  A hit there that was on the screen a frame ago takes the colour it
// had.  Any other hit is shaded where the ray meets it (_rt_hit.slang): its emission, the frame's lights with a ray toward each
// that casts, the share of the environment that reaches it, and the light the pixel the ray left received a frame ago, times the
// hit's diffuse colour, for what the hit receives from the surfaces about it.  A ray that leaves the scene, or goes farther than
// the range, brings the environment's diffuse light from its direction, so that a surface nothing stands near is lit as the
// environment alone lights it.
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
[[vk::binding(6, 1)]] Texture2D<float4> previous_light;
[[vk::binding(7, 1)]] SamplerState linear_sampler;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ssr.slang"
#include "_gradient_noise.slang"
#include "_frame.slang"
#include "_geometric_normal.slang"

static const float PI = 3.14159265358979;
static const float INV_PI = 0.31830988618379;

#include "_brdf_terms.slang"
#include "_ssr_march.slang"
#include "_rt_hit.slang"

// The most steps a ray takes through the pyramid before it is traced against the ray scene.
static const int SCREEN_STEPS = 24;

// What the pass is asked for, beside the camera's and the frame's blocks.
struct GiView {
    // x: the rays a pixel, y: the intensity
    float4 params;
};

[[vk::binding(12, 2)]] ConstantBuffer<GiView> gi_view;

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

// The light the frame before gave what the ray meets on the screen, found by walking the ray through the pyramid, where it meets
// the front of a surface it is in front of by no more than the thickness.
bool screen_hit(float3 start, float3 direction, out float3 colour) {
    colour = float3(0.0);
    if (ssr.history.x < 0.5) return false;
    float reach = ssr.params.w;
    if (direction.z > 0.0) reach = min(reach, max(-start.z - 0.05, 0.0) / direction.z);
    float3 s0 = screen_of(start);
    float3 s1 = screen_of(start + direction * reach);
    float3 d = s1 - s0;
    // The ray comes towards the camera or lies in the plane of the screen.
    if (d.z <= 1e-7 || reach <= 0.0) return false;
    float3 ray;
    if (!march_pyramid(s0, s1, min(int(ssr.history.y), SCREEN_STEPS), ray)) return false;
    int2 extent = depth_size();
    int2 hit_pixel = clamp(int2(ray.xy * float2(extent)), int2(0), extent - int2(1));
    float surface_depth = depth_at(hit_pixel);
    // A hit behind a surface by more than its thickness is the ray passing under it.
    if (eye_distance(min(ray.z, 0.999999)) - eye_distance(surface_depth) > ssr.params.y) return false;
    // The back of a surface, which the screen does not show the light on.
    if (dot(view_normal_at(hit_pixel), direction) > 0.0) return false;
    float3 hit_eye = view_position(ssr.inverse_projection, ray.xy, surface_depth);
    return drawn_before(mul(ray_view.eye_to_world, float4(hit_eye, 1.0)).xyz, colour);
}

// Whether the environment reaches `position`, a point of a surface a ray hit, along a direction in the hemisphere of its normal
// chosen by `u`: the share of the points whose ray goes the whole range is the share of the environment's diffuse light that
// reaches the surface.
float environment_reaches(float3 position, float3 normal, float2 u) {
    RayDesc ray;
    ray.Origin = position + normal * ray_view.reach.x;
    ray.Direction = cosine_direction(normal, u);
    ray.TMin = 0.0;
    ray.TMax = ssr.params.w;
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, SEEN, ray);
    query.Proceed();
    return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
}

// The light that arrives from `direction`, a unit eye-space vector, at the eye-space point `start` of a surface at eye-space depth
// `surface_z`; `u` chooses the ray a hit sends to see whether the environment reaches it, and `received` is the light the
// surface received a frame ago, which stands for what a hit out of the screen's sight receives from the surfaces about it.
float3 gathered(float3 start, float3 direction, float surface_z, float2 u, float3 received) {
    float3 colour;
    if (screen_hit(start, direction, colour)) return colour;
    RayDesc ray;
    ray.Origin = mul(ray_view.eye_to_world, float4(start, 1.0)).xyz;
    ray.Direction = normalize(mul(ray_view.eye_to_world, float4(direction, 0.0)).xyz);
    ray.TMin = 0.0;
    ray.TMax = ssr.params.w;
    RayQuery<RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, SEEN, ray);
    query.Proceed();
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return env_irradiance(ray.Direction) * frame.display.x;
    float distance = query.CommittedRayT();
    float3 position = ray.Origin + ray.Direction * distance;
    if (drawn_before(position, colour)) return colour;
    Hit hit = build_hit(query.CommittedInstanceID(), query.CommittedPrimitiveIndex(), query.CommittedTriangleBarycentrics(),
                        query.CommittedObjectToWorld3x4(), query.CommittedWorldToObject3x4(), ray.Direction);
    // The footprint widens with the distance from the camera, by the angle of a pixel.
    float width = (-surface_z + distance) * ray_view.reach.w;
    ambient_share = environment_reaches(position, hit.normal, u);
    float3 direct = shade_hit(hit, position, ray.Direction, width);
    return direct + hit_diffuse * received;
}

// `light` where it is finite, and none where a degenerate triangle or a division left it infinite or not a number.  The clamp of a
// bright sample turns an infinite one into a number that is not, and that would pass through the frames that accumulate and spread
// over the picture.
float3 finite(float3 light) {
    return all(isfinite(light)) ? light : float3(0.0);
}

// The light the pixel at the eye-space point `p` received in the frame before, from the pyramid's texture of what that frame gathered.
float3 received_before(float3 p) {
    if (ssr.history.x < 0.5) return float3(0.0);
    float4 before = mul(ssr.eye_to_previous, float4(p, 1.0));
    float2 uv = before.xy / before.w * 0.5 + 0.5;
    if (before.w <= 0.0 || any(uv < float2(0.0)) || any(uv > float2(1.0))) return float3(0.0);
    float4 found = previous_light.SampleLevel(linear_sampler, float2(uv.x, 1.0 - uv.y), 0.0);
    return finite(found.rgb);
}

[shader("fragment")]
float4 trace_fragment(Screen input) : SV_Target {
    int2 extent = depth_size();
    int half_height = (extent.y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float kind = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    float depth = depth_at(pixel);
    // Class 5 is a mirror, which shows its reflection alone.
    if (kind < 0.5 || kind > 4.5 || depth >= 1.0) return float4(0.0);
    float3 n = view_normal_at(pixel);
    float3 p = view_position(ssr.inverse_projection, (float2(pixel) + 0.5) * ssr.sizes.xy, depth);
    // A ray below the triangle itself, which a normal map's tilt can ask for, would start inside the surface.
    float3 flat_normal = geometric_normal(ssr.inverse_projection, ssr.sizes.xy, pixel, p, n);
    // The surface is found from the depth buffer, whose precision falls with distance, so the ray starts further off it there.
    float3 start = p + flat_normal * max(ray_view.reach.x, 0.001 * -p.z);

    float2 at = float2(input.clip.x, float(half_height) - input.clip.y);
    float2 spread = float2(gradient_noise(at), gradient_noise(at.yx * 1.7 + 11.0));
    float3 received = received_before(p);
    int rays = max(int(gi_view.params.x + 0.5), 1);
    float3 sum = float3(0.0);
    for (int number = 0; number < rays; number++) {
        // The pixel's own offset, stepped along a low-discrepancy sequence by the frame's number and the ray's.
        float2 u = frac(spread + (ssr.params.z + 0.5 * float(number)) * float2(GOLDEN_X, GOLDEN_Y));
        float3 direction = cosine_direction(n, u);
        if (dot(direction, flat_normal) <= 0.0) direction = reflect(direction, flat_normal);
        float3 radiance = finite(gathered(start, direction, p.z, frac(u.yx + float2(0.37, 0.61)), received));
        // Bright samples are clamped so a firefly does not compound through the frame to frame loop.
        float luminance = dot(radiance, float3(0.2126, 0.7152, 0.0722));
        sum = sum + radiance * min(1.0, 32.0 / max(luminance, 1e-4));
    }
    return float4(sum * (gi_view.params.y / float(rays)), 1.0);
}
