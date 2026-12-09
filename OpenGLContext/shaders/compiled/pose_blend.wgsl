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
@binding(8) @group(0) var<storage, read> figure_layers_0 : array<vec4<i32>>;

@binding(2) @group(0) var<storage, read> rest_0 : array<vec4<f32>>;

@binding(9) @group(0) var<storage, read> layers_0 : array<vec4<f32>>;

@binding(10) @group(0) var<storage, read> mask_words_0 : array<u32>;

@binding(7) @group(0) var<storage, read> tracks_0 : array<vec4<f32>>;

@binding(3) @group(0) var<storage, read> channel_of_0 : array<i32>;

@binding(4) @group(0) var<storage, read> channels_0 : array<vec4<i32>>;

@binding(5) @group(0) var<storage, read> key_times_0 : array<f32>;

@binding(6) @group(0) var<storage, read> key_values_0 : array<vec4<f32>>;

@binding(1) @group(0) var<storage, read_write> pose_0 : array<vec4<f32>>;

fn rsqrt_0( x_0 : f32) -> f32
{
    return 1.0f / sqrt(x_0);
}

fn moves_this_joint_0( mask_0 : i32,  slot_0 : i32) -> bool
{
    if(mask_0 < i32(0))
    {
        return true;
    }
    return ((mask_words_0[u32(mask_0 * skeleton_0.mask_stride_0 + ((slot_0 >> (u32(5)))))] & (((u32(1) << (u32((slot_0 & (i32(31)))))))))) != u32(0);
}

struct Segment_0
{
     index_0 : i32,
     fraction_0 : f32,
};

fn Segment_x24init_0( index_1 : i32,  fraction_1 : f32) -> Segment_0
{
    var _S1 : Segment_0;
    _S1.index_0 = index_1;
    _S1.fraction_0 = fraction_1;
    return _S1;
}

fn segment_of_0( first_0 : i32,  count_0 : i32,  t_0 : f32) -> Segment_0
{
    var found_0 : Segment_0 = Segment_x24init_0(i32(0), 0.0f);
    var _S2 : bool;
    if(count_0 < i32(2))
    {
        _S2 = true;
    }
    else
    {
        _S2 = t_0 <= key_times_0[first_0];
    }
    if(_S2)
    {
        return found_0;
    }
    if(t_0 >= key_times_0[first_0 + count_0 - i32(1)])
    {
        found_0.index_0 = count_0 - i32(1);
        return found_0;
    }
    var _S3 : i32 = count_0 - i32(1);
    var low_0 : i32 = i32(0);
    var high_0 : i32 = _S3;
    for(;;)
    {
        if((low_0 + i32(1)) < high_0)
        {
        }
        else
        {
            break;
        }
        var mid_0 : i32 = (low_0 + high_0) / i32(2);
        if(key_times_0[first_0 + mid_0] <= t_0)
        {
            low_0 = mid_0;
        }
        else
        {
            high_0 = mid_0;
        }
    }
    found_0.index_0 = low_0;
    var _S4 : i32 = first_0 + low_0;
    var span_0 : f32 = key_times_0[_S4 + i32(1)] - key_times_0[_S4];
    if(span_0 > 0.0f)
    {
        found_0.fraction_0 = (t_0 - key_times_0[_S4]) / span_0;
    }
    return found_0;
}

fn normalize_rotation_0( q_0 : vec4<f32>) -> vec4<f32>
{
    var n_0 : f32 = dot(q_0, q_0);
    if(n_0 > 0.0f)
    {
        return q_0 * vec4<f32>(rsqrt_0(n_0));
    }
    return vec4<f32>(0.0f, 0.0f, 0.0f, 1.0f);
}

fn key_value_0( channel_0 : i32,  interpolation_0 : i32,  key_0 : i32) -> vec4<f32>
{
    var entry_0 : vec4<i32> = channels_0[channel_0];
    var offset_0 : i32;
    if(interpolation_0 == i32(2))
    {
        offset_0 = i32(3) * key_0 + i32(1);
    }
    else
    {
        offset_0 = key_0;
    }
    return key_values_0[entry_0.z + offset_0];
}

