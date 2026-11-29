// The metallic/roughness surface of pbr.frag in WGSL, for a WebGPU context.
//
// What it computes: the glTF GGX/Smith/Schlick specular and Lambert diffuse
// over the engine's directional, point and spot lights in eye space, a flat
// ambient fill, emissive colour, the camera exposure, the tone curve and the
// sRGB encode, with a base colour factor, vertex colours and the base colour,
// metallic-roughness, normal, occlusion, emissive and light maps (each read
// through its own coordinate set and texture transform, pbr.frag's uvFor),
// the spot, directional and point shadow maps of _shadow_inc.glsl, the
// analytic sky of pbr.frag's iblMode 1 and the prefiltered probe of its iblMode 2, and the glTF
// material extensions: clearcoat, sheen, specular and index of refraction, iridescence, anisotropy,
// diffuse transmission, retroreflection, and the transmission and volume of glass.  The extension
// factors are in the `Mapping` block and their maps are the layers of one array texture.
// A document's Material is lit by X3D's Phong equation (phong_light), with the Gouraud, flat and Phong
// shadings, light scope, FillProperties hatches and, for the point and wireframe shadings, vertex
// entry points that read the mesh as storage (vertex_wire_lines, vertex_wire_points).
// X3D's MultiTexture, a cube map or a 3D texture as a stage chain (texture_layered, _layers_inc.glsl), the texture
// projectors (projected_color, _projectors_inc.glsl), specular-glossiness materials (flag bit 512) and the subsurface light of
// KHR_materials_volume_scatter (subsurface_light, which reads the scatter buffer the fragment_scatter entry points fill).
// brdf_terms.wgsl follows this file in the module.
//
// Matrices arrive as the engine keeps them, row-vector, and are read by WGSL as
// the column-vector matrices that are their transposes: `m * v` is v * M.

// What a draw's fragment stage reads of its state (webgpustate.shader_features), set for each pipeline from the draws it serves: a
// state read, the clip planes, the zones, the mirror, the water's wave and the octahedral impostor's card.  A bit that is clear compiles its code out of the stage.
override FEATURES: u32 = 15u;
const FEATURE_STATE: u32 = 1u;
const FEATURE_PLANES: u32 = 2u;
const FEATURE_ZONES: u32 = 4u;
const FEATURE_MIRRORS: u32 = 8u;
const FEATURE_WAVES: u32 = 16u;
const FEATURE_CARDS: u32 = 32u;

// Set for the pipelines of the G-buffer pass (passes/webgpugbuffer.py): the fragment skips the lights, since the pass keeps only the
// environment's terms and the surface.
override GBUFFER_ONLY: u32 = 0u;

const MAX_LIGHTS: u32 = 8u;
const PI: f32 = 3.14159265358979;
const INV_PI: f32 = 0.31830988618379;

struct Light {
    // x: 0 off, 1 directional, 2 point, 3 spot. y: intensity. z: radius (0 for none). w: attenuation floor.
    kind: vec4<f32>,
    // rgb: the colour, w: X3D's ambientIntensity
    color: vec4<f32>,
    position: vec4<f32>,
    direction: vec4<f32>,
    // constant, linear, quadratic, range (0 for none)
    attenuation: vec4<f32>,
    // beam width, cut-off angle (radians)
    spot: vec4<f32>,
}

struct Frame {
    projection: mat4x4<f32>,
    // rgb: the flat ambient fill, w: 1 for a document, whose displayed colours are tone-mapped
    ambient: vec4<f32>,
    // x: exposure, y: tone curve code, z: 1 where colours are lit in linear light, w: lights in use
    display: vec4<f32>,
    // rgb: the fog colour, w: its density (the reciprocal of the visibility range)
    fog: vec4<f32>,
    // x: the fog mode: 0 none, 1 aerial, 2 linear, 3 exponential, yz: the target's size in pixels,
    // w: 1 where the frame is drawn as linear HDR for the bloom composite to tone-map
    extras: vec4<f32>,
    // x: the environment light, 0 off, 1 the analytic sky or 2 the prefiltered probe, y: its intensity,
    // z: the studio fill of a non-metal, w: the highest mip level of the probe's specular map
    ibl: vec4<f32>,
    // eye space to world space, which the sky is in
    eye_to_world: mat4x4<f32>,
    // x: 1 where every face is lit with its own normal, y: 1 where colours X3D gives as displayed are lit in linear
    // light, z: 1 where a document's Material is lit without its textures and the result multiplied by its main texture
    x3d: vec4<f32>,
    lights: array<Light, 8>,
    // The texture projectors: world space to each one's clip space; the colour with its intensity in w; the place with
    // 1 in w for a perspective; the direction with the bounds in w (bit 0 near, bit 1 far); x of the count: how many cast
    projector_matrices: array<mat4x4<f32>, 4>,
    projector_colors: array<vec4<f32>, 4>,
    projector_places: array<vec4<f32>, 4>,
    projector_aims: array<vec4<f32>, 4>,
    projector_count: vec4<u32>,
    // The rectangle this view or layer is drawn into, in pixels of the target from its top left (x, y, width, height), and
    // the target's size in xy and the level-of-detail bias of the material maps in z
    area: vec4<f32>,
    target_size: vec4<f32>,
    // the colour a view is cleared to (ViewStyle.background), which `fill_fragment` draws over the view's area
    fill: vec4<f32>,
}

struct Object {
    model_view: mat4x4<f32>,
    normal_matrix: mat4x4<f32>,
    // rgb: base colour factor in linear light, a: opacity
    base_color: vec4<f32>,
    emissive: vec4<f32>,
    // x: metallic, y: roughness, z: the maps the draw samples, a bit each (1 base colour, 2 metallic-roughness,
    // 4 normal, 8 occlusion, 16 emissive, 32 light map), w: 1 with vertex colours
    params: vec4<f32>,
    // x: 1 for an unlit surface, y: the occlusion strength, z: the normal scale, w: the alpha cut-off (0 for none)
    flags: vec4<f32>,
    // x: the lights that do not light the draw, a bit each (X3D's light scope), y: the id a pick of lines or points
    // writes, z: 1 where the draw is outside the scope of an EnvironmentLight whose `global` is false
    scope: vec4<f32>,
}
// emissive.w is the light map's strength.

// A draw's LocalFog, ClipPlanes and baked light grid sample.
struct DrawState {
    // rgb: the fog colour of a LocalFog, w: its density (the reciprocal of its visibility range)
    fog: vec4<f32>,
    // x: the LocalFog's mode plus one, 0 where the draw is fogged by the scene's Fog, y: 1 where its geometry has a FogCoordinate,
    // z: how many planes clip it, w: 1 where the grid lights it
    flags: vec4<f32>,
    // the grid's light at the object's centre: arriving from every direction, arriving from the direction, and the direction to the light
    grid_ambient: vec4<f32>,
    grid_directional: vec4<f32>,
    grid_direction: vec4<f32>,
    // the planes that clip the draw, in the object's own space: kept where a*x + b*y + c*z + d is zero or more
    planes: array<vec4<f32>, 8>,
    // the water's wave (_wave_inc.glsl's uniforms): amplitude, wavelength, speed and the steepness of the ripple; the ripple's scale, the
    // flow in x and z, and the time.  A wavelength of 0 is a draw that is not water.
    wave0: vec4<f32>,
    wave1: vec4<f32>,
    // an octahedral impostor: x the views along a side of its atlas (0 for a draw that is not one), y 1 for the upper hemisphere only, z the inset of
    // a view's tile, half a texel of the atlas
    card: vec4<f32>,
}

// What a mirror in a view reads its reflection through (reflectionplanner.Lookup).
struct MirrorState {
    // world space to the mirrored camera's clip space, before the crop
    matrix: mat4x4<f32>,
    // that camera's NDC to the atlas: xy scale, zw offset
    tile: vec4<f32>,
    // the tile in atlas coordinates, half a texel in
    bounds: vec4<f32>,
    // xyz: the mirror's plane normal in the world, w: widths of the mirror's view per unit of normal tilt
    normal: vec4<f32>,
    // x: 1 to show the reflection in place of the shading, y: the share of the light the mirror reflects, z: the blurred
    // mip levels a rough mirror may read
    flags: vec4<f32>,
}

// The environment layers of the zones that reach a draw (_zone_inc.glsl's uniforms), bottom first.
struct ZoneState {
    // x: how many layers are in use
    count: vec4<f32>,
    // each layer's shape: 0 where the object is wholly inside, so the layer is a constant, 1 box, 2 sphere, 3 ellipsoid, 4 capsule, 5 cylinder
    kinds: vec4<f32>,
    // world space to the shape's own frame
    to_local: array<mat4x4<f32>, 4>,
    // the shape's dimensions, by kind
    shape: array<vec4<f32>, 4>,
    // each layer's intensity, blend in metres and probe layer (-1 the scene's, -2 none)
    light: array<vec4<f32>, 4>,
}

// Where each map reads its texture coordinates, and the transforms (pbr.frag's channelCodes and
// uvTransformRows).  codes.x holds five bits for each channel in the order of the bits above: bits
// 0 and 1 the coordinate set, bits 2 to 4 the transform slot, 0 for none.  Slot k is rows 2k-2 and 2k-1,
// each (a, b, c) applied to (s, t, 1).
//
// The block also holds the draw's glass: x the transmission factor (0 for a draw that
// transmits nothing), y the index of refraction, z the volume's thickness in the draw's own
// units, w the dispersion; and the volume's attenuation colour with its distance in w (0 for
// no absorption).  Then come the material extensions (webgpumaterial.pack_extension).
struct Mapping {
    // five bits for each of 24 channels, six to a word, in the channel order of texturemapping.CHANNELS
    codes: vec4<u32>,
    rows: array<vec4<f32>, 8>,
    glass: vec4<f32>,
    attenuation: vec4<f32>,
    // the layer of `extension_maps` each extension map is in, plus one, five bits a map: x the first
    // six maps, y the next six, w the rest, in the order of EXTENSION_CHANNELS; z: 1 where polygons are not drawn
    layers: vec4<u32>,
    // x: clearcoat factor, y: its roughness, z: its normal scale, w: retroreflection
    coat: vec4<f32>,
    // rgb: sheen colour, w: its roughness
    sheen: vec4<f32>,
    // rgb: specular colour, w: specular factor
    specular: vec4<f32>,
    // x: factor, y: index of refraction of the film, z, w: the thickness range in nanometres
    iridescence: vec4<f32>,
    // x, y: the cosine and sine of the direction's rotation, z: strength
    anisotropy: vec4<f32>,
    // rgb: diffuse transmission colour, w: its factor
    translucency: vec4<f32>,
    // x: the material's flag bits (pbrpass: 64 baked light, 128 X3D's Phong equation, 1024 colours as displayed),
    // y: X3D's ambientIntensity, z: its shininess, w: the winding of a draw of lines or points
    x3d: vec4<f32>,
    // rgb: the hatch colour, w: the hatch style, 0 for none
    hatch: vec4<f32>,
    // KHR_materials_volume_scatter: rgb the multiscatter colour, w the distance the light scatters over
    scatter: vec4<f32>,
    // The texture layers (webgpulayers.plan_layers): x: how many layers the chain has, 0 for none
    layer_count: vec4<u32>,
    // each layer: x the kind (bits 0 and 1: 1 a 2D texture, 2 a cube map, 3 a 3D texture, 0 left out), the coordinate
    // (bits 2 to 4), the coordinate set (bit 5) and the generator (bits 6 to 9); y the colour mode (bits 0 to 4) and the
    // alpha mode (bits 5 to 9); z the source (bits 0 and 1) and the function (bits 2 and 3)
    layer_info: array<vec4<u32>, 4>,
    // each layer's transform: three rows applied to (s, t, r, q)
    layer_rows: array<vec4<f32>, 12>,
    // each layer's generator parameters, eight a layer
    layer_parameters: array<vec4<f32>, 8>,
    // the MultiTexture's colour and alpha, which a layer's source FACTOR reads
    layer_factor: vec4<f32>,
    // the geometry's bounds in its own space, for a 3D texture with no coordinates
    layer_box_low: vec4<f32>,
    layer_box_size: vec4<f32>,
    // the generator that makes the geometry's first coordinate set (texgen.MODES, 0 for none) and its eight parameters
    layer_generator: vec4<u32>,
    layer_generator_parameters: array<vec4<f32>, 2>,
}

@group(0) @binding(0) var<uniform> frame: Frame;
@group(1) @binding(0) var<uniform> object: Object;
@group(1) @binding(1) var<uniform> mapping: Mapping;
@group(1) @binding(2) var base_texture: texture_2d<f32>;
@group(1) @binding(3) var metallic_roughness_texture: texture_2d<f32>;
@group(1) @binding(4) var normal_texture: texture_2d<f32>;
@group(1) @binding(5) var occlusion_texture: texture_2d<f32>;
@group(1) @binding(6) var emissive_texture: texture_2d<f32>;
@group(1) @binding(7) var light_texture: texture_2d<f32>;
@group(1) @binding(8) var base_sampler: sampler;
@group(1) @binding(9) var metallic_roughness_sampler: sampler;
@group(1) @binding(10) var normal_sampler: sampler;
@group(1) @binding(11) var occlusion_sampler: sampler;
@group(1) @binding(12) var emissive_sampler: sampler;
@group(1) @binding(13) var light_sampler: sampler;
// An instanced draw has no object block of its own: its surfaces are the records of this table, one for
// each instance, read at the instance's index (the draw's first instance plus the instance's place in it).
@group(1) @binding(14) var<storage, read> instances: array<Object>;
// A shadow caster drawn instanced: its model-view in the light's view and, in the first float of `joint`, the first joint of its range of the
// palette plus one (0 where it is not posed), one record for each instance (webgpuscene.caster_views).
struct CasterView {
    view: mat4x4<f32>,
    joint: vec4<f32>,
}
@group(1) @binding(15) var<storage, read> caster_views: array<CasterView>;
// The extension maps, a layer each (Mapping.layers), and the sampler that reads them.
@group(1) @binding(16) var extension_maps: texture_2d_array<f32>;
@group(1) @binding(17) var extension_sampler: sampler;
// The triangles of a mesh drawn as lines or points (vertex_wire_lines, vertex_wire_points): its vertices, VERTEX_FLOATS
// floats each, and its corner indices.
@group(1) @binding(18) var<storage, read> wire_vertices: array<f32>;
@group(1) @binding(19) var<storage, read> wire_indices: array<u32>;
// The joints and weights of each vertex of a skinned mesh drawn as lines or points, 8 floats each (webgpuskin.skin_vertex_data).
@group(1) @binding(35) var<storage, read> wire_skin: array<f32>;
// The joint matrices of every skinned mesh (webgpuskin.py), the column-vector transposes of the engine's row-vector matrices.
@group(1) @binding(30) var<storage, read> joint_palette: array<mat4x4<f32>>;
// What a few draws have that the rest do not (webgpustate.py): the table of states `Object.scope.y` indexes; the state at 0 is the
// zero one, which a draw with none reads.
@group(1) @binding(31) var<storage, read> draw_states: array<DrawState>;
// The zones that reach a draw (webgpuzones.py), up to 4 layers, which `DrawState.grid_direction.w` indexes; index 0 is none.
@group(1) @binding(32) var<storage, read> zone_states: array<ZoneState>;
// The mirror a draw reads (webgpumirrors.py), which `DrawState.grid_ambient.w` indexes; index 0 is none.
@group(1) @binding(33) var<storage, read> mirror_states: array<MirrorState>;
// #if LAYERS
// The textures of the chain: each 2D layer reads the texture of its own place with the sampler of that place, the first cube
// map layer reads layer_cube and the first 3D layer layer_volume, each with the sampler of its own place.
@group(1) @binding(20) var layer_texture0: texture_2d<f32>;
@group(1) @binding(21) var layer_texture1: texture_2d<f32>;
@group(1) @binding(22) var layer_texture2: texture_2d<f32>;
@group(1) @binding(23) var layer_texture3: texture_2d<f32>;
@group(1) @binding(24) var layer_sampler0: sampler;
@group(1) @binding(25) var layer_sampler1: sampler;
@group(1) @binding(26) var layer_sampler2: sampler;
@group(1) @binding(27) var layer_sampler3: sampler;
@group(1) @binding(28) var layer_cube: texture_cube_array<f32>;
@group(1) @binding(29) var layer_volume: texture_3d<f32>;
// #endif

// The shadow maps (webgpushadow.pack_shadows): a layer of the depth array for each
// spot light and each cascade of a directional one, and what reads them.
struct Shadows {
    // x: the lights with a map, y: the normal offset in world units, z: one texel in uv, w: 1 for soft shadows
    params: vec4<f32>,
    // each slot: x: the light's index, y: 0 spot, 1 directional or 2 point, z: intensity, w: cascades
    info: array<vec4<f32>, 4>,
    // x, y: the eye depths between which a directional shadow fades to none (y 0 for no fade), z: the slot's first
    // layer, or its cube for a point light
    fades: array<vec4<f32>, 4>,
    // the eye depth each cascade ends at
    splits: array<vec4<f32>, 4>,
    // each layer: eye space to the light's clip space
    matrices: array<mat4x4<f32>, 16>,
    // each layer: the bias terms of shadowmath.depth_bias_terms
    biases: array<vec4<f32>, 16>,
    // each cube: the light's world position and its near plane
    cube_centres: array<vec4<f32>, 4>,
    // each cube: the far plane, then the bias terms of its faces
    cube_ranges: array<vec4<f32>, 4>,
}

@group(2) @binding(0) var<uniform> shadows: Shadows;
@group(2) @binding(1) var shadow_maps: texture_depth_2d_array;
@group(2) @binding(2) var shadow_sampler: sampler_comparison;
// The faces of the point lights' cubes, six layers to a cube.
@group(2) @binding(3) var shadow_cubes: texture_depth_cube_array;

// The environment probe (webgpuibl.py): the irradiance over pi, the specular map with a mip level for each of
// 5 roughnesses, and the split-sum scale and bias at (view cosine, roughness).
@group(3) @binding(0) var irradiance_map: texture_cube_array<f32>;
@group(3) @binding(1) var prefilter_map: texture_cube_array<f32>;
@group(3) @binding(2) var brdf_table: texture_2d<f32>;
@group(3) @binding(3) var environment_sampler: sampler;
// The opaque picture of the frame with a mip chain, which a transmissive draw reads (a stand-in of one texel elsewhere).
@group(3) @binding(4) var backdrop_map: texture_2d<f32>;
// The pictures of the texture projectors, a layer each.
@group(3) @binding(5) var projector_images: texture_2d_array<f32>;
// The light the scattering draws took in and their distance (webgpuscatter.py), and the offsets it is read at: for each of 55
// samples the angle, the radius and 1 over the probability, then the least radius in x.
@group(3) @binding(6) var scatter_buffer: texture_2d<f32>;
@group(3) @binding(7) var<uniform> scatter_samples: array<vec4<f32>, 56>;
// The atlas of planar reflections (webgpumirrors.py): the scene mirrored in each mirror's plane, in linear HDR, alpha 1 where there
// was something to mirror, a tile for each mirror view.  A one texel stand-in where the frame has none.
@group(3) @binding(8) var planar_atlas: texture_2d<f32>;

struct VertexInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
}

