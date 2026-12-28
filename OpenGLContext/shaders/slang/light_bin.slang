// The tile lists of a view's lights (passes/device/lightbinning.py), made on the device from the lights' reaches in place of by the host
// (lighttiles.bin_rows, which this follows): each tile lists the lights whose sphere of reach, taken as the rectangle of tiles its
// eye-space box covers, touches the tile.  A light that nothing ends reaches every tile.
//
// The view's words in the tile buffer are a counter, then for each tile its list's first word and length, then the lists.  A thread is a tile:
// it counts the lights that reach it, takes that many words of the lists from the counter, and writes them in the order of the lights.
//
// A view whose opaque depth is drawn before its lights are binned (the prepass) has the farthest surface of each tile found first
// (tile_depths), and a light whose sphere of reach is wholly behind it is left out of the tile's list: every surface the tile shows, and
// everything drawn in front of them, is farther from the light than its reach.  The length word of a tile holds the list's length in its low 16
// bits and in its high 16 the lights the tile's rectangle alone would list, which the choice of whether a pixel's lights are selected reads
// (_light_walk.slang), so that the choice does not change with the depth.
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
    // x: the index in the tile buffer of the view's words, y: 1 where `tile_far` holds the farthest depth of each tile
    uint4 base;
    // the row-vector projection's c22 and c32, which give a depth buffer value's distance in front of the eye: the projection is the
    // frame's, whose clip z is the depth buffer's 0 to 1 (framescene.device_clip)
    float4 depth_terms;
};

[[vk::binding(0, 0)]] ConstantBuffer<BinView> bin_view;
[[vk::binding(1, 0)]] StructuredBuffer<Light> light_list;
[[vk::binding(2, 0)]] RWStructuredBuffer<uint> tile_words;
// The largest depth buffer value of each tile's pixels, as the bits of the float (tile_depths).
[[vk::binding(3, 0)]] RWStructuredBuffer<uint> tile_far;
// The view's depth, which tile_depths reads.
[[vk::binding(0, 1)]] DepthTexture2D scene_depth;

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

// The distance in front of the eye of the farthest surface the tile `index` shows, or a distance no light's reach is past where the view's
// tiles have none (bin_view.base.y) or its projection is not a perspective one.
float tile_far_distance(uint index) {
    if (bin_view.base.y == 0u || uint(bin_view.clip_b.z + 0.5) != 1u) return 3.0e38;
    float distance = bin_view.depth_terms.y / (asfloat(tile_far[index]) + bin_view.depth_terms.x);
    return isfinite(distance) && distance > 0.0 ? distance : 3.0e38;
}

// Whether `light`'s sphere of reach is wholly farther from the eye than `far`.  The test is relative, with a margin of a thousandth, so that the
// rounding of the depth does not leave out a light that reaches the farthest surface.
bool behind(Light light, float far) {
    float reach = light.direction.w;
    return reach < 1.0e20 && -light.position.z - reach > far * 1.001;
}

// A work group for each tile: the largest depth buffer value of the tile's pixels inside the view, into `tile_far`.
groupshared uint deepest;

[shader("compute")]
[numthreads(64, 1, 1)]
void tile_depths(uint3 group : SV_GroupID, uint lane : SV_GroupIndex) {
    if (lane == 0u) deepest = 0u;
    GroupMemoryBarrierWithGroupSync();
    uint width, height;
    scene_depth.GetDimensions(width, height);
    int2 origin = int2(bin_view.area.xy) + int2(group.xy) * int(TILE);
    int2 end = min(origin + int2(int(TILE)), min(int2(bin_view.area.xy + bin_view.area.zw), int2(int(width), int(height))));
    float most = 0.0;
    for (uint at = lane; at < uint(TILE * TILE); at += 64u) {
        int2 pixel = origin + int2(int(at % uint(TILE)), int(at / uint(TILE)));
        if (all(pixel < end)) most = max(most, scene_depth.Load(int3(pixel, 0)));
    }
    // Depth values are not negative, so their bits order as the values do.
    uint ignored;
    InterlockedMax(deepest, asuint(most), ignored);
    GroupMemoryBarrierWithGroupSync();
    if (lane == 0u) tile_far[group.y * bin_view.counts.z + group.x] = deepest;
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
// The lights the tile's rectangle reaches, whatever the depth of its surfaces.
groupshared uint chunk_listed;

// Sets `chunk_mask` to the lights of the chunk that reach `tile`, a bit for each lane, and adds those whose rectangle reaches it to `chunk_listed`.
// Every lane of the group calls it, with a barrier before and after the mask is made, so that the mask of the chunk before is read by all the
// lanes before it is cleared.
void chunk_reaching(uint chunk, uint lane, uint lights, uint first, int2 tile, float far) {
    GroupMemoryBarrierWithGroupSync();
    if (lane < 2u) chunk_mask[lane] = 0u;
    GroupMemoryBarrierWithGroupSync();
    uint index = chunk + lane;
    if (index < lights) {
        Light light = light_list[first + index];
        if (reaches_tile(tile_rect(light), tile)) {
            uint ignored;
            InterlockedAdd(chunk_listed, 1u, ignored);
            if (!behind(light, far)) InterlockedOr(chunk_mask[lane >> 5u], 1u << (lane & 31u), ignored);
        }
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
    float far = tile_far_distance(index);
    if (lane == 0u) chunk_listed = 0u;
    uint count = 0u;
    for (uint chunk = 0u; chunk < lights; chunk += LANES) {
        chunk_reaching(chunk, lane, lights, first, tile, far);
        count += countbits(chunk_mask[0]) + countbits(chunk_mask[1]);
    }
    uint listed = min(chunk_listed, 0xFFFFu);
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
    // The length word holds a count in each 16-bit half.
    count = start >= room ? 0u : min(min(count, room - start), 0xFFFFu);
    if (lane == 0u) {
        uint at = bin_view.base.x + 1u + 2u * index;
        tile_words[at] = lists + start - bin_view.base.x;
        tile_words[at + 1u] = count | (max(listed, count) << 16u);
    }
    uint written = 0u;
    for (uint chunk = 0u; chunk < lights && written < count; chunk += LANES) {
        chunk_reaching(chunk, lane, lights, first, tile, far);
        uint low = lane < 32u ? chunk_mask[0] & ((1u << lane) - 1u) : chunk_mask[0];
        uint high = lane < 32u ? 0u : chunk_mask[1] & ((1u << (lane - 32u)) - 1u);
        uint place = written + countbits(low) + countbits(high);
        bool reaches = ((lane < 32u ? chunk_mask[0] >> lane : chunk_mask[1] >> (lane - 32u)) & 1u) != 0u;
        if (reaches && place < count) tile_words[lists + start + place] = chunk + lane;
        written += countbits(chunk_mask[0]) + countbits(chunk_mask[1]);
    }
}
