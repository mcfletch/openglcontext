// The uniform block of the screen-space bounce light passes (passes/device/screenbounce.block). A module includes this after _gbuffer_view.slang.
#ifndef OGLC_SSGI
#define OGLC_SSGI

struct Ssgi {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 eye_to_previous;      // eye of this frame to the clip of the frame before
    float4 params;                 // x: radius in metres, y: frame number, z: 1 where there is a frame before, w: weight of the new frame
    float4 sizes;                  // xy: one texel of the scene, zw: one texel of the rays' target
    float4 projection;             // x: projection[0][0], y: projection[1][1], z: 1 where the estimates are traced and scale the specular light
};

[[vk::binding(0, 0)]] ConstantBuffer<Ssgi> ssgi;

// The distance in front of the eye of a depth.
float eye_distance(float depth) {
    return -view_position(ssgi.inverse_projection, float2(0.5), depth).z;
}

#endif
