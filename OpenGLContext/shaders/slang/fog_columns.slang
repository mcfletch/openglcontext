// The depth of the nearest surface each column of the fog grid covers (passes/device/fogpasses.py), read once here for all the cells of the column,
// which fog_inject.slang holds in front of it.
//
// spirv only

#include "_fog_grid.slang"

[[vk::binding(0, 0)]] ConstantBuffer<FogParams> fog;
[[vk::binding(1, 0)]] DepthTexture2D scene_depth;
[[vk::binding(2, 0)]] RWStructuredBuffer<float> surfaces;

// The depth along the view axis of the nearest surface in the pixels the column of cells covers, which a grid of 4 by 4 of them
// stands for, or a large number where they show sky.  FogParams.reach holds the terms that turn a depth buffer value into a depth.
float surface_depth(int2 column) {
    uint width, height;
    scene_depth.GetDimensions(width, height);
    float2 pixels = float2(float(width), float(height));
    float2 footprint = pixels / float2(grid_size(fog).xy);
    float nearest = 1.0;
    for (int j = 0; j < 4; j++) {
        for (int i = 0; i < 4; i++) {
            int2 pixel = clamp(int2((float2(column) + (float2(i, j) + 0.5) / 4.0) * footprint), int2(0), int2(pixels) - int2(1));
            nearest = min(nearest, scene_depth.Load(int3(pixel.x, int(height) - 1 - pixel.y, 0)));
        }
    }
    if (nearest >= 1.0) return 1e30;
    return fog.reach.z / (nearest * 2.0 - 1.0 + fog.reach.w);
}

[shader("compute")]
[numthreads(8, 8, 1)]
void column_depths(uint3 id : SV_DispatchThreadID) {
    int3 size = grid_size(fog);
    if (int(id.x) >= size.x || int(id.y) >= size.y) return;
    surfaces[id.y * uint(size.x) + id.x] = surface_depth(int2(id.xy));
}
