// The fog grid integrated along each column of the view (passes/device/fogpasses.py): the cell of slice k comes out holding the light
// scattered toward the eye by the medium of slices 0 to k, and the share of the light behind it that reaches the eye through them.
// A slice is as thick as the ray through it is long, which is its depth times the length of the ray at one metre of depth
// (eye_ray).  The light of a slice is the integral of its source against the transmittance within it, as Hillaire's
// "Physically Based Sky, Atmosphere and Cloud Rendering" has it, and is scaled by the frame's exposure here.
//
// spirv only

#include "_fog_grid.slang"

[[vk::binding(0, 0)]] ConstantBuffer<FogParams> fog;
[[vk::binding(1, 0)]] StructuredBuffer<float4> cells;
[[vk::binding(2, 0)]] RWStructuredBuffer<float4> integrated;

[shader("compute")]
[numthreads(8, 8, 1)]
void integrate_columns(uint3 id : SV_DispatchThreadID) {
    int3 size = grid_size(fog);
    if (int(id.x) >= size.x || int(id.y) >= size.y) return;
    float3 ray = eye_ray(fog.inverse_projection, (float2(id.xy) + 0.5) / float2(size.xy));
    float length_through = length(ray);
    float3 light = float3(0.0);
    float transmittance = 1.0;
    for (int k = 0; k < size.z; k++) {
        float4 cell = cells[cell_index(fog, int3(id.x, id.y, k))];
        float thickness = (slice_depth(fog, float(k + 1)) - slice_depth(fog, float(k))) * length_through;
        float kept = exp(-cell.w * thickness);
        float3 source = cell.rgb;
        float3 scattered = cell.w > 1e-7 ? (source - source * kept) / cell.w : source * thickness;
        light += transmittance * scattered;
        transmittance *= kept;
        integrated[cell_index(fog, int3(id.x, id.y, k))] = float4(light * fog.depths.w, transmittance);
    }
}
