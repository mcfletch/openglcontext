@binding(0) @group(1) var scene_0 : texture_2d<f32>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Taa_std140_0
{
    @align(16) reproject_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) jitter_0 : vec4<f32>,
    @align(16) texel_0 : vec4<f32>,
    @align(16) clip_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> taa_0 : Taa_std140_0;
@binding(1) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(4) @group(1) var motion_0 : texture_2d<f32>;

@binding(2) @group(1) var history_0 : texture_2d<f32>;

@binding(3) @group(1) var history_sampler_0 : sampler;

fn isnan_0( x_0 : vec3<f32>) -> vec3<bool>
{
    return ((((bitcast<vec3<u32>>((x_0))) & (vec3<u32>(u32(2147483647))))) > vec3<u32>(u32(2139095040)));
}

fn isinf_0( x_1 : vec3<f32>) -> vec3<bool>
{
    return (((bitcast<vec3<u32>>((x_1))) & (vec3<u32>(u32(2147483647))))) == vec3<u32>(u32(2139095040));
}

fn isnan_1( x_2 : f32) -> bool
{
    var _S1 : u32 = (bitcast<u32>((x_2)));
    var _S2 : u32 = (_S1 & (u32(8388607)));
    var _S3 : bool;
    if(((((_S1 >> (u32(23)))) & (u32(255)))) == u32(255))
    {
        _S3 = _S2 != u32(0);
    }
    else
    {
        _S3 = false;
    }
    return _S3;
}

fn isinf_1( x_3 : f32) -> bool
{
    var _S4 : u32 = (bitcast<u32>((x_3)));
    var _S5 : u32 = (_S4 & (u32(8388607)));
    var _S6 : bool;
    if(((((_S4 >> (u32(23)))) & (u32(255)))) == u32(255))
    {
        _S6 = _S5 == u32(0);
    }
    else
    {
        _S6 = false;
    }
    return _S6;
}

fn isfinite_0( x_4 : f32) -> bool
{
    var _S7 : bool;
    if(isinf_1(x_4))
    {
        _S7 = true;
    }
    else
    {
        _S7 = isnan_1(x_4);
    }
    return !_S7;
}

fn isfinite_1( x_5 : vec3<f32>) -> vec3<bool>
{
    return !select(isnan_0(x_5), vec3<bool>(true), isinf_0(x_5));
}

struct Screen_0
{
    @builtin(position) clip_1 : vec4<f32>,
    @location(0) uv_0 : vec2<f32>,
};

@vertex
fn resolve_vertex(@builtin(vertex_index) index_0 : u32) -> Screen_0
{
    var _S8 : f32 = f32((((index_0 << (u32(1)))) & (u32(2))));
    var _S9 : f32 = f32((index_0 & (u32(2))));
    var p_0 : vec2<f32> = vec2<f32>(_S8, _S9);
    var result_0 : Screen_0;
    result_0.uv_0 = vec2<f32>(_S8, 1.0f - _S9);
    result_0.clip_1 = vec4<f32>(p_0 * vec2<f32>(2.0f) - vec2<f32>(1.0f), 0.0f, 1.0f);
    return result_0;
}

fn jitter_pixels_0() -> vec2<f32>
{
    return vec2<f32>(taa_0.jitter_0.x, - taa_0.jitter_0.y) * vec2<f32>(0.5f) / taa_0.texel_0.zw;
}

fn finite_colour_0( c_0 : vec3<f32>) -> vec3<f32>
{
    var _S10 : vec3<f32> = vec3<f32>(0.0f);
    return select(_S10, clamp(c_0, _S10, vec3<f32>(65000.0f)), isfinite_1(c_0));
}

fn scene_colour_0( pixel_0 : vec2<i32>,  last_0 : vec2<i32>) -> vec3<f32>
{
    var _S11 : vec3<i32> = vec3<i32>(clamp(pixel_0, vec2<i32>(i32(0)), last_0), i32(0));
    return finite_colour_0((textureLoad((scene_0), ((_S11)).xy, ((_S11)).z)).xyz);
}

