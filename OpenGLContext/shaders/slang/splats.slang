// Gaussian splats (scenegraph/gaussiansplats.py): one splat per instance, a screen-space quad around its 3-sigma ellipse.  The instance's splat
// index comes from the back-to-front order the node keeps; the splat is read from two storage buffers of float4: 3 texels a splat (the centre and
// opacity, then the covariance xx, xy, xz, yy and yz, zz in its own frame) and `harmonic_texels` texels a splat (the spherical-harmonic
// coefficients r, g, b in turn, degree 0 first).  gaussian_splat.vert and gaussian_splat.frag are the GL shaders this follows; the
// covariance is projected with the Jacobian of the perspective (or orthographic) map at the centre, the EWA approximation of Kerbl et al. 2023.

#include "_layer_display.slang"

struct Splats {
    float4x4 model_view;
    // the projection in the device's clip space: x, y and w are the GL projection's
    float4x4 clip;
    // the rotation of the model-view with its columns unit, which turns a view direction back into the splats' frame
    float4x4 turn;
    // x, y: the view's size in pixels, z: the id a pick writes
    float4 viewport;
    // x: the degree 0 to 3, y: the harmonic texels a splat has, z: 1 where the colour is written encoded to sRGB, w: 1 where bloom composites the frame
    float4 shading;
    // the frame's display, which bloom inverts the tone curve of (_layer_display.slang)
    LayerDisplay display;
};

[[vk::binding(0, 0)]] ConstantBuffer<Splats> splats;
[[vk::binding(1, 0)]] StructuredBuffer<float4> geometry;
[[vk::binding(2, 0)]] StructuredBuffer<float4> harmonics;

struct SplatOutput {
    float4 clip : SV_Position;
    // -1 .. 1 across the quad: 3 deviations
    float2 corner : TEXCOORD0;
    nointerpolation float4 color : TEXCOORD1;
};

static const float DILATION = 0.3;
static const float MARGIN = 1.3;
static const float EXTENT = 3.0;

SplatOutput culled() {
    SplatOutput result;
    // beyond the far plane: clipped
    result.clip = float4(0.0, 0.0, 2.0, 1.0);
    result.corner = float2(2.0);
    result.color = float4(0.0);
    return result;
}

// The colour the coefficients give along `dir` (unit, or zero for degree 0 alone), in KHR_gaussian_splatting's basis order and constants.
float3 harmonic_color(uint splat, float3 dir) {
    int degree = int(splats.shading.x + 0.5);
    uint count = uint(splats.shading.y + 0.5);
    float4 texels[12];
    uint first = splat * count;
    for (uint i = 0u; i < count; i++) texels[i] = harmonics[first + i];
    float3 c[16];
    int terms = (degree + 1) * (degree + 1);
    for (int k = 0; k < terms; k++) {
        uint f = uint(3 * k);
        c[k] = float3(texels[f / 4u][f % 4u], texels[(f + 1u) / 4u][(f + 1u) % 4u], texels[(f + 2u) / 4u][(f + 2u) % 4u]);
    }
    float3 color = 0.2820947917738781 * c[0];
    if (degree >= 1) {
        float x = dir.x, y = dir.y, z = dir.z;
        color += 0.4886025119029199 * (-y * c[1] + z * c[2] - x * c[3]);
        if (degree >= 2) {
            float xx = x * x, yy = y * y, zz = z * z;
            color = color + 1.092548430592079 * x * y * c[4]
                  - 1.092548430592079 * y * z * c[5]
                  + 0.31539156525252005 * (2.0 * zz - xx - yy) * c[6]
                  - 1.092548430592079 * x * z * c[7]
                  + 0.5462742152960395 * (xx - yy) * c[8];
            if (degree >= 3) {
                color = color + -0.5900435899266435 * y * (3.0 * xx - yy) * c[9]
                      + 2.890611442640554 * x * y * z * c[10]
                      - 0.4570457994644657 * y * (4.0 * zz - xx - yy) * c[11]
                      + 0.3731763325901154 * z * (2.0 * zz - 3.0 * xx - 3.0 * yy) * c[12]
                      - 0.4570457994644657 * x * (4.0 * zz - xx - yy) * c[13]
                      + 1.445305721320277 * z * (xx - yy) * c[14]
                      - 0.5900435899266435 * x * (xx - 3.0 * yy) * c[15];
            }
        }
    }
    return clamp(color + float3(0.5), float3(0.0), float3(1.0));
}

