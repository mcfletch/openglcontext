// One thread per joint of every figure: sample whatever clips that figure is playing, blend them layer by
// layer, and write the joint's translation, rotation and scale into the pose skeleton_world.wgsl reads.
// pose_blend.comp is the GL shader this follows; the file after _skeleton_inc.wgsl in the module.
//
// Layers, in order, each masked to the joints it may move.  A figure runs on its base layer and fires on
// an upper one masked to its arms.  Each layer is a weighted mean of its own tracks (two clips at full
// weight give the midpoint between them), blended over the pose built so far, and where a layer's weights
// do not reach one the shortfall is taken from underneath it.  That is the arithmetic of the processor-side
// blend.  Additive layers and morph weights are not here: a figure using either is blended on the processor.

// Three vec4 per joint: translation, rotation, scale.
@group(0) @binding(1) var<storage, read_write> pose: array<vec4<f32>>;
// The same three, where the model rests.
@group(0) @binding(2) var<storage, read> rest: array<vec4<f32>>;
// (clip * joints + slot) * 3 + path names a channel, or -1 for a joint this clip does not move.
@group(0) @binding(3) var<storage, read> channel_of: array<i32>;
// The key count of a channel, where its key times start, where its key values start, and its interpolation
// (0 step, 1 linear, 2 cubic).
@group(0) @binding(4) var<storage, read> channels: array<vec4<i32>>;
@group(0) @binding(5) var<storage, read> key_times: array<f32>;
@group(0) @binding(6) var<storage, read> key_values: array<vec4<f32>>;
// Clip, time, weight and a spare, one per clip playing on a layer.
@group(0) @binding(7) var<storage, read> tracks: array<vec4<f32>>;
// First layer, how many, and two spares, one per figure.
@group(0) @binding(8) var<storage, read> figure_layers: array<vec4<i32>>;
// First track, how many, which mask (-1 for none) and the layer's weight.
@group(0) @binding(9) var<storage, read> layers: array<vec4<f32>>;
// mask_stride words per mask, a bit per joint.
@group(0) @binding(10) var<storage, read> mask_words: array<u32>;

const STEP = 0;
const LINEAR = 1;
const CUBIC = 2;

fn normalize_rotation(q: vec4<f32>) -> vec4<f32> {
    let n = dot(q, q);
    if (n > 0.0) {
        return q * inverseSqrt(n);
    }
    return vec4<f32>(0.0, 0.0, 0.0, 1.0);
}

fn slerp(start: vec4<f32>, finish: vec4<f32>, u: f32) -> vec4<f32> {
    let a = normalize_rotation(start);
    var b = normalize_rotation(finish);
    var d = dot(a, b);
    if (d < 0.0) {
        // The shorter arc: -q is the same rotation.
        b = -b;
        d = -d;
    }
    if (d > 0.9995) {
        // Where the sine in the denominator underflows.
        return normalize_rotation(a + u * (b - a));
    }
    let theta0 = acos(clamp(d, -1.0, 1.0));
    let sin0 = sin(theta0);
    let theta = theta0 * u;
    return normalize_rotation(a * (sin(theta0 - theta) / sin0) + b * (sin(theta) / sin0));
}

struct Segment {
    index: i32,
    fraction: f32,
}

// Which keyframe segment `t` falls in, and how far along it.  Held at either end, as a clip is outside its range.
fn segment_of(first: i32, count: i32, t: f32) -> Segment {
    var found = Segment(0, 0.0);
    if (count < 2 || t <= key_times[first]) {
        return found;
    }
    if (t >= key_times[first + count - 1]) {
        found.index = count - 1;
        return found;
    }
    var low = 0;
    var high = count - 1;
    // The last segment starting at or before t.
    while (low + 1 < high) {
        let mid = (low + high) / 2;
        if (key_times[first + mid] <= t) {
            low = mid;
        } else {
            high = mid;
        }
    }
    found.index = low;
    let span = key_times[first + low + 1] - key_times[first + low];
    if (span > 0.0) {
        found.fraction = (t - key_times[first + low]) / span;
    }
    return found;
}

fn key_value(channel: i32, interpolation: i32, key: i32) -> vec4<f32> {
    let entry = channels[channel];
    var offset = key;
    if (interpolation == CUBIC) {
        offset = 3 * key + 1;
    }
    return key_values[entry.z + offset];
}

