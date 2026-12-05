// One thread per instance of a staged set: keep the instances whose box reaches into the view and the disc,
// packing them at the front of the buffer the draw reads its per-instance attributes from, and counting them in
// the indirect draw command the draw is issued from.  veg_cull.comp is the GL shader this follows.
//
// A row is six floats (x, y, z, yaw, scale, shade).  An instance's box reaches `reach` sideways of its base point,
// `rise` above it and `drop` below it, each times the instance's scale.  A plane keeps the points where
// dot(n, p) + d >= 0, and a box is outside when its corner furthest in front of a plane is still behind it.

struct Cull {
    float4 planes[8];
    // x: the planes in use (none sends every instance on to the disc), y: the instances, z: the commands
    uint4 counts;
    // the disc's centre x and z, and its radius; a negative radius is no disc
    float4 disc;
    // reach, rise, drop
    float4 extent;
};

[[vk::binding(0, 0)]] ConstantBuffer<Cull> cull;
[[vk::binding(1, 0)]] StructuredBuffer<float> source;
[[vk::binding(2, 0)]] RWStructuredBuffer<float> visible;
// Indirect draw commands, five words each: the vertex or index count, then the instance count this pass adds to, then
// the words that stay zero.  A set drawn in several parts has a command for each, all counting the same instances.
[[vk::binding(3, 0)]] RWStructuredBuffer<Atomic<uint>> command;

static const uint ROW = 6u;
static const uint COMMAND_WORDS = 5u;

[shader("compute")]
[numthreads(64, 1, 1)]
void cull_rows(uint3 id : SV_DispatchThreadID) {
    uint at = id.x;
    if (at >= cull.counts.y) return;
    uint first = at * ROW;
    float3 position = float3(source[first], source[first + 1u], source[first + 2u]);
    float scale = abs(source[first + 4u]);
    float reach = cull.extent.x * scale;
    float rise = cull.extent.y * scale;
    float drop = cull.extent.z * scale;
    if (cull.disc.z >= 0.0) {
        if (length(position.xz - cull.disc.xy) - reach > cull.disc.z) return;
    }
    float3 centre = position + float3(0.0, 0.5 * (rise - drop), 0.0);
    float3 half_extent = float3(reach, 0.5 * (rise + drop), reach);
    for (uint i = 0u; i < cull.counts.x; i++) {
        float4 plane = cull.planes[i];
        if (dot(plane.xyz, centre) + plane.w + dot(abs(plane.xyz), half_extent) < 0.0) return;
    }
    uint slot = command[1].add(1u);
    for (uint part = 1u; part < cull.counts.z; part++) {
        command[part * COMMAND_WORDS + 1u].add(1u);
    }
    uint kept = slot * ROW;
    for (uint k = 0u; k < ROW; k++) {
        visible[kept + k] = source[first + k];
    }
}