// The second vertex buffer of a draw with a normal map or a second coordinate set.
struct MappedInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
    // xyz: the tangent, w: the handedness of the bitangent (0 for none)
    @location(4) tangent: vec4<f32>,
    @location(5) uv1: vec2<f32>,
    // a 3D texture's coordinates (s, t, r, q)
    @location(6) uv3: vec4<f32>,
    // the depth of a FogCoordinate at the vertex (0 for a mesh with none)
    @location(9) fog_depth: f32,
}

struct VertexOutput {
    // invariant: the G-buffer pass draws against the depth the colour pass wrote, which it matches only where the same vertices give the same depth
    @builtin(position) @invariant clip: vec4<f32>,
    @location(0) eye: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
    // xyz: the unit tangent in eye space, zero where the vertex has none, w: the handedness
    @location(4) tangent: vec4<f32>,
    @location(5) uv1: vec2<f32>,
    // the record of `instances` an instanced draw's fragments read (0 for a draw of one)
    @location(6) @interpolate(flat) instance: u32,
    @location(7) uv3: vec4<f32>,
    // the vertex's own position, which a ClipPlane's planes are in the space of, and a FogCoordinate's depth
    @location(8) local: vec3<f32>,
    @location(9) fog_depth: f32,
    // where on the water this is, in the plane its sheet was meshed in (0 for a draw that is not water)
    @location(10) surface: vec2<f32>,
    // the vertex's clip position in the frame before, which the motion pass's vertex entries write (zero in every other pass)
    @location(11) previous: vec4<f32>,
}

// The wave field of _wave_inc.glsl, three crossing trains read from the position in the sheet's own x and z: each train's turn from the
// style's heading, its share of the amplitude and how much longer its wavelength is.
const WAVE_TRAINS = array<vec3<f32>, 3>(vec3<f32>(0.0, 1.0, 1.0), vec3<f32>(0.62, 0.55, 0.61), vec3<f32>(-1.13, 0.34, 1.47));
const TWO_PI: f32 = 6.283185307179586;

fn wave_heading(flow: vec2<f32>) -> f32 {
    if (flow.x != 0.0 || flow.y != 0.0) { return atan2(flow.y, flow.x); }
    return 0.0;
}

struct Waved {
    position: vec3<f32>,
    normal: vec3<f32>,
}

// A model-space position displaced by the wave and the normal re-derived from its slopes.
fn waved(position: vec3<f32>, normal: vec3<f32>, wave0: vec4<f32>, wave1: vec4<f32>) -> Waved {
    var out = Waved(position, normal);
    if (wave0.y <= 0.0) { return out; }
    let heading = wave_heading(wave1.yz);
    var height = 0.0;
    var slope = vec2<f32>(0.0);
    for (var i = 0u; i < 3u; i = i + 1u) {
        let angle = heading + WAVE_TRAINS[i].x;
        let amplitude = wave0.x * WAVE_TRAINS[i].y;
        let number = TWO_PI / max(wave0.y * WAVE_TRAINS[i].z, 1e-6);
        let along = position.x * cos(angle) + position.z * sin(angle);
        let phase = number * along - number * wave0.z * wave1.w;
        height = height + amplitude * sin(phase);
        let rate = amplitude * number * cos(phase);
        slope = slope + rate * vec2<f32>(cos(angle), sin(angle));
    }
    out.position.y = position.y + height;
    out.normal = normalize(vec3<f32>(-slope.x, 1.0, -slope.y));
    return out;
}

// The fine ripple of _wave_inc.glsl: six trains, each one's turn from the heading, its share of the steepness and its wavelength as a share of
// the style's ripple scale.
const RIPPLE_TRAINS = array<vec3<f32>, 6>(
    vec3<f32>(0.0, 1.0, 1.0), vec3<f32>(0.9, 0.8, 0.73), vec3<f32>(-0.7, 0.6, 0.53),
    vec3<f32>(2.1, 0.5, 1.37), vec3<f32>(-1.9, 0.45, 0.41), vec3<f32>(0.35, 0.35, 1.83));
const WAVE_GRAVITY: f32 = 9.81;
// The gusts the ripple's strength varies with: a turn from the heading and a length in multiples of the ripple scale.
const GUST_TRAINS = array<vec2<f32>, 2>(vec2<f32>(0.4, 23.0), vec2<f32>(-1.3, 37.0));
const GUST_CALM: f32 = 0.1;
const GUST_PEAK: f32 = 1.6;
const GUST_DRIFT: f32 = 0.6;
// A train fades out as its wavelength falls from this many pixels across to half as many.
const PIXELS_PER_WAVE: f32 = 4.0;

fn wave_gust(point: vec2<f32>, heading: f32, when: f32, scale: f32, speed: f32) -> f32 {
    let drift = speed * GUST_DRIFT * when;
    var total = 0.0;
    for (var i = 0u; i < 2u; i = i + 1u) {
        let angle = heading + GUST_TRAINS[i].x;
        let along = point.x * cos(angle) + point.y * sin(angle) - drift;
        total = total + sin(TWO_PI * along / (scale * GUST_TRAINS[i].y));
    }
    return GUST_CALM + (GUST_PEAK - GUST_CALM) * (0.5 + 0.25 * total);
}

// The ripple's slopes at a point of the sheet, ``footprint`` metres of surface to a pixel.
fn wave_ripple(surface: vec2<f32>, footprint: f32, wave0: vec4<f32>, wave1: vec4<f32>) -> vec2<f32> {
    if (wave0.y <= 0.0 || wave0.w <= 0.0) { return vec2<f32>(0.0); }
    let flow = wave1.yz;
    let flowing = flow.x != 0.0 || flow.y != 0.0;
    let moving = (wave0.x != 0.0 && wave0.z != 0.0) || flowing;
    var when = 0.0;
    if (moving) { when = wave1.w; }
    let drift = surface - flow * when;
    let heading = wave_heading(flow);
    let scale = max(wave1.x, 1e-6);
    let strength = wave0.w * wave_gust(drift, heading, when, scale, wave0.z);
    var slope = vec2<f32>(0.0);
    for (var i = 0u; i < 6u; i = i + 1u) {
        let wavelength = scale * RIPPLE_TRAINS[i].z;
        var shown = 1.0;
        if (footprint > 0.0) {
            shown = clamp((wavelength / footprint - PIXELS_PER_WAVE * 0.5) / (PIXELS_PER_WAVE * 0.5), 0.0, 1.0);
        }
        let angle = heading + RIPPLE_TRAINS[i].x;
        let number = TWO_PI / wavelength;
        let along = drift.x * cos(angle) + drift.y * sin(angle);
        let tilt = strength * RIPPLE_TRAINS[i].y * shown * cos(number * along - sqrt(WAVE_GRAVITY * number) * when);
        slope = slope + tilt * vec2<f32>(cos(angle), sin(angle));
    }
    return slope;
}

// Where on the unit square a direction's baked view lives (octahedral.direction_to_uv; pbr.vert's octahedralUV).
fn octahedral_uv(direction: vec3<f32>, hemi: bool) -> vec2<f32> {
    var d = normalize(direction);
    if (hemi) { d.y = abs(d.y); }
    d = d / (abs(d.x) + abs(d.y) + abs(d.z));
    var uv: vec2<f32>;
    if (hemi) {
        uv = vec2<f32>(d.x + d.z, d.z - d.x);
    } else if (d.y >= 0.0) {
        uv = d.xz;
    } else {
        uv = vec2<f32>((1.0 - abs(d.z)) * select(-1.0, 1.0, d.x >= 0.0), (1.0 - abs(d.x)) * select(-1.0, 1.0, d.z >= 0.0));
    }
    return clamp(uv * 0.5 + 0.5, vec2<f32>(0.0), vec2<f32>(1.0));
}

fn place(input_vertex: MappedInput, surface: Object, instance: u32) -> VertexOutput {
    var input = input_vertex;
    var out: VertexOutput;
    if ((FEATURES & FEATURE_WAVES) != 0u) {
        let state = u32(surface.scope.y + 0.5);
        let moved = waved(input.position, input.normal, draw_states[state].wave0, draw_states[state].wave1);
        input.position = moved.position;
        input.normal = moved.normal;
        out.surface = input.position.xz;
    }
    var placed = surface.model_view * vec4<f32>(input.position, 1.0);
    // Normalised here as pbr.vert does: vertices whose normals the matrix leaves of different lengths (a non-uniform
    // scale) then interpolate the same weights.
    let turned = (surface.normal_matrix * vec4<f32>(input.normal, 0.0)).xyz;
    let turned_length = length(turned);
    out.normal = select(turned, turned / turned_length, turned_length > 0.0);
    out.uv = input.uv;
    if ((FEATURES & FEATURE_CARDS) != 0u) {
        let card = draw_states[u32(surface.scope.y + 0.5)].card;
        if (card.x > 0.0) {
            // An octahedral impostor: the quad hangs off the object's origin, turned flat to the viewer and as large as the model it stands
            // for, showing the view of the atlas that matches the direction the object is looked at from, half a texel in from the tile's edge.
            let mv = surface.model_view;
            let origin = (mv * vec4<f32>(0.0, 0.0, 0.0, 1.0)).xyz;
            let scale = (length(mv[0].xyz) + length(mv[1].xyz) + length(mv[2].xyz)) / 3.0;
            let to_eye = transpose(mat3x3<f32>(mv[0].xyz, mv[1].xyz, mv[2].xyz)) * (-origin);
            let views = card.x;
            let cell = floor(min(octahedral_uv(to_eye, card.y > 0.5) * views, vec2<f32>(views - 0.001)));
            let side = 1.0 / views;
            placed = vec4<f32>(origin + vec3<f32>(input.position.xy * scale, 0.0), 1.0);
            out.normal = vec3<f32>(0.0, 0.0, 1.0);
            out.uv = cell * side + card.z + input.uv * (side - 2.0 * card.z);
        }
    }
    out.eye = placed.xyz;
    out.clip = frame.projection * placed;
    if (mapping.layer_generator.x > 0u) {
        // X3D's TextureCoordinateGenerator makes the first coordinate set from the vertex.
        out.uv = tex_gen_make(mapping.layer_generator.x, mapping.layer_generator_parameters[0],
                              mapping.layer_generator_parameters[1],
                              LocalFrame(input.position, input.normal, local_eye(surface)), placed.xyz,
                              normalize(out.normal)).xy;
    }
    out.color = input.color;
    // A tangent is a direction along the surface: it turns with the model-view, not the normal matrix.
    let tangent = (surface.model_view * vec4<f32>(input.tangent.xyz, 0.0)).xyz;
    let length_of = length(tangent);
    var unit = vec3<f32>(0.0);
    if (length_of > 0.0) { unit = tangent / length_of; }
    out.tangent = vec4<f32>(unit, input.tangent.w);
    out.uv1 = input.uv1;
    out.uv3 = input.uv3;
    out.instance = instance;
    out.local = input.position;
    out.fog_depth = input.fog_depth;
    return out;
}

// Puts the far depth over the area a pass draws into, where a layer clears the depth buffer.
@vertex
fn depth_reset_vertex(@builtin(vertex_index) index: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((index << 1u) & 2u), f32(index & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 1.0, 1.0);
}

// Clears the area a pass draws into to the frame's fill colour and the far depth, where a view is styled with a background colour.
@fragment
fn fill_fragment() -> @location(0) vec4<f32> {
    return frame.fill;
}

@vertex
fn vertex_main(input: VertexInput) -> VertexOutput {
    return place(MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0), vec4<f32>(0.0), 0.0),
                 object, 0u);
}

@vertex
fn vertex_mapped(input: MappedInput) -> VertexOutput {
    return place(input, object, 0u);
}

@vertex
fn vertex_instanced(input: VertexInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0), vec4<f32>(0.0), 0.0),
                 instances[instance], instance);
}

@vertex
fn vertex_instanced_mapped(input: MappedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(input, instances[instance], instance);
}

// A draw into the pick targets: the draw's index in the frame's pick table is its first instance, which
// the fragment writes as the id of the surface it is on, with the surface's window depth.  The fragment shades as a
// lit one does so that it discards where a lit one does (an alpha mask), and the colour is not kept.
@vertex
fn vertex_pick(input: VertexInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0), vec4<f32>(0.0), 0.0),
                 object, instance);
}

@vertex
fn vertex_pick_mapped(input: MappedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(input, object, instance);
}

// A skinned mesh's vertex: the mapped inputs, and the joints (as floats) and weights that pose it (webgpuskin.SKIN_LAYOUT).
struct SkinnedInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) uv: vec2<f32>,
    @location(3) color: vec4<f32>,
    @location(4) tangent: vec4<f32>,
    @location(5) uv1: vec2<f32>,
    @location(6) uv3: vec4<f32>,
    @location(9) fog_depth: f32,
    @location(7) joints: vec4<f32>,
    @location(8) weights: vec4<f32>,
}

// The blend of the four joints a vertex follows (_skinning_inc.glsl's applySkin).  The draw's first joint is
// `scope.w` less one; 0 there is a mesh with no pose, which keeps its rest pose.
fn skin_of(joints: vec4<f32>, weights: vec4<f32>, first: u32) -> mat4x4<f32> {
    return weights.x * joint_palette[first + u32(joints.x)] + weights.y * joint_palette[first + u32(joints.y)]
         + weights.z * joint_palette[first + u32(joints.z)] + weights.w * joint_palette[first + u32(joints.w)];
}

fn pose_of(input: SkinnedInput, surface: Object) -> MappedInput {
    var posed = MappedInput(input.position, input.normal, input.uv, input.color, input.tangent, input.uv1, input.uv3, input.fog_depth);
    if (surface.scope.w > 0.0) {
        let skin = skin_of(input.joints, input.weights, u32(surface.scope.w) - 1u);
        let rotation = mat3x3<f32>(skin[0].xyz, skin[1].xyz, skin[2].xyz);
        posed.position = (skin * vec4<f32>(input.position, 1.0)).xyz;
        posed.normal = normalize(rotation * input.normal);
        posed.tangent = vec4<f32>(rotation * input.tangent.xyz, input.tangent.w);
    }
    return posed;
}

@vertex
fn vertex_skinned(input: SkinnedInput) -> VertexOutput {
    return place(pose_of(input, object), object, 0u);
}

// A skinned shape that stands for placements (an InstancedShape): each instance's record is the shape's own block placed, with the shape's first joint.
@vertex
fn vertex_skinned_instanced(input: SkinnedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(pose_of(input, instances[instance]), instances[instance], instance);
}

@vertex
fn vertex_skinned_pick(input: SkinnedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    return place(pose_of(input, object), object, instance);
}

const VERTEX_FLOATS: u32 = 12u;

// Corner `corner` (0 to 2) of triangle `triangle` of the mesh in the storage buffers, placed as any vertex is.
fn wire_corner(triangle: u32, corner: u32) -> VertexOutput {
    let at = wire_indices[3u * triangle + corner] * VERTEX_FLOATS;
    let position = vec3<f32>(wire_vertices[at], wire_vertices[at + 1u], wire_vertices[at + 2u]);
    let normal = vec3<f32>(wire_vertices[at + 3u], wire_vertices[at + 4u], wire_vertices[at + 5u]);
    let uv = vec2<f32>(wire_vertices[at + 6u], wire_vertices[at + 7u]);
    let color = vec4<f32>(wire_vertices[at + 8u], wire_vertices[at + 9u], wire_vertices[at + 10u], wire_vertices[at + 11u]);
    return place(MappedInput(position, normal, uv, color, vec4<f32>(0.0), vec2<f32>(0.0), vec4<f32>(0.0), 0.0), object, 0u);
}

// Whether the triangle is one the draw's culling drops: the winding of the three corners as the eye sees them
// against the draw's (Mapping.x3d.w: 1 culls the back of a counterclockwise triangle, -1 of a clockwise one, 0 nothing).
fn wire_culled(triangle: u32) -> bool {
    let winding = mapping.x3d.w;
    if (winding == 0.0) { return false; }
    let a = (object.model_view * vec4<f32>(wire_position(triangle, 0u), 1.0)).xyz;
    let b = (object.model_view * vec4<f32>(wire_position(triangle, 1u), 1.0)).xyz;
    let c = (object.model_view * vec4<f32>(wire_position(triangle, 2u), 1.0)).xyz;
    return dot(cross(b - a, c - a), -a) * winding <= 0.0;
}

fn wire_position(triangle: u32, corner: u32) -> vec3<f32> {
    let at = wire_indices[3u * triangle + corner] * VERTEX_FLOATS;
    return vec3<f32>(wire_vertices[at], wire_vertices[at + 1u], wire_vertices[at + 2u]);
}

// A culled triangle's corners are all put beyond the far plane, so the primitive made of them is clipped away.
fn wire_vertex(triangle: u32, corner: u32) -> VertexOutput {
    var out = wire_corner(triangle, corner);
    if (wire_culled(triangle)) { out.clip = vec4<f32>(0.0, 0.0, 2.0, 1.0); }
    return out;
}

// The same for a skinned mesh: each corner is posed by the draw's range of the palette first, as ``pose_of`` poses a vertex, the winding of
// the posed corners decides the culling, and a draw with no pose yet (`scope.w` 0) keeps the rest pose.
fn wire_posed_position(triangle: u32, corner: u32) -> vec3<f32> {
    let vertex = wire_indices[3u * triangle + corner];
    let position = wire_position(triangle, corner);
    if (object.scope.w <= 0.0) { return position; }
    let at = 8u * vertex;
    let joints = vec4<f32>(wire_skin[at], wire_skin[at + 1u], wire_skin[at + 2u], wire_skin[at + 3u]);
    let weights = vec4<f32>(wire_skin[at + 4u], wire_skin[at + 5u], wire_skin[at + 6u], wire_skin[at + 7u]);
    return (skin_of(joints, weights, u32(object.scope.w) - 1u) * vec4<f32>(position, 1.0)).xyz;
}

fn wire_posed_vertex(triangle: u32, corner: u32) -> VertexOutput {
    let vertex = wire_indices[3u * triangle + corner];
    let at = vertex * VERTEX_FLOATS;
    let normal = vec3<f32>(wire_vertices[at + 3u], wire_vertices[at + 4u], wire_vertices[at + 5u]);
    let uv = vec2<f32>(wire_vertices[at + 6u], wire_vertices[at + 7u]);
    let color = vec4<f32>(wire_vertices[at + 8u], wire_vertices[at + 9u], wire_vertices[at + 10u], wire_vertices[at + 11u]);
    var turned = normal;
    if (object.scope.w > 0.0) {
        let first = 8u * vertex;
        let joints = vec4<f32>(wire_skin[first], wire_skin[first + 1u], wire_skin[first + 2u], wire_skin[first + 3u]);
        let weights = vec4<f32>(wire_skin[first + 4u], wire_skin[first + 5u], wire_skin[first + 6u], wire_skin[first + 7u]);
        let skin = skin_of(joints, weights, u32(object.scope.w) - 1u);
        turned = normalize(mat3x3<f32>(skin[0].xyz, skin[1].xyz, skin[2].xyz) * normal);
    }
    var out = place(MappedInput(wire_posed_position(triangle, corner), turned, uv, color, vec4<f32>(0.0), vec2<f32>(0.0), vec4<f32>(0.0), 0.0), object, 0u);
    let winding = mapping.x3d.w;
    if (winding != 0.0) {
        let a = (object.model_view * vec4<f32>(wire_posed_position(triangle, 0u), 1.0)).xyz;
        let b = (object.model_view * vec4<f32>(wire_posed_position(triangle, 1u), 1.0)).xyz;
        let c = (object.model_view * vec4<f32>(wire_posed_position(triangle, 2u), 1.0)).xyz;
        if (dot(cross(b - a, c - a), -a) * winding <= 0.0) { out.clip = vec4<f32>(0.0, 0.0, 2.0, 1.0); }
    }
    return out;
}

