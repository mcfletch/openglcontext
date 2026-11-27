#version 330 core

// One level of the nearest-depth pyramid (passes/hiz.py): level 0 copies the depth, each level above it
// holds the least depth of the texels of the level below it that it covers.

out vec4 frag;

uniform sampler2D depthSource;   // the scene's depth, read for level 0
uniform sampler2D pyramid;       // the pyramid itself, read at level - 1
layout(std140) uniform HizBlock {
    int level;
};

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    if (level == 0) {
        frag = vec4(texelFetch(depthSource, pixel, 0).r, 0.0, 0.0, 1.0);
        return;
    }
    ivec2 parent = textureSize(pyramid, level - 1);
    ivec2 from = pixel * 2;
    // An odd parent has a last row or column no texel of this level starts at: the last texel takes it too.
    ivec2 to = from + 1;
    if ((parent.x & 1) == 1 && pixel.x == textureSize(pyramid, level).x - 1) to.x += 1;
    if ((parent.y & 1) == 1 && pixel.y == textureSize(pyramid, level).y - 1) to.y += 1;
    float nearest = 1.0;
    for (int y = from.y; y <= to.y; ++y) {
        for (int x = from.x; x <= to.x; ++x) {
            nearest = min(nearest, texelFetch(pyramid, min(ivec2(x, y), parent - 1), level - 1).r);
        }
    }
    frag = vec4(nearest, 0.0, 0.0, 1.0);
}
