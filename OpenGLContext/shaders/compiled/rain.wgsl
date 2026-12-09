struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct LayerDisplay_std140_0
{
    @align(16) display_0 : vec4<f32>,
    @align(16) fog_0 : vec4<f32>,
    @align(16) fog_mode_0 : vec4<f32>,
};

struct Rain_std140_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) clip_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) camera_0 : vec4<f32>,
    @align(16) fall_0 : vec4<f32>,
    @align(16) wind_0 : vec4<f32>,
    @align(16) colour_0 : vec4<f32>,
    @align(16) view_0 : vec4<f32>,
    @align(16) display_1 : LayerDisplay_std140_0,
    @align(16) far_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> rain_0 : Rain_std140_0;
struct _Array_std140_matrixx3Cfloatx2C4x2C4x3E4_0
{
    @align(16) data_1 : array<_MatrixStorage_float4x4_ColMajorstd140_0, i32(4)>,
};

struct Frame_std140_0
{
    @align(16) projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) ambient_0 : vec4<f32>,
    @align(16) display_2 : vec4<f32>,
    @align(16) fog_1 : vec4<f32>,
    @align(16) extras_0 : vec4<f32>,
    @align(16) ibl_0 : vec4<f32>,
    @align(16) eye_to_world_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) x3d_0 : vec4<f32>,
    @align(16) light_info_0 : vec4<u32>,
    @align(16) projector_matrices_0 : _Array_std140_matrixx3Cfloatx2C4x2C4x3E4_0,
    @align(16) projector_colors_0 : array<vec4<f32>, i32(4)>,
    @align(16) projector_places_0 : array<vec4<f32>, i32(4)>,
    @align(16) projector_aims_0 : array<vec4<f32>, i32(4)>,
    @align(16) projector_count_0 : vec4<u32>,
    @align(16) area_0 : vec4<f32>,
    @align(16) target_size_0 : vec4<f32>,
    @align(16) fill_0 : vec4<f32>,
    @align(16) weather_0 : array<vec4<f32>, i32(2)>,
};

@binding(0) @group(1) var<uniform> frame_0 : Frame_std140_0;
@binding(2) @group(1) var<storage, read> tile_lists_0 : array<u32>;

struct Light_std430_0
{
    @align(16) kind_0 : vec4<f32>,
    @align(16) color_0 : vec4<f32>,
    @align(16) position_0 : vec4<f32>,
    @align(16) direction_0 : vec4<f32>,
    @align(16) attenuation_0 : vec4<f32>,
    @align(16) spot_0 : vec4<f32>,
};

@binding(1) @group(1) var<storage, read> light_list_0 : array<Light_std430_0>;

fn rain_hash_0( value_0 : u32) -> u32
{
    var _S1 : u32 = ((value_0 ^ (((value_0 >> (u32(16))))))) * u32(2146121005);
    var _S2 : u32 = ((_S1 ^ (((_S1 >> (u32(15))))))) * u32(2221713035);
    return (_S2 ^ (((_S2 >> (u32(16))))));
}

fn rain_random_0( drop_0 : u32,  which_0 : u32) -> f32
{
    return f32(((rain_hash_0(drop_0 * u32(2654435761) + which_0 * u32(2246822507) + u32(19088743))) & (u32(16777215)))) / 1.6777216e+07f;
}

struct LightWalk_0
{
     count_0 : u32,
     list_0 : u32,
     listed_0 : u32,
};

fn walk_lights_0( pixel_0 : vec2<f32>) -> LightWalk_0
{
    var walk_0 : LightWalk_0;
    walk_0.list_0 = u32(4294967295);
    walk_0.count_0 = u32(frame_0.display_2.w + 0.5f);
    if((frame_0.light_info_0.y) != u32(4294967295))
    {
        var _S3 : vec2<f32> = vec2<f32>(32.0f);
        var tile_0 : vec2<u32> = min(vec2<u32>(max(pixel_0 - frame_0.area_0.xy, vec2<f32>(0.0f)) / _S3), vec2<u32>(max(ceil(frame_0.area_0.zw / _S3), vec2<f32>(1.0f))) - vec2<u32>(u32(1)));
        var at_0 : u32 = frame_0.light_info_0.y + u32(1) + u32(2) * (tile_0.y * frame_0.light_info_0.z + tile_0.x);
        walk_0.list_0 = frame_0.light_info_0.y + tile_lists_0[at_0];
        var length_0 : u32 = tile_lists_0[at_0 + u32(1)];
        var _S4 : u32 = (length_0 & (u32(65535)));
        walk_0.count_0 = _S4;
        walk_0.listed_0 = max((length_0 >> (u32(16))), _S4);
        return walk_0;
    }
    walk_0.listed_0 = walk_0.count_0;
    return walk_0;
}