@vertex
fn vertex_wire_skinned_lines(@builtin(vertex_index) index: u32, @builtin(instance_index) triangle: u32) -> VertexOutput {
    let edge = index / 2u;
    return wire_posed_vertex(triangle, (edge + index % 2u) % 3u);
}

@vertex
fn vertex_wire_skinned_points(@builtin(vertex_index) index: u32, @builtin(instance_index) triangle: u32) -> VertexOutput {
    return wire_posed_vertex(triangle, index);
}

// Each instance is a triangle, drawn as its three edges: six vertices, the edge's two corners in turn.
@vertex
fn vertex_wire_lines(@builtin(vertex_index) index: u32, @builtin(instance_index) triangle: u32) -> VertexOutput {
    let edge = index / 2u;
    return wire_vertex(triangle, (edge + index % 2u) % 3u);
}

// Each instance is a triangle, drawn as its three corners.
@vertex
fn vertex_wire_points(@builtin(vertex_index) index: u32, @builtin(instance_index) triangle: u32) -> VertexOutput {
    return wire_vertex(triangle, index);
}

// The coordinates a map is read at: the channel's coordinate set, through its transform.
fn uv_for(channel: u32, uv0: vec2<f32>, uv1: vec2<f32>) -> vec2<f32> {
    let code = (mapping.codes[channel / 6u] >> (5u * (channel % 6u))) & 31u;
    var at = uv0;
    if ((code & 3u) == 1u) { at = uv1; }
    let slot = code >> 2u;
    if (slot > 0u) {
        let st = vec3<f32>(at, 1.0);
        at = vec2<f32>(dot(mapping.rows[2u * slot - 2u].xyz, st), dot(mapping.rows[2u * slot - 1u].xyz, st));
    }
    return at;
}

// The extension maps, numbered as EXTENSION_CHANNELS has them.
const EXT_TRANSMISSION: u32 = 0u;
const EXT_IRIDESCENCE_THICKNESS: u32 = 1u;
const EXT_CLEARCOAT: u32 = 2u;
const EXT_CLEARCOAT_ROUGHNESS: u32 = 3u;
const EXT_THICKNESS: u32 = 4u;
const EXT_ANISOTROPY: u32 = 5u;
const EXT_SPECULAR: u32 = 6u;
const EXT_SPECULAR_COLOR: u32 = 7u;
const EXT_SHEEN_COLOR: u32 = 8u;
const EXT_SHEEN_ROUGHNESS: u32 = 9u;
const EXT_IRIDESCENCE: u32 = 10u;
const EXT_CLEARCOAT_NORMAL: u32 = 11u;
const EXT_DIFFUSE_TRANSMISSION_COLOR: u32 = 12u;
const EXT_DIFFUSE_TRANSMISSION: u32 = 13u;
const EXT_RETROREFLECTION: u32 = 14u;
const EXT_MULTISCATTER_COLOR: u32 = 16u;
// The first extension channel among uv_for's channels.
const FIRST_EXTENSION_CHANNEL: u32 = 6u;

// The layer of extension map `which` in `extension_maps`, or -1 where the material has none.
fn ext_layer(which: u32) -> i32 {
    var word = mapping.layers.x;
    if (which >= 12u) {
        word = mapping.layers.w;
    } else if (which >= 6u) {
        word = mapping.layers.y;
    }
    return i32((word >> (5u * (which % 6u))) & 31u) - 1;
}

// The texel of extension map `which` at the draw's coordinates; white where the material has none.
fn ext_texel(which: u32, uv0: vec2<f32>, uv1: vec2<f32>) -> vec4<f32> {
    let layer = ext_layer(which);
    if (layer < 0) { return vec4<f32>(1.0); }
    return textureSampleBias(extension_maps, extension_sampler, uv_for(FIRST_EXTENSION_CHANNEL + which, uv0, uv1), layer, frame.target_size.z);
}

fn srgb_to_linear(c: vec3<f32>) -> vec3<f32> {
    let low = c / 12.92;
    let high = pow((c + vec3<f32>(0.055)) / 1.055, vec3<f32>(2.4));
    return select(high, low, c <= vec3<f32>(0.04045));
}

fn linear_to_srgb(value: vec3<f32>) -> vec3<f32> {
    let c = clamp(value, vec3<f32>(0.0), vec3<f32>(1.0));
    let low = c * 12.92;
    let high = 1.055 * pow(c, vec3<f32>(1.0 / 2.4)) - vec3<f32>(0.055);
    return select(high, low, c <= vec3<f32>(0.0031308));
}

fn tone_aces_narkowicz(x: vec3<f32>) -> vec3<f32> {
    let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), vec3<f32>(0.0), vec3<f32>(1.0));
}

// The columns of the matrices pbr.frag writes row by row, as WGSL reads them.
const ACES_INPUT = mat3x3<f32>(
    vec3<f32>(0.59719, 0.07600, 0.02840),
    vec3<f32>(0.35458, 0.90834, 0.13383),
    vec3<f32>(0.04823, 0.01566, 0.83777));
const ACES_OUTPUT = mat3x3<f32>(
    vec3<f32>(1.60475, -0.10208, -0.00327),
    vec3<f32>(-0.53108, 1.10813, -0.07276),
    vec3<f32>(-0.07367, -0.00605, 1.07602));

fn tone_aces_hill(x: vec3<f32>) -> vec3<f32> {
    let v = ACES_INPUT * x;
    let a = v * (v + vec3<f32>(0.0245786)) - vec3<f32>(0.000090537);
    let b = v * (0.983729 * v + vec3<f32>(0.4329510)) + vec3<f32>(0.238081);
    return clamp(ACES_OUTPUT * (a / b), vec3<f32>(0.0), vec3<f32>(1.0));
}

fn tone_khronos_neutral(input: vec3<f32>) -> vec3<f32> {
    let start = 0.8 - 0.04;
    let desaturation = 0.15;
    var color = input;
    let low = min(color.r, min(color.g, color.b));
    var offset = 0.04;
    if (low < 0.08) { offset = low - 6.25 * low * low; }
    color = color - vec3<f32>(offset);
    let peak = max(color.r, max(color.g, color.b));
    if (peak < start) { return color; }
    let d = 1.0 - start;
    let new_peak = 1.0 - d * d / (peak + d - start);
    color = color * (new_peak / peak);
    let g = 1.0 - 1.0 / (desaturation * (peak - new_peak) + 1.0);
    return mix(color, vec3<f32>(new_peak), g);
}

fn tone_curve(x: vec3<f32>) -> vec3<f32> {
    let code = i32(frame.display.y + 0.5);
    if (code == 1) { return tone_aces_narkowicz(x); }
    if (code == 2) { return tone_aces_hill(x); }
    if (code == 3) { return tone_aces_hill(x / 0.6); }
    if (code == 4) { return tone_khronos_neutral(x); }
    return x;
}

// The colour tone_curve takes to `y`, for y in [0, 1]: _tonemap_inc.glsl's untoneCurve.
const ACES_INPUT_INVERSE = mat3x3<f32>(
    vec3<f32>(1.764740972, -0.147027852, -0.036336830),
    vec3<f32>(-0.675777678, 1.160251512, -0.162436437),
    vec3<f32>(-0.088963294, -0.013223660, 1.198773267));
const ACES_OUTPUT_INVERSE = mat3x3<f32>(
    vec3<f32>(0.643038249, 0.059268690, 0.005961901),
    vec3<f32>(0.311186752, 0.931436487, 0.063929016),
    vec3<f32>(0.045775457, 0.009294916, 0.930118384));

fn untone_curve(shown: vec3<f32>) -> vec3<f32> {
    var y = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    let code = i32(frame.display.y + 0.5);
    if (code == 1) {
        let a = 2.51; let b = 0.03; let c = 2.43; let d = 0.59; let e = 0.14;
        y = min(y, vec3<f32>(1.0 - 1e-6));
        let qa = c * y - vec3<f32>(a);
        let qb = d * y - vec3<f32>(b);
        let qc = e * y;
        return (-qb - sqrt(max(qb * qb - 4.0 * qa * qc, vec3<f32>(0.0)))) / (2.0 * qa);
    }
    if (code == 2 || code == 3) {
        let f = clamp(ACES_OUTPUT_INVERSE * y, vec3<f32>(0.0), vec3<f32>(1.0));
        let qa = vec3<f32>(1.0) - 0.983729 * f;
        let qb = vec3<f32>(0.0245786) - 0.4329510 * f;
        let qc = -(vec3<f32>(0.000090537) + 0.238081 * f);
        let v = (-qb + sqrt(max(qb * qb - 4.0 * qa * qc, vec3<f32>(0.0)))) / (2.0 * qa);
        let x = ACES_INPUT_INVERSE * v;
        if (code == 3) { return x * 0.6; }
        return x;
    }
    if (code == 4) {
        y = min(y, vec3<f32>(1.0 - 1e-6));
        let start = 0.8 - 0.04;
        let new_peak = max(y.r, max(y.g, y.b));
        var color = y;
        if (new_peak >= start) {
            let d = 1.0 - start;
            let peak = d * d / (1.0 - new_peak) - d + start;
            let g = 1.0 - 1.0 / (0.15 * (peak - new_peak) + 1.0);
            color = (y - g * new_peak) / (1.0 - g) * (peak / new_peak);
        }
        let low = max(min(color.r, min(color.g, color.b)), 0.0);
        var original = low + 0.04;
        if (low < 0.04) { original = sqrt(low / 6.25); }
        return color + vec3<f32>(original - low);
    }
    return y;
}

// The HDR colour the bloom composite turns into `shown`, a display colour in [0, 1].
fn untoned(shown: vec3<f32>) -> vec3<f32> {
    var y = clamp(shown, vec3<f32>(0.0), vec3<f32>(1.0));
    if (frame.display.z > 0.5) { y = srgb_to_linear(y); }
    return untone_curve(y);
}

fn d_ggx(n_dot_h: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    return a2 / max(PI * d * d, 1e-7);
}

fn v_smith_ggx_correlated(n_dot_v: f32, n_dot_l: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let ggx_v = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);
    let ggx_l = n_dot_v * sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2);
    return 0.5 / max(ggx_v + ggx_l, 1e-5);
}

fn f_schlick(cos_theta: f32, f0: vec3<f32>, f90: f32) -> vec3<f32> {
    return f0 + (vec3<f32>(f90) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

fn spot_attenuation(light: Light, to_light: vec3<f32>) -> f32 {
    let spot_direction = normalize(light.direction.xyz);
    let cos_a = dot(-to_light, spot_direction);
    let cutoff = cos(light.spot.y);
    let beam = cos(light.spot.x);
    let t = clamp((cos_a - cutoff) / max(beam - cutoff, 1e-4), 0.0, 1.0);
    return t * t;
}

// The fog of the draw being shaded: a LocalFog's where the draw is in one (`local_fog_mode` is its mode plus one, 0 for none),
// else the scene's.  A FogCoordinate's depth is the share of the fog colour in place of the distance's (`vertex_fog_depth`).
var<private> local_fog_mode: f32 = 0.0;
var<private> local_fog: vec4<f32> = vec4<f32>(0.0);
var<private> has_fog_depth: bool = false;
var<private> vertex_fog_depth: f32 = 0.0;

fn fog_mode() -> i32 {
    if (local_fog_mode > 0.5) { return i32(local_fog_mode + 0.5) - 1; }
    return i32(frame.extras.x + 0.5);
}

fn fog_colour_density() -> vec4<f32> {
    if (local_fog_mode > 0.5) { return local_fog; }
    return frame.fog;
}

fn x3d_fogged(color: vec3<f32>, eye_distance: f32) -> vec3<f32> {
    let mode = fog_mode();
    let fog_state = fog_colour_density();
    let density = fog_state.w;
    if (mode <= 0 || density <= 0.0) { return color; }
    if (has_fog_depth) { return mix(color, fog_state.rgb, clamp(vertex_fog_depth, 0.0, 1.0)); }
    let reach = density * eye_distance;
    var fog: f32;
    if (mode == 1) {
        fog = 1.0 - exp(-reach);
    } else if (mode == 2) {
        fog = reach;
    } else {
        let clear = 1.0 - reach;
        fog = select(1.0, 1.0 - exp(-reach / max(clear, 1e-6)), clear > 0.0);
    }
    return mix(color, fog_state.rgb, clamp(fog, 0.0, 1.0));
}

// A colour as it is written out: fogged, through the tone curve where `toned`,
// and encoded to sRGB where the draw is lit in linear light, in the order pbr.frag's
// finished() has them.
fn finish(color_in: vec3<f32>, toned: bool, eye_distance: f32, draw_linear: bool) -> vec3<f32> {
    let mode = fog_mode();
    let hdr = frame.extras.w > 0.5;
    var color = color_in;
    if (mode == 1 || (mode > 1 && !draw_linear)) { color = x3d_fogged(color, eye_distance); }
    if (hdr && toned && draw_linear == (frame.display.z > 0.5) && mode <= 1) { return color; }   // the bloom composite tone-maps and encodes
    if (toned) { color = tone_curve(color); }
    if (draw_linear) { color = linear_to_srgb(color); } else { color = clamp(color, vec3<f32>(0.0), vec3<f32>(1.0)); }
    if (mode > 1 && draw_linear) { color = x3d_fogged(color, eye_distance); }
    if (hdr) { return untoned(color); }
    return color;
}

struct BackgroundOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) color: vec3<f32>,
}

// The sky is drawn at the far plane around the camera: `object.model_view` is the
// view with its move removed.
@vertex
fn background_vertex(@location(0) position: vec3<f32>, @location(1) color: vec3<f32>) -> BackgroundOutput {
    var out: BackgroundOutput;
    let clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.clip = vec4<f32>(clip.x, clip.y, clip.w, clip.w);
    out.color = color;
    return out;
}

// A colour X3D gives as displayed (a background, a line, a point): as it is in the
// engine's own scenes, and exposed and tone-mapped in a document (_displayed_inc.glsl).
fn displayed_x3d(color: vec3<f32>) -> vec3<f32> {
    let hdr = frame.extras.w > 0.5;
    if (frame.ambient.w > 0.5) {
        if (hdr) { return color * frame.display.x; }
        return clamp(tone_curve(color * frame.display.x), vec3<f32>(0.0), vec3<f32>(1.0));
    }
    if (hdr) { return untoned(color); }
    return color;
}

// A gradient sky is drawn at the opacity of its Background, which `object.base_color.a` holds.
@fragment
fn background_fragment(input: BackgroundOutput) -> @location(0) vec4<f32> {
    return vec4<f32>(displayed_x3d(input.color), object.base_color.a);
}

// A Background's image sides: a quad for each, its image's texture coordinates as X3D gives them,
// drawn at the far plane over the sky.  The base colour map is the side's image.
struct FaceOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
}

@vertex
fn face_vertex(@location(0) position: vec3<f32>, @location(1) uv: vec2<f32>) -> FaceOutput {
    var out: FaceOutput;
    let clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.clip = vec4<f32>(clip.x, clip.y, clip.w, clip.w);
    out.uv = uv;
    return out;
}

@fragment
fn face_fragment(input: FaceOutput) -> @location(0) vec4<f32> {
    let texel = textureSample(base_texture, base_sampler, input.uv);
    return vec4<f32>(displayed_x3d(texel.rgb), texel.a);
}

// An equirectangular panorama of linear radiance on a cube about the viewer: the cube's corners are
// the directions, which pbr.frag's dirToEquirect turns into the panorama's longitude and latitude.
// `object.params.x` is the exposure.
struct PanoramaOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) direction: vec3<f32>,
}

@vertex
fn panorama_vertex(@location(0) position: vec3<f32>) -> PanoramaOutput {
    var out: PanoramaOutput;
    let clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.clip = vec4<f32>(clip.x, clip.y, clip.w, clip.w);
    out.direction = position;
    return out;
}

const INV_TWO_PI: f32 = 0.1591549;

@fragment
fn panorama_fragment(input: PanoramaOutput) -> @location(0) vec4<f32> {
    let d = normalize(input.direction);
    let uv = vec2<f32>(atan2(d.z, d.x) * INV_TWO_PI + 0.5, acos(clamp(d.y, -1.0, 1.0)) * INV_PI);
    var color = textureSample(base_texture, base_sampler, uv).rgb * object.params.x;
    if (frame.extras.w <= 0.5) {
        color = tone_curve(color);
        if (frame.display.z > 0.5) { color = linear_to_srgb(color); } else { color = clamp(color, vec3<f32>(0.0), vec3<f32>(1.0)); }
    }
    return vec4<f32>(color, 1.0);
}

struct LineOutput {
    @builtin(position) clip: vec4<f32>,
    @location(0) color: vec3<f32>,
    @location(1) eye: vec3<f32>,
    // the vertex in the shape's own space, which the planes of a ClipPlane are in
    @location(2) local: vec3<f32>,
}

@vertex
fn line_vertex(@location(0) position: vec3<f32>, @location(1) color: vec3<f32>) -> LineOutput {
    var out: LineOutput;
    let placed = object.model_view * vec4<f32>(position, 1.0);
    out.clip = frame.projection * placed;
    out.color = color;
    out.eye = placed.xyz;
    out.local = position;
    return out;
}

const QUAD_CORNERS = array<vec2<f32>, 6>(
    vec2<f32>(-0.5, -0.5), vec2<f32>(0.5, -0.5), vec2<f32>(0.5, 0.5),
    vec2<f32>(-0.5, -0.5), vec2<f32>(0.5, 0.5), vec2<f32>(-0.5, 0.5));

// A point is a square of `size` pixels about its position, the size from
// _pointsize_inc.glsl: object.emissive holds the scale, minimum and maximum and
// object.params the attenuation.
@vertex
fn point_vertex(@builtin(vertex_index) corner: u32, @location(0) position: vec3<f32>,
                @location(1) color: vec3<f32>) -> LineOutput {
    var out: LineOutput;
    let placed = object.model_view * vec4<f32>(position, 1.0);
    var clip = frame.projection * placed;
    let distance = length(placed.xyz);
    let a = object.params.xyz;
    let divisor = a.x + a.y * distance + a.z * distance * distance;
    var size = object.emissive.z;
    if (divisor > 0.0) { size = object.emissive.x / divisor; }
    size = clamp(size, object.emissive.y, object.emissive.z);
    let offset = QUAD_CORNERS[corner] * size * 2.0 / frame.extras.yz;
    clip = vec4<f32>(clip.xy + offset * clip.w, clip.z, clip.w);
    out.clip = clip;
    out.color = color;
    out.eye = placed.xyz;
    out.local = position;
    return out;
}

// Lines and points: fogged, then displayed as X3D displays a given colour
// (vrml97_line.frag, vrml97_point.frag).
// A draw that carries a state (`object.scope.y`) is fogged by its LocalFog and cut by the planes of its ClipPlanes, as a lit surface is.
@fragment
fn line_fragment(input: LineOutput) -> @location(0) vec4<f32> {
    if ((FEATURES & FEATURE_STATE) != 0u) {
        let state = draw_states[u32(object.scope.y + 0.5)];
        if ((FEATURES & FEATURE_PLANES) != 0u) {
            let plane_count = u32(state.flags.z + 0.5);
            for (var plane = 0u; plane < plane_count; plane = plane + 1u) {
                if (dot(state.planes[plane], vec4<f32>(input.local, 1.0)) < 0.0) { discard; }
            }
        }
        local_fog_mode = state.flags.x;
        local_fog = state.fog;
    }
    return vec4<f32>(displayed_x3d(x3d_fogged(input.color, length(input.eye))), 1.0);
}

