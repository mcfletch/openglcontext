struct Skeleton_std140_0
{
    @align(16) joints_per_figure_0 : i32,
    @align(4) figures_0 : i32,
    @align(8) mask_stride_0 : i32,
    @align(4) target_count_0 : i32,
    @align(16) joints_per_target_0 : i32,
    @align(4) pad0_0 : i32,
    @align(8) pad1_0 : i32,
    @align(4) pad2_0 : i32,
};

@binding(0) @group(0) var<uniform> skeleton_0 : Skeleton_std140_0;
@binding(4) @group(0) var<storage, read> targets_0 : array<vec4<i32>>;

@binding(2) @group(0) var<storage, read> joint_slot_0 : array<i32>;

struct _MatrixStorage_float4x4_ColMajorstd430_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

@binding(1) @group(0) var<storage, read> world_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

@binding(5) @group(0) var<storage, read> mesh_slot_0 : array<i32>;

@binding(6) @group(0) var<storage, read_write> palette_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

@binding(3) @group(0) var<storage, read> inverse_bind_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

fn identity_0() -> mat4x4<f32>
{
    return mat4x4<f32>(vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f), vec4<f32>(0.0f, 1.0f, 0.0f, 0.0f), vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f), vec4<f32>(0.0f, 0.0f, 0.0f, 1.0f));
}

fn affine_inverse_0( m_0 : mat4x4<f32>) -> mat4x4<f32>
{
    var columns_0 : mat3x3<f32> = transpose(mat3x3<f32>(m_0[i32(0)].xyz, m_0[i32(1)].xyz, m_0[i32(2)].xyz));
    var r0_0 : vec3<f32> = cross(columns_0[i32(1)], columns_0[i32(2)]);
    var determinant_0 : f32 = dot(columns_0[i32(0)], r0_0);
    if(determinant_0 == 0.0f)
    {
        return identity_0();
    }
    var _S1 : mat3x3<f32> = mat3x3<f32>(r0_0, cross(columns_0[i32(2)], columns_0[i32(0)]), cross(columns_0[i32(0)], columns_0[i32(1)]));
    var _S2 : mat3x3<f32> = mat3x3<f32>(1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0, 1.0f / determinant_0);
    var block_0 : mat3x3<f32> = mat3x3<f32>(_S1[0] * _S2[0], _S1[1] * _S2[1], _S1[2] * _S2[2]);
    var shift_0 : vec3<f32> = (vec3<f32>(0) - ((((vec3<f32>(m_0[i32(0)][i32(3)], m_0[i32(1)][i32(3)], m_0[i32(2)][i32(3)])) * (block_0)))));
    return mat4x4<f32>(vec4<f32>(block_0[i32(0)], shift_0.x), vec4<f32>(block_0[i32(1)], shift_0.y), vec4<f32>(block_0[i32(2)], shift_0.z), vec4<f32>(0.0f, 0.0f, 0.0f, 1.0f));
}

@compute
@workgroup_size(64, 1, 1)
fn compose_palette(@builtin(global_invocation_id) id_0 : vec3<u32>)
{
    var index_0 : i32 = i32(id_0.x);
    var which_0 : i32 = index_0 / skeleton_0.joints_per_target_0;
    if(which_0 >= (skeleton_0.target_count_0))
    {
        return;
    }
    var joint_0 : i32 = index_0 - which_0 * skeleton_0.joints_per_target_0;
    var entry_0 : vec4<i32> = targets_0[which_0];
    if(joint_0 >= (entry_0.z))
    {
        return;
    }
    var figure_0 : i32 = entry_0.x;
    var _S3 : i32 = entry_0.y + joint_0;
    var slot_0 : i32 = joint_slot_0[_S3];
    var _S4 : mat4x4<f32> = identity_0();
    var joint_world_0 : mat4x4<f32>;
    if(slot_0 >= i32(0))
    {
        joint_world_0 = mat4x4<f32>(world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(0)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(1)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(2)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(3)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(0)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(1)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(2)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(3)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(0)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(1)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(2)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(3)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(0)][i32(3)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(1)][i32(3)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(2)][i32(3)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + slot_0].data_0[i32(3)][i32(3)]);
    }
    else
    {
        joint_world_0 = _S4;
    }
    var mesh_0 : i32 = mesh_slot_0[which_0];
    var node_inverse_0 : mat4x4<f32>;
    if(mesh_0 >= i32(0))
    {
        node_inverse_0 = affine_inverse_0(mat4x4<f32>(world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(0)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(1)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(2)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(3)][i32(0)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(0)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(1)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(2)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(3)][i32(1)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(0)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(1)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(2)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(3)][i32(2)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(0)][i32(3)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(1)][i32(3)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(2)][i32(3)], world_0[figure_0 * skeleton_0.joints_per_figure_0 + mesh_0].data_0[i32(3)][i32(3)]));
    }
    else
    {
        node_inverse_0 = _S4;
    }
    var _S5 : mat4x4<f32> = (((mat4x4<f32>(inverse_bind_0[_S3].data_0[i32(0)][i32(0)], inverse_bind_0[_S3].data_0[i32(1)][i32(0)], inverse_bind_0[_S3].data_0[i32(2)][i32(0)], inverse_bind_0[_S3].data_0[i32(3)][i32(0)], inverse_bind_0[_S3].data_0[i32(0)][i32(1)], inverse_bind_0[_S3].data_0[i32(1)][i32(1)], inverse_bind_0[_S3].data_0[i32(2)][i32(1)], inverse_bind_0[_S3].data_0[i32(3)][i32(1)], inverse_bind_0[_S3].data_0[i32(0)][i32(2)], inverse_bind_0[_S3].data_0[i32(1)][i32(2)], inverse_bind_0[_S3].data_0[i32(2)][i32(2)], inverse_bind_0[_S3].data_0[i32(3)][i32(2)], inverse_bind_0[_S3].data_0[i32(0)][i32(3)], inverse_bind_0[_S3].data_0[i32(1)][i32(3)], inverse_bind_0[_S3].data_0[i32(2)][i32(3)], inverse_bind_0[_S3].data_0[i32(3)][i32(3)])) * ((((joint_world_0) * (node_inverse_0))))));
    var _S6 : array<vec4<f32>, i32(4)> = array<vec4<f32>, i32(4)>( vec4<f32>(_S5[i32(0)][i32(0)], _S5[i32(1)][i32(0)], _S5[i32(2)][i32(0)], _S5[i32(3)][i32(0)]), vec4<f32>(_S5[i32(0)][i32(1)], _S5[i32(1)][i32(1)], _S5[i32(2)][i32(1)], _S5[i32(3)][i32(1)]), vec4<f32>(_S5[i32(0)][i32(2)], _S5[i32(1)][i32(2)], _S5[i32(2)][i32(2)], _S5[i32(3)][i32(2)]), vec4<f32>(_S5[i32(0)][i32(3)], _S5[i32(1)][i32(3)], _S5[i32(2)][i32(3)], _S5[i32(3)][i32(3)]) );
    palette_0[entry_0.w + joint_0].data_0 = _S6;
    return;
}

