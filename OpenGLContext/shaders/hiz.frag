#version 330 core

// One level of the nearest-depth pyramid (passes/hiz.py): level 0 holds the least depth of each 2 x 2 texels of
// the depth, each level above it the least depth of the texels of the level below it that it covers.

out vec4 frag;

uniform sampler2D depthSource;   // the scene's depth, read for level 0
uniform sampler2D pyramid;       // the pyramid itself, read at level - 1
layout(std140) uniform HizBlock {
    int level;
};

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    // Level 0 covers 2 x 2 texels of the depth; each level above covers 2 x 2 of the one below. A parent
    // of odd size has a last row or column no texel starts at: the last texel takes it too.
    bool base = level == 0;
    ivec2 parent = base ? textureSize(depthSource, 0) : textureSize(pyramid, level - 1);
    ivec2 from = pixel * 2;
    ivec2 to = from + 1;
    if ((parent.x & 1) == 1 && pixel.x == textureSize(pyramid, level).x - 1) to.x += 1;
    if ((parent.y & 1) == 1 && pixel.y == textureSize(pyramid, level).y - 1) to.y += 1;
    float nearest = 1.0;
    for (int y = from.y; y <= to.y; ++y) {
        for (int x = from.x; x <= to.x; ++x) {
            ivec2 at = min(ivec2(x, y), parent - 1);
            nearest = min(nearest, base ? texelFetch(depthSource, at, 0).r : texelFetch(pyramid, at, level - 1).r);
        }
    }
    frag = vec4(nearest, 0.0, 0.0, 1.0);
}
