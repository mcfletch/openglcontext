@binding(0) @group(1) var scene_0 : texture_2d<f32>;

@binding(1) @group(1) var g_surface_0 : texture_2d<f32>;

@binding(5) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(6) @group(1) var g_normal_0 : texture_2d<f32>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct ScreenApply_std140_0
{
    @align(16) inverse_projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) params_0 : vec4<f32>,
    @align(16) sizes_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> apply_0 : ScreenApply_std140_0;
@binding(4) @group(1) var reflection_0 : texture_2d<f32>;

@binding(8) @group(1) var occlusion_0 : texture_2d<f32>;

@binding(2) @group(1) var g_specular_0 : texture_2d<f32>;

@binding(3) @group(1) var g_weight_0 : texture_2d<f32>;

@binding(7) @group(1) var g_diffuse_0 : texture_2d<f32>;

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

fn octahedral_fold_0( code_0 : vec2<f32>) -> vec2<f32>
{
    var _S3 : vec2<f32> = vec2<f32>(1.0f);
    return (_S3 - abs(code_0.yx)) * select(vec2<f32>(-1.0f), _S3, (code_0 >= vec2<f32>(0.0f)));
}

fn decode_normal_octahedral_0( code_1 : vec2<f32>) -> vec3<f32>
{
    var n_0 : vec3<f32> = vec3<f32>(code_1, 1.0f - abs(code_1.x) - abs(code_1.y));
    var _S4 : f32 = n_0.z;
    var n_1 : vec3<f32>;
    if((_S4 < 0.0f))
    {
        n_1 = vec3<f32>(octahedral_fold_0(n_0.xy), _S4);
    }
    else
    {
        n_1 = n_0;
    }
    return normalize(n_1);
}

fn view_normal_at_0( pixel_1 : vec2<i32>) -> vec3<f32>
{
    var _S5 : vec3<i32> = vec3<i32>(flip_row_0(pixel_1), i32(0));
    return decode_normal_octahedral_0((textureLoad((g_normal_0), ((_S5)).xy, ((_S5)).z)).xy);
}

