// Where in the frame before's half-size texture a point is.
#ifndef OGLC_HISTORY_UV
#define OGLC_HISTORY_UV

// The texture coordinate in a half-size target `half_size` texels of the point the frame before drew at `previous_uv` (counted from the bottom),
// where `scene_texel` is one texel of the scene.  A texel of the target is the sample of the first pixel of its 2 x 2 block, which is the
// second row of the block from the top, so the point is half a scene pixel to the right of, and above, where the texel holds it.  A scene of
// an odd size has a target that covers a pixel more than it does, so the coordinate is taken in scene pixels and divided by the target's.
float2 history_uv(float2 previous_uv, float2 scene_texel, uint2 half_size) {
    float2 pixels = previous_uv / scene_texel + 0.5;
    float2 uv = pixels / (2.0 * float2(half_size));
    return float2(uv.x, 1.0 - uv.y);
}

#endif
