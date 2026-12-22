struct Overlay_std140_0
{
    @align(16) viewport_0 : vec4<f32>,
};

@binding(0) @group(0) var<uniform> overlay_0 : Overlay_std140_0;
@binding(1) @group(0) var image_0 : texture_2d<f32>;

@binding(2) @group(0) var image_sampler_0 : sampler;

struct OverlayOutput_0
{
    @builtin(position) clip_0 : vec4<f32>,
    @location(0) uv_0 : vec2<f32>,
    @location(1) color_0 : vec4<f32>,
    @location(2) mask_0 : f32,
};

struct vertexInput_0
{
    @location(0) position_0 : vec2<f32>,
    @location(1) uv_1 : vec2<f32>,
    @location(2) color_1 : vec4<f32>,
    @location(3) mask_1 : f32,
};

@vertex
fn overlay_vertex( _S1 : vertexInput_0) -> OverlayOutput_0
{
    var result_0 : OverlayOutput_0;
    result_0.clip_0 = vec4<f32>(_S1.position_0 / overlay_0.viewport_0.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f), 0.0f, 1.0f);
    result_0.uv_0 = _S1.uv_1;
    result_0.color_0 = _S1.color_1;
    result_0.mask_0 = _S1.mask_1;
    return result_0;
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) uv_2 : vec2<f32>,
    @location(1) color_2 : vec4<f32>,
    @location(2) mask_2 : f32,
};

@fragment
fn overlay_fragment( _S2 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var texel_0 : vec4<f32> = (textureSample((image_0), (image_sampler_0), (_S2.uv_2)));
    var _S3 : pixelOutput_0 = pixelOutput_0( mix(_S2.color_2 * texel_0, vec4<f32>(_S2.color_2.xyz, _S2.color_2.w * texel_0.w), vec4<f32>(_S2.mask_2)) );
    return _S3;
}

