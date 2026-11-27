#version 330 core

// A texture copied texel for texel into the target being drawn.

out vec4 frag;

uniform sampler2D source;

void main() {
    frag = texelFetch(source, ivec2(gl_FragCoord.xy), 0);
}
