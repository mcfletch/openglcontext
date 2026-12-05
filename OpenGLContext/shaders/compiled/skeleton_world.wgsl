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
@binding(1) @group(0) var<storage, read> pose_0 : array<vec4<f32>>;

@binding(2) @group(0) var<storage, read> parent_0 : array<i32>;

struct _MatrixStorage_float4x4_ColMajorstd430_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

@binding(3) @group(0) var<storage, read_write> world_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

fn rsqrt_0( x_0 : f32) -> f32
{
    return 1.0f / sqrt(x_0);
}

fn rotation_of_0( q_0 : vec4<f32>) -> mat3x3<f32>
{
    var x_1 : f32 = q_0.x;
    var y_0 : f32 = q_0.y;
    var z_0 : f32 = q_0.z;
    var w_0 : f32 = q_0.w;
    var n_0 : f32 = x_1 * x_1 + y_0 * y_0 + z_0 * z_0 + w_0 * w_0;
    var y_1 : f32;
    var z_1 : f32;
    var x_2 : f32;
    var w_1 : f32;
    if(n_0 > 0.0f)
    {
        var s_0 : f32 = rsqrt_0(n_0);
        var x_3 : f32 = x_1 * s_0;
        var z_2 : f32 = z_0 * s_0;
        var w_2 : f32 = w_0 * s_0;
        y_1 = y_0 * s_0;
        z_1 = z_2;
        x_2 = x_3;
        w_1 = w_2;
    }
    else
    {
        y_1 = 0.0f;
        z_1 = 0.0f;
        x_2 = 0.0f;
        w_1 = 1.0f;
    }
    var _S1 : f32 = y_1 * y_1;
    var _S2 : f32 = z_1 * z_1;
    var _S3 : f32 = x_2 * y_1;
    var _S4 : f32 = w_1 * z_1;
    var _S5 : f32 = x_2 * z_1;
    var _S6 : f32 = w_1 * y_1;
    var _S7 : f32 = x_2 * x_2;
    var _S8 : f32 = y_1 * z_1;
    var _S9 : f32 = w_1 * x_2;
    return mat3x3<f32>(1.0f - 2.0f * (_S1 + _S2), 2.0f * (_S3 - _S4), 2.0f * (_S5 + _S6), 2.0f * (_S3 + _S4), 1.0f - 2.0f * (_S7 + _S2), 2.0f * (_S8 - _S9), 2.0f * (_S5 - _S6), 2.0f * (_S8 + _S9), 1.0f - 2.0f * (_S7 + _S1));
}

fn local_of_0( figure_0 : i32,  slot_0 : i32) -> mat4x4<f32>
{
    var first_0 : u32 = u32((figure_0 * skeleton_0.joints_per_figure_0 + slot_0) * i32(3));
    var translation_0 : vec3<f32> = pose_0[first_0].xyz;
    var scale_0 : vec3<f32> = pose_0[first_0 + u32(2)].xyz;
    var r_0 : mat3x3<f32> = rotation_of_0(pose_0[first_0 + u32(1)]);
    return mat4x4<f32>(vec4<f32>(r_0[i32(0)] * scale_0, translation_0.x), vec4<f32>(r_0[i32(1)] * scale_0, translation_0.y), vec4<f32>(r_0[i32(2)] * scale_0, translation_0.z), vec4<f32>(0.0f, 0.0f, 0.0f, 1.0f));
}

@compute
@workgroup_size(64, 1, 1)
fn compose_worlds(@builtin(global_invocation_id) id_0 : vec3<u32>)
{
    var index_0 : i32 = i32(id_0.x);
    if(index_0 >= (skeleton_0.figures_0 * skeleton_0.joints_per_figure_0))
    {
        return;
    }
    var figure_1 : i32 = index_0 / skeleton_0.joints_per_figure_0;
    var slot_1 : i32 = index_0 - figure_1 * skeleton_0.joints_per_figure_0;
    var _S10 : mat4x4<f32> = local_of_0(figure_1, slot_1);
    var up_0 : i32 = parent_0[slot_1];
    var composed_0 : mat4x4<f32> = _S10;
    for(;;)
    {
        if(up_0 >= i32(0))
        {
        }
        else
        {
            break;
        }
        var _S11 : mat4x4<f32> = (((composed_0) * (local_of_0(figure_1, up_0))));
        up_0 = parent_0[up_0];
        composed_0 = _S11;
    }
    var _S12 : array<vec4<f32>, i32(4)> = array<vec4<f32>, i32(4)>( vec4<f32>(composed_0[i32(0)][i32(0)], composed_0[i32(1)][i32(0)], composed_0[i32(2)][i32(0)], composed_0[i32(3)][i32(0)]), vec4<f32>(composed_0[i32(0)][i32(1)], composed_0[i32(1)][i32(1)], composed_0[i32(2)][i32(1)], composed_0[i32(3)][i32(1)]), vec4<f32>(composed_0[i32(0)][i32(2)], composed_0[i32(1)][i32(2)], composed_0[i32(2)][i32(2)], composed_0[i32(3)][i32(2)]), vec4<f32>(composed_0[i32(0)][i32(3)], composed_0[i32(1)][i32(3)], composed_0[i32(2)][i32(3)], composed_0[i32(3)][i32(3)]) );
    world_0[index_0].data_0 = _S12;
    return;
}

