// Which lights a fragment is shaded by: all of its view's, or those of its tile (webgpulights.py).  A module declares `frame` (_frame.slang),
// `light_list` and `tile_lists` and then includes this.
#ifndef OGLC_LIGHT_WALK
#define OGLC_LIGHT_WALK

// The side of a tile in pixels (webgpulights.TILE).  A view's tile lists start at its first word, `light_info.y`, with a counter that
// light_bin.slang uses, then the first word of each tile's list, counted from that first word, and the length of the list, and the lights of each tile
// follow in turn.  The length's low 16 bits are the list's; its high 16, where they are not zero, the lights the tile's rectangle reaches before
// those behind its farthest surface are left out (light_bin.slang).
static const uint TILE_SIZE = 32u;
static const uint NO_TILES = 0xFFFFFFFFu;

// The lights a fragment is shaded by: all of its view's in order, or the list of the tile it is in.  `listed` is what the choice of whether its
// lights are selected is made by (_light_select.slang): the lights its tile's rectangle reaches, of which `count` can light what the tile shows.
struct LightWalk {
    uint count;
    uint list;
    uint listed;
};

LightWalk walk_lights(float2 pixel) {
    LightWalk walk;
    walk.list = NO_TILES;
    walk.count = uint(frame.display.w + 0.5);
    if (frame.light_info.y != NO_TILES) {
        uint2 tile = uint2(max(pixel - frame.area.xy, float2(0.0)) / float(TILE_SIZE));
        uint2 last = uint2(max(ceil(frame.area.zw / float(TILE_SIZE)), float2(1.0))) - uint2(1u);
        tile = min(tile, last);
        uint at = frame.light_info.y + 1u + 2u * (tile.y * frame.light_info.z + tile.x);
        walk.list = frame.light_info.y + tile_lists[at];
        uint length = tile_lists[at + 1u];
        walk.count = length & 0xFFFFu;
        walk.listed = max(length >> 16u, walk.count);
        return walk;
    }
    walk.listed = walk.count;
    return walk;
}

// The index among the view's lights of the `k`th light of the walk.
uint walk_index(LightWalk walk, uint k) {
    if (walk.list == NO_TILES) return k;
    return tile_lists[walk.list + k];
}

Light view_light(uint index) {
    return light_list[frame.light_info.x + index];
}

// Whether the draw's light scope leaves light `index` off it: the scope is a bit for each of the first 16 lights (webgpulights.SCOPED_LIGHTS),
// the bits above them being the texture projectors'.
bool scoped_out(uint lights_off, uint index) {
    return index < 16u && (lights_off & (1u << index)) != 0u;
}

#endif
