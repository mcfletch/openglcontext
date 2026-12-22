// The uniform block of the ambient occlusion passes (passes/webgpuambientocclusion.block). A module includes this after _gbuffer_view.slang.
#ifndef OGLC_AO
#define OGLC_AO

struct Ao {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4 params;                 // x: radius in metres, y: falloff range as a share of the radius, z: frame number, w: intensity
    float4 sizes;                  // xy: one texel of the scene, zw: one texel of the occlusion target
    float4 projection;             // x: projection[0][0], y: projection[1][1]
};

[[vk::binding(0, 0)]] ConstantBuffer<Ao> ao;

static const float PI = 3.14159265;

#endif
