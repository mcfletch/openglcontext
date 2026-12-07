// Diffuse global illumination traced by ray query, at half resolution (passes/webgpuraygi.py): a ray from each pixel over
// the cosine-weighted hemisphere of its normal, and the light that arrives along it.  A ray is first walked through the
// nearest-depth pyramid of the frame's depth; where it meets the front of a surface the screen shows, the colour the frame
// before gave that surface is the light.  A ray that leaves the screen, finds only the back of what the screen shows or
// passes behind it is traced against the frame's ray scene.  A hit there that was on the screen a frame ago takes the colour it
// had.  Any other hit is shaded where the ray meets it (_rt_scene_hit.slang): its emission, the frame's lights with a ray toward each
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
[[vk::binding(6, 1)]] Texture2D<float4> cache;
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
// The bounce light is averaged over the frames and the pixels about it, so a hit shades fewer lights than a reflection does.
#define SELECT_TOP 2
#define SELECT_PICKS 2
#include "_rt_scene_hit.slang"

// The most steps a ray takes through the pyramid before it is traced against the ray scene.
static const int SCREEN_STEPS = 24;

// What the pass is asked for, beside the camera's and the frame's blocks.
struct GiView {
    // x: the rays a pixel, y: the intensity, z: the side of a cell of the cache in metres, w: the emissive channel from which a shape's lamps give its light, 0 for none
    float4 params;
    // xyz: the first cell of the window of the cache, w: 1 where the cache of the frame before can be read
    float4 window;
    // xyz: the first cell of that window a frame before, w: the weight of a new sample of a probe
    float4 before;
    // the cells of the window each way
    float4 dims;
};

[[vk::binding(13, 2)]] ConstantBuffer<GiView> gi_view;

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
    int2 seen_pixel = clamp(int2(ray.xy * float2(extent)), int2(0), extent - int2(1));
    float surface_depth = depth_at(seen_pixel);
    // A hit behind a surface by more than its thickness is the ray passing under it.
    if (eye_distance(min(ray.z, 0.999999)) - eye_distance(surface_depth) > ssr.params.y) return false;
    // The back of a surface, which the screen does not show the light on.
    if (dot(view_normal_at(seen_pixel), direction) > 0.0) return false;
    float3 hit_eye = view_position(ssr.inverse_projection, ray.xy, surface_depth);
    return drawn_before(mul(ray_view.eye_to_world, float4(hit_eye, 1.0)).xyz, colour);
}

// The irradiance cache: a grid of probes about the camera, each six texels of the atlas `cache`, the light that arrives from the cell's
// centre along each of +x, -x, +y, -y, +z and -z (the mean radiance over the cosine-weighted hemisphere of that face, with the probe's
// validity in alpha).  A cell is a place in the world and its texels are those its coordinates wrap to, so a window that follows the
// camera writes only the cells it takes in.  A lookup is valid in the window of the cache it reads.
static float3 lookup_first = float3(0.0);
static bool lookup_usable = false;

// `light` where it is finite, and none where it is not: the cache is read from half float textures.
float3 finite(float3 light) {
    return all(isfinite(light)) ? light : float3(0.0);
}

float3 positive_modulo(float3 value, float3 span) {
    return value - span * floor(value / span);
}

