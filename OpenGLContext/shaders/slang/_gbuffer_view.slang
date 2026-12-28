// Reading the G-buffer a frame left (passes/device/gbuffertargets.py): view-space positions from the frame's depth and the
// shading normal, as _gbuffer_inc.glsl does. A module declares `DepthTexture2D scene_depth` and
// `Texture2D<float4> g_normal` and then includes this; a module that reads the depth alone defines
// OGLC_NO_G_NORMAL first.
//
// Pixels and `uv` here are counted from the bottom left, as the arithmetic of the GL passes counts them; a texture's rows run from the
// top, so `flip_row` turns a pixel's row over where it is loaded. A pass written this way draws the pixels the GL pass draws.
//
// A uniform matrix uploaded by the engine transforms a column vector: mul(matrix, vector).
#ifndef OGLC_GBUFFER_VIEW
#define OGLC_GBUFFER_VIEW
#include "_octahedral.slang"

int2 depth_size() {
    uint width, height;
    scene_depth.GetDimensions(width, height);
    return int2(int(width), int(height));
}

int2 flip_row(int2 pixel) {
    return int2(pixel.x, depth_size().y - 1 - pixel.y);
}

float depth_at(int2 pixel) {
    return scene_depth.Load(int3(flip_row(pixel), 0));
}

float3 view_position(float4x4 inverse_projection, float2 uv, float depth) {
    float4 p = mul(inverse_projection, float4(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0));
    return p.xyz / p.w;
}

#ifndef OGLC_NO_G_NORMAL
float3 view_normal_at(int2 pixel) {
    return decode_normal_octahedral(g_normal.Load(int3(flip_row(pixel), 0)).rg);
}
#endif

#endif