SplatOutput splat_quad(uint vertex, uint splat, bool shaded) {
    const float2 corners[4] = { float2(-1.0, -1.0), float2(1.0, -1.0), float2(-1.0, 1.0), float2(1.0, 1.0) };
    float4 centre = geometry[3u * splat];
    float4 upper = geometry[3u * splat + 1u];
    float4 lower = geometry[3u * splat + 2u];
    float opacity = centre.w;
    float4 eye = mul(splats.model_view, float4(centre.xyz, 1.0));
    float4 clip = mul(splats.clip, eye);
    bool perspective = splats.clip[3][3] == 0.0;
    if (opacity <= 0.0 || clip.w <= 0.0) return culled();

    // The covariance in eye space: W V W^T.  V is symmetric.
    float3x3 own = float3x3(upper.x, upper.y, upper.z, upper.y, upper.w, lower.x, upper.z, lower.x, lower.y);
    float3x3 w3 = (float3x3)splats.model_view;
    float3x3 v = mul(mul(w3, own), transpose(w3));

    // The two rows of the Jacobian from eye space to pixels.
    float2 focal = float2(splats.clip[0][0], splats.clip[1][1]) * splats.viewport.xy * 0.5;
    float3 row_x;
    float3 row_y;
    if (perspective) {
        float w = -eye.z;
        float2 limit = MARGIN / float2(splats.clip[0][0], splats.clip[1][1]);
        float2 t = clamp(eye.xy / w, -limit, limit);
        row_x = float3(focal.x / w, 0.0, focal.x * t.x / w);
        row_y = float3(0.0, focal.y / w, focal.y * t.y / w);
    } else {
        row_x = float3(focal.x, 0.0, 0.0);
        row_y = float3(0.0, focal.y, 0.0);
    }
    float a = dot(row_x, mul(v, row_x)) + DILATION;
    float b = dot(row_x, mul(v, row_y));
    float c = dot(row_y, mul(v, row_y)) + DILATION;

    // The ellipse's axes at three deviations, the major first.
    float middle = 0.5 * (a + c);
    float radius = sqrt(max(middle * middle - (a * c - b * b), 0.0));
    float major = max(middle + radius, 0.0);
    float minor = max(middle - radius, 0.0);
    float2 along;
    if (abs(b) <= 1e-12 * (abs(a) + abs(c))) {
        along = a >= c ? float2(1.0, 0.0) : float2(0.0, 1.0);
    } else {
        along = normalize(float2(b, major - a));
    }
    float2 axis_major = along * EXTENT * sqrt(major);
    float2 axis_minor = float2(-along.y, along.x) * EXTENT * sqrt(minor);

    // Splats whose whole quad is off screen draw nothing.
    float2 ndc = clip.xy / clip.w;
    float2 reach = (abs(axis_major) + abs(axis_minor)) / (splats.viewport.xy * 0.5);
    if (any(abs(ndc) - reach > float2(1.0))) return culled();

    float2 corner = corners[vertex];
    float2 offset = corner.x * axis_major + corner.y * axis_minor;
    clip = float4(clip.xy + offset / (splats.viewport.xy * 0.5) * clip.w, clip.zw);
    SplatOutput result;
    result.clip = clip;
    result.corner = corner;
    float3 color = float3(0.0);
    if (shaded) {
        // From the camera to the splat, turned back into the splats' frame by the rotation alone.
        float3 to_splat = float3(0.0, 0.0, -1.0);
        if (perspective) to_splat = eye.xyz;
        float away = length(to_splat);
        float3 dir = float3(0.0);
        if (away > 0.0) dir = mul(splats.turn, float4(to_splat / away, 0.0)).xyz;
        color = harmonic_color(splat, dir);
        if (splats.shading.z > 0.5) color = srgb_encode(color);
        if (splats.shading.w > 0.5) color = ld_untoned(color, splats.display);
    }
    result.color = float4(color, opacity);
    return result;
}

[shader("vertex")]
SplatOutput splat_vertex(uint vertex : SV_VulkanVertexID, uint splat : SPLAT) {
    return splat_quad(vertex, splat, true);
}

[shader("vertex")]
SplatOutput splat_depth_vertex(uint vertex : SV_VulkanVertexID, uint splat : SPLAT) {
    return splat_quad(vertex, splat, false);
}

// The colour draw writes premultiplied colour for (one, one-minus-source-alpha) blending, back to front.
[shader("fragment")]
float4 splat_fragment(SplatOutput input) : SV_Target {
    float r2 = dot(input.corner, input.corner);
    if (r2 > 1.0) discard;
    float alpha = min(0.99, input.color.a * exp(-4.5 * r2));
    if (alpha < 1.0 / 255.0) discard;
    return float4(input.color.rgb * alpha, alpha);
}

// A shadow map's draw keeps the splat's core, where its opacity reaches one half, and tests depth.
[shader("fragment")]
void splat_depth_fragment(SplatOutput input) {
    float r2 = dot(input.corner, input.corner);
    if (r2 > 1.0) discard;
    if (min(0.99, input.color.a * exp(-4.5 * r2)) < 0.5) discard;
}

struct SplatPick {
    uint id : SV_Target0;
    float depth : SV_Target1;
};

// A pick's draw keeps the splat's core, where its opacity reaches one half, and writes the node's id (viewport.z) and the window depth of the
// fragment, which the pick's depth buffer keeps the nearest of.
[shader("fragment")]
SplatPick splat_pick_fragment(SplatOutput input) {
    float r2 = dot(input.corner, input.corner);
    if (r2 > 1.0) discard;
    if (min(0.99, input.color.a * exp(-4.5 * r2)) < 0.5) discard;
    SplatPick result;
    result.id = uint(splats.viewport.z + 0.5);
    result.depth = input.clip.z;
    return result;
}
