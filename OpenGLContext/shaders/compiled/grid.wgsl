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

struct GridBlock_std140_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) clip_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) display_1 : LayerDisplay_std140_0,
};

@binding(0) @group(0) var<uniform> grid_0 : GridBlock_std140_0;
struct GridOutput_0
{
    @builtin(position) clip_1 : vec4<f32>,
    @location(0) color_0 : vec3<f32>,
    @location(1) eye_0 : vec3<f32>,
};

struct vertexInput_0
{
    @location(0) position_0 : vec3<f32>,
    @location(1) color_1 : vec3<f32>,
};

@vertex
fn grid_vertex( _S1 : vertexInput_0) -> GridOutput_0
{
    var eye_1 : vec4<f32> = (((vec4<f32>(_S1.position_0, 1.0f)) * (mat4x4<f32>(grid_0.model_view_0.data_0[i32(0)][i32(0)], grid_0.model_view_0.data_0[i32(1)][i32(0)], grid_0.model_view_0.data_0[i32(2)][i32(0)], grid_0.model_view_0.data_0[i32(3)][i32(0)], grid_0.model_view_0.data_0[i32(0)][i32(1)], grid_0.model_view_0.data_0[i32(1)][i32(1)], grid_0.model_view_0.data_0[i32(2)][i32(1)], grid_0.model_view_0.data_0[i32(3)][i32(1)], grid_0.model_view_0.data_0[i32(0)][i32(2)], grid_0.model_view_0.data_0[i32(1)][i32(2)], grid_0.model_view_0.data_0[i32(2)][i32(2)], grid_0.model_view_0.data_0[i32(3)][i32(2)], grid_0.model_view_0.data_0[i32(0)][i32(3)], grid_0.model_view_0.data_0[i32(1)][i32(3)], grid_0.model_view_0.data_0[i32(2)][i32(3)], grid_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_0 : GridOutput_0;
    result_0.clip_1 = (((eye_1) * (mat4x4<f32>(grid_0.clip_0.data_0[i32(0)][i32(0)], grid_0.clip_0.data_0[i32(1)][i32(0)], grid_0.clip_0.data_0[i32(2)][i32(0)], grid_0.clip_0.data_0[i32(3)][i32(0)], grid_0.clip_0.data_0[i32(0)][i32(1)], grid_0.clip_0.data_0[i32(1)][i32(1)], grid_0.clip_0.data_0[i32(2)][i32(1)], grid_0.clip_0.data_0[i32(3)][i32(1)], grid_0.clip_0.data_0[i32(0)][i32(2)], grid_0.clip_0.data_0[i32(1)][i32(2)], grid_0.clip_0.data_0[i32(2)][i32(2)], grid_0.clip_0.data_0[i32(3)][i32(2)], grid_0.clip_0.data_0[i32(0)][i32(3)], grid_0.clip_0.data_0[i32(1)][i32(3)], grid_0.clip_0.data_0[i32(2)][i32(3)], grid_0.clip_0.data_0[i32(3)][i32(3)]))));
    result_0.color_0 = _S1.color_1;
    result_0.eye_0 = eye_1.xyz;
    return result_0;
}

fn ld_fogged_0( color_2 : vec3<f32>,  eye_distance_0 : f32,  display_2 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var mode_0 : i32 = i32((*display_2).fog_mode_0.x + 0.5f);
    var _S2 : vec4<f32> = (*display_2).fog_0;
    var density_0 : f32 = (*display_2).fog_0.w;
    var _S3 : bool;
    if((mode_0 <= i32(0)))
    {
        _S3 = true;
    }
    else
    {
        _S3 = (density_0 <= 0.0f);
    }
    if(_S3)
    {
        return color_2;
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
    return mix(color_2, _S2.xyz, vec3<f32>(clamp(fog_1, 0.0f, 1.0f)));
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

fn tone_khronos_neutral_0( input_0 : vec3<f32>) -> vec3<f32>
{
    var _S4 : f32 = min(input_0.x, min(input_0.y, input_0.z));
    var offset_0 : f32;
    if((_S4 < 0.079999998211860657f))
    {
        offset_0 = _S4 - 6.25f * _S4 * _S4;
    }
    else
    {
        offset_0 = 0.039999999105930328f;
    }
    var color_3 : vec3<f32> = input_0 - vec3<f32>(offset_0);
    var _S5 : f32 = max(color_3.x, max(color_3.y, color_3.z));
    if((_S5 < 0.75999999046325684f))
    {
        return color_3;
    }
    var new_peak_0 : f32 = 1.0f - 0.057600002735853195f / (_S5 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_3 * vec3<f32>((new_peak_0 / _S5)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S5 - new_peak_0) + 1.0f))));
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

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) color_4 : vec3<f32>,
    @location(1) eye_2 : vec3<f32>,
};

@fragment
fn grid_fragment( _S6 : pixelInput_0, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_0
{
    var _S7 : f32 = length(_S6.eye_2);
    var _S8 : LayerDisplay_std140_0 = grid_0.display_1;
    var _S9 : vec3<f32> = ld_fogged_0(_S6.color_4, _S7, &(_S8));
    var color_5 : vec3<f32>;
    if(((grid_0.display_1.display_0.w) > 0.5f))
    {
        var _S10 : vec3<f32> = _S9 * vec3<f32>(grid_0.display_1.display_0.x);
        var _S11 : LayerDisplay_std140_0 = grid_0.display_1;
        var _S12 : vec3<f32> = ld_tone_curve_0(_S10, &(_S11));
        color_5 = clamp(_S12, vec3<f32>(0.0f), vec3<f32>(1.0f));
    }
    else
    {
        color_5 = _S9;
    }
    var _S13 : pixelOutput_0 = pixelOutput_0( vec4<f32>(color_5, 1.0f) );
    return _S13;
}

