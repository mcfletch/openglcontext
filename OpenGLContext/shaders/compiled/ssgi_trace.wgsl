@binding(0) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(2) @group(1) var g_surface_0 : texture_2d<f32>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Ssgi_std140_0
{
    @align(16) inverse_projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) eye_to_previous_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) params_0 : vec4<f32>,
    @align(16) sizes_0 : vec4<f32>,
    @align(16) projection_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> ssgi_0 : Ssgi_std140_0;
@binding(1) @group(1) var g_normal_0 : texture_2d<f32>;

@binding(3) @group(1) var previous_colour_0 : texture_2d<f32>;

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
    return (_S4 - abs(code_0.yx)) * select(vec2<f32>(-1.0f), _S4, (code_0 >= vec2<f32>(0.0f)));
}

fn decode_normal_octahedral_0( code_1 : vec2<f32>) -> vec3<f32>
{
    var n_0 : vec3<f32> = vec3<f32>(code_1, 1.0f - abs(code_1.x) - abs(code_1.y));
    var _S5 : f32 = n_0.z;
    var n_1 : vec3<f32>;
    if((_S5 < 0.0f))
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
    return fract(52.982917785644531f * fract(dot(p_2, vec2<f32>(0.067110560834407806f, 0.0058371499180793762f))));
}

fn texel_centre_0( at_0 : vec2<f32>) -> vec2<f32>
{
    return (floor(at_0 / ssgi_0.sizes_0.xy) + vec2<f32>(0.5f)) * ssgi_0.sizes_0.xy;
}

