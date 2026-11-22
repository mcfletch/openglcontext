// One thread per joint of every skin of every figure: turn a world matrix into the matrix the skinning
// vertex shader multiplies a vertex by.  skeleton_palette.comp is the GL shader this follows; the file
// after _skeleton_inc.wgsl in the module.
//
//     palette[j] = inverse_bind[j] * world[joint j] * inverse(world[mesh node])
//
// in row-vector terms.  The inverse of the mesh node's own transform cancels the modelview the mesh is
// drawn with, so the skin lives in the space the vertices were modelled in.

@group(0) @binding(1) var<storage, read> world: array<mat4x4<f32>>;
// The rig slot of each joint, per skin, run together.
@group(0) @binding(2) var<storage, read> joint_slot: array<i32>;
// One matrix per entry of joint_slot.
@group(0) @binding(3) var<storage, read> inverse_bind: array<mat4x4<f32>>;
// Per (figure, skin) that wants a palette written: x the figure, y the first joint of the skin in
// joint_slot and inverse_bind, z how many joints, w where the palette range starts.
@group(0) @binding(4) var<storage, read> targets: array<vec4<i32>>;
// The rig slot of each target's mesh node, or -1.
@group(0) @binding(5) var<storage, read> mesh_slot: array<i32>;
@group(0) @binding(6) var<storage, read_write> palette: array<mat4x4<f32>>;

fn identity() -> mat4x4<f32> {
    return mat4x4<f32>(vec4<f32>(1.0, 0.0, 0.0, 0.0), vec4<f32>(0.0, 1.0, 0.0, 0.0),
                       vec4<f32>(0.0, 0.0, 1.0, 0.0), vec4<f32>(0.0, 0.0, 0.0, 1.0));
}

// The inverse of a world matrix.  Every world matrix is a product of translations, rotations and scales, so
// the w of its first three columns is 0 and the w of its last is 1, and the inverse is the inverse of the
// 3 by 3 block with the translation carried through it.  A block with no inverse (a joint scaled to nothing)
// has the identity as its inverse.
fn affine_inverse(m: mat4x4<f32>) -> mat4x4<f32> {
    let c0 = m[0].xyz;
    let c1 = m[1].xyz;
    let c2 = m[2].xyz;
    let r0 = cross(c1, c2);
    let determinant = dot(c0, r0);
    if (determinant == 0.0) {
        return identity();
    }
    // The rows of the block's inverse, which are the columns of its transpose.
    let rows = mat3x3<f32>(r0, cross(c2, c0), cross(c0, c1)) * (1.0 / determinant);
    let block = transpose(rows);
    let shift = -(block * m[3].xyz);
    return mat4x4<f32>(vec4<f32>(block[0], 0.0), vec4<f32>(block[1], 0.0), vec4<f32>(block[2], 0.0), vec4<f32>(shift, 1.0));
}

@compute @workgroup_size(64)
fn compose_palette(@builtin(global_invocation_id) id: vec3<u32>) {
    let index = i32(id.x);
    let which = index / skeleton.joints_per_target;
    if (which >= skeleton.target_count) {
        return;
    }
    let joint = index - which * skeleton.joints_per_target;
    let entry = targets[which];
    if (joint >= entry.z) {
        return;
    }
    let figure = entry.x;
    let slot = joint_slot[entry.y + joint];
    var joint_world = identity();
    if (slot >= 0) {
        joint_world = world[figure * skeleton.joints_per_figure + slot];
    }
    var node_inverse = identity();
    let mesh = mesh_slot[which];
    if (mesh >= 0) {
        node_inverse = affine_inverse(world[figure * skeleton.joints_per_figure + mesh]);
    }
    // Row-vector `inverse_bind * joint_world * node_inverse`, which in the transposed matrices WGSL holds
    // reads the other way about.
    palette[entry.w + joint] = node_inverse * joint_world * inverse_bind[entry.y + joint];
}