fn walk_index_0( walk_1 : LightWalk_0,  k_0 : u32) -> u32
{
    if((walk_1.list_0) == u32(4294967295))
    {
        return k_0;
    }
    return tile_lists_0[walk_1.list_0 + k_0];
}

struct Light_0
{
     kind_0 : vec4<f32>,
     color_0 : vec4<f32>,
     position_0 : vec4<f32>,
     direction_0 : vec4<f32>,
     attenuation_0 : vec4<f32>,
     spot_0 : vec4<f32>,
};

fn view_light_0( index_0 : u32) -> Light_0
{
    var _S5 : Light_std430_0 = light_list_0[frame_0.light_info_0.x + index_0];
    var _S6 : Light_0 = Light_0( _S5.kind_0, _S5.color_0, _S5.position_0, _S5.direction_0, _S5.attenuation_0, _S5.spot_0 );
    return _S6;
}

fn spot_attenuation_0( light_0 : Light_0,  to_light_0 : vec3<f32>) -> f32
{
    var cutoff_0 : f32 = cos(light_0.spot_0.y);
    var t_0 : f32 = clamp((dot((vec3<f32>(0) - (to_light_0)), normalize(light_0.direction_0.xyz)) - cutoff_0) / max(cos(light_0.spot_0.x) - cutoff_0, 0.00009999999747379f), 0.0f, 1.0f);
    return t_0 * t_0;
}

fn light_attenuation_0( light_1 : Light_0,  at_1 : vec3<f32>,  l_0 : ptr<function, vec3<f32>>) -> f32
{
    var kind_1 : i32 = i32(light_1.kind_0.x + 0.5f);
    if(kind_1 == i32(1))
    {
        (*l_0) = normalize((vec3<f32>(0) - (light_1.direction_0.xyz)));
        return 1.0f;
    }
    var to_light_1 : vec3<f32> = light_1.position_0.xyz - at_1;
    var dist_0 : f32 = length(to_light_1);
    (*l_0) = to_light_1 / vec3<f32>(max(dist_0, 0.00009999999747379f));
    var a_0 : vec3<f32> = light_1.attenuation_0.xyz;
    var attenuation_1 : f32 = 1.0f / max(a_0.x + a_0.y * dist_0 + a_0.z * dist_0 * dist_0, max(light_1.kind_0.w, 0.00009999999747379f));
    var _S7 : f32 = light_1.attenuation_0.w;
    var attenuation_2 : f32;
    if(_S7 > 0.0f)
    {
        var reach_0 : f32 = dist_0 / _S7;
        var reach_1 : f32 = reach_0 * reach_0;
        attenuation_2 = attenuation_1 * clamp(1.0f - reach_1 * reach_1, 0.0f, 1.0f);
    }
    else
    {
        attenuation_2 = attenuation_1;
    }
    var _S8 : f32 = light_1.kind_0.z;
    var _S9 : bool;
    if(_S8 > 0.0f)
    {
        _S9 = dist_0 > _S8;
    }
    else
    {
        _S9 = false;
    }
    if(_S9)
    {
        attenuation_2 = 0.0f;
    }
    if(kind_1 == i32(3))
    {
        attenuation_2 = attenuation_2 * spot_attenuation_0(light_1, (*l_0));
    }
    return attenuation_2;
}