// The light that arrives at `position` on a surface facing `normal`, from the eight probes about it weighted by distance, by the
// share of each one's faces that face along `normal`, and by whether it is outside geometry.
float3 cache_irradiance(float3 position, float3 normal) {
    if (!lookup_usable) return float3(0.0);
    float3 dims = gi_view.dims.xyz;
    int rows = int(dims.z);
    float cell = gi_view.params.z;
    float3 found = position / cell - 0.5;
    float3 base = floor(found);
    float3 across = found - base;
    float3 squared = normal * normal;
    int3 faces = int3(normal.x < 0.0 ? 1 : 0, normal.y < 0.0 ? 3 : 2, normal.z < 0.0 ? 5 : 4);
    float3 sum = float3(0.0);
    float total = 0.0;
    for (int corner = 0; corner < 8; corner++) {
        float3 offset = float3(float(corner & 1), float((corner >> 1) & 1), float((corner >> 2) & 1));
        float3 at = base + offset;
        float3 inside = at - lookup_first;
        if (any(inside < float3(0.0)) || any(inside >= dims)) continue;
        float3 shares = lerp(float3(1.0) - across, across, offset);
        int3 wrapped = int3(positive_modulo(at, dims));
        int2 start = int2(wrapped.x * 6, wrapped.z + rows * wrapped.y);
        float4 x = cache.Load(int3(start.x + faces.x, start.y, 0));
        float4 y = cache.Load(int3(start.x + faces.y, start.y, 0));
        float4 z = cache.Load(int3(start.x + faces.z, start.y, 0));
        // A probe behind the surface is on the far side of what the surface is part of, a wall or a ceiling, in another room, and its
        // light is not the surface's: it counts for little, and for less the further behind it is.
        float3 toward = normalize((at + 0.5) * cell - position);
        float facing = clamp(0.5 + 0.5 * dot(toward, normal), 0.0, 1.0);
        float weight = shares.x * shares.y * shares.z * (facing * facing + 0.02) * (squared.x * x.a + squared.y * y.a + squared.z * z.a);
        sum += weight * (squared.x * x.rgb + squared.y * y.rgb + squared.z * z.rgb);
        total += weight;
    }
    return total > 1e-3 ? finite(sum / total) : float3(0.0);
}

