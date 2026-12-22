@binding(0) @group(0) var accumulated_0 : texture_2d<f32>;

@binding(1) @group(0) var weights_0 : texture_2d<f32>;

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
fn compose_fragment(@builtin(position) frag_0 : vec4<f32>) -> pixelOutput_0
{
    var at_0 : vec3<i32> = vec3<i32>(vec2<i32>(frag_0.xy), i32(0));
    var accum_0 : vec4<f32> = (textureLoad((accumulated_0), ((at_0)).xy, ((at_0)).z));
    var _S2 : f32 = accum_0.w;
    if((_S2 >= 1.0f))
    {
        discard;
    }
    var covered_0 : f32 = 1.0f - _S2;
    var _S3 : pixelOutput_0 = pixelOutput_0( vec4<f32>(vec3<f32>(covered_0) * accum_0.xyz / vec3<f32>(clamp((textureLoad((weights_0), ((at_0)).xy, ((at_0)).z)).x, 0.0010000000474974513f, 50000.0f)), covered_0) );
    return _S3;
}

