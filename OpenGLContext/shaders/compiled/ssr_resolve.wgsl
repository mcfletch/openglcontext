@binding(2) @group(1) var traced_0 : texture_2d<f32>;

@binding(0) @group(1) var guide_0 : texture_2d<f32>;

@binding(1) @group(1) var surfaces_0 : texture_2d<f32>;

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
@binding(3) @group(1) var previous_0 : texture_2d<f32>;

@binding(4) @group(1) var linear_sampler_0 : sampler;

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

fn eye_point_0( pixel_0 : vec2<i32>,  distance_0 : f32) -> vec3<f32>
{
    var near_0 : vec4<f32> = (((vec4<f32>((vec2<f32>(pixel_0 * vec2<i32>(i32(2))) + vec2<f32>(0.5f)) * ssr_0.sizes_0.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f), 0.0f, 1.0f)) * (mat4x4<f32>(ssr_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssr_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssr_0.inverse_projection_0.data_0[i32(3)][i32(3)]))));
    var on_ray_0 : vec3<f32> = near_0.xyz / vec3<f32>(near_0.w);
    return on_ray_0 * vec3<f32>((distance_0 / max(- on_ray_0.z, 9.99999997475242708e-07f)));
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
fn resolve_fragment( _S3 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var dx_0 : i32;
    var mean_luminance_0 : f32;
    var valid_0 : f32;
    var sum_0 : vec4<f32>;
    var mean_0 : vec4<f32>;
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((traced_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    var limit_0 : vec2<i32> = vec2<i32>(i32(width_0), i32(height_0)) - vec2<i32>(i32(1));
    var _S4 : i32 = i32(clip_1.x);
    var _S5 : i32 = limit_0.y;
    var _S6 : i32 = _S5 - i32(clip_1.y);
    var pixel_1 : vec2<i32> = vec2<i32>(_S4, _S6);
    var _S7 : vec3<i32> = vec3<i32>(_S4, _S5 - _S6, i32(0));
    var here_0 : vec4<f32> = (textureLoad((guide_0), ((_S7)).xy, ((_S7)).z));
    var own_surface_0 : vec2<f32> = (textureLoad((surfaces_0), ((_S7)).xy, ((_S7)).z)).xy;
    var roughness_0 : f32 = own_surface_0.x;
    var kind_0 : f32 = own_surface_0.y;
    var _S8 : f32 = here_0.w;
    var _S9 : bool;
    if((_S8 <= 0.0f))
    {
        _S9 = true;
    }
    else
    {
        _S9 = (kind_0 > 4.5f);
    }
    if(_S9)
    {
        _S9 = true;
    }
    else
    {
        _S9 = (roughness_0 > (ssr_0.params_0.x));
    }
    if(_S9)
    {
        var _S10 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S10;
    }
    var _S11 : vec3<f32> = here_0.xyz;
    if(((ssr_0.traced_1.y) < 0.5f))
    {
        var _S12 : pixelOutput_0 = pixelOutput_0( (textureLoad((traced_0), ((_S7)).xy, ((_S7)).z)) );
        return _S12;
    }
    var rough_share_0 : f32 = clamp(roughness_0 / max(ssr_0.params_0.x, 0.0010000000474974513f), 0.0f, 1.0f);
    var _S13 : f32 = mix(0.60000002384185791f, 2.2000000476837158f, rough_share_0);
    var reach_0 : i32;
    if((rough_share_0 < 0.25f))
    {
        reach_0 = i32(1);
    }
    else
    {
        reach_0 = i32(2);
    }
    if((rough_share_0 > 0.34999999403953552f))
    {
        reach_0 = i32(3);
    }
    var _S14 : i32 = - reach_0;
    var dy_0 : i32 = _S14;
    var mean_luminance_1 : f32 = 0.0f;
    var valid_1 : f32 = 0.0f;
    loop
    {
        if((dy_0 <= reach_0))
        {
        }
        else
        {
            break;
        }
        dx_0 = _S14;
        mean_luminance_0 = mean_luminance_1;
        valid_0 = valid_1;
        loop
        {
            if((dx_0 <= reach_0))
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = clamp(pixel_1 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var _S15 : vec3<i32> = vec3<i32>(at_0.x, _S5 - at_0.y, i32(0));
            if((((textureLoad((guide_0), ((_S15)).xy, ((_S15)).z)).w) <= 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var ray_0 : vec4<f32> = (textureLoad((traced_0), ((_S15)).xy, ((_S15)).z));
            if(((ray_0.w) < 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var valid_2 : f32 = valid_0 + 1.0f;
            mean_luminance_0 = mean_luminance_0 + dot(ray_0.xyz, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f));
            valid_0 = valid_2;
            dx_0 = dx_0 + i32(1);
        }
        dy_0 = dy_0 + i32(1);
        mean_luminance_1 = mean_luminance_0;
        valid_1 = valid_0;
    }
    var _S16 : f32 = mean_luminance_1 / max(valid_1, 1.0f);
    var _S17 : vec4<f32> = vec4<f32>(0.0f);
    var sum_1 : vec4<f32> = _S17;
    mean_luminance_0 = 0.0f;
    dy_0 = _S14;
    var mean_1 : vec4<f32> = _S17;
    var moment_0 : vec4<f32> = _S17;
    valid_0 = 0.0f;
    loop
    {
        if((dy_0 <= reach_0))
        {
        }
        else
        {
            break;
        }
        sum_0 = sum_1;
        var total_0 : f32 = mean_luminance_0;
        dx_0 = _S14;
        mean_0 = mean_1;
        var moment_1 : vec4<f32> = moment_0;
        var near_1 : f32 = valid_0;
        loop
        {
            if((dx_0 <= reach_0))
            {
            }
            else
            {
                break;
            }
            var at_1 : vec2<i32> = clamp(pixel_1 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var _S18 : vec3<i32> = vec3<i32>(at_1.x, _S5 - at_1.y, i32(0));
            var other_0 : vec4<f32> = (textureLoad((guide_0), ((_S18)).xy, ((_S18)).z));
            var _S19 : f32 = other_0.w;
            if((_S19 <= 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var ray_1 : vec4<f32> = (textureLoad((traced_0), ((_S18)).xy, ((_S18)).z));
            if(((ray_1.w) < 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var brightness_0 : f32 = dot(ray_1.xyz, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f));
            var held_0 : f32 = 2.0f * _S16 + 0.029999999329447746f;
            var w_0 : f32 = (exp(- f32(dx_0 * dx_0 + dy_0 * dy_0) / (2.0f * _S13 * _S13)) * exp(- abs(_S19 - _S8) / (0.029999999329447746f * _S8 + 0.019999999552965164f)) * pow(max(dot(_S11, other_0.xyz), 0.0f), 8.0f) * exp(- abs((textureLoad((surfaces_0), ((_S18)).xy, ((_S18)).z)).x - roughness_0) * 8.0f) + 9.99999997475242708e-07f) / (1.0f + brightness_0 * brightness_0 / (held_0 * held_0));
            var _S20 : vec4<f32> = sum_0 + vec4<f32>(w_0) * ray_1;
            var _S21 : f32 = total_0 + w_0;
            if(((abs(dx_0)) <= i32(1)))
            {
                _S9 = ((abs(dy_0)) <= i32(1));
            }
            else
            {
                _S9 = false;
            }
            var near_2 : f32;
            var mean_2 : vec4<f32>;
            var moment_2 : vec4<f32>;
            if(_S9)
            {
                var moment_3 : vec4<f32> = moment_1 + ray_1 * ray_1;
                var near_3 : f32 = near_1 + 1.0f;
                mean_2 = mean_0 + ray_1;
                moment_2 = moment_3;
                near_2 = near_3;
            }
            else
            {
                mean_2 = mean_0;
                moment_2 = moment_1;
                near_2 = near_1;
            }
            sum_0 = _S20;
            total_0 = _S21;
            mean_0 = mean_2;
            moment_1 = moment_2;
            near_1 = near_2;
            dx_0 = dx_0 + i32(1);
        }
        var _S22 : i32 = dy_0 + i32(1);
        sum_1 = sum_0;
        mean_luminance_0 = total_0;
        dy_0 = _S22;
        mean_1 = mean_0;
        moment_0 = moment_1;
        valid_0 = near_1;
    }
    if((mean_luminance_0 > 9.9999997473787516e-06f))
    {
        sum_0 = sum_1 / vec4<f32>(mean_luminance_0);
    }
    else
    {
        sum_0 = _S17;
    }
    var _S23 : vec4<f32> = vec4<f32>(max(valid_0, 1.0f));
    var mean_3 : vec4<f32> = mean_1 / _S23;
    var before_0 : vec4<f32> = (((vec4<f32>(eye_point_0(pixel_1, _S8), 1.0f)) * (mat4x4<f32>(ssr_0.eye_to_previous_0.data_0[i32(0)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(3)]))));
    var _S24 : f32 = before_0.w;
    var _S25 : vec2<f32> = vec2<f32>(0.5f);
    var previous_uv_0 : vec2<f32> = before_0.xy / vec2<f32>(_S24) * _S25 + _S25;
    if(((ssr_0.history_0.x) > 0.5f))
    {
        _S9 = (_S24 > 0.0f);
    }
    else
    {
        _S9 = false;
    }
    if(_S9)
    {
        _S9 = (all(((previous_uv_0 >= vec2<f32>(0.0f)))));
    }
    else
    {
        _S9 = false;
    }
    if(_S9)
    {
        _S9 = (all(((previous_uv_0 <= vec2<f32>(1.0f)))));
    }
    else
    {
        _S9 = false;
    }
    if(_S9)
    {
        var earlier_0 : vec4<f32> = (textureSampleLevel((previous_0), (linear_sampler_0), (vec2<f32>(previous_uv_0.x + 0.5f * ssr_0.sizes_0.x, 1.0f - previous_uv_0.y - 0.5f * ssr_0.sizes_0.y)), (0.0f)));
        if(((ssr_0.traced_1.w) < 0.5f))
        {
            var spread_0 : vec4<f32> = vec4<f32>(1.5f) * sqrt(max(moment_0 / _S23 - mean_3 * mean_3, _S17)) + vec4<f32>(0.019999999552965164f);
            mean_0 = clamp(earlier_0, mean_3 - spread_0, mean_3 + spread_0);
        }
        else
        {
            mean_0 = earlier_0;
        }
        sum_0 = mix(mean_0, sum_0, vec4<f32>(ssr_0.history_0.w));
    }
    var _S26 : pixelOutput_0 = pixelOutput_0( sum_0 );
    return _S26;
}

