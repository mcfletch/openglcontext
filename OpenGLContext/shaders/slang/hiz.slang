// The nearest-depth pyramid of hiz.frag in Slang (passes/device/screenreflections.py): level 0 holds the least depth of each 2 x 2 texels of the
// scene's depth, each level above it the least depth of the texels of the level below it that it covers.
//
// The pyramid's rows are counted from the bottom, as the trace's arithmetic counts them: level 0 turns the depth texture's rows over
// where it reads, and the levels above reduce the pyramid's own rows.

#include "_fullscreen.slang"

[[vk::binding(0, 0)]] DepthTexture2D depth_source;
[[vk::binding(1, 0)]] Texture2D<float4> pyramid;

// The first and last texel of the parent that a texel of a level covers.
struct Footprint {
    int2 first;
    int2 last;
};

// What the texel `pixel` of a level of size `size` covers: an odd parent has a last row or column no texel of the level starts at,
// which the last texel takes too.
Footprint footprint(int2 pixel, int2 parent, int2 size) {
    Footprint box;
    box.first = pixel * 2;
    box.last = box.first + int2(1);
    if ((parent.x & 1) == 1 && pixel.x == size.x - 1) box.last.x += 1;
    if ((parent.y & 1) == 1 && pixel.y == size.y - 1) box.last.y += 1;
    return box;
}

// Level 0, from the depth.
[shader("fragment")]
float4 hiz_base(Screen input) : SV_Target {
    int2 pixel = int2(input.clip.xy);
    uint width, height;
    depth_source.GetDimensions(width, height);
    int2 parent = int2(int(width), int(height));
    Footprint box = footprint(pixel, parent, max(parent / 2, int2(1)));
    float nearest = 1.0;
    for (int y = box.first.y; y <= box.last.y; y++) {
        for (int x = box.first.x; x <= box.last.x; x++) {
            int2 at = min(int2(x, y), parent - int2(1));
            nearest = min(nearest, depth_source.Load(int3(at.x, parent.y - 1 - at.y, 0)));
        }
    }
    return float4(nearest, 0.0, 0.0, 1.0);
}

// The level above `pyramid`, which is bound as the one level below it.
[shader("fragment")]
float4 hiz_reduce(Screen input) : SV_Target {
    int2 pixel = int2(input.clip.xy);
    uint width, height;
    pyramid.GetDimensions(width, height);
    int2 parent = int2(int(width), int(height));
    Footprint box = footprint(pixel, parent, max(parent / 2, int2(1)));
    float nearest = 1.0;
    for (int y = box.first.y; y <= box.last.y; y++) {
        for (int x = box.first.x; x <= box.last.x; x++) {
            nearest = min(nearest, pyramid.Load(int3(min(int2(x, y), parent - int2(1)), 0)).r);
        }
    }
    return float4(nearest, 0.0, 0.0, 1.0);
}
