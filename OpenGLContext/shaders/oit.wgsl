// The composite of order-independent transparency on WebGPU (oit.py's _COMPOSE): the two
// targets the weighted surfaces were drawn into, laid over the frame.  The weighting is
// pbr_lit.wgsl's fragment_weighted.

@group(0) @binding(0) var accumulated: texture_2d<f32>;   // sum(c a w), product(1 - a)
@group(0) @binding(1) var weights: texture_2d<f32>;       // sum(a w)

@vertex
fn screen_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

// (1 - product) * sum(c a w) / sum(a w) with the coverage in alpha, blended over the frame by (one, one-minus-src-alpha).
@fragment
fn compose_fragment(@builtin(position) frag: vec4<f32>) -> @location(0) vec4<f32> {
    let at = vec2<i32>(frag.xy);
    let accum = textureLoad(accumulated, at, 0);
    if (accum.a >= 1.0) { discard; }
    let total = textureLoad(weights, at, 0).r;
    let covered = 1.0 - accum.a;
    return vec4<f32>(covered * accum.rgb / clamp(total, 0.001, 50000.0), covered);
}