fn rain_light_0( eye_0 : vec3<f32>) -> vec3<f32>
{
    var _S10 : vec3<f32> = normalize(eye_0);
    var clip_1 : vec4<f32> = (((vec4<f32>(eye_0, 1.0f)) * (mat4x4<f32>(rain_0.clip_0.data_0[i32(0)][i32(0)], rain_0.clip_0.data_0[i32(1)][i32(0)], rain_0.clip_0.data_0[i32(2)][i32(0)], rain_0.clip_0.data_0[i32(3)][i32(0)], rain_0.clip_0.data_0[i32(0)][i32(1)], rain_0.clip_0.data_0[i32(1)][i32(1)], rain_0.clip_0.data_0[i32(2)][i32(1)], rain_0.clip_0.data_0[i32(3)][i32(1)], rain_0.clip_0.data_0[i32(0)][i32(2)], rain_0.clip_0.data_0[i32(1)][i32(2)], rain_0.clip_0.data_0[i32(2)][i32(2)], rain_0.clip_0.data_0[i32(3)][i32(2)], rain_0.clip_0.data_0[i32(0)][i32(3)], rain_0.clip_0.data_0[i32(1)][i32(3)], rain_0.clip_0.data_0[i32(2)][i32(3)], rain_0.clip_0.data_0[i32(3)][i32(3)]))));
    var ndc_0 : vec2<f32> = clip_1.xy / vec2<f32>(max(clip_1.w, 0.00009999999747379f));
    var _S11 : LightWalk_0 = walk_lights_0(frame_0.area_0.xy + vec2<f32>(ndc_0.x * 0.5f + 0.5f, 0.5f - 0.5f * ndc_0.y) * frame_0.area_0.zw);
    var total_0 : vec3<f32> = rain_0.view_0.yzw;
    var k_1 : u32 = u32(0);
    for(;;)
    {
        if(k_1 < (min(_S11.count_0, u32(16))))
        {
        }
        else
        {
            break;
        }
        var light_2 : Light_0 = view_light_0(walk_index_0(_S11, k_1));
        if(i32(light_2.kind_0.x + 0.5f) == i32(0))
        {
            k_1 = k_1 + u32(1);
            continue;
        }
        var l_1 : vec3<f32>;
        var attenuation_3 : f32 = light_attenuation_0(light_2, eye_0, &(l_1));
        if(attenuation_3 <= 0.0f)
        {
            k_1 = k_1 + u32(1);
            continue;
        }
        total_0 = total_0 + light_2.color_0.xyz * vec3<f32>(light_2.kind_0.y) * vec3<f32>(attenuation_3) * vec3<f32>(mix(0.25f, 2.0f, pow(saturate(dot(l_1, _S10) * 0.5f + 0.5f), 8.0f)));
        k_1 = k_1 + u32(1);
    }
    return total_0 * vec3<f32>(rain_0.colour_0.w);
}

struct RainOutput_0
{
    @builtin(position) clip_2 : vec4<f32>,
    @location(0) colour_1 : vec4<f32>,
    @location(1) across_0 : vec2<f32>,
};

