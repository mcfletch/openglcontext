#version 330 core

// Screen-space reflections at half resolution, one ray a pixel (passes/screenspacereflections.py).
// The ray is a GGX visible-normal sample (Heitz 2018) reflected about the surface, traced through the
// nearest-depth pyramid (Uludag, GPU Pro 5), and the colour is the previous frame's, taken where the hit was
// a frame ago. The output is the radiance multiplied by the coverage in rgb, and the coverage in alpha: 1 for
// a hit, 0 for a miss, fading over the edge of the screen.

in vec2 uv;
out vec4 frag;

layout(std140) uniform SsrBlock {
    mat4 invProjection;   // eye from clip, for the projection the frame was drawn with
    mat4 projection;      // clip from eye
    mat4 eyeToPrevious;   // eye of this frame to the clip of the frame before
    vec4 params;          // x: roughness above which there is no reflection, y: thickness in metres, z: frame, w: reach in metres
    vec4 sizes;           // xy: one texel of the scene, zw: one texel of this target
    vec4 history;         // x: 1 where there is a frame before, y: iterations the trace may take, z: the top level of the traversal
    vec4 lobe;            // read by ssr_resolve.frag
};

uniform sampler2D sceneDepth;
uniform sampler2D gNormal;
uniform sampler2D gSurface;
uniform sampler2D pyramid;
uniform sampler2D previousColour;
uniform sampler2D previousDepth;

#include "_octahedral_inc.glsl"
#include "_gbuffer_inc.glsl"
#include "_finite_inc.glsl"

const float PI = 3.14159265;
const int MAX_ITERATIONS = 64;

