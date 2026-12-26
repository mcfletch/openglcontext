// The four texels of a signal traced at half the frame's size that are nearest a pixel of the frame, for the passes that apply one.
// Pixels are counted from the bottom, and the signal's rows from the top as a texture's are.
#ifndef OGLC_HALF_TAPS
#define OGLC_HALF_TAPS

struct HalfTaps {
    int2 base;
    float2 share;
    int2 limit;
};

struct HalfTap {
    int3 texel;      // the texel, as the signal's Load takes it
    int2 pixel;      // the pixel of the frame it was traced for, the first of its 2 x 2 block
    float bilinear;  // its weight by its distance alone
};

HalfTaps half_taps(Texture2D<float4> signal, int2 pixel) {
    HalfTaps taps;
    uint width, height;
    signal.GetDimensions(width, height);
    taps.limit = int2(int(width), int(height)) - int2(1);
    float2 position = float2(pixel) * 0.5;
    taps.base = int2(floor(position));
    taps.share = position - float2(taps.base);
    return taps;
}

// Tap `dx`, `dy` of the four, each 0 or 1.
HalfTap half_tap(HalfTaps taps, int dx, int dy) {
    HalfTap tap;
    int2 at = clamp(taps.base + int2(dx, dy), int2(0), taps.limit);
    tap.texel = int3(at.x, taps.limit.y - at.y, 0);
    tap.pixel = at * 2;
    tap.bilinear = (dx == 0 ? 1.0 - taps.share.x : taps.share.x) * (dy == 0 ? 1.0 - taps.share.y : taps.share.y);
    return tap;
}

#endif
