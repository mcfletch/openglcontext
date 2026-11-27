// The temporal resolve of taa_resolve.frag in WGSL: this frame's jittered scene blended into the history of
// the frames before it (passes/webgputemporal.py). Colours are blended compressed by their luminance, so a single
// very bright sample does not outweigh the frames before it, and the history is held in linear HDR.
//
// Texel rows run from the top and normalised device coordinates from the bottom, so every conversion between
// the two flips y. The history is moved by the camera, and where the motion pass drew a surface (webgpumotion.py) by that surface's own motion.

struct Taa {
    // the unjittered current NDC to the previous frame's NDC, for this camera (the WGSL transpose of the row-vector matrix)
    reproject: mat4x4<f32>,
    // xy: this frame's jitter in NDC; z: 1 where the history is usable; w: this frame's weight
    jitter: vec4<f32>,
    // xy: one output texel in texture coordinates; zw: one scene texel
    texel: vec4<f32>,
    // x: half-width of the colour box in standard deviations; y: 1 / (2 sigma^2) of the gather's kernel, in scene
    // pixels; z: the cap on the weight a history accumulates; w: 1 where the motion texture is read
    clip: vec4<f32>,
}

@group(0) @binding(0) var<uniform> taa: Taa;
@group(1) @binding(0) var scene: texture_2d<f32>;
@group(1) @binding(1) var scene_depth: texture_depth_2d;
@group(1) @binding(2) var history: texture_2d<f32>;
@group(1) @binding(3) var history_sampler: sampler;
// The motion pass's texture: the shift of a surface's pixel in NDC since the frame before, with 1 in alpha where a draw wrote it.
@group(1) @binding(4) var motion: texture_2d<f32>;

struct Screen {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
}

@vertex
fn resolve_vertex(@builtin(vertex_index) index: u32) -> Screen {
    var out: Screen;
    let p = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    out.uv = vec2<f32>(p.x, 1.0 - p.y);
    out.clip = vec4<f32>(p * 2.0 - 1.0, 0.0, 1.0);
    return out;
}

// This frame's jitter, in scene pixels counted down from the top.
fn jitter_pixels() -> vec2<f32> {
    return vec2<f32>(taa.jitter.x, -taa.jitter.y) * 0.5 / taa.texel.zw;
}

fn luminance_weights() -> vec3<f32> {
    return vec3<f32>(0.25, 0.5, 0.25);
}

fn compress(c: vec3<f32>) -> vec3<f32> {
    return c / (1.0 + dot(c, luminance_weights()));
}

fn expand(c: vec3<f32>) -> vec3<f32> {
    return c / max(1.0 - dot(c, luminance_weights()), 1e-4);
}

fn to_ycocg(c: vec3<f32>) -> vec3<f32> {
    return vec3<f32>(dot(c, vec3<f32>(0.25, 0.5, 0.25)), dot(c, vec3<f32>(0.5, 0.0, -0.5)), dot(c, vec3<f32>(-0.25, 0.5, -0.25)));
}

fn from_ycocg(c: vec3<f32>) -> vec3<f32> {
    return vec3<f32>(c.x + c.y - c.z, c.x + c.z, c.x - c.y - c.z);
}

fn scene_colour(pixel: vec2<i32>, last: vec2<i32>) -> vec3<f32> {
    return textureLoad(scene, clamp(pixel, vec2<i32>(0), last), 0).rgb;
}

// The history at uvp by a Catmull-Rom filter in five taps, which blurs less each frame than the bilinear one the
// texture unit offers. The alpha is the weight the colour has accumulated.
fn history_at(uvp: vec2<f32>) -> vec4<f32> {
    let size = 1.0 / taa.texel.xy;
    let position = uvp * size;
    let centre = floor(position - 0.5) + 0.5;
    let f = position - centre;
    let w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    let w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    let w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    let w3 = f * f * (-0.5 + 0.5 * f);
    let w12 = w1 + w2;
    let t12 = (centre + w2 / w12) / size;
    let t0 = (centre - 1.0) / size;
    let t3 = (centre + 2.0) / size;
    let a = w12.x * w0.y;
    let b = w0.x * w12.y;
    let c = w12.x * w12.y;
    let d = w3.x * w12.y;
    let e = w12.x * w3.y;
    let sum = textureSampleLevel(history, history_sampler, vec2<f32>(t12.x, t0.y), 0.0) * a
            + textureSampleLevel(history, history_sampler, vec2<f32>(t0.x, t12.y), 0.0) * b
            + textureSampleLevel(history, history_sampler, t12, 0.0) * c
            + textureSampleLevel(history, history_sampler, vec2<f32>(t3.x, t12.y), 0.0) * d
            + textureSampleLevel(history, history_sampler, vec2<f32>(t12.x, t3.y), 0.0) * e;
    return max(sum / (a + b + c + d + e), vec4<f32>(0.0));
}

struct Gathered {
    colour: vec3<f32>,
    total: f32,
}

