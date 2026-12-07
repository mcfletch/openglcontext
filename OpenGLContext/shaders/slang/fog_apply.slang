// The fog grid over a lit frame (passes/webgpufog.py): the light scattered toward the eye and the transmittance along each pixel's
// view ray, read from the integrated grid at the pixel's depth, and the frame's colour as the medium leaves it:
// colour * transmittance + light.  A pixel past the grid's range continues the medium of the last slice to the surface, and a
// pixel that shows the sky to `sky_reach` times the range.
//
// Pixels are counted from the bottom as _gbuffer_view.slang says.
//
// spirv only

[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;

#include "_fullscreen.slang"
#define OGLC_NO_G_NORMAL
#include "_gbuffer_view.slang"
#include "_fog_grid.slang"

struct FogApply {
    // clip space of the projection the frame was drawn with to eye space, and eye space to the clip space of the grid's projection
    float4x4 inverse_drawn;
    float4x4 grid_projection;
    // columns, rows, slices, exposure
    float4 dims;
    // near, the natural log of the range over it, the range, and how far the sky reaches in ranges
    float4 depths;
    // one texel of the scene
    float4 sizes;
};

[[vk::binding(0, 0)]] ConstantBuffer<FogApply> apply;
// The integrated grid, and the cells of the frame's own injection, whose last slice the medium past the range continues.
[[vk::binding(0, 2)]] StructuredBuffer<float4> integrated;
[[vk::binding(1, 2)]] StructuredBuffer<float4> injected;

float4 read_cell(StructuredBuffer<float4> buffer, int3 cell) {
    int3 size = int3(int(apply.dims.x + 0.5), int(apply.dims.y + 0.5), int(apply.dims.z + 0.5));
    int3 clamped = clamp(cell, int3(0), size - int3(1));
    return buffer[uint((clamped.z * size.y + clamped.y) * size.x + clamped.x)];
}

// The integrated cell at `position` in cell units (centres at whole numbers plus a half in x and y, slice ends at whole numbers in z),
// interpolated linearly: the value at the eye is no light and all of it.
float4 integrated_at(float3 position) {
    float2 low = floor(position.xy - 0.5);
    float2 f = position.xy - 0.5 - low;
    int k = int(floor(position.z));
    float t = position.z - float(k);
    float4 sum = float4(0.0);
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            int2 column = int2(low) + int2(dx, dy);
            float4 above = read_cell(integrated, int3(column, k));
            float4 below = k > 0 ? read_cell(integrated, int3(column, k - 1)) : float4(0.0, 0.0, 0.0, 1.0);
            float w = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            sum += w * lerp(below, above, t);
        }
    }
    return sum;
}

// The last slice of the frame's own cells at `position` (cell units, centres at whole numbers plus a half), interpolated linearly.
float4 last_slice_at(float2 position) {
    float2 low = floor(position - 0.5);
    float2 f = position - 0.5 - low;
    int last = int(apply.dims.z) - 1;
    float4 sum = float4(0.0);
    for (int dy = 0; dy < 2; dy++) {
        for (int dx = 0; dx < 2; dx++) {
            sum += (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y) * read_cell(injected, int3(int2(low) + int2(dx, dy), last));
        }
    }
    return sum;
}

[shader("fragment")]
float4 apply_fragment(Screen input) : SV_Target {
    int2 texel = int2(input.clip.xy);
    int2 pixel = flip_row(texel);
    float4 colour = scene.Load(int3(texel, 0));
    float depth = scene_depth.Load(int3(texel, 0));
    float2 uv = (float2(pixel) + 0.5) * apply.sizes.xy;
    float range = apply.depths.z;
    float4 unprojected = mul(apply.inverse_drawn, float4(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0));
    float3 eye = unprojected.xyz / unprojected.w;
    float3 ray = eye / -eye.z;
    float reach = depth >= 1.0 ? range * apply.depths.w : -eye.z;
    float3 at = ray * min(reach, range);
    float4 grid_clip = mul(apply.grid_projection, float4(at, 1.0));
    float2 grid_uv = grid_clip.xy / grid_clip.w * 0.5 + 0.5;
    float slice = apply.dims.z * log(max(min(reach, range), apply.depths.x) / apply.depths.x) / apply.depths.y;
    float3 position = float3(grid_uv * apply.dims.xy, slice);
    float4 fog = integrated_at(position);
    float3 light = fog.rgb;
    float transmittance = fog.a;
    if (reach > range) {
        // Past the grid: the last slice's medium, with its light in radiance per unit of extinction, to the surface.
        float4 last = last_slice_at(position.xy);
        float extinction = max(last.a, 1e-7);
        float kept = exp(-extinction * (reach - range) * length(ray));
        light += transmittance * (last.rgb / extinction) * (1.0 - kept) * apply.dims.w;
        transmittance *= kept;
    }
    return float4(colour.rgb * transmittance + light, colour.a);
}
