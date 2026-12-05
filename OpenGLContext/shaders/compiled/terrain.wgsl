struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct LayerDisplay_std140_0
{
    @align(16) display_0 : vec4<f32>,
    @align(16) fog_0 : vec4<f32>,
    @align(16) fog_mode_0 : vec4<f32>,
};

struct Terrain_std140_0
{
    @align(16) model_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) clip_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) normal_matrix_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) sun_dir_eye_0 : vec4<f32>,
    @align(16) sun_color_0 : vec4<f32>,
    @align(16) sky_color_0 : vec4<f32>,
    @align(16) ground_ambient_0 : vec4<f32>,
    @align(16) world_0 : vec4<f32>,
    @align(16) params_0 : vec4<f32>,
    @align(16) display_1 : LayerDisplay_std140_0,
};

@binding(0) @group(0) var<uniform> terrain_0 : Terrain_std140_0;
@binding(3) @group(0) var control_map_0 : texture_2d<f32>;

@binding(6) @group(0) var map_sampler_0 : sampler;

@binding(1) @group(0) var layer_color_0 : texture_2d_array<f32>;

@binding(5) @group(0) var layer_sampler_0 : sampler;

@binding(2) @group(0) var layer_normal_0 : texture_2d_array<f32>;

@binding(4) @group(0) var sun_shadow_0 : texture_2d<f32>;

struct GroundDepth_std140_0
{
    @align(16) clip_1 : _MatrixStorage_float4x4_ColMajorstd140_0,
};

@binding(7) @group(0) var<uniform> depth_block_0 : GroundDepth_std140_0;
struct TerrainOutput_0
{
    @invariant @builtin(position) clip_2 : vec4<f32>,
    @location(0) eye_0 : vec3<f32>,
    @location(1) world_1 : vec3<f32>,
    @location(2) world_normal_0 : vec3<f32>,
};

struct vertexInput_0
{
    @location(0) position_0 : vec3<f32>,
    @location(1) normal_0 : vec3<f32>,
};

