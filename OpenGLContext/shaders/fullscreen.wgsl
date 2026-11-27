// One triangle that covers the target, for the passes that read a frame's textures and write a texture of their own
// (passes/webgpuscreenpass.py). `uv` has its origin at the top left, as a texture's rows do; `clip` is the fragment's pixel,
// counted from the top left too.

struct Screen {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
}

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> Screen {
    var out: Screen;
    let p = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    out.uv = vec2<f32>(p.x, 1.0 - p.y);
    out.clip = vec4<f32>(p * 2.0 - 1.0, 0.0, 1.0);
    return out;
}
