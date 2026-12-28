// One thread per position of the posed figures of the ray scene (passes/device/rayfigures.py): each vertex at rest posed by the four joints
// it follows, as the skinned vertex stage poses it (_lit_vertex.slang's skin_of), and written as three floats that a bottom-level structure
// is built from.  The positions are in the figure's own space; the scene's instance places them.

struct RayPose {
    // the positions to write, from 0
    uint count;
    uint pad0;
    uint pad1;
    uint pad2;
};

[[vk::binding(0, 0)]] ConstantBuffer<RayPose> record;
// Each position to write: x the vertex at rest it is posed from, y the first joint of its figure's range of the palette plus one, 0 for a
// figure that has no pose yet (written at rest) and 0xffffffff for a position nothing is written to.
[[vk::binding(1, 0)]] StructuredBuffer<uint2> sources;
// The vertices at rest, a position and a pad each.
[[vk::binding(2, 0)]] StructuredBuffer<float4> rest;
// Two for each vertex at rest: the four joints it follows (as floats, which name an index exactly), then their weights (jointpalette.SKIN_LAYOUT).
[[vk::binding(3, 0)]] StructuredBuffer<float4> skin;
[[vk::binding(4, 0)]] StructuredBuffer<float4x4> joint_palette;
[[vk::binding(5, 0)]] RWStructuredBuffer<float> posed;

[shader("compute")]
[numthreads(64, 1, 1)]
void pose_vertices(uint3 id : SV_DispatchThreadID) {
    uint index = id.x;
    if (index >= record.count) return;
    uint2 source = sources[index];
    if (source.y == 0xffffffffu) return;
    float3 position = rest[source.x].xyz;
    if (source.y > 0u) {
        uint first = source.y - 1u;
        float4 joints = skin[2u * source.x];
        float4 weights = skin[2u * source.x + 1u];
        float4x4 blend = weights.x * joint_palette[first + uint(joints.x)] + weights.y * joint_palette[first + uint(joints.y)]
                       + weights.z * joint_palette[first + uint(joints.z)] + weights.w * joint_palette[first + uint(joints.w)];
        position = mul(blend, float4(position, 1.0)).xyz;
    }
    posed[3u * index] = position.x;
    posed[3u * index + 1u] = position.y;
    posed[3u * index + 2u] = position.z;
}
