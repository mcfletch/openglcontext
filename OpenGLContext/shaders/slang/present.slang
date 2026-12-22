// The last step of a frame in a window (windowsystem/webgpupresent.py): the frame's colour target copied into the surface's
// texture.  The two are the same size, so a texel is read by its own pixel coordinates.  `present_fragment` writes the
// display values as they are, for a surface of a format that is not sRGB; `present_srgb_fragment` takes them
// to linear light first, since a surface of an sRGB format encodes what is written to it.

#include "_cover.slang"

[[vk::binding(0, 0)]] Texture2D<float4> frame_texture;

[shader("vertex")]
float4 present_vertex(uint index : SV_VulkanVertexID) : SV_Position {
    return covering_corner(index, 1.0);
}

float3 shown(float4 position) {
    return frame_texture.Load(int3(int2(position.xy), 0)).rgb;
}

[shader("fragment")]
float4 present_fragment(float4 position : SV_Position) : SV_Target {
    return float4(shown(position), 1.0);
}

[shader("fragment")]
float4 present_srgb_fragment(float4 position : SV_Position) : SV_Target {
    float3 c = shown(position);
    float3 low = c / 12.92;
    float3 high = pow((c + 0.055) / 1.055, float3(2.4));
    return float4(select(c <= float3(0.04045), low, high), 1.0);
}
