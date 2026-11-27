#version 330 core

// The reflection rays of a frame filtered and accumulated (passes/screenspacereflections.py). The
// rays are one a pixel at half resolution, so each pixel takes the neighbouring rays weighted by their
// distance, depth, normal and roughness (radius growing with roughness), radiance and coverage together so a
// ray that missed pulls the coverage down and not the colour of its neighbours. The result is blended with
// the frame before, reprojected, within the range of the rays around the pixel.

in vec2 uv;
out vec4 frag;

layout(std140) uniform SsrBlock {
    mat4 invProjection;
    mat4 projection;
    mat4 eyeToPrevious;
    vec4 params;
    vec4 sizes;
    vec4 history;         // x: 1 where there is a frame before, y: iterations, z: top level, w: weight of the new frame
};

uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;
uniform sampler2D traced;
uniform sampler2D previous;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"

float eyeDistance(float depth) {
    return -viewPositionAt(vec2(0.5), depth).z;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    vec4 surface = texelFetch(gSurface, pixel, 0);
    float kind = surface.b * 255.0;
    float depth = texelFetch(sceneDepth, pixel, 0).r;
    if (kind < 0.5 || kind > 4.5 || depth >= 1.0 || surface.r > params.x) {
        frag = vec4(0.0);
        return;
    }
    vec3 N = viewNormalAt(pixel);
    float z = eyeDistance(depth);
    float roughness = surface.r;
    float sigma = mix(0.6, 2.2, clamp(roughness / max(params.x, 1e-3), 0.0, 1.0));

    ivec2 limit = ivec2(1.0 / sizes.zw) - 1;
    vec2 centre = vec2(pixel) * 0.5;
    ivec2 base = ivec2(floor(centre));
    vec4 sum = vec4(0.0);
    float total = 0.0;
    vec4 low = vec4(1e9);
    vec4 high = vec4(-1e9);
    for (int dy = -2; dy <= 3; ++dy) {
        for (int dx = -2; dx <= 3; ++dx) {
            ivec2 at = clamp(base + ivec2(dx, dy), ivec2(0), limit);
            ivec2 source = at * 2;
            float sourceKind = texelFetch(gSurface, source, 0).b * 255.0;
            if (sourceKind < 0.5) continue;
            vec2 offset = vec2(at) - centre;
            float spatial = exp(-dot(offset, offset) / (2.0 * sigma * sigma));
            float dz = abs(eyeDistance(texelFetch(sceneDepth, source, 0).r) - z);
            float depthWeight = exp(-dz / (0.03 * z + 0.02));
            float normalWeight = pow(max(dot(N, viewNormalAt(source)), 0.0), 8.0);
            float roughWeight = exp(-abs(texelFetch(gSurface, source, 0).r - roughness) * 8.0);
            float w = spatial * depthWeight * normalWeight * roughWeight + 1e-6;
            vec4 ray = texelFetch(traced, at, 0);
            sum += w * ray;
            total += w;
            if (abs(offset.x) <= 1.5 && abs(offset.y) <= 1.5) {
                low = min(low, ray);
                high = max(high, ray);
            }
        }
    }
    vec4 filtered = total > 1e-5 ? sum / total : vec4(0.0);

    // The frame before, found where this surface was.
    vec3 P = viewPositionAt((vec2(pixel) + 0.5) * sizes.xy, depth);
    vec4 before = eyeToPrevious * vec4(P, 1.0);
    vec2 previousUv = before.xy / before.w * 0.5 + 0.5;
    if (history.x > 0.5 && before.w > 0.0 && all(greaterThanEqual(previousUv, vec2(0.0))) && all(lessThanEqual(previousUv, vec2(1.0)))) {
        vec4 earlier = texture(previous, previousUv);
        vec4 slack = 0.5 * (high - low) + 0.02;
        earlier = clamp(earlier, low - slack, high + slack);
        filtered = mix(earlier, filtered, history.w);
    }
    frag = filtered;
}
