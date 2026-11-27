#version 330 core

// The temporal resolve: this frame's jittered scene blended into the history of the frames before
// it (passes/taapass.py). Colours are blended compressed by their luminance, so a single very bright
// sample does not outweigh the frames before it, and the history is held in linear HDR.

in vec2 uv;
out vec4 frag;

layout(std140) uniform TaaBlock {
    mat4 reproject;   // the unjittered current NDC to the previous frame's NDC, for this camera
    vec4 jitter;      // xy: this frame's jitter in NDC; z: 1 where the history is usable; w: this frame's weight
    vec4 texel;       // xy: one texel in texture coordinates
    vec4 clip;        // x: half-width of the colour box in standard deviations, y: 1 where the G-buffer's motion is read
};

uniform sampler2D scene;
uniform sampler2D sceneDepth;
uniform sampler2D history;
uniform sampler2D gMotion;
uniform sampler2D gSurface;

vec3 compress(vec3 c) {
    return c / (1.0 + dot(c, vec3(0.25, 0.5, 0.25)));
}

vec3 expand(vec3 c) {
    return c / max(1.0 - dot(c, vec3(0.25, 0.5, 0.25)), 1e-4);
}

vec3 toYCoCg(vec3 c) {
    return vec3(dot(c, vec3(0.25, 0.5, 0.25)), dot(c, vec3(0.5, 0.0, -0.5)), dot(c, vec3(-0.25, 0.5, -0.25)));
}

vec3 fromYCoCg(vec3 c) {
    return vec3(c.x + c.y - c.z, c.x + c.z, c.x - c.y - c.z);
}

// The history at uvp by a Catmull-Rom filter in five taps, which blurs less each frame than the bilinear
// one the texture unit offers.
vec3 historyAt(vec2 uvp) {
    vec2 size = 1.0 / texel.xy;
    vec2 position = uvp * size;
    vec2 centre = floor(position - 0.5) + 0.5;
    vec2 f = position - centre;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 w12 = w1 + w2;
    vec2 t12 = (centre + w2 / w12) / size;
    vec2 t0 = (centre - 1.0) / size;
    vec2 t3 = (centre + 2.0) / size;
    float a = w12.x * w0.y;
    float b = w0.x * w12.y;
    float c = w12.x * w12.y;
    float d = w3.x * w12.y;
    float e = w12.x * w3.y;
    vec3 sum = texture(history, vec2(t12.x, t0.y)).rgb * a
             + texture(history, vec2(t0.x, t12.y)).rgb * b
             + texture(history, t12).rgb * c
             + texture(history, vec2(t3.x, t12.y)).rgb * d
             + texture(history, vec2(t12.x, t3.y)).rgb * e;
    return max(sum / (a + b + c + d + e), 0.0);
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    ivec2 last = textureSize(scene, 0) - 1;
    vec3 current = texelFetch(scene, pixel, 0).rgb;
    if (jitter.z < 0.5) {
        frag = vec4(current, 1.0);
        return;
    }

    // The colour box of the 3 x 3 neighbourhood, and the nearest depth in it: at an edge the nearer
    // surface is the one that moved.
    vec3 m1 = vec3(0.0);
    vec3 m2 = vec3(0.0);
    float nearest = 2.0;
    ivec2 nearestPixel = pixel;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            ivec2 at = clamp(pixel + ivec2(x, y), ivec2(0), last);
            vec3 c = toYCoCg(compress(texelFetch(scene, at, 0).rgb));
            m1 += c;
            m2 += c * c;
            float z = texelFetch(sceneDepth, at, 0).r;
            if (z < nearest) {
                nearest = z;
                nearestPixel = at;
            }
        }
    }
    m1 /= 9.0;
    vec3 sigma = sqrt(max(m2 / 9.0 - m1 * m1, 0.0));

    // How far the nearest surface of the neighbourhood moved between the two frames, measured from where
    // its sample was without this frame's jitter. The pixel's history is found that far from the pixel.
    vec2 ndc = (vec2(nearestPixel) + 0.5) * texel.xy * 2.0 - 1.0 - jitter.xy;
    vec4 before = reproject * vec4(ndc, nearest * 2.0 - 1.0, 1.0);
    vec2 moved = before.xy / before.w - ndc;
    // A surface the lit pass drew carries its own motion, the camera's and its own together; the rest is
    // moved by the camera alone.
    if (clip.y > 0.5 && texelFetch(gSurface, nearestPixel, 0).b > 0.002) {
        moved = -texelFetch(gMotion, nearestPixel, 0).rg;
        before.w = 1.0;
    }
    vec2 uvPrevious = (vec2(pixel) + 0.5) * texel.xy + moved * 0.5;
    if (before.w <= 0.0 || any(lessThan(uvPrevious, vec2(0.0))) || any(greaterThan(uvPrevious, vec2(1.0)))) {
        frag = vec4(current, 1.0);
        return;
    }

    // The history clipped along the line to the box's centre where it leaves the box.
    vec3 h = toYCoCg(compress(historyAt(uvPrevious)));
    vec3 extent = max(sigma * clip.x, vec3(1e-4));
    vec3 offset = h - m1;
    vec3 scaled = abs(offset) / extent;
    float outside = max(scaled.x, max(scaled.y, scaled.z));
    if (outside > 1.0) {
        h = m1 + offset / outside;
    }
    vec3 now = toYCoCg(compress(current));
    vec3 blended = mix(h, now, jitter.w);
    frag = vec4(expand(fromYCoCg(blended)), 1.0);
}