// The light that arrives along the world ray from `origin` along `direction`: the colour the frame before gave what it meets where
// `use_history` and it was on the screen, else the light of what it meets shaded here (its emission, the frame's lights with a ray
// toward each that casts, and the light the cache holds for what it receives from the surfaces about it), or the environment's where it meets
// nothing within the range.  The footprint a hit's textures are read at is `width_base` and `width_slope` a metre of the ray.
// `distance` is how far the ray went and `from_back` whether it met the back of a surface first.
float3 radiance_along(float3 origin, float3 direction, float width_base, float width_slope, bool use_history, out float distance, out bool from_back) {
    distance = ssr.params.w;
    from_back = false;
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = direction;
    ray.TMin = 0.0;
    ray.TMax = ssr.params.w;
    RayQuery<RAY_FLAG_FORCE_OPAQUE> query;
    query.TraceRayInline(ray_scene, RAY_FLAG_NONE, SEEN, ray);
    query.Proceed();
    if (query.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return env_irradiance(direction) * frame.display.x;
    distance = query.CommittedRayT();
    from_back = !query.CommittedTriangleFrontFace();
    float3 position = origin + direction * distance;
    float3 colour;
    // The colour a hit had on the screen holds its emission, which is not light where lamps give it: those of a shape that glows
    // as much as the lamps' threshold.
    float3 glow = records[query.CommittedInstanceID()].emissive.rgb;
    bool counted = gi_view.params.w <= 0.0 || max(glow.r, max(glow.g, glow.b)) < gi_view.params.w;
    if (use_history && counted && drawn_before(position, colour)) return colour;
    Hit hit = build_hit(query.CommittedInstanceID(), query.CommittedPrimitiveIndex(), query.CommittedTriangleBarycentrics(),
                        query.CommittedObjectToWorld3x4(), query.CommittedWorldToObject3x4(), direction);
    ambient_share = 0.0;
    emitted_share = counted ? 1.0 : 0.0;
    float3 direct = shade_hit(hit, position, direction, width_base + distance * width_slope);
    // The probes are read a little off the surface, as a surface is lit a little off its own.
    return direct + hit_diffuse * cache_irradiance(position + hit.normal * (0.3 * gi_view.params.z), hit.normal);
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
    // A normal that is not a direction would send every ray of the pixel nowhere.
    if (!all(isfinite(n)) || dot(n, n) < 0.5) return float4(0.0);
    // A ray below the triangle itself, which a normal map's tilt can ask for, would start inside the surface.
    float3 flat_normal = geometric_normal(ssr.inverse_projection, ssr.sizes.xy, pixel, p, n);
    // The surface is found from the depth buffer, whose precision falls with distance, so the ray starts further off it there.
    float3 start = p + flat_normal * max(ray_view.reach.x, 0.001 * -p.z);
    float3 origin = mul(ray_view.eye_to_world, float4(start, 1.0)).xyz;
    lookup_first = gi_view.window.xyz;
    lookup_usable = true;

    hit_pixel = uint2(input.clip.xy);
    float2 at = float2(input.clip.x, float(half_height) - input.clip.y);
    float2 spread = float2(gradient_noise(at), gradient_noise(at.yx * 1.7 + 11.0));
    int rays = max(int(gi_view.params.x + 0.5), 1);
    float3 sum = float3(0.0);
    for (int number = 0; number < rays; number++) {
        // The pixel's own offset, stepped along a low-discrepancy sequence by the frame's number and the ray's.
        float2 u = frac(spread + (ssr.params.z + 0.5 * float(number)) * float2(GOLDEN_X, GOLDEN_Y));
        float3 direction = cosine_direction(n, u);
        if (dot(direction, flat_normal) <= 0.0) direction = reflect(direction, flat_normal);
        float3 light;
        if (gi_view.params.w < 0.5 || !screen_hit(start, direction, light)) {
            float distance;
            bool from_back;
            // The footprint widens with the distance from the camera, by the angle of a pixel.
            light = radiance_along(origin, normalize(mul(ray_view.eye_to_world, float4(direction, 0.0)).xyz), -p.z * ray_view.reach.w,
                                   ray_view.reach.w, true, distance, from_back);
        }
        sum = sum + limited_sample(light, 32.0);
    }
    return float4(sum * (gi_view.params.y / float(rays)), 1.0);
}

// The cache, a texel of it a draw: the probe's cell from the texel, one ray over the cosine-weighted hemisphere of the face, blended
// into what the texel held where its cell was in the window a frame before.  The alpha is whether the probe is outside geometry, which a ray
// that meets the back of a surface first says it is not.
[shader("fragment")]
float4 cache_fragment(Screen input) : SV_Target {
    float3 dims = gi_view.dims.xyz;
    int rows = int(dims.z);
    int2 texel = int2(input.clip.xy);
    hit_pixel = uint2(texel);
    int face = texel.x % 6;
    float3 wrapped = float3(float(texel.x / 6), float(texel.y / rows), float(texel.y % rows));
    float3 first = gi_view.window.xyz;
    float3 cell_at = first + positive_modulo(wrapped - first, dims);
    float3 inside_before = cell_at - gi_view.before.xyz;
    bool kept = gi_view.window.w > 0.5 && all(inside_before >= float3(0.0)) && all(inside_before < dims);
    float4 old = kept ? cache.Load(int3(texel, 0)) : float4(0.0);
    old = float4(finite(old.rgb), old.a);

    float3 axis = float3(0.0);
    axis[face / 2] = (face % 2 == 0) ? 1.0 : -1.0;
    float3 centre = (cell_at + 0.5) * gi_view.params.z;
    float2 spread = float2(gradient_noise(float2(texel)), gradient_noise(float2(texel).yx * 1.7 + 11.0));
    float2 u = frac(spread + ssr.params.z * float2(GOLDEN_X, GOLDEN_Y));
    lookup_first = gi_view.before.xyz;
    lookup_usable = gi_view.window.w > 0.5;
    float distance;
    bool from_back;
    float3 light = radiance_along(centre, cosine_direction(axis, u), 0.0, 0.5, false, distance, from_back);
    float4 sample = float4(limited_sample(light, 32.0), from_back ? 0.0 : 1.0);
    return kept ? lerp(old, sample, gi_view.before.w) : sample;
}
