#version 330 core

// Ground-truth ambient occlusion at half resolution (Jimenez, Wu, Pesce and Jarabo, "Practical Real-Time
// Strategies for Accurate Indirect Occlusion", 2016): two screen-space slices through each pixel, the
// horizon found on each side of each, and the cosine-weighted visible arc integrated. The output is the
// visibility in alpha and the bent normal (the cosine-weighted mean unoccluded direction, in view space)
// in rgb as 0.5 + 0.5 * direction.

in vec2 uv;
layout(location = 0) out vec4 frag;

layout(std140) uniform AoBlock {
    mat4 invProjection;   // eye from clip, for the projection the frame was drawn with
    vec4 params;          // x: radius in metres, y: falloff range as a share of the radius, z: frame number
    vec4 sizes;           // xy: one texel of the scene, zw: one texel of this target
    vec4 projection;      // x: projection[0][0], y: projection[1][1]
};

uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"
#include "_geometric_normal_inc.glsl"

const float PI = 3.14159265;
const int SLICES = 2;
const int STEPS = 6;

float gradientNoise(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

// The centre of the scene's texel that holds `at`: a depth is the depth of its texel's centre.
vec2 texelCentre(vec2 at) {
    return (floor(at / sizes.xy) + 0.5) * sizes.xy;
}

// How far a sample stands above the triangle's plane, 0 in it and 1 from about three degrees up.  A tap is moved to its
// texel's centre, off the slice's line, so a sample of the surface itself can read as above the horizon of a slanted surface.
// Nor does one count that is above by no more than `unsure`, the error of the two points found from the depth buffer.
float abovePlane(vec3 flatNormal, vec3 delta, float dist, float unsure) {
    return clamp(((dot(flatNormal, delta) - unsure) / dist - 0.01) * 20.0, 0.0, 1.0);
}

float horizonDepth(vec2 at) {
    return texture(sceneDepth, at).r;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy) * 2;
    // The pixel the target's texel stands for is the corner of its 2 x 2 block, so its depth is read there
    // and its position is that pixel's own.
    vec2 centre = (vec2(pixel) + 0.5) * sizes.xy;
    float depth = texelFetch(sceneDepth, pixel, 0).r;
    float surface = texelFetch(gSurface, pixel, 0).b * 255.0;
    if (surface < 0.5 || depth >= 1.0) {
        frag = vec4(0.5, 0.5, 1.0, 1.0);
        return;
    }
    vec3 N = viewNormalAt(pixel);
    vec3 P = viewPositionAt(centre, depth);
    vec3 V = normalize(-P);
    vec3 flatNormal = resolvedNormal(sizes.xy, pixel, P, N);
    float unsure = 2.0 * length(viewPositionAt(centre, depth - DEPTH_STEP) - P);
    float radius = params.x;
    float falloffFrom = radius * (1.0 - params.y);
    float falloffMul = -1.0 / max(radius - falloffFrom, 1e-4);
    float falloffAdd = radius / max(radius - falloffFrom, 1e-4);

    // The radius on the screen in pixels, from the vertical scale of the projection.
    float pixelRadius = clamp(radius * projection.y * 0.5 / max(-P.z, 1e-3) / sizes.y, 2.0, 96.0);
    float noise = gradientNoise(gl_FragCoord.xy + 5.588238 * params.z);
    float noiseStep = fract(noise * 3.0 + 0.5 * params.z);

    float visibility = 0.0;
    float openHemisphere = 0.0;
    vec3 bent = vec3(0.0);
    vec3 bentOpen = vec3(0.0);
    for (int slice = 0; slice < SLICES; ++slice) {
        float phi = (float(slice) + noise) * PI / float(SLICES);
        vec2 omega = vec2(cos(phi), sin(phi));
        vec3 direction = vec3(omega, 0.0);
        vec3 ortho = direction - dot(direction, V) * V;
        vec3 axis = normalize(cross(ortho, V));
        vec3 projectedN = N - axis * dot(N, axis);
        float projectedLength = length(projectedN);
        float signN = sign(dot(ortho, projectedN));
        float cosN = clamp(dot(projectedN, V) / max(projectedLength, 1e-4), 0.0, 1.0);
        float n = signN * acos(cosN);
        float low0 = cos(n + PI * 0.5);
        float low1 = cos(n - PI * 0.5);
        float horizon0 = low0;
        float horizon1 = low1;
        for (int tap = 0; tap < STEPS; ++tap) {
            float s = (float(tap) + noiseStep) / float(STEPS);
            s = s * s + 0.01;
            vec2 offset = omega * s * pixelRadius * sizes.xy;
            vec2 at0 = texelCentre(centre + offset);
            vec2 at1 = texelCentre(centre - offset);
            float d0 = horizonDepth(at0);
            float d1 = horizonDepth(at1);
            vec3 delta0 = d0 < 1.0 ? viewPositionAt(at0, d0) - P : vec3(0.0);
            float dist0 = length(delta0);
            // A sample in the pixel's own texel is the surface itself and says nothing of its horizon.
            if (dist0 > 1e-3) {
                float shc = dot(delta0 / dist0, V);
                shc = mix(low0, shc, clamp(dist0 * falloffMul + falloffAdd, 0.0, 1.0) * abovePlane(flatNormal, delta0, dist0, unsure));
                horizon0 = max(horizon0, shc);
            }
            vec3 delta1 = d1 < 1.0 ? viewPositionAt(at1, d1) - P : vec3(0.0);
            float dist1 = length(delta1);
            if (dist1 > 1e-3) {
                float shc = dot(delta1 / dist1, V);
                shc = mix(low1, shc, clamp(dist1 * falloffMul + falloffAdd, 0.0, 1.0) * abovePlane(flatNormal, delta1, dist1, unsure));
                horizon1 = max(horizon1, shc);
            }
        }
        // Too dark at grazing angles without this, as in the reference
        projectedLength = mix(projectedLength, 1.0, 0.05);
        float h0 = -acos(clamp(horizon1, -1.0, 1.0));
        float h1 = acos(clamp(horizon0, -1.0, 1.0));
        h0 = n + clamp(h0 - n, -PI * 0.5, PI * 0.5);
        h1 = n + clamp(h1 - n, -PI * 0.5, PI * 0.5);
        float arc0 = (cosN + 2.0 * h0 * sin(n) - cos(2.0 * h0 - n)) * 0.25;
        float arc1 = (cosN + 2.0 * h1 * sin(n) - cos(2.0 * h1 - n)) * 0.25;
        visibility += projectedLength * (arc0 + arc1);
        openHemisphere += projectedLength * (cosN + n * sin(n));

        // The cosine-weighted direction over the visible arc [h0, h1], in the plane of V and the slice.
        vec3 tangent = normalize(ortho);
        float alongV = 0.5 * (0.5 * (sin(2.0 * h1 - n) - sin(2.0 * h0 - n)) + (h1 - h0) * cos(n));
        float alongT = 0.5 * (-0.5 * (cos(2.0 * h1 - n) - cos(2.0 * h0 - n)) + (h1 - h0) * sin(n));
        bent += projectedLength * (alongV * V + alongT * tangent);
        bentOpen += projectedLength * (0.5 * PI) * (cos(n) * V + sin(n) * tangent);
    }
    // As a share of what the same slices give an open hemisphere, which two of them miss 1 by on a slanted surface
    visibility = clamp(visibility / max(openHemisphere, 1e-4), 0.0, 1.0);
    // Slices through V see the normal's projection, which leans towards V; what the occluders take away
    // from an open hemisphere is added to the normal instead of the sum being used as it is.
    bent = normalize(N + (bent - bentOpen) / (float(SLICES) * 0.5 * PI));
    frag = vec4(bent * 0.5 + 0.5, visibility);
}
