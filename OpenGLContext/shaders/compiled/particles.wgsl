struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Light_std140_0
{
    @align(16) kind_0 : vec4<f32>,
    @align(16) color_0 : vec4<f32>,
    @align(16) position_0 : vec4<f32>,
    @align(16) direction_0 : vec4<f32>,
    @align(16) attenuation_0 : vec4<f32>,
    @align(16) spot_0 : vec4<f32>,
};

struct _Array_std140_Light8_0
{
    @align(16) data_1 : array<Light_std140_0, i32(8)>,
};

struct Particles_std140_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) clip_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) point_size_0 : vec4<f32>,
    @align(16) point_attenuation_0 : vec4<f32>,
    @align(16) tex_row_s_0 : vec4<f32>,
    @align(16) tex_row_t_0 : vec4<f32>,
    @align(16) start_color_0 : vec4<f32>,
    @align(16) end_color_0 : vec4<f32>,
    @align(16) size_0 : vec4<f32>,
    @align(16) view_0 : vec4<f32>,
    @align(16) kind_1 : vec4<f32>,
    @align(16) normal_matrix_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) emissive_0 : vec4<f32>,
    @align(16) specular_0 : vec4<f32>,
    @align(16) material_0 : vec4<f32>,
    @align(16) clip_count_0 : vec4<f32>,
    @align(16) clip_planes_0 : array<vec4<f32>, i32(8)>,
    @align(16) frames_0 : array<vec4<f32>, i32(64)>,
    @align(16) lights_0 : _Array_std140_Light8_0,
};

@binding(0) @group(0) var<uniform> particles_0 : Particles_std140_0;
@binding(1) @group(0) var sprite_texture_0 : texture_2d<f32>;

@binding(2) @group(0) var sprite_sampler_0 : sampler;

fn clip_distance_0( index_0 : i32,  position_1 : vec4<f32>) -> f32
{
    if(index_0 < i32(particles_0.clip_count_0.x + 0.5f))
    {
        return dot(particles_0.clip_planes_0[index_0], position_1);
    }
    return 1.0f;
}

fn frame_corner_0( vertex_0 : u32) -> u32
{
    var k_0 : u32 = vertex_0 % u32(4);
    var _S1 : u32;
    if(k_0 >= u32(2))
    {
        _S1 = u32(5) - k_0;
    }
    else
    {
        _S1 = k_0;
    }
    return _S1;
}

struct ParticleOutput_0
{
    @builtin(position) clip_1 : vec4<f32>,
    @location(0) corner_0 : vec2<f32>,
    @location(1) tex_coord_0 : vec2<f32>,
    @location(2) color_1 : vec4<f32>,
    @location(3) eye_0 : vec3<f32>,
    @location(4) eye_normal_0 : vec3<f32>,
    @location(5) clip_low_0 : vec4<f32>,
    @location(6) clip_high_0 : vec4<f32>,
};

struct vertexInput_0
{
    @location(0) corner_1 : vec2<f32>,
    @location(1) particle_0 : vec4<f32>,
    @location(2) params_0 : vec4<f32>,
    @location(3) particle_color_0 : vec4<f32>,
    @location(4) velocity_0 : vec3<f32>,
};