// --- The analytic sky: pbr.frag's envColor, envBRDFApprox and iblMode 1 ----------

// A neutral studio: bright above, dark below, so a metal reflects a bright-on-dark sky.
fn env_color(dir: vec3<f32>) -> vec3<f32> {
    let t = clamp(dir.y * 0.5 + 0.5, 0.0, 1.0);
    let sky = vec3<f32>(0.55, 0.56, 0.58);
    let horizon = vec3<f32>(0.32, 0.32, 0.33);
    let ground = vec3<f32>(0.03, 0.03, 0.03);
    var c = mix(horizon, sky, smoothstep(0.45, 1.0, t));
    c = mix(c, ground, smoothstep(0.45, 0.0, t));
    return c;
}

// Karis' approximation of the split-sum scale and bias.
fn env_brdf_approx(n_dot_v: f32, rough: f32) -> vec2<f32> {
    let c0 = vec4<f32>(-1.0, -0.0275, -0.572, 0.022);
    let c1 = vec4<f32>(1.0, 0.0425, 1.04, -0.04);
    let r = rough * c0 + c1;
    let a004 = min(r.x * r.x, exp2(-9.28 * n_dot_v)) * r.x + r.y;
    return vec2<f32>(-1.04, 1.04) * a004 + r.zw;
}

fn to_world(direction: vec3<f32>) -> vec3<f32> {
    return normalize((frame.eye_to_world * vec4<f32>(direction, 0.0)).xyz);
}

// --- Shadows: _shadow_inc.glsl -------------------------------------------------
// A map is drawn with its rows from the top, so its v is 1 - the GL v.

const PCSS_SEARCH_SCALE: f32 = 300.0;
const PCSS_PENUMBRA_SCALE: f32 = 3000.0;
const PCF_MAX_RADIUS_TEXELS: f32 = 12.0;
const SHADOW_LIGHT_SIZE: f32 = 0.02;

fn map_uv(p: vec3<f32>) -> vec2<f32> {
    return vec2<f32>(p.x, 1.0 - p.y);
}

fn depth_bias(layer: i32, depth: f32) -> f32 {
    let k = shadows.biases[layer].xyz;
    return k.x * (k.y - depth) + k.z;
}

// A kernel of 3 by 3 taps for a hard shadow and 5 by 5 for a soft one, each a
// hardware-filtered comparison.
fn pcf(uv: vec2<f32>, layer: i32, reference: f32, radius_texels: f32) -> f32 {
    let r = i32(clamp(ceil(radius_texels * 0.5), 1.0, 2.0));
    let spacing = radius_texels / f32(r);
    var sum = 0.0;
    var count = 0.0;
    for (var x = -r; x <= r; x = x + 1) {
        for (var y = -r; y <= r; y = y + 1) {
            let offset = vec2<f32>(f32(x), f32(y)) * spacing * shadows.params.z;
            sum = sum + textureSampleCompareLevel(shadow_maps, shadow_sampler, uv + offset, layer, reference);
            count = count + 1.0;
        }
    }
    return sum / count;
}

// #if BLOCKERS
// The mean depth of what is nearer the light than the receiver, or -1 where nothing is.
fn blocker_depth(uv: vec2<f32>, layer: i32, receiver: f32, bias: f32) -> f32 {
    let size = f32(textureDimensions(shadow_maps).x);
    let search = max(2.0, SHADOW_LIGHT_SIZE * PCSS_SEARCH_SCALE);
    var sum = 0.0;
    var count = 0.0;
    for (var x = -2; x <= 2; x = x + 1) {
        for (var y = -2; y <= 2; y = y + 1) {
            let at = uv + vec2<f32>(f32(x), f32(y)) * (search * 0.5) * shadows.params.z;
            let texel = clamp(vec2<i32>(floor(at * size)), vec2<i32>(0), vec2<i32>(i32(size) - 1));
            let d = textureLoad(shadow_maps, texel, layer, 0);
            if (d < receiver - bias) {
                sum = sum + d;
                count = count + 1.0;
            }
        }
    }
    if (count > 0.0) { return sum / count; }
    return -1.0;
}
// #endif

fn in_map(p: vec3<f32>) -> bool {
    return p.x >= 0.0 && p.x <= 1.0 && p.y >= 0.0 && p.y <= 1.0 && p.z <= 1.0;
}

fn light_clip(layer: i32, eye: vec3<f32>) -> vec3<f32> {
    let lc = shadows.matrices[layer] * vec4<f32>(eye, 1.0);
    if (lc.w <= 0.0) { return vec3<f32>(-1.0); }
    return (lc.xyz / lc.w) * 0.5 + 0.5;
}

fn spot_shadow(layer: i32, eye: vec3<f32>) -> f32 {
    let p = light_clip(layer, eye);
    if (!in_map(p)) { return 1.0; }
    let reference = p.z - depth_bias(layer, p.z);
    let uv = map_uv(p);
    if (shadows.params.w > 0.5) {
// #if BLOCKERS
        let blocker = blocker_depth(uv, layer, p.z, depth_bias(layer, p.z));
        if (blocker < 0.0) { return 1.0; }
        let penumbra = max(p.z - blocker, 0.0);
        let radius = clamp(3.0 + penumbra * SHADOW_LIGHT_SIZE * PCSS_PENUMBRA_SCALE, 3.0, PCF_MAX_RADIUS_TEXELS);
        return pcf(uv, layer, reference, radius);
// #else
        // A device that cannot read a depth texture texel by texel has no blocker search: the radius is the directional light's.
        return pcf(uv, layer, reference, 4.0);
// #endif
    }
    return pcf(uv, layer, reference, 2.0);
}

fn directional_shadow(slot: u32, eye: vec3<f32>, receiver: vec3<f32>) -> f32 {
    let cascades = i32(shadows.info[slot].w + 0.5);
    let first = i32(shadows.fades[slot].z + 0.5);
    var cascade = cascades - 1;
    let depth = -eye.z;
    for (var i = 0; i < cascades; i = i + 1) {
        if (depth <= shadows.splits[slot][i]) {
            cascade = i;
            break;
        }
    }
    let layer = first + cascade;
    let p = light_clip(layer, receiver);
    if (!in_map(p)) { return 1.0; }
    let reference = p.z - depth_bias(layer, p.z);
    var radius = 1.0;
    if (shadows.params.w > 0.5) { radius = 4.0; }
    var lit = pcf(map_uv(p), layer, reference, radius);
    let fade = shadows.fades[slot].xy;
    if (fade.y > 0.0) {
        lit = mix(lit, 1.0, smoothstep(fade.x, fade.y, depth));
    }
    return lit;
}

// A point light's shadow: the cube is read along the direction from the light to the receiver, at the depth
// a 90 degree projection over the cube's near and far planes gives that distance along its major axis.
fn cube_shadow(cube: u32, receiver: vec3<f32>) -> f32 {
    let centre = shadows.cube_centres[cube];
    let range = shadows.cube_ranges[cube];
    let world = (frame.eye_to_world * vec4<f32>(receiver, 1.0)).xyz;
    let direction = world - centre.xyz;
    let major = max(max(abs(direction.x), abs(direction.y)), abs(direction.z));
    if (major <= 0.0) { return 1.0; }
    let near = centre.w;
    let far = range.x;
    let ndc = (2.0 * far * near / major - (far + near)) / (near - far);
    let depth = 0.5 * ndc + 0.5;
    let reference = depth - (range.y * (range.z - depth) + range.w);
    if (reference < 0.0) { return 1.0; }
    return textureSampleCompareLevel(shadow_cubes, shadow_sampler, direction, i32(cube), reference);
}

// How much of light `index` reaches the surface at `eye`: 1 where it casts no shadow.
fn shadow_factor(index: u32, eye: vec3<f32>, normal: vec3<f32>) -> f32 {
    let receiver = eye + normal * shadows.params.y;
    let slots = u32(shadows.params.x + 0.5);
    for (var s = 0u; s < slots; s = s + 1u) {
        if (u32(shadows.info[s].x + 0.5) != index) { continue; }
        var lit = 1.0;
        if (shadows.info[s].y < 0.5) {
            lit = spot_shadow(i32(shadows.fades[s].z + 0.5), receiver);
        } else if (shadows.info[s].y < 1.5) {
            lit = directional_shadow(s, eye, receiver);
        } else {
            lit = cube_shadow(u32(shadows.fades[s].z + 0.5), receiver);
        }
        return mix(1.0, lit, shadows.info[s].z);
    }
    return 1.0;
}

@vertex
fn shadow_vertex(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return frame.projection * object.model_view * vec4<f32>(position, 1.0);
}

@vertex
fn shadow_instanced_vertex(@location(0) position: vec3<f32>, @builtin(instance_index) instance: u32
                           ) -> @builtin(position) vec4<f32> {
    return frame.projection * caster_views[instance].view * vec4<f32>(position, 1.0);
}

// Instances of a skinned caster, each posed by its own range of the palette.
@vertex
fn shadow_skinned_instanced_vertex(@location(0) position: vec3<f32>, @location(7) joints: vec4<f32>, @location(8) weights: vec4<f32>,
                                   @builtin(instance_index) instance: u32) -> @builtin(position) vec4<f32> {
    let record = caster_views[instance];
    var posed = position;
    if (record.joint.x > 0.0) {
        posed = (skin_of(joints, weights, u32(record.joint.x) - 1u) * vec4<f32>(position, 1.0)).xyz;
    }
    return frame.projection * record.view * vec4<f32>(posed, 1.0);
}

// The position of a skinned caster in its pose.
fn posed_position(position: vec3<f32>, joints: vec4<f32>, weights: vec4<f32>) -> vec3<f32> {
    if (object.scope.w > 0.0) {
        return (skin_of(joints, weights, u32(object.scope.w) - 1u) * vec4<f32>(position, 1.0)).xyz;
    }
    return position;
}

// A skinned caster: its pose, placed in the light's view.
@vertex
fn shadow_skinned_vertex(@location(0) position: vec3<f32>, @location(7) joints: vec4<f32>, @location(8) weights: vec4<f32>
                         ) -> @builtin(position) vec4<f32> {
    return frame.projection * object.model_view * vec4<f32>(posed_position(position, joints, weights), 1.0);
}

// A caster that is water: displaced by the wave of its state, placed in the light's view.
@vertex
fn shadow_waved_vertex(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    let state = u32(object.scope.y + 0.5);
    let moved = waved(position, vec3<f32>(0.0, 1.0, 0.0), draw_states[state].wave0, draw_states[state].wave1);
    return frame.projection * object.model_view * vec4<f32>(moved.position, 1.0);
}

// A caster that ClipPlanes clip: the vertex's own position goes to the fragment, which discards beyond a plane.
struct ShadowClipped {
    @builtin(position) clip: vec4<f32>,
    @location(0) local: vec3<f32>,
}

@vertex
fn shadow_clipped_vertex(@location(0) position: vec3<f32>) -> ShadowClipped {
    var out: ShadowClipped;
    out.clip = frame.projection * object.model_view * vec4<f32>(position, 1.0);
    out.local = position;
    return out;
}

@vertex
fn shadow_skinned_clipped_vertex(@location(0) position: vec3<f32>, @location(7) joints: vec4<f32>, @location(8) weights: vec4<f32>
                                 ) -> ShadowClipped {
    var out: ShadowClipped;
    let posed = posed_position(position, joints, weights);
    out.clip = frame.projection * object.model_view * vec4<f32>(posed, 1.0);
    out.local = posed;
    return out;
}

@fragment
fn shadow_clipped_fragment(input: ShadowClipped) {
    let state = draw_states[u32(object.scope.y + 0.5)];
    let plane_count = u32(state.flags.z + 0.5);
    for (var plane = 0u; plane < plane_count; plane = plane + 1u) {
        if (dot(state.planes[plane], vec4<f32>(input.local, 1.0)) < 0.0) { discard; }
    }
}

// The clip position of a corner of the square a point is drawn as: `size` pixels about the point, from
// _pointsize_inc.glsl, on the target of `frame.extras.yz` pixels.
fn point_square(corner: u32, position: vec3<f32>) -> vec4<f32> {
    let placed = object.model_view * vec4<f32>(position, 1.0);
    let clip = frame.projection * placed;
    let distance = length(placed.xyz);
    let a = object.params.xyz;
    let divisor = a.x + a.y * distance + a.z * distance * distance;
    var size = object.emissive.z;
    if (divisor > 0.0) { size = object.emissive.x / divisor; }
    size = clamp(size, object.emissive.y, object.emissive.z);
    let offset = QUAD_CORNERS[corner] * size * 2.0 / frame.extras.yz;
    return vec4<f32>(clip.xy + offset * clip.w, clip.z, clip.w);
}

// A point that casts a shadow, sized in texels of the shadow map.
@vertex
fn shadow_point_vertex(@builtin(vertex_index) corner: u32, @location(0) position: vec3<f32>
                       ) -> @builtin(position) vec4<f32> {
    return point_square(corner, position);
}

// Lines and points drawn into the pick targets.  The draw's id is in `object.scope.y`, since the instance
// index of a point is its place in the set.
@vertex
fn pick_line_vertex(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return frame.projection * object.model_view * vec4<f32>(position, 1.0);
}

@vertex
fn pick_point_vertex(@builtin(vertex_index) corner: u32, @location(0) position: vec3<f32>
                     ) -> @builtin(position) vec4<f32> {
    return point_square(corner, position);
}

@fragment
fn fragment_main(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return shade(input, front, object, false);
}

@fragment
fn fragment_instanced(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return shade(input, front, instances[input.instance], false);
}

@fragment
fn fragment_scatter(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return shade(input, front, object, true);
}

@fragment
fn fragment_instanced_scatter(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    return shade(input, front, instances[input.instance], true);
}

// The G-buffer pass's fragment (webgpugbuffer.py): the surface `shade` found, in the attachments of passes/gbuffer.py less the motion.
struct GBufferOutput {
    @location(0) colour: vec4<f32>,
    @location(1) normal: vec4<f32>,
    @location(2) surface: vec4<f32>,
    @location(3) diffuse: vec4<f32>,
    @location(4) specular: vec4<f32>,
    @location(5) weight: vec4<f32>,
}

fn gbuffer_output() -> GBufferOutput {
    var out: GBufferOutput;
    out.colour = vec4<f32>(g_colour, 1.0);
    out.normal = vec4<f32>(g_normal, 0.0, 1.0);
    out.surface = g_surface;
    out.diffuse = vec4<f32>(g_diffuse, 1.0);
    out.specular = vec4<f32>(g_specular, 1.0);
    out.weight = vec4<f32>(g_weight, 1.0);
    return out;
}

@fragment
fn fragment_gbuffer(input: VertexOutput, @builtin(front_facing) front: bool) -> GBufferOutput {
    _ = shade(input, front, object, false);
    return gbuffer_output();
}

@fragment
fn fragment_instanced_gbuffer(input: VertexOutput, @builtin(front_facing) front: bool) -> GBufferOutput {
    _ = shade(input, front, instances[input.instance], false);
    return gbuffer_output();
}

struct PickOutput {
    @location(0) id: u32,
    @location(1) depth: f32,
}

@fragment
fn fragment_pick_stream(@builtin(position) clip: vec4<f32>) -> PickOutput {
    var out: PickOutput;
    out.id = u32(object.scope.y + 0.5);
    out.depth = clip.z;
    return out;
}

// The motion pass (webgpumotion.py): how far the surface point moved on the screen since the frame before, in normalised device
// coordinates, with 1 in alpha where a draw wrote it.  The table holds the unjittered projection of this frame and of the frame before,
// then the model-view each draw of one shape had in the frame before; that draw's place in it is its first instance.  An instanced
// draw reads the model-view each instance had from `instance_before`, by the instance's place in `instances`.  The vertex entries place
// the vertex's own position by the matrices of the frame before, and a skinned draw's by the joint palette of the frame before, and
// write the clip position that gives in `previous`.
@group(0) @binding(1) var<storage, read> motion_table: array<mat4x4<f32>>;
@group(0) @binding(2) var<storage, read> previous_palette: array<mat4x4<f32>>;
@group(0) @binding(3) var<storage, read> instance_before: array<mat4x4<f32>>;

fn plain_input(input: VertexInput) -> MappedInput {
    return MappedInput(input.position, input.normal, input.uv, input.color, vec4<f32>(0.0), vec2<f32>(0.0), vec4<f32>(0.0), 0.0);
}

fn previous_clip(model_view: mat4x4<f32>, position: vec3<f32>) -> vec4<f32> {
    return motion_table[1u] * (model_view * vec4<f32>(position, 1.0));
}

// The blend of the four joints a vertex follows in the palette of the frame before (`skin_of` with `previous_palette`).
fn previous_skin(joints: vec4<f32>, weights: vec4<f32>, first: u32) -> mat4x4<f32> {
    return weights.x * previous_palette[first + u32(joints.x)] + weights.y * previous_palette[first + u32(joints.y)]
         + weights.z * previous_palette[first + u32(joints.z)] + weights.w * previous_palette[first + u32(joints.w)];
}

// The rest position of a skinned vertex posed by the palette of the frame before (`pose_of` with `previous_palette`).
fn previous_pose(input: SkinnedInput, surface: Object) -> vec3<f32> {
    if (surface.scope.w > 0.0) {
        return (previous_skin(input.joints, input.weights, u32(surface.scope.w) - 1u) * vec4<f32>(input.position, 1.0)).xyz;
    }
    return input.position;
}

@vertex
fn vertex_motion(input: VertexInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    var out = place(plain_input(input), object, instance);
    out.previous = previous_clip(motion_table[2u + instance], input.position);
    return out;
}

@vertex
fn vertex_motion_mapped(input: MappedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    var out = place(input, object, instance);
    out.previous = previous_clip(motion_table[2u + instance], input.position);
    return out;
}

@vertex
fn vertex_motion_skinned(input: SkinnedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    var out = place(pose_of(input, object), object, instance);
    out.previous = previous_clip(motion_table[2u + instance], previous_pose(input, object));
    return out;
}

@vertex
fn vertex_motion_instanced(input: VertexInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    var out = place(plain_input(input), instances[instance], instance);
    out.previous = previous_clip(instance_before[instance], input.position);
    return out;
}

@vertex
fn vertex_motion_instanced_mapped(input: MappedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    var out = place(input, instances[instance], instance);
    out.previous = previous_clip(instance_before[instance], input.position);
    return out;
}

@vertex
fn vertex_motion_skinned_instanced(input: SkinnedInput, @builtin(instance_index) instance: u32) -> VertexOutput {
    var out = place(pose_of(input, instances[instance]), instances[instance], instance);
    out.previous = previous_clip(instance_before[instance], previous_pose(input, instances[instance]));
    return out;
}

