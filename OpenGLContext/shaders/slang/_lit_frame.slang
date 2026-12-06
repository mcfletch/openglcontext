// What every part of the lit surface's module reads (pbr_lit.slang): the pipeline's constants, the frame, object, mapping,
// state, shadow and environment bindings, and the matrix arithmetic over them.  The host packs these structs in
// passes/webgpuscene.py, webgpumaterial.py, webgpustate.py, webgpushadow.py, webgpuzones.py and webgpumirrors.py.
#ifndef OGLC_LIT_FRAME
#define OGLC_LIT_FRAME
#include "_frame.slang"

// What a draw's fragment stage reads of its state (webgpustate.shader_features), set for each pipeline from the draws it serves: a
// state read, the clip planes, the zones, the mirror, the water's wave and the octahedral impostor's card.  A bit that is clear compiles its code out of the stage.
[[vk::constant_id(0)]] const uint FEATURES = 15u;
static const uint FEATURE_STATE = 1u;
static const uint FEATURE_PLANES = 2u;
static const uint FEATURE_ZONES = 4u;
static const uint FEATURE_MIRRORS = 8u;
static const uint FEATURE_WAVES = 16u;
static const uint FEATURE_CARDS = 32u;

// Set for the pipelines of the G-buffer pass (passes/webgpugbuffer.py): the fragment skips the lights, since the pass keeps only the
// environment's terms and the surface.  2 for one of a frame whose reflections are traced, which weighs the reflection of a
// surface lit by no environment as well.
[[vk::constant_id(1)]] const uint GBUFFER_ONLY = 0u;
// Set for a colour pass that writes the G-buffer as it shades (fragment_lit_gbuffer) in a frame whose reflections are traced: a surface
// lit by no environment is also given its reflection's weight, as GBUFFER_ONLY 2 does, with the lights kept.
[[vk::constant_id(3)]] const uint TRACED_TERMS = 0u;

static const float PI = 3.14159265358979;
static const float INV_PI = 0.31830988618379;

struct Object {
    float4x4 model_view;
    float4x4 normal_matrix;
    // rgb: base colour factor in linear light, a: opacity
    float4 base_color;
    // rgb: the emissive colour, w: the light map's strength
    float4 emissive;
    // x: metallic, y: roughness, z: the maps the draw samples, a bit each (1 base colour, 2 metallic-roughness,
    // 4 normal, 8 occlusion, 16 emissive, 32 light map), w: 1 with vertex colours
    float4 params;
    // x: 1 for an unlit surface, y: the occlusion strength, z: the normal scale, w: the alpha cut-off (0 for none)
    float4 flags;
    // x: the lights that do not light the draw, a bit each (X3D's light scope), y: the id a pick of lines or points
    // writes, z: 1 where the draw is outside the scope of an EnvironmentLight whose `global` is false
    float4 scope;
};

// A draw's LocalFog, ClipPlanes and baked light grid sample.
struct DrawState {
    // rgb: the fog colour of a LocalFog, w: its density (the reciprocal of its visibility range)
    float4 fog;
    // x: the LocalFog's mode plus one, 0 where the draw is fogged by the scene's Fog, y: 1 where its geometry has a FogCoordinate,
    // z: how many planes clip it, w: 1 where the grid lights it
    float4 flags;
    // the grid's light at the object's centre: arriving from every direction, arriving from the direction, and the direction to the light
    float4 grid_ambient;
    float4 grid_directional;
    float4 grid_direction;
    // the planes that clip the draw, in the object's own space: kept where a*x + b*y + c*z + d is zero or more
    float4 planes[8];
    // the water's wave (_wave_inc.glsl's uniforms): amplitude, wavelength, speed and the steepness of the ripple; the ripple's scale, the
    // flow in x and z, and the time.  A wavelength of 0 is a draw that is not water.
    float4 wave0;
    float4 wave1;
    // an octahedral impostor: x the views along a side of its atlas (0 for a draw that is not one), y 1 for the upper hemisphere only, z the inset of
    // a view's tile, half a texel of the atlas
    float4 card;
};

// What a mirror in a view reads its reflection through (reflectionplanner.Lookup).
struct MirrorState {
    // world space to the mirrored camera's clip space, before the crop
    float4x4 to_clip;
    // that camera's NDC to the atlas: xy scale, zw offset
    float4 tile;
    // the tile in atlas coordinates, half a texel in
    float4 bounds;
    // xyz: the mirror's plane normal in the world, w: widths of the mirror's view per unit of normal tilt
    float4 normal;
    // x: 1 to show the reflection in place of the shading, y: the share of the light the mirror reflects, z: the blurred
    // mip levels a rough mirror may read
    float4 flags;
};

