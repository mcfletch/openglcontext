// The tile lists of a view's lights (passes/webgpulightbin.py), made on the device from the lights' reaches in place of by the host
// (webgpulights.bin_rows, which this follows): each tile lists the lights whose sphere of reach, taken as the rectangle of tiles its
// eye-space box covers, touches the tile.  A light that nothing ends reaches every tile.
//
// The view's words in the tile buffer are a counter, then for each tile its list's first word and length, then the lists.  A thread is a tile:
// it counts the lights that reach it, takes that many words of the lists from the counter, and writes them in the order of the lights.
//
// spirv only

#include "_frame.slang"

struct BinView {
    // x: the index in the light buffer of the view's first light, y: its lights, z: tiles across, w: tiles down
    uint4 counts;
    // the view's rectangle in pixels: x, y, width, height
    float4 area;
    // the row-vector projection's entries that the rectangles are made from: c00, c11, c20, c21
    float4 clip_a;
    // c30, c31, the projection's kind (1 perspective, 2 orthographic, 0 any other, which every light reaches every tile of), the words the lists may take
    float4 clip_b;
    // x: the index in the tile buffer of the view's words
    uint4 base;
};

[[vk::binding(0, 0)]] ConstantBuffer<BinView> bin_view;
[[vk::binding(1, 0)]] StructuredBuffer<Light> light_list;
[[vk::binding(2, 0)]] RWStructuredBuffer<uint> tile_words;

static const float TILE = 32.0;

// The first and last column and row of the tiles `light` can touch, in x, y, z and w, or a first column past the last where it touches none.
int4 tile_rect(Light light) {
    int4 grid = int4(0, int(bin_view.counts.z) - 1, 0, int(bin_view.counts.w) - 1);
    float reach = light.direction.w;
    if (reach >= 1.0e20) return grid;
    if (reach <= 0.0) return int4(1, 0, 1, 0);
    uint kind = uint(bin_view.clip_b.z + 0.5);
    if (kind == 0u) return grid;
    float3 centre = light.position.xyz;
    float left = centre.x - reach;
    float right = centre.x + reach;
    float low = centre.y - reach;
    float high = centre.y + reach;
    float c00 = bin_view.clip_a.x;
    float c11 = bin_view.clip_a.y;
    float2 ndc_x;
    float2 ndc_y;
    if (kind == 1u) {
        float near = max(-centre.z - reach, 1.0e-3);
        float far = -centre.z + reach;
        if (far <= 0.0) return int4(1, 0, 1, 0);
        float far_safe = max(far, 1.0e-3);
        float t_low = left < 0.0 ? left / near : left / far_safe;
        float t_high = right > 0.0 ? right / near : right / far_safe;
        float u_low = low < 0.0 ? low / near : low / far_safe;
        float u_high = high > 0.0 ? high / near : high / far_safe;
        ndc_x = float2(c00 * t_low - bin_view.clip_a.z, c00 * t_high - bin_view.clip_a.z);
        ndc_y = float2(c11 * u_low - bin_view.clip_a.w, c11 * u_high - bin_view.clip_a.w);
    } else {
        ndc_x = float2(c00 * left + bin_view.clip_b.x, c00 * right + bin_view.clip_b.x);
        ndc_y = float2(c11 * low + bin_view.clip_b.y, c11 * high + bin_view.clip_b.y);
    }
    float x_a = min(ndc_x.x, ndc_x.y);
    float x_b = max(ndc_x.x, ndc_x.y);
    float y_a = min(ndc_y.x, ndc_y.y);
    float y_b = max(ndc_y.x, ndc_y.y);
    float width = bin_view.area.z;
    float height = bin_view.area.w;
    float left_pixel = (x_a * 0.5 + 0.5) * width;
    float right_pixel = (x_b * 0.5 + 0.5) * width;
    float top_pixel = (0.5 - 0.5 * y_b) * height;
    float bottom_pixel = (0.5 - 0.5 * y_a) * height;
    if (right_pixel < -1.0 || left_pixel > width + 1.0 || bottom_pixel < -1.0 || top_pixel > height + 1.0) return int4(1, 0, 1, 0);
    int first_x = clamp(int(floor((left_pixel - 1.0) / TILE)), 0, grid.y);
    int last_x = clamp(int(floor((right_pixel + 1.0) / TILE)), 0, grid.y);
    int first_y = clamp(int(floor((top_pixel - 1.0) / TILE)), 0, grid.w);
    int last_y = clamp(int(floor((bottom_pixel + 1.0) / TILE)), 0, grid.w);
    return int4(first_x, last_x, first_y, last_y);
}

