#version 330 core

// Ambient occlusion applied to a lit frame (passes/ambientocclusion.py). The lit pass wrote the image-based
// diffuse and specular light each surface reflects before any occlusion; this takes the part of each the
// occlusion hides out of the colour. Diffuse is scaled by the visibility with Jimenez's multi-bounce
// approximation, specular by the overlap of the visibility cone around the bent normal and the cone of
// the specular lobe around the reflection (Oat and Sander, "Ambient Aperture Lighting", 2007).

in vec2 uv;
out vec4 frag;

layout(std140) uniform AoBlock {
    mat4 invProjection;
    vec4 params;          // x: radius in metres, y: falloff range, z: frame number, w: intensity
    vec4 sizes;           // xy: one texel of the scene, zw: one texel of the occlusion target
    vec4 projection;
};

uniform sampler2D scene;
uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;
uniform sampler2D gAmbientDiffuse;
uniform sampler2D gAmbientSpecular;
uniform sampler2D occlusion;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"

const float PI = 3.14159265;

float multiBounce(float visibility, float albedo) {
    float a = 2.0404 * albedo - 0.3324;
    float b = -4.7951 * albedo + 0.6417;
    float c = 2.7552 * albedo + 0.6903;
    return max(visibility, ((visibility * a + b) * visibility + c) * visibility);
}

// The area of the overlap of two caps of half-angles a and b, their axes delta apart, as a share of a cap
// of half-angle b.
float capOverlap(float a, float b, float delta) {
    float low = abs(a - b);
    float whole = 2.0 * PI * (1.0 - cos(min(a, b)));
    if (delta >= a + b) return 0.0;
    float t = delta <= low ? 0.0 : (delta - low) / max(a + b - low, 1e-4);
    float share = smoothstep(0.0, 1.0, 1.0 - t);
    return share * whole / max(2.0 * PI * (1.0 - cos(b)), 1e-4);
}

float eyeDistance(float depth) {
    return -viewPositionAt(vec2(0.5), depth).z;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    vec4 colour = texelFetch(scene, pixel, 0);
    vec4 surface = texelFetch(gSurface, pixel, 0);
    float kind = surface.b * 255.0;
    float depth = texelFetch(sceneDepth, pixel, 0).r;
    if (kind < 0.5 || depth >= 1.0) {
        frag = colour;
        return;
    }
    vec3 N = viewNormalAt(pixel);
    float z = eyeDistance(depth);

    // The occlusion target is half the scene's size: its four nearest texels, weighted by how near they are
    // and how alike their surface is, so the occlusion does not bleed across a depth edge.
    ivec2 limit = ivec2(1.0 / sizes.zw) - 1;
    vec2 halfPosition = (vec2(pixel) + 0.5) * 0.5 - 0.5;
    ivec2 base = ivec2(floor(halfPosition));
    vec2 f = halfPosition - vec2(base);
    float visibility = 0.0;
    vec3 bent = vec3(0.0);
    float total = 0.0;
    for (int dy = 0; dy < 2; ++dy) {
        for (int dx = 0; dx < 2; ++dx) {
            ivec2 at = clamp(base + ivec2(dx, dy), ivec2(0), limit);
            ivec2 source = at * 2;
            float bilinear = (dx == 0 ? 1.0 - f.x : f.x) * (dy == 0 ? 1.0 - f.y : f.y);
            float dz = abs(eyeDistance(texelFetch(sceneDepth, source, 0).r) - z);
            float depthWeight = exp(-dz / (0.03 * z + 0.02));
            float normalWeight = pow(max(dot(N, viewNormalAt(source)), 0.0), 16.0);
            float w = bilinear * depthWeight * normalWeight + 1e-5;
            vec4 taken = texelFetch(occlusion, at, 0);
            visibility += w * taken.a;
            bent += w * (taken.rgb * 2.0 - 1.0);
            total += w;
        }
    }
    visibility = pow(clamp(visibility / total, 0.0, 1.0), params.w);
    bent = dot(bent, bent) > 1e-8 ? normalize(bent) : N;

    float diffuseVisible = multiBounce(visibility, surface.a);
    float specularVisible = 1.0;
    if (kind < 4.5) {
        vec3 P = viewPositionAt((vec2(pixel) + 0.5) * sizes.xy, depth);
        vec3 R = reflect(normalize(P), N);
        float lobe = clamp(0.5 * PI * surface.r, 0.05, 0.5 * PI);
        float cone = asin(sqrt(clamp(visibility, 0.0, 1.0)));
        float delta = acos(clamp(dot(bent, R), -1.0, 1.0));
        specularVisible = clamp(capOverlap(cone, lobe, delta), 0.0, 1.0);
    }
    vec3 diffuse = texelFetch(gAmbientDiffuse, pixel, 0).rgb;
    vec3 specular = texelFetch(gAmbientSpecular, pixel, 0).rgb;
    vec3 result = colour.rgb - (1.0 - diffuseVisible) * diffuse - (1.0 - specularVisible) * specular;
    frag = vec4(max(result, vec3(0.0)), colour.a);
}