@vertex
fn terrain_vertex( _S1 : vertexInput_0) -> TerrainOutput_0
{
    var _S2 : vec4<f32> = vec4<f32>(_S1.position_0, 1.0f);
    var eye_1 : vec4<f32> = (((_S2) * (mat4x4<f32>(terrain_0.model_view_0.data_0[i32(0)][i32(0)], terrain_0.model_view_0.data_0[i32(1)][i32(0)], terrain_0.model_view_0.data_0[i32(2)][i32(0)], terrain_0.model_view_0.data_0[i32(3)][i32(0)], terrain_0.model_view_0.data_0[i32(0)][i32(1)], terrain_0.model_view_0.data_0[i32(1)][i32(1)], terrain_0.model_view_0.data_0[i32(2)][i32(1)], terrain_0.model_view_0.data_0[i32(3)][i32(1)], terrain_0.model_view_0.data_0[i32(0)][i32(2)], terrain_0.model_view_0.data_0[i32(1)][i32(2)], terrain_0.model_view_0.data_0[i32(2)][i32(2)], terrain_0.model_view_0.data_0[i32(3)][i32(2)], terrain_0.model_view_0.data_0[i32(0)][i32(3)], terrain_0.model_view_0.data_0[i32(1)][i32(3)], terrain_0.model_view_0.data_0[i32(2)][i32(3)], terrain_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_0 : TerrainOutput_0;
    result_0.eye_0 = eye_1.xyz;
    result_0.clip_2 = (((eye_1) * (mat4x4<f32>(terrain_0.clip_0.data_0[i32(0)][i32(0)], terrain_0.clip_0.data_0[i32(1)][i32(0)], terrain_0.clip_0.data_0[i32(2)][i32(0)], terrain_0.clip_0.data_0[i32(3)][i32(0)], terrain_0.clip_0.data_0[i32(0)][i32(1)], terrain_0.clip_0.data_0[i32(1)][i32(1)], terrain_0.clip_0.data_0[i32(2)][i32(1)], terrain_0.clip_0.data_0[i32(3)][i32(1)], terrain_0.clip_0.data_0[i32(0)][i32(2)], terrain_0.clip_0.data_0[i32(1)][i32(2)], terrain_0.clip_0.data_0[i32(2)][i32(2)], terrain_0.clip_0.data_0[i32(3)][i32(2)], terrain_0.clip_0.data_0[i32(0)][i32(3)], terrain_0.clip_0.data_0[i32(1)][i32(3)], terrain_0.clip_0.data_0[i32(2)][i32(3)], terrain_0.clip_0.data_0[i32(3)][i32(3)]))));
    result_0.world_1 = (((_S2) * (mat4x4<f32>(terrain_0.model_0.data_0[i32(0)][i32(0)], terrain_0.model_0.data_0[i32(1)][i32(0)], terrain_0.model_0.data_0[i32(2)][i32(0)], terrain_0.model_0.data_0[i32(3)][i32(0)], terrain_0.model_0.data_0[i32(0)][i32(1)], terrain_0.model_0.data_0[i32(1)][i32(1)], terrain_0.model_0.data_0[i32(2)][i32(1)], terrain_0.model_0.data_0[i32(3)][i32(1)], terrain_0.model_0.data_0[i32(0)][i32(2)], terrain_0.model_0.data_0[i32(1)][i32(2)], terrain_0.model_0.data_0[i32(2)][i32(2)], terrain_0.model_0.data_0[i32(3)][i32(2)], terrain_0.model_0.data_0[i32(0)][i32(3)], terrain_0.model_0.data_0[i32(1)][i32(3)], terrain_0.model_0.data_0[i32(2)][i32(3)], terrain_0.model_0.data_0[i32(3)][i32(3)])))).xyz;
    result_0.world_normal_0 = normalize((((vec4<f32>(_S1.normal_0, 0.0f)) * (mat4x4<f32>(terrain_0.model_0.data_0[i32(0)][i32(0)], terrain_0.model_0.data_0[i32(1)][i32(0)], terrain_0.model_0.data_0[i32(2)][i32(0)], terrain_0.model_0.data_0[i32(3)][i32(0)], terrain_0.model_0.data_0[i32(0)][i32(1)], terrain_0.model_0.data_0[i32(1)][i32(1)], terrain_0.model_0.data_0[i32(2)][i32(1)], terrain_0.model_0.data_0[i32(3)][i32(1)], terrain_0.model_0.data_0[i32(0)][i32(2)], terrain_0.model_0.data_0[i32(1)][i32(2)], terrain_0.model_0.data_0[i32(2)][i32(2)], terrain_0.model_0.data_0[i32(3)][i32(2)], terrain_0.model_0.data_0[i32(0)][i32(3)], terrain_0.model_0.data_0[i32(1)][i32(3)], terrain_0.model_0.data_0[i32(2)][i32(3)], terrain_0.model_0.data_0[i32(3)][i32(3)])))).xyz);
    return result_0;
}

fn srgb_to_linear_22_0( c_0 : vec3<f32>) -> vec3<f32>
{
    return pow(c_0, vec3<f32>(2.20000004768371582f));
}

struct GroundSurface_0
{
     albedo_0 : vec3<f32>,
     normal_1 : vec3<f32>,
     ambient_0 : vec3<f32>,
     direct_0 : vec3<f32>,
};

fn ground_surface_0( input_0 : TerrainOutput_0) -> GroundSurface_0
{
    var _S3 : i32 = i32(terrain_0.params_0.x + 0.5f);
    var _S4 : vec2<f32> = input_0.world_1.xz;
    var world_uv_0 : vec2<f32> = (_S4 - terrain_0.world_0.xy) / terrain_0.world_0.zw;
    var w_0 : vec4<f32> = (textureSample((control_map_0), (map_sampler_0), (world_uv_0)));
    var _S5 : array<f32, i32(4)> = array<f32, i32(4)>( w_0.x, w_0.y, w_0.z, w_0.w );
    var k_0 : i32 = i32(0);
    var sum_0 : f32 = 0.0f;
    for(;;)
    {
        if(k_0 < i32(4))
        {
        }
        else
        {
            break;
        }
        if(k_0 < _S3)
        {
            sum_0 = sum_0 + _S5[k_0];
        }
        k_0 = k_0 + i32(1);
    }
    var _S6 : f32 = 1.0f / max(sum_0, 0.00009999999747379f);
    var _S7 : vec2<f32> = _S4 * vec2<f32>(terrain_0.params_0.y);
    var _S8 : vec2<f32> = _S4 * vec2<f32>(terrain_0.params_0.z);
    var _S9 : vec3<f32> = vec3<f32>(0.0f);
    k_0 = i32(0);
    var albedo_1 : vec3<f32> = _S9;
    var normal_sum_0 : vec3<f32> = _S9;
    for(;;)
    {
        if(k_0 < i32(4))
        {
        }
        else
        {
            break;
        }
        if(k_0 >= _S3)
        {
            break;
        }
        var raw_0 : f32 = _S5[k_0] * _S6;
        var f_0 : f32;
        if(raw_0 > 0.00100000004749745f)
        {
            f_0 = raw_0;
        }
        else
        {
            f_0 = 0.0f;
        }
        var _S10 : f32 = f32(k_0);
        var _S11 : vec3<f32> = vec3<f32>(_S7, _S10);
        var _S12 : vec3<f32> = vec3<f32>(_S8, _S10);
        var albedo_2 : vec3<f32> = albedo_1 + vec3<f32>(f_0) * srgb_to_linear_22_0(mix((textureSample((layer_color_0), (layer_sampler_0), ((_S11)).xy, i32(((_S11)).z))).xyz, (textureSample((layer_color_0), (layer_sampler_0), ((_S12)).xy, i32(((_S12)).z))).xyz, vec3<f32>(0.5f)));
        var normal_sum_1 : vec3<f32> = normal_sum_0 + vec3<f32>(f_0) * ((textureSample((layer_normal_0), (layer_sampler_0), ((_S11)).xy, i32(((_S11)).z))).xyz * vec3<f32>(2.0f) - vec3<f32>(1.0f));
        k_0 = k_0 + i32(1);
        albedo_1 = albedo_2;
        normal_sum_0 = normal_sum_1;
    }
    var world_n_0 : vec3<f32> = normalize(input_0.world_normal_0 + (vec3<f32>(1.0f, 0.0f, 0.0f) * vec3<f32>(normal_sum_0.x) + vec3<f32>(0.0f, 0.0f, 1.0f) * vec3<f32>(normal_sum_0.y)) * vec3<f32>(terrain_0.params_0.w));
    var n_0 : vec3<f32> = normalize((((vec4<f32>(world_n_0, 0.0f)) * (mat4x4<f32>(terrain_0.normal_matrix_0.data_0[i32(0)][i32(0)], terrain_0.normal_matrix_0.data_0[i32(1)][i32(0)], terrain_0.normal_matrix_0.data_0[i32(2)][i32(0)], terrain_0.normal_matrix_0.data_0[i32(3)][i32(0)], terrain_0.normal_matrix_0.data_0[i32(0)][i32(1)], terrain_0.normal_matrix_0.data_0[i32(1)][i32(1)], terrain_0.normal_matrix_0.data_0[i32(2)][i32(1)], terrain_0.normal_matrix_0.data_0[i32(3)][i32(1)], terrain_0.normal_matrix_0.data_0[i32(0)][i32(2)], terrain_0.normal_matrix_0.data_0[i32(1)][i32(2)], terrain_0.normal_matrix_0.data_0[i32(2)][i32(2)], terrain_0.normal_matrix_0.data_0[i32(3)][i32(2)], terrain_0.normal_matrix_0.data_0[i32(0)][i32(3)], terrain_0.normal_matrix_0.data_0[i32(1)][i32(3)], terrain_0.normal_matrix_0.data_0[i32(2)][i32(3)], terrain_0.normal_matrix_0.data_0[i32(3)][i32(3)])))).xyz);
    var _S13 : f32 = max(dot(n_0, (vec3<f32>(0) - (terrain_0.sun_dir_eye_0.xyz))), 0.0f);
    var lit_0 : f32 = (textureSample((sun_shadow_0), (map_sampler_0), (world_uv_0))).x;
    var up_0 : f32 = clamp(world_n_0.y * 0.5f + 0.5f, 0.0f, 1.0f);
    var result_1 : GroundSurface_0;
    result_1.albedo_0 = albedo_1;
    result_1.normal_1 = n_0;
    result_1.direct_0 = albedo_1 * terrain_0.sun_color_0.xyz * vec3<f32>(_S13) * vec3<f32>(lit_0);
    result_1.ambient_0 = albedo_1 * mix(terrain_0.ground_ambient_0.xyz, terrain_0.sky_color_0.xyz, vec3<f32>(up_0)) * vec3<f32>((0.55000001192092896f + 0.44999998807907104f * lit_0));
    return result_1;
}

fn ld_fogged_0( color_0 : vec3<f32>,  eye_distance_0 : f32,  display_2 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var mode_0 : i32 = i32((*display_2).fog_mode_0.x + 0.5f);
    var _S14 : vec4<f32> = (*display_2).fog_0;
    var density_0 : f32 = (*display_2).fog_0.w;
    var _S15 : bool;
    if(mode_0 <= i32(0))
    {
        _S15 = true;
    }
    else
    {
        _S15 = density_0 <= 0.0f;
    }
    if(_S15)
    {
        return color_0;
    }
    var reach_0 : f32 = density_0 * eye_distance_0;
    var fog_1 : f32;
    if(mode_0 == i32(1))
    {
        fog_1 = 1.0f - exp(- reach_0);
    }
    else
    {
        if(mode_0 == i32(2))
        {
            fog_1 = reach_0;
        }
        else
        {
            var clear_0 : f32 = 1.0f - reach_0;
            if(clear_0 > 0.0f)
            {
                fog_1 = 1.0f - exp(- reach_0 / max(clear_0, 9.99999997475242708e-07f));
            }
            else
            {
                fog_1 = 1.0f;
            }
        }
    }
    return mix(color_0, _S14.xyz, vec3<f32>(clamp(fog_1, 0.0f, 1.0f)));
}

fn tone_aces_narkowicz_0( x_0 : vec3<f32>) -> vec3<f32>
{
    return clamp(x_0 * (vec3<f32>(2.50999999046325684f) * x_0 + vec3<f32>(0.02999999932944775f)) / (x_0 * (vec3<f32>(2.43000006675720215f) * x_0 + vec3<f32>(0.5899999737739563f)) + vec3<f32>(0.14000000059604645f)), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_aces_hill_0( x_1 : vec3<f32>) -> vec3<f32>
{
    var v_0 : vec3<f32> = (((mat3x3<f32>(0.59719002246856689f, 0.07599999755620956f, 0.0284000001847744f, 0.35457998514175415f, 0.9083399772644043f, 0.1338299959897995f, 0.04822999984025955f, 0.01565999910235405f, 0.83776998519897461f)) * (x_1)));
    return clamp((((mat3x3<f32>(1.60475003719329834f, -0.10208000242710114f, -0.00326999998651445f, -0.53108000755310059f, 1.10812997817993164f, -0.07276000082492828f, -0.07366999983787537f, -0.00604999996721745f, 1.0760200023651123f)) * ((v_0 * (v_0 + vec3<f32>(0.02457859925925732f)) - vec3<f32>(0.0000905370034161f)) / (v_0 * (vec3<f32>(0.98372900485992432f) * v_0 + vec3<f32>(0.43295100331306458f)) + vec3<f32>(0.23808099329471588f))))), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_khronos_neutral_0( input_1 : vec3<f32>) -> vec3<f32>
{
    var _S16 : f32 = min(input_1.x, min(input_1.y, input_1.z));
    var offset_0 : f32;
    if(_S16 < 0.07999999821186066f)
    {
        offset_0 = _S16 - 6.25f * _S16 * _S16;
    }
    else
    {
        offset_0 = 0.03999999910593033f;
    }
    var color_1 : vec3<f32> = input_1 - vec3<f32>(offset_0);
    var _S17 : f32 = max(color_1.x, max(color_1.y, color_1.z));
    if(_S17 < 0.75999999046325684f)
    {
        return color_1;
    }
    var new_peak_0 : f32 = 1.0f - 0.0576000027358532f / (_S17 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_1 * vec3<f32>((new_peak_0 / _S17)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S17 - new_peak_0) + 1.0f))));
}

fn tone_curve_0( x_2 : vec3<f32>,  code_0 : i32) -> vec3<f32>
{
    if(code_0 == i32(1))
    {
        return tone_aces_narkowicz_0(x_2);
    }
    if(code_0 == i32(2))
    {
        return tone_aces_hill_0(x_2);
    }
    if(code_0 == i32(3))
    {
        return tone_aces_hill_0(x_2 / vec3<f32>(0.60000002384185791f));
    }
    if(code_0 == i32(4))
    {
        return tone_khronos_neutral_0(x_2);
    }
    return x_2;
}

fn ld_tone_curve_0( x_3 : vec3<f32>,  display_3 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    return tone_curve_0(x_3, i32((*display_3).display_0.y + 0.5f));
}

fn ld_srgb_to_linear_0( value_0 : vec3<f32>) -> vec3<f32>
{
    var c_1 : vec3<f32> = clamp(value_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(pow((c_1 + vec3<f32>(0.05499999970197678f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.40000009536743164f)), c_1 / vec3<f32>(12.92000007629394531f), c_1 <= vec3<f32>(0.04044999927282333f));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_1 : i32) -> vec3<f32>
{
    var _S18 : vec3<f32> = vec3<f32>(0.0f);
    var _S19 : vec3<f32> = vec3<f32>(1.0f);
    var y_0 : vec3<f32> = clamp(shown_0, _S18, _S19);
    if(code_1 == i32(1))
    {
        var y_1 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.43000006675720215f) * y_1 - vec3<f32>(2.50999999046325684f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * y_1 - vec3<f32>(0.02999999932944775f);
        return ((vec3<f32>(0) - (qb_0)) - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * y_1), _S18))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S20 : bool;
    if(code_1 == i32(2))
    {
        _S20 = true;
    }
    else
    {
        _S20 = code_1 == i32(3);
    }
    if(_S20)
    {
        var f_1 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.05926869064569473f, 0.00596190104261041f, 0.31118676066398621f, 0.93143647909164429f, 0.06392901390790939f, 0.04577545821666718f, 0.00929491594433784f, 0.9301183819770813f)) * (y_0))), _S18, _S19);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_1;
        var qb_1 : vec3<f32> = vec3<f32>(0.02457859925925732f) - vec3<f32>(0.43295100331306458f) * f_1;
        var x_4 : vec3<f32> = (((mat3x3<f32>(1.76474094390869141f, -0.14702785015106201f, -0.03633683174848557f, -0.67577767372131348f, 1.16025149822235107f, -0.16243644058704376f, -0.08896329253911972f, -0.01322366017848253f, 1.19877326488494873f)) * (((vec3<f32>(0) - (qb_1)) + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * (vec3<f32>(0) - (vec3<f32>(0.0000905370034161f) + vec3<f32>(0.23808099329471588f) * f_1)), _S18))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_1 == i32(3))
        {
            return x_4 * vec3<f32>(0.60000002384185791f);
        }
        return x_4;
    }
    if(code_1 == i32(4))
    {
        var y_2 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var _S21 : f32 = max(y_2.x, max(y_2.y, y_2.z));
        var color_2 : vec3<f32>;
        if(_S21 >= 0.75999999046325684f)
        {
            var peak_0 : f32 = 0.0576000027358532f / (1.0f - _S21) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S21) + 1.0f);
            color_2 = (y_2 - vec3<f32>((g_0 * _S21))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S21));
        }
        else
        {
            color_2 = y_2;
        }
        var _S22 : f32 = max(min(color_2.x, min(color_2.y, color_2.z)), 0.0f);
        var _S23 : f32 = _S22 + 0.03999999910593033f;
        var original_0 : f32;
        if(_S22 < 0.03999999910593033f)
        {
            original_0 = sqrt(_S22 / 6.25f);
        }
        else
        {
            original_0 = _S23;
        }
        return color_2 + vec3<f32>((original_0 - _S22));
    }
    return y_0;
}

