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

@binding(5) @group(1) var linear_sampler_0 : sampler;

@binding(4) @group(1) var previous_guide_0 : texture_2d<f32>;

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

fn history_uv_0( previous_uv_0 : vec2<f32>,  scene_texel_0 : vec2<f32>,  half_size_0 : vec2<u32>) -> vec2<f32>
{
    var uv_1 : vec2<f32> = (previous_uv_0 / scene_texel_0 + vec2<f32>(0.5f)) / (vec2<f32>(2.0f) * vec2<f32>(half_size_0));
    return vec2<f32>(uv_1.x, 1.0f - uv_1.y);
}

fn history_tolerance_0( expected_0 : f32,  footprint_0 : f32,  n_0 : vec3<f32>) -> f32
{
    return 0.004999999888241291f * expected_0 + 0.019999999552965164f + 1.5f * footprint_0 * min(length(n_0.xy) / max(abs(n_0.z), 0.20000000298023224f), 6.0f);
}

fn history_at_0( uv_2 : vec2<f32>,  expected_1 : f32,  tolerance_0 : f32,  least_alpha_0 : f32,  found_0 : ptr<function, bool>) -> vec4<f32>
{
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((previous_guide_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    var size_0 : vec2<i32> = vec2<i32>(i32(width_0), i32(height_0));
    var _S3 : bool = ((abs(expected_1 - 1.0f)) < 9.9999997473787516e-06f);
    var at_0 : vec2<f32> = uv_2 * vec2<f32>(size_0) - vec2<f32>(0.5f);
    var _S4 : vec2<i32> = vec2<i32>(floor(at_0));
    var _S5 : vec2<f32> = at_0 - vec2<f32>(_S4);
    var _S6 : vec4<f32> = vec4<f32>(0.0f);
    var i_0 : i32 = i32(0);
    var sum_0 : vec4<f32> = _S6;
    var total_0 : f32 = 0.0f;
    loop
    {
        if((i_0 < i32(4)))
        {
        }
        else
        {
            break;
        }
        var _S7 : i32 = (i_0 & (i32(1)));
        var _S8 : i32 = (i_0 >> (u32(1)));
        var texel_0 : vec2<i32> = _S4 + vec2<i32>(_S7, _S8);
        var _S9 : bool;
        if((any(((texel_0 < vec2<i32>(i32(0)))))))
        {
            _S9 = true;
        }
        else
        {
            _S9 = (any(((texel_0 >= size_0))));
        }
        if(_S9)
        {
            i_0 = i_0 + i32(1);
            continue;
        }
        var _S10 : vec3<i32> = vec3<i32>(texel_0, i32(0));
        var then_0 : f32 = (textureLoad((previous_guide_0), ((_S10)).xy, ((_S10)).z)).w;
        var _S11 : bool;
        if((then_0 <= 0.0f))
        {
            _S11 = true;
        }
        else
        {
            if(!_S3)
            {
                _S11 = ((abs(then_0 - expected_1)) > tolerance_0);
            }
            else
            {
                _S11 = false;
            }
        }
        if(_S11)
        {
            i_0 = i_0 + i32(1);
            continue;
        }
        var earlier_0 : vec4<f32> = (textureLoad((previous_0), ((_S10)).xy, ((_S10)).z));
        if(((earlier_0.w) < least_alpha_0))
        {
            i_0 = i_0 + i32(1);
            continue;
        }
        var _S12 : f32;
        if(_S7 == i32(1))
        {
            _S12 = _S5.x;
        }
        else
        {
            _S12 = 1.0f - _S5.x;
        }
        var _S13 : f32;
        if(_S8 == i32(1))
        {
            _S13 = _S5.y;
        }
        else
        {
            _S13 = 1.0f - _S5.y;
        }
        var weight_0 : f32 = _S12 * _S13 + 9.9999997473787516e-05f;
        var total_1 : f32 = total_0 + weight_0;
        sum_0 = sum_0 + vec4<f32>(weight_0) * earlier_0;
        total_0 = total_1;
        i_0 = i_0 + i32(1);
    }
    var _S14 : bool = (total_0 > 0.0f);
    (*found_0) = _S14;
    if(_S14)
    {
        sum_0 = sum_0 / vec4<f32>(total_0);
    }
    else
    {
        sum_0 = _S6;
    }
    return sum_0;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_3 : vec2<f32>,
};

@fragment
fn resolve_fragment( _S15 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var dx_0 : i32;
    var mean_luminance_0 : f32;
    var valid_0 : f32;
    var total_2 : f32;
    var sum_1 : vec4<f32>;
    var mean_0 : vec4<f32>;
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((traced_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var limit_0 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1));
    var _S16 : i32 = i32(clip_1.x);
    var _S17 : i32 = limit_0.y;
    var _S18 : i32 = _S17 - i32(clip_1.y);
    var pixel_1 : vec2<i32> = vec2<i32>(_S16, _S18);
    var _S19 : vec3<i32> = vec3<i32>(_S16, _S17 - _S18, i32(0));
    var here_0 : vec4<f32> = (textureLoad((guide_0), ((_S19)).xy, ((_S19)).z));
    var own_surface_0 : vec2<f32> = (textureLoad((surfaces_0), ((_S19)).xy, ((_S19)).z)).xy;
    var roughness_0 : f32 = own_surface_0.x;
    var kind_0 : f32 = own_surface_0.y;
    var _S20 : f32 = here_0.w;
    var still_0 : bool;
    if((_S20 <= 0.0f))
    {
        still_0 = true;
    }
    else
    {
        still_0 = (kind_0 > 4.5f);
    }
    if(still_0)
    {
        still_0 = true;
    }
    else
    {
        still_0 = (roughness_0 > (ssr_0.params_0.x));
    }
    if(still_0)
    {
        var _S21 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S21;
    }
    var n_1 : vec3<f32> = here_0.xyz;
    if(((ssr_0.traced_1.y) < 0.5f))
    {
        var _S22 : pixelOutput_0 = pixelOutput_0( (textureLoad((traced_0), ((_S19)).xy, ((_S19)).z)) );
        return _S22;
    }
    var rough_share_0 : f32 = clamp(roughness_0 / max(ssr_0.params_0.x, 0.0010000000474974513f), 0.0f, 1.0f);
    var _S23 : f32 = mix(0.60000002384185791f, 2.2000000476837158f, rough_share_0);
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
    var _S24 : i32 = - reach_0;
    var dy_0 : i32 = _S24;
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
        dx_0 = _S24;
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
            var at_1 : vec2<i32> = clamp(pixel_1 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var _S25 : vec3<i32> = vec3<i32>(at_1.x, _S17 - at_1.y, i32(0));
            if((((textureLoad((guide_0), ((_S25)).xy, ((_S25)).z)).w) <= 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var ray_0 : vec4<f32> = (textureLoad((traced_0), ((_S25)).xy, ((_S25)).z));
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
    var _S26 : f32 = mean_luminance_1 / max(valid_1, 1.0f);
    var _S27 : vec4<f32> = vec4<f32>(0.0f);
    var sum_2 : vec4<f32> = _S27;
    mean_luminance_0 = 0.0f;
    dy_0 = _S24;
    var mean_1 : vec4<f32> = _S27;
    var moment_0 : vec4<f32> = _S27;
    valid_0 = 0.0f;
    var hits_0 : f32 = 0.0f;
    loop
    {
        if((dy_0 <= reach_0))
        {
        }
        else
        {
            break;
        }
        sum_1 = sum_2;
        total_2 = mean_luminance_0;
        dx_0 = _S24;
        mean_0 = mean_1;
        var moment_1 : vec4<f32> = moment_0;
        var near_1 : f32 = valid_0;
        var hits_1 : f32 = hits_0;
        loop
        {
            if((dx_0 <= reach_0))
            {
            }
            else
            {
                break;
            }
            var at_2 : vec2<i32> = clamp(pixel_1 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), limit_0);
            var _S28 : vec3<i32> = vec3<i32>(at_2.x, _S17 - at_2.y, i32(0));
            var other_0 : vec4<f32> = (textureLoad((guide_0), ((_S28)).xy, ((_S28)).z));
            var _S29 : f32 = other_0.w;
            if((_S29 <= 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var ray_1 : vec4<f32> = (textureLoad((traced_0), ((_S28)).xy, ((_S28)).z));
            var _S30 : f32 = ray_1.w;
            if((_S30 < 0.0f))
            {
                dx_0 = dx_0 + i32(1);
                continue;
            }
            var brightness_0 : f32 = dot(ray_1.xyz, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f));
            var held_0 : f32 = 2.0f * _S26 + 0.029999999329447746f;
            var w_0 : f32 = (exp(- f32(dx_0 * dx_0 + dy_0 * dy_0) / (2.0f * _S23 * _S23)) * exp(- abs(_S29 - _S20) / (0.029999999329447746f * _S20 + 0.019999999552965164f)) * pow(max(dot(n_1, other_0.xyz), 0.0f), 8.0f) * exp(- abs((textureLoad((surfaces_0), ((_S28)).xy, ((_S28)).z)).x - roughness_0) * 8.0f) + 9.99999997475242708e-07f) / (1.0f + brightness_0 * brightness_0 / (held_0 * held_0));
            var _S31 : vec4<f32> = sum_1 + vec4<f32>(w_0) * ray_1;
            var _S32 : f32 = total_2 + w_0;
            if(((abs(dx_0)) <= i32(1)))
            {
                still_0 = ((abs(dy_0)) <= i32(1));
            }
            else
            {
                still_0 = false;
            }
            var near_2 : f32;
            var hits_2 : f32;
            var mean_2 : vec4<f32>;
            var moment_2 : vec4<f32>;
            if(still_0)
            {
                var moment_3 : vec4<f32> = moment_1 + ray_1 * ray_1;
                var near_3 : f32 = near_1 + 1.0f;
                var hits_3 : f32 = hits_1 + _S30;
                mean_2 = mean_0 + ray_1;
                moment_2 = moment_3;
                near_2 = near_3;
                hits_2 = hits_3;
            }
            else
            {
                mean_2 = mean_0;
                moment_2 = moment_1;
                near_2 = near_1;
                hits_2 = hits_1;
            }
            sum_1 = _S31;
            total_2 = _S32;
            mean_0 = mean_2;
            moment_1 = moment_2;
            near_1 = near_2;
            hits_1 = hits_2;
            dx_0 = dx_0 + i32(1);
        }
        var _S33 : i32 = dy_0 + i32(1);
        sum_2 = sum_1;
        mean_luminance_0 = total_2;
        dy_0 = _S33;
        mean_1 = mean_0;
        moment_0 = moment_1;
        valid_0 = near_1;
        hits_0 = hits_1;
    }
    var _S34 : bool = (mean_luminance_0 > 0.0f);
    if(_S34)
    {
        sum_1 = sum_2 / vec4<f32>(mean_luminance_0);
    }
    else
    {
        sum_1 = _S27;
    }
    var lobe_0 : f32 = smoothstep(0.079999998211860657f, 0.20000000298023224f, roughness_0);
    var hit_colour_0 : vec4<f32> = vec4<f32>(mean_1.xyz / vec3<f32>(max(hits_0, 1.0f)), 1.0f);
    var unseen_0 : f32 = lobe_0 * 2.0f;
    var _S35 : vec4<f32> = vec4<f32>(unseen_0) * hit_colour_0;
    var _S36 : vec4<f32> = vec4<f32>(max(valid_0 + 2.0f * unseen_0, 1.0f));
    var mean_3 : vec4<f32> = (mean_1 + _S35) / _S36;
    var moment_4 : vec4<f32> = (moment_0 + _S35 * hit_colour_0) / _S36;
    var p_1 : vec3<f32> = eye_point_0(pixel_1, _S20);
    var before_0 : vec4<f32> = (((vec4<f32>(p_1, 1.0f)) * (mat4x4<f32>(ssr_0.eye_to_previous_0.data_0[i32(0)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(0)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(1)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(2)], ssr_0.eye_to_previous_0.data_0[i32(0)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(1)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(2)][i32(3)], ssr_0.eye_to_previous_0.data_0[i32(3)][i32(3)]))));
    var _S37 : f32 = before_0.w;
    var _S38 : vec2<f32> = vec2<f32>(0.5f);
    var previous_uv_1 : vec2<f32> = before_0.xy / vec2<f32>(_S37) * _S38 + _S38;
    if(((ssr_0.history_0.x) > 0.5f))
    {
        still_0 = (_S37 > 0.0f);
    }
    else
    {
        still_0 = false;
    }
    if(still_0)
    {
        still_0 = (all(((previous_uv_1 >= vec2<f32>(0.0f)))));
    }
    else
    {
        still_0 = false;
    }
    if(still_0)
    {
        still_0 = (all(((previous_uv_1 <= vec2<f32>(1.0f)))));
    }
    else
    {
        still_0 = false;
    }
    if(still_0)
    {
        var held_1 : vec2<u32>;
        var _S39 : u32 = held_1[i32(0)];
        var _S40 : u32 = held_1[i32(1)];
        {var dim = textureDimensions((previous_0));((_S39)) = dim.x;((_S40)) = dim.y;};
        held_1[i32(0)] = _S39;
        held_1[i32(1)] = _S40;
        var before_uv_0 : vec2<f32> = history_uv_0(previous_uv_1, ssr_0.sizes_0.xy, held_1);
        if(((ssr_0.traced_1.w) > 0.5f))
        {
            still_0 = ((ssr_0.traced_1.w) < 1.5f);
        }
        else
        {
            still_0 = false;
        }
        var anchored_0 : bool = ((ssr_0.traced_1.w) > 1.5f);
        var found_1 : bool = true;
        if(still_0)
        {
            mean_0 = (textureSampleLevel((previous_0), (linear_sampler_0), (before_uv_0), (0.0f)));
        }
        else
        {
            var earlier_1 : vec4<f32> = history_at_0(before_uv_0, _S37, history_tolerance_0(_S37, length(eye_point_0(pixel_1 + vec2<i32>(i32(1), i32(0)), _S20) - p_1), n_1), 0.0f, &(found_1));
            if(anchored_0)
            {
                total_2 = lobe_0;
            }
            else
            {
                total_2 = 0.0f;
            }
            if(found_1)
            {
                still_0 = (total_2 < 1.0f);
            }
            else
            {
                still_0 = false;
            }
            if(still_0)
            {
                var spread_0 : vec4<f32> = vec4<f32>(1.5f) * sqrt(max(moment_4 - mean_3 * mean_3, _S27)) + vec4<f32>(0.019999999552965164f);
                mean_0 = mix(clamp(earlier_1, mean_3 - spread_0, mean_3 + spread_0), earlier_1, vec4<f32>(total_2));
            }
            else
            {
                mean_0 = earlier_1;
            }
        }
        if(found_1)
        {
            if(_S34)
            {
                sum_2 = mix(mean_0, sum_1, vec4<f32>(ssr_0.history_0.w));
            }
            else
            {
                sum_2 = mean_0;
            }
            sum_1 = sum_2;
        }
    }
    var _S41 : pixelOutput_0 = pixelOutput_0( sum_1 );
    return _S41;
}

