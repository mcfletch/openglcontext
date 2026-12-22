@binding(3) @group(1) var traced_0 : texture_2d<f32>;

@binding(0) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(2) @group(1) var g_surface_0 : texture_2d<f32>;

@binding(1) @group(1) var g_normal_0 : texture_2d<f32>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Ssgi_std140_0
{
    @align(16) inverse_projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) eye_to_previous_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) params_0 : vec4<f32>,
    @align(16) sizes_0 : vec4<f32>,
    @align(16) projection_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> ssgi_0 : Ssgi_std140_0;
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
    return (_S4 - abs(code_0.yx)) * select(vec2<f32>(-1.0f), _S4, (code_0 >= vec2<f32>(0.0f)));
}

fn decode_normal_octahedral_0( code_1 : vec2<f32>) -> vec3<f32>
{
    var n_0 : vec3<f32> = vec3<f32>(code_1, 1.0f - abs(code_1.x) - abs(code_1.y));
    var _S5 : f32 = n_0.z;
    var n_1 : vec3<f32>;
    if((_S5 < 0.0f))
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
    return - view_position_0(mat4x4<f32>(ssgi_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(3)]), vec2<f32>(0.5f), depth_1).z;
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
    var sum_0 : vec4<f32>;
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((traced_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var limit_0 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1));
    var _S8 : i32 = limit_0.y;
    var pixel_3 : vec2<i32> = vec2<i32>(i32(clip_1.x), _S8 - i32(clip_1.y));
    var _S9 : vec2<i32> = vec2<i32>(i32(2));
    var source_0 : vec2<i32> = pixel_3 * _S9;
    var _S10 : vec3<i32> = vec3<i32>(flip_row_0(source_0), i32(0));
    var depth_2 : f32 = depth_at_0(source_0);
    var _S11 : bool;
    if((((textureLoad((g_surface_0), ((_S10)).xy, ((_S10)).z)).z * 255.0f) < 0.5f))
    {
        _S11 = true;
    }
    else
    {
        _S11 = (depth_2 >= 1.0f);
    }
    if(_S11)
    {
        var _S12 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S12;
    }
    var _S13 : vec3<f32> = view_normal_at_0(source_0);
    var _S14 : f32 = eye_distance_0(depth_2);
    var _S15 : vec4<f32> = vec4<f32>(0.0f);
    var _S16 : vec4<f32> = vec4<f32>(1.0e+09f);
    var _S17 : vec4<f32> = vec4<f32>(-1.0e+09f);
    var sum_1 : vec4<f32> = _S15;
    var total_0 : f32 = 0.0f;
    var low_0 : vec4<f32> = _S16;
    var high_0 : vec4<f32> = _S17;
    var dy_0 : i32 = i32(-2);
    loop
    {
        if((dy_0 <= i32(2)))
        {
        }
        else
        {
            break;
        }
        sum_0 = sum_1;
        var total_1 : f32 = total_0;
        var low_1 : vec4<f32> = low_0;
        var high_1 : vec4<f32> = high_0;
        var dx_0 : i32 = i32(-2);
        loop
        {
            if((dx_0 <= i32(2)))
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = clamp(pixel_3 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var other_0 : vec2<i32> = at_0 * _S9;
            var _S18 : vec3<i32> = vec3<i32>(flip_row_0(other_0), i32(0));
            if((((textureLoad((g_surface_0), ((_S18)).xy, ((_S18)).z)).z) < 0.0020000000949949026f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var w_0 : f32 = exp(- f32(dx_0 * dx_0 + dy_0 * dy_0) / 3.9199998378753662f) * exp(- abs(eye_distance_0(depth_at_0(other_0)) - _S14) / (0.029999999329447746f * _S14 + 0.019999999552965164f)) * pow(max(dot(_S13, view_normal_at_0(other_0)), 0.0f), 8.0f) + 9.99999997475242708e-07f;
            var _S19 : vec3<i32> = vec3<i32>(at_0.x, _S8 - at_0.y, i32(0));
            var ray_0 : vec4<f32> = (textureLoad((traced_0), ((_S19)).xy, ((_S19)).z));
            var _S20 : vec4<f32> = sum_0 + vec4<f32>(w_0) * ray_0;
            var _S21 : f32 = total_1 + w_0;
            if(((abs(dx_0)) <= i32(1)))
            {
                _S11 = ((abs(dy_0)) <= i32(1));
            }
            else
            {
                _S11 = false;
            }
            var low_2 : vec4<f32>;
            var high_2 : vec4<f32>;
            if(_S11)
            {
                var _S22 : vec4<f32> = max(high_1, ray_0);
                low_2 = min(low_1, ray_0);
                high_2 = _S22;
            }
            else
            {
                low_2 = low_1;
                high_2 = high_1;
            }
            sum_0 = _S20;
            total_1 = _S21;
            low_1 = low_2;
            high_1 = high_2;
            dx_0 = dx_0 + i32(1);
        }
        var _S23 : i32 = dy_0 + i32(1);
        sum_1 = sum_0;
        total_0 = total_1;
        low_0 = low_1;
        high_0 = high_1;
        dy_0 = _S23;
    }
    if((total_0 > 9.9999997473787516e-06f))
    {
        sum_0 = sum_1 / vec4<f32>(total_0);
    }
    else
    {
        sum_0 = _S15;
    }
    var _S24 : vec2<f32> = vec2<f32>(0.5f);
    var before_0 : vec4<f32> = (((vec4<f32>(view_position_0(mat4x4<f32>(ssgi_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (vec2<f32>(source_0) + _S24) * ssgi_0.sizes_0.xy, depth_2), 1.0f)) * (mat4x4<f32>(ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(3)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(3)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(3)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(3)]))));
    var _S25 : f32 = before_0.w;
    var previous_uv_0 : vec2<f32> = before_0.xy / vec2<f32>(_S25) * _S24 + _S24;
    if(((ssgi_0.params_0.z) > 0.5f))
    {
        _S11 = (_S25 > 0.0f);
    }
    else
    {
        _S11 = false;
    }
    if(_S11)
    {
        _S11 = (all(((previous_uv_0 >= vec2<f32>(0.0f)))));
    }
    else
    {
        _S11 = false;
    }
    if(_S11)
    {
        _S11 = (all(((previous_uv_0 <= vec2<f32>(1.0f)))));
    }
    else
    {
        _S11 = false;
    }
    if(_S11)
    {
        var slack_0 : vec4<f32> = vec4<f32>(0.5f) * (high_0 - low_0) + vec4<f32>(0.019999999552965164f);
        sum_0 = mix(clamp((textureSampleLevel((previous_0), (linear_sampler_0), (vec2<f32>(previous_uv_0.x, 1.0f - previous_uv_0.y)), (0.0f))), low_0 - slack_0, high_0 + slack_0), sum_0, vec4<f32>(ssgi_0.params_0.w));
    }
    var _S26 : pixelOutput_0 = pixelOutput_0( sum_0 );
    return _S26;
}

