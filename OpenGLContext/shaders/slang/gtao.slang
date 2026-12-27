// Ground-truth ambient occlusion at half resolution, gtao.frag in Slang (Jimenez, Wu, Pesce and Jarabo, "Practical Real-Time
// Strategies for Accurate Indirect Occlusion", 2016): two screen-space slices through each pixel, the horizon found on each
// side of each, and the cosine-weighted visible arc integrated. The output is the visibility in alpha and the bent normal
// (the cosine-weighted mean unoccluded direction, in view space) in rgb as 0.5 + 0.5 * direction.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says, so each texel of the target stands for the pixel the GL pass's does.

[[vk::binding(0, 1)]] DepthTexture2D scene_depth;
[[vk::binding(1, 1)]] Texture2D<float4> g_normal;
[[vk::binding(2, 1)]] Texture2D<float4> g_surface;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ao.slang"
#include "_gradient_noise.slang"
#include "_geometric_normal.slang"

static const int SLICES = 2;
static const int STEPS = 6;

// How far a sample stands above the triangle's plane, 0 in it and 1 from about three degrees up.  A tap is moved to its
// texel's centre, off the slice's line, so a sample of the surface itself can read as above the horizon of a slanted surface.
// Nor does one count that is above by no more than `unsure`, the error of the two points found from the depth buffer.
float above_plane(float3 flat_normal, float3 delta, float dist, float unsure) {
    return saturate(((dot(flat_normal, delta) - unsure) / dist - 0.01) * 20.0);
}

// The centre of the scene's texel that holds `at`: a depth is the depth of its texel's centre.
float2 texel_centre(float2 at) {
    return (floor(at / ao.sizes.xy) + 0.5) * ao.sizes.xy;
}

// The depth of the scene's texel that holds `at`; the edge's texel past the edge.
float horizon_depth(float2 at) {
    int2 extent = depth_size();
    return depth_at(clamp(int2(floor(at / ao.sizes.xy)), int2(0), extent - int2(1)));
}

