// One thread per joint of every figure: sample whatever clips that figure is playing, blend them layer by
// layer, and write the joint's translation, rotation and scale into the pose skeleton_world.slang reads.
// pose_blend.comp is the GL shader this follows.
//
// Layers, in order, each masked to the joints it may move.  A figure runs on its base layer and fires on
// an upper one masked to its arms.  Each layer is a weighted mean of its own tracks (two clips at full
// weight give the midpoint between them), blended over the pose built so far, and where a layer's weights
// do not reach one the shortfall is taken from underneath it.  An additive layer instead adds, on top of the
// pose built so far, how far each of its tracks is from that clip's reference frame.  That is the arithmetic
// of the processor-side blend.  Morph weights are not here: a figure using them is blended on the processor.

#include "_skeleton.slang"

// Three float4 per joint: translation, rotation, scale.
[[vk::binding(1, 0)]] RWStructuredBuffer<float4> pose;
// The same three, where the model rests, for each joint of each build the dispatch poses.
[[vk::binding(2, 0)]] StructuredBuffer<float4> rest;
// (clip * joints + slot) * 3 + path names a channel, or -1 for a joint this clip does not move.
[[vk::binding(3, 0)]] StructuredBuffer<int> channel_of;
// The key count of a channel, where its key times start, where its key values start, and its interpolation
// (0 step, 1 linear, 2 cubic).
[[vk::binding(4, 0)]] StructuredBuffer<int4> channels;
[[vk::binding(5, 0)]] StructuredBuffer<float> key_times;
[[vk::binding(6, 0)]] StructuredBuffer<float4> key_values;
// Clip, time, weight and the time of the reference frame an additive layer's difference is taken from, one
// per clip playing on a layer.
[[vk::binding(7, 0)]] StructuredBuffer<float4> tracks;
// First layer, how many, the first joint of the figure's rest pose in `rest` (a batch of crowds of one rig layout holds the rest
// of each build) and a spare, one per figure.
[[vk::binding(8, 0)]] StructuredBuffer<int4> figure_layers;
// First track, how many (negative for an additive layer), which mask (-1 for none) and the layer's weight.
[[vk::binding(9, 0)]] StructuredBuffer<float4> layers;
// mask_stride words per mask, a bit per joint.
[[vk::binding(10, 0)]] StructuredBuffer<uint> mask_words;

static const int STEP = 0;
static const int LINEAR = 1;
static const int CUBIC = 2;

float4 normalize_rotation(float4 q) {
    float n = dot(q, q);
    if (n > 0.0) return q * rsqrt(n);
    return float4(0.0, 0.0, 0.0, 1.0);
}

float4 slerp_rotation(float4 start, float4 finish, float u) {
    float4 a = normalize_rotation(start);
    float4 b = normalize_rotation(finish);
    float d = dot(a, b);
    if (d < 0.0) {
        // The shorter arc: -q is the same rotation.
        b = -b;
        d = -d;
    }
    if (d > 0.9995) {
        // Where the sine in the denominator underflows.
        return normalize_rotation(a + u * (b - a));
    }
    float theta0 = acos(clamp(d, -1.0, 1.0));
    float sin0 = sin(theta0);
    float theta = theta0 * u;
    return normalize_rotation(a * (sin(theta0 - theta) / sin0) + b * (sin(theta) / sin0));
}

struct Segment {
    int index;
    float fraction;
};

// Which keyframe segment `t` falls in, and how far along it.  Held at either end, as a clip is outside its range.
Segment segment_of(int first, int count, float t) {
    Segment found = { 0, 0.0 };
    if (count < 2 || t <= key_times[first]) return found;
    if (t >= key_times[first + count - 1]) {
        found.index = count - 1;
        return found;
    }
    int low = 0;
    int high = count - 1;
    // The last segment starting at or before t.
    while (low + 1 < high) {
        int mid = (low + high) / 2;
        if (key_times[first + mid] <= t) {
            low = mid;
        } else {
            high = mid;
        }
    }
    found.index = low;
    float span = key_times[first + low + 1] - key_times[first + low];
    if (span > 0.0) found.fraction = (t - key_times[first + low]) / span;
    return found;
}

float4 key_value(int channel, int interpolation, int key) {
    int4 entry = channels[channel];
    int offset = key;
    if (interpolation == CUBIC) offset = 3 * key + 1;
    return key_values[entry.z + offset];
}

