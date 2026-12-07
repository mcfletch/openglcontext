// The coordinates each map of a lit surface is read at, and the glTF extension maps (Mapping).
#ifndef OGLC_LIT_MAPS
#define OGLC_LIT_MAPS
#include "_lit_frame.slang"

// The coordinates a map is read at: the channel's coordinate set, through its transform.
float2 uv_for(uint channel, float2 uv0, float2 uv1) {
    uint code = (mapping.codes[channel / 6u] >> (5u * (channel % 6u))) & 31u;
    float2 at = uv0;
    if ((code & 3u) == 1u) at = uv1;
    uint slot = code >> 2u;
    if (slot > 0u) {
        float3 st = float3(at, 1.0);
        at = float2(dot(mapping.rows[2u * slot - 2u].xyz, st), dot(mapping.rows[2u * slot - 1u].xyz, st));
    }
    return at;
}

// The texel of map `channel` (the order of Object.params.z's bits) of `surface`: of `plain`, or of the table's texture where
// the module is built with TABLE.
float4 map_texel(uint channel, Object surface, Texture2D<float4> plain, SamplerState state, float2 uv, float bias) {
#if TABLE
    TableMaterial row = table_materials[uint(surface.scope.y)];
    uint place = channel < 4u ? row.places0[channel] : row.places1[channel - 4u];
    return map_table[NonUniformResourceIndex(place)].SampleBias(state, uv, bias);
#else
    return plain.SampleBias(state, uv, bias);
#endif
}

// The extension maps, numbered as EXTENSION_CHANNELS has them.
static const uint EXT_TRANSMISSION = 0u;
static const uint EXT_IRIDESCENCE_THICKNESS = 1u;
static const uint EXT_CLEARCOAT = 2u;
static const uint EXT_CLEARCOAT_ROUGHNESS = 3u;
static const uint EXT_THICKNESS = 4u;
static const uint EXT_ANISOTROPY = 5u;
static const uint EXT_SPECULAR = 6u;
static const uint EXT_SPECULAR_COLOR = 7u;
static const uint EXT_SHEEN_COLOR = 8u;
static const uint EXT_SHEEN_ROUGHNESS = 9u;
static const uint EXT_IRIDESCENCE = 10u;
static const uint EXT_CLEARCOAT_NORMAL = 11u;
static const uint EXT_DIFFUSE_TRANSMISSION_COLOR = 12u;
static const uint EXT_DIFFUSE_TRANSMISSION = 13u;
static const uint EXT_RETROREFLECTION = 14u;
static const uint EXT_MULTISCATTER_COLOR = 16u;
// The first extension channel among uv_for's channels.
static const uint FIRST_EXTENSION_CHANNEL = 6u;

// The layer of extension map `which` in `extension_maps`, or -1 where the material has none.
int ext_layer(uint which) {
    if (omitted(OMIT_EXTENSION_MAPS)) return -1;
    uint word = mapping.layers.x;
    if (which >= 12u) {
        word = mapping.layers.w;
    } else if (which >= 6u) {
        word = mapping.layers.y;
    }
    return int((word >> (5u * (which % 6u))) & 31u) - 1;
}

// The texel of extension map `which` at the draw's coordinates; white where the material has none.
float4 ext_texel(uint which, float2 uv0, float2 uv1) {
    int layer = ext_layer(which);
    if (layer < 0) return float4(1.0);
    return extension_maps.SampleBias(extension_sampler, float3(uv_for(FIRST_EXTENSION_CHANNEL + which, uv0, uv1), float(layer)),
                                     frame.target_size.z);
}

#endif