fn compress_0( c_1 : vec3<f32>) -> vec3<f32>
{
    return c_1 / vec3<f32>((1.0f + dot(c_1, vec3<f32>(0.25f, 0.5f, 0.25f))));
}

struct Gathered_0
{
     colour_0 : vec3<f32>,
     total_0 : f32,
};

fn gather_0( base_0 : vec2<i32>,  at_0 : vec2<f32>,  last_1 : vec2<i32>) -> Gathered_0
{
    var x_6 : i32;
    var colours_0 : array<vec3<f32>, i32(16)>;
    var distances_0 : array<f32, i32(16)>;
    var _S12 : vec2<f32> = jitter_pixels_0();
    var nearest_distance_0 : f32 = 1.0e+09f;
    var y_0 : i32 = i32(0);
    loop
    {
        if((y_0 < i32(4)))
        {
        }
        else
        {
            break;
        }
        x_6 = i32(0);
        loop
        {
            if((x_6 < i32(4)))
            {
            }
            else
            {
                break;
            }
            var pixel_1 : vec2<i32> = base_0 + vec2<i32>(x_6 - i32(1), y_0 - i32(1));
            var d_0 : vec2<f32> = vec2<f32>(pixel_1) + vec2<f32>(0.5f) - _S12 - at_0;
            var _S13 : i32 = y_0 * i32(4) + x_6;
            colours_0[_S13] = compress_0(scene_colour_0(pixel_1, last_1));
            var _S14 : f32 = dot(d_0, d_0);
            distances_0[_S13] = _S14;
            var _S15 : f32 = min(nearest_distance_0, _S14);
            var _S16 : i32 = x_6 + i32(1);
            nearest_distance_0 = _S15;
            x_6 = _S16;
        }
        y_0 = y_0 + i32(1);
    }
    var sum_0 : vec3<f32> = vec3<f32>(0.0f);
    var relative_0 : f32 = 0.0f;
    var total_1 : f32 = 0.0f;
    x_6 = i32(0);
    loop
    {
        if((x_6 < i32(16)))
        {
        }
        else
        {
            break;
        }
        var w_0 : f32 = exp(- (distances_0[x_6] - nearest_distance_0) * taa_0.clip_0.y);
        var _S17 : vec3<f32> = sum_0 + colours_0[x_6] * vec3<f32>(w_0);
        var _S18 : f32 = relative_0 + w_0;
        var _S19 : f32 = total_1 + exp(- distances_0[x_6] * taa_0.clip_0.y);
        var _S20 : i32 = x_6 + i32(1);
        sum_0 = _S17;
        relative_0 = _S18;
        total_1 = _S19;
        x_6 = _S20;
    }
    var gathered_0 : Gathered_0;
    gathered_0.colour_0 = sum_0 / vec3<f32>(relative_0);
    gathered_0.total_0 = total_1;
    return gathered_0;
}

fn to_ycocg_0( c_2 : vec3<f32>) -> vec3<f32>
{
    return vec3<f32>(dot(c_2, vec3<f32>(0.25f, 0.5f, 0.25f)), dot(c_2, vec3<f32>(0.5f, 0.0f, -0.5f)), dot(c_2, vec3<f32>(-0.25f, 0.5f, -0.25f)));
}

fn from_ycocg_0( c_3 : vec3<f32>) -> vec3<f32>
{
    var _S21 : f32 = c_3.x;
    var _S22 : f32 = c_3.y;
    var _S23 : f32 = c_3.z;
    return vec3<f32>(_S21 + _S22 - _S23, _S21 + _S23, _S21 - _S22 - _S23);
}

fn expand_0( c_4 : vec3<f32>) -> vec3<f32>
{
    return c_4 / vec3<f32>(max(1.0f - dot(c_4, vec3<f32>(0.25f, 0.5f, 0.25f)), 9.9999997473787516e-05f));
}