fn ld_untoned_0( shown_1 : vec3<f32>,  display_4 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var y_3 : vec3<f32> = clamp(shown_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var _S24 : vec4<f32> = (*display_4).display_0;
    var y_4 : vec3<f32>;
    if(((*display_4).display_0.z) > 0.5f)
    {
        y_4 = ld_srgb_to_linear_0(y_3);
    }
    else
    {
        y_4 = y_3;
    }
    return untone_curve_0(y_4, i32(_S24.y + 0.5f));
}

fn ld_finish_0( color_in_0 : vec3<f32>,  eye_distance_1 : f32,  display_5 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var _S25 : vec4<f32> = (*display_5).fog_mode_0;
    var mode_1 : i32 = i32((*display_5).fog_mode_0.x + 0.5f);
    var color_3 : vec3<f32>;
    if(mode_1 == i32(1))
    {
        var _S26 : vec3<f32> = ld_fogged_0(color_in_0, eye_distance_1, &((*display_5)));
        color_3 = _S26;
    }
    else
    {
        color_3 = color_in_0;
    }
    var _S27 : vec3<f32> = ld_tone_curve_0(color_3 * vec3<f32>((*display_5).display_0.x), &((*display_5)));
    var shown_2 : vec3<f32> = pow(max(_S27, vec3<f32>(0.0f)), vec3<f32>(0.45454543828964233f));
    var shown_3 : vec3<f32>;
    if(mode_1 > i32(1))
    {
        var _S28 : vec3<f32> = ld_fogged_0(shown_2, eye_distance_1, &((*display_5)));
        shown_3 = _S28;
    }
    else
    {
        shown_3 = shown_2;
    }
    if((_S25.y) > 0.5f)
    {
        var _S29 : vec3<f32> = ld_untoned_0(shown_3, &((*display_5)));
        shown_3 = _S29;
    }
    return shown_3;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) eye_2 : vec3<f32>,
    @location(1) world_2 : vec3<f32>,
    @location(2) world_normal_1 : vec3<f32>,
};

