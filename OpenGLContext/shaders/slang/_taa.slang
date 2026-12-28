// The temporal resolve of taa_resolve.frag in Slang: this frame's jittered scene blended into the history of
// the frames before it (passes/device/temporalresolve.py). Colours are blended compressed by their luminance, so a single
// very bright sample does not outweigh the frames before it, and the history is held in linear HDR.
//
// Texel rows run from the top and normalised device coordinates from the bottom, so every conversion between
// the two flips y. The history is moved by the camera, and where the motion pass drew a surface (motionbuffers.py) by that surface's own motion.
//
// The module that includes this says how the scene is read, since a fragment shader reads its texels from the textures and
// a compute shader from what its group holds of them (taa_resolve.slang, taa_compute.slang):
//
//     float3 scene_compressed(int2 pixel, int2 last)    compress() of the finite colour of the scene pixel nearest `pixel`
//     float scene_depth_at(int2 pixel)                  the depth of the scene pixel `pixel`, which is in the scene
#ifndef OGLC_TAA
#define OGLC_TAA

#include "_screen_constants.slang"

struct Taa {
    // the unjittered current NDC to the previous frame's NDC, for this camera
    float4x4 reproject;
    // xy: this frame's jitter in NDC; z: 1 where the history is usable; w: this frame's weight
    float4 jitter;
    // xy: one output texel in texture coordinates; zw: one scene texel
    float4 texel;
    // x: half-width of the colour box in standard deviations; y: 1 / (2 sigma^2) of the gather's kernel, in scene
    // pixels; z: the cap on the weight a history accumulates; w: 1 where the motion texture is read
    float4 clip;
    // x: the bloom's bright-pass threshold; y: 1 where the compute shader writes the bright pass as well (taa_compute.slang)
    float4 glow;
};

[[vk::binding(0, 0)]] ConstantBuffer<Taa> taa;
[[vk::binding(0, 1)]] Texture2D<float4> scene;
[[vk::binding(1, 1)]] DepthTexture2D scene_depth;
[[vk::binding(2, 1)]] Texture2D<float4> history;
[[vk::binding(3, 1)]] SamplerState history_sampler;
// The motion pass's texture: the shift of a surface's pixel in NDC since the frame before, with 1 in alpha where a draw wrote it.
[[vk::binding(4, 1)]] Texture2D<float4> motion;

// This frame's jitter, in scene pixels counted down from the top.
float2 jitter_pixels() {
    return float2(taa.jitter.x, -taa.jitter.y) * 0.5 / taa.texel.zw;
}

static const float3 LUMINANCE_WEIGHTS = float3(0.25, 0.5, 0.25);

float3 compress(float3 c) {
    return c / (1.0 + dot(c, LUMINANCE_WEIGHTS));
}

float3 expand(float3 c) {
    return c / max(1.0 - dot(c, LUMINANCE_WEIGHTS), 1e-4);
}

float3 to_ycocg(float3 c) {
    return float3(dot(c, float3(0.25, 0.5, 0.25)), dot(c, float3(0.5, 0.0, -0.5)), dot(c, float3(-0.25, 0.5, -0.25)));
}

float3 from_ycocg(float3 c) {
    return float3(c.x + c.y - c.z, c.x + c.z, c.x - c.y - c.z);
}

// A colour that is not finite (a glint from a surface lit far past the range of a half float) is black: a NaN or an infinity
// in the scene would enter the history and the filters that read it, and stay there.
float3 finite_colour(float3 c) {
    return select(isfinite(c), clamp(c, 0.0, FINITE_LIMIT), float3(0.0));
}

float4 finite_colour(float4 c) {
    return float4(finite_colour(c.rgb), isfinite(c.a) ? c.a : 0.0);
}

float4 history_sample(float u, float v) {
    return finite_colour(history.SampleLevel(history_sampler, float2(u, v), 0.0));
}

// The history at uvp by a Catmull-Rom filter in five taps, which blurs less each frame than the bilinear one the
// texture unit offers. The alpha is the weight the colour has accumulated.
float4 history_at(float2 uvp) {
    float2 size = 1.0 / taa.texel.xy;
    float2 position = uvp * size;
    float2 centre = floor(position - 0.5) + 0.5;
    float2 f = position - centre;
    float2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    float2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    float2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    float2 w3 = f * f * (-0.5 + 0.5 * f);
    float2 w12 = w1 + w2;
    float2 t12 = (centre + w2 / w12) / size;
    float2 t0 = (centre - 1.0) / size;
    float2 t3 = (centre + 2.0) / size;
    float a = w12.x * w0.y;
    float b = w0.x * w12.y;
    float c = w12.x * w12.y;
    float d = w3.x * w12.y;
    float e = w12.x * w3.y;
    float4 sum = history_sample(t12.x, t0.y) * a
               + history_sample(t0.x, t12.y) * b
               + history_sample(t12.x, t12.y) * c
               + history_sample(t3.x, t12.y) * d
               + history_sample(t12.x, t3.y) * e;
    return max(sum / (a + b + c + d + e), float4(0.0));
}

struct Gathered {
    float3 colour;
    float total;
};

