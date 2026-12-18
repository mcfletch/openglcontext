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
    @align(16) glow_0 : vec4<f32>,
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

fn compress_0( c_1 : vec3<f32>) -> vec3<f32>
{
    return c_1 / vec3<f32>((1.0f + dot(c_1, vec3<f32>(0.25f, 0.5f, 0.25f))));
}

fn scene_compressed_0( pixel_0 : vec2<i32>,  last_0 : vec2<i32>) -> vec3<f32>
{
    var _S11 : vec3<i32> = vec3<i32>(clamp(pixel_0, vec2<i32>(i32(0)), last_0), i32(0));
    return compress_0(finite_colour_0((textureLoad((scene_0), ((_S11)).xy, ((_S11)).z)).xyz));
}

struct Gathered_0
{
     colour_0 : vec3<f32>,
     total_0 : f32,
};

fn gather_0( base_0 : vec2<i32>,  at_0 : vec2<f32>,  last_1 : vec2<i32>) -> Gathered_0
{
    var first_0 : vec2<f32> = vec2<f32>(base_0 - vec2<i32>(i32(1))) + vec2<f32>(0.5f) - jitter_pixels_0() - at_0;
    const _S12 : vec4<f32> = vec4<f32>(0.0f, 1.0f, 2.0f, 3.0f);
    var across_0 : vec4<f32> = vec4<f32>(first_0.x) + _S12;
    var down_0 : vec4<f32> = vec4<f32>(first_0.y) + _S12;
    var across_1 : vec4<f32> = across_0 * across_0;
    var down_1 : vec4<f32> = down_0 * down_0;
    var _S13 : f32 = min(min(across_1.x, across_1.y), min(across_1.z, across_1.w));
    var _S14 : f32 = min(min(down_1.x, down_1.y), min(down_1.z, down_1.w));
    var column_0 : vec4<f32> = exp(- (across_1 - vec4<f32>(_S13)) * vec4<f32>(taa_0.clip_0.y));
    var row_0 : vec4<f32> = exp(- (down_1 - vec4<f32>(_S14)) * vec4<f32>(taa_0.clip_0.y));
    var sum_0 : vec3<f32> = vec3<f32>(0.0f);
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
        var x_6 : i32 = i32(0);
        loop
        {
            if((x_6 < i32(4)))
            {
            }
            else
            {
                break;
            }
            var _S15 : vec3<f32> = sum_0 + scene_compressed_0(base_0 + vec2<i32>(x_6 - i32(1), y_0 - i32(1)), last_1) * vec3<f32>((column_0[x_6] * row_0[y_0]));
            var _S16 : i32 = x_6 + i32(1);
            sum_0 = _S15;
            x_6 = _S16;
        }
        y_0 = y_0 + i32(1);
    }
    var _S17 : vec4<f32> = vec4<f32>(1.0f);
    var relative_0 : f32 = dot(column_0, _S17) * dot(row_0, _S17);
    var gathered_0 : Gathered_0;
    gathered_0.colour_0 = sum_0 / vec3<f32>(relative_0);
    gathered_0.total_0 = relative_0 * exp(- (_S13 + _S14) * taa_0.clip_0.y);
    return gathered_0;
}

fn to_ycocg_0( c_2 : vec3<f32>) -> vec3<f32>
{
    return vec3<f32>(dot(c_2, vec3<f32>(0.25f, 0.5f, 0.25f)), dot(c_2, vec3<f32>(0.5f, 0.0f, -0.5f)), dot(c_2, vec3<f32>(-0.25f, 0.5f, -0.25f)));
}

fn from_ycocg_0( c_3 : vec3<f32>) -> vec3<f32>
{
    var _S18 : f32 = c_3.x;
    var _S19 : f32 = c_3.y;
    var _S20 : f32 = c_3.z;
    return vec3<f32>(_S18 + _S19 - _S20, _S18 + _S20, _S18 - _S19 - _S20);
}

fn expand_0( c_4 : vec3<f32>) -> vec3<f32>
{
    return c_4 / vec3<f32>(max(1.0f - dot(c_4, vec3<f32>(0.25f, 0.5f, 0.25f)), 9.9999997473787516e-05f));
}

fn scene_depth_at_0( pixel_1 : vec2<i32>) -> f32
{
    var _S21 : vec3<i32> = vec3<i32>(pixel_1, i32(0));
    return (textureLoad((scene_depth_0), ((_S21)).xy, ((_S21)).z));
}

fn finite_colour_1( c_5 : vec4<f32>) -> vec4<f32>
{
    var _S22 : vec3<f32> = finite_colour_0(c_5.xyz);
    var _S23 : f32 = c_5.w;
    var _S24 : f32;
    if(isfinite_0(_S23))
    {
        _S24 = _S23;
    }
    else
    {
        _S24 = 0.0f;
    }
    return vec4<f32>(_S22, _S24);
}

fn history_sample_0( u_0 : f32,  v_0 : f32) -> vec4<f32>
{
    return finite_colour_1((textureSampleLevel((history_0), (history_sampler_0), (vec2<f32>(u_0, v_0)), (0.0f))));
}