@fragment
fn terrain_fragment( _S30 : pixelInput_0, @invariant @builtin(position) clip_3 : vec4<f32>) -> pixelOutput_0
{
    var _S31 : TerrainOutput_0 = TerrainOutput_0( clip_3, _S30.eye_2, _S30.world_2, _S30.world_normal_1 );
    var surface_0 : GroundSurface_0 = ground_surface_0(_S31);
    var _S32 : vec3<f32> = surface_0.direct_0 + surface_0.ambient_0;
    var _S33 : f32 = length(_S30.eye_2);
    var _S34 : LayerDisplay_std140_0 = terrain_0.display_1;
    var _S35 : vec3<f32> = ld_finish_0(_S32, _S33, &(_S34));
    var _S36 : pixelOutput_0 = pixelOutput_0( vec4<f32>(_S35, 1.0f) );
    return _S36;
}

fn octahedral_fold_0( code_2 : vec2<f32>) -> vec2<f32>
{
    var _S37 : vec2<f32> = vec2<f32>(1.0f);
    return (_S37 - abs(code_2.yx)) * select(vec2<f32>(-1.0f), _S37, code_2 >= vec2<f32>(0.0f));
}

fn encode_normal_octahedral_0( normal_2 : vec3<f32>) -> vec2<f32>
{
    var n_1 : vec3<f32> = normal_2 / vec3<f32>((abs(normal_2.x) + abs(normal_2.y) + abs(normal_2.z)));
    if((n_1.z) >= 0.0f)
    {
        return n_1.xy;
    }
    return octahedral_fold_0(n_1.xy);
}

