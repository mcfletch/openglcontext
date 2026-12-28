// The G-buffer a layer that draws with a shader of its own (terrain, vegetation) leaves for the screen-space passes
// (passes/device/gbuffertargets.py): _layer_gbuffer_inc.glsl, written by the layer's `*_gbuffer` fragment entries in the pass that
// draws the frame's opaque surfaces again.
//
// `albedo` is the surface's linear colour, `ambient` the ambient light it reflects (`albedo` times what arrives), multiplied by the frame's
// exposure as it enters the colour, `normal` the eye-space shading normal.  A layer's surface is non-metallic and static and
// has no specular light of its own to occlude.
#ifndef OGLC_LAYER_GBUFFER
#define OGLC_LAYER_GBUFFER
#include "_octahedral.slang"

struct LayerGBuffer {
    float4 colour : SV_Target0;
    float4 normal : SV_Target1;
    float4 surface : SV_Target2;
    float4 diffuse : SV_Target3;
    float4 specular : SV_Target4;
    float4 weight : SV_Target5;
};

// The surface class of an opaque surface: 1, over 255 as the 8-bit attachment holds it.
static const float LAYER_SURFACE_CLASS = 1.0 / 255.0;

LayerGBuffer layer_gbuffer(float3 normal, float roughness, float3 albedo, float3 ambient) {
    LayerGBuffer result;
    result.colour = float4(albedo, 1.0);
    result.normal = float4(encode_normal_octahedral(normal), 0.0, 1.0);
    result.surface = float4(roughness, 0.0, LAYER_SURFACE_CLASS, clamp(dot(albedo, float3(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
    result.diffuse = float4(ambient, 1.0);
    result.specular = float4(0.0, 0.0, 0.0, 1.0);
    result.weight = float4(0.0, 0.0, 0.0, 1.0);
    return result;
}

#endif