// The lines and points of a mesh drawn in the wireframe and point shadings.  The colour pass draws a triangle to each instance; the motion pass
// draws the whole mesh as one instance, whose place in the table is its instance index, and takes the triangle from the vertex index: six
// vertices a triangle for its three edges, three for its three corners.
fn wire_previous_position(triangle: u32, corner: u32) -> vec3<f32> {
    let position = wire_position(triangle, corner);
    if (object.scope.w <= 0.0) { return position; }
    let at = 8u * wire_indices[3u * triangle + corner];
    let joints = vec4<f32>(wire_skin[at], wire_skin[at + 1u], wire_skin[at + 2u], wire_skin[at + 3u]);
    let weights = vec4<f32>(wire_skin[at + 4u], wire_skin[at + 5u], wire_skin[at + 6u], wire_skin[at + 7u]);
    return (previous_skin(joints, weights, u32(object.scope.w) - 1u) * vec4<f32>(position, 1.0)).xyz;
}

fn wire_line_corner(index: u32) -> u32 {
    return (index % 6u / 2u + index % 2u) % 3u;
}

@vertex
fn vertex_motion_wire_lines(@builtin(vertex_index) index: u32, @builtin(instance_index) instance: u32) -> VertexOutput {
    let triangle = index / 6u;
    let corner = wire_line_corner(index);
    var out = wire_vertex(triangle, corner);
    out.previous = previous_clip(motion_table[2u + instance], wire_position(triangle, corner));
    return out;
}

@vertex
fn vertex_motion_wire_points(@builtin(vertex_index) index: u32, @builtin(instance_index) instance: u32) -> VertexOutput {
    let triangle = index / 3u;
    let corner = index % 3u;
    var out = wire_vertex(triangle, corner);
    out.previous = previous_clip(motion_table[2u + instance], wire_position(triangle, corner));
    return out;
}

@vertex
fn vertex_motion_wire_skinned_lines(@builtin(vertex_index) index: u32, @builtin(instance_index) instance: u32) -> VertexOutput {
    let triangle = index / 6u;
    let corner = wire_line_corner(index);
    var out = wire_posed_vertex(triangle, corner);
    out.previous = previous_clip(motion_table[2u + instance], wire_previous_position(triangle, corner));
    return out;
}

@vertex
fn vertex_motion_wire_skinned_points(@builtin(vertex_index) index: u32, @builtin(instance_index) instance: u32) -> VertexOutput {
    let triangle = index / 3u;
    let corner = index % 3u;
    var out = wire_posed_vertex(triangle, corner);
    out.previous = previous_clip(motion_table[2u + instance], wire_previous_position(triangle, corner));
    return out;
}

fn motion_shift(input: VertexOutput) -> vec4<f32> {
    let now = motion_table[0u] * vec4<f32>(input.eye, 1.0);
    if (now.w <= 1e-4 || input.previous.w <= 1e-4) { return vec4<f32>(0.0); }
    return vec4<f32>(now.xy / now.w - input.previous.xy / input.previous.w, 0.0, 1.0);
}

@fragment
fn fragment_motion(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    _ = shade(input, front, object, false);
    return motion_shift(input);
}

@fragment
fn fragment_instanced_motion(input: VertexOutput, @builtin(front_facing) front: bool) -> @location(0) vec4<f32> {
    _ = shade(input, front, instances[input.instance], false);
    return motion_shift(input);
}

@fragment
fn fragment_pick(input: VertexOutput, @builtin(front_facing) front: bool) -> PickOutput {
    _ = shade(input, front, object, false);
    var out: PickOutput;
    out.id = input.instance;
    out.depth = input.clip.z;
    return out;
}

// A transparent surface drawn into the two targets of order-independent transparency (oit.py): its colour
// times its opacity a and the weight w, with the opacity for the product of (1 - a), and a * w.  The weight is
// _oit_inc.glsl's: nearer and more opaque fragments count for more.
struct WeightedOutput {
    @location(0) accumulated: vec4<f32>,
    @location(1) weight: vec4<f32>,
}

@fragment
fn fragment_weighted(input: VertexOutput, @builtin(front_facing) front: bool) -> WeightedOutput {
    let shaded = shade(input, front, object, false);
    let a = shaded.a;
    let w = clamp(pow(min(1.0, a * 10.0) + 0.01, 3.0) * 1e8 * pow(1.0 - input.clip.z * 0.9, 3.0), 1e-2, 3e3);
    var out: WeightedOutput;
    out.accumulated = vec4<f32>(shaded.rgb * a * w, a);
    out.weight = vec4<f32>(a * w, 0.0, 0.0, 0.0);
    return out;
}

// The backdrop at the screen position of the eye-space point `at`, as the light the lit side was drawn with.
fn backdrop_at(at: vec3<f32>, mip: f32) -> vec3<f32> {
    let clip = frame.projection * vec4<f32>(at, 1.0);
    let ndc = clip.xy / clip.w;
    let pixel = frame.area.xy + vec2<f32>(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5) * frame.area.zw;
    let uv = clamp(pixel / frame.target_size.xy, vec2<f32>(0.0), vec2<f32>(1.0));
    var texel = textureSampleLevel(backdrop_map, environment_sampler, uv, mip).rgb;
    if (frame.display.z > 0.5) { texel = srgb_to_linear(texel); }
    return texel;
}

// KHR_materials_transmission: what a ray through the surface brings, the backdrop read where the
// refracted ray leaves a volume of the draw's thickness (in world units: the draw's own scale, and the
// thickness map's share), blurred by roughness and the index of refraction, tinted by the albedo and the
// volume's Beer-Lambert absorption, and weighted by the light the surface did not reflect.
fn transmitted_light(n: vec3<f32>, v: vec3<f32>, eye: vec3<f32>, albedo: vec3<f32>, roughness: f32,
                     f0: vec3<f32>, f90: f32, n_dot_v: f32, thickness_share: f32, surface: Object) -> vec3<f32> {
    let ior = mapping.glass.y;
    let scale = (length(surface.model_view[0].xyz) + length(surface.model_view[1].xyz)
                 + length(surface.model_view[2].xyz)) / 3.0;
    let thickness = mapping.glass.z * thickness_share * scale;
    var absorption = vec3<f32>(1.0);
    if (mapping.attenuation.w > 0.0) {
        let sigma = -log(clamp(mapping.attenuation.rgb, vec3<f32>(1e-4), vec3<f32>(1.0))) / mapping.attenuation.w;
        absorption = exp(-sigma * thickness);
    }
    let mip = roughness * clamp(ior * 2.0 - 2.0, 0.0, 1.0) * f32(textureNumLevels(backdrop_map) - 1u);
    var behind: vec3<f32>;
    let dispersion = mapping.glass.w;
    if (dispersion > 0.0) {
        let half_spread = (ior - 1.0) * 0.025 * dispersion;
        let iors = vec3<f32>(ior - half_spread, ior, ior + half_spread);
        for (var c = 0; c < 3; c = c + 1) {
            let refracted = refract(-v, n, 1.0 / max(iors[c], 1.0001));
            behind[c] = backdrop_at(eye + refracted * max(thickness, 1e-3), mip)[c];
        }
    } else {
        let refracted = refract(-v, n, 1.0 / max(ior, 1.0001));
        behind = backdrop_at(eye + refracted * max(thickness, 1e-3), mip);
    }
    let table = env_brdf_approx(n_dot_v, roughness);
    let reflected = f0 * table.x + f90 * table.y;
    return behind * albedo * absorption * (vec3<f32>(1.0) - reflected);
}

// --- KHR_materials_iridescence: thin-film interference, the Khronos reference as pbr.frag has it ---

// The columns of the matrix pbr.frag writes row by row.
const XYZ_TO_REC709 = mat3x3<f32>(
    vec3<f32>(3.2404542, -0.9692660, 0.0556434),
    vec3<f32>(-1.5371385, 1.8760108, -0.2040259),
    vec3<f32>(-0.4985314, 0.0415560, 1.0572252));

// The reflectance at normal incidence of an interface from index `i` to index `t`.
fn ir_f0_from_ior(t: vec3<f32>, i: f32) -> vec3<f32> {
    let r = (t - vec3<f32>(i)) / (t + vec3<f32>(i));
    return r * r;
}

fn ir_schlick(f0: vec3<f32>, vh: f32) -> vec3<f32> {
    return f0 + (vec3<f32>(1.0) - f0) * pow(1.0 - vh, 5.0);
}

fn ir_sensitivity(opd: f32, shift: vec3<f32>) -> vec3<f32> {
    let phase = 2.0 * PI * opd * 1.0e-9;
    let val = vec3<f32>(5.4856e-13, 4.4201e-13, 5.2481e-13);
    let pos = vec3<f32>(1.6810e+06, 1.7953e+06, 2.2084e+06);
    let variance = vec3<f32>(4.3278e+09, 9.3046e+09, 6.6121e+09);
    var xyz = val * sqrt(2.0 * PI * variance) * cos(pos * phase + shift) * exp(-variance * phase * phase);
    xyz.x = xyz.x + 9.7470e-14 * sqrt(2.0 * PI * 4.5282e+09) * cos(2.2399e+06 * phase + shift.x) * exp(-4.5282e+09 * phase * phase);
    xyz = xyz / 1.0685e-7;
    return XYZ_TO_REC709 * xyz;
}

// The F0 that a Schlick Fresnel evaluated at `cos_theta` to `f` comes from (f90 of 1).
fn schlick_to_f0(f: vec3<f32>, cos_theta: f32) -> vec3<f32> {
    let x = clamp(1.0 - cos_theta, 0.0, 1.0);
    let x5 = clamp(pow(x, 5.0), 0.0, 0.9999);
    return (f - vec3<f32>(x5)) / (1.0 - x5);
}

fn eval_iridescence(outside_ior: f32, eta2: f32, cos_theta1: f32, thickness: f32, base_f0: vec3<f32>) -> vec3<f32> {
    let film_ior = mix(outside_ior, eta2, smoothstep(0.0, 0.03, thickness));
    let ratio = outside_ior / film_ior;
    let sin_theta2_sq = ratio * ratio * (1.0 - cos_theta1 * cos_theta1);
    let cos_theta2_sq = 1.0 - sin_theta2_sq;
    if (cos_theta2_sq < 0.0) { return vec3<f32>(1.0); }
    let cos_theta2 = sqrt(cos_theta2_sq);

    let r0 = ir_f0_from_ior(vec3<f32>(film_ior), outside_ior).x;
    let r12 = ir_schlick(vec3<f32>(r0), cos_theta1).x;
    let t121 = 1.0 - r12;
    var phi12 = 0.0;
    if (film_ior < outside_ior) { phi12 = PI; }
    let phi21 = PI - phi12;

    let f0 = clamp(base_f0, vec3<f32>(0.0), vec3<f32>(0.9999));
    let root = sqrt(f0);
    let base_ior = (vec3<f32>(1.0) + root) / (vec3<f32>(1.0) - root);
    let r1 = ir_f0_from_ior(base_ior, film_ior);
    let r23 = ir_schlick(r1, cos_theta2);
    let phi23 = select(vec3<f32>(0.0), vec3<f32>(PI), base_ior < vec3<f32>(film_ior));

    let opd = 2.0 * film_ior * thickness * cos_theta2;
    let phi = vec3<f32>(phi21) + phi23;

    let r123 = clamp(vec3<f32>(r12) * r23, vec3<f32>(1e-5), vec3<f32>(0.9999));
    let root123 = sqrt(r123);
    let rs = (t121 * t121) * r23 / (vec3<f32>(1.0) - r123);

    var intensity = vec3<f32>(r12) + rs;
    var cm = rs - vec3<f32>(t121);
    for (var m = 1; m <= 2; m = m + 1) {
        cm = cm * root123;
        let sm = 2.0 * ir_sensitivity(f32(m) * opd, f32(m) * phi);
        intensity = intensity + cm * sm;
    }
    return max(intensity, vec3<f32>(0.0));
}

// --- The environment a surface reads: pbr.frag's envIrradiance and envRadiance, for a world direction ---

// Whether the draw being shaded is outside the group of an EnvironmentLight whose `global` is false, which
// pbr.frag's `iblMode` reads from the `lightsOff` bit ENVIRONMENT_SCOPE_BIT.  Set at the top of `shade`.
var<private> environment_scoped_out: bool = false;

// The environment mode of the draw: the frame's (0 off, 1 the analytic sky, 2 the probe), or 0 where the draw is
// outside the scope of the environment light.
fn ibl_mode() -> f32 {
    if (environment_scoped_out) { return 0.0; }
    return frame.ibl.x;
}

// --- Planar reflections: pbr.frag's planarSample and planarReflected ----------------------------------

// The mirror the draw being shaded reads, 0 for a draw that is not one.
var<private> mirror_slot: u32 = 0u;

// What `shade` leaves of the surface for the G-buffer pass (passes/gbuffer.py lists the attachments): zero where the fragment returned before
// the lit surface's own shading, which reads as surface class 0.
var<private> g_colour: vec3<f32>;
var<private> g_normal: vec2<f32>;
var<private> g_surface: vec4<f32>;
var<private> g_diffuse: vec3<f32>;
var<private> g_specular: vec3<f32>;
var<private> g_weight: vec3<f32>;

// The roughness that reads the most blurred level (reflection.ROUGHEST).
const PLANAR_ROUGHEST: f32 = 0.6;

// The mirrored scene at this fragment, alpha 0 where there was nothing to mirror or the fragment falls outside the tile.  The lookup
// is pushed by how far `n` tilts from the mirror's plane, and read from a blurred level for a rough surface.
fn planar_sample(eye: vec3<f32>, n: vec3<f32>, rough: f32) -> vec4<f32> {
    if (mirror_slot == 0u) { return vec4<f32>(0.0); }
    let mirror = mirror_states[mirror_slot];
    let clip = mirror.matrix * (frame.eye_to_world * vec4<f32>(eye, 1.0));
    if (clip.w <= 0.0) { return vec4<f32>(0.0); }
    var uv = (clip.xy / clip.w) * mirror.tile.xy + mirror.tile.zw;
    if (any(uv < mirror.bounds.xy) || any(uv > mirror.bounds.zw)) { return vec4<f32>(0.0); }
    let to_eye = transpose(mat3x3<f32>(frame.eye_to_world[0].xyz, frame.eye_to_world[1].xyz, frame.eye_to_world[2].xyz));
    var level = normalize(to_eye * mirror.normal.xyz);
    if (dot(level, n) < 0.0) { level = -level; }
    uv = clamp(uv + (n - level).xy * mirror.normal.w * 2.0 * mirror.tile.xy, mirror.bounds.xy, mirror.bounds.zw);
    let lod = mirror.flags.z * clamp(rough / PLANAR_ROUGHEST, 0.0, 1.0);
    return textureSampleLevel(planar_atlas, environment_sampler, uv, lod);
}

// The environment a surface reflects: the mirrored scene where there was something to mirror and `probe` where there was not, less what
// a mirror does not reflect; any other surface, the probe.  The atlas holds colour already multiplied by the exposure.
fn planar_reflected(eye: vec3<f32>, probe: vec3<f32>, n: vec3<f32>, rough: f32) -> vec3<f32> {
    if (mirror_slot == 0u) { return probe; }
    let mirrored = planar_sample(eye, n, rough);
    return mirror_states[mirror_slot].flags.y * mix(probe, mirrored.rgb / max(frame.display.x, 1e-6), mirrored.a);
}

// --- Zones: _zone_inc.glsl ----------------------------------------------------------------------

// The zones reaching the draw being shaded, and the share of the environment each layer and the scene's own have at the fragment.
var<private> zone_slot: u32 = 0u;
var<private> zone_count: u32 = 0u;
var<private> zone_share: array<f32, 4>;
var<private> zone_scene: f32 = 1.0;
var<private> zone_all: f32 = 1.0;

// The signed distance from the shape of layer `i` to `p`, a point in the shape's own frame.
fn zone_distance(i: u32, p: vec3<f32>) -> f32 {
    let s = zone_states[zone_slot].shape[i];
    let kind = i32(zone_states[zone_slot].kinds[i] + 0.5);
    if (kind == 1) {
        let q = abs(p) - s.xyz;
        return length(max(q, vec3<f32>(0.0))) + min(max(q.x, max(q.y, q.z)), 0.0);
    }
    if (kind == 2) { return length(p) - s.x; }
    if (kind == 3) {
        let k0 = length(p / s.xyz);
        let k1 = length(p / (s.xyz * s.xyz));
        if (k1 > 1e-6) { return k0 * (k0 - 1.0) / k1; }
        return -min(s.x, min(s.y, s.z));
    }
    let r1 = s.x;
    let r2 = s.y;
    let h = s.z;
    var q = vec2<f32>(length(p.xz), p.y);
    if (kind == 4) {
        q.y = q.y + 0.5 * h;
        let b = (r1 - r2) / max(h, 1e-6);
        if (abs(b) >= 1.0) {
            return length(q - vec2<f32>(0.0, select(h, 0.0, r1 >= r2))) - max(r1, r2);
        }
        let a = sqrt(1.0 - b * b);
        let k = dot(q, vec2<f32>(-b, a));
        if (k < 0.0) { return length(q) - r1; }
        if (k > a * h) { return length(q - vec2<f32>(0.0, h)) - r2; }
        return dot(q, vec2<f32>(a, b)) - r1;
    }
    let half_h = 0.5 * h;
    let k1 = vec2<f32>(r2, half_h);
    let k2 = vec2<f32>(r2 - r1, 2.0 * half_h);
    let ca = vec2<f32>(q.x - min(q.x, select(r2, r1, q.y < 0.0)), abs(q.y) - half_h);
    let cb = q - k1 + k2 * clamp(dot(k1 - q, k2) / max(dot(k2, k2), 1e-12), 0.0, 1.0);
    let sign_of = select(1.0, -1.0, cb.x < 0.0 && ca.y < 0.0);
    return sign_of * sqrt(min(dot(ca, ca), dot(cb, cb)));
}

// A surface within this many metres outside a zone with no blend is in it (`zones.EDGE`): a floor lying on the zone's bottom face
// is at a distance of rounding noise from it.
const ZONE_EDGE: f32 = 0.002;

// One on and inside the surface of layer `i`, nought `blend` metres out.
fn zone_weight(i: u32, world: vec3<f32>) -> f32 {
    if (zone_states[zone_slot].kinds[i] < 0.5) { return 1.0; }
    let p = (zone_states[zone_slot].to_local[i] * vec4<f32>(world, 1.0)).xyz;
    let d = zone_distance(i, p);
    let blend = zone_states[zone_slot].light[i].y;
    if (blend <= 0.0) { return select(0.0, 1.0, d <= ZONE_EDGE); }
    return 1.0 - smoothstep(0.0, blend, d);
}

// Every layer's share at this fragment, each laid over the ones below it by its weight.  `probes` says whether a layer's own probe
// can be read; where it cannot, the layer reads the scene's environment at its own intensity.
fn zone_shares(world: vec3<f32>, probes: bool) {
    zone_scene = 1.0;
    zone_all = 1.0;
    zone_count = u32(zone_states[zone_slot].count.x + 0.5);
    if (zone_count == 0u) { return; }
    var left = 1.0;
    var scene = 0.0;
    var own = 0.0;
    for (var k = 3; k >= 0; k = k - 1) {
        let i = u32(k);
        zone_share[i] = 0.0;
        if (i >= zone_count) { continue; }
        let share = zone_weight(i, world) * left;
        left = left - share;
        let light = zone_states[zone_slot].light[i];
        let scaled = share * light.x;
        if (light.z < -1.5) { continue; }
        if (light.z < -0.5 || !probes) {
            scene = scene + scaled;
        } else {
            zone_share[i] = scaled;
            own = own + scaled;
        }
    }
    zone_scene = scene + left;
    zone_all = zone_scene + own;
}