// Where each map reads its texture coordinates, and the transforms (pbr.frag's channelCodes and
// uvTransformRows).  codes.x holds five bits for each channel in the order of the bits of Object.params.z: bits
// 0 and 1 the coordinate set, bits 2 to 4 the transform slot, 0 for none.  Slot k is rows 2k-2 and 2k-1,
// each (a, b, c) applied to (s, t, 1).
//
// The block also holds the draw's glass: x the transmission factor (0 for a draw that
// transmits nothing), y the index of refraction, z the volume's thickness in the draw's own
// units, w the dispersion; and the volume's attenuation colour with its distance in w (0 for
// no absorption).  Then come the material extensions (webgpumaterial.pack_extension).
struct Mapping {
    // five bits for each of 24 channels, six to a word, in the channel order of texturemapping.CHANNELS
    uint4 codes;
    float4 rows[8];
    float4 glass;
    float4 attenuation;
    // the layer of `extension_maps` each extension map is in, plus one, five bits a map: x the first
    // six maps, y the next six, w the rest, in the order of EXTENSION_CHANNELS; z: 1 where polygons are not drawn
    uint4 layers;
    // x: clearcoat factor, y: its roughness, z: its normal scale, w: retroreflection
    float4 coat;
    // rgb: sheen colour, w: its roughness
    float4 sheen;
    // rgb: specular colour, w: specular factor
    float4 specular;
    // x: factor, y: index of refraction of the film, z, w: the thickness range in nanometres
    float4 iridescence;
    // x, y: the cosine and sine of the direction's rotation, z: strength
    float4 anisotropy;
    // rgb: diffuse transmission colour, w: its factor
    float4 translucency;
    // x: the material's flag bits (pbrpass: 64 baked light, 128 X3D's Phong equation, 1024 colours as displayed),
    // y: X3D's ambientIntensity, z: its shininess, w: the winding of a draw of lines or points
    float4 x3d;
    // rgb: the hatch colour, w: the hatch style, 0 for none
    float4 hatch;
    // KHR_materials_volume_scatter: rgb the multiscatter colour, w the distance the light scatters over
    float4 scatter;
    // The texture layers (webgpulayers.plan_layers): x: how many layers the chain has, 0 for none
    uint4 layer_count;
    // each layer: x the kind (bits 0 and 1: 1 a 2D texture, 2 a cube map, 3 a 3D texture, 0 left out), the coordinate
    // (bits 2 to 4), the coordinate set (bit 5) and the generator (bits 6 to 9); y the colour mode (bits 0 to 4) and the
    // alpha mode (bits 5 to 9); z the source (bits 0 and 1) and the function (bits 2 and 3)
    uint4 layer_info[4];
    // each layer's transform: three rows applied to (s, t, r, q)
    float4 layer_rows[12];
    // each layer's generator parameters, eight a layer
    float4 layer_parameters[8];
    // the MultiTexture's colour and alpha, which a layer's source FACTOR reads
    float4 layer_factor;
    // the geometry's bounds in its own space, for a 3D texture with no coordinates
    float4 layer_box_low;
    float4 layer_box_size;
    // the generator that makes the geometry's first coordinate set (texgen.MODES, 0 for none) and its eight parameters
    uint4 layer_generator;
    float4 layer_generator_parameters[2];
};

[[vk::binding(0, 0)]] ConstantBuffer<Frame> frame;
// The frame's lights, every view's after the last's (webgpulights.py), and the tile lists of the views that have them.
[[vk::binding(4, 0)]] StructuredBuffer<Light> light_list;
[[vk::binding(5, 0)]] StructuredBuffer<uint> tile_lists;

// The side of a tile in pixels (webgpulights.TILE).  A view's tile lists start with a word for the first light of each tile and one past
// the last, counted from the view's first word, `light_info.y`, and the lights of each tile follow in turn.
static const uint TILE_SIZE = 32u;
static const uint NO_TILES = 0xFFFFFFFFu;

// The lights a fragment is shaded by: all of its view's in order, or the list of the tile it is in.
struct LightWalk {
    uint count;
    uint list;
};

LightWalk walk_lights(float2 pixel) {
    LightWalk walk;
    walk.list = NO_TILES;
    walk.count = uint(frame.display.w + 0.5);
    if (frame.light_info.y != NO_TILES) {
        uint2 tile = uint2(max(pixel - frame.area.xy, float2(0.0)) / float(TILE_SIZE));
        uint2 last = uint2(max(ceil(frame.area.zw / float(TILE_SIZE)), float2(1.0))) - uint2(1u);
        tile = min(tile, last);
        uint at = frame.light_info.y + tile.y * frame.light_info.z + tile.x;
        uint start = tile_lists[at];
        walk.list = frame.light_info.y + start;
        walk.count = tile_lists[at + 1u] - start;
    }
    return walk;
}

