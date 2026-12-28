// A pass run as a compute dispatch over the texels of the textures it writes (passes/device/fullscreenpass.ComputeScreenPass), a thread a texel in
// groups of 8 by 8.  The module declares the textures it writes at bindings 1 on of group 0, with their formats, and each entry begins
//
//     [shader("compute")]
//     [numthreads(8, 8, 1)]
//     void entry(uint3 id : SV_DispatchThreadID) {
//         if (outside(written, id.xy)) return;
//         written[id.xy] = ...(texel_centre(id.xy));
//     }
#ifndef OGLC_SCREEN_COMPUTE
#define OGLC_SCREEN_COMPUTE

// The centre of a texel in pixels counted from the top left, as SV_Position gives a fragment.
float2 texel_centre(uint2 id) {
    return float2(id) + 0.5;
}

// Whether `id` is past the edge of `texture`: the groups of a target whose sides are not multiples of 8 reach past it.
bool outside(RWTexture2D<float4> texture, uint2 id) {
    uint width, height;
    texture.GetDimensions(width, height);
    return id.x >= width || id.y >= height;
}

#endif
