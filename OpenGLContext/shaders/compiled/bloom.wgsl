struct Post_std140_0
{
    @align(16) settings_0 : vec4<f32>,
    @align(16) direction_0 : vec4<f32>,
    @align(16) bounds_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> post_0 : Post_std140_0;
@binding(1) @group(1) var image_sampler_0 : sampler;

@binding(0) @group(1) var image_0 : texture_2d<f32>;

@binding(2) @group(1) var glow_0 : texture_2d<f32>;

var<private> WEIGHTS_0 : array<f32, i32(5)> = array<f32, i32(5)>( 0.22702699899673462f, 0.19459399580955505f, 0.12162099778652191f, 0.05405399948358536f, 0.01621600054204464f );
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

fn tap_0( source_0 : texture_2d<f32>,  at_0 : vec2<f32>) -> vec3<f32>
{
    return (textureSampleLevel((source_0), (image_sampler_0), (clamp(at_0, post_0.bounds_0.xy, post_0.bounds_0.zw)), (0.0f))).xyz;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_1 : vec2<f32>,
};

@fragment
fn bright_fragment( _S3 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var c_0 : vec3<f32> = tap_0(image_0, _S3.uv_1);
    var _S4 : pixelOutput_0 = pixelOutput_0( vec4<f32>(c_0 * vec3<f32>(clamp((dot(c_0, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f)) - post_0.settings_0.x) / max(post_0.settings_0.x, 0.00100000004749745f), 0.0f, 1.0f)), 1.0f) );
    return _S4;
}

struct pixelOutput_1
{
    @location(0) output_1 : vec4<f32>,
};

struct pixelInput_1
{
    @location(0) uv_2 : vec2<f32>,
};

@fragment
fn blur_fragment( _S5 : pixelInput_1, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_1
{
    var _S6 : vec3<f32> = tap_0(image_0, _S5.uv_2) * vec3<f32>(0.22702699899673462f);
    var i_0 : i32 = i32(1);
    var c_1 : vec3<f32> = _S6;
    for(;;)
    {
        if(i_0 < i32(5))
        {
        }
        else
        {
            break;
        }
        var step_0 : vec2<f32> = post_0.direction_0.xy * vec2<f32>(f32(i_0));
        var _S7 : vec3<f32> = vec3<f32>(WEIGHTS_0[i_0]);
        var c_2 : vec3<f32> = c_1 + tap_0(image_0, _S5.uv_2 + step_0) * _S7 + tap_0(image_0, _S5.uv_2 - step_0) * _S7;
        i_0 = i_0 + i32(1);
        c_1 = c_2;
    }
    var _S8 : pixelOutput_1 = pixelOutput_1( vec4<f32>(c_1, 1.0f) );
    return _S8;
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

fn tone_khronos_neutral_0( input_0 : vec3<f32>) -> vec3<f32>
{
    var _S9 : f32 = min(input_0.x, min(input_0.y, input_0.z));
    var offset_0 : f32;
    if(_S9 < 0.07999999821186066f)
    {
        offset_0 = _S9 - 6.25f * _S9 * _S9;
    }
    else
    {
        offset_0 = 0.03999999910593033f;
    }
    var color_0 : vec3<f32> = input_0 - vec3<f32>(offset_0);
    var _S10 : f32 = max(color_0.x, max(color_0.y, color_0.z));
    if(_S10 < 0.75999999046325684f)
    {
        return color_0;
    }
    var new_peak_0 : f32 = 1.0f - 0.0576000027358532f / (_S10 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_0 * vec3<f32>((new_peak_0 / _S10)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S10 - new_peak_0) + 1.0f))));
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

fn srgb_encode_0( value_0 : vec3<f32>) -> vec3<f32>
{
    var c_3 : vec3<f32> = clamp(value_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(vec3<f32>(1.0549999475479126f) * pow(c_3, vec3<f32>(0.4166666567325592f)) - vec3<f32>(0.05499999970197678f), c_3 * vec3<f32>(12.92000007629394531f), c_3 <= vec3<f32>(0.00313080009073019f));
}

struct pixelOutput_2
{
    @location(0) output_2 : vec4<f32>,
};

struct pixelInput_2
{
    @location(0) uv_3 : vec2<f32>,
};

@fragment
fn composite_fragment( _S11 : pixelInput_2, @builtin(position) clip_3 : vec4<f32>) -> pixelOutput_2
{
    var shown_0 : vec3<f32> = tone_curve_0((textureSampleLevel((image_0), (image_sampler_0), (_S11.uv_3), (0.0f))).xyz + vec3<f32>(post_0.settings_0.y) * tap_0(glow_0, _S11.uv_3), i32(post_0.settings_0.z + 0.5f));
    var _S12 : vec3<f32> = clamp(shown_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var result_1 : vec3<f32>;
    if((post_0.settings_0.w) > 0.5f)
    {
        result_1 = srgb_encode_0(shown_0);
    }
    else
    {
        result_1 = _S12;
    }
    var _S13 : pixelOutput_2 = pixelOutput_2( vec4<f32>(result_1, 1.0f) );
    return _S13;
}