// The index among the view's lights of the `k`th light of the walk.
uint walk_index(LightWalk walk, uint k) {
    if (walk.list == NO_TILES) return k;
    return tile_lists[walk.list + k];
}

Light view_light(uint index) {
    return light_list[frame.light_info.x + index];
}

// Whether the draw's light scope leaves light `index` off it: the scope is a bit for each of the first 16 lights (webgpulights.SCOPED_LIGHTS),
// the bits above them being the texture projectors'.
bool scoped_out(uint lights_off, uint index) {
    return index < 16u && (lights_off & (1u << index)) != 0u;
}
[[vk::binding(0, 1)]] ConstantBuffer<Object> object;
[[vk::binding(1, 1)]] ConstantBuffer<Mapping> mapping;
[[vk::binding(2, 1)]] Texture2D<float4> base_texture;
[[vk::binding(3, 1)]] Texture2D<float4> metallic_roughness_texture;
[[vk::binding(4, 1)]] Texture2D<float4> normal_texture;
[[vk::binding(5, 1)]] Texture2D<float4> occlusion_texture;
[[vk::binding(6, 1)]] Texture2D<float4> emissive_texture;
[[vk::binding(7, 1)]] Texture2D<float4> light_texture;
[[vk::binding(8, 1)]] SamplerState base_sampler;
[[vk::binding(9, 1)]] SamplerState metallic_roughness_sampler;
[[vk::binding(10, 1)]] SamplerState normal_sampler;
[[vk::binding(11, 1)]] SamplerState occlusion_sampler;
[[vk::binding(12, 1)]] SamplerState emissive_sampler;
[[vk::binding(13, 1)]] SamplerState light_sampler;
// An instanced draw has no object block of its own: its surfaces are the records of this table, one for
// each instance, read at the instance's index (the draw's first instance plus the instance's place in it).
[[vk::binding(14, 1)]] StructuredBuffer<Object> instances;
// A shadow caster drawn instanced: its model-view in the light's view and, in the first float of `joint`, the first joint of its range of the
// palette plus one (0 where it is not posed), one record for each instance (webgpuscene.caster_views).
struct CasterView {
    float4x4 view;
    float4 joint;
};
[[vk::binding(15, 1)]] StructuredBuffer<CasterView> caster_views;
// The extension maps, a layer each (Mapping.layers), and the sampler that reads them.
[[vk::binding(16, 1)]] Texture2DArray<float4> extension_maps;
[[vk::binding(17, 1)]] SamplerState extension_sampler;
// The triangles of a mesh drawn as lines or points (vertex_wire_lines, vertex_wire_points): its vertices, VERTEX_FLOATS
// floats each, and its corner indices.
[[vk::binding(18, 1)]] StructuredBuffer<float> wire_vertices;
[[vk::binding(19, 1)]] StructuredBuffer<uint> wire_indices;
// The joints and weights of each vertex of a skinned mesh drawn as lines or points, 8 floats each (webgpuskin.skin_vertex_data).
[[vk::binding(35, 1)]] StructuredBuffer<float> wire_skin;
// The joint matrices of every skinned mesh (webgpuskin.py).
[[vk::binding(30, 1)]] StructuredBuffer<float4x4> joint_palette;
// What a few draws have that the rest do not (webgpustate.py): the table of states `Object.scope.y` indexes; the state at 0 is the
// zero one, which a draw with none reads.
[[vk::binding(31, 1)]] StructuredBuffer<DrawState> draw_states;
// The zones that reach a draw (webgpuzones.py), up to 4 layers, which `DrawState.grid_direction.w` indexes; index 0 is none.
[[vk::binding(32, 1)]] StructuredBuffer<ZoneState> zone_states;
// The mirror a draw reads (webgpumirrors.py), which `DrawState.grid_ambient.w` indexes; index 0 is none.
[[vk::binding(33, 1)]] StructuredBuffer<MirrorState> mirror_states;
#if TABLE
// With TABLE 1 (Vulkan: passes/webgpumaptable.py) the maps of a lit draw are textures of one table, and each draw
// reads the places of its six maps from the row of `table_materials` that `Object.scope.y` names.  Draws that differ only
// in their maps are then one multi-draw.  The table is the last bind group of the pipeline: after the rays' where they are traced.
#define MAP_TABLE_SIZE 2048
#if RAY_SHADOWS
#define MAP_TABLE_SET 5
#else
#define MAP_TABLE_SET 4
#endif
// The table's place of each map, in the order of Object.params.z's bits: x, y, z, w of places0 then x, y of places1.
struct TableMaterial {
    uint4 places0;
    uint4 places1;
};
[[vk::binding(0, MAP_TABLE_SET)]] Texture2D<float4> map_table[MAP_TABLE_SIZE];
[[vk::binding(1, MAP_TABLE_SET)]] StructuredBuffer<TableMaterial> table_materials;
#endif
#if LAYERS
// The textures of the chain: each 2D layer reads the texture of its own place with the sampler of that place, the first cube
// map layer reads layer_cube and the first 3D layer layer_volume, each with the sampler of its own place.
[[vk::binding(20, 1)]] Texture2D<float4> layer_texture0;
[[vk::binding(21, 1)]] Texture2D<float4> layer_texture1;
[[vk::binding(22, 1)]] Texture2D<float4> layer_texture2;
[[vk::binding(23, 1)]] Texture2D<float4> layer_texture3;
[[vk::binding(24, 1)]] SamplerState layer_sampler0;
[[vk::binding(25, 1)]] SamplerState layer_sampler1;
[[vk::binding(26, 1)]] SamplerState layer_sampler2;
[[vk::binding(27, 1)]] SamplerState layer_sampler3;
[[vk::binding(28, 1)]] TextureCubeArray<float4> layer_cube;
[[vk::binding(29, 1)]] Texture3D<float4> layer_volume;
#endif

