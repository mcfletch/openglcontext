// One thread per joint of every figure: compose that joint's local transform and every ancestor's into a
// world matrix.  skeleton_world.comp is the GL shader this follows.
//
// The storage buffers hold row-vector matrices (`p * M`, `world = local * parent`), which a shader reads as
// the matrix that transforms a column vector, so the products below read right to left.

#include "_skeleton.slang"

// Three float4 per joint: translation.xyz, rotation (x, y, z, w), scale.xyz.
[[vk::binding(1, 0)]] StructuredBuffer<float4> pose;
// The parent slot of each joint, -1 at a root.
[[vk::binding(2, 0)]] StructuredBuffer<int> parent;
[[vk::binding(3, 0)]] RWStructuredBuffer<float4x4> world;

// The rotation of the quaternion q, which need not be unit; the identity for a zero one.
float3x3 rotation_of(float4 q) {
    float x = q.x, y = q.y, z = q.z, w = q.w;
    float n = x * x + y * y + z * z + w * w;
    if (n > 0.0) {
        float s = rsqrt(n);
        x *= s;
        y *= s;
        z *= s;
        w *= s;
    } else {
        x = 0.0;
        y = 0.0;
        z = 0.0;
        w = 1.0;
    }
    return float3x3(
        1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y),
        2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x),
        2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y));
}

// A joint's transform in its parent's frame: scaled, turned, then moved.
float4x4 local_of(int figure, int slot) {
    uint first = uint((figure * skeleton.joints_per_figure + slot) * 3);
    float3 translation = pose[first].xyz;
    float4 rotation = pose[first + 1u];
    float3 scale = pose[first + 2u].xyz;
    float3x3 r = rotation_of(rotation);
    return float4x4(float4(r[0] * scale, translation.x),
                    float4(r[1] * scale, translation.y),
                    float4(r[2] * scale, translation.z),
                    float4(0.0, 0.0, 0.0, 1.0));
}

// Walking to the root per joint rather than composing a generation at a time costs each thread as many
// small products as the skeleton is deep, and needs no second dispatch, barrier or buffer of local matrices.
[shader("compute")]
[numthreads(64, 1, 1)]
void compose_worlds(uint3 id : SV_DispatchThreadID) {
    int index = int(id.x);
    if (index >= skeleton.figures * skeleton.joints_per_figure) return;
    int figure = index / skeleton.joints_per_figure;
    int slot = index - figure * skeleton.joints_per_figure;
    float4x4 composed = local_of(figure, slot);
    int up = parent[slot];
    while (up >= 0) {
        composed = mul(local_of(figure, up), composed);
        up = parent[up];
    }
    world[index] = composed;
}