@vertex
fn particle_vertex( _S2 : vertexInput_0, @builtin(vertex_index) vertex_1 : u32) -> ParticleOutput_0
{
    var result_0 : ParticleOutput_0;
    var shape_0 : i32 = i32(particles_0.kind_1.x + 0.5f);
    var life_0 : f32 = clamp(_S2.params_0.y, 0.0f, 1.0f);
    var size_1 : vec2<f32> = particles_0.size_0.xy * vec2<f32>(_S2.particle_0.w) * vec2<f32>(mix(particles_0.size_0.z, particles_0.size_0.w, life_0));
    var _S3 : bool = shape_0 == i32(1);
    var centre_0 : vec4<f32>;
    var along_0 : vec3<f32>;
    if(_S3)
    {
        centre_0 = (((vec4<f32>(_S2.particle_0.xyz + vec3<f32>(_S2.corner_1 * size_1, 0.0f), 1.0f)) * (mat4x4<f32>(particles_0.model_view_0.data_0[i32(0)][i32(0)], particles_0.model_view_0.data_0[i32(1)][i32(0)], particles_0.model_view_0.data_0[i32(2)][i32(0)], particles_0.model_view_0.data_0[i32(3)][i32(0)], particles_0.model_view_0.data_0[i32(0)][i32(1)], particles_0.model_view_0.data_0[i32(1)][i32(1)], particles_0.model_view_0.data_0[i32(2)][i32(1)], particles_0.model_view_0.data_0[i32(3)][i32(1)], particles_0.model_view_0.data_0[i32(0)][i32(2)], particles_0.model_view_0.data_0[i32(1)][i32(2)], particles_0.model_view_0.data_0[i32(2)][i32(2)], particles_0.model_view_0.data_0[i32(3)][i32(2)], particles_0.model_view_0.data_0[i32(0)][i32(3)], particles_0.model_view_0.data_0[i32(1)][i32(3)], particles_0.model_view_0.data_0[i32(2)][i32(3)], particles_0.model_view_0.data_0[i32(3)][i32(3)]))));
    }
    else
    {
        if(shape_0 == i32(2))
        {
            var speed_0 : f32 = length(_S2.velocity_0);
            var _S4 : vec3<f32> = vec3<f32>(0.0f);
            if(speed_0 > 0.0f)
            {
                along_0 = _S2.velocity_0 / vec3<f32>(speed_0);
            }
            else
            {
                along_0 = _S4;
            }
            centre_0 = (((vec4<f32>(_S2.particle_0.xyz + along_0 * vec3<f32>((_S2.corner_1.y * size_1.y)), 1.0f)) * (mat4x4<f32>(particles_0.model_view_0.data_0[i32(0)][i32(0)], particles_0.model_view_0.data_0[i32(1)][i32(0)], particles_0.model_view_0.data_0[i32(2)][i32(0)], particles_0.model_view_0.data_0[i32(3)][i32(0)], particles_0.model_view_0.data_0[i32(0)][i32(1)], particles_0.model_view_0.data_0[i32(1)][i32(1)], particles_0.model_view_0.data_0[i32(2)][i32(1)], particles_0.model_view_0.data_0[i32(3)][i32(1)], particles_0.model_view_0.data_0[i32(0)][i32(2)], particles_0.model_view_0.data_0[i32(1)][i32(2)], particles_0.model_view_0.data_0[i32(2)][i32(2)], particles_0.model_view_0.data_0[i32(3)][i32(2)], particles_0.model_view_0.data_0[i32(0)][i32(3)], particles_0.model_view_0.data_0[i32(1)][i32(3)], particles_0.model_view_0.data_0[i32(2)][i32(3)], particles_0.model_view_0.data_0[i32(3)][i32(3)]))));
        }
        else
        {
            var centre_1 : vec4<f32> = (((vec4<f32>(_S2.particle_0.xyz, 1.0f)) * (mat4x4<f32>(particles_0.model_view_0.data_0[i32(0)][i32(0)], particles_0.model_view_0.data_0[i32(1)][i32(0)], particles_0.model_view_0.data_0[i32(2)][i32(0)], particles_0.model_view_0.data_0[i32(3)][i32(0)], particles_0.model_view_0.data_0[i32(0)][i32(1)], particles_0.model_view_0.data_0[i32(1)][i32(1)], particles_0.model_view_0.data_0[i32(2)][i32(1)], particles_0.model_view_0.data_0[i32(3)][i32(1)], particles_0.model_view_0.data_0[i32(0)][i32(2)], particles_0.model_view_0.data_0[i32(1)][i32(2)], particles_0.model_view_0.data_0[i32(2)][i32(2)], particles_0.model_view_0.data_0[i32(3)][i32(2)], particles_0.model_view_0.data_0[i32(0)][i32(3)], particles_0.model_view_0.data_0[i32(1)][i32(3)], particles_0.model_view_0.data_0[i32(2)][i32(3)], particles_0.model_view_0.data_0[i32(3)][i32(3)]))));
            if(shape_0 == i32(0))
            {
                var _S5 : f32 = _S2.params_0.x;
                var c_0 : f32 = cos(_S5);
                var s_0 : f32 = sin(_S5);
                var scaled_0 : vec2<f32> = _S2.corner_1 * size_1;
                var _S6 : f32 = scaled_0.x;
                var _S7 : f32 = scaled_0.y;
                centre_0 = vec4<f32>(centre_1.xy + vec2<f32>(_S6 * c_0 - _S7 * s_0, _S6 * s_0 + _S7 * c_0), centre_1.zw);
            }
            else
            {
                centre_0 = centre_1;
            }
        }
    }
    var position_2 : vec4<f32> = (((centre_0) * (mat4x4<f32>(particles_0.clip_0.data_0[i32(0)][i32(0)], particles_0.clip_0.data_0[i32(1)][i32(0)], particles_0.clip_0.data_0[i32(2)][i32(0)], particles_0.clip_0.data_0[i32(3)][i32(0)], particles_0.clip_0.data_0[i32(0)][i32(1)], particles_0.clip_0.data_0[i32(1)][i32(1)], particles_0.clip_0.data_0[i32(2)][i32(1)], particles_0.clip_0.data_0[i32(3)][i32(1)], particles_0.clip_0.data_0[i32(0)][i32(2)], particles_0.clip_0.data_0[i32(1)][i32(2)], particles_0.clip_0.data_0[i32(2)][i32(2)], particles_0.clip_0.data_0[i32(3)][i32(2)], particles_0.clip_0.data_0[i32(0)][i32(3)], particles_0.clip_0.data_0[i32(1)][i32(3)], particles_0.clip_0.data_0[i32(2)][i32(3)], particles_0.clip_0.data_0[i32(3)][i32(3)]))));
    var position_3 : vec4<f32>;
    var seen_corner_0 : vec2<f32>;
    if(shape_0 == i32(3))
    {
        var away_0 : f32 = length(centre_0.xyz);
        var divisor_0 : f32 = particles_0.point_attenuation_0.x + particles_0.point_attenuation_0.y * away_0 + particles_0.point_attenuation_0.z * away_0 * away_0;
        var _S8 : f32 = particles_0.point_size_0.z;
        var pixels_0 : f32;
        if(divisor_0 > 0.0f)
        {
            pixels_0 = particles_0.point_size_0.x / divisor_0;
        }
        else
        {
            pixels_0 = _S8;
        }
        var _S9 : vec2<f32> = vec2<f32>(0.0f);
        position_3 = vec4<f32>(position_2.xy + _S2.corner_1 * vec2<f32>(clamp(pixels_0, particles_0.point_size_0.y, particles_0.point_size_0.z)) * vec2<f32>(2.0f) / particles_0.view_0.xy * vec2<f32>(position_2.w), position_2.zw);
        seen_corner_0 = _S9;
    }
    else
    {
        position_3 = position_2;
        seen_corner_0 = _S2.corner_1;
    }
    var width_0 : f32 = particles_0.view_0.z;
    var _S10 : bool;
    if(shape_0 == i32(2))
    {
        _S10 = width_0 > 1.0f;
    }
    else
    {
        _S10 = false;
    }
    var st_0 : vec2<f32>;
    if(_S10)
    {
        var speed_1 : f32 = length(_S2.velocity_0);
        const _S11 : vec3<f32> = vec3<f32>(0.0f, 1.0f, 0.0f);
        if(speed_1 > 0.0f)
        {
            along_0 = _S2.velocity_0 / vec3<f32>(speed_1);
        }
        else
        {
            along_0 = _S11;
        }
        var placed_0 : mat4x4<f32> = (((mat4x4<f32>(particles_0.model_view_0.data_0[i32(0)][i32(0)], particles_0.model_view_0.data_0[i32(1)][i32(0)], particles_0.model_view_0.data_0[i32(2)][i32(0)], particles_0.model_view_0.data_0[i32(3)][i32(0)], particles_0.model_view_0.data_0[i32(0)][i32(1)], particles_0.model_view_0.data_0[i32(1)][i32(1)], particles_0.model_view_0.data_0[i32(2)][i32(1)], particles_0.model_view_0.data_0[i32(3)][i32(1)], particles_0.model_view_0.data_0[i32(0)][i32(2)], particles_0.model_view_0.data_0[i32(1)][i32(2)], particles_0.model_view_0.data_0[i32(2)][i32(2)], particles_0.model_view_0.data_0[i32(3)][i32(2)], particles_0.model_view_0.data_0[i32(0)][i32(3)], particles_0.model_view_0.data_0[i32(1)][i32(3)], particles_0.model_view_0.data_0[i32(2)][i32(3)], particles_0.model_view_0.data_0[i32(3)][i32(3)])) * (mat4x4<f32>(particles_0.clip_0.data_0[i32(0)][i32(0)], particles_0.clip_0.data_0[i32(1)][i32(0)], particles_0.clip_0.data_0[i32(2)][i32(0)], particles_0.clip_0.data_0[i32(3)][i32(0)], particles_0.clip_0.data_0[i32(0)][i32(1)], particles_0.clip_0.data_0[i32(1)][i32(1)], particles_0.clip_0.data_0[i32(2)][i32(1)], particles_0.clip_0.data_0[i32(3)][i32(1)], particles_0.clip_0.data_0[i32(0)][i32(2)], particles_0.clip_0.data_0[i32(1)][i32(2)], particles_0.clip_0.data_0[i32(2)][i32(2)], particles_0.clip_0.data_0[i32(3)][i32(2)], particles_0.clip_0.data_0[i32(0)][i32(3)], particles_0.clip_0.data_0[i32(1)][i32(3)], particles_0.clip_0.data_0[i32(2)][i32(3)], particles_0.clip_0.data_0[i32(3)][i32(3)]))));
        var _S12 : vec3<f32> = _S2.particle_0.xyz;
        var _S13 : vec3<f32> = along_0 * vec3<f32>((0.5f * size_1.y));
        var start_0 : vec4<f32> = (((vec4<f32>(_S12 - _S13, 1.0f)) * (placed_0)));
        var end_0 : vec4<f32> = (((vec4<f32>(_S12 + _S13, 1.0f)) * (placed_0)));
        var seen_0 : vec2<f32> = (end_0.xy / vec2<f32>(end_0.w) - start_0.xy / vec2<f32>(start_0.w)) * particles_0.view_0.xy;
        const _S14 : vec2<f32> = vec2<f32>(1.0f, 0.0f);
        if((length(seen_0)) > 0.0f)
        {
            st_0 = normalize(vec2<f32>(- seen_0.y, seen_0.x));
        }
        else
        {
            st_0 = _S14;
        }
        position_3 = vec4<f32>(position_3.xy + st_0 * vec2<f32>((_S2.corner_1.x * width_0 * 2.0f)) / particles_0.view_0.xy * vec2<f32>(position_3.w), position_3.zw);
    }
    result_0.clip_1 = position_3;
    var _S15 : vec3<f32> = centre_0.xyz;
    var at_0 : vec4<f32> = vec4<f32>(_S15, 1.0f);
    result_0.clip_low_0 = vec4<f32>(clip_distance_0(i32(0), at_0), clip_distance_0(i32(1), at_0), clip_distance_0(i32(2), at_0), clip_distance_0(i32(3), at_0));
    result_0.clip_high_0 = vec4<f32>(clip_distance_0(i32(4), at_0), clip_distance_0(i32(5), at_0), clip_distance_0(i32(6), at_0), clip_distance_0(i32(7), at_0));
    result_0.eye_0 = _S15;
    result_0.eye_normal_0 = vec3<f32>(0.0f, 0.0f, 1.0f);
    if(_S3)
    {
        result_0.eye_normal_0 = normalize((((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (mat4x4<f32>(particles_0.normal_matrix_0.data_0[i32(0)][i32(0)], particles_0.normal_matrix_0.data_0[i32(1)][i32(0)], particles_0.normal_matrix_0.data_0[i32(2)][i32(0)], particles_0.normal_matrix_0.data_0[i32(3)][i32(0)], particles_0.normal_matrix_0.data_0[i32(0)][i32(1)], particles_0.normal_matrix_0.data_0[i32(1)][i32(1)], particles_0.normal_matrix_0.data_0[i32(2)][i32(1)], particles_0.normal_matrix_0.data_0[i32(3)][i32(1)], particles_0.normal_matrix_0.data_0[i32(0)][i32(2)], particles_0.normal_matrix_0.data_0[i32(1)][i32(2)], particles_0.normal_matrix_0.data_0[i32(2)][i32(2)], particles_0.normal_matrix_0.data_0[i32(3)][i32(2)], particles_0.normal_matrix_0.data_0[i32(0)][i32(3)], particles_0.normal_matrix_0.data_0[i32(1)][i32(3)], particles_0.normal_matrix_0.data_0[i32(2)][i32(3)], particles_0.normal_matrix_0.data_0[i32(3)][i32(3)])))).xyz);
    }
    result_0.corner_0 = seen_corner_0;
    var _S16 : vec2<f32> = _S2.corner_1 + vec2<f32>(0.5f);
    var frame_count_0 : i32 = i32(particles_0.kind_1.y + 0.5f);
    if(frame_count_0 > i32(0))
    {
        st_0 = particles_0.frames_0[u32(clamp(i32(_S2.params_0.w + 0.5f), i32(0), frame_count_0 - i32(1))) * u32(4) + frame_corner_0(vertex_1)].xy;
    }
    else
    {
        st_0 = _S16;
    }
    var _S17 : vec3<f32> = vec3<f32>(st_0, 1.0f);
    result_0.tex_coord_0 = vec2<f32>(dot(particles_0.tex_row_s_0.xyz, _S17), dot(particles_0.tex_row_t_0.xyz, _S17));
    result_0.color_1 = _S2.particle_color_0 * mix(particles_0.start_color_0, particles_0.end_color_0, vec4<f32>(life_0));
    return result_0;
}

fn x3d_attenuation_0( light_0 : ptr<function, Light_std140_0>,  away_1 : f32) -> f32
{
    var _S18 : vec4<f32> = (*light_0).kind_0;
    var _S19 : f32 = (*light_0).kind_0.z;
    var _S20 : bool;
    if(_S19 > 0.0f)
    {
        _S20 = away_1 > _S19;
    }
    else
    {
        _S20 = false;
    }
    if(_S20)
    {
        return 0.0f;
    }
    var a_0 : vec3<f32> = (*light_0).attenuation_0.xyz;
    return 1.0f / max(a_0.x + a_0.y * away_1 + a_0.z * away_1 * away_1, max(_S18.w, 0.00009999999747379f));
}

fn x3d_spot_effect_0( light_1 : ptr<function, Light_std140_0>,  to_light_0 : vec3<f32>) -> f32
{
    var cos_angle_0 : f32 = dot((vec3<f32>(0) - (to_light_0)), normalize((*light_1).direction_0.xyz));
    var cutoff_0 : f32 = cos((*light_1).spot_0.y);
    var beam_0 : f32 = cos((*light_1).spot_0.x);
    if(cos_angle_0 < cutoff_0)
    {
        return 0.0f;
    }
    if(cos_angle_0 > beam_0)
    {
        return 1.0f;
    }
    return (cos_angle_0 - cutoff_0) / (beam_0 - cutoff_0);
}

fn phong_light_0( light_2 : ptr<function, Light_std140_0>,  normal_0 : vec3<f32>,  view_1 : vec3<f32>,  eye_1 : vec3<f32>,  diffuse_0 : vec3<f32>,  ambient_material_0 : vec3<f32>,  specular_material_0 : vec3<f32>,  shininess_0 : f32) -> vec3<f32>
{
    var _S21 : vec4<f32> = (*light_2).kind_0;
    var _S22 : i32 = i32((*light_2).kind_0.x + 0.5f);
    var attenuation_1 : f32;
    var to_light_1 : vec3<f32>;
    if(_S22 == i32(1))
    {
        to_light_1 = normalize((vec3<f32>(0) - ((*light_2).direction_0.xyz)));
        attenuation_1 = 1.0f;
    }
    else
    {
        var offset_0 : vec3<f32> = (*light_2).position_0.xyz - eye_1;
        var away_2 : f32 = length(offset_0);
        var to_light_2 : vec3<f32> = offset_0 / vec3<f32>(max(away_2, 0.00009999999747379f));
        var _S23 : f32 = x3d_attenuation_0(&((*light_2)), away_2);
        if(_S22 == i32(3))
        {
            var _S24 : f32 = x3d_spot_effect_0(&((*light_2)), to_light_2);
            attenuation_1 = _S23 * _S24;
        }
        else
        {
            attenuation_1 = _S23;
        }
        to_light_1 = to_light_2;
    }
    if(attenuation_1 <= 0.0f)
    {
        return vec3<f32>(0.0f);
    }
    var _S25 : vec3<f32> = (*light_2).color_0.xyz;
    var color_2 : vec3<f32> = _S25 * vec3<f32>(_S21.y);
    var ambient_0 : vec3<f32> = _S25 * vec3<f32>((*light_2).color_0.w) * ambient_material_0;
    var diffuse_light_0 : vec3<f32> = diffuse_0 * color_2 * vec3<f32>(max(dot(normal_0, to_light_1), 0.0f));
    var half_vector_0 : vec3<f32> = to_light_1 + view_1;
    var n_dot_h_0 : f32;
    if((dot(half_vector_0, half_vector_0)) > 9.999999960041972e-13f)
    {
        n_dot_h_0 = max(dot(normal_0, normalize(half_vector_0)), 0.0f);
    }
    else
    {
        n_dot_h_0 = 0.0f;
    }
    var highlight_0 : f32;
    if(shininess_0 > 0.0f)
    {
        highlight_0 = pow(n_dot_h_0, shininess_0 * 128.0f);
    }
    else
    {
        highlight_0 = 1.0f;
    }
    return vec3<f32>(attenuation_1) * (ambient_0 + diffuse_light_0 + specular_material_0 * color_2 * vec3<f32>(highlight_0));
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) corner_2 : vec2<f32>,
    @location(1) tex_coord_1 : vec2<f32>,
    @location(2) color_3 : vec4<f32>,
    @location(3) eye_2 : vec3<f32>,
    @location(4) eye_normal_1 : vec3<f32>,
    @location(5) clip_low_1 : vec4<f32>,
    @location(6) clip_high_1 : vec4<f32>,
};

