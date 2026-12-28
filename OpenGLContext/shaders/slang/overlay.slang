// The overlay (ui/draw.py): coloured quads, textured or not, in pixels with the origin at the lower left.  One program draws a
// panel's fill, a nine-slice from a game's artwork, a glyph of the shader font's atlas and a disc.  A glyph carries its coverage in
// alpha (mask 1); artwork modulates in full colour.  The bitmap font's text (passes/device/textpages.py) is drawn with it too.

struct Overlay {
    // x, y: the viewport in pixels
    float4 viewport;
};

[[vk::binding(0, 0)]] ConstantBuffer<Overlay> overlay;
[[vk::binding(1, 0)]] Texture2D<float4> image;
[[vk::binding(2, 0)]] SamplerState image_sampler;

struct OverlayOutput {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
    float4 color : TEXCOORD1;
    float mask : TEXCOORD2;
};

[shader("vertex")]
OverlayOutput overlay_vertex(float2 position : POSITION, float2 uv : UV, float4 color : COLOR, float mask : MASK) {
    OverlayOutput result;
    result.clip = float4(position / overlay.viewport.xy * 2.0 - 1.0, 0.0, 1.0);
    result.uv = uv;
    result.color = color;
    result.mask = mask;
    return result;
}

[shader("fragment")]
float4 overlay_fragment(OverlayOutput input) : SV_Target {
    float4 texel = image.Sample(image_sampler, input.uv);
    return lerp(input.color * texel, float4(input.color.rgb, input.color.a * texel.a), float4(input.mask));
}
