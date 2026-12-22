struct RayPose_std140_0
{
    @align(16) count_0 : u32,
    @align(4) pad0_0 : u32,
    @align(8) pad1_0 : u32,
    @align(4) pad2_0 : u32,
};

@binding(0) @group(0) var<uniform> record_0 : RayPose_std140_0;
@binding(1) @group(0) var<storage, read> sources_0 : array<vec2<u32>>;

@binding(2) @group(0) var<storage, read> rest_0 : array<vec4<f32>>;

@binding(3) @group(0) var<storage, read> skin_0 : array<vec4<f32>>;

struct _MatrixStorage_float4x4_ColMajorstd430_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

@binding(4) @group(0) var<storage, read> joint_palette_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

@binding(5) @group(0) var<storage, read_write> posed_0 : array<f32>;

@compute
@workgroup_size(64, 1, 1)
fn pose_vertices(@builtin(global_invocation_id) id_0 : vec3<u32>)
{
    var index_0 : u32 = id_0.x;
    if((index_0 >= (record_0.count_0)))
    {
        return;
    }
    var source_0 : vec2<u32> = sources_0[index_0];
    var _S1 : u32 = source_0.y;
    if(_S1 == u32(4294967295))
    {
        return;
    }
    var _S2 : u32 = source_0.x;
    var position_0 : vec3<f32> = rest_0[_S2].xyz;
    var position_1 : vec3<f32>;
    if((_S1 > u32(0)))
    {
        var first_0 : u32 = _S1 - u32(1);
        var _S3 : u32 = u32(2) * _S2;
        var joints_0 : vec4<f32> = skin_0[_S3];
        var weights_0 : vec4<f32> = skin_0[_S3 + u32(1)];
        var _S4 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_0[i32(3)][i32(3)]);
        var _S5 : mat4x4<f32> = mat4x4<f32>(weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x);
        var _S6 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_0[i32(3)][i32(3)]);
        var _S7 : mat4x4<f32> = mat4x4<f32>(weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y);
        var _S8 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_0[i32(3)][i32(3)]);
        var _S9 : mat4x4<f32> = mat4x4<f32>(weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z);
        var _S10 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_0[i32(3)][i32(3)]);
        var _S11 : mat4x4<f32> = mat4x4<f32>(weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w);
        position_1 = (((vec4<f32>(position_0, 1.0f)) * (mat4x4<f32>(_S5[0] * _S4[0], _S5[1] * _S4[1], _S5[2] * _S4[2], _S5[3] * _S4[3]) + mat4x4<f32>(_S7[0] * _S6[0], _S7[1] * _S6[1], _S7[2] * _S6[2], _S7[3] * _S6[3]) + mat4x4<f32>(_S9[0] * _S8[0], _S9[1] * _S8[1], _S9[2] * _S8[2], _S9[3] * _S8[3]) + mat4x4<f32>(_S11[0] * _S10[0], _S11[1] * _S10[1], _S11[2] * _S10[2], _S11[3] * _S10[3])))).xyz;
    }
    else
    {
        position_1 = position_0;
    }
    var _S12 : u32 = u32(3) * index_0;
    posed_0[_S12] = position_1.x;
    posed_0[_S12 + u32(1)] = position_1.y;
    posed_0[_S12 + u32(2)] = position_1.z;
    return;
}