struct LayerGBuffer_0
{
    @location(0) colour_0 : vec4<f32>,
    @location(1) normal_3 : vec4<f32>,
    @location(2) surface_1 : vec4<f32>,
    @location(3) diffuse_0 : vec4<f32>,
    @location(4) specular_0 : vec4<f32>,
    @location(5) weight_0 : vec4<f32>,
};

fn layer_gbuffer_0( normal_4 : vec3<f32>,  roughness_0 : f32,  albedo_3 : vec3<f32>,  ambient_1 : vec3<f32>) -> LayerGBuffer_0
{
    var result_2 : LayerGBuffer_0;
    result_2.colour_0 = vec4<f32>(albedo_3, 1.0f);
    result_2.normal_3 = vec4<f32>(encode_normal_octahedral_0(normal_4), 0.0f, 1.0f);
    result_2.surface_1 = vec4<f32>(roughness_0, 0.0f, 0.00392156885936856f, clamp(dot(albedo_3, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f)), 0.0f, 1.0f));
    result_2.diffuse_0 = vec4<f32>(ambient_1, 1.0f);
    const _S38 : vec4<f32> = vec4<f32>(0.0f, 0.0f, 0.0f, 1.0f);
    result_2.specular_0 = _S38;
    result_2.weight_0 = _S38;
    return result_2;
}