// The scene's samples around an output pixel, weighted by their distance from it: the weighted mean of their
// compressed colours, with `total` the sum of the weights. A sample's centre is where the jittered projection put
// it, so its distance from the output pixel is measured from there. The four by four samples nearest are visited,
// which reach two scene pixels. The mean is taken with weights relative to the nearest sample, so that a pixel with
// no sample close to it still gets the colour of the nearest rather than a quotient of two numbers too small to hold.
fn gather(base: vec2<i32>, at: vec2<f32>, last: vec2<i32>) -> Gathered {
    var colours: array<vec3<f32>, 16>;
    var distances: array<f32, 16>;
    var nearest_distance = 1e9;
    let shift = jitter_pixels();
    for (var y = 0; y < 4; y = y + 1) {
        for (var x = 0; x < 4; x = x + 1) {
            let pixel = base + vec2<i32>(x - 1, y - 1);
            let d = vec2<f32>(pixel) + 0.5 - shift - at;
            colours[y * 4 + x] = compress(scene_colour(pixel, last));
            distances[y * 4 + x] = dot(d, d);
            nearest_distance = min(nearest_distance, distances[y * 4 + x]);
        }
    }
    var sum = vec3<f32>(0.0);
    var relative = 0.0;
    var total = 0.0;
    for (var i = 0; i < 16; i = i + 1) {
        let w = exp(-(distances[i] - nearest_distance) * taa.clip.y);
        sum = sum + colours[i] * w;
        relative = relative + w;
        total = total + exp(-distances[i] * taa.clip.y);
    }
    return Gathered(sum / relative, total);
}

@fragment
fn resolve_fragment(input: Screen) -> @location(0) vec4<f32> {
    let pixel = vec2<i32>(floor(input.clip.xy));
    let scene_size = vec2<i32>(textureDimensions(scene, 0));
    let last = scene_size - 1;
    let uv_out = (vec2<f32>(pixel) + 0.5) * taa.texel.xy;
    // The output pixel's centre in scene pixels, and the scene pixel that holds it.
    let at = uv_out * vec2<f32>(scene_size);
    let centre = clamp(vec2<i32>(floor(at)), vec2<i32>(0), last);

    var weights = 1.0;
    let upscaling = taa.texel.z != taa.texel.x || taa.texel.w != taa.texel.y;
    var current: vec3<f32>;
    if (upscaling) {
        let gathered = gather(vec2<i32>(floor(at + jitter_pixels())), at, last);
        current = to_ycocg(gathered.colour);
        weights = gathered.total;
    } else {
        current = to_ycocg(compress(scene_colour(centre, last)));
    }
    var fresh_alpha = 1.0;
    if (upscaling) { fresh_alpha = min(weights, taa.clip.z); }
    if (taa.jitter.z < 0.5) {
        return vec4<f32>(expand(from_ycocg(current)), fresh_alpha);
    }

    // The colour box of the 3 x 3 neighbourhood, and the nearest depth in it: at an edge the nearer surface is the
    // one that moved.
    var m1 = vec3<f32>(0.0);
    var m2 = vec3<f32>(0.0);
    var nearest = 2.0;
    var nearest_pixel = centre;
    for (var y = -1; y <= 1; y = y + 1) {
        for (var x = -1; x <= 1; x = x + 1) {
            let pixel_at = clamp(centre + vec2<i32>(x, y), vec2<i32>(0), last);
            let c = to_ycocg(compress(textureLoad(scene, pixel_at, 0).rgb));
            m1 = m1 + c;
            m2 = m2 + c * c;
            let z = textureLoad(scene_depth, pixel_at, 0);
            if (z < nearest) {
                nearest = z;
                nearest_pixel = pixel_at;
            }
        }
    }
    m1 = m1 / 9.0;
    let sigma = sqrt(max(m2 / 9.0 - m1 * m1, vec3<f32>(0.0)));

    // How far the nearest surface of the neighbourhood moved between the two frames, measured from where its sample
    // was without this frame's jitter. The pixel's history is found that far from the pixel.
    let p = (vec2<f32>(nearest_pixel) + 0.5) * taa.texel.zw;
    let ndc = vec2<f32>(p.x * 2.0 - 1.0, 1.0 - p.y * 2.0) - taa.jitter.xy;
    let before = taa.reproject * vec4<f32>(ndc, nearest * 2.0 - 1.0, 1.0);
    var moved = before.xy / before.w - ndc;
    var before_w = before.w;
    // A surface the motion pass drew carries its own motion, the camera's and its own together.
    if (taa.clip.w > 0.5) {
        let own = textureLoad(motion, nearest_pixel, 0);
        if (own.a > 0.5) {
            moved = -own.xy;
            before_w = 1.0;
        }
    }
    let uv_previous = uv_out + vec2<f32>(moved.x, -moved.y) * 0.5;
    if (before_w <= 0.0 || any(uv_previous < vec2<f32>(0.0)) || any(uv_previous > vec2<f32>(1.0))) {
        return vec4<f32>(expand(from_ycocg(current)), fresh_alpha);
    }

    // The history clipped along the line to the box's centre where it leaves the box.
    let stored = history_at(uv_previous);
    var h = to_ycocg(compress(stored.rgb));
    let extent = max(sigma * taa.clip.x, vec3<f32>(1e-4));
    let offset = h - m1;
    let scaled = abs(offset) / extent;
    let outside = max(scaled.x, max(scaled.y, scaled.z));
    var trust = 1.0;
    if (outside > 1.0) {
        h = m1 + offset / outside;
        trust = 1.0 / outside;
    }
    if (!upscaling) {
        return vec4<f32>(expand(from_ycocg(mix(h, current, taa.jitter.w))), 1.0);
    }

    // Upscaling: the history's alpha is the weight its colour has accumulated, up to the cap in clip.z, and this
    // frame's samples add the weight their kernel gave them. A pixel whose samples were all far from it this frame
    // takes little from them, so the colour is the kernel's weighted mean over the frames and not that of whichever
    // sample happened to be nearest each time.
    let kept = min(stored.a, taa.clip.z) * trust;
    let blended = mix(h, current, weights / (kept + weights + 1e-6));
    return vec4<f32>(expand(from_ycocg(blended)), kept + weights);
}