// The diffuse light arriving from `d`: the probe as the zones this fragment is in make it, the analytic sky, or the flat ambient fill.
fn env_irradiance(d: vec3<f32>) -> vec3<f32> {
    if (ibl_mode() > 1.5) {
        var c = textureSampleLevel(irradiance_map, environment_sampler, d, 0, 0.0).rgb * zone_scene * frame.ibl.z;
        for (var i = 0u; i < zone_count; i = i + 1u) {
            if (zone_share[i] > 0.0) {
                c = c + textureSampleLevel(irradiance_map, environment_sampler, d,
                                           i32(zone_states[zone_slot].light[i].z + 0.5), 0.0).rgb * zone_share[i];
            }
        }
        return c * frame.ibl.y;
    }
    if (ibl_mode() > 0.5) { return env_color(d) * frame.ibl.y * zone_all * frame.ibl.z; }
    return frame.ambient.rgb * zone_all;
}

// The light arriving from `d`, filtered for a surface of perceptual roughness `rough`.
fn env_radiance(d: vec3<f32>, rough: f32) -> vec3<f32> {
    if (ibl_mode() > 1.5) {
        let lod = rough * frame.ibl.w;
        var c = textureSampleLevel(prefilter_map, environment_sampler, d, 0, lod).rgb * zone_scene;
        for (var i = 0u; i < zone_count; i = i + 1u) {
            if (zone_share[i] > 0.0) {
                c = c + textureSampleLevel(prefilter_map, environment_sampler, d,
                                           i32(zone_states[zone_slot].light[i].z + 0.5), lod).rgb * zone_share[i];
            }
        }
        return c * frame.ibl.y;
    }
    if (ibl_mode() > 0.5) {
        return mix(env_color(d), vec3<f32>(0.5, 0.52, 0.55), rough * 0.8) * frame.ibl.y * zone_all;
    }
    return frame.ambient.rgb * zone_all;
}

// --- X3D's Phong lighting (19775-1, 17.2.2.5): _phong_inc.glsl ---

// X3D's 1 / max(c0 + c1 d + c2 d^2, floor); nothing past a light's radius is lit.
fn x3d_attenuation(light: Light, distance: f32) -> f32 {
    if (light.kind.z > 0.0 && distance > light.kind.z) { return 0.0; }
    let a = light.attenuation.xyz;
    return 1.0 / max(a.x + a.y * distance + a.z * distance * distance, max(light.kind.w, 1e-4));
}

// X3D's spot cone: a linear ramp in the cosine from the cut-off angle to the beam width.
fn x3d_spot_effect(light: Light, to_light: vec3<f32>) -> f32 {
    let cos_angle = dot(-to_light, normalize(light.direction.xyz));
    let cutoff = cos(light.spot.y);
    let beam = cos(light.spot.x);
    if (cos_angle < cutoff) { return 0.0; }
    if (cos_angle > beam) { return 1.0; }
    return (cos_angle - cutoff) / (beam - cutoff);
}

// The ambient, diffuse and specular light one light gives the fragment at `eye`, times its shadow factor.
fn phong_light(light: Light, normal: vec3<f32>, view: vec3<f32>, eye: vec3<f32>, diffuse: vec3<f32>,
               ambient_material: vec3<f32>, specular_material: vec3<f32>, shininess: f32, shadow: f32) -> vec3<f32> {
    var to_light: vec3<f32>;
    var attenuation = 1.0;
    if (i32(light.kind.x + 0.5) == 1) {
        to_light = normalize(-light.direction.xyz);
    } else {
        let offset = light.position.xyz - eye;
        let dist = length(offset);
        to_light = offset / max(dist, 1e-4);
        attenuation = x3d_attenuation(light, dist);
        if (i32(light.kind.x + 0.5) == 3) { attenuation = attenuation * x3d_spot_effect(light, to_light); }
    }
    if (attenuation <= 0.0) { return vec3<f32>(0.0); }
    let color = light.color.rgb * light.kind.y;
    let ambient = light.color.rgb * light.color.w * ambient_material;
    let diffuse_light = diffuse * color * max(dot(normal, to_light), 0.0);
    let half_vector = to_light + view;
    var n_dot_h = 0.0;
    if (dot(half_vector, half_vector) > 1e-12) { n_dot_h = max(dot(normal, normalize(half_vector)), 0.0); }
    var highlight = 1.0;
    if (shininess > 0.0) { highlight = pow(n_dot_h, shininess * 128.0); }
    return shadow * attenuation * (ambient + diffuse_light + specular_material * color * highlight);
}

// X3D's FillProperties hatch (_fill_inc.glsl): whether a window pixel (counted from the top) is on a line of `style`.
const HATCH_SPACING: f32 = 8.0;

fn hatch_line(coordinate: f32) -> bool {
    return coordinate - HATCH_SPACING * floor(coordinate / HATCH_SPACING) < 1.0;
}

fn on_hatch(style: u32, pixel: vec2<f32>) -> bool {
    // GL counts the rows of the window from the bottom.
    let at = vec2<f32>(floor(pixel.x), frame.target_size.y - 1.0 - floor(pixel.y));
    let horizontal = hatch_line(at.y);
    let vertical = hatch_line(at.x);
    let rising = hatch_line(at.x - at.y);
    let falling = hatch_line(at.x + at.y);
    if (style == 1u) { return horizontal; }
    if (style == 2u) { return vertical; }
    if (style == 3u) { return rising; }
    if (style == 4u) { return falling; }
    if (style == 5u) { return horizontal || vertical; }
    if (style == 6u) { return rising || falling; }
    return false;
}

// --- X3D's MultiTexture: the stage chain of _layers_inc.glsl and the coordinate generators of _texgen_inc.glsl ---

// The point, normal and camera of a draw in the shape's own space, worked out from the eye-space point and normal and the
// draw's model-view, whose upper 3 by 3 is a rotation with a scale.
struct LocalFrame {
    position: vec3<f32>,
    normal: vec3<f32>,
    eye: vec3<f32>,
}

fn inverse3(m: mat3x3<f32>) -> mat3x3<f32> {
    let r0 = cross(m[1], m[2]);
    let r1 = cross(m[2], m[0]);
    let r2 = cross(m[0], m[1]);
    let det = dot(m[0], r0);
    return transpose(mat3x3<f32>(r0, r1, r2)) * (1.0 / select(1e-12, det, abs(det) > 1e-12));
}

fn local_eye(surface: Object) -> vec3<f32> {
    let linear = mat3x3<f32>(surface.model_view[0].xyz, surface.model_view[1].xyz, surface.model_view[2].xyz);
    return -(inverse3(linear) * surface.model_view[3].xyz);
}

fn local_frame(eye_position: vec3<f32>, eye_normal: vec3<f32>, surface: Object) -> LocalFrame {
    let linear = mat3x3<f32>(surface.model_view[0].xyz, surface.model_view[1].xyz, surface.model_view[2].xyz);
    let back = inverse3(linear);
    return LocalFrame(back * (eye_position - surface.model_view[3].xyz), transpose(linear) * eye_normal, local_eye(surface));
}

// A sphere map of `direction`, a view reflected or refracted at the surface.
fn tex_gen_sphere(direction: vec3<f32>) -> vec2<f32> {
    let m = 2.0 * sqrt(direction.x * direction.x + direction.y * direction.y
                       + (direction.z + 1.0) * (direction.z + 1.0));
    return direction.xy / max(m, 1e-6) + vec2<f32>(0.5);
}

// A value in [0, 1) for a lattice cell, from integer arithmetic alone, as texGenHash of _texgen_inc.glsl makes it.
fn tex_gen_hash(cell: vec3<f32>) -> f32 {
    let c = bitcast<vec3<u32>>(vec3<i32>(cell));
    var h = (c.x * 0x8da6b343u) ^ (c.y * 0xd8163841u) ^ (c.z * 0xcb1ab31fu);
    h = h ^ (h >> 16u);
    h = h * 0x7feb352du;
    h = h ^ (h >> 15u);
    h = h * 0x846ca68bu;
    h = h ^ (h >> 16u);
    return f32(h >> 8u) * (1.0 / 16777216.0);
}

// Value noise in [0, 1], trilinear between the lattice's corners.
fn tex_gen_noise(p: vec3<f32>) -> f32 {
    let cell = floor(p);
    let f = fract(p);
    let u = f * f * (3.0 - 2.0 * f);
    let x00 = mix(tex_gen_hash(cell), tex_gen_hash(cell + vec3<f32>(1.0, 0.0, 0.0)), u.x);
    let x10 = mix(tex_gen_hash(cell + vec3<f32>(0.0, 1.0, 0.0)), tex_gen_hash(cell + vec3<f32>(1.0, 1.0, 0.0)), u.x);
    let x01 = mix(tex_gen_hash(cell + vec3<f32>(0.0, 0.0, 1.0)), tex_gen_hash(cell + vec3<f32>(1.0, 0.0, 1.0)), u.x);
    let x11 = mix(tex_gen_hash(cell + vec3<f32>(0.0, 1.0, 1.0)), tex_gen_hash(cell + vec3<f32>(1.0, 1.0, 1.0)), u.x);
    return mix(mix(x00, x10, u.y), mix(x01, x11, u.y), u.z);
}

// Noise of `p` scaled by p0.xyz (where not zero) and moved by (p0.w, p1.xy): a generator's first six parameters.
fn tex_gen_noise_at(p: vec3<f32>, p0: vec4<f32>, p1: vec4<f32>) -> vec3<f32> {
    let scale = p0.xyz;
    let at = p * select(vec3<f32>(1.0), scale, abs(scale) >= vec3<f32>(1e-6)) + vec3<f32>(p0.w, p1.x, p1.y);
    return vec3<f32>(tex_gen_noise(at), tex_gen_noise(at + vec3<f32>(17.0, 31.0, 47.0)),
                     tex_gen_noise(at + vec3<f32>(59.0, 3.0, 23.0)));
}

// The view direction refracted with p0.x as the index (1 where not given), then blended toward its reflection by p0.y.
fn tex_gen_refracted(view: vec3<f32>, normal: vec3<f32>, p0: vec4<f32>) -> vec3<f32> {
    let eta = select(1.0, p0.x, p0.x > 0.0);
    var bent = refract(view, normal, 1.0 / eta);
    if (dot(bent, bent) < 1e-12) { bent = reflect(view, normal); }
    return normalize(mix(bent, reflect(view, normal), clamp(p0.y, 0.0, 1.0)));
}

// The coordinates generator `mode` (texgen.MODES) makes, with its eight parameters in p0 and p1.
fn tex_gen_make(mode: u32, p0: vec4<f32>, p1: vec4<f32>, local: LocalFrame, eye_position: vec3<f32>,
                eye_normal: vec3<f32>) -> vec3<f32> {
    let view = normalize(eye_position);
    let local_view = normalize(local.position - local.eye);
    if (mode == 1u) { return vec3<f32>(tex_gen_sphere(reflect(view, eye_normal)), 0.0); }
    if (mode == 2u) { return eye_normal; }
    if (mode == 3u || mode == 7u) { return eye_position; }
    if (mode == 4u) { return reflect(view, eye_normal); }
    if (mode == 5u) { return vec3<f32>(tex_gen_sphere(reflect(local_view, normalize(local.normal))), 0.0); }
    if (mode == 6u) { return local.position; }
    if (mode == 8u) { return tex_gen_noise_at(local.position, p0, p1); }
    if (mode == 9u) { return tex_gen_noise_at(eye_position, p0, p1); }
    if (mode == 10u) { return vec3<f32>(tex_gen_sphere(tex_gen_refracted(view, eye_normal, p0)), 0.0); }
    if (mode == 11u) {
        return vec3<f32>(tex_gen_sphere(tex_gen_refracted(local_view, normalize(local.normal), p0)), 0.0);
    }
    return vec3<f32>(0.0);
}

// Layer `i`'s coordinates, transformed: (s, t, r).
fn layer_coordinate(i: u32, info: vec4<u32>, input: VertexOutput, eye_normal: vec3<f32>, surface: Object) -> vec3<f32> {
    let coordinate = (info.x >> 2u) & 7u;
    var raw: vec4<f32>;
    if (coordinate == 1u) {
        raw = vec4<f32>(tex_gen_make((info.x >> 6u) & 15u, mapping.layer_parameters[2u * i], mapping.layer_parameters[2u * i + 1u],
                                     local_frame(input.eye, input.normal, surface), input.eye, eye_normal), 1.0);
    } else if (coordinate == 2u) {
        raw = input.uv3;
    } else if (coordinate == 3u) {
        let local = local_frame(input.eye, input.normal, surface);
        raw = vec4<f32>((local.position - mapping.layer_box_low.xyz) / max(mapping.layer_box_size.xyz, vec3<f32>(1e-6)), 1.0);
    } else {
        raw = vec4<f32>(select(input.uv, input.uv1, ((info.x >> 5u) & 1u) == 1u), 0.0, 1.0);
    }
    let st = vec3<f32>(dot(mapping.layer_rows[3u * i], raw), dot(mapping.layer_rows[3u * i + 1u], raw),
                       dot(mapping.layer_rows[3u * i + 2u], raw));
    return st / select(1.0, raw.w, abs(raw.w) > 1e-6);
}

// #if LAYERS
fn layer_texture_2d(slot: u32, uv: vec2<f32>) -> vec4<f32> {
    if (slot == 0u) { return textureSample(layer_texture0, layer_sampler0, uv); }
    if (slot == 1u) { return textureSample(layer_texture1, layer_sampler1, uv); }
    if (slot == 2u) { return textureSample(layer_texture2, layer_sampler2, uv); }
    return textureSample(layer_texture3, layer_sampler3, uv);
}

fn layer_texture_cube(slot: u32, direction: vec3<f32>) -> vec4<f32> {
    if (slot == 0u) { return textureSample(layer_cube, layer_sampler0, direction, 0); }
    if (slot == 1u) { return textureSample(layer_cube, layer_sampler1, direction, 0); }
    if (slot == 2u) { return textureSample(layer_cube, layer_sampler2, direction, 0); }
    return textureSample(layer_cube, layer_sampler3, direction, 0);
}

fn layer_texture_volume(slot: u32, at: vec3<f32>) -> vec4<f32> {
    if (slot == 0u) { return textureSample(layer_volume, layer_sampler0, at); }
    if (slot == 1u) { return textureSample(layer_volume, layer_sampler1, at); }
    if (slot == 2u) { return textureSample(layer_volume, layer_sampler2, at); }
    return textureSample(layer_volume, layer_sampler3, at);
}
// #else
// A device that binds too few textures to a stage has no texture layers: a chain reads white.
fn layer_texture_2d(slot: u32, uv: vec2<f32>) -> vec4<f32> {
    return vec4<f32>(1.0);
}

fn layer_texture_cube(slot: u32, direction: vec3<f32>) -> vec4<f32> {
    return vec4<f32>(1.0);
}

fn layer_texture_volume(slot: u32, at: vec3<f32>) -> vec4<f32> {
    return vec4<f32>(1.0);
}
// #endif

// Layer `i`'s texel, as it is stored.
fn layer_sample(i: u32, info: vec4<u32>, input: VertexOutput, eye_normal: vec3<f32>, surface: Object) -> vec4<f32> {
    let kind = info.x & 3u;
    if (kind == 2u) {
        // The environment the surface reflects, in world space.
        return layer_texture_cube(i, to_world(reflect(normalize(input.eye), eye_normal)));
    }
    if (kind == 3u) { return layer_texture_volume(i, layer_coordinate(i, info, input, eye_normal, surface)); }
    return layer_texture_2d(i, layer_coordinate(i, info, input, eye_normal, surface).xy);
}

// One mode applied to the arguments: the rgb is the colour the mode makes, and the alpha the alpha it makes.
fn layer_operation(mode: u32, arg1: vec4<f32>, arg2: vec4<f32>, diffuse: vec4<f32>, factor: vec4<f32>) -> vec4<f32> {
    if (mode == 2u || mode == 18u) { return arg1; }
    if (mode == 19u || mode == 20u) { return arg2; }
    if (mode == 3u) { return arg1 * arg2 * 2.0; }
    if (mode == 4u) { return arg1 * arg2 * 4.0; }
    if (mode == 5u) { return arg1 + arg2; }
    if (mode == 6u) { return arg1 + arg2 - 0.5; }
    if (mode == 7u) { return (arg1 + arg2 - 0.5) * 2.0; }
    if (mode == 8u) { return arg1 + (1.0 - arg1) * arg2; }
    if (mode == 9u) { return arg1 - arg2; }
    if (mode == 10u) { return mix(arg2, arg1, diffuse.a); }
    if (mode == 11u) { return mix(arg2, arg1, arg1.a); }
    if (mode == 12u) { return mix(arg2, arg1, factor.a); }
    if (mode == 13u) { return mix(arg2, arg1, arg2.a); }
    if (mode == 14u) { return arg1 + arg1.a * arg2; }
    if (mode == 15u) { return (1.0 - arg1.a) * arg2 + arg1; }
    if (mode == 16u) {
        return vec4<f32>((1.0 - arg1.rgb) * arg2.rgb + arg1.a, (1.0 - arg1.a) * arg2.a + arg1.a);
    }
    if (mode == 17u) { return vec4<f32>(dot(arg1.rgb * 2.0 - 1.0, arg2.rgb * 2.0 - 1.0)); }
    return arg1 * arg2;
}

// The chain applied to `diffuse` (the colour so far as it starts) with `alpha`; `specular` is the colour SPECULAR names.  With
// `linear` the textures and FACTOR's colour are decoded from sRGB.  Called only where the draw has a chain.
fn texture_layered(diffuse: vec3<f32>, alpha: f32, specular: vec3<f32>, linear: bool, eye_normal: vec3<f32>,
                   input: VertexOutput, surface: Object) -> vec4<f32> {
    let start = vec4<f32>(diffuse, alpha);
    var factor = mapping.layer_factor;
    if (linear) { factor = vec4<f32>(srgb_to_linear(factor.rgb), factor.a); }
    var current = start;
    let count = min(mapping.layer_count.x, 4u);
    for (var i = 0u; i < count; i = i + 1u) {
        let info = mapping.layer_info[i];
        let source = info.z & 3u;
        var arg1: vec4<f32>;
        if (source == 1u) {
            arg1 = start;
        } else if (source == 2u) {
            arg1 = vec4<f32>(specular, alpha);
        } else if (source == 3u) {
            arg1 = factor;
        } else {
            // A layer with no texture to read is left out of the chain.
            if ((info.x & 3u) == 0u) { continue; }
            arg1 = layer_sample(i, info, input, eye_normal, surface);
            if (linear) { arg1 = vec4<f32>(srgb_to_linear(arg1.rgb), arg1.a); }
        }
        let function_code = (info.z >> 2u) & 3u;
        if (function_code == 1u) {
            arg1 = vec4<f32>(1.0) - arg1;
        } else if (function_code == 2u) {
            arg1.a = current.a;
        }
        let colour = layer_operation(info.y & 31u, arg1, current, start, factor);
        let opacity = layer_operation((info.y >> 5u) & 31u, arg1, current, start, factor);
        current = clamp(vec4<f32>(colour.rgb, opacity.a), vec4<f32>(0.0), vec4<f32>(1.0));
    }
    return current;
}

