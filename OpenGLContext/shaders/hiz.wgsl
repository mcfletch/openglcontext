// The nearest-depth pyramid of hiz.frag in WGSL (passes/webgpureflections.py): level 0 holds the least depth of each 2 x 2 texels of the
// scene's depth, each level above it the least depth of the texels of the level below it that it covers.
//
// The pyramid's rows are counted from the bottom, as the trace's arithmetic counts them: level 0 turns the depth texture's rows over
// where it reads, and the levels above reduce the pyramid's own rows.
//
// The module is fullscreen.wgsl and this file.

@group(0) @binding(0) var depth_source: texture_depth_2d;
@group(0) @binding(1) var pyramid: texture_2d<f32>;

// The first and last texel of the parent that the texel `pixel` of a level of size `size` covers: an odd parent has a last row or
// column no texel of the level starts at, which the last texel takes too.
fn footprint(pixel: vec2<i32>, parent: vec2<i32>, size: vec2<i32>) -> array<vec2<i32>, 2> {
    let first = pixel * 2;
    var last = first + vec2<i32>(1);
    if ((parent.x & 1) == 1 && pixel.x == size.x - 1) { last.x = last.x + 1; }
    if ((parent.y & 1) == 1 && pixel.y == size.y - 1) { last.y = last.y + 1; }
    return array<vec2<i32>, 2>(first, last);
}

// Level 0, from the depth.
@fragment
fn hiz_base(input: Screen) -> @location(0) vec4<f32> {
    let pixel = vec2<i32>(input.clip.xy);
    let parent = vec2<i32>(textureDimensions(depth_source));
    let box = footprint(pixel, parent, max(parent / 2, vec2<i32>(1)));
    var nearest = 1.0;
    for (var y = box[0].y; y <= box[1].y; y = y + 1) {
        for (var x = box[0].x; x <= box[1].x; x = x + 1) {
            let at = min(vec2<i32>(x, y), parent - vec2<i32>(1));
            nearest = min(nearest, textureLoad(depth_source, vec2<i32>(at.x, parent.y - 1 - at.y), 0));
        }
    }
    return vec4<f32>(nearest, 0.0, 0.0, 1.0);
}

// The level above `pyramid`, which is bound as the one level below it.
@fragment
fn hiz_reduce(input: Screen) -> @location(0) vec4<f32> {
    let pixel = vec2<i32>(input.clip.xy);
    let parent = vec2<i32>(textureDimensions(pyramid));
    let box = footprint(pixel, parent, max(parent / 2, vec2<i32>(1)));
    var nearest = 1.0;
    for (var y = box[0].y; y <= box[1].y; y = y + 1) {
        for (var x = box[0].x; x <= box[1].x; x = x + 1) {
            nearest = min(nearest, textureLoad(pyramid, min(vec2<i32>(x, y), parent - vec2<i32>(1)), 0).r);
        }
    }
    return vec4<f32>(nearest, 0.0, 0.0, 1.0);
}