fn history_at_0( uvp_0 : vec2<f32>) -> vec4<f32>
{
    var _S25 : vec2<f32> = vec2<f32>(1.0f);
    var size_0 : vec2<f32> = _S25 / taa_0.texel_0.xy;
    var position_0 : vec2<f32> = uvp_0 * size_0;
    var _S26 : vec2<f32> = vec2<f32>(0.5f);
    var centre_0 : vec2<f32> = floor(position_0 - _S26) + _S26;
    var f_0 : vec2<f32> = position_0 - centre_0;
    var _S27 : vec2<f32> = _S26 * f_0;
    var _S28 : vec2<f32> = vec2<f32>(-0.5f);
    var w0_0 : vec2<f32> = f_0 * (_S28 + f_0 * (_S25 - _S27));
    var _S29 : vec2<f32> = f_0 * f_0;
    var _S30 : vec2<f32> = vec2<f32>(1.5f) * f_0;
    var _S31 : vec2<f32> = vec2<f32>(2.0f);
    var w2_0 : vec2<f32> = f_0 * (_S26 + f_0 * (_S31 - _S30));
    var w3_0 : vec2<f32> = _S29 * (_S28 + _S27);
    var w12_0 : vec2<f32> = _S25 + _S29 * (vec2<f32>(-2.5f) + _S30) + w2_0;
    var t12_0 : vec2<f32> = (centre_0 + w2_0 / w12_0) / size_0;
    var t0_0 : vec2<f32> = (centre_0 - _S25) / size_0;
    var t3_0 : vec2<f32> = (centre_0 + _S31) / size_0;
    var _S32 : f32 = w12_0.x;
    var a_0 : f32 = _S32 * w0_0.y;
    var _S33 : f32 = w12_0.y;
    var b_0 : f32 = w0_0.x * _S33;
    var c_6 : f32 = _S32 * _S33;
    var d_0 : f32 = w3_0.x * _S33;
    var e_0 : f32 = _S32 * w3_0.y;
    var _S34 : f32 = t12_0.x;
    var _S35 : f32 = t12_0.y;
    return max((history_sample_0(_S34, t0_0.y) * vec4<f32>(a_0) + history_sample_0(t0_0.x, _S35) * vec4<f32>(b_0) + history_sample_0(_S34, _S35) * vec4<f32>(c_6) + history_sample_0(t3_0.x, _S35) * vec4<f32>(d_0) + history_sample_0(_S34, t3_0.y) * vec4<f32>(e_0)) / vec4<f32>((a_0 + b_0 + c_6 + d_0 + e_0)), vec4<f32>(0.0f));
}

