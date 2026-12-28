#version 330 core

// The reflection rays of a frame filtered and accumulated (passes/screenspacereflections.py), at the rays'
// size. Each ray takes the neighbouring rays weighted by their
// distance, depth, normal and roughness (radius growing with roughness), radiance and coverage together so a
// ray that missed pulls the coverage down and not the colour of its neighbours. The result is blended with
// the frame before, reprojected, within the range of the rays around the pixel.

in vec2 uv;
layout(location = 0) out vec4 frag;
layout(location = 1) out float distanceOut;   // in front of the eye, 0 for no surface: what the next frame checks against

layout(std140) uniform SsrBlock {
    mat4 invProjection;
    mat4 projection;
    mat4 eyeToPrevious;
    vec4 params;
    vec4 sizes;
    vec4 history;         // x: 1 where there is a frame before, y: iterations, z: top level, w: weight of the new frame
    vec4 lobe;            // x: weight of the new frame on a rough surface
};

uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;
uniform sampler2D traced;
uniform sampler2D previous;
uniform sampler2D previousGuide;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"
#include "_surface_history_inc.glsl"

float eyeDistance(float depth) {
    return -viewPositionAt(vec2(0.5), depth).z;
}

// The point of the eye space that is `distance` in front of the eye, in the direction of the target's pixel `pixel`.
vec3 eyePoint(ivec2 pixel, float distance) {
    vec4 near = invProjection * vec4((vec2(pixel * 2) + 0.5) * sizes.xy * 2.0 - 1.0, 0.0, 1.0);
    vec3 onRay = near.xyz / near.w;
    return onRay * (distance / max(-onRay.z, 1e-6));
}

void main() {
    // This is drawn at the rays' size: the pixel stands for the corner of its 2 x 2 block of the scene.
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    ivec2 source = pixel * 2;
    vec4 surface = texelFetch(gSurface, source, 0);
    float kind = surface.b * 255.0;
    float depth = texelFetch(sceneDepth, source, 0).r;
    bool shown = kind >= 0.5 && depth < 1.0;
    distanceOut = shown ? max(-viewPositionAt((vec2(source) + 0.5) * sizes.xy, depth).z, 1e-4) : 0.0;
    if (!shown || kind > 4.5 || surface.r > params.x) {
        frag = vec4(0.0);
        return;
    }
    vec3 N = viewNormalAt(source);
    float z = eyeDistance(depth);
    float roughness = surface.r;
    float roughShare = clamp(roughness / max(params.x, 1e-3), 0.0, 1.0);
    float sigma = mix(SSR_SIGMA_MIRROR, SSR_SIGMA_ROUGH, roughShare);
    int reach = roughShare < SSR_NARROW_ROUGHNESS ? 1 : roughShare > SSR_WIDE_ROUGHNESS ? 3 : 2;

    ivec2 limit = ivec2(1.0 / sizes.zw) - 1;
    // The mean brightness of the rays about the pixel, which a ray far brighter than it is held to: a small bright
    // thing in a rough lobe is found by a ray in a few.
    float meanLuminance = 0.0;
    float valid = 0.0;
    for (int dy = -reach; dy <= reach; ++dy) {
        for (int dx = -reach; dx <= reach; ++dx) {
            ivec2 at = clamp(pixel + ivec2(dx, dy), ivec2(0), limit);
            if (texelFetch(gSurface, at * 2, 0).b < 0.002) continue;
            meanLuminance += dot(texelFetch(traced, at, 0).rgb, vec3(0.2126, 0.7152, 0.0722));
            valid += 1.0;
        }
    }
    meanLuminance /= max(valid, 1.0);

    vec4 sum = vec4(0.0);
    float total = 0.0;
    vec4 mean = vec4(0.0);
    vec4 moment = vec4(0.0);
    float near = 0.0;
    float hits = 0.0;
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
            float roughWeight = exp(-abs(otherSurface.r - roughness) * SSR_ROUGHNESS_FALLOFF);
            float w = spatial * depthWeight * normalWeight * roughWeight + 1e-6;
            vec4 ray = texelFetch(traced, at, 0);
            float brightness = dot(ray.rgb, vec3(0.2126, 0.7152, 0.0722));
            float held = 2.0 * meanLuminance + 0.03;
            w /= 1.0 + (brightness * brightness) / (held * held);
            sum += w * ray;
            total += w;
            if (abs(dx) <= 1 && abs(dy) <= 1) {
                mean += ray;
                moment += ray * ray;
                near += 1.0;
                hits += ray.a;
            }
        }
    }
    vec4 filtered = total > 0.0 ? sum / total : vec4(0.0);

    // The rays of a rough lobe that all met something do not show that every ray would: some are taken to have met
    // nothing, and as many to have met what the others did, in the spread the frame before is held to.
    float roughLobe = smoothstep(SSR_MIRROR_ROUGHNESS, SSR_LOBE_ROUGHNESS, roughness);
    vec4 hitColour = vec4(mean.rgb / max(hits, 1.0), 1.0);
    float unseen = roughLobe * SSR_UNSEEN_RAYS;
    float counted = max(near + 2.0 * unseen, 1.0);
    mean = (mean + unseen * hitColour) / counted;
    moment = (moment + unseen * hitColour * hitColour) / counted;

    // The frame before, found where this surface was, from the texels that showed this surface then.
    vec3 P = eyePoint(pixel, z);
    vec4 before = eyeToPrevious * vec4(P, 1.0);
    vec2 previousUv = before.xy / before.w * 0.5 + 0.5;
    if (history.x > 0.5 && before.w > 0.0 && all(greaterThanEqual(previousUv, vec2(0.0))) && all(lessThanEqual(previousUv, vec2(1.0)))) {
        float footprint = length(eyePoint(pixel + ivec2(1, 0), z) - P);
        bool found;
        vec4 earlier = historyAt(historyUv(previousUv, sizes.xy, textureSize(previous, 0)), before.w,
                                 historyTolerance(before.w, footprint, N), found);
        if (found) {
            vec4 spread = SSR_HISTORY_SIGMAS * sqrt(max(moment - mean * mean, vec4(0.0))) + 0.02;
            // A mirror's reflection slides with the camera and is held to the rays about the pixel.  So few of a rough
            // lobe's rays find a small bright thing that the rays about a pixel often all miss it, or all meet it: held
            // to them, the history would show each frame's pattern of rays, so a rough surface's is kept.
            earlier = mix(clamp(earlier, mean - spread, mean + spread), earlier, roughLobe);
            filtered = total > 0.0 ? mix(earlier, filtered, mix(history.w, lobe.x, roughLobe)) : earlier;
        }
    }
    frag = filtered;
}
