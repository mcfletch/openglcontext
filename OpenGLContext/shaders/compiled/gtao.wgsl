@binding(0) @group(1) var scene_depth_0 : texture_depth_2d;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Ao_std140_0
{
    @align(16) inverse_projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) params_0 : vec4<f32>,
    @align(16) sizes_0 : vec4<f32>,
    @align(16) projection_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> ao_0 : Ao_std140_0;
@binding(2) @group(1) var g_surface_0 : texture_2d<f32>;

@binding(1) @group(1) var g_normal_0 : texture_2d<f32>;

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

fn surface_step_0( inverse_projection_2 : mat4x4<f32>,  texel_0 : vec2<f32>,  pixel_3 : vec2<i32>,  step_0 : vec2<i32>,  p_2 : vec3<f32>) -> vec3<f32>
{
    var limit_0 : vec2<i32> = depth_size_0() - vec2<i32>(i32(1));
    var _S7 : vec2<i32> = vec2<i32>(i32(0));
    var ahead_0 : vec2<i32> = clamp(pixel_3 + step_0, _S7, limit_0);
    var behind_0 : vec2<i32> = clamp(pixel_3 - step_0, _S7, limit_0);
    var _S8 : vec2<f32> = vec2<f32>(0.5f);
    var forward_0 : vec3<f32> = view_position_0(inverse_projection_2, (vec2<f32>(ahead_0) + _S8) * texel_0, depth_at_0(ahead_0)) - p_2;
    var backward_0 : vec3<f32> = p_2 - view_position_0(inverse_projection_2, (vec2<f32>(behind_0) + _S8) * texel_0, depth_at_0(behind_0));
    if((all((ahead_0 == pixel_3))))
    {
        return backward_0;
    }
    if((all((behind_0 == pixel_3))))
    {
        return forward_0;
    }
    var _S9 : vec3<f32>;
    if(((abs(forward_0.z)) < (abs(backward_0.z))))
    {
        _S9 = forward_0;
    }
    else
    {
        _S9 = backward_0;
    }
    return _S9;
}

fn geometric_normal_0( inverse_projection_3 : mat4x4<f32>,  texel_1 : vec2<f32>,  pixel_4 : vec2<i32>,  p_3 : vec3<f32>,  shading_0 : vec3<f32>) -> vec3<f32>
{
    var found_0 : vec3<f32> = cross(surface_step_0(inverse_projection_3, texel_1, pixel_4, vec2<i32>(i32(1), i32(0)), p_3), surface_step_0(inverse_projection_3, texel_1, pixel_4, vec2<i32>(i32(0), i32(1)), p_3));
    if(((dot(found_0, found_0)) < 9.99999968265522539e-21f))
    {
        return shading_0;
    }
    var found_1 : vec3<f32> = normalize(found_0);
    var _S10 : vec3<f32>;
    if(((dot(found_1, shading_0)) < 0.0f))
    {
        _S10 = - found_1;
    }
    else
    {
        _S10 = found_1;
    }
    return _S10;
}

fn gradient_noise_0( p_4 : vec2<f32>) -> f32
{
    return fract(52.982917785644531f * fract(dot(p_4, vec2<f32>(0.067110560834407806f, 0.0058371499180793762f))));
}

fn texel_centre_0( at_0 : vec2<f32>) -> vec2<f32>
{
    return (floor(at_0 / ao_0.sizes_0.xy) + vec2<f32>(0.5f)) * ao_0.sizes_0.xy;
}

fn horizon_depth_0( at_1 : vec2<f32>) -> f32
{
    return depth_at_0(clamp(vec2<i32>(floor(at_1 / ao_0.sizes_0.xy)), vec2<i32>(i32(0)), depth_size_0() - vec2<i32>(i32(1))));
}