@vertex
fn rain_vertex(@builtin(vertex_index) vertex_0 : u32, @builtin(instance_index) instance_0 : u32) -> RainOutput_0
{
    var result_0 : RainOutput_0;
    var far_drop_0 : bool = f32(instance_0) >= (rain_0.fall_0.w);
    var drop_1 : u32;
    if(far_drop_0)
    {
        drop_1 = instance_0 - u32(rain_0.fall_0.w + 0.5f) + u32(1540483477);
    }
    else
    {
        drop_1 = instance_0;
    }
    var radius_0 : f32;
    if(far_drop_0)
    {
        radius_0 = rain_0.far_0.x;
    }
    else
    {
        radius_0 = rain_0.camera_0.w;
    }
    var velocity_0 : vec3<f32> = vec3<f32>(rain_0.wind_0.x * 0.89999997615814209f, - rain_0.fall_0.x * (0.85000002384185791f + 0.30000001192092896f * rain_random_0(drop_1, u32(3))), rain_0.wind_0.y * 0.89999997615814209f);
    var _S12 : vec3<f32> = vec3<f32>((2.0f * radius_0));
    var relative_0 : vec3<f32> = vec3<f32>(rain_random_0(drop_1, u32(0)), rain_random_0(drop_1, u32(1)), rain_random_0(drop_1, u32(2))) * _S12 + velocity_0 * vec3<f32>(rain_0.fall_0.z) - rain_0.camera_0.xyz;
    var _S13 : vec3<f32> = vec3<f32>(0.5f);
    var relative_1 : vec3<f32> = relative_0 - _S12 * floor(relative_0 / _S12 + _S13);
    var head_0 : vec3<f32> = rain_0.camera_0.xyz + relative_1;
    var _S14 : vec3<f32> = abs(relative_1);
    var edge_0 : vec3<f32> = _S14 / vec3<f32>(radius_0);
    var fade_0 : f32 = (1.0f - smoothstep(0.69999998807907104f, 1.0f, edge_0.x)) * (1.0f - smoothstep(0.69999998807907104f, 1.0f, edge_0.y)) * (1.0f - smoothstep(0.69999998807907104f, 1.0f, edge_0.z));
    var fade_1 : f32;
    if(far_drop_0)
    {
        var inner_0 : vec3<f32> = _S14 / vec3<f32>(rain_0.camera_0.w);
        fade_1 = fade_0 * smoothstep(0.69999998807907104f, 1.0f, max(inner_0.x, max(inner_0.y, inner_0.z)));
    }
    else
    {
        fade_1 = fade_0;
    }
    var _S15 : vec4<f32> = vec4<f32>(head_0, 1.0f);
    var head_eye_0 : vec3<f32> = (((_S15) * (mat4x4<f32>(rain_0.model_view_0.data_0[i32(0)][i32(0)], rain_0.model_view_0.data_0[i32(1)][i32(0)], rain_0.model_view_0.data_0[i32(2)][i32(0)], rain_0.model_view_0.data_0[i32(3)][i32(0)], rain_0.model_view_0.data_0[i32(0)][i32(1)], rain_0.model_view_0.data_0[i32(1)][i32(1)], rain_0.model_view_0.data_0[i32(2)][i32(1)], rain_0.model_view_0.data_0[i32(3)][i32(1)], rain_0.model_view_0.data_0[i32(0)][i32(2)], rain_0.model_view_0.data_0[i32(1)][i32(2)], rain_0.model_view_0.data_0[i32(2)][i32(2)], rain_0.model_view_0.data_0[i32(3)][i32(2)], rain_0.model_view_0.data_0[i32(0)][i32(3)], rain_0.model_view_0.data_0[i32(1)][i32(3)], rain_0.model_view_0.data_0[i32(2)][i32(3)], rain_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    var tail_eye_0 : vec3<f32> = (((vec4<f32>(head_0 - normalize(velocity_0) * vec3<f32>(max(rain_0.fall_0.y * mix(0.69999998807907104f, 1.29999995231628418f, rain_random_0(drop_1, u32(4))), rain_0.far_0.z * rain_0.view_0.x * max(- (((_S15) * (mat4x4<f32>(rain_0.model_view_0.data_0[i32(0)][i32(0)], rain_0.model_view_0.data_0[i32(1)][i32(0)], rain_0.model_view_0.data_0[i32(2)][i32(0)], rain_0.model_view_0.data_0[i32(3)][i32(0)], rain_0.model_view_0.data_0[i32(0)][i32(1)], rain_0.model_view_0.data_0[i32(1)][i32(1)], rain_0.model_view_0.data_0[i32(2)][i32(1)], rain_0.model_view_0.data_0[i32(3)][i32(1)], rain_0.model_view_0.data_0[i32(0)][i32(2)], rain_0.model_view_0.data_0[i32(1)][i32(2)], rain_0.model_view_0.data_0[i32(2)][i32(2)], rain_0.model_view_0.data_0[i32(3)][i32(2)], rain_0.model_view_0.data_0[i32(0)][i32(3)], rain_0.model_view_0.data_0[i32(1)][i32(3)], rain_0.model_view_0.data_0[i32(2)][i32(3)], rain_0.model_view_0.data_0[i32(3)][i32(3)])))).z, 0.10000000149011612f))), 1.0f)) * (mat4x4<f32>(rain_0.model_view_0.data_0[i32(0)][i32(0)], rain_0.model_view_0.data_0[i32(1)][i32(0)], rain_0.model_view_0.data_0[i32(2)][i32(0)], rain_0.model_view_0.data_0[i32(3)][i32(0)], rain_0.model_view_0.data_0[i32(0)][i32(1)], rain_0.model_view_0.data_0[i32(1)][i32(1)], rain_0.model_view_0.data_0[i32(2)][i32(1)], rain_0.model_view_0.data_0[i32(3)][i32(1)], rain_0.model_view_0.data_0[i32(0)][i32(2)], rain_0.model_view_0.data_0[i32(1)][i32(2)], rain_0.model_view_0.data_0[i32(2)][i32(2)], rain_0.model_view_0.data_0[i32(3)][i32(2)], rain_0.model_view_0.data_0[i32(0)][i32(3)], rain_0.model_view_0.data_0[i32(1)][i32(3)], rain_0.model_view_0.data_0[i32(2)][i32(3)], rain_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    var middle_0 : vec3<f32> = _S13 * (head_eye_0 + tail_eye_0);
    var across_1 : vec3<f32> = cross(tail_eye_0 - head_eye_0, middle_0);
    var crossing_0 : vec3<f32>;
    if((length(across_1)) > 9.99999997475242708e-07f)
    {
        crossing_0 = normalize(across_1);
    }
    else
    {
        crossing_0 = vec3<f32>(1.0f, 0.0f, 0.0f);
    }
    var _S16 : f32 = middle_0.z;
    var _S17 : f32 = max(rain_0.wind_0.z, rain_0.wind_0.w * rain_0.view_0.x * max(- _S16, 0.10000000149011612f));
    var at_tail_0 : bool = ((vertex_0 & (u32(2)))) != u32(0);
    var sign_0 : f32;
    if(((vertex_0 & (u32(1)))) != u32(0))
    {
        sign_0 = 1.0f;
    }
    else
    {
        sign_0 = -1.0f;
    }
    var _S18 : vec3<f32>;
    if(at_tail_0)
    {
        _S18 = tail_eye_0;
    }
    else
    {
        _S18 = head_eye_0;
    }
    result_0.clip_2 = (((vec4<f32>(_S18 + crossing_0 * vec3<f32>((0.5f * _S17 * sign_0)), 1.0f)) * (mat4x4<f32>(rain_0.clip_0.data_0[i32(0)][i32(0)], rain_0.clip_0.data_0[i32(1)][i32(0)], rain_0.clip_0.data_0[i32(2)][i32(0)], rain_0.clip_0.data_0[i32(3)][i32(0)], rain_0.clip_0.data_0[i32(0)][i32(1)], rain_0.clip_0.data_0[i32(1)][i32(1)], rain_0.clip_0.data_0[i32(2)][i32(1)], rain_0.clip_0.data_0[i32(3)][i32(1)], rain_0.clip_0.data_0[i32(0)][i32(2)], rain_0.clip_0.data_0[i32(1)][i32(2)], rain_0.clip_0.data_0[i32(2)][i32(2)], rain_0.clip_0.data_0[i32(3)][i32(2)], rain_0.clip_0.data_0[i32(0)][i32(3)], rain_0.clip_0.data_0[i32(1)][i32(3)], rain_0.clip_0.data_0[i32(2)][i32(3)], rain_0.clip_0.data_0[i32(3)][i32(3)]))));
    var colour_2 : vec3<f32> = rain_light_0(middle_0) * rain_0.colour_0.xyz;
    var _S19 : f32 = fade_1 * smoothstep(0.40000000596046448f, 2.5f, length(middle_0)) * mix(0.5f, 1.0f, rain_random_0(drop_1, u32(5))) * 0.44999998807907104f * max(rain_0.wind_0.z / _S17, rain_0.far_0.w);
    if(_S16 < -0.05000000074505806f)
    {
        radius_0 = 1.0f;
    }
    else
    {
        radius_0 = 0.0f;
    }
    result_0.colour_1 = vec4<f32>(colour_2, _S19 * radius_0);
    if(at_tail_0)
    {
        radius_0 = 1.0f;
    }
    else
    {
        radius_0 = 0.0f;
    }
    result_0.across_0 = vec2<f32>(sign_0, radius_0);
    return result_0;
}

fn ld_fogged_0( color_1 : vec3<f32>,  eye_distance_0 : f32,  display_3 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var mode_0 : i32 = i32((*display_3).fog_mode_0.x + 0.5f);
    var _S20 : vec4<f32> = (*display_3).fog_0;
    var density_0 : f32 = (*display_3).fog_0.w;
    var _S21 : bool;
    if(mode_0 <= i32(0))
    {
        _S21 = true;
    }
    else
    {
        _S21 = density_0 <= 0.0f;
    }
    if(_S21)
    {
        return color_1;
    }
    var reach_2 : f32 = density_0 * eye_distance_0;
    var fog_2 : f32;
    if(mode_0 == i32(1))
    {
        fog_2 = 1.0f - exp(- reach_2);
    }
    else
    {
        if(mode_0 == i32(2))
        {
            fog_2 = reach_2;
        }
        else
        {
            var clear_0 : f32 = 1.0f - reach_2;
            if(clear_0 > 0.0f)
            {
                fog_2 = 1.0f - exp(- reach_2 / max(clear_0, 9.99999997475242708e-07f));
            }
            else
            {
                fog_2 = 1.0f;
            }
        }
    }
    return mix(color_1, _S20.xyz, vec3<f32>(clamp(fog_2, 0.0f, 1.0f)));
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
    var _S22 : f32 = min(input_0.x, min(input_0.y, input_0.z));
    var offset_0 : f32;
    if(_S22 < 0.07999999821186066f)
    {
        offset_0 = _S22 - 6.25f * _S22 * _S22;
    }
    else
    {
        offset_0 = 0.03999999910593033f;
    }
    var color_2 : vec3<f32> = input_0 - vec3<f32>(offset_0);
    var _S23 : f32 = max(color_2.x, max(color_2.y, color_2.z));
    if(_S23 < 0.75999999046325684f)
    {
        return color_2;
    }
    var new_peak_0 : f32 = 1.0f - 0.0576000027358532f / (_S23 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_2 * vec3<f32>((new_peak_0 / _S23)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S23 - new_peak_0) + 1.0f))));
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

fn ld_tone_curve_0( x_3 : vec3<f32>,  display_4 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    return tone_curve_0(x_3, i32((*display_4).display_0.y + 0.5f));
}

fn ld_srgb_to_linear_0( value_1 : vec3<f32>) -> vec3<f32>
{
    var c_0 : vec3<f32> = clamp(value_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(pow((c_0 + vec3<f32>(0.05499999970197678f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.40000009536743164f)), c_0 / vec3<f32>(12.92000007629394531f), c_0 <= vec3<f32>(0.04044999927282333f));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_1 : i32) -> vec3<f32>
{
    var _S24 : vec3<f32> = vec3<f32>(0.0f);
    var _S25 : vec3<f32> = vec3<f32>(1.0f);
    var y_0 : vec3<f32> = clamp(shown_0, _S24, _S25);
    if(code_1 == i32(1))
    {
        var y_1 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.43000006675720215f) * y_1 - vec3<f32>(2.50999999046325684f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * y_1 - vec3<f32>(0.02999999932944775f);
        return ((vec3<f32>(0) - (qb_0)) - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * y_1), _S24))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S26 : bool;
    if(code_1 == i32(2))
    {
        _S26 = true;
    }
    else
    {
        _S26 = code_1 == i32(3);
    }
    if(_S26)
    {
        var f_0 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.05926869064569473f, 0.00596190104261041f, 0.31118676066398621f, 0.93143647909164429f, 0.06392901390790939f, 0.04577545821666718f, 0.00929491594433784f, 0.9301183819770813f)) * (y_0))), _S24, _S25);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_0;
        var qb_1 : vec3<f32> = vec3<f32>(0.02457859925925732f) - vec3<f32>(0.43295100331306458f) * f_0;
        var x_4 : vec3<f32> = (((mat3x3<f32>(1.76474094390869141f, -0.14702785015106201f, -0.03633683174848557f, -0.67577767372131348f, 1.16025149822235107f, -0.16243644058704376f, -0.08896329253911972f, -0.01322366017848253f, 1.19877326488494873f)) * (((vec3<f32>(0) - (qb_1)) + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * (vec3<f32>(0) - (vec3<f32>(0.0000905370034161f) + vec3<f32>(0.23808099329471588f) * f_0)), _S24))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_1 == i32(3))
        {
            return x_4 * vec3<f32>(0.60000002384185791f);
        }
        return x_4;
    }
    if(code_1 == i32(4))
    {
        var y_2 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var _S27 : f32 = max(y_2.x, max(y_2.y, y_2.z));
        var color_3 : vec3<f32>;
        if(_S27 >= 0.75999999046325684f)
        {
            var peak_0 : f32 = 0.0576000027358532f / (1.0f - _S27) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S27) + 1.0f);
            color_3 = (y_2 - vec3<f32>((g_0 * _S27))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S27));
        }
        else
        {
            color_3 = y_2;
        }
        var _S28 : f32 = max(min(color_3.x, min(color_3.y, color_3.z)), 0.0f);
        var _S29 : f32 = _S28 + 0.03999999910593033f;
        var original_0 : f32;
        if(_S28 < 0.03999999910593033f)
        {
            original_0 = sqrt(_S28 / 6.25f);
        }
        else
        {
            original_0 = _S29;
        }
        return color_3 + vec3<f32>((original_0 - _S28));
    }
    return y_0;
}

