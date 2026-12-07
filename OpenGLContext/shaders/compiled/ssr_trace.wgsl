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
    @align(16) traced_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> ssr_0 : Ssr_std140_0;
@binding(1) @group(1) var g_normal_0 : texture_2d<f32>;

@binding(3) @group(1) var pyramid_0 : texture_2d<f32>;

@binding(5) @group(1) var previous_depth_0 : texture_2d<f32>;

@binding(4) @group(1) var previous_colour_0 : texture_2d<f32>;

@binding(6) @group(1) var linear_sampler_0 : sampler;

fn rsqrt_0( x_0 : f32) -> f32
{
    return 1.0f / sqrt(x_0);
}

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

fn gradient_noise_0( p_2 : vec2<f32>) -> f32
{
    return fract(52.98291778564453125f * fract(dot(p_2, vec2<f32>(0.06711056083440781f, 0.00583714991807938f))));
}

fn low_discrepancy_sample_0( at_0 : vec2<f32>,  frame_0 : f32) -> vec2<f32>
{
    return fract(vec2<f32>(gradient_noise_0(at_0), gradient_noise_0(at_0.yx * vec2<f32>(1.70000004768371582f) + vec2<f32>(3.0f))) + vec2<f32>(0.75487768650054932f, 0.56984031200408936f) * vec2<f32>(frame_0));
}

fn sample_visible_normal_0( view_0 : vec3<f32>,  alpha_0 : f32,  u_0 : vec2<f32>) -> vec3<f32>
{
    var h_0 : vec3<f32> = normalize(vec3<f32>(alpha_0 * view_0.x, alpha_0 * view_0.y, view_0.z));
    var _S7 : f32 = h_0.x;
    var _S8 : f32 = h_0.y;
    var lensq_0 : f32 = _S7 * _S7 + _S8 * _S8;
    const _S9 : vec3<f32> = vec3<f32>(1.0f, 0.0f, 0.0f);
    var t1_0 : vec3<f32>;
    if(lensq_0 > 0.0f)
    {
        t1_0 = vec3<f32>(- _S8, _S7, 0.0f) * vec3<f32>(rsqrt_0(lensq_0));
    }
    else
    {
        t1_0 = _S9;
    }
    var r_0 : f32 = sqrt(u_0.x);
    var phi_0 : f32 = 6.28318548202514648f * u_0.y;
    var a_0 : f32 = r_0 * cos(phi_0);
    var s_0 : f32 = 0.5f * (1.0f + h_0.z);
    var _S10 : f32 = 1.0f - a_0 * a_0;
    var b_0 : f32 = (1.0f - s_0) * sqrt(max(_S10, 0.0f)) + s_0 * (r_0 * sin(phi_0));
    var n_2 : vec3<f32> = vec3<f32>(a_0) * t1_0 + vec3<f32>(b_0) * cross(h_0, t1_0) + vec3<f32>(sqrt(max(_S10 - b_0 * b_0, 0.0f))) * h_0;
    return normalize(vec3<f32>(alpha_0 * n_2.x, alpha_0 * n_2.y, max(0.0f, n_2.z)));
}

fn sample_reflection_0( incident_0 : vec3<f32>,  n_3 : vec3<f32>,  roughness_0 : f32,  at_1 : vec2<f32>,  noise_0 : f32) -> vec3<f32>
{
    const _S11 : vec3<f32> = vec3<f32>(1.0f, 0.0f, 0.0f);
    var up_0 : vec3<f32>;
    if((abs(n_3.z)) < 0.99000000953674316f)
    {
        up_0 = vec3<f32>(0.0f, 0.0f, 1.0f);
    }
    else
    {
        up_0 = _S11;
    }
    var tangent_0 : vec3<f32> = normalize(cross(up_0, n_3));
    var bitangent_0 : vec3<f32> = cross(n_3, tangent_0);
    var _S12 : vec3<f32> = (vec3<f32>(0) - (incident_0));
    var h_1 : vec3<f32> = sample_visible_normal_0(vec3<f32>(dot(_S12, tangent_0), dot(_S12, bitangent_0), dot(_S12, n_3)), max(roughness_0 * roughness_0, 0.00100000004749745f), low_discrepancy_sample_0(at_1, noise_0));
    return reflect(incident_0, normalize(vec3<f32>(h_1.x) * tangent_0 + vec3<f32>(h_1.y) * bitangent_0 + vec3<f32>(h_1.z) * n_3));
}

