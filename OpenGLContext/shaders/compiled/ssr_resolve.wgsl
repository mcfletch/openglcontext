@binding(3) @group(1) var traced_0 : texture_2d<f32>;

@binding(0) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(2) @group(1) var g_surface_0 : texture_2d<f32>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Ssr_std140_0
{
    @align(16) inverse_projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) eye_to_previous_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) params_0 : vec4<f32>,
    @align(16) sizes_0 : vec4<f32>,
    @align(16) history_0 : vec4<f32>,
    @align(16) traced_1 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> ssr_0 : Ssr_std140_0;
@binding(1) @group(1) var g_normal_0 : texture_2d<f32>;

@binding(4) @group(1) var previous_0 : texture_2d<f32>;

@binding(5) @group(1) var linear_sampler_0 : sampler;

struct Screen_0
{
    @builtin(position) clip_0 : vec4<f32>,
    @location(0) uv_0 : vec2<f32>,
};

@vertex
fn screen_vertex(@builtin(vertex_index) index_0 : u32) -> Screen_0
{
    var _S1 : f32 = f32((((index_0 << (u32(1)))) & (u32(2))));
    var _S2 : f32 = f32((index_0 & (u32(2))));
    var p_0 : vec2<f32> = vec2<f32>(_S1, _S2);
    var result_0 : Screen_0;
    result_0.uv_0 = vec2<f32>(_S1, 1.0f - _S2);
    result_0.clip_0 = vec4<f32>(p_0 * vec2<f32>(2.0f) - vec2<f32>(1.0f), 0.0f, 1.0f);
    return result_0;
}

fn depth_size_0() -> vec2<i32>
{
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((scene_depth_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    return vec2<i32>(i32(width_0), i32(height_0));
}

fn flip_row_0( pixel_0 : vec2<i32>) -> vec2<i32>
{
    return vec2<i32>(pixel_0.x, depth_size_0().y - i32(1) - pixel_0.y);
}

fn depth_at_0( pixel_1 : vec2<i32>) -> f32
{
    var _S3 : vec3<i32> = vec3<i32>(flip_row_0(pixel_1), i32(0));
    return (textureLoad((scene_depth_0), ((_S3)).xy, ((_S3)).z));
}

fn octahedral_fold_0( code_0 : vec2<f32>) -> vec2<f32>
{
    var _S4 : vec2<f32> = vec2<f32>(1.0f);
    return (_S4 - abs(code_0.yx)) * select(vec2<f32>(-1.0f), _S4, code_0 >= vec2<f32>(0.0f));
}

fn decode_normal_octahedral_0( code_1 : vec2<f32>) -> vec3<f32>
{
    var n_0 : vec3<f32> = vec3<f32>(code_1, 1.0f - abs(code_1.x) - abs(code_1.y));
    var _S5 : f32 = n_0.z;
    var n_1 : vec3<f32>;
    if(_S5 < 0.0f)
    {
        n_1 = vec3<f32>(octahedral_fold_0(n_0.xy), _S5);
    }
    else
    {
        n_1 = n_0;
    }
    return normalize(n_1);
}

fn view_normal_at_0( pixel_2 : vec2<i32>) -> vec3<f32>
{
    var _S6 : vec3<i32> = vec3<i32>(flip_row_0(pixel_2), i32(0));
    return decode_normal_octahedral_0((textureLoad((g_normal_0), ((_S6)).xy, ((_S6)).z)).xy);
}

fn view_position_0( inverse_projection_1 : mat4x4<f32>,  uv_1 : vec2<f32>,  depth_0 : f32) -> vec3<f32>
{
    var p_1 : vec4<f32> = (((vec4<f32>(uv_1 * vec2<f32>(2.0f) - vec2<f32>(1.0f), depth_0 * 2.0f - 1.0f, 1.0f)) * (inverse_projection_1)));
    return p_1.xyz / vec3<f32>(p_1.w);
}

fn eye_distance_0( depth_1 : f32) -> f32
{
    return - view_position_0(mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]), vec2<f32>(0.5f), depth_1).z;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_2 : vec2<f32>,
};

