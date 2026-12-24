#version 330 core

// The filter of the half-size ambient occlusion (passes/ambientocclusion.py). The search turns its two slices by a
// pattern that repeats every few texels, so one texel of it is a rough estimate; this averages the 4 x 4 texels about
// each, weighting each by how near its surface is to the plane of the texel's triangle and how alike they face.

layout(location = 0) out vec4 frag;

layout(std140) uniform AoBlock {
    mat4 invProjection;
    vec4 params;
    vec4 sizes;           // xy: one texel of the scene, zw: one texel of this target
    vec4 projection;
};

uniform sampler2D searched;
uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"
#include "_geometric_normal_inc.glsl"

vec3 positionOf(ivec2 pixel) {
    return viewPositionAt((vec2(pixel) + 0.5) * sizes.xy, texelFetch(sceneDepth, pixel, 0).r);
}

void main() {
    ivec2 texel = ivec2(gl_FragCoord.xy);
    ivec2 pixel = texel * 2;
    float surface = texelFetch(gSurface, pixel, 0).b * 255.0;
    if (surface < 0.5 || texelFetch(sceneDepth, pixel, 0).r >= 1.0) {
        frag = texelFetch(searched, texel, 0);
        return;
    }
    vec3 P = positionOf(pixel);
    vec3 flatNormal = geometricNormal(sizes.xy, pixel, P, viewNormalAt(pixel));
    ivec2 limit = textureSize(searched, 0) - 1;
    vec4 sum = vec4(0.0);
    float total = 0.0;
    for (int dy = -1; dy <= 2; ++dy) {
        for (int dx = -1; dx <= 2; ++dx) {
            ivec2 at = clamp(texel + ivec2(dx, dy), ivec2(0), limit);
            ivec2 source = at * 2;
            vec3 position = positionOf(source);
            vec3 other = geometricNormal(sizes.xy, source, position, viewNormalAt(source));
            float offPlane = abs(dot(position - P, flatNormal));
            float w = exp(-offPlane / (0.01 * -P.z + 0.01)) * pow(max(dot(flatNormal, other), 0.0), 8.0) + 1e-5;
            sum += w * texelFetch(searched, at, 0);
            total += w;
        }
    }
    frag = sum / total;
}
