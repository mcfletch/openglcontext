@binding(0) @group(0) var depth_source_0 : texture_depth_2d;

@binding(1) @group(0) var pyramid_0 : texture_2d<f32>;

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

struct Footprint_0
{
     first_0 : vec2<i32>,
     last_0 : vec2<i32>,
};

fn footprint_0( pixel_0 : vec2<i32>,  parent_0 : vec2<i32>,  size_0 : vec2<i32>) -> Footprint_0
{
    var box_0 : Footprint_0;
    var _S3 : vec2<i32> = pixel_0 * vec2<i32>(i32(2));
    box_0.first_0 = _S3;
    box_0.last_0 = _S3 + vec2<i32>(i32(1));
    var _S4 : bool;
    if((((parent_0.x) & (i32(1)))) == i32(1))
    {
        _S4 = (pixel_0.x) == (size_0.x - i32(1));
    }
    else
    {
        _S4 = false;
    }
    if(_S4)
    {
        box_0.last_0[i32(0)] = box_0.last_0[i32(0)] + i32(1);
    }
    if((((parent_0.y) & (i32(1)))) == i32(1))
    {
        _S4 = (pixel_0.y) == (size_0.y - i32(1));
    }
    else
    {
        _S4 = false;
    }
    if(_S4)
    {
        box_0.last_0[i32(1)] = box_0.last_0[i32(1)] + i32(1);
    }
    return box_0;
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
fn hiz_base( _S5 : pixelInput_0, @builtin(position) clip_1 : vec4<f32>) -> pixelOutput_0
{
    var _S6 : vec2<i32> = vec2<i32>(clip_1.xy);
    var width_0 : u32;
    var height_0 : u32;
    {var dim = textureDimensions((depth_source_0));((width_0)) = dim.x;((height_0)) = dim.y;};
    var _S7 : i32 = i32(height_0);
    var parent_1 : vec2<i32> = vec2<i32>(i32(width_0), _S7);
    var _S8 : vec2<i32> = parent_1 / vec2<i32>(i32(2));
    var _S9 : vec2<i32> = vec2<i32>(i32(1));
    var box_1 : Footprint_0 = footprint_0(_S6, parent_1, max(_S8, _S9));
    var _S10 : i32 = box_1.first_0.y;
    var nearest_0 : f32 = 1.0f;
    var y_0 : i32 = _S10;
    for(;;)
    {
        if(y_0 <= (box_1.last_0.y))
        {
        }
        else
        {
            break;
        }
        var x_0 : i32 = box_1.first_0.x;
        for(;;)
        {
            if(x_0 <= (box_1.last_0.x))
            {
            }
            else
            {
                break;
            }
            var at_0 : vec2<i32> = min(vec2<i32>(x_0, y_0), parent_1 - _S9);
            var _S11 : vec3<i32> = vec3<i32>(at_0.x, _S7 - i32(1) - at_0.y, i32(0));
            var _S12 : f32 = min(nearest_0, (textureLoad((depth_source_0), ((_S11)).xy, ((_S11)).z)));
            var _S13 : i32 = x_0 + i32(1);
            nearest_0 = _S12;
            x_0 = _S13;
        }
        y_0 = y_0 + i32(1);
    }
    var _S14 : pixelOutput_0 = pixelOutput_0( vec4<f32>(nearest_0, 0.0f, 0.0f, 1.0f) );
    return _S14;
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
fn hiz_reduce( _S15 : pixelInput_1, @builtin(position) clip_2 : vec4<f32>) -> pixelOutput_1
{
    var _S16 : vec2<i32> = vec2<i32>(clip_2.xy);
    var width_1 : u32;
    var height_1 : u32;
    {var dim = textureDimensions((pyramid_0));((width_1)) = dim.x;((height_1)) = dim.y;};
    var parent_2 : vec2<i32> = vec2<i32>(i32(width_1), i32(height_1));
    var _S17 : vec2<i32> = parent_2 / vec2<i32>(i32(2));
    var _S18 : vec2<i32> = vec2<i32>(i32(1));
    var box_2 : Footprint_0 = footprint_0(_S16, parent_2, max(_S17, _S18));
    var _S19 : i32 = box_2.first_0.y;
    var nearest_1 : f32 = 1.0f;
    var y_1 : i32 = _S19;
    for(;;)
    {
        if(y_1 <= (box_2.last_0.y))
        {
        }
        else
        {
            break;
        }
        var x_1 : i32 = box_2.first_0.x;
        for(;;)
        {
            if(x_1 <= (box_2.last_0.x))
            {
            }
            else
            {
                break;
            }
            var _S20 : vec3<i32> = vec3<i32>(min(vec2<i32>(x_1, y_1), parent_2 - _S18), i32(0));
            var _S21 : f32 = min(nearest_1, (textureLoad((pyramid_0), ((_S20)).xy, ((_S20)).z)).x);
            var _S22 : i32 = x_1 + i32(1);
            nearest_1 = _S21;
            x_1 = _S22;
        }
        y_1 = y_1 + i32(1);
    }
    var _S23 : pixelOutput_1 = pixelOutput_1( vec4<f32>(nearest_1, 0.0f, 0.0f, 1.0f) );
    return _S23;
}

