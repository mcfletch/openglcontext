#version 330 core

// The temporal resolve: this frame's jittered scene blended into the history of the frames before
// it (passes/taapass.py). Colours are blended compressed by their luminance, so a single very bright
// sample does not outweigh the frames before it, and the history is held in linear HDR.

in vec2 uv;
out vec4 frag;

layout(std140) uniform TaaBlock {
    mat4 reproject;   // the unjittered current NDC to the previous frame's NDC, for this camera
    vec4 jitter;      // xy: this frame's jitter in NDC; z: 1 where the history is usable; w: this frame's weight
    vec4 texel;       // xy: one output texel in texture coordinates; zw: one scene texel
    vec4 clip;        // x: half-width of the colour box in standard deviations; y: 1 / (2 sigma^2) of the
                      // gather's kernel, in scene pixels; w: 1 where the G-buffer's motion is read
};

uniform sampler2D scene;        // the frame as drawn, at the scene's size
uniform sampler2D sceneDepth;   // its depth, at the same size
uniform sampler2D history;      // the resolve before this one, at the window's size
uniform sampler2D gMotion;      // the G-buffer's motion and surface class, at the scene's size
uniform sampler2D gSurface;

#include "_screen_constants_inc.glsl"

vec3 compress(vec3 c) {
    return c / (1.0 + dot(c, vec3(0.25, 0.5, 0.25)));
}

// A colour that is not finite (a glint from a surface lit far past the range of a half float) is black: a NaN
// or an infinity in the scene would enter the history and the filters that read it, and stay there.
vec3 finiteColour(vec3 c) {
    return mix(clamp(c, 0.0, FINITE_LIMIT), vec3(0.0), bvec3(ivec3(isnan(c)) | ivec3(isinf(c))));
}

vec4 historySample(vec2 at) {
    vec4 stored = texture(history, at);
    return vec4(finiteColour(stored.rgb), isnan(stored.a) || isinf(stored.a) ? 0.0 : stored.a);
}

// The scene pixel `pixel`, compressed.
vec3 sceneCompressed(ivec2 pixel) {
    return compress(finiteColour(texelFetch(scene, pixel, 0).rgb));
}

