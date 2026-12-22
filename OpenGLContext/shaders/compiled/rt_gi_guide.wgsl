@binding(0) @group(1) var scene_depth_0 : texture_depth_2d;

@binding(2) @group(1) var g_surface_0 : texture_2d<f32>;

@binding(1) @group(1) var g_normal_0 : texture_2d<f32>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct Resolve_std140_0
{
    @align(16) inverse_projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) eye_to_previous_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) sizes_0 : vec4<f32>,
    @align(16) history_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> resolve_0 : Resolve_std140_0;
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

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_2 : vec2<f32>,
};

@fragment
fn guide_fragment( _S7 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var pixel_3 : vec2<i32> = vec2<i32>(i32(clip_1.x), (depth_size_0().y + i32(1)) / i32(2) - i32(1) - i32(clip_1.y)) * vec2<i32>(i32(2));
    var depth_1 : f32 = depth_at_0(pixel_3);
    var _S8 : vec3<i32> = vec3<i32>(flip_row_0(pixel_3), i32(0));
    var _S9 : bool;
    if((((textureLoad((g_surface_0), ((_S8)).xy, ((_S8)).z)).z * 255.0f) < 0.5f))
    {
        _S9 = true;
    }
    else
    {
        _S9 = (depth_1 >= 1.0f);
    }
    if(_S9)
    {
        var _S10 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
        return _S10;
    }
    var _S11 : pixelOutput_0 = pixelOutput_0( vec4<f32>(view_normal_at_0(pixel_3), max(- view_position_0(mat4x4<f32>(resolve_0.inverse_projection_0.data_0[i32(0)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(0)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(0)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(0)][i32(3)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(3)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(3)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (vec2<f32>(pixel_3) + vec2<f32>(0.5f)) * resolve_0.sizes_0.xy, depth_1).z, 9.9999997473787516e-05f)) );
    return _S11;
}

struct Guides_0
{
    @location(0) shading_0 : vec4<f32>,
    @location(1) surface_guide_0 : vec4<f32>,
};

struct pixelInput_1
{
    @location(0) uv_3 : vec2<f32>,
};

@fragment
fn guides_fragment( _S12 : pixelInput_1, @builtin(position) clip_2 : vec4<f32>) -> Guides_0
{
    var result_1 : Guides_0;
    var _S13 : vec4<f32> = vec4<f32>(0.0f);
    result_1.shading_0 = _S13;
    result_1.surface_guide_0 = _S13;
    var pixel_4 : vec2<i32> = vec2<i32>(i32(clip_2.x), (depth_size_0().y + i32(1)) / i32(2) - i32(1) - i32(clip_2.y)) * vec2<i32>(i32(2));
    var depth_2 : f32 = depth_at_0(pixel_4);
    if((depth_2 >= 1.0f))
    {
        return result_1;
    }
    var _S14 : vec3<i32> = vec3<i32>(flip_row_0(pixel_4), i32(0));
    var surface_0 : vec4<f32> = (textureLoad((g_surface_0), ((_S14)).xy, ((_S14)).z));
    var kind_0 : f32 = surface_0.z * 255.0f;
    if((kind_0 < 0.5f))
    {
        return result_1;
    }
    result_1.shading_0 = vec4<f32>(view_normal_at_0(pixel_4), max(- view_position_0(mat4x4<f32>(resolve_0.inverse_projection_0.data_0[i32(0)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(0)], resolve_0.inverse_projection_0.data_0[i32(0)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(1)], resolve_0.inverse_projection_0.data_0[i32(0)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(2)], resolve_0.inverse_projection_0.data_0[i32(0)][i32(3)], resolve_0.inverse_projection_0.data_0[i32(1)][i32(3)], resolve_0.inverse_projection_0.data_0[i32(2)][i32(3)], resolve_0.inverse_projection_0.data_0[i32(3)][i32(3)]), (vec2<f32>(pixel_4) + vec2<f32>(0.5f)) * resolve_0.sizes_0.xy, depth_2).z, 9.9999997473787516e-05f));
    result_1.surface_guide_0 = vec4<f32>(surface_0.x, kind_0, 0.0f, 0.0f);
    return result_1;
}

