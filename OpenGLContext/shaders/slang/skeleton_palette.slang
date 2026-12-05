// One thread per joint of every skin of every figure: turn a world matrix into the matrix the skinning
// vertex shader multiplies a vertex by.  skeleton_palette.comp is the GL shader this follows.
//
//     palette[j] = inverse_bind[j] * world[joint j] * inverse(world[mesh node])
//
// in row-vector terms.  The inverse of the mesh node's own transform cancels the modelview the mesh is
// drawn with, so the skin lives in the space the vertices were modelled in.  The storage buffers hold
// row-vector matrices, which a shader reads as the matrix that transforms a column vector, so the products
// below read right to left.

#include "_skeleton.slang"

[[vk::binding(1, 0)]] StructuredBuffer<float4x4> world;
// The rig slot of each joint, per skin, run together.
[[vk::binding(2, 0)]] StructuredBuffer<int> joint_slot;
// One matrix per entry of joint_slot.
[[vk::binding(3, 0)]] StructuredBuffer<float4x4> inverse_bind;
// Per (figure, skin) that wants a palette written: x the figure, y the first joint of the skin in
// joint_slot and inverse_bind, z how many joints, w where the palette range starts.
[[vk::binding(4, 0)]] StructuredBuffer<int4> targets;
// The rig slot of each target's mesh node, or -1.
[[vk::binding(5, 0)]] StructuredBuffer<int> mesh_slot;
[[vk::binding(6, 0)]] RWStructuredBuffer<float4x4> palette;

float4x4 identity() {
    return float4x4(float4(1.0, 0.0, 0.0, 0.0), float4(0.0, 1.0, 0.0, 0.0),
                    float4(0.0, 0.0, 1.0, 0.0), float4(0.0, 0.0, 0.0, 1.0));
}

// The inverse of a world matrix.  Every world matrix is a product of translations, rotations and scales, so
// its bottom row is (0, 0, 0, 1), and the inverse is the inverse of the 3 by 3 block with the translation
// carried through it.  A block with no inverse (a joint scaled to nothing) has the identity as its inverse.
float4x4 affine_inverse(float4x4 m) {
    float3x3 columns = transpose((float3x3)m);
    float3 c0 = columns[0];
    float3 c1 = columns[1];
    float3 c2 = columns[2];
    float3 r0 = cross(c1, c2);
    float determinant = dot(c0, r0);
    if (determinant == 0.0) return identity();
    // The rows of the block's inverse.
    float3x3 block = float3x3(r0, cross(c2, c0), cross(c0, c1)) * (1.0 / determinant);
    float3 shift = -mul(block, float3(m[0][3], m[1][3], m[2][3]));
    return float4x4(float4(block[0], shift.x), float4(block[1], shift.y), float4(block[2], shift.z),
                    float4(0.0, 0.0, 0.0, 1.0));
}

[shader("compute")]
[numthreads(64, 1, 1)]
void compose_palette(uint3 id : SV_DispatchThreadID) {
    int index = int(id.x);
    int which = index / skeleton.joints_per_target;
    if (which >= skeleton.target_count) return;
    int joint = index - which * skeleton.joints_per_target;
    int4 entry = targets[which];
    if (joint >= entry.z) return;
    int figure = entry.x;
    int slot = joint_slot[entry.y + joint];
    float4x4 joint_world = identity();
    if (slot >= 0) joint_world = world[figure * skeleton.joints_per_figure + slot];
    float4x4 node_inverse = identity();
    int mesh = mesh_slot[which];
    if (mesh >= 0) node_inverse = affine_inverse(world[figure * skeleton.joints_per_figure + mesh]);
    palette[entry.w + joint] = mul(mul(node_inverse, joint_world), inverse_bind[entry.y + joint]);
}
