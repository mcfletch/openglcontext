"""The shaders of the depth probe, which are the same GLSL on every GL-family backend."""

__all__ = ['FRAGMENT', 'VERTEX']

VERTEX = """#version 330 core
layout(location = 0) in ivec2 aSample;
uniform sampler2D uDepth;
uniform int uCount;
flat out float vDepth;
void main() {
    float x = (float(gl_VertexID) + 0.5) / float(uCount) * 2.0 - 1.0;
    gl_Position = vec4(x, 0.0, 0.0, 1.0);
    gl_PointSize = 1.0;
    vDepth = texelFetch(uDepth, aSample, 0).r;
}
"""

FRAGMENT = """#version 330 core
flat in float vDepth;
out vec4 colour;
void main() {
    uint v = min(uint(clamp(vDepth, 0.0, 1.0) * 16777215.0 + 0.5), 16777215u);
    colour = vec4(float(v & 255u), float((v >> 8u) & 255u),
                  float((v >> 16u) & 255u), 255.0) / 255.0;
}
"""