fn above_plane_0( flat_normal_0 : vec3<f32>,  delta_0 : vec3<f32>,  dist_0 : f32) -> f32
{
    return saturate((dot(flat_normal_0, delta_0) / dist_0 - 0.0099999997764825821f) * 20.0f);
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
fn search_fragment( _S11 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var half_height_0 : i32 = (depth_size_0().y + i32(1)) / i32(2);
    var _S12 : f32 = clip_1.x;
    var _S13 : f32 = clip_1.y;
    var pixel_5 : vec2<i32> = vec2<i32>(i32(_S12), half_height_0 - i32(1) - i32(_S13)) * vec2<i32>(i32(2));
    var centre_0 : vec2<f32> = (vec2<f32>(pixel_5) + vec2<f32>(0.5f)) * ao_0.sizes_0.xy;
    var depth_1 : f32 = depth_at_0(pixel_5);
    var _S14 : vec3<i32> = vec3<i32>(flip_row_0(pixel_5), i32(0));
    var _S15 : bool;
    if((((textureLoad((g_surface_0), ((_S14)).xy, ((_S14)).z)).z * 255.0f) < 0.5f))
    {
        _S15 = true;
    }
    else
    {
        _S15 = (depth_1 >= 1.0f);
    }
    if(_S15)
    {
        var _S16 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.5f, 0.5f, 1.0f, 1.0f) );
        return _S16;
    }
    var n_2 : vec3<f32> = view_normal_at_0(pixel_5);
    var p_5 : vec3<f32> = view_position_0(mat4x4<f32>(ao_0.inverse_projection_0.data_0[i32(0)][i32(0)], ao_0.inverse_projection_0.data_0[i32(1)][i32(0)], ao_0.inverse_projection_0.data_0[i32(2)][i32(0)], ao_0.inverse_projection_0.data_0[i32(3)][i32(0)], ao_0.inverse_projection_0.data_0[i32(0)][i32(1)], ao_0.inverse_projection_0.data_0[i32(1)][i32(1)], ao_0.inverse_projection_0.data_0[i32(2)][i32(1)], ao_0.inverse_projection_0.data_0[i32(3)][i32(1)], ao_0.inverse_projection_0.data_0[i32(0)][i32(2)], ao_0.inverse_projection_0.data_0[i32(1)][i32(2)], ao_0.inverse_projection_0.data_0[i32(2)][i32(2)], ao_0.inverse_projection_0.data_0[i32(3)][i32(2)], ao_0.inverse_projection_0.data_0[i32(0)][i32(3)], ao_0.inverse_projection_0.data_0[i32(1)][i32(3)], ao_0.inverse_projection_0.data_0[i32(2)][i32(3)], ao_0.inverse_projection_0.data_0[i32(3)][i32(3)]), centre_0, depth_1);
    var _S17 : vec3<f32> = normalize(- p_5);
    var _S18 : vec3<f32> = geometric_normal_0(mat4x4<f32>(ao_0.inverse_projection_0.data_0[i32(0)][i32(0)], ao_0.inverse_projection_0.data_0[i32(1)][i32(0)], ao_0.inverse_projection_0.data_0[i32(2)][i32(0)], ao_0.inverse_projection_0.data_0[i32(3)][i32(0)], ao_0.inverse_projection_0.data_0[i32(0)][i32(1)], ao_0.inverse_projection_0.data_0[i32(1)][i32(1)], ao_0.inverse_projection_0.data_0[i32(2)][i32(1)], ao_0.inverse_projection_0.data_0[i32(3)][i32(1)], ao_0.inverse_projection_0.data_0[i32(0)][i32(2)], ao_0.inverse_projection_0.data_0[i32(1)][i32(2)], ao_0.inverse_projection_0.data_0[i32(2)][i32(2)], ao_0.inverse_projection_0.data_0[i32(3)][i32(2)], ao_0.inverse_projection_0.data_0[i32(0)][i32(3)], ao_0.inverse_projection_0.data_0[i32(1)][i32(3)], ao_0.inverse_projection_0.data_0[i32(2)][i32(3)], ao_0.inverse_projection_0.data_0[i32(3)][i32(3)]), ao_0.sizes_0.xy, pixel_5, p_5, n_2);
    var radius_0 : f32 = ao_0.params_0.x;
    var _S19 : f32 = max(radius_0 - radius_0 * (1.0f - ao_0.params_0.y), 9.9999997473787516e-05f);
    var _S20 : f32 = -1.0f / _S19;
    var _S21 : f32 = radius_0 / _S19;
    var _S22 : f32 = clamp(radius_0 * ao_0.projection_0.y * 0.5f / max(- p_5.z, 0.0010000000474974513f) / ao_0.sizes_0.y, 2.0f, 96.0f);
    var noise_0 : f32 = gradient_noise_0(vec2<f32>(_S12, f32(half_height_0) - _S13) + vec2<f32>((5.5882377624511719f * ao_0.params_0.z)));
    var _S23 : f32 = fract(noise_0 * 3.0f + 0.5f * ao_0.params_0.z);
    var _S24 : vec3<f32> = vec3<f32>(0.0f);
    var visibility_0 : f32 = 0.0f;
    var open_hemisphere_0 : f32 = 0.0f;
    var bent_0 : vec3<f32> = _S24;
    var bent_open_0 : vec3<f32> = _S24;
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
        var omega_0 : vec2<f32> = vec2<f32>(cos(phi_0), sin(phi_0));
        var direction_0 : vec3<f32> = vec3<f32>(omega_0, 0.0f);
        var ortho_0 : vec3<f32> = direction_0 - vec3<f32>(dot(direction_0, _S17)) * _S17;
        var axis_0 : vec3<f32> = normalize(cross(ortho_0, _S17));
        var projected_n_0 : vec3<f32> = n_2 - axis_0 * vec3<f32>(dot(n_2, axis_0));
        var projected_length_0 : f32 = length(projected_n_0);
        var cos_n_0 : f32 = clamp(dot(projected_n_0, _S17) / max(projected_length_0, 9.9999997473787516e-05f), 0.0f, 1.0f);
        var angle_n_0 : f32 = f32((i32(sign((dot(ortho_0, projected_n_0)))))) * acos(cos_n_0);
        var low0_0 : f32 = cos(angle_n_0 + 1.5707963705062866f);
        var low1_0 : f32 = cos(angle_n_0 - 1.5707963705062866f);
        var horizon0_0 : f32 = low0_0;
        var horizon1_0 : f32 = low1_0;
        var tap_0 : i32 = i32(0);
        loop
        {
            if((tap_0 < i32(6)))
            {
            }
            else
            {
                break;
            }
            var s_0 : f32 = (f32(tap_0) + _S23) / 6.0f;
            var offset_0 : vec2<f32> = omega_0 * vec2<f32>((s_0 * s_0 + 0.0099999997764825821f)) * vec2<f32>(_S22) * ao_0.sizes_0.xy;
            var at0_0 : vec2<f32> = texel_centre_0(centre_0 + offset_0);
            var at1_0 : vec2<f32> = texel_centre_0(centre_0 - offset_0);
            var d0_0 : f32 = horizon_depth_0(at0_0);
            var d1_0 : f32 = horizon_depth_0(at1_0);
            var delta0_0 : vec3<f32>;
            if((d0_0 < 1.0f))
            {
                delta0_0 = view_position_0(mat4x4<f32>(ao_0.inverse_projection_0.data_0[i32(0)][i32(0)], ao_0.inverse_projection_0.data_0[i32(1)][i32(0)], ao_0.inverse_projection_0.data_0[i32(2)][i32(0)], ao_0.inverse_projection_0.data_0[i32(3)][i32(0)], ao_0.inverse_projection_0.data_0[i32(0)][i32(1)], ao_0.inverse_projection_0.data_0[i32(1)][i32(1)], ao_0.inverse_projection_0.data_0[i32(2)][i32(1)], ao_0.inverse_projection_0.data_0[i32(3)][i32(1)], ao_0.inverse_projection_0.data_0[i32(0)][i32(2)], ao_0.inverse_projection_0.data_0[i32(1)][i32(2)], ao_0.inverse_projection_0.data_0[i32(2)][i32(2)], ao_0.inverse_projection_0.data_0[i32(3)][i32(2)], ao_0.inverse_projection_0.data_0[i32(0)][i32(3)], ao_0.inverse_projection_0.data_0[i32(1)][i32(3)], ao_0.inverse_projection_0.data_0[i32(2)][i32(3)], ao_0.inverse_projection_0.data_0[i32(3)][i32(3)]), at0_0, d0_0) - p_5;
            }
            else
            {
                delta0_0 = _S24;
            }
            var dist0_0 : f32 = length(delta0_0);
            if((dist0_0 > 0.0010000000474974513f))
            {
                horizon0_0 = max(horizon0_0, mix(low0_0, dot(delta0_0 / vec3<f32>(dist0_0), _S17), clamp(dist0_0 * _S20 + _S21, 0.0f, 1.0f) * above_plane_0(_S18, delta0_0, dist0_0)));
            }
            var delta1_0 : vec3<f32>;
            if((d1_0 < 1.0f))
            {
                delta1_0 = view_position_0(mat4x4<f32>(ao_0.inverse_projection_0.data_0[i32(0)][i32(0)], ao_0.inverse_projection_0.data_0[i32(1)][i32(0)], ao_0.inverse_projection_0.data_0[i32(2)][i32(0)], ao_0.inverse_projection_0.data_0[i32(3)][i32(0)], ao_0.inverse_projection_0.data_0[i32(0)][i32(1)], ao_0.inverse_projection_0.data_0[i32(1)][i32(1)], ao_0.inverse_projection_0.data_0[i32(2)][i32(1)], ao_0.inverse_projection_0.data_0[i32(3)][i32(1)], ao_0.inverse_projection_0.data_0[i32(0)][i32(2)], ao_0.inverse_projection_0.data_0[i32(1)][i32(2)], ao_0.inverse_projection_0.data_0[i32(2)][i32(2)], ao_0.inverse_projection_0.data_0[i32(3)][i32(2)], ao_0.inverse_projection_0.data_0[i32(0)][i32(3)], ao_0.inverse_projection_0.data_0[i32(1)][i32(3)], ao_0.inverse_projection_0.data_0[i32(2)][i32(3)], ao_0.inverse_projection_0.data_0[i32(3)][i32(3)]), at1_0, d1_0) - p_5;
            }
            else
            {
                delta1_0 = _S24;
            }
            var dist1_0 : f32 = length(delta1_0);
            if((dist1_0 > 0.0010000000474974513f))
            {
                horizon1_0 = max(horizon1_0, mix(low1_0, dot(delta1_0 / vec3<f32>(dist1_0), _S17), clamp(dist1_0 * _S20 + _S21, 0.0f, 1.0f) * above_plane_0(_S18, delta1_0, dist1_0)));
            }
            tap_0 = tap_0 + i32(1);
        }
        var projected_length_1 : f32 = mix(projected_length_0, 1.0f, 0.05000000074505806f);
        var h0_0 : f32 = angle_n_0 + clamp(- acos(clamp(horizon1_0, -1.0f, 1.0f)) - angle_n_0, -1.5707963705062866f, 1.5707963705062866f);
        var h1_0 : f32 = angle_n_0 + clamp(acos(clamp(horizon0_0, -1.0f, 1.0f)) - angle_n_0, -1.5707963705062866f, 1.5707963705062866f);
        var _S25 : f32 = 2.0f * h0_0;
        var _S26 : f32 = sin(angle_n_0);
        var _S27 : f32 = _S25 - angle_n_0;
        var _S28 : f32 = cos(_S27);
        var _S29 : f32 = 2.0f * h1_0;
        var _S30 : f32 = _S29 - angle_n_0;
        var _S31 : f32 = cos(_S30);
        var _S32 : f32 = visibility_0 + projected_length_1 * ((cos_n_0 + _S25 * _S26 - _S28) * 0.25f + (cos_n_0 + _S29 * _S26 - _S31) * 0.25f);
        var _S33 : f32 = open_hemisphere_0 + projected_length_1 * (cos_n_0 + angle_n_0 * _S26);
        var tangent_0 : vec3<f32> = normalize(ortho_0);
        var _S34 : f32 = h1_0 - h0_0;
        var _S35 : f32 = cos(angle_n_0);
        var _S36 : vec3<f32> = bent_0 + vec3<f32>(projected_length_1) * (vec3<f32>((0.5f * (0.5f * (sin(_S30) - sin(_S27)) + _S34 * _S35))) * _S17 + vec3<f32>((0.5f * (-0.5f * (_S31 - _S28) + _S34 * _S26))) * tangent_0);
        var _S37 : vec3<f32> = bent_open_0 + vec3<f32>((projected_length_1 * 1.5707963705062866f)) * (vec3<f32>(_S35) * _S17 + vec3<f32>(_S26) * tangent_0);
        var _S38 : i32 = slice_0 + i32(1);
        visibility_0 = _S32;
        open_hemisphere_0 = _S33;
        bent_0 = _S36;
        bent_open_0 = _S37;
        slice_0 = _S38;
    }
    var _S39 : vec3<f32> = vec3<f32>(0.5f);
    var _S40 : pixelOutput_0 = pixelOutput_0( vec4<f32>(normalize(n_2 + (bent_0 - bent_open_0) / vec3<f32>(3.1415927410125732f)) * _S39 + _S39, clamp(visibility_0 / max(open_hemisphere_0, 9.9999997473787516e-05f), 0.0f, 1.0f)) );
    return _S40;
}