fn screen_of_0( eye_0 : vec3<f32>) -> vec3<f32>
{
    var clip_1 : vec4<f32> = (((vec4<f32>(eye_0, 1.0f)) * (mat4x4<f32>(ssr_0.projection_0.data_0[i32(0)][i32(0)], ssr_0.projection_0.data_0[i32(1)][i32(0)], ssr_0.projection_0.data_0[i32(2)][i32(0)], ssr_0.projection_0.data_0[i32(3)][i32(0)], ssr_0.projection_0.data_0[i32(0)][i32(1)], ssr_0.projection_0.data_0[i32(1)][i32(1)], ssr_0.projection_0.data_0[i32(2)][i32(1)], ssr_0.projection_0.data_0[i32(3)][i32(1)], ssr_0.projection_0.data_0[i32(0)][i32(2)], ssr_0.projection_0.data_0[i32(1)][i32(2)], ssr_0.projection_0.data_0[i32(2)][i32(2)], ssr_0.projection_0.data_0[i32(3)][i32(2)], ssr_0.projection_0.data_0[i32(0)][i32(3)], ssr_0.projection_0.data_0[i32(1)][i32(3)], ssr_0.projection_0.data_0[i32(2)][i32(3)], ssr_0.projection_0.data_0[i32(3)][i32(3)]))));
    var ndc_0 : vec3<f32> = clip_1.xyz / vec3<f32>(clip_1.w);
    var _S13 : vec2<f32> = vec2<f32>(0.5f);
    return vec3<f32>(ndc_0.xy * _S13 + _S13, ndc_0.z * 0.5f + 0.5f);
}

fn cell_count_0( level_0 : i32) -> vec2<f32>
{
    return vec2<f32>(max(((depth_size_0()) >> (vec2<u32>(u32(level_0)))), vec2<i32>(i32(1))));
}

fn to_cell_boundary_0( o_0 : vec3<f32>,  d_0 : vec3<f32>,  cell_0 : vec2<f32>,  cells_0 : vec2<f32>,  direction_0 : vec2<f32>) -> vec3<f32>
{
    var t_0 : vec2<f32> = ((cell_0 + max(direction_0, vec2<f32>(0.0f))) / cells_0 + direction_0 * vec2<f32>(0.00000999999974738f) - o_0.xy) / d_0.xy;
    return o_0 + d_0 * vec3<f32>(min(t_0.x, t_0.y));
}

fn nearest_at_0( cell_1 : vec2<i32>,  level_1 : i32) -> f32
{
    if(level_1 == i32(0))
    {
        return depth_at_0(cell_1);
    }
    var _S14 : i32 = level_1 - i32(1);
    var width_1 : u32;
    var height_1 : u32;
    var levels_0 : u32;
    {var dim = textureDimensions((pyramid_0), (u32(_S14)));((width_1)) = dim.x;((height_1)) = dim.y;((levels_0)) = textureNumLevels((pyramid_0));};
    var _S15 : vec3<i32> = vec3<i32>(min(cell_1, vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1))), _S14);
    return (textureLoad((pyramid_0), ((_S15)).xy, ((_S15)).z)).x;
}

