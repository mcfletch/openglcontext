@binding(0) @group(0) var source_0 : texture_2d<f32>;

@binding(1) @group(0) var reader_0 : sampler;

fn covering_corner_0( index_0 : u32,  depth_0 : f32) -> vec4<f32>
{
    return vec4<f32>(vec2<f32>(f32((((index_0 << (u32(1)))) & (u32(2)))), f32((index_0 & (u32(2))))) * vec2<f32>(2.0f) - vec2<f32>(1.0f), depth_0, 1.0f);
}

struct vertexOutput_0
{
    @builtin(position) output_0 : vec4<f32>,
};

@vertex
fn screen_vertex(@builtin(vertex_index) index_1 : u32) -> vertexOutput_0
{
    var _S1 : vertexOutput_0 = vertexOutput_0( covering_corner_0(index_1, 1.0f) );
    return _S1;
}

struct pixelOutput_0
{
    @location(0) output_1 : vec4<f32>,
};

@fragment
fn clear_fragment() -> pixelOutput_0
{
    var _S2 : pixelOutput_0 = pixelOutput_0( vec4<f32>(0.0f) );
    return _S2;
}

struct pixelOutput_1
{
    @location(0) output_2 : vec4<f32>,
};

@fragment
fn copy_fragment(@builtin(position) frag_0 : vec4<f32>) -> pixelOutput_1
{
    var _S3 : vec3<i32> = vec3<i32>(vec2<i32>(frag_0.xy), i32(0));
    var _S4 : pixelOutput_1 = pixelOutput_1( (textureLoad((source_0), ((_S3)).xy, ((_S3)).z)) );
    return _S4;
}

struct pixelOutput_2
{
    @location(0) output_3 : vec4<f32>,
};

@fragment
fn downsample_fragment(@builtin(position) frag_1 : vec4<f32>) -> pixelOutput_2
{
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((source_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    var _S5 : vec2<i32> = vec2<i32>(i32(width_0), i32(height_0)) / vec2<i32>(i32(2));
    var _S6 : pixelOutput_2 = pixelOutput_2( (textureSampleLevel((source_0), (reader_0), (frag_1.xy / vec2<f32>(max(_S5, vec2<i32>(i32(1))))), (0.0f))) );
    return _S6;
}