fn slerp_rotation_0( start_0 : vec4<f32>,  finish_0 : vec4<f32>,  u_0 : f32) -> vec4<f32>
{
    var a_0 : vec4<f32> = normalize_rotation_0(start_0);
    var b_0 : vec4<f32> = normalize_rotation_0(finish_0);
    var d_0 : f32 = dot(a_0, b_0);
    var d_1 : f32;
    var b_1 : vec4<f32>;
    if(d_0 < 0.0f)
    {
        var _S5 : vec4<f32> = (vec4<f32>(0) - (b_0));
        d_1 = - d_0;
        b_1 = _S5;
    }
    else
    {
        d_1 = d_0;
        b_1 = b_0;
    }
    if(d_1 > 0.99949997663497925f)
    {
        return normalize_rotation_0(a_0 + vec4<f32>(u_0) * (b_1 - a_0));
    }
    var theta0_0 : f32 = acos(clamp(d_1, -1.0f, 1.0f));
    var sin0_0 : f32 = sin(theta0_0);
    var theta_0 : f32 = theta0_0 * u_0;
    return normalize_rotation_0(a_0 * vec4<f32>((sin(theta0_0 - theta_0) / sin0_0)) + b_1 * vec4<f32>((sin(theta_0) / sin0_0)));
}

fn sample_channel_0( channel_1 : i32,  t_1 : f32,  is_rotation_0 : bool) -> vec4<f32>
{
    var entry_1 : vec4<i32> = channels_0[channel_1];
    var count_1 : i32 = entry_1.x;
    var interpolation_1 : i32 = entry_1.w;
    if(count_1 <= i32(0))
    {
        return vec4<f32>(0.0f);
    }
    var _S6 : i32 = entry_1.y;
    var found_1 : Segment_0 = segment_of_0(_S6, count_1, t_1);
    var _S7 : bool;
    if(interpolation_1 == i32(2))
    {
        if(count_1 == i32(1))
        {
            _S7 = true;
        }
        else
        {
            _S7 = t_1 <= key_times_0[_S6];
        }
        if(_S7)
        {
            return key_values_0[entry_1.z + i32(1)];
        }
        if(t_1 >= key_times_0[_S6 + count_1 - i32(1)])
        {
            return key_values_0[entry_1.z + i32(3) * (count_1 - i32(1)) + i32(1)];
        }
        var _S8 : i32 = min(found_1.index_0 + i32(1), count_1 - i32(1));
        var span_1 : f32 = key_times_0[_S6 + _S8] - key_times_0[_S6 + found_1.index_0];
        var _S9 : i32 = entry_1.z;
        var _S10 : i32 = _S9 + i32(3) * found_1.index_0;
        var _S11 : i32 = _S9 + i32(3) * _S8;
        var u_1 : f32 = found_1.fraction_0;
        var u2_0 : f32 = u_1 * u_1;
        var u3_0 : f32 = u2_0 * found_1.fraction_0;
        var _S12 : f32 = 3.0f * u2_0;
        var curve_0 : vec4<f32> = vec4<f32>((2.0f * u3_0 - _S12 + 1.0f)) * key_values_0[_S10 + i32(1)] + vec4<f32>(((u3_0 - 2.0f * u2_0 + found_1.fraction_0) * span_1)) * key_values_0[_S10 + i32(2)] + vec4<f32>((-2.0f * u3_0 + _S12)) * key_values_0[_S11 + i32(1)] + vec4<f32>(((u3_0 - u2_0) * span_1)) * key_values_0[_S11];
        if(is_rotation_0)
        {
            return normalize_rotation_0(curve_0);
        }
        return curve_0;
    }
    if(count_1 == i32(1))
    {
        _S7 = true;
    }
    else
    {
        _S7 = (found_1.fraction_0) == 0.0f;
    }
    if(_S7)
    {
        _S7 = true;
    }
    else
    {
        _S7 = interpolation_1 == i32(0);
    }
    if(_S7)
    {
        return key_value_0(channel_1, interpolation_1, found_1.index_0);
    }
    var a_1 : vec4<f32> = key_value_0(channel_1, interpolation_1, found_1.index_0);
    var b_2 : vec4<f32> = key_value_0(channel_1, interpolation_1, min(found_1.index_0 + i32(1), count_1 - i32(1)));
    if(is_rotation_0)
    {
        return slerp_rotation_0(a_1, b_2, found_1.fraction_0);
    }
    return a_1 + (b_2 - a_1) * vec4<f32>(found_1.fraction_0);
}

