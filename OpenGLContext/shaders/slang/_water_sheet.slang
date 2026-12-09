// What the vertex stage of a sheet of water (water_vertex.slang) gives the fragment stage (water.slang), and the sheet's block: the two stages are
// modules of their own, since the fragment stage uses the operations of a 2 x 2 quad that the vertex stage may not.  A module declares `PI` and
// includes _lit_waves.slang before this.
#ifndef OGLC_WATER_SHEET
#define OGLC_WATER_SHEET

// One sheet of water, in the dynamic buffer of group 0.
struct WaterDraw {
    float4x4 model_view;
    float4x4 normal_matrix;
    // the wave of the sheet's style (webgpustate.wave_rows)
    float4 wave0;
    float4 wave1;
    float4 wave2;
    float4 wave3;
    // rgb: the medium's colour in linear light, w: its visibility in metres
    float4 medium;
    // x: the index of refraction, y: the roughness, z: how far the water's depth takes foam to nothing, in metres, w: the lights that do
    // not light the sheet, a bit each
    float4 surface;
    // x: the size of the foam's pattern in metres, y: the foam's strength, z: the medium's scattered light as a multiple of what arrives,
    // w: the strength of the caustics on what is under the water, 0 for none
    float4 foam;
    // xyz: the multiple of the medium's attenuation that red, green and blue suffer
    float4 absorb;
    // x: how much of the surface is slick with oil, y: how much is covered in floating litter, z: how much has foam gathered in lines, 0 to 1 each
    float4 film;
    // the world to the sheet's own space, which the wave field is a function of
    float4x4 world_to_model;
};

[[vk::binding(1, 0)]] ConstantBuffer<WaterDraw> water;

struct WaterVertex {
    float4 clip : SV_Position;
    [[vk::location(0)]] float3 eye : LOCATION0;
    [[vk::location(1)]] float3 normal : LOCATION1;
    // where on the water this is, in the plane its sheet was meshed in
    [[vk::location(2)]] float2 surface : LOCATION2;
    // how pinched the swell's plan is here, from 0 to 1 (Waved.fold)
    [[vk::location(3)]] float fold : LOCATION3;
};

struct WaterInput {
    [[vk::location(0)]] float3 position : LOCATION0;
    [[vk::location(1)]] float3 normal : LOCATION1;
};

#endif
