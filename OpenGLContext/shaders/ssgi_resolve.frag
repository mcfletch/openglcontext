#version 330 core

// The bounce light of a frame filtered and accumulated (passes/screenspacegi.py), at the rays' size. Each
// estimate takes the neighbouring ones weighted by their distance, depth and normal, radiance and coverage
// together so an estimate that saw nothing pulls the coverage down and not the colour of its neighbours. The result is blended with
// the frame before, reprojected, within the range of the rays around the pixel.

in vec2 uv;
out vec4 frag;

layout(std140) uniform SsgiBlock {
    mat4 invProjection;
    mat4 eyeToPrevious;
    vec4 params;          // x: radius in metres, y: frame number, z: 1 where there is a frame before, w: weight of the new frame
    vec4 sizes;           // xy: one texel of the scene, zw: one texel of the rays' target
    vec4 projection;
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
    // This is drawn at the rays' size: the pixel stands for the corner of its 2 x 2 block of the scene.
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    ivec2 source = pixel * 2;
    vec4 surface = texelFetch(gSurface, source, 0);
    float kind = surface.b * 255.0;
    float depth = texelFetch(sceneDepth, source, 0).r;
    if (kind < 0.5 || depth >= 1.0) {
        frag = vec4(0.0);
        return;
    }
    vec3 N = viewNormalAt(source);
    float z = eyeDistance(depth);
    float sigma = 1.4;
    int reach = 2;

    ivec2 limit = ivec2(1.0 / sizes.zw) - 1;
    vec4 sum = vec4(0.0);
    float total = 0.0;
    vec4 low = vec4(1e9);
    vec4 high = vec4(-1e9);
    for (int dy = -reach; dy <= reach; ++dy) {
        for (int dx = -reach; dx <= reach; ++dx) {
            ivec2 at = clamp(pixel + ivec2(dx, dy), ivec2(0), limit);
            ivec2 other = at * 2;
            vec4 otherSurface = texelFetch(gSurface, other, 0);
            if (otherSurface.b < 0.002) continue;
            float spatial = exp(-float(dx * dx + dy * dy) / (2.0 * sigma * sigma));
            float dz = abs(eyeDistance(texelFetch(sceneDepth, other, 0).r) - z);
            float depthWeight = exp(-dz / (0.03 * z + 0.02));
            float normalWeight = pow(max(dot(N, viewNormalAt(other)), 0.0), 8.0);
            float w = spatial * depthWeight * normalWeight + 1e-6;
            vec4 ray = texelFetch(traced, at, 0);
            sum += w * ray;
            total += w;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                low = min(low, ray);
                high = max(high, ray);
            }
        }
    }
    vec4 filtered = total > 1e-5 ? sum / total : vec4(0.0);

    // The frame before, found where this surface was.
    vec3 P = viewPositionAt((vec2(source) + 0.5) * sizes.xy, depth);
    vec4 before = eyeToPrevious * vec4(P, 1.0);
    vec2 previousUv = before.xy / before.w * 0.5 + 0.5;
    if (params.z > 0.5 && before.w > 0.0 && all(greaterThanEqual(previousUv, vec2(0.0))) && all(lessThanEqual(previousUv, vec2(1.0)))) {
        vec4 earlier = texture(previous, previousUv);
        vec4 slack = 0.5 * (high - low) + 0.02;
        earlier = clamp(earlier, low - slack, high + slack);
        filtered = mix(earlier, filtered, params.w);
    }
    frag = filtered;
}
