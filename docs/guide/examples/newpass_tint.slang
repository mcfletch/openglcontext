// A full-screen pass: the colour of a texture, multiplied by a tint the host writes into a uniform block.
// Group 0 holds the block, group 1 the texture the pass reads (passes/device/fullscreenpass.py binds them in this order).
// A module in the engine's own directory includes shaders/slang/_fullscreen.slang for the vertex entry below; the compiler
// finds includes beside the module only, so this one carries its own copy.

struct Screen {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
};

// One triangle that covers the target; `uv` has its origin at the top left, as a texture's rows do.
[shader("vertex")]
Screen screen_vertex(uint index : SV_VulkanVertexID) {
    Screen result;
    float2 p = float2(float((index << 1u) & 2u), float(index & 2u));
    result.uv = float2(p.x, 1.0 - p.y);
    result.clip = float4(p * 2.0 - 1.0, 0.0, 1.0);
    return result;
}

struct Block {
    float4 tint;
};

[[vk::binding(0, 0)]] ConstantBuffer<Block> block;
[[vk::binding(0, 1)]] Texture2D<float4> source;

[shader("fragment")]
float4 tint_fragment(Screen input) : SV_Target {
    int2 pixel = int2(input.clip.xy);
    return source.Load(int3(pixel, 0)) * block.tint;
}