@fragment
fn particle_fragment( _S26 : pixelInput_0, @builtin(front_facing) front_0 : bool, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_0
{
    var _S27 : vec4<f32> = vec4<f32>(0.0f);
    var _S28 : bool;
    if((any(((_S26.clip_low_1) < _S27))))
    {
        _S28 = true;
    }
    else
    {
        _S28 = (any(((_S26.clip_high_1) < _S27)));
    }
    if(_S28)
    {
        discard;
    }
    var sampled_0 : vec4<f32> = (textureSample((sprite_texture_0), (sprite_sampler_0), (_S26.tex_coord_1)));
    var _S29 : vec4<f32> = vec4<f32>(1.0f);
    var sprite_0 : vec4<f32>;
    if((particles_0.kind_1.z) > 0.5f)
    {
        sprite_0 = sampled_0;
    }
    else
    {
        if((particles_0.kind_1.w) > 0.5f)
        {
            var radius_0 : f32 = clamp(1.0f - length(_S26.corner_2) * 2.0f, 0.0f, 1.0f);
            sprite_0 = vec4<f32>(1.0f, 1.0f, 1.0f, radius_0 * radius_0);
        }
        else
        {
            sprite_0 = _S29;
        }
    }
    var color_4 : vec4<f32> = sprite_0 * _S26.color_3;
    var color_5 : vec4<f32>;
    if((particles_0.material_0.z) > 0.5f)
    {
        var n_0 : vec3<f32> = normalize(_S26.eye_normal_1);
        var n_1 : vec3<f32>;
        if(!front_0)
        {
            n_1 = (vec3<f32>(0) - (n_0));
        }
        else
        {
            n_1 = n_0;
        }
        var _S30 : vec3<f32> = normalize((vec3<f32>(0) - (_S26.eye_2)));
        var _S31 : vec3<f32> = color_4.xyz;
        var _S32 : vec3<f32> = vec3<f32>(0.0f);
        var i_0 : i32 = i32(0);
        var sum_0 : vec3<f32> = _S32;
        for(;;)
        {
            if(i_0 < i32(8))
            {
            }
            else
            {
                break;
            }
            if(i_0 >= i32(particles_0.material_0.w + 0.5f))
            {
                break;
            }
            var _S33 : Light_std140_0 = particles_0.lights_0.data_1[i_0];
            var _S34 : vec3<f32> = phong_light_0(&(_S33), n_1, _S30, _S26.eye_2, _S31, vec3<f32>(particles_0.material_0.x) * _S31, particles_0.specular_0.xyz, particles_0.material_0.y);
            var sum_1 : vec3<f32> = sum_0 + _S34;
            i_0 = i_0 + i32(1);
            sum_0 = sum_1;
        }
        color_5 = vec4<f32>(clamp(particles_0.emissive_0.xyz + sum_0, _S32, vec3<f32>(1.0f)), color_4.w);
    }
    else
    {
        color_5 = color_4;
    }
    if((color_5.w) <= (particles_0.view_0.w))
    {
        discard;
    }
    var _S35 : pixelOutput_0 = pixelOutput_0( color_5 );
    return _S35;
}

