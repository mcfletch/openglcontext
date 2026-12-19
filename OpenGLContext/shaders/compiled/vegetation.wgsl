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

struct Veg_std140_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) clip_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) sun_dir_eye_0 : vec4<f32>,
    @align(16) sun_color_0 : vec4<f32>,
    @align(16) sky_ambient_0 : vec4<f32>,
    @align(16) ground_ambient_0 : vec4<f32>,
    @align(16) up_eye_0 : vec4<f32>,
    @align(16) card_0 : vec4<f32>,
    @align(16) levels_0 : vec4<f32>,
    @align(16) fades_0 : vec4<f32>,
    @align(16) display_1 : LayerDisplay_std140_0,
};

@binding(0) @group(0) var<uniform> veg_0 : Veg_std140_0;
@binding(1) @group(0) var atlas_0 : texture_2d<f32>;

@binding(2) @group(0) var atlas_sampler_0 : sampler;

fn instance_place_0( inst_0 : vec4<f32>,  scale_0 : f32,  position_0 : vec3<f32>,  normal_0 : vec3<f32>,  world_0 : ptr<function, vec3<f32>>,  world_normal_0 : ptr<function, vec3<f32>>)
{
    var _S1 : f32 = inst_0.w;
    var c_0 : f32 = cos(_S1);
    var s_0 : f32 = sin(_S1);
    var lp_0 : vec3<f32> = position_0 * vec3<f32>(scale_0);
    var _S2 : f32 = lp_0.x;
    var _S3 : f32 = lp_0.z;
    var _S4 : f32 = - s_0;
    (*world_0) = vec3<f32>(c_0 * _S2 + s_0 * _S3, lp_0.y, _S4 * _S2 + c_0 * _S3) + inst_0.xyz;
    var _S5 : f32 = normal_0.x;
    var _S6 : f32 = normal_0.z;
    (*world_normal_0) = vec3<f32>(c_0 * _S5 + s_0 * _S6, normal_0.y, _S4 * _S5 + c_0 * _S6);
    return;
}

struct VegOutput_0
{
    @invariant @builtin(position) clip_1 : vec4<f32>,
    @location(0) uv_0 : vec2<f32>,
    @location(1) eye_0 : vec3<f32>,
    @location(2) eye_normal_0 : vec3<f32>,
    @location(3) shade_0 : f32,
    @location(4) height_0 : f32,
};

