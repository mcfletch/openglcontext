// The backdrop of a transmissive draw on a device (passes/device/glassdraws.py): the opaque picture of the frame copied
// into level 0 of a texture of 8 bits a channel, or of half floats for a frame drawn as linear HDR, and each further
// level the 2 by 2 average of the one above it (transmission.py's TransmissionBuffer does the same with a copy and
// glGenerateMipmap).

#include "_cover.slang"

[[vk::binding(0, 0)]] Texture2D<float4> source;
[[vk::binding(1, 0)]] SamplerState reader;

[shader("vertex")]
float4 screen_vertex(uint index : SV_VulkanVertexID) : SV_Position {
    return covering_corner(index, 1.0);
}

// The picture as it is.
[shader("fragment")]
float4 copy_fragment(float4 frag : SV_Position) : SV_Target {
    return float4(source.Load(int3(int2(frag.xy), 0)).rgb, 1.0);
}

// One bilinear read of the level above at the middle of the output texel: the average of the four texels under
// it where a side is even, and a blend that favours the middle texels where it is odd, which is how a GPU
// blit makes a mip level and so how glGenerateMipmap's levels of a side that is not a power of two come out.
[shader("fragment")]
float4 downsample_fragment(float4 frag : SV_Position) : SV_Target {
    uint width, height;
    source.GetDimensions(width, height);
    float2 outs = float2(max(int2(int(width), int(height)) / 2, int2(1)));
    return float4(source.SampleLevel(reader, frag.xy / outs, 0.0).rgb, 1.0);
}