// This frame's jitter, in scene pixels.
vec2 jitterPixels() {
    return jitter.xy * 0.5 / texel.zw;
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
// one the texture unit offers. The alpha is the weight the colour has accumulated (see main).
vec4 historyAt(vec2 uvp) {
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
    vec4 sum = historySample(vec2(t12.x, t0.y)) * a
             + historySample(vec2(t0.x, t12.y)) * b
             + historySample(t12) * c
             + historySample(vec2(t3.x, t12.y)) * d
             + historySample(vec2(t12.x, t3.y)) * e;
    return max(sum / (a + b + c + d + e), 0.0);
}

// The scene's samples around an output pixel, weighted by their distance from it: the weighted mean of
// their compressed colours, with `total` left as the sum of the weights. A sample's centre is where the
// jittered projection put it, so its distance from the output pixel is measured from there. The four by
// four samples nearest are visited, which reach two scene pixels. The mean is taken with weights
// relative to the nearest sample, so that a pixel with no sample close to it still gets the colour of
// the nearest rather than a quotient of two numbers too small to hold.
vec3 gather(ivec2 base, vec2 at, ivec2 last, out float total) {
    vec3 colours[16];
    float distances[16];
    float nearestDistance = 1e9;
    for (int y = 0; y < 4; ++y) {
        for (int x = 0; x < 4; ++x) {
            ivec2 pixel = base + ivec2(x - 1, y - 1);
            vec2 d = vec2(pixel) + 0.5 - jitterPixels() - at;
            colours[y * 4 + x] = sceneCompressed(clamp(pixel, ivec2(0), last));
            distances[y * 4 + x] = dot(d, d);
            nearestDistance = min(nearestDistance, distances[y * 4 + x]);
        }
    }
    vec3 sum = vec3(0.0);
    float relative = 0.0;
    total = 0.0;
    for (int i = 0; i < 16; ++i) {
        sum += colours[i] * exp(-(distances[i] - nearestDistance) * clip.y);
        relative += exp(-(distances[i] - nearestDistance) * clip.y);
        total += exp(-distances[i] * clip.y);
    }
    return sum / relative;
}

void main() {
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    ivec2 last = textureSize(scene, 0) - 1;
    vec2 uvOut = (vec2(pixel) + 0.5) * texel.xy;
    // The output pixel's centre in scene pixels, and the scene pixel that holds it.
    vec2 at = uvOut * vec2(textureSize(scene, 0));
    ivec2 centre = clamp(ivec2(floor(at)), ivec2(0), last);

    float weights = 1.0;
    bool upscaling = texel.z != texel.x || texel.w != texel.y;
    vec3 now = toYCoCg(upscaling ? gather(ivec2(floor(at + jitterPixels())), at, last, weights)
                                 : sceneCompressed(centre));
    if (jitter.z < 0.5) {
        frag = vec4(expand(fromYCoCg(now)), upscaling ? min(weights, clip.z) : 1.0);
        return;
    }

    // The colour box of the 3 x 3 neighbourhood, and the nearest depth in it: at an edge the nearer
    // surface is the one that moved.
    vec3 m1 = vec3(0.0);
    vec3 m2 = vec3(0.0);
    float nearest = 2.0;
    ivec2 nearestPixel = centre;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            ivec2 pixelAt = clamp(centre + ivec2(x, y), ivec2(0), last);
            vec3 c = toYCoCg(sceneCompressed(pixelAt));
            m1 += c;
            m2 += c * c;
            float z = texelFetch(sceneDepth, pixelAt, 0).r;
            if (z < nearest) {
                nearest = z;
                nearestPixel = pixelAt;
            }
        }
    }
    m1 /= 9.0;
    vec3 sigma = sqrt(max(m2 / 9.0 - m1 * m1, 0.0));

    // How far the nearest surface of the neighbourhood moved between the two frames, measured from where
    // its sample was without this frame's jitter. The pixel's history is found that far from the pixel.
    vec2 ndc = (vec2(nearestPixel) + 0.5) * texel.zw * 2.0 - 1.0 - jitter.xy;
    vec4 before = reproject * vec4(ndc, nearest * 2.0 - 1.0, 1.0);
    vec2 moved = before.xy / before.w - ndc;
    // A surface the lit pass drew carries its own motion, the camera's and its own together; the rest is
    // moved by the camera alone.
    if (clip.w > 0.5 && texelFetch(gSurface, nearestPixel, 0).b > 0.002) {
        moved = -texelFetch(gMotion, nearestPixel, 0).rg;
        before.w = 1.0;
    }
    vec2 uvPrevious = uvOut + moved * 0.5;
    if (before.w <= 0.0 || any(lessThan(uvPrevious, vec2(0.0))) || any(greaterThan(uvPrevious, vec2(1.0)))) {
        frag = vec4(expand(fromYCoCg(now)), upscaling ? min(weights, clip.z) : 1.0);
        return;
    }

    // The history clipped along the line to the box's centre where it leaves the box.
    vec4 stored = historyAt(uvPrevious);
    vec3 h = toYCoCg(compress(stored.rgb));
    vec3 extent = max(sigma * clip.x, vec3(1e-4));
    vec3 offset = h - m1;
    vec3 scaled = abs(offset) / extent;
    float outside = max(scaled.x, max(scaled.y, scaled.z));
    float trust = 1.0;
    if (outside > 1.0) {
        h = m1 + offset / outside;
        trust = 1.0 / outside;
    }
    if (!upscaling) {
        frag = vec4(expand(fromYCoCg(mix(h, now, jitter.w))), 1.0);
        return;
    }

    // Upscaling: the history's alpha is the weight its colour has accumulated, up to the cap in clip.z,
    // and this frame's samples add the weight their kernel gave them. A pixel whose samples were all far
    // from it this frame takes little from them, so the colour is the kernel's weighted mean over the
    // frames and not that of whichever sample happened to be nearest each time.
    float kept = min(stored.a, clip.z) * trust;
    vec3 blended = mix(h, now, weights / (kept + weights + 1e-6));
    frag = vec4(expand(fromYCoCg(blended)), kept + weights);
}
