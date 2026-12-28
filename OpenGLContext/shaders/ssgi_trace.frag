#version 330 core

// Screen-space diffuse bounce light at half resolution (passes/screenspacegi.py). Two slices through each pixel, a
// search along each side of them as ambient occlusion's: a sample above the horizon found so far is a surface the
// pixel sees, and it lends its colour from the frame before, taken where it was a frame ago, weighted by the cosine
// of the angle it makes with the normal and by a falloff with distance. The output is the mean radiance of what the
// pixel sees, multiplied by the share of its cosine-weighted hemisphere that was seen (the coverage), in rgb, and
// the coverage in alpha.

in vec2 uv;
out vec4 frag;

layout(std140) uniform SsgiBlock {
    mat4 invProjection;
    mat4 eyeToPrevious;   // eye of this frame to the clip of the frame before
    vec4 params;          // x: radius in metres, y: frame number, z: 1 where there is a frame before
    vec4 sizes;           // xy: one texel of the scene, zw: one texel of this target
    vec4 projection;      // x: projection[0][0], y: projection[1][1]
};

uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;
uniform sampler2D previousColour;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"
#include "_finite_inc.glsl"

const float PI = 3.14159265;
const int SLICES = 2;
const int STEPS = 5;

float gradientNoise(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

vec2 texelCentre(vec2 at) {
    return (floor(at / sizes.xy) + 0.5) * sizes.xy;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy) * 2;
    float kind = texelFetch(gSurface, pixel, 0).b * 255.0;
    float depth = texelFetch(sceneDepth, pixel, 0).r;
    if (params.z < 0.5 || kind < 0.5 || depth >= 1.0) {
        frag = vec4(0.0);
        return;
    }
    vec3 N = viewNormalAt(pixel);
    vec2 centre = (vec2(pixel) + 0.5) * sizes.xy;
    vec3 P = viewPositionAt(centre, depth);
    vec3 V = normalize(-P);
    float radius = params.x;
    float pixelRadius = clamp(radius * projection.y * 0.5 / max(-P.z, 1e-3) / sizes.y, 2.0, 160.0);
    float noise = gradientNoise(gl_FragCoord.xy + 5.588238 * params.y);
    float noiseStep = fract(noise * 3.0 + 0.5 * params.y);

    vec3 gathered = vec3(0.0);
    float seen = 0.0;
    float all = 0.0;
    for (int slice = 0; slice < SLICES; ++slice) {
        float phi = (float(slice) + noise) * PI / float(SLICES);
        vec2 omega = vec2(cos(phi), sin(phi));
        for (int side = 0; side < 2; ++side) {
            float sign = side == 0 ? 1.0 : -1.0;
            float horizon = -1.0;
            for (int tap = 0; tap < STEPS; ++tap) {
                float s = (float(tap) + noiseStep) / float(STEPS);
                s = s * s + 0.01;
                vec2 at = texelCentre(centre + sign * omega * s * pixelRadius * sizes.xy);
                float d = texture(sceneDepth, at).r;
                float weightAll = max(dot(N, normalize(vec3(omega * sign, 0.0))), 0.15) * (1.0 - s);
                all += weightAll;
                if (d >= 1.0 || any(lessThan(at, vec2(0.0))) || any(greaterThan(at, vec2(1.0)))) continue;
                vec3 delta = viewPositionAt(at, d) - P;
                float dist = length(delta);
                if (dist < 1e-3 || dist > radius) continue;
                vec3 l = delta / dist;
                float cosHorizon = dot(l, V);
                if (cosHorizon <= horizon) continue;    // behind a surface already found on this side
                horizon = cosHorizon;
                float cosN = dot(N, l);
                vec3 Ns = decodeNormalOctahedral(texelFetch(gNormal, ivec2(at / sizes.xy), 0).rg);
                float cosS = dot(Ns, -l);
                if (cosN <= 0.0 || cosS <= 0.0) continue;
                float w = cosN * cosS * (1.0 - dist / radius);
                vec4 before = eyeToPrevious * vec4(P + delta, 1.0);
                vec2 previousUv = before.xy / before.w * 0.5 + 0.5;
                if (before.w <= 0.0 || any(lessThan(previousUv, vec2(0.0))) || any(greaterThan(previousUv, vec2(1.0)))) continue;
                vec3 radiance = finiteColour(texture(previousColour, previousUv).rgb);
                radiance *= min(1.0, 16.0 / max(dot(radiance, vec3(0.2126, 0.7152, 0.0722)), 1e-4));
                gathered += w * radiance;
                seen += w;
            }
        }
    }
    float coverage = clamp(seen / max(all, 1e-4), 0.0, 1.0);
    vec3 mean = seen > 1e-5 ? gathered / seen : vec3(0.0);
    frag = vec4(mean * coverage, coverage);
}
