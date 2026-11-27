// The nearest-depth pyramid of hiz.frag in WGSL (passes/webgpureflections.py): level 0 copies the scene's depth, each level
// above it holds the least depth of the texels of the level below it that it covers.
//
// The pyramid's rows are counted from the bottom, as the trace's arithmetic counts them: level 0 turns the depth texture's rows over
// where it copies, and the levels above reduce the pyramid's own rows.
//
// The module is fullscreen.wgsl and this file.

@group(0) @binding(0) var depth_source: texture_depth_2d;
@group(0) @binding(1) var pyramid: texture_2d<f32>;

@fragment
fn hiz_copy(input: Screen) -> @location(0) vec4<f32> {
    let pixel = vec2<i32>(input.clip.xy);
    let extent = vec2<i32>(textureDimensions(depth_source));
    return vec4<f32>(textureLoad(depth_source, vec2<i32>(pixel.x, extent.y - 1 - pixel.y), 0), 0.0, 0.0, 1.0);
}

// The level above `pyramid`, which is bound as the one level below it.
@fragment
fn hiz_reduce(input: Screen) -> @location(0) vec4<f32> {
    let pixel = vec2<i32>(input.clip.xy);
    let parent = vec2<i32>(textureDimensions(pyramid));
    let size = max(parent / 2, vec2<i32>(1));
    let first = pixel * 2;
    var last = first + vec2<i32>(1);
    // An odd parent has a last row or column no texel of this level starts at: the last texel takes it too.
    if ((parent.x & 1) == 1 && pixel.x == size.x - 1) { last.x = last.x + 1; }
    if ((parent.y & 1) == 1 && pixel.y == size.y - 1) { last.y = last.y + 1; }
    var nearest = 1.0;
    for (var y = first.y; y <= last.y; y = y + 1) {
        for (var x = first.x; x <= last.x; x = x + 1) {
            nearest = min(nearest, textureLoad(pyramid, min(vec2<i32>(x, y), parent - vec2<i32>(1)), 0).r);
        }
    }
    return vec4<f32>(nearest, 0.0, 0.0, 1.0);
}