fn mesh_place_0( position_1 : vec3<f32>,  normal_1 : vec3<f32>,  uv_1 : vec2<f32>,  inst_1 : vec4<f32>,  scale_1 : f32,  shade_1 : f32) -> VegOutput_0
{
    var world_1 : vec3<f32>;
    var world_normal_1 : vec3<f32>;
    instance_place_0(inst_1, scale_1, position_1, normal_1, &(world_1), &(world_normal_1));
    var eye_1 : vec4<f32> = (((vec4<f32>(world_1, 1.0f)) * (mat4x4<f32>(veg_0.model_view_0.data_0[i32(0)][i32(0)], veg_0.model_view_0.data_0[i32(1)][i32(0)], veg_0.model_view_0.data_0[i32(2)][i32(0)], veg_0.model_view_0.data_0[i32(3)][i32(0)], veg_0.model_view_0.data_0[i32(0)][i32(1)], veg_0.model_view_0.data_0[i32(1)][i32(1)], veg_0.model_view_0.data_0[i32(2)][i32(1)], veg_0.model_view_0.data_0[i32(3)][i32(1)], veg_0.model_view_0.data_0[i32(0)][i32(2)], veg_0.model_view_0.data_0[i32(1)][i32(2)], veg_0.model_view_0.data_0[i32(2)][i32(2)], veg_0.model_view_0.data_0[i32(3)][i32(2)], veg_0.model_view_0.data_0[i32(0)][i32(3)], veg_0.model_view_0.data_0[i32(1)][i32(3)], veg_0.model_view_0.data_0[i32(2)][i32(3)], veg_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_0 : VegOutput_0;
    result_0.eye_0 = eye_1.xyz;
    result_0.eye_normal_0 = (((vec4<f32>(world_normal_1, 0.0f)) * (mat4x4<f32>(veg_0.model_view_0.data_0[i32(0)][i32(0)], veg_0.model_view_0.data_0[i32(1)][i32(0)], veg_0.model_view_0.data_0[i32(2)][i32(0)], veg_0.model_view_0.data_0[i32(3)][i32(0)], veg_0.model_view_0.data_0[i32(0)][i32(1)], veg_0.model_view_0.data_0[i32(1)][i32(1)], veg_0.model_view_0.data_0[i32(2)][i32(1)], veg_0.model_view_0.data_0[i32(3)][i32(1)], veg_0.model_view_0.data_0[i32(0)][i32(2)], veg_0.model_view_0.data_0[i32(1)][i32(2)], veg_0.model_view_0.data_0[i32(2)][i32(2)], veg_0.model_view_0.data_0[i32(3)][i32(2)], veg_0.model_view_0.data_0[i32(0)][i32(3)], veg_0.model_view_0.data_0[i32(1)][i32(3)], veg_0.model_view_0.data_0[i32(2)][i32(3)], veg_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    result_0.uv_0 = uv_1;
    result_0.shade_0 = shade_1;
    result_0.height_0 = 0.0f;
    result_0.clip_1 = (((eye_1) * (mat4x4<f32>(veg_0.clip_0.data_0[i32(0)][i32(0)], veg_0.clip_0.data_0[i32(1)][i32(0)], veg_0.clip_0.data_0[i32(2)][i32(0)], veg_0.clip_0.data_0[i32(3)][i32(0)], veg_0.clip_0.data_0[i32(0)][i32(1)], veg_0.clip_0.data_0[i32(1)][i32(1)], veg_0.clip_0.data_0[i32(2)][i32(1)], veg_0.clip_0.data_0[i32(3)][i32(1)], veg_0.clip_0.data_0[i32(0)][i32(2)], veg_0.clip_0.data_0[i32(1)][i32(2)], veg_0.clip_0.data_0[i32(2)][i32(2)], veg_0.clip_0.data_0[i32(3)][i32(2)], veg_0.clip_0.data_0[i32(0)][i32(3)], veg_0.clip_0.data_0[i32(1)][i32(3)], veg_0.clip_0.data_0[i32(2)][i32(3)], veg_0.clip_0.data_0[i32(3)][i32(3)]))));
    return result_0;
}

struct vertexInput_0
{
    @location(0) position_2 : vec3<f32>,
    @location(1) normal_2 : vec3<f32>,
    @location(2) uv_2 : vec2<f32>,
    @location(3) inst_2 : vec4<f32>,
    @location(4) scale_2 : f32,
    @location(5) shade_2 : f32,
};

@vertex
fn mesh_vertex( _S7 : vertexInput_0) -> VegOutput_0
{
    return mesh_place_0(_S7.position_2, _S7.normal_2, _S7.uv_2, _S7.inst_2, _S7.scale_2, _S7.shade_2);
}

struct vertexInput_1
{
    @location(0) position_3 : vec3<f32>,
    @location(1) uv_3 : vec2<f32>,
    @location(2) inst_3 : vec4<f32>,
    @location(3) scale_3 : f32,
    @location(4) shade_3 : f32,
};

@vertex
fn card_vertex( _S8 : vertexInput_1) -> VegOutput_0
{
    var _S9 : f32 = _S8.position_3.y;
    var eye_2 : vec4<f32> = (((vec4<f32>(_S8.inst_3.xyz + normalize(vec3<f32>(veg_0.model_view_0.data_0[i32(0)][i32(0)], 0.0f, veg_0.model_view_0.data_0[i32(2)][i32(0)])) * vec3<f32>((_S8.position_3.x * veg_0.card_0.x * _S8.scale_3)) + vec3<f32>(0.0f, 1.0f, 0.0f) * vec3<f32>((_S9 * _S8.scale_3)), 1.0f)) * (mat4x4<f32>(veg_0.model_view_0.data_0[i32(0)][i32(0)], veg_0.model_view_0.data_0[i32(1)][i32(0)], veg_0.model_view_0.data_0[i32(2)][i32(0)], veg_0.model_view_0.data_0[i32(3)][i32(0)], veg_0.model_view_0.data_0[i32(0)][i32(1)], veg_0.model_view_0.data_0[i32(1)][i32(1)], veg_0.model_view_0.data_0[i32(2)][i32(1)], veg_0.model_view_0.data_0[i32(3)][i32(1)], veg_0.model_view_0.data_0[i32(0)][i32(2)], veg_0.model_view_0.data_0[i32(1)][i32(2)], veg_0.model_view_0.data_0[i32(2)][i32(2)], veg_0.model_view_0.data_0[i32(3)][i32(2)], veg_0.model_view_0.data_0[i32(0)][i32(3)], veg_0.model_view_0.data_0[i32(1)][i32(3)], veg_0.model_view_0.data_0[i32(2)][i32(3)], veg_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_1 : VegOutput_0;
    result_1.eye_0 = eye_2.xyz;
    result_1.eye_normal_0 = vec3<f32>(0.0f);
    result_1.uv_0 = _S8.uv_3;
    result_1.shade_0 = _S8.shade_3;
    result_1.height_0 = _S9;
    result_1.clip_1 = (((eye_2) * (mat4x4<f32>(veg_0.clip_0.data_0[i32(0)][i32(0)], veg_0.clip_0.data_0[i32(1)][i32(0)], veg_0.clip_0.data_0[i32(2)][i32(0)], veg_0.clip_0.data_0[i32(3)][i32(0)], veg_0.clip_0.data_0[i32(0)][i32(1)], veg_0.clip_0.data_0[i32(1)][i32(1)], veg_0.clip_0.data_0[i32(2)][i32(1)], veg_0.clip_0.data_0[i32(3)][i32(1)], veg_0.clip_0.data_0[i32(0)][i32(2)], veg_0.clip_0.data_0[i32(1)][i32(2)], veg_0.clip_0.data_0[i32(2)][i32(2)], veg_0.clip_0.data_0[i32(3)][i32(2)], veg_0.clip_0.data_0[i32(0)][i32(3)], veg_0.clip_0.data_0[i32(1)][i32(3)], veg_0.clip_0.data_0[i32(2)][i32(3)], veg_0.clip_0.data_0[i32(3)][i32(3)]))));
    return result_1;
}

fn gl_fragcoord_0( position_4 : vec4<f32>) -> vec2<f32>
{
    return vec2<f32>(position_4.x, veg_0.levels_0.w - position_4.y);
}

fn dither_0( position_5 : vec4<f32>) -> f32
{
    var at_0 : vec2<f32> = gl_fragcoord_0(position_5);
    return fract(at_0.x * 0.75487768650054932f + at_0.y * 0.56984031200408936f);
}

fn mesh_albedo_0( input_0 : VegOutput_0) -> vec3<f32>
{
    var t_0 : vec4<f32> = (textureSample((atlas_0), (atlas_sampler_0), (input_0.uv_0)));
    if(((t_0.w) < 0.33000001311302185f))
    {
        discard;
    }
    if(((smoothstep(veg_0.levels_0.y, veg_0.levels_0.z, length(input_0.eye_0))) > (dither_0(input_0.clip_1))))
    {
        discard;
    }
    return t_0.xyz;
}

fn mesh_normal_0( input_1 : VegOutput_0,  front_0 : bool) -> vec3<f32>
{
    var n_0 : vec3<f32> = normalize(input_1.eye_normal_0);
    var _S10 : vec3<f32>;
    if(front_0)
    {
        _S10 = n_0;
    }
    else
    {
        _S10 = - n_0;
    }
    return _S10;
}

fn mesh_ambient_0( n_1 : vec3<f32>,  shade_4 : f32) -> vec3<f32>
{
    return mix(veg_0.ground_ambient_0.xyz, veg_0.sky_ambient_0.xyz, vec3<f32>(clamp(dot(n_1, veg_0.up_eye_0.xyz) * 0.5f + 0.5f, 0.0f, 1.0f))) * vec3<f32>(mix(0.55000001192092896f, 1.0f, shade_4));
}

fn mesh_light_0( albedo_0 : vec3<f32>,  input_2 : VegOutput_0,  front_1 : bool) -> vec3<f32>
{
    var n_2 : vec3<f32> = mesh_normal_0(input_2, front_1);
    return albedo_0 * (mesh_ambient_0(n_2, input_2.shade_0) + veg_0.sun_color_0.xyz * vec3<f32>(max(dot(n_2, - veg_0.sun_dir_eye_0.xyz), 0.0f)) * vec3<f32>(input_2.shade_0));
}

fn ld_fogged_0( color_0 : vec3<f32>,  eye_distance_0 : f32,  display_2 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var mode_0 : i32 = i32((*display_2).fog_mode_0.x + 0.5f);
    var _S11 : vec4<f32> = (*display_2).fog_0;
    var density_0 : f32 = (*display_2).fog_0.w;
    var _S12 : bool;
    if((mode_0 <= i32(0)))
    {
        _S12 = true;
    }
    else
    {
        _S12 = (density_0 <= 0.0f);
    }
    if(_S12)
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
            if((clear_0 > 0.0f))
            {
                fog_1 = 1.0f - exp(- reach_0 / max(clear_0, 9.99999997475242708e-07f));
            }
            else
            {
                fog_1 = 1.0f;
            }
        }
    }
    return mix(color_0, _S11.xyz, vec3<f32>(clamp(fog_1, 0.0f, 1.0f)));
}

fn tone_aces_narkowicz_0( x_0 : vec3<f32>) -> vec3<f32>
{
    return clamp(x_0 * (vec3<f32>(2.5099999904632568f) * x_0 + vec3<f32>(0.029999999329447746f)) / (x_0 * (vec3<f32>(2.4300000667572021f) * x_0 + vec3<f32>(0.5899999737739563f)) + vec3<f32>(0.14000000059604645f)), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_aces_hill_0( x_1 : vec3<f32>) -> vec3<f32>
{
    var v_0 : vec3<f32> = (((mat3x3<f32>(0.59719002246856689f, 0.075999997556209564f, 0.028400000184774399f, 0.35457998514175415f, 0.9083399772644043f, 0.1338299959897995f, 0.048229999840259552f, 0.01565999910235405f, 0.83776998519897461f)) * (x_1)));
    return clamp((((mat3x3<f32>(1.6047500371932983f, -0.10208000242710114f, -0.0032699999865144491f, -0.53108000755310059f, 1.1081299781799316f, -0.072760000824928284f, -0.073669999837875366f, -0.0060499999672174454f, 1.0760200023651123f)) * ((v_0 * (v_0 + vec3<f32>(0.024578599259257317f)) - vec3<f32>(9.053700341610238e-05f)) / (v_0 * (vec3<f32>(0.98372900485992432f) * v_0 + vec3<f32>(0.43295100331306458f)) + vec3<f32>(0.23808099329471588f))))), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_khronos_neutral_0( input_3 : vec3<f32>) -> vec3<f32>
{
    var _S13 : f32 = min(input_3.x, min(input_3.y, input_3.z));
    var offset_0 : f32;
    if((_S13 < 0.079999998211860657f))
    {
        offset_0 = _S13 - 6.25f * _S13 * _S13;
    }
    else
    {
        offset_0 = 0.039999999105930328f;
    }
    var color_1 : vec3<f32> = input_3 - vec3<f32>(offset_0);
    var _S14 : f32 = max(color_1.x, max(color_1.y, color_1.z));
    if((_S14 < 0.75999999046325684f))
    {
        return color_1;
    }
    var new_peak_0 : f32 = 1.0f - 0.057600002735853195f / (_S14 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_1 * vec3<f32>((new_peak_0 / _S14)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S14 - new_peak_0) + 1.0f))));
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
    return select(pow((c_1 + vec3<f32>(0.054999999701976776f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.4000000953674316f)), c_1 / vec3<f32>(12.920000076293945f), (c_1 <= vec3<f32>(0.040449999272823334f)));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_1 : i32) -> vec3<f32>
{
    var _S15 : vec3<f32> = vec3<f32>(0.0f);
    var _S16 : vec3<f32> = vec3<f32>(1.0f);
    var y_0 : vec3<f32> = clamp(shown_0, _S15, _S16);
    if(code_1 == i32(1))
    {
        var _S17 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.4300000667572021f) * _S17 - vec3<f32>(2.5099999904632568f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * _S17 - vec3<f32>(0.029999999329447746f);
        return (- qb_0 - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * _S17), _S15))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S18 : bool;
    if(code_1 == i32(2))
    {
        _S18 = true;
    }
    else
    {
        _S18 = code_1 == i32(3);
    }
    if(_S18)
    {
        var f_0 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.059268690645694733f, 0.0059619010426104069f, 0.31118676066398621f, 0.93143647909164429f, 0.063929013907909393f, 0.045775458216667175f, 0.0092949159443378448f, 0.9301183819770813f)) * (y_0))), _S15, _S16);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_0;
        var qb_1 : vec3<f32> = vec3<f32>(0.024578599259257317f) - vec3<f32>(0.43295100331306458f) * f_0;
        var x_4 : vec3<f32> = (((mat3x3<f32>(1.7647409439086914f, -0.14702785015106201f, -0.036336831748485565f, -0.67577767372131348f, 1.1602514982223511f, -0.16243644058704376f, -0.08896329253911972f, -0.013223660178482533f, 1.1987732648849487f)) * ((- qb_1 + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * - (vec3<f32>(9.053700341610238e-05f) + vec3<f32>(0.23808099329471588f) * f_0), _S15))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_1 == i32(3))
        {
            return x_4 * vec3<f32>(0.60000002384185791f);
        }
        return x_4;
    }
    if(code_1 == i32(4))
    {
        var _S19 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var _S20 : f32 = max(_S19.x, max(_S19.y, _S19.z));
        var color_2 : vec3<f32>;
        if((_S20 >= 0.75999999046325684f))
        {
            var peak_0 : f32 = 0.057600002735853195f / (1.0f - _S20) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S20) + 1.0f);
            color_2 = (_S19 - vec3<f32>((g_0 * _S20))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S20));
        }
        else
        {
            color_2 = _S19;
        }
        var _S21 : f32 = max(min(color_2.x, min(color_2.y, color_2.z)), 0.0f);
        var _S22 : f32 = _S21 + 0.039999999105930328f;
        var original_0 : f32;
        if((_S21 < 0.039999999105930328f))
        {
            original_0 = sqrt(_S21 / 6.25f);
        }
        else
        {
            original_0 = _S22;
        }
        return color_2 + vec3<f32>((original_0 - _S21));
    }
    return y_0;
}

fn ld_untoned_0( shown_1 : vec3<f32>,  display_4 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var y_1 : vec3<f32> = clamp(shown_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var _S23 : vec4<f32> = (*display_4).display_0;
    var y_2 : vec3<f32>;
    if((((*display_4).display_0.z) > 0.5f))
    {
        y_2 = ld_srgb_to_linear_0(y_1);
    }
    else
    {
        y_2 = y_1;
    }
    return untone_curve_0(y_2, i32(_S23.y + 0.5f));
}

fn ld_finish_0( color_in_0 : vec3<f32>,  eye_distance_1 : f32,  display_5 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var _S24 : vec4<f32> = (*display_5).fog_mode_0;
    var mode_1 : i32 = i32((*display_5).fog_mode_0.x + 0.5f);
    var color_3 : vec3<f32>;
    if(mode_1 == i32(1))
    {
        var _S25 : vec3<f32> = ld_fogged_0(color_in_0, eye_distance_1, &((*display_5)));
        color_3 = _S25;
    }
    else
    {
        color_3 = color_in_0;
    }
    var _S26 : vec3<f32> = ld_tone_curve_0(color_3 * vec3<f32>((*display_5).display_0.x), &((*display_5)));
    var shown_2 : vec3<f32> = pow(max(_S26, vec3<f32>(0.0f)), vec3<f32>(0.45454543828964233f));
    var shown_3 : vec3<f32>;
    if((mode_1 > i32(1)))
    {
        var _S27 : vec3<f32> = ld_fogged_0(shown_2, eye_distance_1, &((*display_5)));
        shown_3 = _S27;
    }
    else
    {
        shown_3 = shown_2;
    }
    if(((_S24.y) > 0.5f))
    {
        var _S28 : vec3<f32> = ld_untoned_0(shown_3, &((*display_5)));
        shown_3 = _S28;
    }
    return shown_3;
}

fn lit_finish_0( color_4 : vec3<f32>,  eye_3 : vec3<f32>) -> vec4<f32>
{
    var _S29 : f32 = length(eye_3);
    var _S30 : LayerDisplay_std140_0 = veg_0.display_1;
    var _S31 : vec3<f32> = ld_finish_0(color_4, _S29, &(_S30));
    return vec4<f32>(_S31, 1.0f);
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_4 : vec2<f32>,
    @location(1) eye_4 : vec3<f32>,
    @location(2) eye_normal_1 : vec3<f32>,
    @location(3) shade_5 : f32,
    @location(4) height_1 : f32,
};

@fragment
fn mesh_fragment( _S32 : pixelInput_0, @builtin(front_facing) front_2 : bool, @invariant @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_0
{
    var _S33 : VegOutput_0 = VegOutput_0( clip_2, _S32.uv_4, _S32.eye_4, _S32.eye_normal_1, _S32.shade_5, _S32.height_1 );
    var _S34 : vec3<f32> = mesh_albedo_0(_S33);
    var _S35 : pixelOutput_0 = pixelOutput_0( lit_finish_0(mesh_light_0(_S34, _S33, front_2), _S32.eye_4) );
    return _S35;
}

fn clump_albedo_0( input_4 : VegOutput_0) -> vec3<f32>
{
    var t_1 : vec4<f32> = (textureSample((atlas_0), (atlas_sampler_0), (input_4.uv_0)));
    if(((t_1.w) < 0.33000001311302185f))
    {
        discard;
    }
    var d_0 : f32 = length(input_4.eye_0);
    var dth_0 : f32 = dither_0(input_4.clip_1);
    var _S36 : bool;
    if(((veg_0.fades_0.w) > 0.0f))
    {
        _S36 = ((1.0f - smoothstep(veg_0.fades_0.z, veg_0.fades_0.w, d_0)) >= dth_0);
    }
    else
    {
        _S36 = false;
    }
    if(_S36)
    {
        discard;
    }
    if(((1.0f - smoothstep(veg_0.fades_0.x, veg_0.fades_0.y, d_0)) < dth_0))
    {
        discard;
    }
    return t_1.xyz;
}

struct pixelOutput_1
{
    @location(0) output_1 : vec4<f32>,
};

struct pixelInput_1
{
    @location(0) uv_5 : vec2<f32>,
    @location(1) eye_5 : vec3<f32>,
    @location(2) eye_normal_2 : vec3<f32>,
    @location(3) shade_6 : f32,
    @location(4) height_2 : f32,
};

@fragment
fn clump_fragment( _S37 : pixelInput_1, @builtin(front_facing) front_3 : bool, @invariant @builtin(position) clip_3 : vec4<f32>) -> pixelOutput_1
{
    var _S38 : VegOutput_0 = VegOutput_0( clip_3, _S37.uv_5, _S37.eye_5, _S37.eye_normal_2, _S37.shade_6, _S37.height_2 );
    var _S39 : vec3<f32> = clump_albedo_0(_S38);
    var _S40 : pixelOutput_1 = pixelOutput_1( lit_finish_0(mesh_light_0(_S39, _S38, front_3), _S37.eye_5) );
    return _S40;
}

fn octahedral_fold_0( code_2 : vec2<f32>) -> vec2<f32>
{
    var _S41 : vec2<f32> = vec2<f32>(1.0f);
    return (_S41 - abs(code_2.yx)) * select(vec2<f32>(-1.0f), _S41, (code_2 >= vec2<f32>(0.0f)));
}

fn encode_normal_octahedral_0( normal_3 : vec3<f32>) -> vec2<f32>
{
    var n_3 : vec3<f32> = normal_3 / vec3<f32>((abs(normal_3.x) + abs(normal_3.y) + abs(normal_3.z)));
    if(((n_3.z) >= 0.0f))
    {
        return n_3.xy;
    }
    return octahedral_fold_0(n_3.xy);
}

struct LayerGBuffer_0
{
    @location(0) colour_0 : vec4<f32>,
    @location(1) normal_4 : vec4<f32>,
    @location(2) surface_0 : vec4<f32>,
    @location(3) diffuse_0 : vec4<f32>,
    @location(4) specular_0 : vec4<f32>,
    @location(5) weight_0 : vec4<f32>,
};

fn layer_gbuffer_0( normal_5 : vec3<f32>,  roughness_0 : f32,  albedo_1 : vec3<f32>,  ambient_0 : vec3<f32>) -> LayerGBuffer_0
{
    var result_2 : LayerGBuffer_0;
    result_2.colour_0 = vec4<f32>(albedo_1, 1.0f);
    result_2.normal_4 = vec4<f32>(encode_normal_octahedral_0(normal_5), 0.0f, 1.0f);
    result_2.surface_0 = vec4<f32>(roughness_0, 0.0f, 0.0039215688593685627f, clamp(dot(albedo_1, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f)), 0.0f, 1.0f));
    result_2.diffuse_0 = vec4<f32>(ambient_0, 1.0f);
    const _S42 : vec4<f32> = vec4<f32>(0.0f, 0.0f, 0.0f, 1.0f);
    result_2.specular_0 = _S42;
    result_2.weight_0 = _S42;
    return result_2;
}

fn mesh_gbuffer_0( albedo_2 : vec3<f32>,  input_5 : VegOutput_0,  front_4 : bool) -> LayerGBuffer_0
{
    var n_4 : vec3<f32> = mesh_normal_0(input_5, front_4);
    return layer_gbuffer_0(n_4, 0.89999997615814209f, albedo_2, mesh_ambient_0(n_4, input_5.shade_0) * vec3<f32>(veg_0.display_1.display_0.x));
}

struct pixelInput_2
{
    @location(0) uv_6 : vec2<f32>,
    @location(1) eye_6 : vec3<f32>,
    @location(2) eye_normal_3 : vec3<f32>,
    @location(3) shade_7 : f32,
    @location(4) height_3 : f32,
};

@fragment
fn mesh_fragment_gbuffer( _S43 : pixelInput_2, @builtin(front_facing) front_5 : bool, @invariant @builtin(position) clip_4 : vec4<f32>) -> LayerGBuffer_0
{
    var _S44 : VegOutput_0 = VegOutput_0( clip_4, _S43.uv_6, _S43.eye_6, _S43.eye_normal_3, _S43.shade_7, _S43.height_3 );
    var _S45 : vec3<f32> = mesh_albedo_0(_S44);
    return mesh_gbuffer_0(_S45, _S44, front_5);
}

struct pixelInput_3
{
    @location(0) uv_7 : vec2<f32>,
    @location(1) eye_7 : vec3<f32>,
    @location(2) eye_normal_4 : vec3<f32>,
    @location(3) shade_8 : f32,
    @location(4) height_4 : f32,
};

@fragment
fn clump_fragment_gbuffer( _S46 : pixelInput_3, @builtin(front_facing) front_6 : bool, @invariant @builtin(position) clip_5 : vec4<f32>) -> LayerGBuffer_0
{
    var _S47 : VegOutput_0 = VegOutput_0( clip_5, _S46.uv_7, _S46.eye_7, _S46.eye_normal_4, _S46.shade_8, _S46.height_4 );
    var _S48 : vec3<f32> = clump_albedo_0(_S47);
    return mesh_gbuffer_0(_S48, _S47, front_6);
}

struct pixelOutput_2
{
    @location(0) output_2 : vec4<f32>,
};

struct pixelInput_4
{
    @location(0) uv_8 : vec2<f32>,
    @location(1) eye_8 : vec3<f32>,
    @location(2) eye_normal_5 : vec3<f32>,
    @location(3) shade_9 : f32,
    @location(4) height_5 : f32,
};

@fragment
fn card_fragment( _S49 : pixelInput_4, @invariant @builtin(position) clip_6 : vec4<f32>) -> pixelOutput_2
{
    var t_2 : vec4<f32> = (textureSample((atlas_0), (atlas_sampler_0), (_S49.uv_8)));
    if(((t_2.w) < 0.40000000596046448f))
    {
        discard;
    }
    var dth_1 : f32 = dither_0(clip_6);
    if(((veg_0.card_0.y) > 0.5f))
    {
        if(((smoothstep(veg_0.levels_0.y, veg_0.levels_0.z, length(_S49.eye_8))) < dth_1))
        {
            discard;
        }
    }
    else
    {
        if(((veg_0.card_0.z) > 0.5f))
        {
            var dd_0 : f32 = length(_S49.eye_8);
            var fout_0 : f32 = smoothstep(veg_0.card_0.z, veg_0.card_0.z * 0.85000002384185791f, dd_0);
            var fin_0 : f32;
            if(((veg_0.card_0.w) > 0.5f))
            {
                fin_0 = smoothstep(veg_0.card_0.w * 0.60000002384185791f, veg_0.card_0.w, dd_0);
            }
            else
            {
                fin_0 = 1.0f;
            }
            if(((min(fin_0, fout_0)) < dth_1))
            {
                discard;
            }
        }
    }
    var _S50 : pixelOutput_2 = pixelOutput_2( lit_finish_0(t_2.xyz * (mix(veg_0.ground_ambient_0.xyz, veg_0.sky_ambient_0.xyz, vec3<f32>(clamp(_S49.height_5, 0.0f, 1.0f))) * vec3<f32>(mix(0.55000001192092896f, 1.0f, _S49.shade_9)) + veg_0.sun_color_0.xyz * vec3<f32>(veg_0.levels_0.x) * vec3<f32>(_S49.shade_9)), _S49.eye_8) );
    return _S50;
}

struct vertexInput_2
{
    @location(0) position_6 : vec3<f32>,
    @location(1) normal_6 : vec3<f32>,
    @location(2) uv_9 : vec2<f32>,
    @location(3) inst_4 : vec4<f32>,
    @location(4) scale_4 : f32,
    @location(5) shade_10 : f32,
};

@vertex
fn mesh_depth_vertex( _S51 : vertexInput_2) -> VegOutput_0
{
    return mesh_place_0(_S51.position_6, _S51.normal_6, _S51.uv_9, _S51.inst_4, _S51.scale_4, _S51.shade_10);
}

struct pixelInput_5
{
    @location(0) uv_10 : vec2<f32>,
    @location(1) eye_9 : vec3<f32>,
    @location(2) eye_normal_6 : vec3<f32>,
    @location(3) shade_11 : f32,
    @location(4) height_6 : f32,
};

@fragment
fn mesh_depth_fragment( _S52 : pixelInput_5, @invariant @builtin(position) clip_7 : vec4<f32>)
{
    if((((textureSample((atlas_0), (atlas_sampler_0), (_S52.uv_10))).w) < 0.33000001311302185f))
    {
        discard;
    }
    return;
}