fn depth_at_0( pixel_2 : vec2<i32>) -> f32
{
    var _S6 : vec3<i32> = vec3<i32>(flip_row_0(pixel_2), i32(0));
    return (textureLoad((scene_depth_0), ((_S6)).xy, ((_S6)).z));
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

struct UpsampleCentre_0
{
     position_0 : vec3<f32>,
     flat_normal_0 : vec3<f32>,
     distance_0 : f32,
};

fn upsample_centre_0( inverse_projection_4 : mat4x4<f32>,  texel_2 : vec2<f32>,  pixel_5 : vec2<i32>,  shading_1 : vec3<f32>) -> UpsampleCentre_0
{
    var centre_0 : UpsampleCentre_0;
    var _S11 : vec3<f32> = view_position_0(inverse_projection_4, (vec2<f32>(pixel_5) + vec2<f32>(0.5f)) * texel_2, depth_at_0(pixel_5));
    centre_0.position_0 = _S11;
    centre_0.flat_normal_0 = geometric_normal_0(inverse_projection_4, texel_2, pixel_5, _S11, shading_1);
    centre_0.distance_0 = - _S11.z;
    return centre_0;
}

fn upsample_weight_0( centre_1 : UpsampleCentre_0,  inverse_projection_5 : mat4x4<f32>,  texel_3 : vec2<f32>,  other_0 : vec2<i32>) -> f32
{
    var position_1 : vec3<f32> = view_position_0(inverse_projection_5, (vec2<f32>(other_0) + vec2<f32>(0.5f)) * texel_3, depth_at_0(other_0));
    return exp(- abs(dot(position_1 - centre_1.position_0, centre_1.flat_normal_0)) / (0.0099999997764825821f * centre_1.distance_0 + 0.0099999997764825821f)) * pow(max(dot(centre_1.flat_normal_0, geometric_normal_0(inverse_projection_5, texel_3, other_0, position_1, view_normal_at_0(other_0))), 0.0f), 8.0f);
}

fn reflection_fade_0( roughness_0 : f32,  limit_1 : f32,  traced_0 : bool) -> f32
{
    var _S12 : f32;
    if(traced_0)
    {
        _S12 = 0.94999998807907104f;
    }
    else
    {
        _S12 = 0.80000001192092896f;
    }
    return 1.0f - smoothstep(_S12 * limit_1, limit_1, roughness_0);
}

fn multi_bounce_0( visibility_0 : f32,  albedo_0 : f32) -> f32
{
    return max(visibility_0, ((visibility_0 * (2.0404000282287598f * albedo_0 - 0.33239999413490295f) + (-4.795100212097168f * albedo_0 + 0.64170002937316895f)) * visibility_0 + (2.7551999092102051f * albedo_0 + 0.69029998779296875f)) * visibility_0);
}

fn cap_overlap_0( a_0 : f32,  b_0 : f32,  delta_0 : f32) -> f32
{
    var low_0 : f32 = abs(a_0 - b_0);
    var whole_0 : f32 = 6.2831854820251465f * (1.0f - cos(min(a_0, b_0)));
    var _S13 : f32 = a_0 + b_0;
    if((delta_0 >= _S13))
    {
        return 0.0f;
    }
    var t_0 : f32;
    if((delta_0 > low_0))
    {
        t_0 = (delta_0 - low_0) / max(_S13 - low_0, 9.9999997473787516e-05f);
    }
    else
    {
        t_0 = 0.0f;
    }
    return smoothstep(0.0f, 1.0f, 1.0f - t_0) * whole_0 / max(6.2831854820251465f * (1.0f - cos(b_0)), 9.9999997473787516e-05f);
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
fn apply_fragment( _S14 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var found_total_0 : f32;
    var bent_0 : vec3<f32>;
    var _S15 : vec2<i32> = vec2<i32>(clip_1.xy);
    var _S16 : vec3<i32> = vec3<i32>(_S15, i32(0));
    var colour_0 : vec4<f32> = (textureLoad((scene_0), ((_S16)).xy, ((_S16)).z));
    var surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S16)).xy, ((_S16)).z));
    var kind_0 : f32 = surface_0.z * 255.0f;
    var depth_1 : f32 = (textureLoad((scene_depth_0), ((_S16)).xy, ((_S16)).z));
    var _S17 : bool = (kind_0 >= 0.5f);
    var reflected_0 : bool;
    if(_S17)
    {
        reflected_0 = (kind_0 <= 4.5f);
    }
    else
    {
        reflected_0 = false;
    }
    var occluded_0 : bool;
    if(_S17)
    {
        occluded_0 = (depth_1 < 1.0f);
    }
    else
    {
        occluded_0 = false;
    }
    var _S18 : bool;
    if(!reflected_0)
    {
        _S18 = !occluded_0;
    }
    else
    {
        _S18 = false;
    }
    if(_S18)
    {
        var _S19 : pixelOutput_0 = pixelOutput_0( colour_0 );
        return _S19;
    }
    var pixel_6 : vec2<i32> = flip_row_0(_S15);
    var n_2 : vec3<f32> = view_normal_at_0(pixel_6);
    var here_0 : UpsampleCentre_0 = upsample_centre_0(mat4x4<f32>(apply_0.inverse_projection_0.data_0[i32(0)][i32(0)], apply_0.inverse_projection_0.data_0[i32(1)][i32(0)], apply_0.inverse_projection_0.data_0[i32(2)][i32(0)], apply_0.inverse_projection_0.data_0[i32(3)][i32(0)], apply_0.inverse_projection_0.data_0[i32(0)][i32(1)], apply_0.inverse_projection_0.data_0[i32(1)][i32(1)], apply_0.inverse_projection_0.data_0[i32(2)][i32(1)], apply_0.inverse_projection_0.data_0[i32(3)][i32(1)], apply_0.inverse_projection_0.data_0[i32(0)][i32(2)], apply_0.inverse_projection_0.data_0[i32(1)][i32(2)], apply_0.inverse_projection_0.data_0[i32(2)][i32(2)], apply_0.inverse_projection_0.data_0[i32(3)][i32(2)], apply_0.inverse_projection_0.data_0[i32(0)][i32(3)], apply_0.inverse_projection_0.data_0[i32(1)][i32(3)], apply_0.inverse_projection_0.data_0[i32(2)][i32(3)], apply_0.inverse_projection_0.data_0[i32(3)][i32(3)]), apply_0.sizes_0.xy, pixel_6, n_2);
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((reflection_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var _S20 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1));
    var half_position_0 : vec2<f32> = vec2<f32>(pixel_6) * vec2<f32>(0.5f);
    var _S21 : vec2<i32> = vec2<i32>(floor(half_position_0));
    var _S22 : vec2<f32> = half_position_0 - vec2<f32>(_S21);
    var _S23 : vec3<f32> = vec3<f32>(0.0f);
    var found_2 : vec4<f32> = vec4<f32>(0.0f);
    var found_total_1 : f32 = 0.0f;
    var visibility_1 : f32 = 0.0f;
    var bent_1 : vec3<f32> = _S23;
    var visible_total_0 : f32 = 0.0f;
    var dy_0 : i32 = i32(0);
    loop
    {
        if((dy_0 < i32(2)))
        {
        }
        else
        {
            break;
        }
        var found_3 : vec4<f32> = found_2;
        found_total_0 = found_total_1;
        var visibility_2 : f32 = visibility_1;
        bent_0 = bent_1;
        var visible_total_1 : f32 = visible_total_0;
        var dx_0 : i32 = i32(0);
        loop
        {
            if((dx_0 < i32(2)))
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = clamp(_S21 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), _S20);
            var other_1 : vec2<i32> = at_0 * vec2<i32>(i32(2));
            var _S24 : f32;
            if(dx_0 == i32(0))
            {
                _S24 = 1.0f - _S22.x;
            }
            else
            {
                _S24 = _S22.x;
            }
            var _S25 : f32;
            if(dy_0 == i32(0))
            {
                _S25 = 1.0f - _S22.y;
            }
            else
            {
                _S25 = _S22.y;
            }
            var alike_0 : f32 = _S24 * _S25 * upsample_weight_0(here_0, mat4x4<f32>(apply_0.inverse_projection_0.data_0[i32(0)][i32(0)], apply_0.inverse_projection_0.data_0[i32(1)][i32(0)], apply_0.inverse_projection_0.data_0[i32(2)][i32(0)], apply_0.inverse_projection_0.data_0[i32(3)][i32(0)], apply_0.inverse_projection_0.data_0[i32(0)][i32(1)], apply_0.inverse_projection_0.data_0[i32(1)][i32(1)], apply_0.inverse_projection_0.data_0[i32(2)][i32(1)], apply_0.inverse_projection_0.data_0[i32(3)][i32(1)], apply_0.inverse_projection_0.data_0[i32(0)][i32(2)], apply_0.inverse_projection_0.data_0[i32(1)][i32(2)], apply_0.inverse_projection_0.data_0[i32(2)][i32(2)], apply_0.inverse_projection_0.data_0[i32(3)][i32(2)], apply_0.inverse_projection_0.data_0[i32(0)][i32(3)], apply_0.inverse_projection_0.data_0[i32(1)][i32(3)], apply_0.inverse_projection_0.data_0[i32(2)][i32(3)], apply_0.inverse_projection_0.data_0[i32(3)][i32(3)]), apply_0.sizes_0.xy, other_1);
            var tap_0 : vec3<i32> = vec3<i32>(at_0.x, _S20.y - at_0.y, i32(0));
            if(reflected_0)
            {
                var _S26 : vec3<i32> = vec3<i32>(flip_row_0(other_1), i32(0));
                var w_0 : f32 = alike_0 * exp(- abs((textureLoad((g_surface_0), ((_S26)).xy, ((_S26)).z)).x - surface_0.x) * 8.0f) + 9.9999997473787516e-06f;
                var _S27 : f32 = found_total_0 + w_0;
                found_3 = found_3 + vec4<f32>(w_0) * (textureLoad((reflection_0), ((tap_0)).xy, ((tap_0)).z));
                found_total_0 = _S27;
            }
            if(occluded_0)
            {
                var w_1 : f32 = alike_0 + 9.9999997473787516e-06f;
                var taken_0 : vec4<f32> = (textureLoad((occlusion_0), ((tap_0)).xy, ((tap_0)).z));
                var _S28 : vec3<f32> = bent_0 + vec3<f32>(w_1) * (taken_0.xyz * vec3<f32>(2.0f) - vec3<f32>(1.0f));
                var _S29 : f32 = visible_total_1 + w_1;
                visibility_2 = visibility_2 + w_1 * taken_0.w;
                bent_0 = _S28;
                visible_total_1 = _S29;
            }
            dx_0 = dx_0 + i32(1);
        }
        var _S30 : i32 = dy_0 + i32(1);
        found_2 = found_3;
        found_total_1 = found_total_0;
        visibility_1 = visibility_2;
        bent_1 = bent_0;
        visible_total_0 = visible_total_1;
        dy_0 = _S30;
    }
    var specular_0 : vec3<f32> = (textureLoad((g_specular_0), ((_S16)).xy, ((_S16)).z)).xyz;
    var _S31 : vec3<f32> = colour_0.xyz;
    var specular_1 : vec3<f32>;
    if(reflected_0)
    {
        var found_4 : vec4<f32> = found_2 / vec4<f32>(found_total_1);
        var fade_0 : f32 = reflection_fade_0(surface_0.x, apply_0.params_0.x, ((apply_0.params_0.y) > 0.5f));
        var coverage_0 : f32 = clamp(found_4.w, 0.0f, 1.0f) * fade_0;
        var _S32 : vec3<f32> = max(_S31 - vec3<f32>(coverage_0) * specular_0 + found_4.xyz * vec3<f32>(fade_0) * (textureLoad((g_weight_0), ((_S16)).xy, ((_S16)).z)).xyz, _S23);
        if(((apply_0.params_0.y) > 0.5f))
        {
            found_total_0 = 1.0f - fade_0;
        }
        else
        {
            found_total_0 = 1.0f - coverage_0;
        }
        var _S33 : vec3<f32> = vec3<f32>(found_total_0) * specular_0;
        bent_0 = _S32;
        specular_1 = _S33;
    }
    else
    {
        bent_0 = _S31;
        specular_1 = specular_0;
    }
    if(!occluded_0)
    {
        var _S34 : pixelOutput_0 = pixelOutput_0( vec4<f32>(bent_0, colour_0.w) );
        return _S34;
    }
    var visibility_3 : f32 = pow(clamp(visibility_1 / visible_total_0, 0.0f, 1.0f), apply_0.params_0.z);
    if(((dot(bent_1, bent_1)) > 9.99999993922529029e-09f))
    {
        bent_1 = normalize(bent_1);
    }
    else
    {
        bent_1 = n_2;
    }
    var visibility_4 : f32 = mix(1.0f, visibility_3, smoothstep(0.0f, 0.11999999731779099f, dot(n_2, normalize(- here_0.position_0))));
    var bent_2 : vec3<f32> = normalize(mix(n_2, bent_1, vec3<f32>(smoothstep(0.0f, 0.30000001192092896f, 1.0f - visibility_4))));
    var diffuse_visible_0 : f32 = multi_bounce_0(visibility_4, surface_0.w);
    if((kind_0 < 4.5f))
    {
        var r_0 : vec3<f32> = reflect(normalize(here_0.position_0), n_2);
        var lobe_0 : f32 = clamp(1.5707963705062866f * surface_0.x, 0.05000000074505806f, 1.5707963705062866f);
        found_total_0 = clamp(cap_overlap_0(asin(sqrt(clamp(visibility_4, 0.0f, 1.0f))), lobe_0, acos(clamp(dot(bent_2, r_0), -1.0f, 1.0f))) / max(cap_overlap_0(1.5707963705062866f, lobe_0, acos(clamp(dot(n_2, r_0), -1.0f, 1.0f))), 0.0010000000474974513f), 0.0f, 1.0f);
    }
    else
    {
        found_total_0 = 1.0f;
    }
    var _S35 : pixelOutput_0 = pixelOutput_0( vec4<f32>(max(bent_0 - vec3<f32>((1.0f - diffuse_visible_0)) * (textureLoad((g_diffuse_0), ((_S16)).xy, ((_S16)).z)).xyz - vec3<f32>((1.0f - found_total_0)) * specular_1, _S23), colour_0.w) );
    return _S35;
}