struct pixelInput_1
{
    @location(0) eye_3 : vec3<f32>,
    @location(1) world_3 : vec3<f32>,
    @location(2) world_normal_2 : vec3<f32>,
};

@fragment
fn terrain_fragment_gbuffer( _S39 : pixelInput_1, @invariant @builtin(position) clip_4 : vec4<f32>) -> LayerGBuffer_0
{
    var _S40 : TerrainOutput_0 = TerrainOutput_0( clip_4, _S39.eye_3, _S39.world_3, _S39.world_normal_2 );
    var surface_2 : GroundSurface_0 = ground_surface_0(_S40);
    return layer_gbuffer_0(surface_2.normal_1, 0.89999997615814209f, surface_2.albedo_0, surface_2.ambient_0 * vec3<f32>(terrain_0.display_1.display_0.x));
}

struct vertexOutput_0
{
    @invariant @builtin(position) output_1 : vec4<f32>,
};

struct vertexInput_1
{
    @location(0) position_1 : vec3<f32>,
    @location(1) normal_5 : vec3<f32>,
};

@vertex
fn terrain_depth_vertex( _S41 : vertexInput_1) -> vertexOutput_0
{
    var _S42 : vertexOutput_0 = vertexOutput_0( (((vec4<f32>(_S41.position_1, 1.0f)) * (mat4x4<f32>(depth_block_0.clip_1.data_0[i32(0)][i32(0)], depth_block_0.clip_1.data_0[i32(1)][i32(0)], depth_block_0.clip_1.data_0[i32(2)][i32(0)], depth_block_0.clip_1.data_0[i32(3)][i32(0)], depth_block_0.clip_1.data_0[i32(0)][i32(1)], depth_block_0.clip_1.data_0[i32(1)][i32(1)], depth_block_0.clip_1.data_0[i32(2)][i32(1)], depth_block_0.clip_1.data_0[i32(3)][i32(1)], depth_block_0.clip_1.data_0[i32(0)][i32(2)], depth_block_0.clip_1.data_0[i32(1)][i32(2)], depth_block_0.clip_1.data_0[i32(2)][i32(2)], depth_block_0.clip_1.data_0[i32(3)][i32(2)], depth_block_0.clip_1.data_0[i32(0)][i32(3)], depth_block_0.clip_1.data_0[i32(1)][i32(3)], depth_block_0.clip_1.data_0[i32(2)][i32(3)], depth_block_0.clip_1.data_0[i32(3)][i32(3)])))) );
    return _S42;
}