float4 sample_channel(int channel, float t, bool is_rotation) {
    int4 entry = channels[channel];
    int count = entry.x;
    int interpolation = entry.w;
    if (count <= 0) return float4(0.0);
    Segment found = segment_of(entry.y, count, t);
    if (interpolation == CUBIC) {
        if (count == 1 || t <= key_times[entry.y]) return key_values[entry.z + 1];
        if (t >= key_times[entry.y + count - 1]) return key_values[entry.z + 3 * (count - 1) + 1];
        int following = min(found.index + 1, count - 1);
        float span = key_times[entry.y + following] - key_times[entry.y + found.index];
        float4 v0 = key_values[entry.z + 3 * found.index + 1];
        float4 b0 = key_values[entry.z + 3 * found.index + 2];
        float4 v1 = key_values[entry.z + 3 * following + 1];
        float4 a1 = key_values[entry.z + 3 * following];
        float u = found.fraction;
        float u2 = u * u;
        float u3 = u2 * u;
        float4 curve = (2.0 * u3 - 3.0 * u2 + 1.0) * v0
                     + (u3 - 2.0 * u2 + u) * span * b0
                     + (-2.0 * u3 + 3.0 * u2) * v1
                     + (u3 - u2) * span * a1;
        if (is_rotation) return normalize_rotation(curve);
        return curve;
    }
    if (count == 1 || found.fraction == 0.0 || interpolation == STEP) return key_value(channel, interpolation, found.index);
    float4 a = key_value(channel, interpolation, found.index);
    float4 b = key_value(channel, interpolation, min(found.index + 1, count - 1));
    if (is_rotation) return slerp_rotation(a, b, found.fraction);
    return a + (b - a) * found.fraction;
}

// a after b, both [x, y, z, w].
float4 compose_rotations(float4 a, float4 b) {
    return float4(a.w * b.xyz + b.w * a.xyz + cross(a.xyz, b.xyz), a.w * b.w - dot(a.xyz, b.xyz));
}

// How far a sampled value is from the reference frame's, for an additive layer.
float4 difference_from(int path, float4 value, float4 reference) {
    if (path == 1) {
        float4 unit = normalize_rotation(reference);
        return compose_rotations(value, float4(-unit.xyz, unit.w));
    }
    if (path == 2) {
        float4 divisor = select(abs(reference) < 1e-9, float4(1.0), reference);
        return value / divisor;
    }
    return value - reference;
}

float4 add_difference(int path, float4 current, float4 difference, float strength) {
    if (path == 1) return compose_rotations(slerp_rotation(float4(0.0, 0.0, 0.0, 1.0), difference, strength), current);
    if (path == 2) return current * (1.0 + (difference - 1.0) * strength);
    return current + difference * strength;
}

bool moves_this_joint(int mask, int slot) {
    // An unmasked layer moves the whole model.
    if (mask < 0) return true;
    uint word = mask_words[uint(mask * skeleton.mask_stride + (slot >> 5))];
    return (word & (1u << uint(slot & 31))) != 0u;
}

[shader("compute")]
[numthreads(64, 1, 1)]
void blend_pose(uint3 id : SV_DispatchThreadID) {
    int index = int(id.x);
    if (index >= skeleton.figures * skeleton.joints_per_figure) return;
    int figure = index / skeleton.joints_per_figure;
    int slot = index - figure * skeleton.joints_per_figure;
    int4 stack = figure_layers[figure];
    uint rest_base = uint((stack.z + slot) * 3);

    float4 value[3];
    for (int path = 0; path < 3; path++) value[path] = rest[rest_base + uint(path)];

    for (int layer_at = 0; layer_at < stack.y; layer_at++) {
        float4 layer = layers[stack.x + layer_at];
        // A layer that does not move the joint leaves it as it found it.
        if (!moves_this_joint(int(layer.z), slot)) continue;
        float4 blended[3];
        float total[3];
        bool touched[3];
        for (int path = 0; path < 3; path++) {
            blended[path] = float4(0.0);
            total[path] = 0.0;
            touched[path] = false;
        }
        int first = int(layer.x);
        int count = abs(int(layer.y));
        bool additive = layer.y < 0.0;
        for (int k = 0; k < count; k++) {
            float4 played = tracks[first + k];
            int clip = int(played.x);
            float t = played.y;
            float weight = played.z;
            if (weight <= 0.0) continue;
            for (int path = 0; path < 3; path++) {
                int channel = channel_of[(clip * skeleton.joints_per_figure + slot) * 3 + path];
                if (channel < 0) continue;
                bool is_rotation = path == 1;
                float4 sampled = sample_channel(channel, t, is_rotation);
                if (additive) sampled = difference_from(path, sampled, sample_channel(channel, played.w, is_rotation));
                if (!touched[path]) {
                    blended[path] = sampled;
                } else {
                    float fraction = weight / (total[path] + weight);
                    // Differences are averaged component by component; poses turn along the arc.
                    if (is_rotation && !additive) {
                        blended[path] = slerp_rotation(blended[path], sampled, fraction);
                    } else {
                        blended[path] += (sampled - blended[path]) * fraction;
                    }
                }
                total[path] += weight;
                touched[path] = true;
            }
        }
        for (int path = 0; path < 3; path++) {
            if (!touched[path]) continue;
            if (additive) {
                // An additive layer's tracks add up, so their total weight is not held to one.
                value[path] = add_difference(path, value[path], blended[path], layer.w * total[path]);
                continue;
            }
            float strength = layer.w * min(1.0, total[path]);
            if (strength >= 1.0) {
                value[path] = blended[path];
            } else if (path == 1) {
                value[path] = slerp_rotation(value[path], blended[path], strength);
            } else {
                value[path] += (blended[path] - value[path]) * strength;
            }
        }
    }

    uint written = uint(index * 3);
    for (int path = 0; path < 3; path++) pose[written + uint(path)] = value[path];
}