fn march_pyramid_0( s0_0 : vec3<f32>,  s1_0 : vec3<f32>,  iterations_0 : i32,  ray_0 : ptr<function, vec3<f32>>) -> bool
{
    var _S16 : bool;
    var d_1 : vec3<f32> = s1_0 - s0_0;
    var top_0 : i32 = i32(ssr_0.history_0.z);
    var _S17 : f32;
    if((d_1.x) >= 0.0f)
    {
        _S17 = 1.0f;
    }
    else
    {
        _S17 = -1.0f;
    }
    var _S18 : f32;
    if((d_1.y) >= 0.0f)
    {
        _S18 = 1.0f;
    }
    else
    {
        _S18 = -1.0f;
    }
    var direction_1 : vec2<f32> = vec2<f32>(_S17, _S18);
    var _S19 : i32 = min(i32(2), top_0);
    var _S20 : vec2<f32> = cell_count_0(_S19);
    (*ray_0) = to_cell_boundary_0(s0_0, d_1, floor(s0_0.xy * _S20), _S20, direction_1);
    var level_2 : i32 = _S19;
    var i_0 : i32 = i32(0);
    for(;;)
    {
        if(i_0 < i32(64))
        {
        }
        else
        {
            break;
        }
        if(i_0 >= iterations_0)
        {
            _S16 = true;
        }
        else
        {
            _S16 = level_2 < i32(0);
        }
        if(_S16)
        {
            break;
        }
        var _S21 : bool;
        if((any((((*ray_0).xy) < vec2<f32>(0.0f)))))
        {
            _S21 = true;
        }
        else
        {
            _S21 = (any((((*ray_0).xy) >= vec2<f32>(1.0f))));
        }
        var _S22 : bool;
        if(_S21)
        {
            _S22 = true;
        }
        else
        {
            _S22 = ((*ray_0).z) >= 1.0f;
        }
        if(_S22)
        {
            break;
        }
        if((dot((*ray_0) - s1_0, d_1)) > 0.0f)
        {
            break;
        }
        var cells_1 : vec2<f32> = cell_count_0(level_2);
        var old_cell_0 : vec2<f32> = floor((*ray_0).xy * cells_1);
        var nearest_0 : f32 = nearest_at_0(vec2<i32>(old_cell_0), level_2);
        var _S23 : vec3<f32> = (*ray_0);
        var next_0 : vec3<f32>;
        if(nearest_0 > ((*ray_0).z))
        {
            next_0 = (*ray_0) + d_1 * vec3<f32>(((nearest_0 - (*ray_0).z) / d_1.z));
        }
        else
        {
            next_0 = _S23;
        }
        var level_3 : i32;
        var next_1 : vec3<f32>;
        if((any((old_cell_0 != (floor(next_0.xy * cells_1))))))
        {
            var _S24 : i32 = min(top_0, level_2 + i32(2));
            next_1 = to_cell_boundary_0((*ray_0), d_1, old_cell_0, cells_1, direction_1);
            level_3 = _S24;
        }
        else
        {
            next_1 = next_0;
            level_3 = level_2;
        }
        (*ray_0) = next_1;
        var _S25 : i32 = level_3 - i32(1);
        var _S26 : i32 = i_0 + i32(1);
        level_2 = _S25;
        i_0 = _S26;
    }
    if(level_2 < i32(0))
    {
        _S16 = (all((((*ray_0).xy) >= vec2<f32>(0.0f))));
    }
    else
    {
        _S16 = false;
    }
    if(_S16)
    {
        _S16 = (all((((*ray_0).xy) < vec2<f32>(1.0f))));
    }
    else
    {
        _S16 = false;
    }
    return _S16;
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
fn trace_fragment( _S27 : pixelInput_0, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_0
{
    var extent_0 : vec2<i32> = depth_size_0();
    var half_height_0 : i32 = (extent_0.y + i32(1)) / i32(2);
    var _S28 : f32 = clip_2.x;
    var _S29 : f32 = clip_2.y;
    var pixel_3 : vec2<i32> = vec2<i32>(i32(_S28), half_height_0 - i32(1) - i32(_S29)) * vec2<i32>(i32(2));
    var _S30 : vec3<i32> = vec3<i32>(flip_row_0(pixel_3), i32(0));
    var surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S30)).xy, ((_S30)).z));
    var kind_0 : f32 = surface_0.z * 255.0f;
    var roughness_1 : f32 = surface_0.x;
    var depth_2 : f32 = depth_at_0(pixel_3);
    var _S31 : bool;
    if((ssr_0.history_0.x) < 0.5f)
    {
        _S31 = true;
    }
    else
    {
        _S31 = kind_0 < 0.5f;
    }
    if(_S31)
    {
        _S31 = true;
    }
    else
    {
        _S31 = kind_0 > 4.5f;
    }
    if(_S31)
    {
        _S31 = true;
    }
    else
    {
        _S31 = depth_2 >= 1.0f;
    }
    if(_S31)
    {
        _S31 = true;
    }
    else
    {
        _S31 = roughness_1 > (ssr_0.params_0.x);
    }
    if(_S31)
    {
        var _S32 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S32;
    }
    var n_4 : vec3<f32> = view_normal_at_0(pixel_3);
    var _S33 : vec2<f32> = vec2<f32>(0.5f);
    var p_3 : vec3<f32> = view_position_0(mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (vec2<f32>(pixel_3) + _S33) * ssr_0.sizes_0.xy, depth_2);
    var r_1 : vec3<f32> = sample_reflection_0(normalize(p_3), n_4, roughness_1, vec2<f32>(_S28, f32(half_height_0) - _S29), ssr_0.params_0.z);
    if((dot(r_1, n_4)) <= 0.0f)
    {
        var _S34 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S34;
    }
    var start3_0 : vec3<f32> = p_3 + n_4 * vec3<f32>(0.00999999977648258f) * vec3<f32>(max(- p_3.z, 1.0f));
    var reach_0 : f32 = ssr_0.params_0.w;
    var _S35 : f32 = r_1.z;
    var reach_1 : f32;
    if(_S35 > 0.0f)
    {
        reach_1 = min(reach_0, max(- start3_0.z - 0.05000000074505806f, 0.0f) / _S35);
    }
    else
    {
        reach_1 = reach_0;
    }
    var s0_1 : vec3<f32> = screen_of_0(start3_0);
    var s1_1 : vec3<f32> = screen_of_0(start3_0 + r_1 * vec3<f32>(reach_1));
    if(((s1_1 - s0_1).z) <= 1.00000001168609742e-07f)
    {
        _S31 = true;
    }
    else
    {
        _S31 = reach_1 <= 0.0f;
    }
    if(_S31)
    {
        var _S36 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S36;
    }
    var ray_1 : vec3<f32>;
    var found_0 : bool = march_pyramid_0(s0_1, s1_1, i32(min(ssr_0.history_0.y, 64.0f)), &(ray_1));
    if(!found_0)
    {
        var _S37 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S37;
    }
    var _S38 : vec2<i32> = vec2<i32>(i32(0));
    var _S39 : vec2<i32> = vec2<i32>(i32(1));
    var surface_depth_0 : f32 = depth_at_0(clamp(vec2<i32>(ray_1.xy * vec2<f32>(extent_0)), _S38, extent_0 - _S39));
    if((eye_distance_0(min(ray_1.z, 0.99999898672103882f)) - eye_distance_0(surface_depth_0)) > (ssr_0.params_0.y))
    {
        var _S40 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S40;
    }
    var before_0 : vec4<f32> = (((vec4<f32>(view_position_0(mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]), ray_1.xy, surface_depth_0), 1.0f)) * (mat4x4<f32>(ssr_0.eye_to_previous_0.data_0[i32(0)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(3)]))));
    var _S41 : f32 = before_0.w;
    var previous_uv_0 : vec2<f32> = before_0.xy / vec2<f32>(_S41) * _S33 + _S33;
    if(_S41 <= 0.0f)
    {
        _S31 = true;
    }
    else
    {
        _S31 = (any((previous_uv_0 < vec2<f32>(0.0f))));
    }
    if(_S31)
    {
        _S31 = true;
    }
    else
    {
        _S31 = (any((previous_uv_0 > vec2<f32>(1.0f))));
    }
    if(_S31)
    {
        var _S42 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S42;
    }
    var texture_uv_0 : vec2<f32> = vec2<f32>(previous_uv_0.x, 1.0f - previous_uv_0.y);
    var width_2 : u32;
    var height_2 : u32;
    {var dim = textureDimensions((previous_depth_0));((width_2)) = dim.x;((height_2)) = dim.y;};
    var depth_extent_0 : vec2<i32> = vec2<i32>(i32(width_2), i32(height_2));
    var _S43 : vec3<i32> = vec3<i32>(clamp(vec2<i32>(previous_uv_0 * vec2<f32>(depth_extent_0)), _S38, depth_extent_0 - _S39), i32(0));
    var depth_then_0 : f32 = (textureLoad((previous_depth_0), ((_S43)).xy, ((_S43)).z)).x;
    var depth_now_0 : f32 = before_0.z / _S41 * 0.5f + 0.5f;
    if(depth_then_0 < 1.0f)
    {
        _S31 = (abs(eye_distance_0(min(depth_now_0, 0.99999898672103882f)) - eye_distance_0(depth_then_0))) > (ssr_0.params_0.y);
    }
    else
    {
        _S31 = false;
    }
    if(_S31)
    {
        var _S44 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S44;
    }
    var radiance_0 : vec3<f32> = (textureSampleLevel((previous_colour_0), (linear_sampler_0), (texture_uv_0), (0.0f))).xyz;
    var edge_0 : vec2<f32> = min(ray_1.xy, vec2<f32>(1.0f) - ray_1.xy);
    var coverage_0 : f32 = smoothstep(0.0f, 0.07999999821186066f, min(edge_0.x, edge_0.y));
    var _S45 : pixelOutput_0 = pixelOutput_0( vec4<f32>(radiance_0 * vec3<f32>(min(1.0f, 32.0f / max(dot(radiance_0, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f)), 0.00009999999747379f))) * vec3<f32>(coverage_0), coverage_0) );
    return _S45;
}