bool reaches_tile(int4 rect, int2 tile) {
    return tile.x >= rect.x && tile.x <= rect.y && tile.y >= rect.z && tile.y <= rect.w;
}

[shader("compute")]
[numthreads(1, 1, 1)]
void clear_counter() {
    tile_words[bin_view.base.x] = 0u;
}

// The lanes of a work group, each taking a light of the chunk of that many the group is on.
static const uint LANES = 64u;

// A bit for each lane of the chunk whose light reaches the tile, two words of 32.
groupshared uint chunk_mask[2];
// Where the tile's list starts among the words the view's lists take.
groupshared uint list_start;

// Sets `chunk_mask` to the lights of the chunk that reach `tile`, a bit for each lane.  Every lane of the group calls it, with a barrier before and
// after the mask is made, so that the mask of the chunk before is read by all the lanes before it is cleared.
void chunk_reaching(uint chunk, uint lane, uint lights, uint first, int2 tile) {
    GroupMemoryBarrierWithGroupSync();
    if (lane < 2u) chunk_mask[lane] = 0u;
    GroupMemoryBarrierWithGroupSync();
    uint index = chunk + lane;
    if (index < lights && reaches_tile(tile_rect(light_list[first + index]), tile)) {
        uint ignored;
        InterlockedOr(chunk_mask[lane >> 5u], 1u << (lane & 31u), ignored);
    }
    GroupMemoryBarrierWithGroupSync();
}

// A work group is one tile, and its 64 lanes test 64 lights at a time.  The tile's list is in the order of the light buffer.
[shader("compute")]
[numthreads(64, 1, 1)]
void bin_lights(uint3 group : SV_GroupID, uint lane : SV_GroupIndex) {
    int2 tile = int2(group.xy);
    uint index = group.y * bin_view.counts.z + group.x;
    uint first = bin_view.counts.x;
    uint lights = bin_view.counts.y;
    uint count = 0u;
    for (uint chunk = 0u; chunk < lights; chunk += LANES) {
        chunk_reaching(chunk, lane, lights, first, tile);
        count += countbits(chunk_mask[0]) + countbits(chunk_mask[1]);
    }
    uint tiles = bin_view.counts.z * bin_view.counts.w;
    uint lists = bin_view.base.x + 1u + 2u * tiles;
    uint room = uint(bin_view.clip_b.w);
    if (lane == 0u) {
        uint start = 0u;
        InterlockedAdd(tile_words[bin_view.base.x], count, start);
        list_start = start;
    }
    GroupMemoryBarrierWithGroupSync();
    uint start = list_start;
    count = start >= room ? 0u : min(count, room - start);
    if (lane == 0u) {
        uint at = bin_view.base.x + 1u + 2u * index;
        tile_words[at] = lists + start - bin_view.base.x;
        tile_words[at + 1u] = count;
    }
    uint written = 0u;
    for (uint chunk = 0u; chunk < lights && written < count; chunk += LANES) {
        chunk_reaching(chunk, lane, lights, first, tile);
        uint low = lane < 32u ? chunk_mask[0] & ((1u << lane) - 1u) : chunk_mask[0];
        uint high = lane < 32u ? 0u : chunk_mask[1] & ((1u << (lane - 32u)) - 1u);
        uint place = written + countbits(low) + countbits(high);
        bool reaches = ((lane < 32u ? chunk_mask[0] >> lane : chunk_mask[1] >> (lane - 32u)) & 1u) != 0u;
        if (reaches && place < count) tile_words[lists + start + place] = chunk + lane;
        written += countbits(chunk_mask[0]) + countbits(chunk_mask[1]);
    }
}
