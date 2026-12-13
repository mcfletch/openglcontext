// The temporal resolve (_taa.slang) as a compute shader, in groups of 8 by 8 output pixels.  An output pixel reads 16 scene
// samples and the 9 depths about it, and the 64 pixels of a group read the same ones many times over, so the group reads
// each scene pixel it needs once into its shared memory, compressed, with its depth, and the pixels read it from there.
//
// Where `taa.glow.y` is 1 the group also writes the bloom's bright pass (bloom.slang, bright_fragment) at half the size: the
// mean of each 2 by 2 of the pixels it resolved, kept by how far its luminance is over the threshold.  The bloom's pass reads the
// same pixels back from the history and takes the same mean.
//
// spirv only

#include "_taa.slang"

[[vk::binding(1, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> written;
[[vk::binding(2, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> bright;

// The scene pixels a group holds along each side at most: 8 output pixels cover 8 scene pixels or fewer, and a pixel reads from 2
// scene pixels before the one that holds it to 3 after.
static const int SPAN = 13;
// The compressed colour, and the depth in alpha.
groupshared float4 held[SPAN * SPAN];
// The colour each pixel of the group resolved, by thread, which the bright pass takes its means of.
groupshared float3 resolved[64];

// The scene pixel of held[0], and the scene pixels held along each side, which a thread sets before it reads.
static int2 held_first;
static int2 held_span;

float4 held_at(int2 pixel) {
    int2 at = pixel - held_first;
    return held[at.y * SPAN + at.x];
}

float3 scene_compressed(int2 pixel, int2 last) {
    return held_at(pixel).rgb;
}

float scene_depth_at(int2 pixel) {
    return held_at(pixel).a;
}

// The scene pixel that holds the centre of the output pixel `pixel`, with no clamp to the scene.
int2 scene_pixel_of(int2 pixel, int2 scene_size) {
    return int2(floor((float2(pixel) + 0.5) * taa.texel.xy * float2(scene_size)));
}

[shader("compute")]
[numthreads(8, 8, 1)]
void resolve_compute(uint3 id : SV_DispatchThreadID, uint3 group : SV_GroupID, uint thread : SV_GroupIndex) {
    uint width, height;
    scene.GetDimensions(width, height);
    int2 scene_size = int2(int(width), int(height));
    int2 corner = int2(group.xy) * 8;
    held_first = scene_pixel_of(corner, scene_size) - 2;
    held_span = min(scene_pixel_of(corner + 7, scene_size) + 4 - held_first, int2(SPAN));
    for (int index = int(thread); index < held_span.x * held_span.y; index += 64) {
        int2 offset = int2(index % held_span.x, index / held_span.x);
        // A pixel past the edge of the scene holds the one at the edge.
        int3 at = int3(clamp(held_first + offset, int2(0), scene_size - 1), 0);
        held[offset.y * SPAN + offset.x] = float4(compress(finite_colour(scene.Load(at).rgb)), scene_depth.Load(at));
    }
    GroupMemoryBarrierWithGroupSync();
    uint output_width, output_height;
    written.GetDimensions(output_width, output_height);
    bool inside = id.x < output_width && id.y < output_height;
    float4 result = inside ? resolve_at(int2(id.xy), scene_size) : float4(0.0);
    if (inside) written[id.xy] = result;
    if (taa.glow.y > 0.5) {
        resolved[thread] = result.rgb;
        GroupMemoryBarrierWithGroupSync();
        // The corner of each 2 by 2 of pixels holds its mean: the output is a multiple of 2 across and high where this is on.
        if (inside && (id.x & 1u) == 0u && (id.y & 1u) == 0u) {
            float3 c = 0.25 * (resolved[thread] + resolved[thread + 1] + resolved[thread + 8] + resolved[thread + 9]);
            float luminance = dot(c, float3(0.2126, 0.7152, 0.0722));
            float keep = clamp((luminance - taa.glow.x) / max(taa.glow.x, 1e-3), 0.0, 1.0);
            bright[id.xy / 2] = float4(c * keep, 1.0);
        }
    }
}