// The shadow maps (webgpushadow.pack_shadows): a layer of the depth array for each
// spot light and each cascade of a directional one, and what reads them.
struct Shadows {
    // x: the lights with a map, y: the normal offset in world units, z: one texel in uv, w: 1 for soft shadows
    float4 params;
    // each slot: x: the light's index, y: 0 spot, 1 directional or 2 point, z: intensity, w: cascades
    float4 info[4];
    // x, y: the eye depths between which a directional shadow fades to none (y 0 for no fade), z: the slot's first
    // layer, or its cube for a point light
    float4 fades[4];
    // the eye depth each cascade ends at
    float4 splits[4];
    // each layer: eye space to the light's clip space
    float4x4 matrices[16];
    // each layer: the bias terms of shadowmath.depth_bias_terms
    float4 biases[16];
    // each cube: the light's world position and its near plane
    float4 cube_centres[4];
    // each cube: the far plane, then the bias terms of its faces
    float4 cube_ranges[4];
};

[[vk::binding(0, 2)]] ConstantBuffer<Shadows> shadows;
[[vk::binding(1, 2)]] DepthTexture2DArray shadow_maps;
[[vk::binding(2, 2)]] SamplerComparisonState shadow_sampler;
// The faces of the point lights' cubes, six layers to a cube.
[[vk::binding(3, 2)]] DepthTextureCubeArray shadow_cubes;

// The environment probe (webgpuibl.py): the irradiance over pi, the specular map with a mip level for each of
// 5 roughnesses, and the split-sum scale and bias at (view cosine, roughness).
[[vk::binding(0, 3)]] TextureCubeArray<float4> irradiance_map;
[[vk::binding(1, 3)]] TextureCubeArray<float4> prefilter_map;
[[vk::binding(2, 3)]] Texture2D<float4> brdf_table;
[[vk::binding(3, 3)]] SamplerState environment_sampler;
// The opaque picture of the frame with a mip chain, which a transmissive draw reads (a stand-in of one texel elsewhere).
[[vk::binding(4, 3)]] Texture2D<float4> backdrop_map;
// The pictures of the texture projectors, a layer each.
[[vk::binding(5, 3)]] Texture2DArray<float4> projector_images;
// The light the scattering draws took in and their distance (webgpuscatter.py), and the offsets it is read at: for each of 55
// samples the angle, the radius and 1 over the probability, then the least radius in x.
[[vk::binding(6, 3)]] Texture2D<float4> scatter_buffer;
struct ScatterSamples {
    float4 taps[56];
};
[[vk::binding(7, 3)]] ConstantBuffer<ScatterSamples> scatter_samples;
// The atlas of planar reflections (webgpumirrors.py): the scene mirrored in each mirror's plane, in linear HDR, alpha 1 where there
// was something to mirror, a tile for each mirror view.  A one texel stand-in where the frame has none.
[[vk::binding(8, 3)]] Texture2D<float4> planar_atlas;

// The engine's matrices are row-vector and arrive as their transposes, so `mul(m, v)` is v * M in the engine's terms and the
// axes and the move of M are the columns of `m`.

// Where a model-view puts the origin.
float3 move_of(float4x4 m) {
    return float3(m[0].w, m[1].w, m[2].w);
}

// The mean length of the three axes of a model-view: the scale of a draw as one number.
float mean_scale(float4x4 m) {
    float3x3 axes = transpose((float3x3)m);
    return (length(axes[0]) + length(axes[1]) + length(axes[2])) / 3.0;
}

float3 to_world(float3 direction) {
    return normalize(mul(frame.eye_to_world, float4(direction, 0.0)).xyz);
}

#endif
