struct Cull_std140_0
{
    @align(16) planes_0 : array<vec4<f32>, i32(8)>,
    @align(16) counts_0 : vec4<u32>,
    @align(16) disc_0 : vec4<f32>,
    @align(16) extent_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> cull_0 : Cull_std140_0;
@binding(1) @group(0) var<storage, read> source_0 : array<f32>;

@binding(3) @group(0) var<storage, read_write> command_0 : array<atomic<u32>>;

@binding(2) @group(0) var<storage, read_write> visible_0 : array<f32>;

@compute
@workgroup_size(64, 1, 1)
fn cull_rows(@builtin(global_invocation_id) id_0 : vec3<u32>)
{
    var at_0 : u32 = id_0.x;
    if((at_0 >= (cull_0.counts_0.y)))
    {
        return;
    }
    var first_0 : u32 = at_0 * u32(6);
    var _S1 : f32 = source_0[first_0];
    var _S2 : f32 = source_0[first_0 + u32(2)];
    var position_0 : vec3<f32> = vec3<f32>(_S1, source_0[first_0 + u32(1)], _S2);
    var scale_0 : f32 = abs(source_0[first_0 + u32(4)]);
    var reach_0 : f32 = cull_0.extent_0.x * scale_0;
    var rise_0 : f32 = cull_0.extent_0.y * scale_0;
    var drop_0 : f32 = cull_0.extent_0.z * scale_0;
    if(((cull_0.disc_0.z) >= 0.0f))
    {
        if(((length(vec2<f32>(_S1, _S2) - cull_0.disc_0.xy) - reach_0) > (cull_0.disc_0.z)))
        {
            return;
        }
    }
    var _S3 : vec3<f32> = position_0 + vec3<f32>(0.0f, 0.5f * (rise_0 - drop_0), 0.0f);
    var _S4 : vec3<f32> = vec3<f32>(reach_0, 0.5f * (rise_0 + drop_0), reach_0);
    var i_0 : u32 = u32(0);
    loop
    {
        if((i_0 < (cull_0.counts_0.x)))
        {
        }
        else
        {
            break;
        }
        var _S5 : vec3<f32> = cull_0.planes_0[i_0].xyz;
        if(((dot(_S5, _S3) + cull_0.planes_0[i_0].w + dot(abs(_S5), _S4)) < 0.0f))
        {
            return;
        }
        i_0 = i_0 + u32(1);
    }
    var slot_0 : u32 = atomicAdd(&(command_0[i32(1)]), u32(1));
    var part_0 : u32 = u32(1);
    loop
    {
        if((part_0 < (cull_0.counts_0.z)))
        {
        }
        else
        {
            break;
        }
        var _S6 : u32 = atomicAdd(&(command_0[part_0 * u32(5) + u32(1)]), u32(1));
        part_0 = part_0 + u32(1);
    }
    var _S7 : u32 = slot_0 * u32(6);
    var k_0 : u32 = u32(0);
    loop
    {
        if((k_0 < u32(6)))
        {
        }
        else
        {
            break;
        }
        visible_0[_S7 + k_0] = source_0[first_0 + k_0];
        k_0 = k_0 + u32(1);
    }
    return;
}

