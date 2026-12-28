// The depth of the opaque surfaces as the colour of a texture, with its rows counted from the bottom, which the next frame's water reads to
// tell whether a point it finds in the ray scene was on the screen (passes/device/tracedwater.py).
//
// spirv only

[[vk::binding(0, 0)]] DepthTexture2D scene_depth;

#include "_fullscreen.slang"

[shader("fragment")]
float4 copy_fragment(Screen input) : SV_Target {
    uint width, height;
    scene_depth.GetDimensions(width, height);
    int2 pixel = int2(input.clip.xy);
    return float4(scene_depth.Load(int3(pixel.x, int(height) - 1 - pixel.y, 0)), 0.0, 0.0, 1.0);
}