fn finite_colour_1( c_5 : vec4<f32>) -> vec4<f32>
{
    var _S24 : vec3<f32> = finite_colour_0(c_5.xyz);
    var _S25 : f32 = c_5.w;
    var _S26 : f32;
    if(isfinite_0(_S25))
    {
        _S26 = _S25;
    }
    else
    {
        _S26 = 0.0f;
    }
    return vec4<f32>(_S24, _S26);
}

fn history_sample_0( u_0 : f32,  v_0 : f32) -> vec4<f32>
{
    return finite_colour_1((textureSampleLevel((history_0), (history_sampler_0), (vec2<f32>(u_0, v_0)), (0.0f))));
}

fn history_at_0( uvp_0 : vec2<f32>) -> vec4<f32>
{
    var _S27 : vec2<f32> = vec2<f32>(1.0f);
    var size_0 : vec2<f32> = _S27 / taa_0.texel_0.xy;
    var position_0 : vec2<f32> = uvp_0 * size_0;
    var _S28 : vec2<f32> = vec2<f32>(0.5f);
    var centre_0 : vec2<f32> = floor(position_0 - _S28) + _S28;
    var f_0 : vec2<f32> = position_0 - centre_0;
    var _S29 : vec2<f32> = _S28 * f_0;
    var _S30 : vec2<f32> = vec2<f32>(-0.5f);
    var w0_0 : vec2<f32> = f_0 * (_S30 + f_0 * (_S27 - _S29));
    var _S31 : vec2<f32> = f_0 * f_0;
    var _S32 : vec2<f32> = vec2<f32>(1.5f) * f_0;
    var _S33 : vec2<f32> = vec2<f32>(2.0f);
    var w2_0 : vec2<f32> = f_0 * (_S28 + f_0 * (_S33 - _S32));
    var w3_0 : vec2<f32> = _S31 * (_S30 + _S29);
    var w12_0 : vec2<f32> = _S27 + _S31 * (vec2<f32>(-2.5f) + _S32) + w2_0;
    var t12_0 : vec2<f32> = (centre_0 + w2_0 / w12_0) / size_0;
    var t0_0 : vec2<f32> = (centre_0 - _S27) / size_0;
    var t3_0 : vec2<f32> = (centre_0 + _S33) / size_0;
    var _S34 : f32 = w12_0.x;
    var a_0 : f32 = _S34 * w0_0.y;
    var _S35 : f32 = w12_0.y;
    var b_0 : f32 = w0_0.x * _S35;
    var c_6 : f32 = _S34 * _S35;
    var d_1 : f32 = w3_0.x * _S35;
    var e_0 : f32 = _S34 * w3_0.y;
    var _S36 : f32 = t12_0.x;
    var _S37 : f32 = t12_0.y;
    return max((history_sample_0(_S36, t0_0.y) * vec4<f32>(a_0) + history_sample_0(t0_0.x, _S37) * vec4<f32>(b_0) + history_sample_0(_S36, _S37) * vec4<f32>(c_6) + history_sample_0(t3_0.x, _S37) * vec4<f32>(d_1) + history_sample_0(_S36, t3_0.y) * vec4<f32>(e_0)) / vec4<f32>((a_0 + b_0 + c_6 + d_1 + e_0)), vec4<f32>(0.0f));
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
fn resolve_fragment( _S38 : pixelInput_0, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_0
{
    var nearest_0 : f32;
    var _S39 : vec2<i32> = vec2<i32>(floor(clip_2.xy));
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((scene_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    var scene_size_0 : vec2<i32> = vec2<i32>(i32(width_0), i32(height_0));
    var last_2 : vec2<i32> = scene_size_0 - vec2<i32>(i32(1));
    var _S40 : vec2<f32> = vec2<f32>(0.5f);
    var uv_out_0 : vec2<f32> = (vec2<f32>(_S39) + _S40) * taa_0.texel_0.xy;
    var at_1 : vec2<f32> = uv_out_0 * vec2<f32>(scene_size_0);
    var _S41 : vec2<i32> = vec2<i32>(i32(0));
    var centre_1 : vec2<i32> = clamp(vec2<i32>(floor(at_1)), _S41, last_2);
    var upscaling_0 : bool;
    if((taa_0.texel_0.z) != (taa_0.texel_0.x))
    {
        upscaling_0 = true;
    }
    else
    {
        upscaling_0 = (taa_0.texel_0.w) != (taa_0.texel_0.y);
    }
    var weights_0 : f32;
    var current_0 : vec3<f32>;
    if(upscaling_0)
    {
        var gathered_1 : Gathered_0 = gather_0(vec2<i32>(floor(at_1 + jitter_pixels_0())), at_1, last_2);
        var _S42 : vec3<f32> = to_ycocg_0(gathered_1.colour_0);
        weights_0 = gathered_1.total_0;
        current_0 = _S42;
    }
    else
    {
        var _S43 : vec3<f32> = to_ycocg_0(compress_0(scene_colour_0(centre_1, last_2)));
        weights_0 = 1.0f;
        current_0 = _S43;
    }
    var fresh_alpha_0 : f32;
    if(upscaling_0)
    {
        fresh_alpha_0 = min(weights_0, taa_0.clip_0.z);
    }
    else
    {
        fresh_alpha_0 = 1.0f;
    }
    if(((taa_0.jitter_0.z) < 0.5f))
    {
        var _S44 : pixelOutput_0 = pixelOutput_0( vec4<f32>(expand_0(from_ycocg_0(current_0)), fresh_alpha_0) );
        return _S44;
    }
    var _S45 : vec3<f32> = vec3<f32>(0.0f);
    var m1_0 : vec3<f32> = _S45;
    var m2_0 : vec3<f32> = _S45;
    var nearest_1 : f32 = 2.0f;
    var nearest_pixel_0 : vec2<i32> = centre_1;
    var y_1 : i32 = i32(-1);
    loop
    {
        if((y_1 <= i32(1)))
        {
        }
        else
        {
            break;
        }
        nearest_0 = nearest_1;
        var nearest_pixel_1 : vec2<i32> = nearest_pixel_0;
        var x_7 : i32 = i32(-1);
        loop
        {
            if((x_7 <= i32(1)))
            {
            }
            else
            {
                break;
            }
            var pixel_at_0 : vec2<i32> = clamp(centre_1 + vec2<i32>(x_7, y_1), _S41, last_2);
            var c_7 : vec3<f32> = to_ycocg_0(compress_0(scene_colour_0(pixel_at_0, last_2)));
            var _S46 : vec3<f32> = m1_0 + c_7;
            var _S47 : vec3<f32> = m2_0 + c_7 * c_7;
            var _S48 : vec3<i32> = vec3<i32>(pixel_at_0, i32(0));
            var z_0 : f32 = (textureLoad((scene_depth_0), ((_S48)).xy, ((_S48)).z));
            if((z_0 < nearest_0))
            {
                nearest_0 = z_0;
                nearest_pixel_1 = pixel_at_0;
            }
            var _S49 : i32 = x_7 + i32(1);
            m1_0 = _S46;
            m2_0 = _S47;
            x_7 = _S49;
        }
        var _S50 : i32 = y_1 + i32(1);
        nearest_1 = nearest_0;
        nearest_pixel_0 = nearest_pixel_1;
        y_1 = _S50;
    }
    var _S51 : vec3<f32> = vec3<f32>(9.0f);
    var m1_1 : vec3<f32> = m1_0 / _S51;
    var sigma_0 : vec3<f32> = sqrt(max(m2_0 / _S51 - m1_1 * m1_1, _S45));
    var p_1 : vec2<f32> = (vec2<f32>(nearest_pixel_0) + _S40) * taa_0.texel_0.zw;
    var ndc_0 : vec2<f32> = vec2<f32>(p_1.x * 2.0f - 1.0f, 1.0f - p_1.y * 2.0f) - taa_0.jitter_0.xy;
    var before_0 : vec4<f32> = (((vec4<f32>(ndc_0, nearest_1 * 2.0f - 1.0f, 1.0f)) * (mat4x4<f32>(taa_0.reproject_0.data_0[i32(0)][i32(0)], taa_0.reproject_0.data_0[i32(1)][i32(0)], taa_0.reproject_0.data_0[i32(2)][i32(0)], taa_0.reproject_0.data_0[i32(3)][i32(0)], taa_0.reproject_0.data_0[i32(0)][i32(1)], taa_0.reproject_0.data_0[i32(1)][i32(1)], taa_0.reproject_0.data_0[i32(2)][i32(1)], taa_0.reproject_0.data_0[i32(3)][i32(1)], taa_0.reproject_0.data_0[i32(0)][i32(2)], taa_0.reproject_0.data_0[i32(1)][i32(2)], taa_0.reproject_0.data_0[i32(2)][i32(2)], taa_0.reproject_0.data_0[i32(3)][i32(2)], taa_0.reproject_0.data_0[i32(0)][i32(3)], taa_0.reproject_0.data_0[i32(1)][i32(3)], taa_0.reproject_0.data_0[i32(2)][i32(3)], taa_0.reproject_0.data_0[i32(3)][i32(3)]))));
    var _S52 : f32 = before_0.w;
    var _S53 : vec2<f32> = before_0.xy / vec2<f32>(_S52) - ndc_0;
    var moved_0 : vec2<f32>;
    if(((taa_0.clip_0.w) > 0.5f))
    {
        var _S54 : vec3<i32> = vec3<i32>(nearest_pixel_0, i32(0));
        var own_0 : vec4<f32> = (textureLoad((motion_0), ((_S54)).xy, ((_S54)).z));
        if(((own_0.w) > 0.5f))
        {
            moved_0 = - own_0.xy;
            nearest_0 = 1.0f;
        }
        else
        {
            moved_0 = _S53;
            nearest_0 = _S52;
        }
    }
    else
    {
        moved_0 = _S53;
        nearest_0 = _S52;
    }
    var uv_previous_0 : vec2<f32> = uv_out_0 + vec2<f32>(moved_0.x, - moved_0.y) * _S40;
    var _S55 : bool;
    if((nearest_0 <= 0.0f))
    {
        _S55 = true;
    }
    else
    {
        _S55 = (any(((uv_previous_0 < vec2<f32>(0.0f)))));
    }
    if(_S55)
    {
        _S55 = true;
    }
    else
    {
        _S55 = (any(((uv_previous_0 > vec2<f32>(1.0f)))));
    }
    if(_S55)
    {
        var _S56 : pixelOutput_0 = pixelOutput_0( vec4<f32>(expand_0(from_ycocg_0(current_0)), fresh_alpha_0) );
        return _S56;
    }
    var stored_0 : vec4<f32> = history_at_0(uv_previous_0);
    var h_0 : vec3<f32> = to_ycocg_0(compress_0(stored_0.xyz));
    var offset_0 : vec3<f32> = h_0 - m1_1;
    var scaled_0 : vec3<f32> = abs(offset_0) / max(sigma_0 * vec3<f32>(taa_0.clip_0.x), vec3<f32>(9.9999997473787516e-05f));
    var _S57 : f32 = max(scaled_0.x, max(scaled_0.y, scaled_0.z));
    var trust_0 : f32;
    var h_1 : vec3<f32>;
    if((_S57 > 1.0f))
    {
        var _S58 : f32 = 1.0f / _S57;
        h_1 = m1_1 + offset_0 / vec3<f32>(_S57);
        trust_0 = _S58;
    }
    else
    {
        h_1 = h_0;
        trust_0 = 1.0f;
    }
    if(!upscaling_0)
    {
        var _S59 : pixelOutput_0 = pixelOutput_0( vec4<f32>(expand_0(from_ycocg_0(mix(h_1, current_0, vec3<f32>(taa_0.jitter_0.w)))), 1.0f) );
        return _S59;
    }
    var _S60 : f32 = min(stored_0.w, taa_0.clip_0.z) * trust_0 + weights_0;
    var _S61 : pixelOutput_0 = pixelOutput_0( vec4<f32>(expand_0(from_ycocg_0(mix(h_1, current_0, vec3<f32>((weights_0 / (_S60 + 9.99999997475242708e-07f)))))), _S60) );
    return _S61;
}

