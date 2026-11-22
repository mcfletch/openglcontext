// The overlay (ui/draw.py): coloured quads, textured or not, in pixels with the origin at the lower left.  One program draws a
// panel's fill, a nine-slice from a game's artwork, a glyph of the shader font's atlas and a disc.  A glyph carries its coverage in
// alpha (mask 1); artwork modulates in full colour.

struct Overlay {
    // x, y: the viewport in pixels
    viewport: vec4<f32>,
}

@group(0) @binding(0) var<uniform> overlay: Overlay;
@group(0) @binding(1) var image: texture_2d<f32>;
@group(0) @binding(2) var image_sampler: sampler;

struct OverlayOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
    @location(1) color: vec4<f32>,
    @location(2) mask: f32,
}

@vertex
fn overlay_vertex(@location(0) position: vec2<f32>, @location(1) uv: vec2<f32>, @location(2) color: vec4<f32>,
                  @location(3) mask: f32) -> OverlayOutput {
    var out: OverlayOutput;
    out.clip = vec4<f32>(position / overlay.viewport.xy * 2.0 - vec2<f32>(1.0), 0.0, 1.0);
    out.uv = uv;
    out.color = color;
    out.mask = mask;
    return out;
}

@fragment
fn overlay_fragment(input: OverlayOutput) -> @location(0) vec4<f32> {
    let texel = textureSample(image, image_sampler, input.uv);
    return mix(input.color * texel, vec4<f32>(input.color.rgb, input.color.a * texel.a), input.mask);
}
