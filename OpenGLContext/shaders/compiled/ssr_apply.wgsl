@binding(0) @group(1) var scene_0 : texture_2d<f32>;

@binding(1) @group(1) var g_surface_0 : texture_2d<f32>;

@binding(2) @group(1) var g_specular_0 : texture_2d<f32>;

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
    @align(16) traced_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> ssr_0 : Ssr_std140_0;
@binding(5) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(6) @group(1) var g_normal_0 : texture_2d<f32>;

@binding(4) @group(1) var reflection_0 : texture_2d<f32>;

@binding(3) @group(1) var g_weight_0 : texture_2d<f32>;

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

struct Applied_0
{
    @location(0) colour_0 : vec4<f32>,
    @location(1) specular_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_2 : vec2<f32>,
};

@fragment
fn apply_fragment( _S7 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> Applied_0
{
    var untraced_0 : f32;
    var _S8 : vec2<i32> = vec2<i32>(clip_1.xy);
    var _S9 : vec3<i32> = vec3<i32>(_S8, i32(0));
    var colour_1 : vec4<f32> = (textureLoad((scene_0), ((_S9)).xy, ((_S9)).z));
    var surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S9)).xy, ((_S9)).z));
    var specular_1 : vec3<f32> = (textureLoad((g_specular_0), ((_S9)).xy, ((_S9)).z)).xyz;
    var kind_0 : f32 = surface_0.z * 255.0f;
    var applied_0 : Applied_0;
    var _S10 : bool;
    if(kind_0 < 0.5f)
    {
        _S10 = true;
    }
    else
    {
        _S10 = kind_0 > 4.5f;
    }
    if(_S10)
    {
        applied_0.colour_0 = colour_1;
        applied_0.specular_0 = vec4<f32>(specular_1, 1.0f);
        return applied_0;
    }
    var _S11 : f32 = surface_0.x;
    var fade_0 : f32 = 1.0f - smoothstep(0.80000001192092896f * ssr_0.params_0.x, ssr_0.params_0.x, _S11);
    var pixel_3 : vec2<i32> = flip_row_0(_S8);
    var depth_2 : f32 = depth_at_0(pixel_3);
    var _S12 : vec3<f32> = view_normal_at_0(pixel_3);
    var _S13 : f32 = eye_distance_0(depth_2);
    var _S14 : vec2<f32> = vec2<f32>(pixel_3);
    var _S15 : vec2<f32> = vec2<f32>(0.5f);
    var _S16 : vec3<f32> = view_position_0(mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (_S14 + _S15) * ssr_0.sizes_0.xy, depth_2);
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((reflection_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var _S17 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1));
    var half_position_0 : vec2<f32> = _S14 * _S15;
    var _S18 : vec2<i32> = vec2<i32>(floor(half_position_0));
    var _S19 : vec2<f32> = half_position_0 - vec2<f32>(_S18);
    var found_0 : vec4<f32> = vec4<f32>(0.0f);
    var total_0 : f32 = 0.0f;
    var dy_0 : i32 = i32(0);
    for(;;)
    {
        if(dy_0 < i32(2))
        {
        }
        else
        {
            break;
        }
        var dx_0 : i32 = i32(0);
        for(;;)
        {
            if(dx_0 < i32(2))
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = clamp(_S18 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), _S17);
            var other_0 : vec2<i32> = at_0 * vec2<i32>(i32(2));
            if(dx_0 == i32(0))
            {
                untraced_0 = 1.0f - _S19.x;
            }
            else
            {
                untraced_0 = _S19.x;
            }
            var _S20 : f32;
            if(dy_0 == i32(0))
            {
                _S20 = 1.0f - _S19.y;
            }
            else
            {
                _S20 = _S19.y;
            }
            var _S21 : vec3<i32> = vec3<i32>(flip_row_0(other_0), i32(0));
            var w_0 : f32 = untraced_0 * _S20 * exp(- abs(dot(view_position_0(mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (vec2<f32>(other_0) + _S15) * ssr_0.sizes_0.xy, depth_at_0(other_0)) - _S16, _S12)) / (0.00999999977648258f * _S13 + 0.00999999977648258f)) * exp(- abs((textureLoad((g_surface_0), ((_S21)).xy, ((_S21)).z)).x - _S11) * 8.0f) * pow(max(dot(_S12, view_normal_at_0(other_0)), 0.0f), 16.0f) + 0.00000999999974738f;
            var _S22 : vec3<i32> = vec3<i32>(at_0.x, _S17.y - at_0.y, i32(0));
            var _S23 : vec4<f32> = found_0 + vec4<f32>(w_0) * (textureLoad((reflection_0), ((_S22)).xy, ((_S22)).z));
            var _S24 : f32 = total_0 + w_0;
            var _S25 : i32 = dx_0 + i32(1);
            found_0 = _S23;
            total_0 = _S24;
            dx_0 = _S25;
        }
        dy_0 = dy_0 + i32(1);
    }
    var found_1 : vec4<f32> = found_0 / vec4<f32>(total_0);
    var coverage_0 : f32 = clamp(found_1.w, 0.0f, 1.0f) * fade_0;
    applied_0.colour_0 = vec4<f32>(max(colour_1.xyz - vec3<f32>(coverage_0) * specular_1 + found_1.xyz * vec3<f32>(fade_0) * (textureLoad((g_weight_0), ((_S9)).xy, ((_S9)).z)).xyz, vec3<f32>(0.0f)), colour_1.w);
    if((ssr_0.traced_0.x) > 0.5f)
    {
        untraced_0 = 1.0f - fade_0;
    }
    else
    {
        untraced_0 = 1.0f - coverage_0;
    }
    applied_0.specular_0 = vec4<f32>(vec3<f32>(untraced_0) * specular_1, 1.0f);
    return applied_0;
}

