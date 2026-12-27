#version 330 core

// Bounce light applied to a lit frame (passes/screenspacegi.py). Where the filtered estimates cover a pixel, the
// part of its image-based diffuse light they cover is replaced by the colour of what it sees, which the surface's
// diffuse colour multiplies. What the environment still supplies is written for ambient occlusion to scale.

in vec2 uv;
layout(location = 0) out vec4 colourOut;
layout(location = 1) out vec4 diffuseOut;

layout(std140) uniform SsgiBlock {
    mat4 invProjection;
    mat4 eyeToPrevious;
    vec4 params;
    vec4 sizes;
    vec4 projection;
};

uniform sampler2D scene;
uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;
uniform sampler2D gAmbientDiffuse;
uniform sampler2D gDiffuseColour;
uniform sampler2D bounce;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"

float eyeDistance(float depth) {
    return -viewPositionAt(vec2(0.5), depth).z;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    vec4 colour = texelFetch(scene, pixel, 0);
    // The alpha is the surface's diffuse light over the part of it that arrives in front, which the bounce light
    // gathered in front stands for.
    vec4 diffuseLight = texelFetch(gAmbientDiffuse, pixel, 0);
    vec3 ambient = diffuseLight.rgb;
    float kind = texelFetch(gSurface, pixel, 0).b * 255.0;
    if (kind < 0.5) {
        colourOut = colour;
        diffuseOut = diffuseLight;
        return;
    }
    float depth = texelFetch(sceneDepth, pixel, 0).r;
    vec3 N = viewNormalAt(pixel);
    float z = eyeDistance(depth);
    ivec2 limit = ivec2(1.0 / sizes.zw) - 1;
    vec2 halfPosition = vec2(pixel) * 0.5;
    ivec2 base = ivec2(floor(halfPosition));
    vec2 f = halfPosition - vec2(base);
    vec4 found = vec4(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; ++dy) {
        for (int dx = 0; dx < 2; ++dx) {
            ivec2 at = clamp(base + ivec2(dx, dy), ivec2(0), limit);
            ivec2 other = at * 2;
            float bilinear = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            float dz = abs(eyeDistance(texelFetch(sceneDepth, other, 0).r) - z);
            float w = bilinear * exp(-dz / (0.03 * z + 0.02)) * pow(max(dot(N, viewNormalAt(other)), 0.0), 16.0) + 1e-5;
            found += w * texelFetch(bounce, at, 0);
            total += w;
        }
    }
    found /= total;
    float coverage = clamp(found.a, 0.0, 1.0);
    vec3 diffuseColour = texelFetch(gDiffuseColour, pixel, 0).rgb;
    vec3 result = colour.rgb - coverage * ambient + diffuseColour * diffuseLight.a * found.rgb;
    colourOut = vec4(max(result, vec3(0.0)), colour.a);
    diffuseOut = vec4((1.0 - coverage) * ambient, 1.0);
}
