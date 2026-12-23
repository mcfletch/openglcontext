struct Params_std140_0
{
    @align(16) turn0_0 : vec4<f32>,
    @align(16) turn1_0 : vec4<f32>,
    @align(16) turn2_0 : vec4<f32>,
    @align(16) scale_0 : vec4<f32>,
    @align(16) args_0 : vec4<f32>,
    @align(16) lod_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> params_0 : Params_std140_0;
@binding(0) @group(1) var equirect_map_0 : texture_2d<f32>;

@binding(1) @group(1) var env_sampler_0 : sampler;

@binding(2) @group(1) var env_cube_0 : texture_cube_array<f32>;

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

fn texel_direction_0( face_0 : i32,  at_0 : vec2<f32>,  side_0 : f32) -> vec3<f32>
{
    var st_0 : vec2<f32> = at_0 / vec2<f32>(side_0) * vec2<f32>(2.0f) - vec2<f32>(1.0f);
    var d_0 : vec3<f32>;
    if(face_0 == i32(0))
    {
        d_0 = vec3<f32>(1.0f, - st_0.y, - st_0.x);
    }
    else
    {
        if(face_0 == i32(1))
        {
            d_0 = vec3<f32>(-1.0f, - st_0.y, st_0.x);
        }
        else
        {
            if(face_0 == i32(2))
            {
                d_0 = vec3<f32>(st_0.x, 1.0f, st_0.y);
            }
            else
            {
                if(face_0 == i32(3))
                {
                    d_0 = vec3<f32>(st_0.x, -1.0f, - st_0.y);
                }
                else
                {
                    if(face_0 == i32(4))
                    {
                        d_0 = vec3<f32>(st_0.x, - st_0.y, 1.0f);
                    }
                    else
                    {
                        d_0 = vec3<f32>(- st_0.x, - st_0.y, -1.0f);
                    }
                }
            }
        }
    }
    return normalize(d_0);
}

fn face_direction_0( face_1 : i32,  frag_0 : vec4<f32>) -> vec3<f32>
{
    return texel_direction_0(face_1, frag_0.xy, params_0.args_0.w);
}

fn studio_env_0( d_1 : vec3<f32>) -> vec3<f32>
{
    var t_0 : f32 = clamp(d_1.y * 0.5f + 0.5f, 0.0f, 1.0f);
    var _S3 : f32 = max(dot(d_1, normalize(vec3<f32>(0.44999998807907104f, 0.75f, 0.55000001192092896f))), 0.0f);
    var _S4 : f32 = max(dot(d_1, normalize(vec3<f32>(-0.75f, 0.34999999403953552f, 0.30000001192092896f))), 0.0f);
    return mix(mix(vec3<f32>(0.31999999284744263f, 0.31999999284744263f, 0.33000001311302185f), vec3<f32>(0.55000001192092896f, 0.56000000238418579f, 0.57999998331069946f), vec3<f32>(smoothstep(0.44999998807907104f, 1.0f, t_0))), vec3<f32>(0.029999999329447746f, 0.029999999329447746f, 0.029999999329447746f), vec3<f32>(smoothstep(0.44999998807907104f, 0.0f, t_0))) + vec3<f32>((7.0f * pow(_S3, 60.0f) + 1.6000000238418579f * pow(_S3, 10.0f))) + vec3<f32>((3.0f * pow(_S4, 40.0f) + 0.69999998807907104f * pow(_S4, 8.0f))) + vec3<f32>((4.5f * pow(max(dot(d_1, normalize(vec3<f32>(0.15000000596046448f, 0.44999998807907104f, -0.89999997615814209f))), 0.0f), 90.0f)));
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
fn studio_fragment( _S5 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var _S6 : pixelOutput_0 = pixelOutput_0( vec4<f32>(studio_env_0(face_direction_0(i32(params_0.args_0.x), clip_1)), 1.0f) );
    return _S6;
}

fn dir_to_equirect_0( d_2 : vec3<f32>) -> vec2<f32>
{
    return vec2<f32>(atan2(d_2.z, d_2.x) * 0.15915490686893463f + 0.5f, acos(clamp(d_2.y, -1.0f, 1.0f)) * 0.31830990314483643f);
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
fn equirect_fragment( _S7 : pixelInput_1, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_1
{
    var _S8 : pixelOutput_1 = pixelOutput_1( vec4<f32>((textureSample((equirect_map_0), (env_sampler_0), (dir_to_equirect_0(face_direction_0(i32(params_0.args_0.x), clip_2))))).xyz, 1.0f) );
    return _S8;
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
fn cube_copy_fragment( _S9 : pixelInput_2, @builtin(position) clip_3 : vec4<f32>) -> pixelOutput_2
{
    var _S10 : vec4<f32> = vec4<f32>(face_direction_0(i32(params_0.args_0.x), clip_3), 0.0f);
    var _S11 : pixelOutput_2 = pixelOutput_2( vec4<f32>((textureSample((env_cube_0), (env_sampler_0), ((_S10)).xyz, i32(((_S10)).w))).xyz, 1.0f) );
    return _S11;
}

fn level_texel_0( d_3 : vec3<f32>) -> vec4<f32>
{
    var _S12 : vec4<f32> = vec4<f32>(d_3, 0.0f);
    return (textureSampleLevel((env_cube_0), (env_sampler_0), ((_S12)).xyz, i32(((_S12)).w), (0.0f)));
}

struct pixelOutput_3
{
    @location(0) output_3 : vec4<f32>,
};

struct pixelInput_3
{
    @location(0) uv_4 : vec2<f32>,
};

@fragment
fn downsample_fragment( _S13 : pixelInput_3, @builtin(position) clip_4 : vec4<f32>) -> pixelOutput_3
{
    var face_2 : i32 = i32(params_0.args_0.x);
    var at_1 : vec2<f32> = floor(clip_4.xy) * vec2<f32>(2.0f);
    var side_1 : f32 = params_0.args_0.w * 2.0f;
    var _S14 : pixelOutput_3 = pixelOutput_3( (level_texel_0(texel_direction_0(face_2, at_1 + vec2<f32>(0.5f, 0.5f), side_1)) + level_texel_0(texel_direction_0(face_2, at_1 + vec2<f32>(1.5f, 0.5f), side_1)) + level_texel_0(texel_direction_0(face_2, at_1 + vec2<f32>(0.5f, 1.5f), side_1)) + level_texel_0(texel_direction_0(face_2, at_1 + vec2<f32>(1.5f, 1.5f), side_1))) * vec4<f32>(0.25f) );
    return _S14;
}

fn turned_0( d_4 : vec3<f32>) -> vec3<f32>
{
    return vec3<f32>(dot(d_4, params_0.turn0_0.xyz), dot(d_4, params_0.turn1_0.xyz), dot(d_4, params_0.turn2_0.xyz));
}

@id(0) override FINEST_LEVELS_0 : bool = false;

fn cube_axis_0( direction_0 : vec3<f32>) -> vec3<f32>
{
    var extent_0 : vec3<f32> = abs(direction_0);
    var _S15 : f32 = extent_0.x;
    var _S16 : f32 = extent_0.y;
    var _S17 : bool;
    if((_S15 >= _S16))
    {
        _S17 = (_S15 >= (extent_0.z));
    }
    else
    {
        _S17 = false;
    }
    if(_S17)
    {
        return vec3<f32>(f32((i32(sign((direction_0.x))))), 0.0f, 0.0f);
    }
    if((_S16 >= (extent_0.z)))
    {
        return vec3<f32>(0.0f, f32((i32(sign((direction_0.y))))), 0.0f);
    }
    return vec3<f32>(0.0f, 0.0f, f32((i32(sign((direction_0.z))))));
}

fn cube_level_0( direction_1 : vec3<f32>,  across_0 : vec3<f32>,  down_0 : vec3<f32>,  size_0 : f32) -> f32
{
    var face_3 : vec3<f32> = cube_axis_0(direction_1);
    var _S18 : f32 = max(dot(direction_1, face_3), 9.99999997475242708e-07f);
    var on_face_0 : vec3<f32> = direction_1 / vec3<f32>(_S18);
    var _S19 : vec3<f32> = across_0 - direction_1;
    var _S20 : vec3<f32> = down_0 - direction_1;
    var _S21 : vec3<f32> = max(abs(_S19 - on_face_0 * vec3<f32>(dot(_S19, face_3))), abs(_S20 - on_face_0 * vec3<f32>(dot(_S20, face_3))));
    return log2(max(max(_S21.x, max(_S21.y, _S21.z)) / _S18 * 0.5f * size_0, 9.99999997475242708e-07f));
}

fn cube_quad_level_0( first_0 : vec3<f32>,  across_1 : vec3<f32>,  down_1 : vec3<f32>,  size_1 : f32) -> f32
{
    var face_4 : vec3<f32> = cube_axis_0(first_0);
    var origin_0 : vec3<f32> = first_0 / vec3<f32>(max(dot(first_0, face_4), 9.99999997475242708e-07f));
    var step_across_0 : vec3<f32> = across_1 / vec3<f32>(max(dot(across_1, face_4), 9.99999997475242708e-07f)) - origin_0;
    var step_down_0 : vec3<f32> = down_1 / vec3<f32>(max(dot(down_1, face_4), 9.99999997475242708e-07f)) - origin_0;
    var xx_0 : f32 = dot(step_across_0, step_across_0);
    var yy_0 : f32 = dot(step_down_0, step_down_0);
    var xy_0 : f32 = dot(step_across_0, step_down_0);
    var _S22 : f32 = xx_0 - yy_0;
    return log2(max(sqrt(0.5f * (xx_0 + yy_0 + sqrt(_S22 * _S22 + 4.0f * xy_0 * xy_0))) * 0.5f * size_1, 9.99999997475242708e-07f));
}

struct pixelOutput_4
{
    @location(0) output_4 : vec4<f32>,
};

struct pixelInput_4
{
    @location(0) uv_5 : vec2<f32>,
};

@fragment
fn irradiance_fragment( _S23 : pixelInput_4, @builtin(position) clip_5 : vec4<f32>) -> pixelOutput_4
{
    var n_0 : vec3<f32> = face_direction_0(i32(params_0.args_0.x), clip_5);
    const _S24 : vec3<f32> = vec3<f32>(1.0f, 0.0f, 0.0f);
    var up_0 : vec3<f32>;
    if(((abs(n_0.y)) < 0.99900001287460327f))
    {
        up_0 = vec3<f32>(0.0f, 1.0f, 0.0f);
    }
    else
    {
        up_0 = _S24;
    }
    var right_0 : vec3<f32> = normalize(cross(up_0, n_0));
    var up_1 : vec3<f32> = normalize(cross(n_0, right_0));
    var _S25 : vec3<f32> = vec3<f32>(0.0f);
    var _S26 : vec3<f32> = dpdxCoarse(n_0);
    var _S27 : vec3<f32> = dpdyCoarse(n_0);
    var _S28 : vec3<f32> = dpdxCoarse(right_0);
    var _S29 : vec3<f32> = dpdyCoarse(right_0);
    var _S30 : vec3<f32> = dpdxCoarse(up_1);
    var _S31 : vec3<f32> = dpdyCoarse(up_1);
    var _S32 : vec2<f32> = ((((floor(clip_5.xy))) % ((vec2<f32>(2.0f)))));
    var width_0 : u32;
    var height_0 : u32;
    var cubes_0 : u32;
    {var dim = textureDimensions((env_cube_0));((width_0)) = dim.x;((height_0)) = dim.y;((cubes_0)) = textureNumLayers((env_cube_0));};
    var phi_0 : f32 = 0.0f;
    var irradiance_0 : vec3<f32> = _S25;
    var samples_0 : f32 = 0.0f;
    loop
    {
        if((phi_0 < 6.2831854820251465f))
        {
        }
        else
        {
            break;
        }
        var theta_0 : f32 = 0.0f;
        loop
        {
            if((theta_0 < 1.5707963705062866f))
            {
            }
            else
            {
                break;
            }
            var _S33 : vec3<f32> = vec3<f32>(cos(phi_0));
            var _S34 : vec3<f32> = vec3<f32>(sin(phi_0));
            var _S35 : vec3<f32> = vec3<f32>(cos(theta_0));
            var _S36 : vec3<f32> = vec3<f32>(sin(theta_0));
            var direction_2 : vec3<f32> = turned_0(_S35 * n_0 + _S36 * (_S33 * right_0 + _S34 * up_1));
            var step_across_1 : vec3<f32> = turned_0(_S35 * _S26 + _S36 * (_S33 * _S28 + _S34 * _S30));
            var step_down_1 : vec3<f32> = turned_0(_S35 * _S27 + _S36 * (_S33 * _S29 + _S34 * _S31));
            var level_0 : f32;
            if(FINEST_LEVELS_0)
            {
                level_0 = cube_level_0(direction_2, direction_2 + step_across_1, direction_2 + step_down_1, f32(width_0));
            }
            else
            {
                var first_1 : vec3<f32> = direction_2 - step_across_1 * vec3<f32>(_S32.x) - step_down_1 * vec3<f32>(_S32.y);
                level_0 = cube_quad_level_0(first_1, first_1 + step_across_1, first_1 + step_down_1, f32(width_0));
            }
            var _S37 : vec4<f32> = vec4<f32>(direction_2, 0.0f);
            var irradiance_1 : vec3<f32> = irradiance_0 + min((textureSampleLevel((env_cube_0), (env_sampler_0), ((_S37)).xyz, i32(((_S37)).w), (level_0))).xyz * params_0.scale_0.xyz, vec3<f32>(50.0f)) * _S35 * _S36;
            var samples_1 : f32 = samples_0 + 1.0f;
            theta_0 = theta_0 + 0.02500000037252903f;
            irradiance_0 = irradiance_1;
            samples_0 = samples_1;
        }
        phi_0 = phi_0 + 0.02500000037252903f;
    }
    var _S38 : pixelOutput_4 = pixelOutput_4( vec4<f32>(vec3<f32>(3.1415927410125732f) * irradiance_0 / vec3<f32>(max(samples_0, 1.0f)), 1.0f) );
    return _S38;
}

fn radical_inverse_0( index_1 : u32) -> f32
{
    return f32(reverseBits(index_1)) * 2.32830643653869629e-10f;
}

fn hammersley_0( index_2 : u32,  count_0 : u32) -> vec2<f32>
{
    return vec2<f32>(f32(index_2) / f32(count_0), radical_inverse_0(index_2));
}

fn importance_sample_ggx_0( xi_0 : vec2<f32>,  n_1 : vec3<f32>,  alpha_0 : f32) -> vec3<f32>
{
    var phi_1 : f32 = 6.2831854820251465f * xi_0.x;
    var _S39 : f32 = xi_0.y;
    var cos_theta_0 : f32 = sqrt((1.0f - _S39) / (1.0f + (alpha_0 * alpha_0 - 1.0f) * _S39));
    var sin_theta_0 : f32 = sqrt(1.0f - cos_theta_0 * cos_theta_0);
    var _S40 : f32 = cos(phi_1) * sin_theta_0;
    var _S41 : f32 = sin(phi_1) * sin_theta_0;
    const _S42 : vec3<f32> = vec3<f32>(1.0f, 0.0f, 0.0f);
    var up_2 : vec3<f32>;
    if(((abs(n_1.z)) < 0.99900001287460327f))
    {
        up_2 = vec3<f32>(0.0f, 0.0f, 1.0f);
    }
    else
    {
        up_2 = _S42;
    }
    var tangent_0 : vec3<f32> = normalize(cross(up_2, n_1));
    return normalize(tangent_0 * vec3<f32>(_S40) + cross(n_1, tangent_0) * vec3<f32>(_S41) + n_1 * vec3<f32>(cos_theta_0));
}

fn d_ggx_0( n_dot_h_0 : f32,  alpha_1 : f32) -> f32
{
    var a2_0 : f32 = alpha_1 * alpha_1;
    var d_5 : f32 = n_dot_h_0 * n_dot_h_0 * (a2_0 - 1.0f) + 1.0f;
    return a2_0 / max(3.1415927410125732f * d_5 * d_5, 1.00000001168609742e-07f);
}

struct pixelOutput_5
{
    @location(0) output_5 : vec4<f32>,
};

struct pixelInput_5
{
    @location(0) uv_6 : vec2<f32>,
};

@fragment
fn prefilter_fragment( _S43 : pixelInput_5, @builtin(position) clip_6 : vec4<f32>) -> pixelOutput_5
{
    var n_2 : vec3<f32> = face_direction_0(i32(params_0.args_0.x), clip_6);
    var roughness_0 : f32 = params_0.args_0.y;
    var _S44 : f32 = roughness_0 * roughness_0;
    var _S45 : vec3<f32> = vec3<f32>(0.0f);
    var i_0 : u32 = u32(0);
    var prefiltered_0 : vec3<f32> = _S45;
    var total_0 : f32 = 0.0f;
    loop
    {
        if((i_0 < u32(128)))
        {
        }
        else
        {
            break;
        }
        var h_0 : vec3<f32> = importance_sample_ggx_0(hammersley_0(i_0, u32(128)), n_2, _S44);
        var _S46 : f32 = dot(n_2, h_0);
        var l_0 : vec3<f32> = normalize(vec3<f32>((2.0f * _S46)) * h_0 - n_2);
        var _S47 : f32 = max(dot(n_2, l_0), 0.0f);
        if((_S47 > 0.0f))
        {
            var _S48 : f32 = max(_S46, 0.0f);
            var texel_solid_angle_0 : f32 = 12.566370964050293f / (6.0f * params_0.args_0.z * params_0.args_0.z);
            var sample_solid_angle_0 : f32 = 1.0f / (128.0f * (d_ggx_0(_S48, _S44) * _S48 / (4.0f * max(dot(h_0, n_2), 9.9999997473787516e-05f)) + 9.9999997473787516e-05f));
            var mip_0 : f32;
            if(roughness_0 != 0.0f)
            {
                mip_0 = 0.5f * log2(sample_solid_angle_0 / texel_solid_angle_0);
            }
            else
            {
                mip_0 = 0.0f;
            }
            var _S49 : vec4<f32> = vec4<f32>(turned_0(l_0), 0.0f);
            var total_1 : f32 = total_0 + _S47;
            prefiltered_0 = prefiltered_0 + min((textureSampleLevel((env_cube_0), (env_sampler_0), ((_S49)).xyz, i32(((_S49)).w), (mip_0))).xyz * params_0.scale_0.xyz, vec3<f32>(50.0f)) * vec3<f32>(_S47);
            total_0 = total_1;
        }
        i_0 = i_0 + u32(1);
    }
    var _S50 : pixelOutput_5 = pixelOutput_5( vec4<f32>(prefiltered_0 / vec3<f32>(max(total_0, 9.9999997473787516e-05f)), 1.0f) );
    return _S50;
}

struct pixelOutput_6
{
    @location(0) output_6 : vec4<f32>,
};

struct pixelInput_6
{
    @location(0) uv_7 : vec2<f32>,
};

@fragment
fn resample_fragment( _S51 : pixelInput_6, @builtin(position) clip_7 : vec4<f32>) -> pixelOutput_6
{
    var _S52 : vec4<f32> = vec4<f32>(turned_0(face_direction_0(i32(params_0.args_0.x), clip_7)), 0.0f);
    var _S53 : pixelOutput_6 = pixelOutput_6( vec4<f32>((textureSampleLevel((env_cube_0), (env_sampler_0), ((_S52)).xyz, i32(((_S52)).w), (params_0.lod_0.x))).xyz * params_0.scale_0.xyz, 1.0f) );
    return _S53;
}

fn geometry_schlick_ggx_0( n_dot_v_0 : f32,  roughness_1 : f32) -> f32
{
    var k_0 : f32 = roughness_1 * roughness_1 / 2.0f;
    return n_dot_v_0 / (n_dot_v_0 * (1.0f - k_0) + k_0);
}

fn d_charlie_0( sheen_roughness_0 : f32,  n_dot_h_1 : f32) -> f32
{
    var _S54 : f32 = max(sheen_roughness_0, 9.99999997475242708e-07f);
    var inv_r_0 : f32 = 1.0f / (_S54 * _S54);
    return (2.0f + inv_r_0) * pow(max(1.0f - n_dot_h_1 * n_dot_h_1, 0.0078125f), inv_r_0 * 0.5f) / 6.2831854820251465f;
}

fn lambda_sheen_helper_0( x_0 : f32,  alpha_g_0 : f32) -> f32
{
    var _S55 : f32 = 1.0f - alpha_g_0;
    var one_minus_alpha_sq_0 : f32 = _S55 * _S55;
    return mix(21.547300338745117f, 25.324499130249023f, one_minus_alpha_sq_0) / (1.0f + mix(3.8298699855804443f, 3.324350118637085f, one_minus_alpha_sq_0) * pow(x_0, mix(0.19822999835014343f, 0.16800999641418457f, one_minus_alpha_sq_0))) + mix(-1.9775999784469604f, -1.2739299535751343f, one_minus_alpha_sq_0) * x_0 + mix(-4.3205399513244629f, -4.8596701622009277f, one_minus_alpha_sq_0);
}

fn lambda_sheen_0( cos_theta_1 : f32,  alpha_g_1 : f32) -> f32
{
    if(((abs(cos_theta_1)) < 0.5f))
    {
        return exp(lambda_sheen_helper_0(cos_theta_1, alpha_g_1));
    }
    return exp(2.0f * lambda_sheen_helper_0(0.5f, alpha_g_1) - lambda_sheen_helper_0(1.0f - cos_theta_1, alpha_g_1));
}

fn v_sheen_0( n_dot_l_0 : f32,  n_dot_v_1 : f32,  sheen_roughness_1 : f32) -> f32
{
    var _S56 : f32 = max(sheen_roughness_1, 9.99999997475242708e-07f);
    var alpha_g_2 : f32 = _S56 * _S56;
    return clamp(1.0f / ((1.0f + lambda_sheen_0(n_dot_v_1, alpha_g_2) + lambda_sheen_0(n_dot_l_0, alpha_g_2)) * (4.0f * n_dot_v_1 * n_dot_l_0)), 0.0f, 1.0f);
}

fn integrate_charlie_0( n_dot_v_2 : f32,  roughness_2 : f32) -> f32
{
    var _S57 : vec3<f32> = vec3<f32>(sqrt(1.0f - n_dot_v_2 * n_dot_v_2), 0.0f, n_dot_v_2);
    var i_1 : u32 = u32(0);
    var total_2 : f32 = 0.0f;
    loop
    {
        if((i_1 < u32(512)))
        {
        }
        else
        {
            break;
        }
        var xi_1 : vec2<f32> = hammersley_0(i_1, u32(512));
        var cos_t_0 : f32 = xi_1.y;
        var sin_t_0 : f32 = sqrt(max(1.0f - cos_t_0 * cos_t_0, 0.0f));
        var phi_2 : f32 = 6.2831854820251465f * xi_1.x;
        var l_1 : vec3<f32> = vec3<f32>(cos(phi_2) * sin_t_0, sin(phi_2) * sin_t_0, cos_t_0);
        if((cos_t_0 > 0.0f))
        {
            total_2 = total_2 + d_charlie_0(roughness_2, max(normalize(_S57 + l_1).z, 0.0f)) * v_sheen_0(cos_t_0, n_dot_v_2, roughness_2) * cos_t_0;
        }
        i_1 = i_1 + u32(1);
    }
    return total_2 * 2.0f * 3.1415927410125732f / 512.0f;
}

struct pixelOutput_7
{
    @location(0) output_7 : vec4<f32>,
};

struct pixelInput_7
{
    @location(0) uv_8 : vec2<f32>,
};

@fragment
fn brdf_fragment( _S58 : pixelInput_7, @builtin(position) clip_8 : vec4<f32>) -> pixelOutput_7
{
    var uv_9 : vec2<f32> = clip_8.xy / vec2<f32>(params_0.args_0.w);
    var _S59 : f32 = max(uv_9.x, 0.0010000000474974513f);
    var _S60 : f32 = max(uv_9.y, 0.0010000000474974513f);
    var _S61 : vec3<f32> = vec3<f32>(sqrt(1.0f - _S59 * _S59), 0.0f, _S59);
    const _S62 : vec3<f32> = vec3<f32>(0.0f, 0.0f, 1.0f);
    var _S63 : f32 = _S60 * _S60;
    var i_2 : u32 = u32(0);
    var a_0 : f32 = 0.0f;
    var b_0 : f32 = 0.0f;
    loop
    {
        if((i_2 < u32(512)))
        {
        }
        else
        {
            break;
        }
        var h_1 : vec3<f32> = importance_sample_ggx_0(hammersley_0(i_2, u32(512)), _S62, _S63);
        var _S64 : f32 = dot(_S61, h_1);
        var _S65 : f32 = max(normalize(vec3<f32>((2.0f * _S64)) * h_1 - _S61).z, 0.0f);
        var _S66 : f32 = max(h_1.z, 0.0f);
        var _S67 : f32 = max(_S64, 0.0f);
        if((_S65 > 0.0f))
        {
            var g_vis_0 : f32 = geometry_schlick_ggx_0(_S65, _S60) * geometry_schlick_ggx_0(_S59, _S60) * _S67 / max(_S66 * _S59, 9.99999997475242708e-07f);
            var fc_0 : f32 = pow(1.0f - _S67, 5.0f);
            var b_1 : f32 = b_0 + fc_0 * g_vis_0;
            a_0 = a_0 + (1.0f - fc_0) * g_vis_0;
            b_0 = b_1;
        }
        i_2 = i_2 + u32(1);
    }
    var _S68 : pixelOutput_7 = pixelOutput_7( vec4<f32>(a_0 / 512.0f, b_0 / 512.0f, integrate_charlie_0(_S59, _S60), 1.0f) );
    return _S68;
}

