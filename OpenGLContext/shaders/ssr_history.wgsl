// The depth of a finished frame copied into a colour texture of its own (passes/webgpureflections.py), which the next frame's rays read.
// A depth texture cannot be a copy source on every device, so the copy is a draw; the rows run from the top as the depth's do.
//
// The module is fullscreen.wgsl and this file.

@group(1) @binding(0) var source_depth: texture_depth_2d;

@fragment
fn depth_copy_fragment(input: Screen) -> @location(0) vec4<f32> {
    return vec4<f32>(textureLoad(source_depth, vec2<i32>(input.clip.xy), 0), 0.0, 0.0, 1.0);
}