fn ld_untoned_0( shown_1 : vec3<f32>,  display_5 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var y_3 : vec3<f32> = clamp(shown_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var _S30 : vec4<f32> = (*display_5).display_0;
    var y_4 : vec3<f32>;
    if(((*display_5).display_0.z) > 0.5f)
    {
        y_4 = ld_srgb_to_linear_0(y_3);
    }
    else
    {
        y_4 = y_3;
    }
    return untone_curve_0(y_4, i32(_S30.y + 0.5f));
}

fn ld_finish_0( color_in_0 : vec3<f32>,  eye_distance_1 : f32,  display_6 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var _S31 : vec4<f32> = (*display_6).fog_mode_0;
    var mode_1 : i32 = i32((*display_6).fog_mode_0.x + 0.5f);
    var color_4 : vec3<f32>;
    if(mode_1 == i32(1))
    {
        var _S32 : vec3<f32> = ld_fogged_0(color_in_0, eye_distance_1, &((*display_6)));
        color_4 = _S32;
    }
    else
    {
        color_4 = color_in_0;
    }
    var _S33 : vec3<f32> = ld_tone_curve_0(color_4 * vec3<f32>((*display_6).display_0.x), &((*display_6)));
    var shown_2 : vec3<f32> = pow(max(_S33, vec3<f32>(0.0f)), vec3<f32>(0.45454543828964233f));
    var shown_3 : vec3<f32>;
    if(mode_1 > i32(1))
    {
        var _S34 : vec3<f32> = ld_fogged_0(shown_2, eye_distance_1, &((*display_6)));
        shown_3 = _S34;
    }
    else
    {
        shown_3 = shown_2;
    }
    if((_S31.y) > 0.5f)
    {
        var _S35 : vec3<f32> = ld_untoned_0(shown_3, &((*display_6)));
        shown_3 = _S35;
    }
    return shown_3;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) colour_3 : vec4<f32>,
    @location(1) across_2 : vec2<f32>,
};

@fragment
fn rain_fragment( _S36 : pixelInput_0, @builtin(position) clip_3 : vec4<f32>) -> pixelOutput_0
{
    var _S37 : f32 = _S36.across_2.x;
    var edge_1 : f32 = 1.0f - _S37 * _S37;
    var taper_0 : f32 = mix(1.0f, 0.10000000149011612f, _S36.across_2.y);
    var _S38 : vec3<f32> = _S36.colour_3.xyz;
    var _S39 : LayerDisplay_std140_0 = rain_0.display_1;
    var _S40 : vec3<f32> = ld_finish_0(_S38, 1.0f, &(_S39));
    var _S41 : pixelOutput_0 = pixelOutput_0( vec4<f32>(_S40, _S36.colour_3.w * edge_1 * taper_0) );
    return _S41;
}

