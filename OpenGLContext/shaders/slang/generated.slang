// The passes a generated texture takes after it is drawn (passes/device/generatedtargets.py): the mip levels of a cube, one face at a
// time, and the depth of a picture as a grey picture.  And the copy of a light-probe capture's colour and depth into the one
// texture that is read back (passes/device/probecaptures.py).

#include "_cover.slang"

[[vk::binding(0, 0)]] Texture2DArray<float4> faces;
[[vk::binding(1, 0)]] SamplerState reader;
[[vk::binding(2, 0)]] DepthTexture2D depths;

struct FaceVertex {
    float4 clip : SV_Position;
    // the face the instance draws, which is the layer of `faces` the level above is read from
    nointerpolation uint face : TEXCOORD0;
};

// A triangle that covers the target, once for each face: the instance number is the face.
[shader("vertex")]
FaceVertex face_vertex(uint index : SV_VulkanVertexID, uint face : SV_VulkanInstanceID) {
    FaceVertex result;
    result.clip = covering_corner(index, 0.0);
    result.face = face;
    return result;
}

// One bilinear read of the level above at the middle of the output texel, as a GPU blit makes a level: the average of the
// four texels under it where a side is even.  `faces` shows the level above as its level 0.
[shader("fragment")]
float4 face_downsample_fragment(FaceVertex input) : SV_Target {
    uint width, height, layers;
    faces.GetDimensions(width, height, layers);
    float2 outs = float2(max(int2(int(width), int(height)) / 2, int2(1)));
    return faces.SampleLevel(reader, float3(input.clip.xy / outs, float(input.face)), 0.0);
}

[shader("vertex")]
float4 screen_vertex(uint index : SV_VulkanVertexID) : SV_Position {
    return covering_corner(index, 1.0);
}

// The depth buffer's value in every colour channel with an opaque alpha, as GL reads a depth texture swizzled to luminance.
[shader("fragment")]
float4 depth_fragment(float4 frag : SV_Position) : SV_Target {
    float depth = depths.Load(int3(int2(frag.xy), 0));
    return float4(depth, depth, depth, 1.0);
}

// One face of a light-probe capture as the CPU reads it (passes/device/probecaptures.py): the light it holds, and in alpha the
// window depth of what was drawn there.  The face's rows of the output are under those of the faces before it.
[shader("fragment")]
float4 probe_pack_fragment(FaceVertex input) : SV_Target {
    uint width, height, layers;
    faces.GetDimensions(width, height, layers);
    int2 at = int2(input.clip.xy) - int2(0, int(input.face * height));
    return float4(faces.Load(int4(at, int(input.face), 0)).rgb, depths.Load(int3(at, 0)));
}