[shader("fragment")]
float4 search_fragment(Screen input) : SV_Target {
    // The pixel the target's texel stands for is the corner of its 2 x 2 block, so its depth is read there and its position is that pixel's own.
    int half_height = (depth_size().y + 1) / 2;
    int2 pixel = int2(int(input.clip.x), half_height - 1 - int(input.clip.y)) * 2;
    float2 centre = (float2(pixel) + 0.5) * ao.sizes.xy;
    float depth = depth_at(pixel);
    float surface = g_surface.Load(int3(flip_row(pixel), 0)).b * 255.0;
    if (surface < 0.5 || depth >= 1.0) return float4(0.5, 0.5, 1.0, 1.0);
    float3 n = view_normal_at(pixel);
    float3 p = view_position(ao.inverse_projection, centre, depth);
    float3 v = normalize(-p);
    float3 flat_normal = resolved_normal(ao.inverse_projection, ao.sizes.xy, pixel, p, n);
    float unsure = 2.0 * length(view_position(ao.inverse_projection, centre, depth - DEPTH_STEP) - p);
    float radius = ao.params.x;
    float falloff_from = radius * (1.0 - ao.params.y);
    float falloff_mul = -1.0 / max(radius - falloff_from, 1e-4);
    float falloff_add = radius / max(radius - falloff_from, 1e-4);

    // The radius on the screen in pixels, from the vertical scale of the projection.
    float pixel_radius = clamp(radius * ao.projection.y * 0.5 / max(-p.z, 1e-3) / ao.sizes.y, 2.0, 96.0);
    float noise = gradient_noise(float2(input.clip.x, float(half_height) - input.clip.y) + 5.588238 * ao.params.z);
    float noise_step = frac(noise * 3.0 + 0.5 * ao.params.z);

    float visibility = 0.0;
    float open_hemisphere = 0.0;
    float3 bent = float3(0.0);
    float3 bent_open = float3(0.0);
    for (int slice = 0; slice < SLICES; slice++) {
        float phi = (float(slice) + noise) * PI / float(SLICES);
        float2 omega = float2(cos(phi), sin(phi));
        float3 direction = float3(omega, 0.0);
        float3 ortho = direction - dot(direction, v) * v;
        float3 axis = normalize(cross(ortho, v));
        float3 projected_n = n - axis * dot(n, axis);
        float projected_length = length(projected_n);
        float sign_n = float(sign(dot(ortho, projected_n)));
        float cos_n = clamp(dot(projected_n, v) / max(projected_length, 1e-4), 0.0, 1.0);
        float angle_n = sign_n * acos(cos_n);
        float low0 = cos(angle_n + PI * 0.5);
        float low1 = cos(angle_n - PI * 0.5);
        float horizon0 = low0;
        float horizon1 = low1;
        for (int tap = 0; tap < STEPS; tap++) {
            float s = (float(tap) + noise_step) / float(STEPS);
            s = s * s + 0.01;
            float2 offset = omega * s * pixel_radius * ao.sizes.xy;
            float2 at0 = texel_centre(centre + offset);
            float2 at1 = texel_centre(centre - offset);
            float d0 = horizon_depth(at0);
            float d1 = horizon_depth(at1);
            float3 delta0 = float3(0.0);
            if (d0 < 1.0) delta0 = view_position(ao.inverse_projection, at0, d0) - p;
            float dist0 = length(delta0);
            // A sample in the pixel's own texel is the surface itself and says nothing of its horizon.
            if (dist0 > 1e-3) {
                float shc = dot(delta0 / dist0, v);
                shc = lerp(low0, shc, clamp(dist0 * falloff_mul + falloff_add, 0.0, 1.0) * above_plane(flat_normal, delta0, dist0, unsure));
                horizon0 = max(horizon0, shc);
            }
            float3 delta1 = float3(0.0);
            if (d1 < 1.0) delta1 = view_position(ao.inverse_projection, at1, d1) - p;
            float dist1 = length(delta1);
            if (dist1 > 1e-3) {
                float shc = dot(delta1 / dist1, v);
                shc = lerp(low1, shc, clamp(dist1 * falloff_mul + falloff_add, 0.0, 1.0) * above_plane(flat_normal, delta1, dist1, unsure));
                horizon1 = max(horizon1, shc);
            }
        }
        // Too dark at grazing angles without this, as in the reference
        projected_length = lerp(projected_length, 1.0, 0.05);
        float h0 = -acos(clamp(horizon1, -1.0, 1.0));
        float h1 = acos(clamp(horizon0, -1.0, 1.0));
        h0 = angle_n + clamp(h0 - angle_n, -PI * 0.5, PI * 0.5);
        h1 = angle_n + clamp(h1 - angle_n, -PI * 0.5, PI * 0.5);
        float arc0 = (cos_n + 2.0 * h0 * sin(angle_n) - cos(2.0 * h0 - angle_n)) * 0.25;
        float arc1 = (cos_n + 2.0 * h1 * sin(angle_n) - cos(2.0 * h1 - angle_n)) * 0.25;
        visibility = visibility + projected_length * (arc0 + arc1);
        open_hemisphere = open_hemisphere + projected_length * (cos_n + angle_n * sin(angle_n));

        // The cosine-weighted direction over the visible arc [h0, h1], in the plane of v and the slice.
        float3 tangent = normalize(ortho);
        float along_v = 0.5 * (0.5 * (sin(2.0 * h1 - angle_n) - sin(2.0 * h0 - angle_n)) + (h1 - h0) * cos(angle_n));
        float along_t = 0.5 * (-0.5 * (cos(2.0 * h1 - angle_n) - cos(2.0 * h0 - angle_n)) + (h1 - h0) * sin(angle_n));
        bent = bent + projected_length * (along_v * v + along_t * tangent);
        bent_open = bent_open + projected_length * (0.5 * PI) * (cos(angle_n) * v + sin(angle_n) * tangent);
    }
    // As a share of what the same slices give an open hemisphere, which two of them miss 1 by on a slanted surface
    visibility = clamp(visibility / max(open_hemisphere, 1e-4), 0.0, 1.0);
    // Slices through v see the normal's projection, which leans towards v; what the occluders take away
    // from an open hemisphere is added to the normal instead of the sum being used as it is.
    bent = normalize(n + (bent - bent_open) / (float(SLICES) * 0.5 * PI));
    return float4(bent * 0.5 + 0.5, visibility);
}