float gradientNoise(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

// A direction from the distribution of the normals visible from `view`, both in the surface's frame (z is the normal).
vec3 sampleVisibleNormal(vec3 view, float alpha, vec2 u) {
    vec3 h = normalize(vec3(alpha * view.x, alpha * view.y, view.z));
    float lensq = h.x * h.x + h.y * h.y;
    vec3 t1 = lensq > 0.0 ? vec3(-h.y, h.x, 0.0) * inversesqrt(lensq) : vec3(1.0, 0.0, 0.0);
    vec3 t2 = cross(h, t1);
    float r = sqrt(u.x);
    float phi = 2.0 * PI * u.y;
    float a = r * cos(phi);
    float b = r * sin(phi);
    float s = 0.5 * (1.0 + h.z);
    b = (1.0 - s) * sqrt(max(1.0 - a * a, 0.0)) + s * b;
    vec3 n = a * t1 + b * t2 + sqrt(max(1.0 - a * a - b * b, 0.0)) * h;
    return normalize(vec3(alpha * n.x, alpha * n.y, max(0.0, n.z)));
}

// The scene point on the screen: uv and depth in [0, 1] of a point in the eye's space.
vec3 screenOf(vec3 eye) {
    vec4 clip = projection * vec4(eye, 1.0);
    vec3 ndc = clip.xyz / clip.w;
    return vec3(ndc.xy * 0.5 + 0.5, ndc.z * 0.5 + 0.5);
}

vec2 cellCount(int level) {
    return vec2(max(textureSize(sceneDepth, 0) >> level, ivec2(1)));
}

vec3 toCellBoundary(vec3 o, vec3 d, vec2 cell, vec2 cells, vec2 direction) {
    vec2 boundary = (cell + max(direction, vec2(0.0))) / cells + direction * 1e-5;
    vec2 t = (boundary - o.xy) / d.xy;
    return o + d * min(t.x, t.y);
}

// The nearest depth of a cell of the traversal's level: level 0 is the scene's depth, level n the pyramid's n - 1.
float nearestAt(ivec2 cell, int level) {
    if (level == 0) return texelFetch(sceneDepth, cell, 0).r;
    // The pyramid's size at that level is the depth's size halved `level` times, which is what cellCount gives;
    // textureSize of a level the loop chooses reads a wrong size on some drivers (llvmpipe).
    return texelFetch(pyramid, min(cell, ivec2(cellCount(level)) - 1), level - 1).r;
}

float eyeDepth(float depth) {
    return -viewPositionAt(vec2(0.5), depth).z;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy) * 2;
    vec4 surface = texelFetch(gSurface, pixel, 0);
    float kind = surface.b * 255.0;
    float roughness = surface.r;
    float depth = texelFetch(sceneDepth, pixel, 0).r;
    if (history.x < 0.5 || kind < 0.5 || kind > 4.5 || depth >= 1.0 || roughness > params.x) {
        frag = vec4(0.0);
        return;
    }
    vec3 N = viewNormalAt(pixel);
    vec3 P = viewPositionAt((vec2(pixel) + 0.5) * sizes.xy, depth);
    vec3 I = normalize(P);

    // A visible normal for this pixel's roughness, in the frame of N, and the reflection about it.
    vec3 up = abs(N.z) < 0.99 ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0);
    vec3 tangent = normalize(cross(up, N));
    vec3 bitangent = cross(N, tangent);
    vec3 view = vec3(dot(-I, tangent), dot(-I, bitangent), dot(-I, N));
    // A per-pixel offset advanced each frame by the steps of the R2 sequence (Roberts), so the points one pixel
    // takes over successive frames cover the square evenly.
    vec2 offset = vec2(gradientNoise(gl_FragCoord.xy), gradientNoise(gl_FragCoord.yx * 1.7 + 3.0));
    vec2 u = fract(offset + vec2(0.7548776662, 0.5698402910) * params.z);
    float alpha = max(roughness * roughness, 1e-3);
    vec3 h = sampleVisibleNormal(view, alpha, u);
    vec3 R = reflect(I, normalize(h.x * tangent + h.y * bitangent + h.z * N));
    if (dot(R, N) <= 0.0) {
        frag = vec4(0.0);
        return;
    }

    // The ray as a segment on the screen, from the surface to where it leaves the reach or the near plane.
    vec3 start3 = P + N * 0.01 * max(-P.z, 1.0);
    float reach = params.w;
    if (R.z > 0.0) reach = min(reach, max(-start3.z - 0.05, 0.0) / R.z);
    vec3 s0 = screenOf(start3);
    vec3 s1 = screenOf(start3 + R * reach);
    vec3 d = s1 - s0;
    if (d.z <= 1e-7 || reach <= 0.0) {
        frag = vec4(0.0);     // the ray comes towards the camera or lies in the plane of the screen
        return;
    }

    // Through the pyramid: into the cell the ray starts in, then across the cells it is clear of, and down
    // a level where it passes behind a cell's nearest surface.
    int top = int(history.z);
    vec2 direction = vec2(d.x >= 0.0 ? 1.0 : -1.0, d.y >= 0.0 ? 1.0 : -1.0);
    int level = min(2, top);
    vec3 ray = toCellBoundary(s0, d, floor(s0.xy * cellCount(level)), cellCount(level), direction);
    int iterations = int(min(history.y, float(MAX_ITERATIONS)));
    bool found = false;
    for (int i = 0; i < MAX_ITERATIONS; ++i) {
        if (i >= iterations || level < 0) break;
        if (any(lessThan(ray.xy, vec2(0.0))) || any(greaterThanEqual(ray.xy, vec2(1.0))) || ray.z >= 1.0) break;
        if (dot(ray - s1, d) > 0.0) break;
        vec2 cells = cellCount(level);
        vec2 oldCell = floor(ray.xy * cells);
        float nearest = nearestAt(ivec2(oldCell), level);
        vec3 next = ray;
        if (nearest > ray.z) next = ray + d * ((nearest - ray.z) / d.z);
        vec2 newCell = floor(next.xy * cells);
        if (oldCell != newCell) {
            next = toCellBoundary(ray, d, oldCell, cells, direction);
            level = min(top, level + 2);
        }
        ray = next;
        level -= 1;
    }
    found = level < 0 && all(greaterThanEqual(ray.xy, vec2(0.0))) && all(lessThan(ray.xy, vec2(1.0)));
    if (!found) {
        frag = vec4(0.0);
        return;
    }

    // A hit behind a surface by more than its thickness is the ray passing under it.
    ivec2 hitPixel = ivec2(ray.xy * vec2(textureSize(sceneDepth, 0)));
    float surfaceDepth = texelFetch(sceneDepth, hitPixel, 0).r;
    if (eyeDepth(min(ray.z, 0.999999)) - eyeDepth(surfaceDepth) > params.y) {
        frag = vec4(0.0);
        return;
    }

    // The colour the hit had a frame ago.
    vec3 hitEye = viewPositionAt(ray.xy, surfaceDepth);
    vec4 before = eyeToPrevious * vec4(hitEye, 1.0);
    vec2 previousUv = before.xy / before.w * 0.5 + 0.5;
    if (before.w <= 0.0 || any(lessThan(previousUv, vec2(0.0))) || any(greaterThan(previousUv, vec2(1.0)))) {
        frag = vec4(0.0);
        return;
    }
    // What was at that place a frame ago must be the surface the hit is on, or the hit is something that has
    // since moved or been uncovered.
    float depthThen = textureLod(previousDepth, previousUv, 0.0).r;
    float depthNow = before.z / before.w * 0.5 + 0.5;
    if (depthThen < 1.0 && abs(eyeDepth(min(depthNow, 0.999999)) - eyeDepth(depthThen)) > params.y) {
        frag = vec4(0.0);
        return;
    }
    vec3 radiance = finiteColour(texture(previousColour, previousUv).rgb);
    // Bright samples are clamped so a firefly does not compound through the frame to frame loop.
    float luminance = dot(radiance, vec3(0.2126, 0.7152, 0.0722));
    radiance *= min(1.0, 32.0 / max(luminance, 1e-4));
    vec2 edge = min(ray.xy, 1.0 - ray.xy);
    float coverage = smoothstep(0.0, 0.08, min(edge.x, edge.y));
    frag = vec4(radiance * coverage, coverage);
}
