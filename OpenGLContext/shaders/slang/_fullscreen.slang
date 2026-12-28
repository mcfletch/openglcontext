// One triangle that covers the target, for the passes that read a frame's textures and write a texture of their own
// (passes/device/fullscreenpass.py). `uv` has its origin at the top left, as a texture's rows do; `clip` is the fragment's pixel,
// counted from the top left too.
#ifndef OGLC_FULLSCREEN
#define OGLC_FULLSCREEN

struct Screen {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
};

[shader("vertex")]
Screen screen_vertex(uint index : SV_VulkanVertexID) {
    Screen result;
    float2 p = float2(float((index << 1u) & 2u), float(index & 2u));
    result.uv = float2(p.x, 1.0 - p.y);
    result.clip = float4(p * 2.0 - 1.0, 0.0, 1.0);
    return result;
}

#endif