// --- X3D's texture projectors: _projectors_inc.glsl ---

// The colour the projectors cast at the eye-space point `eye_position`, whose eye-space normal is `eye_normal`: white where
// none falls.  A projector is out of reach where its bit (16 and up) of `lights_off` is set.
fn projected_color(eye_position: vec3<f32>, eye_normal: vec3<f32>, lights_off: u32) -> vec3<f32> {
    var found = vec3<f32>(1.0);
    let world = (frame.eye_to_world * vec4<f32>(eye_position, 1.0)).xyz;
    let normal = (frame.eye_to_world * vec4<f32>(eye_normal, 0.0)).xyz;
    let count = min(frame.projector_count.x, 4u);
    for (var i = 0u; i < count; i = i + 1u) {
        if ((lights_off & (1u << (16u + i))) != 0u) { continue; }
        let clip = frame.projector_matrices[i] * vec4<f32>(world, 1.0);
        if (clip.w <= 0.0) { continue; }
        let ndc = clip.xyz / clip.w;
        if (abs(ndc.x) > 1.0 || abs(ndc.y) > 1.0) { continue; }
        let bounds = u32(frame.projector_aims[i].w + 0.5);
        if ((bounds & 1u) != 0u && ndc.z < -1.0) { continue; }
        if ((bounds & 2u) != 0u && ndc.z > 1.0) { continue; }
        var toward = -frame.projector_aims[i].xyz;
        if (frame.projector_places[i].w > 0.5) { toward = frame.projector_places[i].xyz - world; }
        if (dot(normal, toward) <= 0.0) { continue; }
        let texel = textureSample(projector_images, environment_sampler, ndc.xy * 0.5 + vec2<f32>(0.5), i);
        found = found * mix(vec3<f32>(1.0), texel.rgb * frame.projector_colors[i].rgb,
                            clamp(texel.a * frame.projector_colors[i].a, 0.0, 1.0));
    }
    return found;
}

// --- KHR_materials_volume_scatter (pbr.frag's subsurfaceLight) ---

// The buffer the scattering draws were drawn into holds the light in rgb and the distance in front of the eye in a; its rows run
// down where `uv` has GL's, which run up.
fn scatter_load(uv: vec2<f32>) -> vec4<f32> {
    let size = textureDimensions(scatter_buffer);
    let at = frame.area.xy + vec2<f32>(uv.x, 1.0 - uv.y) * frame.area.zw;
    return textureLoad(scatter_buffer, clamp(vec2<i32>(floor(at)), vec2<i32>(0), vec2<i32>(size) - vec2<i32>(1)), 0);
}

// The eye-space point at buffer position `uv` and `in_front` of the eye, through the projection the buffer was drawn with.
fn scatter_view_position(uv: vec2<f32>, in_front: f32) -> vec3<f32> {
    let ndc = uv * 2.0 - vec2<f32>(1.0);
    let z = -in_front;
    let p = frame.projection;
    let w = p[2][3] * z + p[3][3];
    return vec3<f32>((ndc.x * w - p[2][0] * z - p[3][0]) / p[0][0], (ndc.y * w - p[2][1] * z - p[3][1]) / p[1][1], z);
}

fn burley_setup(radius: vec3<f32>) -> vec3<f32> {
    let a = vec3<f32>(1.0) - vec3<f32>(0.8);
    let s = vec3<f32>(1.9) - vec3<f32>(1.0) + 3.5 * (a * a);
    return 0.25 * INV_PI * radius / s;
}

fn burley_eval(d: vec3<f32>, r: f32) -> vec3<f32> {
    let third = exp(-r / (3.0 * d));
    return (third * third * third + third) / (4.0 * d);
}

// The light scattered many times that reaches the fragment at `eye` from around it, tinted by `diffuse_color`: the buffer read at
// the offsets of `scatter_samples`, weighted by the Burley profile over the distance between the points.
fn subsurface_light(multiscatter: vec3<f32>, diffuse_color: vec3<f32>, eye: vec3<f32>, distance_scale: f32) -> vec3<f32> {
    let scatter_distance = distance_scale * multiscatter;
    let max_color = max(max(scatter_distance.r, scatter_distance.g), scatter_distance.b);
    let clip = frame.projection * vec4<f32>(eye, 1.0);
    let uv = clip.xy / clip.w * 0.5 + vec2<f32>(0.5);
    let texel = 1.0 / frame.area.zw;
    let center = scatter_load(uv);
    if (center.a <= 0.0) { return vec3<f32>(0.0); }
    let here = scatter_view_position(uv, center.a);
    // The offset is a texel in clip space, half a texel in the buffer, as X_ITE measures it.
    let metres_per_pixel = distance(here, scatter_view_position(uv + vec2<f32>(0.5 * texel.x, 0.0), center.a));
    let reach = max_color / max(metres_per_pixel, 1e-8);
    if (reach <= 1.0) { return center.rgb * diffuse_color; }
    let d = burley_setup(max(vec3<f32>(scatter_samples[55].x), scatter_distance / max_color) * max_color);
    var total_weight = vec3<f32>(0.0);
    var total = vec3<f32>(0.0);
    for (var i = 0u; i < 55u; i = i + 1u) {
        let tap = scatter_samples[i];
        let at = uv + vec2<f32>(cos(tap.x), sin(tap.x)) * (tap.y * reach * texel.x);
        let found = scatter_load(at);
        if (found.a <= 0.0) { continue; }
        let weight = burley_eval(d, distance(scatter_view_position(at, found.a), here)) * tap.z;
        total_weight = total_weight + weight;
        total = total + weight * found.rgb;
    }
    return total / max(total_weight, vec3<f32>(1e-4)) * diffuse_color;
}

// The share of light scattered once rather than many times, for a multiscatter colour.
fn multi_to_single_scatter(multiscatter: vec3<f32>) -> vec3<f32> {
    let s = vec3<f32>(4.09712) + 4.20863 * multiscatter
          - sqrt(vec3<f32>(9.59217) + (vec3<f32>(41.6808) + 17.7126 * multiscatter) * multiscatter);
    return vec3<f32>(1.0) - s * s;
}

