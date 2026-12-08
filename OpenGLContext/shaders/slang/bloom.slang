// The bloom of passes/bloom.py: the bright pass, the separable blur and the
// composite, over a full-screen triangle.  The scene is read as linear HDR; the
// composite adds the glow and writes it through the frame's tone curve, encoded to
// sRGB where the frame is.

#include "_display.slang"

struct Post {
    // x: the bright-pass threshold, y: the composite's strength, z: the tone curve code, w: 1 where the frame is encoded to sRGB
    float4 settings;
    // xy: the texel step of a blur, along one axis, z: the rows of taps it reads
    float4 direction;
    // the texel centres a sample may reach: min.xy, max.xy
    float4 bounds;
    // the blur's reads: bloomkernel.MAX_ROWS rows of an offset in texels and a weight
    float4 taps[16];
};

[[vk::binding(0, 0)]] ConstantBuffer<Post> post;
[[vk::binding(0, 1)]] Texture2D<float4> image;
[[vk::binding(1, 1)]] SamplerState image_sampler;
[[vk::binding(2, 1)]] Texture2D<float4> glow;

struct Screen {
    float4 clip : SV_Position;
    float2 uv : TEXCOORD0;
};

[shader("vertex")]
Screen screen_vertex(uint index : SV_VulkanVertexID) {
    Screen result;
    float2 p = float2(float((index << 1u) & 2u), float(index & 2u));
    result.uv = float2(p.x, 1.0 - p.y);
    result.clip = float4(p * 2.0 - 1.0, 0.0, 1.0);
    return result;
}

float3 tap(Texture2D<float4> source, float2 at) {
    return source.SampleLevel(image_sampler, clamp(at, post.bounds.xy, post.bounds.zw), 0.0).rgb;
}

[shader("fragment")]
float4 bright_fragment(Screen input) : SV_Target {
    float3 c = tap(image, input.uv);
    float l = dot(c, float3(0.2126, 0.7152, 0.0722));
    float k = clamp((l - post.settings.x) / max(post.settings.x, 1e-3), 0.0, 1.0);
    return float4(c * k, 1.0);
}

// One pass along an axis reads the glow at the offsets of `post.taps` (passes/bloomkernel.py): row 0 is the centre's weight, and each later
// row an offset in texels and the weight of the read on each side of the centre.  `post.direction.z` is the number of rows.
[shader("fragment")]
float4 blur_fragment(Screen input) : SV_Target {
    float3 c = tap(image, input.uv) * post.taps[0].y;
    int rows = int(post.direction.z + 0.5);
    for (int i = 1; i < rows; i++) {
        float2 step = post.direction.xy * post.taps[i].x;
        c += (tap(image, input.uv + step) + tap(image, input.uv - step)) * post.taps[i].y;
    }
    return float4(c, 1.0);
}

[shader("fragment")]
float4 composite_fragment(Screen input) : SV_Target {
    float3 hdr = image.SampleLevel(image_sampler, input.uv, 0.0).rgb + post.settings.y * tap(glow, input.uv);
    float3 shown = tone_curve(hdr, int(post.settings.z + 0.5));
    float3 result = clamp(shown, 0.0, 1.0);
    if (post.settings.w > 0.5) result = srgb_encode(shown);
    return float4(result, 1.0);
}
