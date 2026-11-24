// One thread per instance of a staged set: keep the instances whose box reaches into the view and the disc,
// packing them at the front of the buffer the draw reads its per-instance attributes from, and counting them in
// the indirect draw command the draw is issued from.  veg_cull.comp is the GL shader this follows.
//
// A row is six floats (x, y, z, yaw, scale, shade).  An instance's box reaches `reach` sideways of its base point,
// `rise` above it and `drop` below it, each times the instance's scale.  A plane keeps the points where
// dot(n, p) + d >= 0, and a box is outside when its corner furthest in front of a plane is still behind it.

struct Cull {
    planes: array<vec4<f32>, 8>,
    // x: the planes in use (none sends every instance on to the disc), y: the instances, z: the commands
    counts: vec4<u32>,
    // the disc's centre x and z, and its radius; a negative radius is no disc
    disc: vec4<f32>,
    // reach, rise, drop
    extent: vec4<f32>,
}

@group(0) @binding(0) var<uniform> cull: Cull;
@group(0) @binding(1) var<storage, read> source: array<f32>;
@group(0) @binding(2) var<storage, read_write> visible: array<f32>;
// Indirect draw commands, five words each: the vertex or index count, then the instance count this pass adds to, then
// the words that stay zero.  A set drawn in several parts has a command for each, all counting the same instances.
@group(0) @binding(3) var<storage, read_write> command: array<atomic<u32>>;

const ROW = 6u;
const COMMAND_WORDS = 5u;

@compute @workgroup_size(64)
fn cull_rows(@builtin(global_invocation_id) id: vec3<u32>) {
    let at = id.x;
    if (at >= cull.counts.y) { return; }
    let base = at * ROW;
    let point = vec3<f32>(source[base], source[base + 1u], source[base + 2u]);
    let scale = abs(source[base + 4u]);
    let reach = cull.extent.x * scale;
    let rise = cull.extent.y * scale;
    let drop = cull.extent.z * scale;
    if (cull.disc.z >= 0.0) {
        if (length(point.xz - cull.disc.xy) - reach > cull.disc.z) { return; }
    }
    let centre = point + vec3<f32>(0.0, 0.5 * (rise - drop), 0.0);
    let half_extent = vec3<f32>(reach, 0.5 * (rise + drop), reach);
    for (var i = 0u; i < cull.counts.x; i = i + 1u) {
        let plane = cull.planes[i];
        if (dot(plane.xyz, centre) + plane.w + dot(abs(plane.xyz), half_extent) < 0.0) { return; }
    }
    let slot = atomicAdd(&command[1], 1u);
    for (var part = 1u; part < cull.counts.z; part = part + 1u) {
        atomicAdd(&command[part * COMMAND_WORDS + 1u], 1u);
    }
    let out_base = slot * ROW;
    for (var k = 0u; k < ROW; k = k + 1u) {
        visible[out_base + k] = source[base + k];
    }
}
