#version 330 core

// The layers of a radiance capture laid out as tiles of one 2D texture, so a single read returns them all.

uniform sampler2DArray faces;
uniform int tileSize;
uniform int columns;
uniform int layers;

out vec4 fragColor;

void main() {
    ivec2 texel = ivec2(gl_FragCoord.xy);
    int layer = (texel.y / tileSize) * columns + texel.x / tileSize;
    fragColor = layer < layers
        ? texelFetch(faces, ivec3(texel.x % tileSize, texel.y % tileSize, layer), 0)
        : vec4(0.0);
}