@compute
@workgroup_size(64, 1, 1)
fn blend_pose(@builtin(global_invocation_id) id_0 : vec3<u32>)
{
    var path_0 : i32;
    var index_2 : i32 = i32(id_0.x);
    if(index_2 >= (skeleton_0.figures_0 * skeleton_0.joints_per_figure_0))
    {
        return;
    }
    var figure_0 : i32 = index_2 / skeleton_0.joints_per_figure_0;
    var slot_1 : i32 = index_2 - figure_0 * skeleton_0.joints_per_figure_0;
    var stack_0 : vec4<i32> = figure_layers_0[figure_0];
    var _S13 : u32 = u32((stack_0.z + slot_1) * i32(3));
    var value_0 : array<vec4<f32>, i32(3)>;
    var path_1 : i32 = i32(0);
    for(;;)
    {
        if(path_1 < i32(3))
        {
        }
        else
        {
            break;
        }
        value_0[path_1] = rest_0[_S13 + u32(path_1)];
        path_1 = path_1 + i32(1);
    }
    var layer_at_0 : i32 = i32(0);
    for(;;)
    {
        if(layer_at_0 < (stack_0.y))
        {
        }
        else
        {
            break;
        }
        var layer_0 : vec4<f32> = layers_0[stack_0.x + layer_at_0];
        if(!moves_this_joint_0(i32(layer_0.z), slot_1))
        {
            layer_at_0 = layer_at_0 + i32(1);
            continue;
        }
        var blended_0 : array<vec4<f32>, i32(3)>;
        var total_0 : array<f32, i32(3)>;
        var touched_0 : array<bool, i32(3)>;
        path_1 = i32(0);
        for(;;)
        {
            if(path_1 < i32(3))
            {
            }
            else
            {
                break;
            }
            blended_0[path_1] = vec4<f32>(0.0f);
            total_0[path_1] = 0.0f;
            touched_0[path_1] = false;
            path_1 = path_1 + i32(1);
        }
        var _S14 : i32 = i32(layer_0.x);
        var _S15 : i32 = i32(layer_0.y);
        var k_0 : i32 = i32(0);
        for(;;)
        {
            if(k_0 < _S15)
            {
            }
            else
            {
                break;
            }
            var played_0 : vec4<f32> = tracks_0[_S14 + k_0];
            var _S16 : i32 = i32(played_0.x);
            var _S17 : f32 = played_0.y;
            var weight_0 : f32 = played_0.z;
            if(weight_0 <= 0.0f)
            {
                k_0 = k_0 + i32(1);
                continue;
            }
            path_0 = i32(0);
            for(;;)
            {
                if(path_0 < i32(3))
                {
                }
                else
                {
                    break;
                }
                var channel_2 : i32 = channel_of_0[(_S16 * skeleton_0.joints_per_figure_0 + slot_1) * i32(3) + path_0];
                if(channel_2 < i32(0))
                {
                    path_0 = path_0 + i32(1);
                    continue;
                }
                var is_rotation_1 : bool = path_0 == i32(1);
                var sampled_0 : vec4<f32> = sample_channel_0(channel_2, _S17, is_rotation_1);
                if(!touched_0[path_0])
                {
                    blended_0[path_0] = sampled_0;
                }
                else
                {
                    var fraction_2 : f32 = weight_0 / (total_0[path_0] + weight_0);
                    if(is_rotation_1)
                    {
                        blended_0[path_0] = slerp_rotation_0(blended_0[path_0], sampled_0, fraction_2);
                    }
                    else
                    {
                        blended_0[path_0] = blended_0[path_0] + (sampled_0 - blended_0[path_0]) * vec4<f32>(fraction_2);
                    }
                }
                total_0[path_0] = total_0[path_0] + weight_0;
                touched_0[path_0] = true;
                path_0 = path_0 + i32(1);
            }
            k_0 = k_0 + i32(1);
        }
        path_0 = i32(0);
        for(;;)
        {
            if(path_0 < i32(3))
            {
            }
            else
            {
                break;
            }
            if(!touched_0[path_0])
            {
                path_0 = path_0 + i32(1);
                continue;
            }
            var strength_0 : f32 = layer_0.w * min(1.0f, total_0[path_0]);
            if(strength_0 >= 1.0f)
            {
                value_0[path_0] = blended_0[path_0];
            }
            else
            {
                if(path_0 == i32(1))
                {
                    value_0[path_0] = slerp_rotation_0(value_0[path_0], blended_0[path_0], strength_0);
                }
                else
                {
                    value_0[path_0] = value_0[path_0] + (blended_0[path_0] - value_0[path_0]) * vec4<f32>(strength_0);
                }
            }
            path_0 = path_0 + i32(1);
        }
        layer_at_0 = layer_at_0 + i32(1);
    }
    var _S18 : u32 = u32(index_2 * i32(3));
    path_1 = i32(0);
    for(;;)
    {
        if(path_1 < i32(3))
        {
        }
        else
        {
            break;
        }
        pose_0[_S18 + u32(path_1)] = value_0[path_1];
        path_1 = path_1 + i32(1);
    }
    return;
}

