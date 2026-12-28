// The lights that can reach each cell of a grid about a view's lights (passes/device/raylightgrid.py), a bit a light, for the surfaces a ray
// meets (_rt_scene_hit.slang): a hit weighs the lights of its cell in place of every light of the view.  A light is listed in each cell its
// sphere of reach touches, which is every light that gives a point of the cell anything, and a light with no end is listed in all of them.
// The cells at the sides of the grid go on without end, so a point outside it reads the nearest cell and finds the lights that reach it.
//
// A thread writes one word of one cell: 32 lights' bits, in the order of the light buffer.
//
// spirv only

#include "_frame.slang"
#include "_light_grid.slang"

[[vk::binding(0, 0)]] StructuredBuffer<Light> light_list;
[[vk::binding(1, 0)]] RWStructuredBuffer<uint> grid;

// Past this a reach is no end at all.
static const float ENDLESS = 1e18;

// How far from its position `light` gives anything: where its range or its radius cuts it off (light_attenuation).
float cut_off(Light light) {
    float reach = ENDLESS * 2.0;
    if (light.attenuation.w > 0.0) reach = light.attenuation.w;
    if (light.kind.z > 0.0) reach = min(reach, light.kind.z);
    return reach;
}

[shader("compute")]
[numthreads(64, 1, 1)]
void build_grid(uint3 id : SV_DispatchThreadID) {
    uint words = grid[GRID_WORDS];
    uint3 dims = uint3(grid[GRID_DIMS], grid[GRID_DIMS + 1u], grid[GRID_DIMS + 2u]);
    uint cells = dims.x * dims.y * dims.z;
    if (words == 0u || id.x >= cells * words) return;
    uint cell = id.x / words;
    uint word = id.x % words;
    uint3 at = uint3(cell % dims.x, (cell / dims.x) % dims.y, cell / (dims.x * dims.y));
    float3 origin = asfloat(uint3(grid[GRID_ORIGIN], grid[GRID_ORIGIN + 1u], grid[GRID_ORIGIN + 2u]));
    float3 size = 1.0 / asfloat(uint3(grid[GRID_SCALE], grid[GRID_SCALE + 1u], grid[GRID_SCALE + 2u]));
    float3 low = select(at == uint3(0u), float3(-ENDLESS), origin + float3(at) * size);
    float3 high = select(at == dims - 1u, float3(ENDLESS), origin + float3(at + 1u) * size);
    uint first = grid[GRID_FIRST];
    uint count = grid[GRID_COUNT];
    uint bits = 0u;
    for (uint bit = 0u; bit < 32u; bit++) {
        uint index = word * 32u + bit;
        if (index >= count) break;
        Light light = light_list[first + index];
        int kind = int(light.kind.x + 0.5);
        if (kind == 0) continue;
        float reach = cut_off(light);
        // The margin covers the rounding of a point's place on the grid at the side of a cell.
        float3 apart = light.position.xyz - clamp(light.position.xyz, low, high);
        float within = reach * 1.001 + 0.001;
        if (kind == 1 || reach > ENDLESS || dot(apart, apart) <= within * within) bits |= 1u << bit;
    }
    grid[GRID_HEADER + id.x] = bits;
}