// The lit colour of a fragment of `surface`: a draw's own block, or one instance's record.  In the scatter pass it is the light
// the surface's diffuse transmission takes in with the distance in front of the eye, for the scatter buffer.
fn shade(input: VertexOutput, front: bool, surface: Object, scatter_pass: bool) -> vec4<f32> {
    let exposure = frame.display.x;
    let maps = u32(surface.params.z + 0.5);
    let flags = u32(mapping.x3d.x + 0.5);
    let phong = (flags & 128u) != 0u;
    let baked_light = (flags & 64u) != 0u;
    let document = frame.ambient.w > 0.5;
    let unlit = surface.flags.x > 0.5;
    let lights_off = u32(surface.scope.x + 0.5);
    environment_scoped_out = surface.scope.z > 0.5;
    // The state is the zero one, which reads as none of its effects, where the pipeline has none of its draws read it.
    var state: DrawState;
    if ((FEATURES & FEATURE_STATE) != 0u) { state = draw_states[u32(surface.scope.y + 0.5)]; }
    // The planes of X3D's ClipPlane: a fragment beyond one is where the clip distance of the vertices' interpolation is negative.
    var plane_count = 0u;
    if ((FEATURES & FEATURE_PLANES) != 0u) { plane_count = u32(state.flags.z + 0.5); }
    for (var plane = 0u; plane < plane_count; plane = plane + 1u) {
        if (dot(state.planes[plane], vec4<f32>(input.local, 1.0)) < 0.0) { discard; }
    }
    // The zones reaching the draw, weighed where the fragment is in the world.
    if ((FEATURES & FEATURE_MIRRORS) != 0u) { mirror_slot = u32(state.grid_ambient.w + 0.5); }
    if ((FEATURES & FEATURE_ZONES) != 0u) { zone_slot = u32(state.grid_direction.w + 0.5); }
    if (zone_slot > 0u) {
        zone_shares((frame.eye_to_world * vec4<f32>(input.eye, 1.0)).xyz, ibl_mode() > 1.5);
    }
    local_fog_mode = state.flags.x;
    local_fog = state.fog;
    has_fog_depth = state.flags.y > 0.5;
    vertex_fog_depth = input.fog_depth;
    // A document's Material and unlit colours are display values, lit in linear light only where the colour space is.
    var draw_linear = frame.display.z > 0.5;
    if (phong || (flags & 1024u) != 0u || (unlit && document)) { draw_linear = frame.x3d.y > 0.5; }
    // The face's own normal, from the eye-space position's derivatives; the window's rows run down, GL's up.
    let face_normal = normalize(cross(dpdy(input.eye), dpdx(input.eye)));
    // How much of the sheet a pixel covers, which the ripple's finest trains fade by.
    var footprint = 0.0;
    if ((FEATURES & FEATURE_WAVES) != 0u) { footprint = length(fwidth(input.surface)); }

    // Every map is read here, where the control flow depends on the uniform block alone.
    var base_texel = vec4<f32>(1.0);
    if ((maps & 1u) != 0u) {
        base_texel = textureSampleBias(base_texture, base_sampler, uv_for(0u, input.uv, input.uv1), frame.target_size.z);
    }
    var mr_texel = vec4<f32>(1.0);
    if ((maps & 2u) != 0u) {
        mr_texel = textureSampleBias(metallic_roughness_texture, metallic_roughness_sampler, uv_for(1u, input.uv, input.uv1), frame.target_size.z);
    }
    var normal_texel = vec3<f32>(0.5, 0.5, 1.0);
    if ((maps & 4u) != 0u) {
        normal_texel = textureSampleBias(normal_texture, normal_sampler, uv_for(2u, input.uv, input.uv1), frame.target_size.z).xyz;
    }
    var shade = 1.0;
    if ((maps & 8u) != 0u) {
        let occluded = textureSampleBias(occlusion_texture, occlusion_sampler, uv_for(3u, input.uv, input.uv1), frame.target_size.z).r;
        shade = 1.0 + surface.flags.y * (occluded - 1.0);
    }
    // Where the vertex colours are baked light, their alpha is how much of the environment still reaches the surface.
    if (baked_light && surface.params.w > 0.5) { shade = shade * input.color.a; }
    var glow = vec3<f32>(1.0);
    if ((maps & 16u) != 0u) {
        glow = textureSampleBias(emissive_texture, emissive_sampler, uv_for(4u, input.uv, input.uv1), frame.target_size.z).rgb;
        if (draw_linear) { glow = srgb_to_linear(glow); }
    }
    var baked = vec3<f32>(0.0);
    var light_texel = vec3<f32>(0.0);
    if ((maps & 32u) != 0u) {
        light_texel = textureSampleBias(light_texture, light_sampler, uv_for(5u, input.uv, input.uv1), frame.target_size.z).rgb;
        baked = light_texel * surface.emissive.w;
    }
    // The extension maps; white where the material has none.
    let transmission_texel = ext_texel(EXT_TRANSMISSION, input.uv, input.uv1);
    let iridescence_thickness_texel = ext_texel(EXT_IRIDESCENCE_THICKNESS, input.uv, input.uv1);
    let clearcoat_texel = ext_texel(EXT_CLEARCOAT, input.uv, input.uv1);
    let clearcoat_roughness_texel = ext_texel(EXT_CLEARCOAT_ROUGHNESS, input.uv, input.uv1);
    let thickness_texel = ext_texel(EXT_THICKNESS, input.uv, input.uv1);
    let anisotropy_texel = ext_texel(EXT_ANISOTROPY, input.uv, input.uv1);
    let specular_texel = ext_texel(EXT_SPECULAR, input.uv, input.uv1);
    let specular_color_texel = ext_texel(EXT_SPECULAR_COLOR, input.uv, input.uv1);
    let sheen_color_texel = ext_texel(EXT_SHEEN_COLOR, input.uv, input.uv1);
    let sheen_roughness_texel = ext_texel(EXT_SHEEN_ROUGHNESS, input.uv, input.uv1);
    let iridescence_texel = ext_texel(EXT_IRIDESCENCE, input.uv, input.uv1);
    let clearcoat_normal_texel = ext_texel(EXT_CLEARCOAT_NORMAL, input.uv, input.uv1);
    let translucency_color_texel = ext_texel(EXT_DIFFUSE_TRANSMISSION_COLOR, input.uv, input.uv1);
    let translucency_texel = ext_texel(EXT_DIFFUSE_TRANSMISSION, input.uv, input.uv1);
    let retroreflection_texel = ext_texel(EXT_RETROREFLECTION, input.uv, input.uv1);
    let multiscatter_texel = ext_texel(EXT_MULTISCATTER_COLOR, input.uv, input.uv1);

    var albedo = surface.base_color.rgb;
    var alpha = surface.base_color.a;
    if ((maps & 1u) != 0u) {
        var rgb = base_texel.rgb;
        if (draw_linear) { rgb = srgb_to_linear(rgb); }
        albedo = albedo * rgb;
        alpha = alpha * base_texel.a;
    }
    if (surface.params.w > 0.5) {
        if (!baked_light) { albedo = albedo * input.color.rgb; }
        alpha = alpha * input.color.a;
    }
    // X3D's MultiTexture, a cube map or a 3D texture, in place of the base map: the chain starts from the colour as Phong
    // reads it, or as the metallic-roughness model does in linear light.
    let layered = mapping.layer_count.x > 0u;
    let untextured_alpha = alpha;
    let facing = select(-normalize(input.normal), normalize(input.normal), front);
    var eye_facing = facing;
    if (frame.x3d.x > 0.5) { eye_facing = face_normal; }
    if (layered) {
        var start = albedo;
        var specular_start = vec3<f32>(1.0);
        if (phong) {
            start = surface.base_color.rgb;
            if (surface.params.w > 0.5) { start = input.color.rgb; }
            specular_start = mapping.specular.rgb;
        }
        let staged = texture_layered(start, alpha, specular_start, draw_linear, eye_facing, input, surface);
        albedo = staged.rgb;
        alpha = staged.a;
    }
    // X3D's texture projectors cast onto the diffuse colour.
    let projected = projected_color(input.eye, eye_facing, lights_off);
    if (!phong) { albedo = albedo * select(projected, srgb_to_linear(projected), draw_linear); }

    // FillProperties: a pixel on a hatch line is the hatch colour, and an unfilled polygon is drawn only there.
    let hatch_style = u32(mapping.hatch.w + 0.5);
    if (hatch_style > 0u && on_hatch(hatch_style, input.clip.xy)) { return vec4<f32>(mapping.hatch.rgb, 1.0); }
    if (mapping.layers.z != 0u) { discard; }

    if (alpha < surface.flags.w) { discard; }

    let eye_distance = length(input.eye);
    if (unlit) {
        return vec4<f32>(finish(select(albedo, albedo * exposure, document), document, eye_distance, draw_linear), alpha);
    }

    var n = normalize(input.normal);
    if (!front) { n = -n; }
    if (frame.x3d.x > 0.5) { n = face_normal; }
    if ((FEATURES & FEATURE_WAVES) != 0u) {
        // Water's fine ripple tilts the normal along the sheet's own axes (the normal matrix's x and z columns), per fragment.
        let ripple = wave_ripple(input.surface, footprint, state.wave0, state.wave1);
        if (ripple.x != 0.0 || ripple.y != 0.0) {
            let surface_x = (surface.normal_matrix * vec4<f32>(1.0, 0.0, 0.0, 0.0)).xyz;
            let surface_z = (surface.normal_matrix * vec4<f32>(0.0, 0.0, 1.0, 0.0)).xyz;
            n = normalize(n - ripple.x * surface_x - ripple.y * surface_z);
        }
    }
    let n_geom = n;
    var handedness = input.tangent.w;
    if (handedness == 0.0) { handedness = 1.0; }
    let has_tangent = length(input.tangent.xyz) > 0.0;
    if ((maps & 4u) != 0u && has_tangent) {
        let t = normalize(input.tangent.xyz - n * dot(n, input.tangent.xyz));
        let b = cross(n, t) * handedness;
        let tangent_normal = normal_texel * 2.0 - vec3<f32>(1.0);
        n = normalize(mat3x3<f32>(t, b, n) * vec3<f32>(tangent_normal.xy * surface.flags.z, tangent_normal.z));
    }
    // The clearcoat is a smooth layer of its own: it follows the geometry and its own normal map, not the base's.
    var n_coat = n_geom;
    if (ext_layer(EXT_CLEARCOAT_NORMAL) >= 0 && has_tangent) {
        let tc = normalize(input.tangent.xyz - n_geom * dot(n_geom, input.tangent.xyz));
        let bc = cross(n_geom, tc) * handedness;
        var coat_normal = clearcoat_normal_texel.xyz * 2.0 - vec3<f32>(1.0);
        coat_normal = vec3<f32>(coat_normal.xy * mapping.coat.z, coat_normal.z);
        n_coat = normalize(mat3x3<f32>(tc, bc, n_geom) * coat_normal);
    }
    let v = normalize(-input.eye);
    let n_dot_v = max(dot(n, v), 1e-4);
    // A mirror that shows only its reflection: nothing of the material is applied, and where there was nothing to mirror it shows the sky.
    if (mirror_slot > 0u && mirror_states[mirror_slot].flags.x > 0.5) {
        let sky = env_radiance(to_world(reflect(-v, n)), 0.0);
        return vec4<f32>(finish(planar_reflected(input.eye, sky, n, 0.0) * exposure, true, eye_distance, draw_linear), alpha);
    }
    let nc_dot_v = max(dot(n_coat, v), 1e-4);

    if (phong) {
        // X3D's equation on the colours as given: a texture multiplies the diffuse colour, or with Gouraud the whole result.
        var untextured = surface.base_color.rgb;
        if (surface.params.w > 0.5) { untextured = input.color.rgb; }
        var main_texture = vec3<f32>(1.0);
        if ((maps & 1u) != 0u) {
            main_texture = base_texel.rgb;
            if (draw_linear) { main_texture = srgb_to_linear(main_texture); }
        }
        let gouraud = frame.x3d.z > 0.5;
        var diffuse = untextured;
        if (!gouraud) {
            if (layered) { diffuse = albedo; } else { diffuse = untextured * main_texture; }
        }
        diffuse = select(projected, srgb_to_linear(projected), draw_linear) * diffuse;
        // The Material's ambient, shininess and specular maps are on the channels a Phong draw has no other use for.
        var ambient_material = mapping.x3d.y * diffuse;
        if ((maps & 32u) != 0u) {
            var ambient_texel = light_texel;
            if (draw_linear) { ambient_texel = srgb_to_linear(ambient_texel); }
            ambient_material = ambient_material * ambient_texel;
        }
        var shininess = mapping.x3d.z;
        if ((maps & 2u) != 0u) { shininess = shininess * mr_texel.a; }
        var specular_texel_colour = specular_color_texel.rgb;
        if (draw_linear) { specular_texel_colour = srgb_to_linear(specular_texel_colour); }
        let specular_material = mapping.specular.rgb * specular_texel_colour;
        let count = min(u32(frame.display.w + 0.5), MAX_LIGHTS);
        var lit = vec3<f32>(0.0);
        for (var i = 0u; i < count; i = i + 1u) {
            let light = frame.lights[i];
            if (i32(light.kind.x + 0.5) == 0 || (lights_off & (1u << i)) != 0u) { continue; }
            var shadow = 1.0;
            if (shadows.params.x > 0.5) { shadow = shadow_factor(i, input.eye, normalize(input.normal)); }
            lit = lit + phong_light(light, n, v, input.eye, diffuse, ambient_material, specular_material, shininess, shadow);
        }
        var color = surface.emissive.rgb * glow + shade * lit;
        if (gouraud) {
            if (layered) {
                // With Gouraud shading the lit colour goes through the chain.
                let staged = texture_layered(color, untextured_alpha, specular_material, draw_linear, eye_facing, input, surface);
                color = staged.rgb;
                alpha = staged.a;
            } else {
                color = color * main_texture;
            }
        }
        return vec4<f32>(finish(select(color, color * exposure, document), document, eye_distance, draw_linear), alpha);
    }

    var metallic = surface.params.x;
    var roughness_factor = surface.params.y;
    let specular_glossiness = (flags & 512u) != 0u;
    if (specular_glossiness) {
        // glTF's specular-glossiness workflow: no metal, a roughness of 1 less the glossiness, which the map's alpha scales.
        metallic = 0.0;
        roughness_factor = 1.0 - surface.params.y * specular_color_texel.a;
    } else if ((maps & 2u) != 0u) {
        roughness_factor = roughness_factor * mr_texel.g;
        metallic = metallic * mr_texel.b;
    }
    let roughness = clamp(roughness_factor, 0.04, 1.0);
    let alpha_r = roughness * roughness;

    // KHR_materials_anisotropy: the specular lobe stretched along a direction in the tangent plane.
    var anisotropy = mapping.anisotropy.z;
    var ani_t = vec3<f32>(0.0);
    var ani_b = vec3<f32>(0.0);
    var use_aniso = false;
    if (anisotropy != 0.0 && has_tangent) {
        var direction = mapping.anisotropy.xy;
        if (ext_layer(EXT_ANISOTROPY) >= 0) {
            let texel_direction = anisotropy_texel.rg * 2.0 - vec2<f32>(1.0);
            direction = vec2<f32>(direction.x * texel_direction.x - direction.y * texel_direction.y,
                                  direction.y * texel_direction.x + direction.x * texel_direction.y);
            anisotropy = anisotropy * anisotropy_texel.b;
        }
        let t0 = normalize(input.tangent.xyz - n * dot(n, input.tangent.xyz));
        let b0 = cross(n, t0) * handedness;
        let raw = direction.x * t0 + direction.y * b0;
        if (dot(raw, raw) > 1e-8 && dot(t0, t0) > 1e-8) {
            ani_t = normalize(raw);
            ani_b = normalize(cross(n, ani_t));
            use_aniso = anisotropy != 0.0 && dot(ani_b, ani_b) > 1e-8;
        }
    }

    // F0 from the index of refraction, tinted by the specular colour; the specular factor is the grazing reflectance.
    var specular_to_linear = specular_color_texel.rgb;
    var sheen_to_linear = sheen_color_texel.rgb;
    var translucency_to_linear = translucency_color_texel.rgb;
    if (draw_linear) {
        specular_to_linear = srgb_to_linear(specular_to_linear);
        sheen_to_linear = srgb_to_linear(sheen_to_linear);
        translucency_to_linear = srgb_to_linear(translucency_to_linear);
    }
    let specular_weight = mapping.specular.w * specular_texel.a;
    let specular_colour = mapping.specular.rgb * specular_to_linear;
    let sheen_colour = mapping.sheen.rgb * sheen_to_linear;
    let sheen_roughness = mapping.sheen.w * sheen_roughness_texel.a;
    let ior = mapping.glass.y;
    let ior_root = (ior - 1.0) / (ior + 1.0);
    let diel_f0 = min(select(ior_root * ior_root * specular_colour, specular_colour, specular_glossiness), vec3<f32>(1.0));
    var f0 = mix(diel_f0, albedo, metallic);
    let f90 = mix(specular_weight, 1.0, metallic);
    let iridescence = mapping.iridescence.x * iridescence_texel.r;
    if (iridescence > 0.0) {
        var film = mapping.iridescence.w;
        if (ext_layer(EXT_IRIDESCENCE_THICKNESS) >= 0) {
            film = mix(mapping.iridescence.z, mapping.iridescence.w, iridescence_thickness_texel.g);
        }
        let fresnel = eval_iridescence(1.0, mapping.iridescence.y, n_dot_v, film, f0);
        let film_f0 = clamp(schlick_to_f0(fresnel, n_dot_v), vec3<f32>(0.0), vec3<f32>(1.0));
        f0 = mix(f0, film_f0, iridescence);
    }
    let coat = mapping.coat.x * clearcoat_texel.r;
    let coat_roughness = mapping.coat.y * clearcoat_roughness_texel.g;
    let retro = mapping.coat.w * retroreflection_texel.r;
    let translucency = mapping.translucency.w * translucency_texel.a;
    let translucency_tint = mapping.translucency.rgb * translucency_to_linear;
    var transmit = translucency_tint;
    if (mapping.attenuation.w > 0.0) { transmit = transmit * mapping.attenuation.rgb; }

    // KHR_materials_volume_scatter: the light scattered once leaves the back lobes, and the scatter buffer takes what scatters many times.
    let volume_scatter = (flags & 256u) != 0u;
    var multiscatter = mapping.scatter.rgb;
    if (ext_layer(EXT_MULTISCATTER_COLOR) >= 0) {
        multiscatter = multiscatter * select(multiscatter_texel.rgb, srgb_to_linear(multiscatter_texel.rgb), draw_linear);
    }
    var single_scatter = vec3<f32>(0.0);
    var back_share = vec3<f32>(1.0);
    var volume_attenuation = vec3<f32>(1.0);
    if (volume_scatter) {
        single_scatter = multi_to_single_scatter(multiscatter);
        back_share = vec3<f32>(1.0) - single_scatter;
        if (mapping.attenuation.w > 0.0) {
            let model_scale = (length(surface.model_view[0].xyz) + length(surface.model_view[1].xyz)
                               + length(surface.model_view[2].xyz)) / 3.0;
            let sigma = -log(clamp(mapping.attenuation.rgb, vec3<f32>(1e-4), vec3<f32>(1.0))) / mapping.attenuation.w;
            volume_attenuation = exp(-sigma * (mapping.glass.z * thickness_texel.g * model_scale));
        }
    }
    var scatter_light = vec3<f32>(0.0);

    var diffuse_sum = vec3<f32>(0.0);
    var specular_sum = vec3<f32>(0.0);
    var sheen_sum = vec3<f32>(0.0);
    let count = select(min(u32(frame.display.w + 0.5), MAX_LIGHTS), 0u, GBUFFER_ONLY != 0u);
    for (var i = 0u; i < count; i = i + 1u) {
        let light = frame.lights[i];
        let kind = i32(light.kind.x + 0.5);
        if (kind == 0 || (lights_off & (1u << i)) != 0u) { continue; }
        var l: vec3<f32>;
        var attenuation = 1.0;
        if (kind == 1) {
            l = normalize(-light.direction.xyz);
        } else {
            let to_light = light.position.xyz - input.eye;
            let dist = length(to_light);
            l = to_light / max(dist, 1e-4);
            let a = light.attenuation.xyz;
            attenuation = 1.0 / max(a.x + a.y * dist + a.z * dist * dist, max(light.kind.w, 1e-4));
            if (light.attenuation.w > 0.0) {
                attenuation = attenuation * clamp(1.0 - pow(dist / light.attenuation.w, 4.0), 0.0, 1.0);
            }
            if (light.kind.z > 0.0 && dist > light.kind.z) { attenuation = 0.0; }
            if (kind == 3) { attenuation = attenuation * spot_attenuation(light, l); }
        }
        let n_dot_l = max(dot(n, l), 0.0);
        if (attenuation <= 0.0) { continue; }
        var shadow = 1.0;
        if (shadows.params.x > 0.5 && (n_dot_l > 0.0 || translucency > 0.0)) {
            shadow = shadow_factor(i, input.eye, normalize(input.normal));
        }
        let radiance_base = light.color.rgb * light.kind.y * attenuation * shadow;
        // KHR_materials_diffuse_transmission: light on the far side scatters through, driven by the back-facing cosine.
        if (translucency > 0.0) {
            let n_dot_l_back = max(dot(-n, l), 0.0);
            diffuse_sum = diffuse_sum + transmit * translucency * INV_PI * n_dot_l_back * radiance_base * back_share;
            if (scatter_pass) {
                // What enters the volume: lit from the front by the single scatter, and from behind through the volume.
                let inside = translucency_tint * INV_PI * radiance_base * single_scatter
                             * (n_dot_l + n_dot_l_back * volume_attenuation * (vec3<f32>(1.0) - single_scatter));
                scatter_light = scatter_light + inside * translucency
                                * (vec3<f32>(1.0) - f_schlick(max(dot(normalize(l + v), v), 0.0), diel_f0, f90));
            }
        }
        if (n_dot_l <= 0.0) { continue; }
        let h = normalize(l + v);
        let n_dot_h = max(dot(n, h), 0.0);
        let v_dot_h = max(dot(h, v), 0.0);
        var d: f32;
        var vis: f32;
        var at = 0.0;
        var ab = 0.0;
        if (use_aniso) {
            at = max(alpha_r * (1.0 + anisotropy), 1e-5);
            ab = max(alpha_r * (1.0 - anisotropy), 1e-5);
            d = d_ggx_anisotropic(n_dot_h, dot(ani_t, h), dot(ani_b, h), at, ab);
            vis = v_ggx_anisotropic(n_dot_l, n_dot_v, dot(ani_t, v), dot(ani_b, v), dot(ani_t, l), dot(ani_b, l), at, ab);
        } else {
            d = d_ggx(n_dot_h, alpha_r);
            vis = v_smith_ggx_correlated(n_dot_v, n_dot_l, alpha_r);
        }
        let f = f_schlick(v_dot_h, f0, f90);
        var spec = d * vis * f;
        var kd = (vec3<f32>(1.0) - f) * (1.0 - metallic);
        if (retro > 0.0) {
            // The view mirrored about the normal: the half vector and the Fresnel are the mirrored view's.
            let vr = reflect(-v, n);
            let hr = normalize(l + vr);
            var dr: f32;
            if (use_aniso) {
                dr = d_ggx_anisotropic(max(dot(n, hr), 0.0), dot(ani_t, hr), dot(ani_b, hr), at, ab);
            } else {
                dr = d_ggx(max(dot(n, hr), 0.0), alpha_r);
            }
            let fr = f_schlick(max(dot(vr, hr), 0.0), f0, f90);
            spec = mix(spec, dr * vis * fr, retro);
            kd = mix(kd, (vec3<f32>(1.0) - fr) * (1.0 - metallic), retro);
        }
        var diffuse = kd * albedo * INV_PI * (1.0 - translucency);
        if (any(sheen_colour != vec3<f32>(0.0))) {
            let sr = clamp(sheen_roughness, 0.0, 1.0);
            sheen_sum = sheen_sum + sheen_colour * d_charlie(sr, n_dot_h) * v_sheen(n_dot_l, n_dot_v, sr)
                        * radiance_base * n_dot_l;
        }
        if (coat > 0.0) {
            // A second smooth GGX lobe over the surface, driven by the coat's own normal.
            let cc_r = clamp(coat_roughness, 0.04, 1.0);
            let cc_alpha = cc_r * cc_r;
            let nc_dot_l = max(dot(n_coat, l), 0.0);
            let nc_dot_h = max(dot(n_coat, h), 0.0);
            let cc_d = d_ggx(nc_dot_h, cc_alpha);
            let cc_vis = v_smith_ggx_correlated(nc_dot_v, nc_dot_l, cc_alpha);
            let cc_f = 0.04 + 0.96 * pow(clamp(1.0 - v_dot_h, 0.0, 1.0), 5.0);
            let cc_spec = cc_d * cc_vis * cc_f * nc_dot_l;
            let cc_att = 1.0 - coat * cc_f;
            diffuse = diffuse * cc_att;
            spec = spec * cc_att + vec3<f32>(cc_spec * coat / max(n_dot_l, 1e-4));
        }
        let radiance = radiance_base * n_dot_l;
        diffuse_sum = diffuse_sum + diffuse * radiance;
        specular_sum = specular_sum + spec * radiance;
    }

    // The environment: the reflection of the sky bends toward the anisotropy bitangent.
    var reflect_n = n;
    if (use_aniso) {
        let ani_tangent = cross(ani_b, v);
        if (dot(ani_tangent, ani_tangent) > 1e-8) {
            let ani_normal = normalize(cross(ani_tangent, ani_b));
            let bend = 1.0 - anisotropy * (1.0 - roughness);
            reflect_n = normalize(mix(ani_normal, n, bend));
        }
    }
    let n_world = to_world(n);
    let r_world = to_world(reflect(-v, reflect_n));
    var ambient = env_irradiance(n_world) * albedo * (1.0 - metallic) * shade;
    var irradiance_back = vec3<f32>(0.0);
    if (translucency > 0.0) { irradiance_back = env_irradiance(-n_world); }
    var reflection = vec3<f32>(0.0);
    var ibl_weight = vec3<f32>(0.0);
    let fill = frame.ibl.z;
    if (ibl_mode() > 0.5) {
        var ab_table: vec2<f32>;
        if (ibl_mode() > 1.5) {
            ab_table = textureSampleLevel(brdf_table, environment_sampler, vec2<f32>(n_dot_v, roughness), 0.0).rg;
        } else {
            ab_table = env_brdf_approx(n_dot_v, roughness);
        }
        let radiance = planar_reflected(input.eye, env_radiance(r_world, roughness) * mix(fill, 1.0, metallic), n, roughness);
        ibl_weight = f0 * ab_table.x + f90 * ab_table.y;
        reflection = radiance * ibl_weight * shade;
        if (retro > 0.0) {
            // Mirrored, the reflection is the light arriving from the eye's side.
            let back_direction = to_world(reflect(reflect(-v, reflect_n), reflect_n));
            let back = env_radiance(back_direction, roughness) * mix(fill, 1.0, metallic);
            reflection = mix(reflection, back * (f0 * ab_table.x + f90 * ab_table.y) * shade, retro);
        }
    }
    if ((maps & 32u) != 0u) {
        let baked_ab = env_brdf_approx(n_dot_v, roughness);
        ambient = ambient + baked * albedo * (1.0 - metallic) * shade;
        reflection = reflection + baked * (f0 * baked_ab.x + f90 * baked_ab.y) * shade;
        irradiance_back = irradiance_back + baked;
    }
    // The baked grid lights what a lightmap does not reach (pbr.frag: the directional half is shaded by the normal).
    if (state.flags.w > 0.5 && (maps & 32u) == 0u) {
        let grid_light = state.grid_ambient.rgb + state.grid_directional.rgb * max(dot(n_world, state.grid_direction.xyz), 0.0);
        let grid_ab = env_brdf_approx(n_dot_v, roughness);
        ambient = ambient + grid_light * albedo * (1.0 - metallic) * shade;
        reflection = reflection + grid_light * (f0 * grid_ab.x + f90 * grid_ab.y) * shade;
        irradiance_back = irradiance_back + grid_light;
    }
    if (translucency > 0.0) {
        // The environment behind the surface comes through in place of some of the reflected diffuse light.
        ambient = ambient * (1.0 - translucency)
                  + transmit * translucency * (1.0 - metallic) * shade * irradiance_back * back_share;
        if (scatter_pass) {
            let scatter_table = env_brdf_approx(n_dot_v, roughness);
            scatter_light = scatter_light + translucency_tint * translucency * single_scatter
                            * (env_irradiance(n_world) + irradiance_back * volume_attenuation * (vec3<f32>(1.0) - single_scatter))
                            * (vec3<f32>(1.0) - (diel_f0 * scatter_table.x + f90 * scatter_table.y));
        }
    }
    if (scatter_pass) { return vec4<f32>(scatter_light, -input.eye.z); }
    if (coat > 0.0) {
        let coat_direction = to_world(reflect(-v, n_coat));
        var coat_environment: vec3<f32>;
        if (ibl_mode() > 0.5) {
            coat_environment = env_radiance(coat_direction, coat_roughness);
        } else {
            coat_environment = mix(env_color(coat_direction), vec3<f32>(0.5, 0.52, 0.55), coat_roughness * 0.8)
                               * frame.ibl.y * zone_all;
        }
        let coat_f = 0.04 + 0.96 * pow(clamp(1.0 - nc_dot_v, 0.0, 1.0), 5.0);
        let coat_attenuation = 1.0 - coat * coat_f;
        ambient = ambient * coat_attenuation;
        reflection = reflection * coat_attenuation + coat_environment * coat_f * coat;
    }

    // The terms enter the colour multiplied by the exposure, which the screen-space passes take out of it.
    g_colour = albedo * (1.0 - metallic);
    g_normal = encode_normal_octahedral(n);
    g_surface = vec4<f32>(roughness, metallic, select(1.0, 5.0, mirror_slot > 0u) / 255.0,
                          clamp(dot(albedo, vec3<f32>(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
    g_diffuse = ambient * exposure;
    g_specular = reflection * exposure;
    g_weight = ibl_weight;

    var diffuse_term = ambient + diffuse_sum;
    var specular_term = reflection + specular_sum;
    if (any(sheen_colour != vec3<f32>(0.0))) {
        // The base layer gives up the sheen's directional albedo, and the sheen lights from the environment too.
        let sr = clamp(sheen_roughness, 0.0, 1.0);
        var sheen_albedo: f32;
        if (ibl_mode() > 1.5) {
            sheen_albedo = textureSampleLevel(brdf_table, environment_sampler, vec2<f32>(n_dot_v, sr), 0.0).b;
        } else {
            sheen_albedo = mix(0.04, 0.72, sr) * (1.0 - 0.4 * n_dot_v);
        }
        let sheen_radiance = env_radiance(to_world(reflect(-v, n)), sr);
        let sheen_peak = max(max(sheen_colour.r, sheen_colour.g), sheen_colour.b);
        let sheen_scaling = 1.0 - sheen_peak * sheen_albedo;
        diffuse_term = diffuse_term * sheen_scaling;
        specular_term = specular_term * sheen_scaling;
        specular_term = specular_term + sheen_sum + sheen_colour * sheen_radiance * sheen_albedo * shade;
    }
    let transmission = mapping.glass.x * transmission_texel.r;
    if (transmission > 0.0) {
        diffuse_term = mix(diffuse_term, transmitted_light(
            n, v, input.eye, albedo, roughness, f0, f90, n_dot_v, thickness_texel.g, surface), transmission);
    }
    var emitted = surface.emissive.rgb * glow;
    // Light worked out when the world was built is added to the surface as emission.
    if (baked_light && surface.params.w > 0.5) { emitted = emitted + albedo * input.color.rgb; }
    var color = diffuse_term + specular_term + emitted;
    if (volume_scatter) {
        // The light scattered many times around the fragment, which the buffer holds (nothing where the draw reads none).
        let coat_reflectance = 0.04 + 0.96 * pow(clamp(1.0 - nc_dot_v, 0.0, 1.0), 5.0);
        color = color + subsurface_light(multiscatter, translucency_tint, input.eye, mapping.scatter.w) * (1.0 - metallic)
                * (1.0 - coat * coat_reflectance) * (1.0 - iridescence) * (1.0 - mapping.glass.x * transmission_texel.r);
    }
    color = color * exposure;
    return vec4<f32>(finish(color, true, eye_distance, draw_linear), alpha);
}
