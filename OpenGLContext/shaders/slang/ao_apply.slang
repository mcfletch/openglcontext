// Ambient occlusion applied to a lit frame, ao_apply.frag in Slang (passes/webgpuambientocclusion.py). The G-buffer pass kept the
// image-based diffuse and specular light each surface reflects before any occlusion; this takes the part of each the
// occlusion hides out of the colour. Diffuse is scaled by the visibility with Jimenez's multi-bounce approximation,
// specular by the overlap of the visibility cone around the bent normal and the cone of the specular lobe around the
// reflection (Oat and Sander, "Ambient Aperture Lighting", 2007).
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;
[[vk::binding(2, 1)]] Texture2D<float4> g_normal;
[[vk::binding(3, 1)]] Texture2D<float4> g_surface;
[[vk::binding(4, 1)]] Texture2D<float4> g_diffuse;
[[vk::binding(5, 1)]] Texture2D<float4> g_specular;
[[vk::binding(6, 1)]] Texture2D<float4> occlusion;
// The triangle's normal and the distance of each texel's surface (rt_gi_guide.slang), which the upsample weighs the texels by.
[[vk::binding(7, 1)]] Texture2D<float4> flat_guide;

#include "_fullscreen.slang"
#include "_gbuffer_view.slang"
#include "_ao.slang"
#include "_geometric_normal.slang"
#include "_upsample.slang"

float multi_bounce(float visibility, float albedo) {
    float a = 2.0404 * albedo - 0.3324;
    float b = -4.7951 * albedo + 0.6417;
    float c = 2.7552 * albedo + 0.6903;
    return max(visibility, ((visibility * a + b) * visibility + c) * visibility);
}

// The area of the overlap of two caps of half-angles a and b, their axes delta apart, as a share of a cap of half-angle b.
float cap_overlap(float a, float b, float delta) {
    float low = abs(a - b);
    float whole = 2.0 * PI * (1.0 - cos(min(a, b)));
    if (delta >= a + b) return 0.0;
    float t = 0.0;
    if (delta > low) t = (delta - low) / max(a + b - low, 1e-4);
    float share = smoothstep(0.0, 1.0, 1.0 - t);
    return share * whole / max(2.0 * PI * (1.0 - cos(b)), 1e-4);
}

float eye_distance(float depth) {
    return -view_position(ao.inverse_projection, float2(0.5), depth).z;
}

[shader("fragment")]
float4 apply_fragment(Screen input) : SV_Target {
    int2 texel = int2(input.clip.xy);
    int2 pixel = flip_row(texel);
    float4 colour = scene.Load(int3(texel, 0));
    float4 surface = g_surface.Load(int3(texel, 0));
    float kind = surface.b * 255.0;
    float depth = scene_depth.Load(int3(texel, 0));
    if (kind < 0.5 || depth >= 1.0) return colour;
    float3 n = view_normal_at(pixel);
    float z = eye_distance(depth);
    UpsampleCentre here = upsample_centre(ao.inverse_projection, ao.sizes.xy, pixel, n);

    // The occlusion target is half the scene's size: its four nearest texels, weighted by how near they are
    // and how alike their surface is, so the occlusion does not bleed across a depth edge.
    uint width, height;
    occlusion.GetDimensions(width, height);
    int2 limit = int2(int(width), int(height)) - int2(1);
    float2 half_position = float2(pixel) * 0.5;
    int2 base = int2(floor(half_position));
    float2 f = half_position - float2(base);
    float visibility = 0.0;
    float3 bent = float3(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            int2 at = clamp(base + int2(dx, dy), int2(0), limit);
            float bilinear = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            float w = bilinear * upsample_weight_guided(here, ao.inverse_projection, ao.sizes.xy, at, flat_guide.Load(int3(at.x, limit.y - at.y, 0))) + 1e-5;
            float4 taken = occlusion.Load(int3(at.x, limit.y - at.y, 0));
            visibility = visibility + w * taken.a;
            bent = bent + w * (taken.rgb * 2.0 - 1.0);
            total = total + w;
        }
    }
    visibility = pow(clamp(visibility / total, 0.0, 1.0), ao.params.w);
    if (dot(bent, bent) > 1e-8) bent = normalize(bent);
    else bent = n;
    // A surface seen edge on has too little of its area in a pixel for the search to read: its occlusion
    // fades out as the angle between its normal and the view closes to a right angle.
    float2 centre = (float2(pixel) + 0.5) * ao.sizes.xy;
    float3 position = view_position(ao.inverse_projection, centre, depth);
    visibility = lerp(1.0, visibility, smoothstep(0.0, 0.12, dot(n, normalize(-position))));
    // Where nothing occludes, the bent normal is the normal; it leans only as far as the occlusion says.
    bent = normalize(lerp(n, bent, smoothstep(0.0, 0.3, 1.0 - visibility)));

    float diffuse_visible = multi_bounce(visibility, surface.a);
    float specular_visible = 1.0;
    if (kind < 4.5) {
        float3 r = reflect(normalize(position), n);
        float lobe = clamp(0.5 * PI * surface.r, 0.05, 0.5 * PI);
        float cone = asin(sqrt(clamp(visibility, 0.0, 1.0)));
        float delta = acos(clamp(dot(bent, r), -1.0, 1.0));
        // Against what the lobe overlaps of an open hemisphere: the part of a lobe that points below the
        // surface is not occlusion.
        float open_overlap = cap_overlap(0.5 * PI, lobe, acos(clamp(dot(n, r), -1.0, 1.0)));
        specular_visible = clamp(cap_overlap(cone, lobe, delta) / max(open_overlap, 1e-3), 0.0, 1.0);
    }
    float3 diffuse = g_diffuse.Load(int3(texel, 0)).rgb;
    float3 specular = g_specular.Load(int3(texel, 0)).rgb;
    float3 result = colour.rgb - (1.0 - diffuse_visible) * diffuse - (1.0 - specular_visible) * specular;
    return float4(max(result, float3(0.0)), colour.a);
}
