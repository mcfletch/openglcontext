// The temporal resolve (_taa.slang) as a draw over the history, each scene pixel read from the textures where it is used.
// A Vulkan device runs it as a compute shader (taa_compute.slang).

#include "_taa.slang"

float3 scene_compressed(int2 pixel, int2 last) {
    return compress(finite_colour(scene.Load(int3(clamp(pixel, int2(0), last), 0)).rgb));
}

float scene_depth_at(int2 pixel) {
    return scene_depth.Load(int3(pixel, 0));
}

struct Screen {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
};

[shader("vertex")]
Screen resolve_vertex(uint index : SV_VulkanVertexID) {
    Screen result;
    float2 p = float2(float((index << 1u) & 2u), float(index & 2u));
    result.uv = float2(p.x, 1.0 - p.y);
    result.clip = float4(p * 2.0 - 1.0, 0.0, 1.0);
    return result;
}

[shader("fragment")]
float4 resolve_fragment(Screen input) : SV_Target {
    uint width, height;
    scene.GetDimensions(width, height);
    return resolve_at(int2(floor(input.clip.xy)), int2(int(width), int(height)));
}