// The scene's samples around an output pixel, weighted by their distance from it: the weighted mean of their
// compressed colours, with `total` the sum of the weights. A sample's centre is where the jittered projection put
// it, so its distance from the output pixel is measured from there. The four by four samples nearest are visited,
// which reach two scene pixels. The mean is taken with weights relative to the nearest sample, so that a pixel with
// no sample close to it still gets the colour of the nearest rather than a quotient of two numbers too small to hold.
// The kernel is a Gaussian of the distance, which is the product of one along each axis: a weight is that of its
// column times that of its row.
Gathered gather(int2 base, float2 at, int2 last) {
    float2 first = float2(base - 1) + 0.5 - jitter_pixels() - at;
    float4 across = first.x + float4(0.0, 1.0, 2.0, 3.0);
    float4 down = first.y + float4(0.0, 1.0, 2.0, 3.0);
    across *= across;
    down *= down;
    float2 nearest = float2(min(min(across.x, across.y), min(across.z, across.w)), min(min(down.x, down.y), min(down.z, down.w)));
    float4 column = exp(-(across - nearest.x) * taa.clip.y);
    float4 row = exp(-(down - nearest.y) * taa.clip.y);
    float3 sum = float3(0.0);
    for (int y = 0; y < 4; y++) {
        for (int x = 0; x < 4; x++) {
            sum = sum + scene_compressed(base + int2(x - 1, y - 1), last) * (column[x] * row[y]);
        }
    }
    float relative = dot(column, float4(1.0)) * dot(row, float4(1.0));
    Gathered gathered;
    gathered.colour = sum / relative;
    gathered.total = relative * exp(-(nearest.x + nearest.y) * taa.clip.y);
    return gathered;
}

// The history's value at the output pixel `pixel`: the colour, and in alpha the weight it has accumulated.
float4 resolve_at(int2 pixel, int2 scene_size) {
    int2 last = scene_size - 1;
    float2 uv_out = (float2(pixel) + 0.5) * taa.texel.xy;
    // The output pixel's centre in scene pixels, and the scene pixel that holds it.
    float2 at = uv_out * float2(scene_size);
    int2 centre = clamp(int2(floor(at)), int2(0), last);

    float weights = 1.0;
    bool upscaling = taa.texel.z != taa.texel.x || taa.texel.w != taa.texel.y;
    float3 current;
    if (upscaling) {
        Gathered gathered = gather(int2(floor(at + jitter_pixels())), at, last);
        current = to_ycocg(gathered.colour);
        weights = gathered.total;
    } else {
        current = to_ycocg(scene_compressed(centre, last));
    }
    float fresh_alpha = 1.0;
    if (upscaling) fresh_alpha = min(weights, taa.clip.z);
    if (taa.jitter.z < 0.5) {
        return float4(expand(from_ycocg(current)), fresh_alpha);
    }

    // The colour box of the 3 x 3 neighbourhood, and the nearest depth in it: at an edge the nearer surface is the
    // one that moved.
    float3 m1 = float3(0.0);
    float3 m2 = float3(0.0);
    float nearest = 2.0;
    int2 nearest_pixel = centre;
    for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
            int2 pixel_at = clamp(centre + int2(x, y), int2(0), last);
            float3 c = to_ycocg(scene_compressed(pixel_at, last));
            m1 = m1 + c;
            m2 = m2 + c * c;
            float z = scene_depth_at(pixel_at);
            if (z < nearest) {
                nearest = z;
                nearest_pixel = pixel_at;
            }
        }
    }
    m1 = m1 / 9.0;
    float3 sigma = sqrt(max(m2 / 9.0 - m1 * m1, float3(0.0)));

    // How far the nearest surface of the neighbourhood moved between the two frames, measured from where its sample
    // was without this frame's jitter. The pixel's history is found that far from the pixel.
    float2 p = (float2(nearest_pixel) + 0.5) * taa.texel.zw;
    float2 ndc = float2(p.x * 2.0 - 1.0, 1.0 - p.y * 2.0) - taa.jitter.xy;
    float4 before = mul(taa.reproject, float4(ndc, nearest * 2.0 - 1.0, 1.0));
    float2 moved = before.xy / before.w - ndc;
    float before_w = before.w;
    // A surface the motion pass drew carries its own motion, the camera's and its own together.
    if (taa.clip.w > 0.5) {
        float4 own = motion.Load(int3(nearest_pixel, 0));
        if (own.a > 0.5) {
            moved = -own.xy;
            before_w = 1.0;
        }
    }
    float2 uv_previous = uv_out + float2(moved.x, -moved.y) * 0.5;
    if (before_w <= 0.0 || any(uv_previous < float2(0.0)) || any(uv_previous > float2(1.0))) {
        return float4(expand(from_ycocg(current)), fresh_alpha);
    }

    // The history clipped along the line to the box's centre where it leaves the box.
    float4 stored = history_at(uv_previous);
    float3 h = to_ycocg(compress(stored.rgb));
    float3 extent = max(sigma * taa.clip.x, float3(1e-4));
    float3 offset = h - m1;
    float3 scaled = abs(offset) / extent;
    float outside = max(scaled.x, max(scaled.y, scaled.z));
    float trust = 1.0;
    if (outside > 1.0) {
        h = m1 + offset / outside;
        trust = 1.0 / outside;
    }
    if (!upscaling) {
        return float4(expand(from_ycocg(lerp(h, current, taa.jitter.w))), 1.0);
    }

    // Upscaling: the history's alpha is the weight its colour has accumulated, up to the cap in clip.z, and this
    // frame's samples add the weight their kernel gave them. A pixel whose samples were all far from it this frame
    // takes little from them, so the colour is the kernel's weighted mean over the frames and not that of whichever
    // sample happened to be nearest each time.
    float kept = min(stored.a, taa.clip.z) * trust;
    float3 blended = lerp(h, current, weights / (kept + weights + 1e-6));
    return float4(expand(from_ycocg(blended)), kept + weights);
}

#endif
