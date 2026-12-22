// The composite of order-independent transparency on a device (oit.py's _COMPOSE): the two
// targets the weighted surfaces were drawn into, laid over the frame.  The weighting is
// the fragment_weighted entry of the lit shader.

#include "_cover.slang"

[[vk::binding(0, 0)]] Texture2D<float4> accumulated;   // sum(c a w), product(1 - a)
[[vk::binding(1, 0)]] Texture2D<float4> weights;       // sum(a w)

[shader("vertex")]
float4 screen_vertex(uint index : SV_VulkanVertexID) : SV_Position {
    return covering_corner(index, 1.0);
}

// (1 - product) * sum(c a w) / sum(a w) with the coverage in alpha, blended over the frame by (one, one-minus-src-alpha).
[shader("fragment")]
float4 compose_fragment(float4 frag : SV_Position) : SV_Target {
    int3 at = int3(int2(frag.xy), 0);
    float4 accum = accumulated.Load(at);
    if (accum.a >= 1.0) discard;
    float total = weights.Load(at).r;
    float covered = 1.0 - accum.a;
    return float4(covered * accum.rgb / clamp(total, 0.001, 50000.0), covered);
}