fn texel_at_0( at_1 : vec2<f32>) -> vec2<i32>
{
    return clamp(vec2<i32>(floor(at_1 / ssgi_0.sizes_0.xy)), vec2<i32>(i32(0)), depth_size_0() - vec2<i32>(i32(1)));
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
fn trace_fragment( _S7 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var gathered_0 : vec3<f32>;
    var half_height_0 : i32 = (depth_size_0().y + i32(1)) / i32(2);
    var _S8 : f32 = clip_1.x;
    var _S9 : f32 = clip_1.y;
    var pixel_3 : vec2<i32> = vec2<i32>(i32(_S8), half_height_0 - i32(1) - i32(_S9)) * vec2<i32>(i32(2));
    var _S10 : vec3<i32> = vec3<i32>(flip_row_0(pixel_3), i32(0));
    var kind_0 : f32 = (textureLoad((g_surface_0), ((_S10)).xy, ((_S10)).z)).z * 255.0f;
    var depth_1 : f32 = depth_at_0(pixel_3);
    var _S11 : bool;
    if(((ssgi_0.params_0.z) < 0.5f))
    {
        _S11 = true;
    }
    else
    {
        _S11 = (kind_0 < 0.5f);
    }
    if(_S11)
    {
        _S11 = true;
    }
    else
    {
        _S11 = (depth_1 >= 1.0f);
    }
    if(_S11)
    {
        var _S12 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S12;
    }
    var _S13 : vec3<f32> = view_normal_at_0(pixel_3);
    var _S14 : vec2<f32> = vec2<f32>(0.5f);
    var centre_0 : vec2<f32> = (vec2<f32>(pixel_3) + _S14) * ssgi_0.sizes_0.xy;
    var p_3 : vec3<f32> = view_position_0(mat4x4<f32>(ssgi_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(3)]), centre_0, depth_1);
    var _S15 : vec3<f32> = normalize(- p_3);
    var radius_0 : f32 = ssgi_0.params_0.x;
    var _S16 : f32 = clamp(radius_0 * ssgi_0.projection_0.y * 0.5f / max(- p_3.z, 0.0010000000474974513f) / ssgi_0.sizes_0.y, 2.0f, 160.0f);
    var noise_0 : f32 = gradient_noise_0(vec2<f32>(_S8, f32(half_height_0) - _S9) + vec2<f32>((5.5882377624511719f * ssgi_0.params_0.y)));
    var _S17 : f32 = fract(noise_0 * 3.0f + 0.5f * ssgi_0.params_0.y);
    var _S18 : vec3<f32> = vec3<f32>(0.0f);
    var possible_0 : f32 = 0.0f;
    var gathered_1 : vec3<f32> = _S18;
    var seen_0 : f32 = 0.0f;
    var slice_0 : i32 = i32(0);
    loop
    {
        if((slice_0 < i32(2)))
        {
        }
        else
        {
            break;
        }
        var phi_0 : f32 = (f32(slice_0) + noise_0) * 3.1415927410125732f / 2.0f;
        var _S19 : vec2<f32> = vec2<f32>(cos(phi_0), sin(phi_0));
        var side_0 : i32 = i32(0);
        loop
        {
            if((side_0 < i32(2)))
            {
            }
            else
            {
                break;
            }
            var _S20 : f32;
            if(side_0 == i32(0))
            {
                _S20 = 1.0f;
            }
            else
            {
                _S20 = -1.0f;
            }
            var possible_1 : f32 = possible_0;
            var horizon_0 : f32 = -1.0f;
            gathered_0 = gathered_1;
            var seen_1 : f32 = seen_0;
            var tap_0 : i32 = i32(0);
            loop
            {
                if((tap_0 < i32(5)))
                {
                }
                else
                {
                    break;
                }
                var s_0 : f32 = (f32(tap_0) + _S17) / 5.0f;
                var s_1 : f32 = s_0 * s_0 + 0.0099999997764825821f;
                var at_2 : vec2<f32> = texel_centre_0(centre_0 + vec2<f32>(_S20) * _S19 * vec2<f32>(s_1) * vec2<f32>(_S16) * ssgi_0.sizes_0.xy);
                var _S21 : vec2<i32> = texel_at_0(at_2);
                var d_0 : f32 = depth_at_0(_S21);
                var _S22 : f32 = possible_1 + max(dot(_S13, normalize(vec3<f32>(_S19 * vec2<f32>(_S20), 0.0f))), 0.15000000596046448f) * (1.0f - s_1);
                if((d_0 >= 1.0f))
                {
                    _S11 = true;
                }
                else
                {
                    _S11 = (any(((at_2 < vec2<f32>(0.0f)))));
                }
                var _S23 : bool;
                if(_S11)
                {
                    _S23 = true;
                }
                else
                {
                    _S23 = (any(((at_2 > vec2<f32>(1.0f)))));
                }
                if(_S23)
                {
                    var _S24 : i32 = tap_0 + i32(1);
                    possible_1 = _S22;
                    tap_0 = _S24;
                    continue;
                }
                var delta_0 : vec3<f32> = view_position_0(mat4x4<f32>(ssgi_0.inverse_projection_0.data_0[i32(0)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(0)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(1)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(2)], ssgi_0.inverse_projection_0.data_0[i32(0)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(1)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(2)][i32(3)], ssgi_0.inverse_projection_0.data_0[i32(3)][i32(3)]), at_2, d_0) - p_3;
                var dist_0 : f32 = length(delta_0);
                var _S25 : bool;
                if((dist_0 < 0.0010000000474974513f))
                {
                    _S25 = true;
                }
                else
                {
                    _S25 = (dist_0 > radius_0);
                }
                if(_S25)
                {
                    var _S24 : i32 = tap_0 + i32(1);
                    possible_1 = _S22;
                    tap_0 = _S24;
                    continue;
                }
                var l_0 : vec3<f32> = delta_0 / vec3<f32>(dist_0);
                var cos_horizon_0 : f32 = dot(l_0, _S15);
                if((cos_horizon_0 <= horizon_0))
                {
                    var _S24 : i32 = tap_0 + i32(1);
                    possible_1 = _S22;
                    tap_0 = _S24;
                    continue;
                }
                var cos_n_0 : f32 = dot(_S13, l_0);
                var cos_s_0 : f32 = dot(view_normal_at_0(_S21), - l_0);
                var _S26 : bool;
                if((cos_n_0 <= 0.0f))
                {
                    _S26 = true;
                }
                else
                {
                    _S26 = (cos_s_0 <= 0.0f);
                }
                if(_S26)
                {
                    horizon_0 = cos_horizon_0;
                    var _S24 : i32 = tap_0 + i32(1);
                    possible_1 = _S22;
                    tap_0 = _S24;
                    continue;
                }
                var w_0 : f32 = cos_n_0 * cos_s_0 * (1.0f - dist_0 / radius_0);
                var before_0 : vec4<f32> = (((vec4<f32>(p_3 + delta_0, 1.0f)) * (mat4x4<f32>(ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(0)], ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(1)], ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(2)], ssgi_0.eye_to_previous_0.data_0[i32(0)][i32(3)], ssgi_0.eye_to_previous_0.data_0[i32(1)][i32(3)], ssgi_0.eye_to_previous_0.data_0[i32(2)][i32(3)], ssgi_0.eye_to_previous_0.data_0[i32(3)][i32(3)]))));
                var _S27 : f32 = before_0.w;
                var previous_uv_0 : vec2<f32> = before_0.xy / vec2<f32>(_S27) * _S14 + _S14;
                var _S28 : bool;
                if((_S27 <= 0.0f))
                {
                    _S28 = true;
                }
                else
                {
                    _S28 = (any(((previous_uv_0 < vec2<f32>(0.0f)))));
                }
                var _S29 : bool;
                if(_S28)
                {
                    _S29 = true;
                }
                else
                {
                    _S29 = (any(((previous_uv_0 > vec2<f32>(1.0f)))));
                }
                if(_S29)
                {
                    horizon_0 = cos_horizon_0;
                    var _S24 : i32 = tap_0 + i32(1);
                    possible_1 = _S22;
                    tap_0 = _S24;
                    continue;
                }
                var radiance_0 : vec3<f32> = (textureSampleLevel((previous_colour_0), (linear_sampler_0), (vec2<f32>(previous_uv_0.x, 1.0f - previous_uv_0.y)), (0.0f))).xyz;
                var _S30 : vec3<f32> = gathered_0 + vec3<f32>(w_0) * (radiance_0 * vec3<f32>(min(1.0f, 16.0f / max(dot(radiance_0, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f)), 9.9999997473787516e-05f))));
                var _S31 : f32 = seen_1 + w_0;
                horizon_0 = cos_horizon_0;
                gathered_0 = _S30;
                seen_1 = _S31;
                var _S24 : i32 = tap_0 + i32(1);
                possible_1 = _S22;
                tap_0 = _S24;
            }
            var _S32 : i32 = side_0 + i32(1);
            possible_0 = possible_1;
            gathered_1 = gathered_0;
            seen_0 = seen_1;
            side_0 = _S32;
        }
        slice_0 = slice_0 + i32(1);
    }
    var coverage_0 : f32 = clamp(seen_0 / max(possible_0, 9.9999997473787516e-05f), 0.0f, 1.0f);
    if((seen_0 > 9.9999997473787516e-06f))
    {
        gathered_0 = gathered_1 / vec3<f32>(seen_0);
    }
    else
    {
        gathered_0 = _S18;
    }
    var _S33 : pixelOutput_0 = pixelOutput_0( vec4<f32>(gathered_0 * vec3<f32>(coverage_0), coverage_0) );
    return _S33;
}

