// The uniform block of the screen-space reflection passes (passes/device/screenreflections.block). A module includes this after
// _gbuffer_view.slang.
#ifndef OGLC_SSR
#define OGLC_SSR

struct Ssr {
    float4x4 inverse_projection;   // eye from clip, for the projection the frame was drawn with
    float4x4 projection;           // clip from eye
    float4x4 eye_to_previous;      // eye of this frame to the clip of the frame before
    float4 params;                 // x: roughness above which there is no reflection, y: thickness in metres, z: frame, w: reach in metres
    float4 sizes;                  // xy: one texel of the scene, zw: one texel of the rays' target
    float4 history;                // x: 1 where there is a frame before, y: iterations the trace may take, z: the top level of the traversal,
                                   // w: weight of the new frame
    float4 traced;                 // x: 1 where the rays are traced by ray query, which a ray that finds nothing has left the scene, y: 1 where the rays are filtered,
                                   // z: 1 where half the pixels trace a frame, in a checkerboard, w: 1 where the camera and the ray scene are the frame before's,
                                   // 2 where the ray scene is and the camera has moved, 0 where the ray scene changed
    float4 lobe;                   // x: weight of the new frame of the rays walked on the screen, on a rough surface
};

[[vk::binding(0, 0)]] ConstantBuffer<Ssr> ssr;

#ifdef OGLC_GBUFFER_VIEW
// The distance in front of the eye of a depth.
float eye_distance(float depth) {
    return -view_position(ssr.inverse_projection, float2(0.5), depth).z;
}
#endif

#endif
