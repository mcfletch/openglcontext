// One thread per joint of every figure: compose that joint's local transform and every ancestor's into a
// world matrix.  skeleton_world.comp is the GL shader this follows; the file after _skeleton_inc.wgsl
// in the module.
//
// Matrices are row-vector (`p * M`, `world = local * parent`) in the memory of a WGSL mat4x4, which holds
// the transpose of such a matrix: its columns are the row-vector matrix's rows.  The products below read
// right to left for that reason, and a palette entry is written as it stands.

@group(0) @binding(1) var<storage, read> pose: array<vec4<f32>>;
// The parent slot of each joint, -1 at a root.
@group(0) @binding(2) var<storage, read> parent: array<i32>;
@group(0) @binding(3) var<storage, read_write> world: array<mat4x4<f32>>;

fn rotation_of(q: vec4<f32>) -> mat3x3<f32> {
    var x = q.x;
    var y = q.y;
    var z = q.z;
    var w = q.w;
    let n = x * x + y * y + z * z + w * w;
    if (n > 0.0) {
        let s = inverseSqrt(n);
        x = x * s;
        y = y * s;
        z = z * s;
        w = w * s;
    } else {
        x = 0.0;
        y = 0.0;
        z = 0.0;
        w = 1.0;
    }
    return mat3x3<f32>(
        vec3<f32>(1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y)),
        vec3<f32>(2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x)),
        vec3<f32>(2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y)));
}

fn local_of(figure: i32, slot: i32) -> mat4x4<f32> {
    // Three vec4 per joint: translation.xyz, rotation (x, y, z, w), scale.xyz.
    let base = u32((figure * skeleton.joints_per_figure + slot) * 3);
    let translation = pose[base].xyz;
    let rotation = pose[base + 1u];
    let scale = pose[base + 2u].xyz;
    let r = rotation_of(rotation);
    return mat4x4<f32>(vec4<f32>(scale.x * r[0], 0.0),
                       vec4<f32>(scale.y * r[1], 0.0),
                       vec4<f32>(scale.z * r[2], 0.0),
                       vec4<f32>(translation, 1.0));
}

// Walking to the root per joint rather than composing a generation at a time costs each thread as many
// small products as the skeleton is deep, and needs no second dispatch, barrier or buffer of local matrices.
@compute @workgroup_size(64)
fn compose_worlds(@builtin(global_invocation_id) id: vec3<u32>) {
    let index = i32(id.x);
    if (index >= skeleton.figures * skeleton.joints_per_figure) {
        return;
    }
    let figure = index / skeleton.joints_per_figure;
    let slot = index - figure * skeleton.joints_per_figure;
    var composed = local_of(figure, slot);
    var up = parent[slot];
    while (up >= 0) {
        composed = local_of(figure, up) * composed;
        up = parent[up];
    }
    world[index] = composed;
}
