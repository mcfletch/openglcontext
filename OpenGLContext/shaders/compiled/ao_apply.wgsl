@binding(1) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(0) @group(1) var scene_0 : texture_2d<f32>;

@binding(3) @group(1) var g_surface_0 : texture_2d<f32>;

@binding(2) @group(1) var g_normal_0 : texture_2d<f32>;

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
@binding(6) @group(1) var occlusion_0 : texture_2d<f32>;

@binding(4) @group(1) var g_diffuse_0 : texture_2d<f32>;

@binding(5) @group(1) var g_specular_0 : texture_2d<f32>;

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
    return (_S3 - abs(code_0.yx)) * select(vec2<f32>(-1.0f), _S3, code_0 >= vec2<f32>(0.0f));
}

fn decode_normal_octahedral_0( code_1 : vec2<f32>) -> vec3<f32>
{
    var n_0 : vec3<f32> = vec3<f32>(code_1, 1.0f - abs(code_1.x) - abs(code_1.y));
    var _S4 : f32 = n_0.z;
    var n_1 : vec3<f32>;
    if(_S4 < 0.0f)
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

fn view_position_0( inverse_projection_1 : mat4x4<f32>,  uv_1 : vec2<f32>,  depth_0 : f32) -> vec3<f32>
{
    var p_1 : vec4<f32> = (((vec4<f32>(uv_1 * vec2<f32>(2.0f) - vec2<f32>(1.0f), depth_0 * 2.0f - 1.0f, 1.0f)) * (inverse_projection_1)));
    return p_1.xyz / vec3<f32>(p_1.w);
}

fn eye_distance_0( depth_1 : f32) -> f32
{
    return - view_position_0(mat4x4<f32>(ao_0.inverse_projection_0.data_0[i32(0)][i32(0)], ao_0.inverse_projection_0.data_0[i32(1)][i32(0)], ao_0.inverse_projection_0.data_0[i32(2)][i32(0)], ao_0.inverse_projection_0.data_0[i32(3)][i32(0)], ao_0.inverse_projection_0.data_0[i32(0)][i32(1)], ao_0.inverse_projection_0.data_0[i32(1)][i32(1)], ao_0.inverse_projection_0.data_0[i32(2)][i32(1)], ao_0.inverse_projection_0.data_0[i32(3)][i32(1)], ao_0.inverse_projection_0.data_0[i32(0)][i32(2)], ao_0.inverse_projection_0.data_0[i32(1)][i32(2)], ao_0.inverse_projection_0.data_0[i32(2)][i32(2)], ao_0.inverse_projection_0.data_0[i32(3)][i32(2)], ao_0.inverse_projection_0.data_0[i32(0)][i32(3)], ao_0.inverse_projection_0.data_0[i32(1)][i32(3)], ao_0.inverse_projection_0.data_0[i32(2)][i32(3)], ao_0.inverse_projection_0.data_0[i32(3)][i32(3)]), vec2<f32>(0.5f), depth_1).z;
}

fn depth_at_0( pixel_2 : vec2<i32>) -> f32
{
    var _S6 : vec3<i32> = vec3<i32>(flip_row_0(pixel_2), i32(0));
    return (textureLoad((scene_depth_0), ((_S6)).xy, ((_S6)).z));
}

fn multi_bounce_0( visibility_0 : f32,  albedo_0 : f32) -> f32
{
    return max(visibility_0, ((visibility_0 * (2.04040002822875977f * albedo_0 - 0.33239999413490295f) + (-4.79510021209716797f * albedo_0 + 0.64170002937316895f)) * visibility_0 + (2.75519990921020508f * albedo_0 + 0.69029998779296875f)) * visibility_0);
}

fn cap_overlap_0( a_0 : f32,  b_0 : f32,  delta_0 : f32) -> f32
{
    var low_0 : f32 = abs(a_0 - b_0);
    var whole_0 : f32 = 6.28318548202514648f * (1.0f - cos(min(a_0, b_0)));
    var _S7 : f32 = a_0 + b_0;
    if(delta_0 >= _S7)
    {
        return 0.0f;
    }
    var t_0 : f32;
    if(delta_0 > low_0)
    {
        t_0 = (delta_0 - low_0) / max(_S7 - low_0, 0.00009999999747379f);
    }
    else
    {
        t_0 = 0.0f;
    }
    return smoothstep(0.0f, 1.0f, 1.0f - t_0) * whole_0 / max(6.28318548202514648f * (1.0f - cos(b_0)), 0.00009999999747379f);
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
fn apply_fragment( _S8 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var specular_visible_0 : f32;
    var _S9 : vec2<i32> = vec2<i32>(clip_1.xy);
    var pixel_3 : vec2<i32> = flip_row_0(_S9);
    var _S10 : vec3<i32> = vec3<i32>(_S9, i32(0));
    var colour_0 : vec4<f32> = (textureLoad((scene_0), ((_S10)).xy, ((_S10)).z));
    var surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S10)).xy, ((_S10)).z));
    var kind_0 : f32 = surface_0.z * 255.0f;
    var depth_2 : f32 = (textureLoad((scene_depth_0), ((_S10)).xy, ((_S10)).z));
    var _S11 : bool;
    if(kind_0 < 0.5f)
    {
        _S11 = true;
    }
    else
    {
        _S11 = depth_2 >= 1.0f;
    }
    if(_S11)
    {
        var _S12 : pixelOutput_0 = pixelOutput_0( colour_0 );
        return _S12;
    }
    var n_2 : vec3<f32> = view_normal_at_0(pixel_3);
    var _S13 : f32 = eye_distance_0(depth_2);
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((occlusion_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var _S14 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1)) - vec2<i32>(i32(1));
    var _S15 : vec2<f32> = vec2<f32>(pixel_3);
    var _S16 : vec2<f32> = vec2<f32>(0.5f);
    var half_position_0 : vec2<f32> = _S15 * _S16;
    var _S17 : vec2<i32> = vec2<i32>(floor(half_position_0));
    var _S18 : vec2<f32> = half_position_0 - vec2<f32>(_S17);
    var _S19 : vec3<f32> = vec3<f32>(0.0f);
    var visibility_1 : f32 = 0.0f;
    var bent_0 : vec3<f32> = _S19;
    var total_0 : f32 = 0.0f;
    var dy_0 : i32 = i32(0);
    for(;;)
    {
        if(dy_0 < i32(2))
        {
        }
        else
        {
            break;
        }
        var dx_0 : i32 = i32(0);
        for(;;)
        {
            if(dx_0 < i32(2))
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = clamp(_S17 + vec2<i32>(dx_0, dy_0), vec2<i32>(i32(0)), _S14);
            var source_0 : vec2<i32> = at_0 * vec2<i32>(i32(2));
            if(dx_0 == i32(0))
            {
                specular_visible_0 = 1.0f - _S18.x;
            }
            else
            {
                specular_visible_0 = _S18.x;
            }
            var _S20 : f32;
            if(dy_0 == i32(0))
            {
                _S20 = 1.0f - _S18.y;
            }
            else
            {
                _S20 = _S18.y;
            }
            var w_0 : f32 = specular_visible_0 * _S20 * exp(- abs(eye_distance_0(depth_at_0(source_0)) - _S13) / (0.02999999932944775f * _S13 + 0.01999999955296516f)) * pow(max(dot(n_2, view_normal_at_0(source_0)), 0.0f), 16.0f) + 0.00000999999974738f;
            var _S21 : vec3<i32> = vec3<i32>(at_0.x, _S14.y - at_0.y, i32(0));
            var taken_0 : vec4<f32> = (textureLoad((occlusion_0), ((_S21)).xy, ((_S21)).z));
            var _S22 : f32 = visibility_1 + w_0 * taken_0.w;
            var _S23 : vec3<f32> = bent_0 + vec3<f32>(w_0) * (taken_0.xyz * vec3<f32>(2.0f) - vec3<f32>(1.0f));
            var _S24 : f32 = total_0 + w_0;
            var _S25 : i32 = dx_0 + i32(1);
            visibility_1 = _S22;
            bent_0 = _S23;
            total_0 = _S24;
            dx_0 = _S25;
        }
        dy_0 = dy_0 + i32(1);
    }
    var visibility_2 : f32 = pow(clamp(visibility_1 / total_0, 0.0f, 1.0f), ao_0.params_0.w);
    if((dot(bent_0, bent_0)) > 9.99999993922529029e-09f)
    {
        bent_0 = normalize(bent_0);
    }
    else
    {
        bent_0 = n_2;
    }
    var position_0 : vec3<f32> = view_position_0(mat4x4<f32>(ao_0.inverse_projection_0.data_0[i32(0)][i32(0)], ao_0.inverse_projection_0.data_0[i32(1)][i32(0)], ao_0.inverse_projection_0.data_0[i32(2)][i32(0)], ao_0.inverse_projection_0.data_0[i32(3)][i32(0)], ao_0.inverse_projection_0.data_0[i32(0)][i32(1)], ao_0.inverse_projection_0.data_0[i32(1)][i32(1)], ao_0.inverse_projection_0.data_0[i32(2)][i32(1)], ao_0.inverse_projection_0.data_0[i32(3)][i32(1)], ao_0.inverse_projection_0.data_0[i32(0)][i32(2)], ao_0.inverse_projection_0.data_0[i32(1)][i32(2)], ao_0.inverse_projection_0.data_0[i32(2)][i32(2)], ao_0.inverse_projection_0.data_0[i32(3)][i32(2)], ao_0.inverse_projection_0.data_0[i32(0)][i32(3)], ao_0.inverse_projection_0.data_0[i32(1)][i32(3)], ao_0.inverse_projection_0.data_0[i32(2)][i32(3)], ao_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (_S15 + _S16) * ao_0.sizes_0.xy, depth_2);
    var visibility_3 : f32 = mix(1.0f, visibility_2, smoothstep(0.0f, 0.11999999731779099f, dot(n_2, normalize((vec3<f32>(0) - (position_0))))));
    var bent_1 : vec3<f32> = normalize(mix(n_2, bent_0, vec3<f32>(smoothstep(0.0f, 0.30000001192092896f, 1.0f - visibility_3))));
    var diffuse_visible_0 : f32 = multi_bounce_0(visibility_3, surface_0.w);
    if(kind_0 < 4.5f)
    {
        var r_0 : vec3<f32> = reflect(normalize(position_0), n_2);
        var lobe_0 : f32 = clamp(1.57079637050628662f * surface_0.x, 0.05000000074505806f, 1.57079637050628662f);
        specular_visible_0 = clamp(cap_overlap_0(asin(sqrt(clamp(visibility_3, 0.0f, 1.0f))), lobe_0, acos(clamp(dot(bent_1, r_0), -1.0f, 1.0f))) / max(cap_overlap_0(1.57079637050628662f, lobe_0, acos(clamp(dot(n_2, r_0), -1.0f, 1.0f))), 0.00100000004749745f), 0.0f, 1.0f);
    }
    else
    {
        specular_visible_0 = 1.0f;
    }
    var _S26 : pixelOutput_0 = pixelOutput_0( vec4<f32>(max(colour_0.xyz - vec3<f32>((1.0f - diffuse_visible_0)) * (textureLoad((g_diffuse_0), ((_S10)).xy, ((_S10)).z)).xyz - vec3<f32>((1.0f - specular_visible_0)) * (textureLoad((g_specular_0), ((_S10)).xy, ((_S10)).z)).xyz, _S19), colour_0.w) );
    return _S26;
}

