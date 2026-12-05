// The grid of a view (multiview/grid.py): lines in world coordinates with a colour at each end, as vrml97_line.vert and vrml97_line.frag draw
// them.  The colour is fogged by its distance from the eye, then displayed as a document's colours are (the exposure and the tone curve),
// as `displayedX3D(x3dFogged(...))` does.

#include "_layer_display.slang"

struct GridBlock {
    float4x4 model_view;
    // the projection in the device's clip space
    float4x4 clip;
    LayerDisplay display;
};

[[vk::binding(0, 0)]] ConstantBuffer<GridBlock> grid;

struct GridOutput {
    float4 clip : SV_Position;
    float3 color : TEXCOORD0;
    float3 eye : TEXCOORD1;
};

[shader("vertex")]
GridOutput grid_vertex(float3 position : POSITION, float3 color : COLOR) {
    GridOutput result;
    float4 eye = mul(grid.model_view, float4(position, 1.0));
    result.clip = mul(grid.clip, eye);
    result.color = color;
    result.eye = eye.xyz;
    return result;
}

[shader("fragment")]
float4 grid_fragment(GridOutput input) : SV_Target {
    float3 color = ld_fogged(input.color, length(input.eye), grid.display);
    if (grid.display.display.w > 0.5) {
        color = clamp(ld_tone_curve(color * grid.display.display.x, grid.display), float3(0.0), float3(1.0));
    }
    return float4(color, 1.0);
}