@fragment
fn resolve_fragment( _S7 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var dx_0 : i32;
    var mean_luminance_0 : f32;
    var valid_0 : f32;
    var sum_0 : vec4<f32>;
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((traced_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var limit_0 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1));
    var _S8 : i32 = i32(clip_1.x);
    var _S9 : i32 = limit_0.y;
    var _S10 : i32 = _S9 - i32(clip_1.y);
    var pixel_3 : vec2<i32> = vec2<i32>(_S8, _S10);
    var _S11 : vec2<i32> = vec2<i32>(i32(2));
    var source_0 : vec2<i32> = pixel_3 * _S11;
    var _S12 : vec3<i32> = vec3<i32>(flip_row_0(source_0), i32(0));
    var surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S12)).xy, ((_S12)).z));
    var kind_0 : f32 = surface_0.z * 255.0f;
    var depth_2 : f32 = depth_at_0(source_0);
    var _S13 : bool;
    if(kind_0 < 0.5f)
    {
        _S13 = true;
    }
    else
    {
        _S13 = kind_0 > 4.5f;
    }
    if(_S13)
    {
        _S13 = true;
    }
    else
    {
        _S13 = depth_2 >= 1.0f;
    }
    if(_S13)
    {
        _S13 = true;
    }
    else
    {
        _S13 = (surface_0.x) > (ssr_0.params_0.x);
    }
    if(_S13)
    {
        var _S14 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S14;
    }
    var _S15 : vec3<f32> = view_normal_at_0(source_0);
    var _S16 : f32 = eye_distance_0(depth_2);
    var roughness_0 : f32 = surface_0.x;
    if((ssr_0.traced_1.y) < 0.5f)
    {
        var _S17 : vec3<i32> = vec3<i32>(_S8, _S9 - _S10, i32(0));
        var _S18 : pixelOutput_0 = pixelOutput_0( (textureLoad((traced_0), ((_S17)).xy, ((_S17)).z)) );
        return _S18;
    }
    var rough_share_0 : f32 = clamp(roughness_0 / max(ssr_0.params_0.x, 0.00100000004749745f), 0.0f, 1.0f);
    var _S19 : f32 = mix(0.60000002384185791f, 2.20000004768371582f, rough_share_0);
    var reach_0 : i32;
    if(rough_share_0 < 0.25f)
    {
        reach_0 = i32(1);
    }
    else
    {
        reach_0 = i32(2);
    }
    if(rough_share_0 > 0.34999999403953552f)
    {
        reach_0 = i32(3);
    }
    var _S20 : i32 = - reach_0;
    var dy_0 : i32 = _S20;
    var mean_luminance_1 : f32 = 0.0f;
    var valid_1 : f32 = 0.0f;
    for(;;)
    {
        if(dy_0 <= reach_0)
        {
        }
        else
        {
            break;
        }
        dx_0 = _S20;
        mean_luminance_0 = mean_luminance_1;
        valid_0 = valid_1;
        for(;;)
        {
            if(dx_0 <= reach_0)
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = clamp(pixel_3 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var _S21 : vec3<i32> = vec3<i32>(flip_row_0(at_0 * _S11), i32(0));
            if(((textureLoad((g_surface_0), ((_S21)).xy, ((_S21)).z)).z) < 0.0020000000949949f)
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var _S22 : vec3<i32> = vec3<i32>(at_0.x, _S9 - at_0.y, i32(0));
            var valid_2 : f32 = valid_0 + 1.0f;
            mean_luminance_0 = mean_luminance_0 + dot((textureLoad((traced_0), ((_S22)).xy, ((_S22)).z)).xyz, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f));
            valid_0 = valid_2;
            dx_0 = dx_0 + i32(1);
        }
        dy_0 = dy_0 + i32(1);
        mean_luminance_1 = mean_luminance_0;
        valid_1 = valid_0;
    }
    var _S23 : f32 = mean_luminance_1 / max(valid_1, 1.0f);
    var _S24 : vec4<f32> = vec4<f32>(0.0f);
    var sum_1 : vec4<f32> = _S24;
    mean_luminance_0 = 0.0f;
    dy_0 = _S20;
    var mean_0 : vec4<f32> = _S24;
    var moment_0 : vec4<f32> = _S24;
    valid_0 = 0.0f;
    for(;;)
    {
        if(dy_0 <= reach_0)
        {
        }
        else
        {
            break;
        }
        sum_0 = sum_1;
        var total_0 : f32 = mean_luminance_0;
        dx_0 = _S20;
        var mean_1 : vec4<f32> = mean_0;
        var moment_1 : vec4<f32> = moment_0;
        var near_0 : f32 = valid_0;
        for(;;)
        {
            if(dx_0 <= reach_0)
            {
            }
            else
            {
                break;
            }
            var at_1 : vec2<i32> = clamp(pixel_3 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var other_0 : vec2<i32> = at_1 * _S11;
            var _S25 : vec3<i32> = vec3<i32>(flip_row_0(other_0), i32(0));
            var other_surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S25)).xy, ((_S25)).z));
            if((other_surface_0.z) < 0.0020000000949949f)
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var _S26 : vec3<i32> = vec3<i32>(at_1.x, _S9 - at_1.y, i32(0));
            var ray_0 : vec4<f32> = (textureLoad((traced_0), ((_S26)).xy, ((_S26)).z));
            var brightness_0 : f32 = dot(ray_0.xyz, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f));
            var held_0 : f32 = 2.0f * _S23 + 0.02999999932944775f;
            var w_0 : f32 = (exp(- f32(dx_0 * dx_0 + dy_0 * dy_0) / (2.0f * _S19 * _S19)) * exp(- abs(eye_distance_0(depth_at_0(other_0)) - _S16) / (0.02999999932944775f * _S16 + 0.01999999955296516f)) * pow(max(dot(_S15, view_normal_at_0(other_0)), 0.0f), 8.0f) * exp(- abs(other_surface_0.x - roughness_0) * 8.0f) + 9.99999997475242708e-07f) / (1.0f + brightness_0 * brightness_0 / (held_0 * held_0));
            var _S27 : vec4<f32> = sum_0 + vec4<f32>(w_0) * ray_0;
            var _S28 : f32 = total_0 + w_0;
            if((abs(dx_0)) <= i32(1))
            {
                _S13 = (abs(dy_0)) <= i32(1);
            }
            else
            {
                _S13 = false;
            }
            var near_1 : f32;
            var mean_2 : vec4<f32>;
            var moment_2 : vec4<f32>;
            if(_S13)
            {
                var moment_3 : vec4<f32> = moment_1 + ray_0 * ray_0;
                var near_2 : f32 = near_0 + 1.0f;
                mean_2 = mean_1 + ray_0;
                moment_2 = moment_3;
                near_1 = near_2;
            }
            else
            {
                mean_2 = mean_1;
                moment_2 = moment_1;
                near_1 = near_0;
            }
            sum_0 = _S27;
            total_0 = _S28;
            mean_1 = mean_2;
            moment_1 = moment_2;
            near_0 = near_1;
            dx_0 = dx_0 + i32(1);
        }
        var _S29 : i32 = dy_0 + i32(1);
        sum_1 = sum_0;
        mean_luminance_0 = total_0;
        dy_0 = _S29;
        mean_0 = mean_1;
        moment_0 = moment_1;
        valid_0 = near_0;
    }
    if(mean_luminance_0 > 0.00000999999974738f)
    {
        sum_0 = sum_1 / vec4<f32>(mean_luminance_0);
    }
    else
    {
        sum_0 = _S24;
    }
    var _S30 : vec4<f32> = vec4<f32>(max(valid_0, 1.0f));
    var mean_3 : vec4<f32> = mean_0 / _S30;
    var _S31 : vec2<f32> = vec2<f32>(0.5f);
    var before_0 : vec4<f32> = (((vec4<f32>(view_position_0(mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (vec2<f32>(source_0) + _S31) * ssr_0.sizes_0.xy, depth_2), 1.0f)) * (mat4x4<f32>(ssr_0.eye_to_previous_0.data_0[i32(0)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(3)]))));
    var _S32 : f32 = before_0.w;
    var previous_uv_0 : vec2<f32> = before_0.xy / vec2<f32>(_S32) * _S31 + _S31;
    if((ssr_0.history_0.x) > 0.5f)
    {
        _S13 = _S32 > 0.0f;
    }
    else
    {
        _S13 = false;
    }
    if(_S13)
    {
        _S13 = (all((previous_uv_0 >= vec2<f32>(0.0f))));
    }
    else
    {
        _S13 = false;
    }
    if(_S13)
    {
        _S13 = (all((previous_uv_0 <= vec2<f32>(1.0f))));
    }
    else
    {
        _S13 = false;
    }
    if(_S13)
    {
        var spread_0 : vec4<f32> = vec4<f32>(1.5f) * sqrt(max(moment_0 / _S30 - mean_3 * mean_3, _S24)) + vec4<f32>(0.01999999955296516f);
        sum_0 = mix(clamp((textureSampleLevel((previous_0), (linear_sampler_0), (vec2<f32>(previous_uv_0.x, 1.0f - previous_uv_0.y)), (0.0f))), mean_3 - spread_0, mean_3 + spread_0), sum_0, vec4<f32>(ssr_0.history_0.w));
    }
    var _S33 : pixelOutput_0 = pixelOutput_0( sum_0 );
    return _S33;
}

