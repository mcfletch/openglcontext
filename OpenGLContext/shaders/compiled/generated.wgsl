@binding(0) @group(0) var faces_0 : texture_2d_array<f32>;

@binding(1) @group(0) var reader_0 : sampler;

@binding(2) @group(0) var depths_0 : texture_depth_2d;

fn covering_corner_0( index_0 : u32,  depth_0 : f32) -> vec4<f32>
{
    return vec4<f32>(vec2<f32>(f32((((index_0 << (u32(1)))) & (u32(2)))), f32((index_0 & (u32(2))))) * vec2<f32>(2.0f) - vec2<f32>(1.0f), depth_0, 1.0f);
}

struct FaceVertex_0
{
    @builtin(position) clip_0 : vec4<f32>,
    @interpolate(flat) @location(0) face_0 : u32,
};

@vertex
fn face_vertex(@builtin(vertex_index) index_1 : u32, @builtin(instance_index) face_1 : u32) -> FaceVertex_0
{
    var result_0 : FaceVertex_0;
    result_0.clip_0 = covering_corner_0(index_1, 0.0f);
    result_0.face_0 = face_1;
    return result_0;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @interpolate(flat) @location(0) face_2 : u32,
};

@fragment
fn face_downsample_fragment( _S1 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var width_0 : u32;
    var height_0 : u32;
    var layers_0 : u32;
    {var dim = textureDimensions((faces_0));((width_0)) = dim.x;((height_0)) = dim.y;((layers_0)) = textureNumLayers((faces_0));};
    var _S2 : vec2<i32> = vec2<i32>(i32(width_0), i32(height_0)) / vec2<i32>(i32(2));
    var _S3 : vec3<f32> = vec3<f32>(clip_1.xy / vec2<f32>(max(_S2, vec2<i32>(i32(1)))), f32(_S1.face_2));
    var _S4 : pixelOutput_0 = pixelOutput_0( (textureSampleLevel((faces_0), (reader_0), ((_S3)).xy, i32(((_S3)).z), (0.0f))) );
    return _S4;
}

struct vertexOutput_0
{
    @builtin(position) output_1 : vec4<f32>,
};

@vertex
fn screen_vertex(@builtin(vertex_index) index_2 : u32) -> vertexOutput_0
{
    var _S5 : vertexOutput_0 = vertexOutput_0( covering_corner_0(index_2, 1.0f) );
    return _S5;
}

struct pixelOutput_1
{
    @location(0) output_2 : vec4<f32>,
};

@fragment
fn depth_fragment(@builtin(position) frag_0 : vec4<f32>) -> pixelOutput_1
{
    var _S6 : vec3<i32> = vec3<i32>(vec2<i32>(frag_0.xy), i32(0));
    var depth_1 : f32 = (textureLoad((depths_0), ((_S6)).xy, ((_S6)).z));
    var _S7 : pixelOutput_1 = pixelOutput_1( vec4<f32>(depth_1, depth_1, depth_1, 1.0f) );
    return _S7;
}

struct pixelOutput_2
{
    @location(0) output_3 : vec4<f32>,
};

struct pixelInput_1
{
    @interpolate(flat) @location(0) face_3 : u32,
};

@fragment
fn probe_pack_fragment( _S8 : pixelInput_1, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_2
{
    var width_1 : u32;
    var height_1 : u32;
    var layers_1 : u32;
    {var dim = textureDimensions((faces_0));((width_1)) = dim.x;((height_1)) = dim.y;((layers_1)) = textureNumLayers((faces_0));};
    var at_0 : vec2<i32> = vec2<i32>(clip_2.xy) - vec2<i32>(i32(0), i32(_S8.face_3 * height_1));
    var _S9 : vec4<i32> = vec4<i32>(at_0, i32(_S8.face_3), i32(0));
    var _S10 : vec3<i32> = vec3<i32>(at_0, i32(0));
    var _S11 : pixelOutput_2 = pixelOutput_2( vec4<f32>((textureLoad((faces_0), ((_S9)).xy, i32(((_S9)).z), ((_S9)).w)).xyz, (textureLoad((depths_0), ((_S10)).xy, ((_S10)).z))) );
    return _S11;
}