fn sample_channel(channel: i32, t: f32, is_rotation: bool) -> vec4<f32> {
    let entry = channels[channel];
    let count = entry.x;
    let interpolation = entry.w;
    if (count <= 0) {
        return vec4<f32>(0.0);
    }
    let found = segment_of(entry.y, count, t);
    if (interpolation == CUBIC) {
        if (count == 1 || t <= key_times[entry.y]) {
            return key_values[entry.z + 1];
        }
        if (t >= key_times[entry.y + count - 1]) {
            return key_values[entry.z + 3 * (count - 1) + 1];
        }
        let following = min(found.index + 1, count - 1);
        let span = key_times[entry.y + following] - key_times[entry.y + found.index];
        let v0 = key_values[entry.z + 3 * found.index + 1];
        let b0 = key_values[entry.z + 3 * found.index + 2];
        let v1 = key_values[entry.z + 3 * following + 1];
        let a1 = key_values[entry.z + 3 * following];
        let u = found.fraction;
        let u2 = u * u;
        let u3 = u2 * u;
        let curve = (2.0 * u3 - 3.0 * u2 + 1.0) * v0
                  + (u3 - 2.0 * u2 + u) * span * b0
                  + (-2.0 * u3 + 3.0 * u2) * v1
                  + (u3 - u2) * span * a1;
        if (is_rotation) {
            return normalize_rotation(curve);
        }
        return curve;
    }
    if (count == 1 || found.fraction == 0.0 || interpolation == STEP) {
        return key_value(channel, interpolation, found.index);
    }
    let a = key_value(channel, interpolation, found.index);
    let b = key_value(channel, interpolation, min(found.index + 1, count - 1));
    if (is_rotation) {
        return slerp(a, b, found.fraction);
    }
    return a + (b - a) * found.fraction;
}

fn moves_this_joint(mask: i32, slot: i32) -> bool {
    if (mask < 0) {
        // An unmasked layer moves the whole model.
        return true;
    }
    let word = mask_words[u32(mask * skeleton.mask_stride + (slot >> 5u))];
    return (word & (1u << u32(slot & 31))) != 0u;
}

@compute @workgroup_size(64)
fn blend_pose(@builtin(global_invocation_id) id: vec3<u32>) {
    let index = i32(id.x);
    if (index >= skeleton.figures * skeleton.joints_per_figure) {
        return;
    }
    let figure = index / skeleton.joints_per_figure;
    let slot = index - figure * skeleton.joints_per_figure;
    let rest_base = u32(slot * 3);

    var value: array<vec4<f32>, 3>;
    for (var path = 0; path < 3; path++) {
        value[path] = rest[rest_base + u32(path)];
    }

    let stack = figure_layers[figure];
    for (var layer_at = 0; layer_at < stack.y; layer_at++) {
        let layer = layers[stack.x + layer_at];
        if (!moves_this_joint(i32(layer.z), slot)) {
            // This layer leaves the joint as it found it.
            continue;
        }
        var blended: array<vec4<f32>, 3>;
        var total: array<f32, 3>;
        var touched: array<bool, 3>;
        for (var path = 0; path < 3; path++) {
            blended[path] = vec4<f32>(0.0);
            total[path] = 0.0;
            touched[path] = false;
        }
        let first = i32(layer.x);
        let count = i32(layer.y);
        for (var k = 0; k < count; k++) {
            let played = tracks[first + k];
            let clip = i32(played.x);
            let t = played.y;
            let weight = played.z;
            if (weight <= 0.0) {
                continue;
            }
            for (var path = 0; path < 3; path++) {
                let channel = channel_of[(clip * skeleton.joints_per_figure + slot) * 3 + path];
                if (channel < 0) {
                    continue;
                }
                let is_rotation = path == 1;
                let sampled = sample_channel(channel, t, is_rotation);
                if (!touched[path]) {
                    blended[path] = sampled;
                } else {
                    let fraction = weight / (total[path] + weight);
                    if (is_rotation) {
                        blended[path] = slerp(blended[path], sampled, fraction);
                    } else {
                        blended[path] = blended[path] + (sampled - blended[path]) * fraction;
                    }
                }
                total[path] += weight;
                touched[path] = true;
            }
        }
        for (var path = 0; path < 3; path++) {
            if (!touched[path]) {
                continue;
            }
            let strength = layer.w * min(1.0, total[path]);
            if (strength >= 1.0) {
                value[path] = blended[path];
            } else if (path == 1) {
                value[path] = slerp(value[path], blended[path], strength);
            } else {
                value[path] = value[path] + (blended[path] - value[path]) * strength;
            }
        }
    }

    let base = u32(index * 3);
    for (var path = 0; path < 3; path++) {
        pose[base + u32(path)] = value[path];
    }
}
