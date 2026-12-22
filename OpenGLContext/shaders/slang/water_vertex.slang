// The vertex stage of the sheets of water that water.slang shades: the sheet's vertices are moved by the wave field of _lit_waves.slang.
//
// spirv only

#include "_frame.slang"

static const float PI = 3.14159265358979;

#include "_lit_waves.slang"
#include "_water_sheet.slang"

// The frame's block, group 2 of the pipeline (_rt_scene_hit.slang).
[[vk::binding(2, 2)]] ConstantBuffer<Frame> frame;

[shader("vertex")]
WaterVertex water_vertex(WaterInput input) {
    Waved moved = waved(input.position, input.normal, water.wave0, water.wave1, water.wave2, water.wave3);
    float4 placed = mul(water.model_view, float4(moved.position, 1.0));
    WaterVertex result;
    result.eye = placed.xyz;
    float3 turned = mul(water.normal_matrix, float4(moved.normal, 0.0)).xyz;
    result.normal = normalize(turned);
    result.surface = input.position.xz;
    result.fold = moved.fold;
    result.clip = mul(frame.projection, placed);
    return result;
}