fn resolve_at_0( pixel_2 : vec2<i32>,  scene_size_0 : vec2<i32>) -> vec4<f32>
{
    var nearest_0 : f32;
    var last_2 : vec2<i32> = scene_size_0 - vec2<i32>(i32(1));
    var _S36 : vec2<f32> = vec2<f32>(0.5f);
    var uv_out_0 : vec2<f32> = (vec2<f32>(pixel_2) + _S36) * taa_0.texel_0.xy;
    var at_1 : vec2<f32> = uv_out_0 * vec2<f32>(scene_size_0);
    var _S37 : vec2<i32> = vec2<i32>(i32(0));
    var centre_1 : vec2<i32> = clamp(vec2<i32>(floor(at_1)), _S37, last_2);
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
        var _S38 : vec3<f32> = to_ycocg_0(gathered_1.colour_0);
        weights_0 = gathered_1.total_0;
        current_0 = _S38;
    }
    else
    {
        var _S39 : vec3<f32> = to_ycocg_0(scene_compressed_0(centre_1, last_2));
        weights_0 = 1.0f;
        current_0 = _S39;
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
        return vec4<f32>(expand_0(from_ycocg_0(current_0)), fresh_alpha_0);
    }
    var _S40 : vec3<f32> = vec3<f32>(0.0f);
    var m1_0 : vec3<f32> = _S40;
    var m2_0 : vec3<f32> = _S40;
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
            var pixel_at_0 : vec2<i32> = clamp(centre_1 + vec2<i32>(x_7, y_1), _S37, last_2);
            var c_7 : vec3<f32> = to_ycocg_0(scene_compressed_0(pixel_at_0, last_2));
            var _S41 : vec3<f32> = m1_0 + c_7;
            var _S42 : vec3<f32> = m2_0 + c_7 * c_7;
            var z_0 : f32 = scene_depth_at_0(pixel_at_0);
            if((z_0 < nearest_0))
            {
                nearest_0 = z_0;
                nearest_pixel_1 = pixel_at_0;
            }
            var _S43 : i32 = x_7 + i32(1);
            m1_0 = _S41;
            m2_0 = _S42;
            x_7 = _S43;
        }
        var _S44 : i32 = y_1 + i32(1);
        nearest_1 = nearest_0;
        nearest_pixel_0 = nearest_pixel_1;
        y_1 = _S44;
    }
    var _S45 : vec3<f32> = vec3<f32>(9.0f);
    var m1_1 : vec3<f32> = m1_0 / _S45;
    var sigma_0 : vec3<f32> = sqrt(max(m2_0 / _S45 - m1_1 * m1_1, _S40));
    var p_1 : vec2<f32> = (vec2<f32>(nearest_pixel_0) + _S36) * taa_0.texel_0.zw;
    var ndc_0 : vec2<f32> = vec2<f32>(p_1.x * 2.0f - 1.0f, 1.0f - p_1.y * 2.0f) - taa_0.jitter_0.xy;
    var before_0 : vec4<f32> = (((vec4<f32>(ndc_0, nearest_1 * 2.0f - 1.0f, 1.0f)) * (mat4x4<f32>(taa_0.reproject_0.data_0[i32(0)][i32(0)], taa_0.reproject_0.data_0[i32(1)][i32(0)], taa_0.reproject_0.data_0[i32(2)][i32(0)], taa_0.reproject_0.data_0[i32(3)][i32(0)], taa_0.reproject_0.data_0[i32(0)][i32(1)], taa_0.reproject_0.data_0[i32(1)][i32(1)], taa_0.reproject_0.data_0[i32(2)][i32(1)], taa_0.reproject_0.data_0[i32(3)][i32(1)], taa_0.reproject_0.data_0[i32(0)][i32(2)], taa_0.reproject_0.data_0[i32(1)][i32(2)], taa_0.reproject_0.data_0[i32(2)][i32(2)], taa_0.reproject_0.data_0[i32(3)][i32(2)], taa_0.reproject_0.data_0[i32(0)][i32(3)], taa_0.reproject_0.data_0[i32(1)][i32(3)], taa_0.reproject_0.data_0[i32(2)][i32(3)], taa_0.reproject_0.data_0[i32(3)][i32(3)]))));
    var _S46 : f32 = before_0.w;
    var _S47 : vec2<f32> = before_0.xy / vec2<f32>(_S46) - ndc_0;
    var moved_0 : vec2<f32>;
    if(((taa_0.clip_0.w) > 0.5f))
    {
        var _S48 : vec3<i32> = vec3<i32>(nearest_pixel_0, i32(0));
        var own_0 : vec4<f32> = (textureLoad((motion_0), ((_S48)).xy, ((_S48)).z));
        if(((own_0.w) > 0.5f))
        {
            moved_0 = - own_0.xy;
            nearest_0 = 1.0f;
        }
        else
        {
            moved_0 = _S47;
            nearest_0 = _S46;
        }
    }
    else
    {
        moved_0 = _S47;
        nearest_0 = _S46;
    }
    var uv_previous_0 : vec2<f32> = uv_out_0 + vec2<f32>(moved_0.x, - moved_0.y) * _S36;
    var _S49 : bool;
    if((nearest_0 <= 0.0f))
    {
        _S49 = true;
    }
    else
    {
        _S49 = (any(((uv_previous_0 < vec2<f32>(0.0f)))));
    }
    if(_S49)
    {
        _S49 = true;
    }
    else
    {
        _S49 = (any(((uv_previous_0 > vec2<f32>(1.0f)))));
    }
    if(_S49)
    {
        return vec4<f32>(expand_0(from_ycocg_0(current_0)), fresh_alpha_0);
    }
    var stored_0 : vec4<f32> = history_at_0(uv_previous_0);
    var h_0 : vec3<f32> = to_ycocg_0(compress_0(stored_0.xyz));
    var offset_0 : vec3<f32> = h_0 - m1_1;
    var scaled_0 : vec3<f32> = abs(offset_0) / max(sigma_0 * vec3<f32>(taa_0.clip_0.x), vec3<f32>(9.9999997473787516e-05f));
    var _S50 : f32 = max(scaled_0.x, max(scaled_0.y, scaled_0.z));
    var trust_0 : f32;
    var h_1 : vec3<f32>;
    if((_S50 > 1.0f))
    {
        var _S51 : f32 = 1.0f / _S50;
        h_1 = m1_1 + offset_0 / vec3<f32>(_S50);
        trust_0 = _S51;
    }
    else
    {
        h_1 = h_0;
        trust_0 = 1.0f;
    }
    if(!upscaling_0)
    {
        return vec4<f32>(expand_0(from_ycocg_0(mix(h_1, current_0, vec3<f32>(taa_0.jitter_0.w)))), 1.0f);
    }
    var _S52 : f32 = min(stored_0.w, taa_0.clip_0.z) * trust_0 + weights_0;
    return vec4<f32>(expand_0(from_ycocg_0(mix(h_1, current_0, vec3<f32>((weights_0 / (_S52 + 9.99999997475242708e-07f)))))), _S52);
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
fn resolve_fragment( _S53 : pixelInput_0, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_0
{
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((scene_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    var _S54 : pixelOutput_0 = pixelOutput_0( resolve_at_0(vec2<i32>(floor(clip_2.xy)), vec2<i32>(i32(width_0), i32(height_0))) );
    return _S54;
}

