// The passes the reflection atlas takes (passes/device/mirroratlas.py): a tile cleared, the atlas copied for the mirrors seen in mirrors to
// read, and its blurred levels.

#include "_cover.slang"

[[vk::binding(0, 0)]] Texture2D<float4> source;
[[vk::binding(1, 0)]] SamplerState reader;

// At the far plane, which the clear writes as the tile's depth.
[shader("vertex")]
float4 screen_vertex(uint index : SV_VulkanVertexID) : SV_Position {
    return covering_corner(index, 1.0);
}

// A tile holds nothing, alpha 0, so that a mirror reflects the probe where its view drew nothing.
[shader("fragment")]
float4 clear_fragment() : SV_Target {
    return float4(0.0);
}

// The atlas as it is.
[shader("fragment")]
float4 copy_fragment(float4 frag : SV_Position) : SV_Target {
    return source.Load(int3(int2(frag.xy), 0));
}

// One bilinear read of the level above at the middle of the output texel: the 2 by 2 average of a level of even sides.
[shader("fragment")]
float4 downsample_fragment(float4 frag : SV_Position) : SV_Target {
    uint width, height;
    source.GetDimensions(width, height);
    float2 outs = float2(max(int2(int(width), int(height)) / 2, int2(1)));
    return source.SampleLevel(reader, frag.xy / outs, 0.0);
}
