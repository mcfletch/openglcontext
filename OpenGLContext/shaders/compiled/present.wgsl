@binding(0) @group(0) var frame_texture_0 : texture_2d<f32>;

fn covering_corner_0( index_0 : u32,  depth_0 : f32) -> vec4<f32>
{
    return vec4<f32>(vec2<f32>(f32((((index_0 << (u32(1)))) & (u32(2)))), f32((index_0 & (u32(2))))) * vec2<f32>(2.0f) - vec2<f32>(1.0f), depth_0, 1.0f);
}

struct vertexOutput_0
{
    @builtin(position) output_0 : vec4<f32>,
};

@vertex
fn present_vertex(@builtin(vertex_index) index_1 : u32) -> vertexOutput_0
{
    var _S1 : vertexOutput_0 = vertexOutput_0( covering_corner_0(index_1, 1.0f) );
    return _S1;
}

fn shown_0( position_0 : vec4<f32>) -> vec3<f32>
{
    var _S2 : vec3<i32> = vec3<i32>(vec2<i32>(position_0.xy), i32(0));
    return (textureLoad((frame_texture_0), ((_S2)).xy, ((_S2)).z)).xyz;
}

struct pixelOutput_0
{
    @location(0) output_1 : vec4<f32>,
};

@fragment
fn present_fragment(@builtin(position) position_1 : vec4<f32>) -> pixelOutput_0
{
    var _S3 : pixelOutput_0 = pixelOutput_0( vec4<f32>(shown_0(position_1), 1.0f) );
    return _S3;
}

struct pixelOutput_1
{
    @location(0) output_2 : vec4<f32>,
};

@fragment
fn present_srgb_fragment(@builtin(position) position_2 : vec4<f32>) -> pixelOutput_1
{
    var c_0 : vec3<f32> = shown_0(position_2);
    var _S4 : pixelOutput_1 = pixelOutput_1( vec4<f32>(select(pow((c_0 + vec3<f32>(0.054999999701976776f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.4000000953674316f)), c_0 / vec3<f32>(12.920000076293945f), (c_0 <= vec3<f32>(0.040449999272823334f))), 1.0f) );
    return _S4;
}

