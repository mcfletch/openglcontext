struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct _Array_std140_matrixx3Cfloatx2C4x2C4x3E4_0
{
    @align(16) data_1 : array<_MatrixStorage_float4x4_ColMajorstd140_0, i32(4)>,
};

struct Frame_std140_0
{
    @align(16) projection_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) ambient_0 : vec4<f32>,
    @align(16) display_0 : vec4<f32>,
    @align(16) fog_0 : vec4<f32>,
    @align(16) extras_0 : vec4<f32>,
    @align(16) ibl_0 : vec4<f32>,
    @align(16) eye_to_world_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) x3d_0 : vec4<f32>,
    @align(16) light_info_0 : vec4<u32>,
    @align(16) projector_matrices_0 : _Array_std140_matrixx3Cfloatx2C4x2C4x3E4_0,
    @align(16) projector_colors_0 : array<vec4<f32>, i32(4)>,
    @align(16) projector_places_0 : array<vec4<f32>, i32(4)>,
    @align(16) projector_aims_0 : array<vec4<f32>, i32(4)>,
    @align(16) projector_count_0 : vec4<u32>,
    @align(16) area_0 : vec4<f32>,
    @align(16) target_size_0 : vec4<f32>,
    @align(16) fill_0 : vec4<f32>,
    @align(16) weather_0 : array<vec4<f32>, i32(2)>,
};

@binding(0) @group(0) var<uniform> frame_0 : Frame_std140_0;
struct Object_std140_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) normal_matrix_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) base_color_0 : vec4<f32>,
    @align(16) emissive_0 : vec4<f32>,
    @align(16) params_0 : vec4<f32>,
    @align(16) flags_0 : vec4<f32>,
    @align(16) scope_0 : vec4<f32>,
};

@binding(0) @group(1) var<uniform> object_0 : Object_std140_0;
struct DrawState_std430_0
{
    @align(16) fog_1 : vec4<f32>,
    @align(16) flags_1 : vec4<f32>,
    @align(16) grid_ambient_0 : vec4<f32>,
    @align(16) grid_directional_0 : vec4<f32>,
    @align(16) grid_direction_0 : vec4<f32>,
    @align(16) planes_0 : array<vec4<f32>, i32(8)>,
    @align(16) wave0_0 : vec4<f32>,
    @align(16) wave1_0 : vec4<f32>,
    @align(16) card_0 : vec4<f32>,
};

@binding(31) @group(1) var<storage, read> draw_states_0 : array<DrawState_std430_0>;

struct Mapping_std140_0
{
    @align(16) codes_0 : vec4<u32>,
    @align(16) rows_0 : array<vec4<f32>, i32(8)>,
    @align(16) glass_0 : vec4<f32>,
    @align(16) attenuation_0 : vec4<f32>,
    @align(16) layers_0 : vec4<u32>,
    @align(16) coat_0 : vec4<f32>,
    @align(16) sheen_0 : vec4<f32>,
    @align(16) specular_0 : vec4<f32>,
    @align(16) iridescence_0 : vec4<f32>,
    @align(16) anisotropy_0 : vec4<f32>,
    @align(16) translucency_0 : vec4<f32>,
    @align(16) x3d_1 : vec4<f32>,
    @align(16) hatch_0 : vec4<f32>,
    @align(16) scatter_0 : vec4<f32>,
    @align(16) layer_count_0 : vec4<u32>,
    @align(16) layer_info_0 : array<vec4<u32>, i32(4)>,
    @align(16) layer_rows_0 : array<vec4<f32>, i32(12)>,
    @align(16) layer_parameters_0 : array<vec4<f32>, i32(8)>,
    @align(16) layer_factor_0 : vec4<f32>,
    @align(16) layer_box_low_0 : vec4<f32>,
    @align(16) layer_box_size_0 : vec4<f32>,
    @align(16) layer_generator_0 : vec4<u32>,
    @align(16) layer_generator_parameters_0 : array<vec4<f32>, i32(2)>,
};

@binding(1) @group(1) var<uniform> mapping_0 : Mapping_std140_0;
struct _MatrixStorage_float4x4_ColMajorstd430_0
{
    @align(16) data_2 : array<vec4<f32>, i32(4)>,
};

struct Object_std430_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd430_0,
    @align(16) normal_matrix_0 : _MatrixStorage_float4x4_ColMajorstd430_0,
    @align(16) base_color_0 : vec4<f32>,
    @align(16) emissive_0 : vec4<f32>,
    @align(16) params_0 : vec4<f32>,
    @align(16) flags_0 : vec4<f32>,
    @align(16) scope_0 : vec4<f32>,
};

@binding(14) @group(1) var<storage, read> instances_0 : array<Object_std430_0>;

@binding(30) @group(1) var<storage, read> joint_palette_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

@binding(19) @group(1) var<storage, read> wire_indices_0 : array<u32>;

@binding(18) @group(1) var<storage, read> wire_vertices_0 : array<f32>;

@binding(35) @group(1) var<storage, read> wire_skin_0 : array<f32>;

@binding(2) @group(1) var base_texture_0 : texture_2d<f32>;

@binding(8) @group(1) var base_sampler_0 : sampler;

struct CasterView_std430_0
{
    @align(16) view_0 : _MatrixStorage_float4x4_ColMajorstd430_0,
    @align(16) joint_0 : vec4<f32>,
};

@binding(15) @group(1) var<storage, read> caster_views_0 : array<CasterView_std430_0>;

@binding(1) @group(0) var<storage, read> motion_table_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

@binding(2) @group(0) var<storage, read> previous_palette_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

@binding(3) @group(0) var<storage, read> instance_before_0 : array<_MatrixStorage_float4x4_ColMajorstd430_0>;

struct _Array_std430_matrixx3Cfloatx2C4x2C4x3E4_0
{
    @align(16) data_3 : array<_MatrixStorage_float4x4_ColMajorstd430_0, i32(4)>,
};

struct ZoneState_std430_0
{
    @align(16) count_0 : vec4<f32>,
    @align(16) kinds_0 : vec4<f32>,
    @align(16) to_local_0 : _Array_std430_matrixx3Cfloatx2C4x2C4x3E4_0,
    @align(16) shape_0 : array<vec4<f32>, i32(4)>,
    @align(16) light_0 : array<vec4<f32>, i32(4)>,
};

@binding(32) @group(1) var<storage, read> zone_states_0 : array<ZoneState_std430_0>;

@binding(3) @group(1) var metallic_roughness_texture_0 : texture_2d<f32>;

@binding(9) @group(1) var metallic_roughness_sampler_0 : sampler;

@binding(4) @group(1) var normal_texture_0 : texture_2d<f32>;

@binding(10) @group(1) var normal_sampler_0 : sampler;

@binding(5) @group(1) var occlusion_texture_0 : texture_2d<f32>;

@binding(11) @group(1) var occlusion_sampler_0 : sampler;

@binding(6) @group(1) var emissive_texture_0 : texture_2d<f32>;

@binding(12) @group(1) var emissive_sampler_0 : sampler;

@binding(7) @group(1) var light_texture_0 : texture_2d<f32>;

@binding(13) @group(1) var light_sampler_0 : sampler;

@binding(16) @group(1) var extension_maps_0 : texture_2d_array<f32>;

@binding(17) @group(1) var extension_sampler_0 : sampler;

@binding(28) @group(1) var layer_cube_0 : texture_cube_array<f32>;

@binding(24) @group(1) var layer_sampler0_0 : sampler;

@binding(25) @group(1) var layer_sampler1_0 : sampler;

@binding(26) @group(1) var layer_sampler2_0 : sampler;

@binding(27) @group(1) var layer_sampler3_0 : sampler;

@binding(29) @group(1) var layer_volume_0 : texture_3d<f32>;

@binding(20) @group(1) var layer_texture0_0 : texture_2d<f32>;

@binding(21) @group(1) var layer_texture1_0 : texture_2d<f32>;

@binding(22) @group(1) var layer_texture2_0 : texture_2d<f32>;

@binding(23) @group(1) var layer_texture3_0 : texture_2d<f32>;

@binding(5) @group(3) var projector_images_0 : texture_2d_array<f32>;

@binding(3) @group(3) var environment_sampler_0 : sampler;

struct MirrorState_std430_0
{
    @align(16) to_clip_0 : _MatrixStorage_float4x4_ColMajorstd430_0,
    @align(16) tile_0 : vec4<f32>,
    @align(16) bounds_0 : vec4<f32>,
    @align(16) normal_0 : vec4<f32>,
    @align(16) flags_2 : vec4<f32>,
};

@binding(33) @group(1) var<storage, read> mirror_states_0 : array<MirrorState_std430_0>;

@binding(1) @group(3) var prefilter_map_0 : texture_cube_array<f32>;

@binding(8) @group(3) var planar_atlas_0 : texture_2d<f32>;

@binding(5) @group(0) var<storage, read> tile_lists_0 : array<u32>;

struct _Array_std140_matrixx3Cfloatx2C4x2C4x3E16_0
{
    @align(16) data_4 : array<_MatrixStorage_float4x4_ColMajorstd140_0, i32(16)>,
};

struct Shadows_std140_0
{
    @align(16) params_1 : vec4<f32>,
    @align(16) info_0 : array<vec4<f32>, i32(4)>,
    @align(16) fades_0 : array<vec4<f32>, i32(4)>,
    @align(16) splits_0 : array<vec4<f32>, i32(4)>,
    @align(16) matrices_0 : _Array_std140_matrixx3Cfloatx2C4x2C4x3E16_0,
    @align(16) biases_0 : array<vec4<f32>, i32(16)>,
    @align(16) cube_centres_0 : array<vec4<f32>, i32(4)>,
    @align(16) cube_ranges_0 : array<vec4<f32>, i32(4)>,
};

@binding(0) @group(2) var<uniform> shadows_0 : Shadows_std140_0;
struct Light_std430_0
{
    @align(16) kind_0 : vec4<f32>,
    @align(16) color_0 : vec4<f32>,
    @align(16) position_0 : vec4<f32>,
    @align(16) direction_0 : vec4<f32>,
    @align(16) attenuation_1 : vec4<f32>,
    @align(16) spot_0 : vec4<f32>,
};

@binding(4) @group(0) var<storage, read> light_list_0 : array<Light_std430_0>;

@binding(1) @group(2) var shadow_maps_0 : texture_depth_2d_array;

@binding(2) @group(2) var shadow_sampler_0 : sampler_comparison;

@binding(3) @group(2) var shadow_cubes_0 : texture_depth_cube_array;

@binding(0) @group(3) var irradiance_map_0 : texture_cube_array<f32>;

@binding(2) @group(3) var brdf_table_0 : texture_2d<f32>;

@binding(4) @group(3) var backdrop_map_0 : texture_2d<f32>;

@binding(6) @group(3) var scatter_buffer_0 : texture_2d<f32>;

struct ScatterSamples_std140_0
{
    @align(16) taps_0 : array<vec4<f32>, i32(56)>,
};

@binding(7) @group(3) var<uniform> scatter_samples_0 : ScatterSamples_std140_0;
@id(0) override FEATURES_0 : u32 = u32(15);

@id(3) override TRACED_TERMS_0 : u32 = u32(0);

@id(1) override GBUFFER_ONLY_0 : u32 = u32(0);

@id(40) override WEATHER_0 : u32 = u32(0);

var<private> RIPPLE_TRAINS_0 : array<vec3<f32>, i32(6)> = array<vec3<f32>, i32(6)>( vec3<f32>(0.0f, 1.0f, 1.0f), vec3<f32>(0.89999997615814209f, 0.80000001192092896f, 0.73000001907348633f), vec3<f32>(-0.69999998807907104f, 0.60000002384185791f, 0.52999997138977051f), vec3<f32>(2.09999990463256836f, 0.5f, 1.37000000476837158f), vec3<f32>(-1.89999997615814209f, 0.44999998807907104f, 0.40999999642372131f), vec3<f32>(0.34999999403953552f, 0.34999999403953552f, 1.83000004291534424f) );
var<private> GUST_TRAINS_0 : array<vec2<f32>, i32(2)> = array<vec2<f32>, i32(2)>( vec2<f32>(0.40000000596046448f, 23.0f), vec2<f32>(-1.29999995231628418f, 37.0f) );
var<private> QUAD_CORNERS_0 : array<vec2<f32>, i32(6)> = array<vec2<f32>, i32(6)>( vec2<f32>(-0.5f, -0.5f), vec2<f32>(0.5f, -0.5f), vec2<f32>(0.5f, 0.5f), vec2<f32>(-0.5f, -0.5f), vec2<f32>(0.5f, 0.5f), vec2<f32>(-0.5f, 0.5f) );
var<private> WAVE_TRAINS_0 : array<vec3<f32>, i32(3)> = array<vec3<f32>, i32(3)>( vec3<f32>(0.0f, 1.0f, 1.0f), vec3<f32>(0.62000000476837158f, 0.55000001192092896f, 0.61000001430511475f), vec3<f32>(-1.12999999523162842f, 0.34000000357627869f, 1.47000002861022949f) );
struct vertexOutput_0
{
    @invariant @builtin(position) output_0 : vec4<f32>,
};

var<private> local_fog_mode_0 : f32;

fn _S1() -> vec4<f32>
{
    return vec4<f32>(0.0f);
}

var<private> local_fog_0 : vec4<f32>;

var<private> has_fog_depth_0 : bool;

var<private> vertex_fog_depth_0 : f32;

var<private> environment_scoped_out_0 : bool;

var<private> mirror_slot_0 : u32;

var<private> zone_slot_0 : u32;

var<private> zone_scene_0 : f32;

var<private> zone_all_0 : f32;

var<private> zone_count_0 : u32;

fn _S2( _S3 : ptr<function, array<f32, i32(4)>>)
{
    (*_S3)[i32(0)] = 0.0f;
    (*_S3)[i32(1)] = 0.0f;
    (*_S3)[i32(2)] = 0.0f;
    (*_S3)[i32(3)] = 0.0f;
    return;
}

var<private> zone_share_0 : array<f32, i32(4)>;

var<private> mapped_lights_0 : u32;

var<private> mapped_late_0 : bool;

fn _S4() -> vec3<f32>
{
    return vec3<f32>(0.0f);
}

var<private> g_colour_0 : vec3<f32>;

fn _S5() -> vec2<f32>
{
    return vec2<f32>(0.0f);
}

var<private> g_normal_0 : vec2<f32>;

fn _S6() -> vec4<f32>
{
    return vec4<f32>(0.0f);
}

var<private> g_surface_0 : vec4<f32>;

fn _S7() -> vec3<f32>
{
    return vec3<f32>(0.0f);
}

var<private> g_diffuse_0 : vec3<f32>;

fn _S8() -> vec3<f32>
{
    return vec3<f32>(0.0f);
}

var<private> g_specular_0 : vec3<f32>;

fn _S9() -> vec3<f32>
{
    return vec3<f32>(0.0f);
}

var<private> g_weight_0 : vec3<f32>;

@vertex
fn depth_reset_vertex(@builtin(vertex_index) index_0 : u32) -> vertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S10 : array<f32, i32(4)>;
    _S2(&(_S10));
    zone_share_0 = _S10;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S11 : vertexOutput_0 = vertexOutput_0( vec4<f32>(vec2<f32>(f32((((index_0 << (u32(1)))) & (u32(2)))), f32((index_0 & (u32(2))))) * vec2<f32>(2.0f) - vec2<f32>(1.0f), 1.0f, 1.0f) );
    return _S11;
}

struct pixelOutput_0
{
    @location(0) output_1 : vec4<f32>,
};

@fragment
fn fill_fragment() -> pixelOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S12 : array<f32, i32(4)>;
    _S2(&(_S12));
    zone_share_0 = _S12;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S13 : pixelOutput_0 = pixelOutput_0( frame_0.fill_0 );
    return _S13;
}

struct MappedInput_0
{
     position_1 : vec3<f32>,
     normal_1 : vec3<f32>,
     uv_0 : vec2<f32>,
     color_1 : vec4<f32>,
     tangent_0 : vec4<f32>,
     uv1_0 : vec2<f32>,
     uv3_0 : vec4<f32>,
     fog_depth_0 : f32,
};

fn MappedInput_x24init_0( position_2 : vec3<f32>,  normal_2 : vec3<f32>,  uv_1 : vec2<f32>,  color_2 : vec4<f32>,  tangent_1 : vec4<f32>,  uv1_1 : vec2<f32>,  uv3_1 : vec4<f32>,  fog_depth_1 : f32) -> MappedInput_0
{
    var _S14 : MappedInput_0;
    _S14.position_1 = position_2;
    _S14.normal_1 = normal_2;
    _S14.uv_0 = uv_1;
    _S14.color_1 = color_2;
    _S14.tangent_0 = tangent_1;
    _S14.uv1_0 = uv1_1;
    _S14.uv3_0 = uv3_1;
    _S14.fog_depth_0 = fog_depth_1;
    return _S14;
}

fn unmapped_0( position_3 : vec3<f32>,  normal_3 : vec3<f32>,  uv_2 : vec2<f32>,  color_3 : vec4<f32>) -> MappedInput_0
{
    var _S15 : vec3<f32> = vec3<f32>(0.0f);
    var _S16 : vec2<f32> = vec2<f32>(0.0f);
    var _S17 : vec4<f32> = vec4<f32>(0.0f);
    var result_0 : MappedInput_0 = MappedInput_x24init_0(_S15, _S15, _S16, _S17, _S17, _S16, _S17, 0.0f);
    result_0.position_1 = position_3;
    result_0.normal_1 = normal_3;
    result_0.uv_0 = uv_2;
    result_0.color_1 = color_3;
    return result_0;
}

struct VertexInput_0
{
     position_4 : vec3<f32>,
     normal_4 : vec3<f32>,
     uv_3 : vec2<f32>,
     color_4 : vec4<f32>,
};

fn plain_input_0( input_0 : VertexInput_0) -> MappedInput_0
{
    return unmapped_0(input_0.position_4, input_0.normal_4, input_0.uv_3, input_0.color_4);
}

struct VertexOutput_0
{
    @invariant @builtin(position) clip_0 : vec4<f32>,
    @location(0) eye_0 : vec3<f32>,
    @location(1) normal_5 : vec3<f32>,
    @location(2) uv_4 : vec2<f32>,
    @location(3) color_5 : vec4<f32>,
    @location(4) tangent_2 : vec4<f32>,
    @location(5) uv1_2 : vec2<f32>,
    @interpolate(flat) @location(6) instance_0 : u32,
    @location(7) uv3_2 : vec4<f32>,
    @location(8) local_0 : vec3<f32>,
    @location(9) fog_depth_2 : f32,
    @location(10) surface_0 : vec2<f32>,
    @location(11) previous_0 : vec4<f32>,
};

fn VertexOutput_x24init_0( clip_1 : vec4<f32>,  eye_1 : vec3<f32>,  normal_6 : vec3<f32>,  uv_5 : vec2<f32>,  color_6 : vec4<f32>,  tangent_3 : vec4<f32>,  uv1_3 : vec2<f32>,  instance_1 : u32,  uv3_3 : vec4<f32>,  local_1 : vec3<f32>,  fog_depth_3 : f32,  surface_1 : vec2<f32>,  previous_1 : vec4<f32>) -> VertexOutput_0
{
    var _S18 : VertexOutput_0;
    _S18.clip_0 = clip_1;
    _S18.eye_0 = eye_1;
    _S18.normal_5 = normal_6;
    _S18.uv_4 = uv_5;
    _S18.color_5 = color_6;
    _S18.tangent_2 = tangent_3;
    _S18.uv1_2 = uv1_3;
    _S18.instance_0 = instance_1;
    _S18.uv3_2 = uv3_3;
    _S18.local_0 = local_1;
    _S18.fog_depth_2 = fog_depth_3;
    _S18.surface_0 = surface_1;
    _S18.previous_0 = previous_1;
    return _S18;
}

struct Waved_0
{
     position_5 : vec3<f32>,
     normal_7 : vec3<f32>,
};

fn Waved_x24init_0( position_6 : vec3<f32>,  normal_8 : vec3<f32>) -> Waved_0
{
    var _S19 : Waved_0;
    _S19.position_5 = position_6;
    _S19.normal_7 = normal_8;
    return _S19;
}

fn wave_heading_0( flow_0 : vec2<f32>) -> f32
{
    var _S20 : f32 = flow_0.x;
    var _S21 : bool;
    if(_S20 != 0.0f)
    {
        _S21 = true;
    }
    else
    {
        _S21 = (flow_0.y) != 0.0f;
    }
    if(_S21)
    {
        return atan2(flow_0.y, _S20);
    }
    return 0.0f;
}

fn waved_0( position_7 : vec3<f32>,  normal_9 : vec3<f32>,  wave0_1 : vec4<f32>,  wave1_1 : vec4<f32>) -> Waved_0
{
    var result_1 : Waved_0 = Waved_x24init_0(position_7, normal_9);
    var _S22 : f32 = wave0_1.y;
    if(_S22 <= 0.0f)
    {
        return result_1;
    }
    var _S23 : f32 = wave_heading_0(wave1_1.yz);
    var _S24 : vec2<f32> = vec2<f32>(0.0f);
    var height_0 : f32 = 0.0f;
    var slope_0 : vec2<f32> = _S24;
    var i_0 : u32 = u32(0);
    for(;;)
    {
        if(i_0 < u32(3))
        {
        }
        else
        {
            break;
        }
        var angle_0 : f32 = _S23 + WAVE_TRAINS_0[i_0].x;
        var amplitude_0 : f32 = wave0_1.x * WAVE_TRAINS_0[i_0].y;
        var number_0 : f32 = 6.28318548202514648f / max(_S22 * WAVE_TRAINS_0[i_0].z, 9.99999997475242708e-07f);
        var _S25 : f32 = cos(angle_0);
        var _S26 : f32 = sin(angle_0);
        var phase_0 : f32 = number_0 * (position_7.x * _S25 + position_7.z * _S26) - number_0 * wave0_1.z * wave1_1.w;
        var _S27 : f32 = height_0 + amplitude_0 * sin(phase_0);
        var _S28 : vec2<f32> = slope_0 + vec2<f32>((amplitude_0 * number_0 * cos(phase_0))) * vec2<f32>(_S25, _S26);
        var _S29 : u32 = i_0 + u32(1);
        height_0 = _S27;
        slope_0 = _S28;
        i_0 = _S29;
    }
    result_1.position_5[i32(1)] = position_7.y + height_0;
    result_1.normal_7 = normalize(vec3<f32>(- slope_0.x, 1.0f, - slope_0.y));
    return result_1;
}

fn move_of_0( m_0 : mat4x4<f32>) -> vec3<f32>
{
    return vec3<f32>(m_0[i32(0)].w, m_0[i32(1)].w, m_0[i32(2)].w);
}

fn mean_scale_0( m_1 : mat4x4<f32>) -> f32
{
    var axes_0 : mat3x3<f32> = transpose(mat3x3<f32>(m_1[i32(0)].xyz, m_1[i32(1)].xyz, m_1[i32(2)].xyz));
    return (length(axes_0[i32(0)]) + length(axes_0[i32(1)]) + length(axes_0[i32(2)])) / 3.0f;
}

fn octahedral_uv_0( direction_1 : vec3<f32>,  hemi_0 : bool) -> vec2<f32>
{
    var d_0 : vec3<f32> = normalize(direction_1);
    if(hemi_0)
    {
        d_0[i32(1)] = abs(d_0.y);
    }
    d_0 = d_0 / vec3<f32>((abs(d_0.x) + abs(d_0.y) + abs(d_0.z)));
    var uv_6 : vec2<f32>;
    if(hemi_0)
    {
        uv_6 = vec2<f32>(d_0.x + d_0.z, d_0.z - d_0.x);
    }
    else
    {
        if((d_0.y) >= 0.0f)
        {
            uv_6 = d_0.xz;
        }
        else
        {
            var _S30 : f32 = 1.0f - abs(d_0.z);
            var _S31 : f32;
            if((d_0.x) >= 0.0f)
            {
                _S31 = 1.0f;
            }
            else
            {
                _S31 = -1.0f;
            }
            var _S32 : f32 = _S30 * _S31;
            var _S33 : f32 = 1.0f - abs(d_0.x);
            if((d_0.z) >= 0.0f)
            {
                _S31 = 1.0f;
            }
            else
            {
                _S31 = -1.0f;
            }
            uv_6 = vec2<f32>(_S32, _S33 * _S31);
        }
    }
    var _S34 : vec2<f32> = vec2<f32>(0.5f);
    return clamp(uv_6 * _S34 + _S34, vec2<f32>(0.0f), vec2<f32>(1.0f));
}

fn inverse3_0( m_2 : mat3x3<f32>) -> mat3x3<f32>
{
    var columns_0 : mat3x3<f32> = transpose(m_2);
    var r0_0 : vec3<f32> = cross(columns_0[i32(1)], columns_0[i32(2)]);
    var det_0 : f32 = dot(columns_0[i32(0)], r0_0);
    var _S35 : mat3x3<f32> = mat3x3<f32>(r0_0, cross(columns_0[i32(2)], columns_0[i32(0)]), cross(columns_0[i32(0)], columns_0[i32(1)]));
    var _S36 : f32;
    if((abs(det_0)) > 9.999999960041972e-13f)
    {
        _S36 = det_0;
    }
    else
    {
        _S36 = 9.999999960041972e-13f;
    }
    var _S37 : mat3x3<f32> = mat3x3<f32>(1.0f / _S36, 1.0f / _S36, 1.0f / _S36, 1.0f / _S36, 1.0f / _S36, 1.0f / _S36, 1.0f / _S36, 1.0f / _S36, 1.0f / _S36);
    return mat3x3<f32>(_S35[0] * _S37[0], _S35[1] * _S37[1], _S35[2] * _S37[2]);
}

fn tex_gen_sphere_0( direction_2 : vec3<f32>) -> vec2<f32>
{
    var _S38 : f32 = direction_2.x;
    var _S39 : f32 = direction_2.y;
    var _S40 : f32 = direction_2.z + 1.0f;
    return direction_2.xy / vec2<f32>(max(2.0f * sqrt(_S38 * _S38 + _S39 * _S39 + _S40 * _S40), 9.99999997475242708e-07f)) + vec2<f32>(0.5f);
}

fn tex_gen_hash_0( cell_0 : vec3<f32>) -> f32
{
    var c_0 : vec3<u32> = (bitcast<vec3<u32>>((vec3<i32>(cell_0))));
    var h_0 : u32 = ((((c_0.x * u32(2376512323)) ^ ((c_0.y * u32(3625334849))))) ^ ((c_0.z * u32(3407524639))));
    var h_1 : u32 = ((h_0 ^ (((h_0 >> (u32(16))))))) * u32(2146121005);
    var h_2 : u32 = ((h_1 ^ (((h_1 >> (u32(15))))))) * u32(2221713035);
    return f32((((h_2 ^ (((h_2 >> (u32(16))))))) >> (u32(8)))) * 5.9604644775390625e-08f;
}

fn tex_gen_noise_0( p_0 : vec3<f32>) -> f32
{
    var cell_1 : vec3<f32> = floor(p_0);
    var f_0 : vec3<f32> = fract(p_0);
    var u_0 : vec3<f32> = f_0 * f_0 * (vec3<f32>(3.0f) - vec3<f32>(2.0f) * f_0);
    var _S41 : f32 = u_0.x;
    var _S42 : f32 = u_0.y;
    return mix(mix(mix(tex_gen_hash_0(cell_1), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 0.0f, 0.0f)), _S41), mix(tex_gen_hash_0(cell_1 + vec3<f32>(0.0f, 1.0f, 0.0f)), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 1.0f, 0.0f)), _S41), _S42), mix(mix(tex_gen_hash_0(cell_1 + vec3<f32>(0.0f, 0.0f, 1.0f)), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 0.0f, 1.0f)), _S41), mix(tex_gen_hash_0(cell_1 + vec3<f32>(0.0f, 1.0f, 1.0f)), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 1.0f, 1.0f)), _S41), _S42), u_0.z);
}

fn tex_gen_noise_at_0( p_1 : vec3<f32>,  p0_0 : vec4<f32>,  p1_0 : vec4<f32>) -> vec3<f32>
{
    var scale_0 : vec3<f32> = p0_0.xyz;
    var at_0 : vec3<f32> = p_1 * select(vec3<f32>(1.0f), scale_0, (abs(scale_0)) >= vec3<f32>(9.99999997475242708e-07f)) + vec3<f32>(p0_0.w, p1_0.x, p1_0.y);
    return vec3<f32>(tex_gen_noise_0(at_0), tex_gen_noise_0(at_0 + vec3<f32>(17.0f, 31.0f, 47.0f)), tex_gen_noise_0(at_0 + vec3<f32>(59.0f, 3.0f, 23.0f)));
}

fn tex_gen_refracted_0( view_1 : vec3<f32>,  normal_10 : vec3<f32>,  p0_1 : vec4<f32>) -> vec3<f32>
{
    var _S43 : f32 = p0_1.x;
    var eta_0 : f32;
    if(_S43 > 0.0f)
    {
        eta_0 = _S43;
    }
    else
    {
        eta_0 = 1.0f;
    }
    var bent_0 : vec3<f32> = refract(view_1, normal_10, 1.0f / eta_0);
    var bent_1 : vec3<f32>;
    if((dot(bent_0, bent_0)) < 9.999999960041972e-13f)
    {
        bent_1 = reflect(view_1, normal_10);
    }
    else
    {
        bent_1 = bent_0;
    }
    return normalize(mix(bent_1, reflect(view_1, normal_10), vec3<f32>(clamp(p0_1.y, 0.0f, 1.0f))));
}

struct LocalFrame_0
{
     position_8 : vec3<f32>,
     normal_11 : vec3<f32>,
     eye_2 : vec3<f32>,
};

fn tex_gen_make_0( mode_0 : u32,  p0_2 : vec4<f32>,  p1_1 : vec4<f32>,  local_2 : LocalFrame_0,  eye_position_0 : vec3<f32>,  eye_normal_0 : vec3<f32>) -> vec3<f32>
{
    var view_2 : vec3<f32> = normalize(eye_position_0);
    var local_view_0 : vec3<f32> = normalize(local_2.position_8 - local_2.eye_2);
    if(mode_0 == u32(1))
    {
        return vec3<f32>(tex_gen_sphere_0(reflect(view_2, eye_normal_0)), 0.0f);
    }
    if(mode_0 == u32(2))
    {
        return eye_normal_0;
    }
    var _S44 : bool;
    if(mode_0 == u32(3))
    {
        _S44 = true;
    }
    else
    {
        _S44 = mode_0 == u32(7);
    }
    if(_S44)
    {
        return eye_position_0;
    }
    if(mode_0 == u32(4))
    {
        return reflect(view_2, eye_normal_0);
    }
    if(mode_0 == u32(5))
    {
        return vec3<f32>(tex_gen_sphere_0(reflect(local_view_0, normalize(local_2.normal_11))), 0.0f);
    }
    if(mode_0 == u32(6))
    {
        return local_2.position_8;
    }
    if(mode_0 == u32(8))
    {
        return tex_gen_noise_at_0(local_2.position_8, p0_2, p1_1);
    }
    if(mode_0 == u32(9))
    {
        return tex_gen_noise_at_0(eye_position_0, p0_2, p1_1);
    }
    if(mode_0 == u32(10))
    {
        return vec3<f32>(tex_gen_sphere_0(tex_gen_refracted_0(view_2, eye_normal_0, p0_2)), 0.0f);
    }
    if(mode_0 == u32(11))
    {
        return vec3<f32>(tex_gen_sphere_0(tex_gen_refracted_0(local_view_0, normalize(local_2.normal_11), p0_2)), 0.0f);
    }
    return vec3<f32>(0.0f);
}

struct vertexInput_0
{
    @location(0) position_9 : vec3<f32>,
    @location(1) normal_12 : vec3<f32>,
    @location(2) uv_7 : vec2<f32>,
    @location(3) color_7 : vec4<f32>,
};

fn local_eye_0() -> vec3<f32>
{
    var _S45 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    return (vec3<f32>(0) - ((((move_of_0(_S45)) * (inverse3_0(mat3x3<f32>(_S45[i32(0)].xyz, _S45[i32(1)].xyz, _S45[i32(2)].xyz)))))));
}

fn place_0( _S46 : MappedInput_0,  _S47 : u32) -> VertexOutput_0
{
    var input_1 : MappedInput_0 = _S46;
    var _S48 : vec4<f32> = vec4<f32>(0.0f);
    var _S49 : vec3<f32> = vec3<f32>(0.0f);
    var _S50 : vec2<f32> = vec2<f32>(0.0f);
    var result_2 : VertexOutput_0 = VertexOutput_x24init_0(_S48, _S49, _S49, _S50, _S48, _S48, _S50, u32(0), _S48, _S49, 0.0f, _S50, _S48);
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var state_0 : u32 = u32(object_0.scope_0.y + 0.5f);
        var moved_0 : Waved_0 = waved_0(input_1.position_1, input_1.normal_1, draw_states_0[state_0].wave0_0, draw_states_0[state_0].wave1_0);
        input_1.position_1 = moved_0.position_5;
        input_1.normal_1 = moved_0.normal_7;
        result_2.surface_0 = moved_0.position_5.xz;
    }
    var _S51 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    var _S52 : vec4<f32> = (((vec4<f32>(input_1.position_1, 1.0f)) * (_S51)));
    var turned_0 : vec3<f32> = (((vec4<f32>(input_1.normal_1, 0.0f)) * (mat4x4<f32>(object_0.normal_matrix_0.data_0[i32(0)][i32(0)], object_0.normal_matrix_0.data_0[i32(1)][i32(0)], object_0.normal_matrix_0.data_0[i32(2)][i32(0)], object_0.normal_matrix_0.data_0[i32(3)][i32(0)], object_0.normal_matrix_0.data_0[i32(0)][i32(1)], object_0.normal_matrix_0.data_0[i32(1)][i32(1)], object_0.normal_matrix_0.data_0[i32(2)][i32(1)], object_0.normal_matrix_0.data_0[i32(3)][i32(1)], object_0.normal_matrix_0.data_0[i32(0)][i32(2)], object_0.normal_matrix_0.data_0[i32(1)][i32(2)], object_0.normal_matrix_0.data_0[i32(2)][i32(2)], object_0.normal_matrix_0.data_0[i32(3)][i32(2)], object_0.normal_matrix_0.data_0[i32(0)][i32(3)], object_0.normal_matrix_0.data_0[i32(1)][i32(3)], object_0.normal_matrix_0.data_0[i32(2)][i32(3)], object_0.normal_matrix_0.data_0[i32(3)][i32(3)])))).xyz;
    var turned_length_0 : f32 = length(turned_0);
    var unit_0 : vec3<f32>;
    if(turned_length_0 > 0.0f)
    {
        unit_0 = turned_0 / vec3<f32>(turned_length_0);
    }
    else
    {
        unit_0 = turned_0;
    }
    result_2.normal_5 = unit_0;
    result_2.uv_4 = input_1.uv_0;
    var placed_0 : vec4<f32>;
    if(((FEATURES_0 & (u32(32)))) != u32(0))
    {
        var card_1 : vec4<f32> = draw_states_0[u32(object_0.scope_0.y + 0.5f)].card_0;
        var _S53 : f32 = draw_states_0[u32(object_0.scope_0.y + 0.5f)].card_0.x;
        if(_S53 > 0.0f)
        {
            var origin_0 : vec3<f32> = move_of_0(_S51);
            var cell_2 : vec2<f32> = floor(min(octahedral_uv_0((((mat3x3<f32>(_S51[i32(0)].xyz, _S51[i32(1)].xyz, _S51[i32(2)].xyz)) * ((vec3<f32>(0) - (origin_0))))), (card_1.y) > 0.5f) * vec2<f32>(_S53), vec2<f32>((_S53 - 0.00100000004749745f))));
            var side_0 : f32 = 1.0f / _S53;
            var _S54 : vec4<f32> = vec4<f32>(origin_0 + vec3<f32>(input_1.position_1.xy * vec2<f32>(mean_scale_0(_S51)), 0.0f), 1.0f);
            result_2.normal_5 = vec3<f32>(0.0f, 0.0f, 1.0f);
            var _S55 : f32 = card_1.z;
            result_2.uv_4 = cell_2 * vec2<f32>(side_0) + vec2<f32>(_S55) + input_1.uv_0 * vec2<f32>((side_0 - 2.0f * _S55));
            placed_0 = _S54;
        }
        else
        {
            placed_0 = _S52;
        }
    }
    else
    {
        placed_0 = _S52;
    }
    var _S56 : vec3<f32> = placed_0.xyz;
    result_2.eye_0 = _S56;
    result_2.clip_0 = (((placed_0) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    if((mapping_0.layer_generator_0.x) > u32(0))
    {
        var own_0 : LocalFrame_0;
        own_0.position_8 = input_1.position_1;
        own_0.normal_11 = input_1.normal_1;
        own_0.eye_2 = local_eye_0();
        result_2.uv_4 = tex_gen_make_0(mapping_0.layer_generator_0.x, mapping_0.layer_generator_parameters_0[i32(0)], mapping_0.layer_generator_parameters_0[i32(1)], own_0, _S56, normalize(result_2.normal_5)).xy;
    }
    result_2.color_5 = input_1.color_1;
    var tangent_4 : vec3<f32> = (((vec4<f32>(input_1.tangent_0.xyz, 0.0f)) * (_S51))).xyz;
    var length_of_0 : f32 = length(tangent_4);
    if(length_of_0 > 0.0f)
    {
        unit_0 = tangent_4 / vec3<f32>(length_of_0);
    }
    else
    {
        unit_0 = _S49;
    }
    result_2.tangent_2 = vec4<f32>(unit_0, input_1.tangent_0.w);
    result_2.uv1_2 = input_1.uv1_0;
    result_2.uv3_2 = input_1.uv3_0;
    result_2.instance_0 = _S47;
    result_2.local_0 = input_1.position_1;
    result_2.fog_depth_2 = input_1.fog_depth_0;
    return result_2;
}

@vertex
fn vertex_main( _S57 : vertexInput_0) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S58 : array<f32, i32(4)>;
    _S2(&(_S58));
    zone_share_0 = _S58;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S59 : VertexInput_0 = VertexInput_0( _S57.position_9, _S57.normal_12, _S57.uv_7, _S57.color_7 );
    return place_0(plain_input_0(_S59), u32(0));
}

struct vertexInput_1
{
    @location(0) position_10 : vec3<f32>,
    @location(1) normal_13 : vec3<f32>,
    @location(2) uv_8 : vec2<f32>,
    @location(3) color_8 : vec4<f32>,
    @location(4) tangent_5 : vec4<f32>,
    @location(5) uv1_4 : vec2<f32>,
    @location(6) uv3_4 : vec4<f32>,
    @location(9) fog_depth_4 : f32,
};

@vertex
fn vertex_mapped( _S60 : vertexInput_1) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S61 : array<f32, i32(4)>;
    _S2(&(_S61));
    zone_share_0 = _S61;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S62 : MappedInput_0 = MappedInput_0( _S60.position_10, _S60.normal_13, _S60.uv_8, _S60.color_8, _S60.tangent_5, _S60.uv1_4, _S60.uv3_4, _S60.fog_depth_4 );
    return place_0(_S62, u32(0));
}

struct vertexInput_2
{
    @location(0) position_11 : vec3<f32>,
    @location(1) normal_14 : vec3<f32>,
    @location(2) uv_9 : vec2<f32>,
    @location(3) color_9 : vec4<f32>,
};

fn local_eye_1( _S63 : u32) -> vec3<f32>
{
    var _S64 : mat4x4<f32> = mat4x4<f32>(instances_0[_S63].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S63].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S63].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S63].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S63].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S63].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S63].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S63].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S63].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S63].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S63].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S63].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S63].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S63].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S63].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S63].model_view_0.data_2[i32(3)][i32(3)]);
    return (vec3<f32>(0) - ((((move_of_0(_S64)) * (inverse3_0(mat3x3<f32>(_S64[i32(0)].xyz, _S64[i32(1)].xyz, _S64[i32(2)].xyz)))))));
}

fn place_1( _S65 : MappedInput_0,  _S66 : u32,  _S67 : u32) -> VertexOutput_0
{
    var input_2 : MappedInput_0 = _S65;
    var _S68 : vec4<f32> = vec4<f32>(0.0f);
    var _S69 : vec3<f32> = vec3<f32>(0.0f);
    var _S70 : vec2<f32> = vec2<f32>(0.0f);
    var result_3 : VertexOutput_0 = VertexOutput_x24init_0(_S68, _S69, _S69, _S70, _S68, _S68, _S70, u32(0), _S68, _S69, 0.0f, _S70, _S68);
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var state_1 : u32 = u32(instances_0[_S66].scope_0.y + 0.5f);
        var moved_1 : Waved_0 = waved_0(input_2.position_1, input_2.normal_1, draw_states_0[state_1].wave0_0, draw_states_0[state_1].wave1_0);
        input_2.position_1 = moved_1.position_5;
        input_2.normal_1 = moved_1.normal_7;
        result_3.surface_0 = moved_1.position_5.xz;
    }
    var _S71 : mat4x4<f32> = mat4x4<f32>(instances_0[_S66].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S66].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S66].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S66].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S66].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S66].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S66].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S66].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S66].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S66].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S66].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S66].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S66].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S66].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S66].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S66].model_view_0.data_2[i32(3)][i32(3)]);
    var _S72 : vec4<f32> = (((vec4<f32>(input_2.position_1, 1.0f)) * (_S71)));
    var turned_1 : vec3<f32> = (((vec4<f32>(input_2.normal_1, 0.0f)) * (mat4x4<f32>(instances_0[_S66].normal_matrix_0.data_2[i32(0)][i32(0)], instances_0[_S66].normal_matrix_0.data_2[i32(1)][i32(0)], instances_0[_S66].normal_matrix_0.data_2[i32(2)][i32(0)], instances_0[_S66].normal_matrix_0.data_2[i32(3)][i32(0)], instances_0[_S66].normal_matrix_0.data_2[i32(0)][i32(1)], instances_0[_S66].normal_matrix_0.data_2[i32(1)][i32(1)], instances_0[_S66].normal_matrix_0.data_2[i32(2)][i32(1)], instances_0[_S66].normal_matrix_0.data_2[i32(3)][i32(1)], instances_0[_S66].normal_matrix_0.data_2[i32(0)][i32(2)], instances_0[_S66].normal_matrix_0.data_2[i32(1)][i32(2)], instances_0[_S66].normal_matrix_0.data_2[i32(2)][i32(2)], instances_0[_S66].normal_matrix_0.data_2[i32(3)][i32(2)], instances_0[_S66].normal_matrix_0.data_2[i32(0)][i32(3)], instances_0[_S66].normal_matrix_0.data_2[i32(1)][i32(3)], instances_0[_S66].normal_matrix_0.data_2[i32(2)][i32(3)], instances_0[_S66].normal_matrix_0.data_2[i32(3)][i32(3)])))).xyz;
    var turned_length_1 : f32 = length(turned_1);
    var unit_1 : vec3<f32>;
    if(turned_length_1 > 0.0f)
    {
        unit_1 = turned_1 / vec3<f32>(turned_length_1);
    }
    else
    {
        unit_1 = turned_1;
    }
    result_3.normal_5 = unit_1;
    result_3.uv_4 = input_2.uv_0;
    var placed_1 : vec4<f32>;
    if(((FEATURES_0 & (u32(32)))) != u32(0))
    {
        var card_2 : vec4<f32> = draw_states_0[u32(instances_0[_S66].scope_0.y + 0.5f)].card_0;
        var _S73 : f32 = draw_states_0[u32(instances_0[_S66].scope_0.y + 0.5f)].card_0.x;
        if(_S73 > 0.0f)
        {
            var origin_1 : vec3<f32> = move_of_0(_S71);
            var cell_3 : vec2<f32> = floor(min(octahedral_uv_0((((mat3x3<f32>(_S71[i32(0)].xyz, _S71[i32(1)].xyz, _S71[i32(2)].xyz)) * ((vec3<f32>(0) - (origin_1))))), (card_2.y) > 0.5f) * vec2<f32>(_S73), vec2<f32>((_S73 - 0.00100000004749745f))));
            var side_1 : f32 = 1.0f / _S73;
            var _S74 : vec4<f32> = vec4<f32>(origin_1 + vec3<f32>(input_2.position_1.xy * vec2<f32>(mean_scale_0(_S71)), 0.0f), 1.0f);
            result_3.normal_5 = vec3<f32>(0.0f, 0.0f, 1.0f);
            var _S75 : f32 = card_2.z;
            result_3.uv_4 = cell_3 * vec2<f32>(side_1) + vec2<f32>(_S75) + input_2.uv_0 * vec2<f32>((side_1 - 2.0f * _S75));
            placed_1 = _S74;
        }
        else
        {
            placed_1 = _S72;
        }
    }
    else
    {
        placed_1 = _S72;
    }
    var _S76 : vec3<f32> = placed_1.xyz;
    result_3.eye_0 = _S76;
    result_3.clip_0 = (((placed_1) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    if((mapping_0.layer_generator_0.x) > u32(0))
    {
        var own_1 : LocalFrame_0;
        own_1.position_8 = input_2.position_1;
        own_1.normal_11 = input_2.normal_1;
        own_1.eye_2 = local_eye_1(_S66);
        result_3.uv_4 = tex_gen_make_0(mapping_0.layer_generator_0.x, mapping_0.layer_generator_parameters_0[i32(0)], mapping_0.layer_generator_parameters_0[i32(1)], own_1, _S76, normalize(result_3.normal_5)).xy;
    }
    result_3.color_5 = input_2.color_1;
    var tangent_6 : vec3<f32> = (((vec4<f32>(input_2.tangent_0.xyz, 0.0f)) * (_S71))).xyz;
    var length_of_1 : f32 = length(tangent_6);
    if(length_of_1 > 0.0f)
    {
        unit_1 = tangent_6 / vec3<f32>(length_of_1);
    }
    else
    {
        unit_1 = _S69;
    }
    result_3.tangent_2 = vec4<f32>(unit_1, input_2.tangent_0.w);
    result_3.uv1_2 = input_2.uv1_0;
    result_3.uv3_2 = input_2.uv3_0;
    result_3.instance_0 = _S67;
    result_3.local_0 = input_2.position_1;
    result_3.fog_depth_2 = input_2.fog_depth_0;
    return result_3;
}

@vertex
fn vertex_instanced( _S77 : vertexInput_2, @builtin(instance_index) instance_2 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S78 : array<f32, i32(4)>;
    _S2(&(_S78));
    zone_share_0 = _S78;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S79 : VertexInput_0 = VertexInput_0( _S77.position_11, _S77.normal_14, _S77.uv_9, _S77.color_9 );
    return place_1(plain_input_0(_S79), instance_2, instance_2);
}

struct vertexInput_3
{
    @location(0) position_12 : vec3<f32>,
    @location(1) normal_15 : vec3<f32>,
    @location(2) uv_10 : vec2<f32>,
    @location(3) color_10 : vec4<f32>,
    @location(4) tangent_7 : vec4<f32>,
    @location(5) uv1_5 : vec2<f32>,
    @location(6) uv3_5 : vec4<f32>,
    @location(9) fog_depth_5 : f32,
};

@vertex
fn vertex_instanced_mapped( _S80 : vertexInput_3, @builtin(instance_index) instance_3 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S81 : array<f32, i32(4)>;
    _S2(&(_S81));
    zone_share_0 = _S81;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S82 : MappedInput_0 = MappedInput_0( _S80.position_12, _S80.normal_15, _S80.uv_10, _S80.color_10, _S80.tangent_7, _S80.uv1_5, _S80.uv3_5, _S80.fog_depth_5 );
    return place_1(_S82, instance_3, instance_3);
}

struct vertexInput_4
{
    @location(0) position_13 : vec3<f32>,
    @location(1) normal_16 : vec3<f32>,
    @location(2) uv_11 : vec2<f32>,
    @location(3) color_11 : vec4<f32>,
};

@vertex
fn vertex_pick( _S83 : vertexInput_4, @builtin(instance_index) instance_4 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S84 : array<f32, i32(4)>;
    _S2(&(_S84));
    zone_share_0 = _S84;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S85 : VertexInput_0 = VertexInput_0( _S83.position_13, _S83.normal_16, _S83.uv_11, _S83.color_11 );
    return place_0(plain_input_0(_S85), instance_4);
}

struct vertexInput_5
{
    @location(0) position_14 : vec3<f32>,
    @location(1) normal_17 : vec3<f32>,
    @location(2) uv_12 : vec2<f32>,
    @location(3) color_12 : vec4<f32>,
    @location(4) tangent_8 : vec4<f32>,
    @location(5) uv1_6 : vec2<f32>,
    @location(6) uv3_6 : vec4<f32>,
    @location(9) fog_depth_6 : f32,
};

@vertex
fn vertex_pick_mapped( _S86 : vertexInput_5, @builtin(instance_index) instance_5 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S87 : array<f32, i32(4)>;
    _S2(&(_S87));
    zone_share_0 = _S87;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S88 : MappedInput_0 = MappedInput_0( _S86.position_14, _S86.normal_17, _S86.uv_12, _S86.color_12, _S86.tangent_8, _S86.uv1_6, _S86.uv3_6, _S86.fog_depth_6 );
    return place_0(_S88, instance_5);
}

fn skin_of_0( joints_0 : vec4<f32>,  weights_0 : vec4<f32>,  first_0 : u32) -> mat4x4<f32>
{
    var _S89 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(3)]);
    var _S90 : mat4x4<f32> = mat4x4<f32>(weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x);
    var _S91 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(3)]);
    var _S92 : mat4x4<f32> = mat4x4<f32>(weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y);
    var _S93 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(3)]);
    var _S94 : mat4x4<f32> = mat4x4<f32>(weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z);
    var _S95 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(3)]);
    var _S96 : mat4x4<f32> = mat4x4<f32>(weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w);
    return mat4x4<f32>(_S90[0] * _S89[0], _S90[1] * _S89[1], _S90[2] * _S89[2], _S90[3] * _S89[3]) + mat4x4<f32>(_S92[0] * _S91[0], _S92[1] * _S91[1], _S92[2] * _S91[2], _S92[3] * _S91[3]) + mat4x4<f32>(_S94[0] * _S93[0], _S94[1] * _S93[1], _S94[2] * _S93[2], _S94[3] * _S93[3]) + mat4x4<f32>(_S96[0] * _S95[0], _S96[1] * _S95[1], _S96[2] * _S95[2], _S96[3] * _S95[3]);
}

struct vertexInput_6
{
    @location(0) position_15 : vec3<f32>,
    @location(1) normal_18 : vec3<f32>,
    @location(2) uv_13 : vec2<f32>,
    @location(3) color_13 : vec4<f32>,
    @location(4) tangent_9 : vec4<f32>,
    @location(5) uv1_7 : vec2<f32>,
    @location(6) uv3_7 : vec4<f32>,
    @location(9) fog_depth_7 : f32,
    @location(7) joints_1 : vec4<f32>,
    @location(8) weights_1 : vec4<f32>,
};

struct SkinnedInput_0
{
     position_16 : vec3<f32>,
     normal_19 : vec3<f32>,
     uv_14 : vec2<f32>,
     color_14 : vec4<f32>,
     tangent_10 : vec4<f32>,
     uv1_8 : vec2<f32>,
     uv3_8 : vec4<f32>,
     fog_depth_8 : f32,
     joints_2 : vec4<f32>,
     weights_2 : vec4<f32>,
};

fn pose_of_0( _S97 : SkinnedInput_0) -> MappedInput_0
{
    var posed_0 : MappedInput_0 = MappedInput_x24init_0(_S97.position_16, _S97.normal_19, _S97.uv_14, _S97.color_14, _S97.tangent_10, _S97.uv1_8, _S97.uv3_8, _S97.fog_depth_8);
    var _S98 : f32 = object_0.scope_0.w;
    if(_S98 > 0.0f)
    {
        var skin_0 : mat4x4<f32> = skin_of_0(_S97.joints_2, _S97.weights_2, u32(_S98) - u32(1));
        var _S99 : mat3x3<f32> = mat3x3<f32>(skin_0[i32(0)].xyz, skin_0[i32(1)].xyz, skin_0[i32(2)].xyz);
        posed_0.position_1 = (((vec4<f32>(_S97.position_16, 1.0f)) * (skin_0))).xyz;
        posed_0.normal_1 = normalize((((_S97.normal_19) * (_S99))));
        posed_0.tangent_0 = vec4<f32>((((_S97.tangent_10.xyz) * (_S99))), _S97.tangent_10.w);
    }
    return posed_0;
}

@vertex
fn vertex_skinned( _S100 : vertexInput_6) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S101 : array<f32, i32(4)>;
    _S2(&(_S101));
    zone_share_0 = _S101;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S102 : SkinnedInput_0 = SkinnedInput_0( _S100.position_15, _S100.normal_18, _S100.uv_13, _S100.color_13, _S100.tangent_9, _S100.uv1_7, _S100.uv3_7, _S100.fog_depth_7, _S100.joints_1, _S100.weights_1 );
    return place_0(pose_of_0(_S102), u32(0));
}

struct vertexInput_7
{
    @location(0) position_17 : vec3<f32>,
    @location(1) normal_20 : vec3<f32>,
    @location(2) uv_15 : vec2<f32>,
    @location(3) color_15 : vec4<f32>,
    @location(4) tangent_11 : vec4<f32>,
    @location(5) uv1_9 : vec2<f32>,
    @location(6) uv3_9 : vec4<f32>,
    @location(9) fog_depth_9 : f32,
    @location(7) joints_3 : vec4<f32>,
    @location(8) weights_3 : vec4<f32>,
};

fn pose_of_1( _S103 : SkinnedInput_0,  _S104 : u32) -> MappedInput_0
{
    var posed_1 : MappedInput_0 = MappedInput_x24init_0(_S103.position_16, _S103.normal_19, _S103.uv_14, _S103.color_14, _S103.tangent_10, _S103.uv1_8, _S103.uv3_8, _S103.fog_depth_8);
    var _S105 : f32 = instances_0[_S104].scope_0.w;
    if(_S105 > 0.0f)
    {
        var skin_1 : mat4x4<f32> = skin_of_0(_S103.joints_2, _S103.weights_2, u32(_S105) - u32(1));
        var _S106 : mat3x3<f32> = mat3x3<f32>(skin_1[i32(0)].xyz, skin_1[i32(1)].xyz, skin_1[i32(2)].xyz);
        posed_1.position_1 = (((vec4<f32>(_S103.position_16, 1.0f)) * (skin_1))).xyz;
        posed_1.normal_1 = normalize((((_S103.normal_19) * (_S106))));
        posed_1.tangent_0 = vec4<f32>((((_S103.tangent_10.xyz) * (_S106))), _S103.tangent_10.w);
    }
    return posed_1;
}

@vertex
fn vertex_skinned_instanced( _S107 : vertexInput_7, @builtin(instance_index) instance_6 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S108 : array<f32, i32(4)>;
    _S2(&(_S108));
    zone_share_0 = _S108;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S109 : SkinnedInput_0 = SkinnedInput_0( _S107.position_17, _S107.normal_20, _S107.uv_15, _S107.color_15, _S107.tangent_11, _S107.uv1_9, _S107.uv3_9, _S107.fog_depth_9, _S107.joints_3, _S107.weights_3 );
    return place_1(pose_of_1(_S109, instance_6), instance_6, instance_6);
}

struct vertexInput_8
{
    @location(0) position_18 : vec3<f32>,
    @location(1) normal_21 : vec3<f32>,
    @location(2) uv_16 : vec2<f32>,
    @location(3) color_16 : vec4<f32>,
    @location(4) tangent_12 : vec4<f32>,
    @location(5) uv1_10 : vec2<f32>,
    @location(6) uv3_10 : vec4<f32>,
    @location(9) fog_depth_10 : f32,
    @location(7) joints_4 : vec4<f32>,
    @location(8) weights_4 : vec4<f32>,
};

@vertex
fn vertex_skinned_pick( _S110 : vertexInput_8, @builtin(instance_index) instance_7 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S111 : array<f32, i32(4)>;
    _S2(&(_S111));
    zone_share_0 = _S111;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S112 : SkinnedInput_0 = SkinnedInput_0( _S110.position_18, _S110.normal_21, _S110.uv_16, _S110.color_16, _S110.tangent_12, _S110.uv1_10, _S110.uv3_10, _S110.fog_depth_10, _S110.joints_4, _S110.weights_4 );
    return place_0(pose_of_0(_S112), instance_7);
}

fn wire_normal_0( at_1 : u32) -> vec3<f32>
{
    return vec3<f32>(wire_vertices_0[at_1 + u32(3)], wire_vertices_0[at_1 + u32(4)], wire_vertices_0[at_1 + u32(5)]);
}

fn wire_joints_0( vertex_0 : u32,  joints_5 : ptr<function, vec4<f32>>,  weights_5 : ptr<function, vec4<f32>>)
{
    var at_2 : u32 = u32(8) * vertex_0;
    (*joints_5) = vec4<f32>(wire_skin_0[at_2], wire_skin_0[at_2 + u32(1)], wire_skin_0[at_2 + u32(2)], wire_skin_0[at_2 + u32(3)]);
    (*weights_5) = vec4<f32>(wire_skin_0[at_2 + u32(4)], wire_skin_0[at_2 + u32(5)], wire_skin_0[at_2 + u32(6)], wire_skin_0[at_2 + u32(7)]);
    return;
}

fn wire_joints_1( vertex_1 : u32,  joints_6 : ptr<function, vec4<f32>>,  weights_6 : ptr<function, vec4<f32>>)
{
    var at_3 : u32 = u32(8) * vertex_1;
    (*joints_6) = vec4<f32>(wire_skin_0[at_3], wire_skin_0[at_3 + u32(1)], wire_skin_0[at_3 + u32(2)], wire_skin_0[at_3 + u32(3)]);
    (*weights_6) = vec4<f32>(wire_skin_0[at_3 + u32(4)], wire_skin_0[at_3 + u32(5)], wire_skin_0[at_3 + u32(6)], wire_skin_0[at_3 + u32(7)]);
    return;
}

fn wire_joints_2( vertex_2 : u32,  joints_7 : ptr<function, vec4<f32>>,  weights_7 : ptr<function, vec4<f32>>)
{
    var at_4 : u32 = u32(8) * vertex_2;
    (*joints_7) = vec4<f32>(wire_skin_0[at_4], wire_skin_0[at_4 + u32(1)], wire_skin_0[at_4 + u32(2)], wire_skin_0[at_4 + u32(3)]);
    (*weights_7) = vec4<f32>(wire_skin_0[at_4 + u32(4)], wire_skin_0[at_4 + u32(5)], wire_skin_0[at_4 + u32(6)], wire_skin_0[at_4 + u32(7)]);
    return;
}

fn wire_position_0( face_0 : u32,  corner_0 : u32) -> vec3<f32>
{
    var at_5 : u32 = wire_indices_0[u32(3) * face_0 + corner_0] * u32(12);
    return vec3<f32>(wire_vertices_0[at_5], wire_vertices_0[at_5 + u32(1)], wire_vertices_0[at_5 + u32(2)]);
}

fn wire_posed_position_0( face_1 : u32,  corner_1 : u32) -> vec3<f32>
{
    var position_19 : vec3<f32> = wire_position_0(face_1, corner_1);
    if((object_0.scope_0.w) <= 0.0f)
    {
        return position_19;
    }
    var joints_8 : vec4<f32>;
    var weights_8 : vec4<f32>;
    wire_joints_0(wire_indices_0[u32(3) * face_1 + corner_1], &(joints_8), &(weights_8));
    return (((vec4<f32>(position_19, 1.0f)) * (skin_of_0(joints_8, weights_8, u32(object_0.scope_0.w) - u32(1))))).xyz;
}

fn wire_input_0( at_6 : u32,  position_20 : vec3<f32>,  normal_22 : vec3<f32>) -> MappedInput_0
{
    return unmapped_0(position_20, normal_22, vec2<f32>(wire_vertices_0[at_6 + u32(6)], wire_vertices_0[at_6 + u32(7)]), vec4<f32>(wire_vertices_0[at_6 + u32(8)], wire_vertices_0[at_6 + u32(9)], wire_vertices_0[at_6 + u32(10)], wire_vertices_0[at_6 + u32(11)]));
}

fn wire_wound_away_0( a_0 : vec3<f32>,  b_0 : vec3<f32>,  c_1 : vec3<f32>) -> bool
{
    var winding_0 : f32 = mapping_0.x3d_1.w;
    if(winding_0 == 0.0f)
    {
        return false;
    }
    var ea_0 : vec3<f32> = (((vec4<f32>(a_0, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    return (dot(cross((((vec4<f32>(b_0, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz - ea_0, (((vec4<f32>(c_1, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz - ea_0), (vec3<f32>(0) - (ea_0))) * winding_0) <= 0.0f;
}

fn wire_posed_vertex_0( face_2 : u32,  corner_2 : u32) -> VertexOutput_0
{
    var vertex_3 : u32 = wire_indices_0[u32(3) * face_2 + corner_2];
    var at_7 : u32 = vertex_3 * u32(12);
    var turned_2 : vec3<f32> = wire_normal_0(at_7);
    var turned_3 : vec3<f32>;
    if((object_0.scope_0.w) > 0.0f)
    {
        var joints_9 : vec4<f32>;
        var weights_9 : vec4<f32>;
        wire_joints_1(vertex_3, &(joints_9), &(weights_9));
        var skin_2 : mat4x4<f32> = skin_of_0(joints_9, weights_9, u32(object_0.scope_0.w) - u32(1));
        turned_3 = normalize((((turned_2) * (mat3x3<f32>(skin_2[i32(0)].xyz, skin_2[i32(1)].xyz, skin_2[i32(2)].xyz)))));
    }
    else
    {
        turned_3 = turned_2;
    }
    var result_4 : VertexOutput_0 = place_0(wire_input_0(at_7, wire_posed_position_0(face_2, corner_2), turned_3), u32(0));
    if(wire_wound_away_0(wire_posed_position_0(face_2, u32(0)), wire_posed_position_0(face_2, u32(1)), wire_posed_position_0(face_2, u32(2))))
    {
        result_4.clip_0 = vec4<f32>(0.0f, 0.0f, 2.0f, 1.0f);
    }
    return result_4;
}

@vertex
fn vertex_wire_skinned_lines(@builtin(vertex_index) index_1 : u32, @builtin(instance_index) face_3 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S113 : array<f32, i32(4)>;
    _S2(&(_S113));
    zone_share_0 = _S113;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_posed_vertex_0(face_3, (index_1 / u32(2) + index_1 % u32(2)) % u32(3));
}

@vertex
fn vertex_wire_skinned_points(@builtin(vertex_index) index_2 : u32, @builtin(instance_index) face_4 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S114 : array<f32, i32(4)>;
    _S2(&(_S114));
    zone_share_0 = _S114;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_posed_vertex_0(face_4, index_2);
}

fn wire_corner_0( face_5 : u32,  corner_3 : u32) -> VertexOutput_0
{
    var at_8 : u32 = wire_indices_0[u32(3) * face_5 + corner_3] * u32(12);
    return place_0(wire_input_0(at_8, wire_position_0(face_5, corner_3), wire_normal_0(at_8)), u32(0));
}

fn wire_vertex_0( face_6 : u32,  corner_4 : u32) -> VertexOutput_0
{
    var result_5 : VertexOutput_0 = wire_corner_0(face_6, corner_4);
    if(wire_wound_away_0(wire_position_0(face_6, u32(0)), wire_position_0(face_6, u32(1)), wire_position_0(face_6, u32(2))))
    {
        result_5.clip_0 = vec4<f32>(0.0f, 0.0f, 2.0f, 1.0f);
    }
    return result_5;
}

@vertex
fn vertex_wire_lines(@builtin(vertex_index) index_3 : u32, @builtin(instance_index) face_7 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S115 : array<f32, i32(4)>;
    _S2(&(_S115));
    zone_share_0 = _S115;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_vertex_0(face_7, (index_3 / u32(2) + index_3 % u32(2)) % u32(3));
}

@vertex
fn vertex_wire_points(@builtin(vertex_index) index_4 : u32, @builtin(instance_index) face_8 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S116 : array<f32, i32(4)>;
    _S2(&(_S116));
    zone_share_0 = _S116;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_vertex_0(face_8, index_4);
}

fn far_clip_0( position_21 : vec3<f32>) -> vec4<f32>
{
    var clip_2 : vec4<f32> = (((vec4<f32>(position_21, 1.0f)) * ((((mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)])))))));
    var _S117 : f32 = clip_2.w;
    return vec4<f32>(clip_2.x, clip_2.y, _S117, _S117);
}

struct BackgroundOutput_0
{
    @invariant @builtin(position) clip_3 : vec4<f32>,
    @location(0) color_17 : vec3<f32>,
};

struct vertexInput_9
{
    @location(0) position_22 : vec3<f32>,
    @location(1) color_18 : vec3<f32>,
};

@vertex
fn background_vertex( _S118 : vertexInput_9) -> BackgroundOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S119 : array<f32, i32(4)>;
    _S2(&(_S119));
    zone_share_0 = _S119;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_6 : BackgroundOutput_0;
    result_6.clip_3 = far_clip_0(_S118.position_22);
    result_6.color_17 = _S118.color_18;
    return result_6;
}

fn tone_aces_narkowicz_0( x_0 : vec3<f32>) -> vec3<f32>
{
    return clamp(x_0 * (vec3<f32>(2.50999999046325684f) * x_0 + vec3<f32>(0.02999999932944775f)) / (x_0 * (vec3<f32>(2.43000006675720215f) * x_0 + vec3<f32>(0.5899999737739563f)) + vec3<f32>(0.14000000059604645f)), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_aces_hill_0( x_1 : vec3<f32>) -> vec3<f32>
{
    var v_0 : vec3<f32> = (((mat3x3<f32>(0.59719002246856689f, 0.07599999755620956f, 0.0284000001847744f, 0.35457998514175415f, 0.9083399772644043f, 0.1338299959897995f, 0.04822999984025955f, 0.01565999910235405f, 0.83776998519897461f)) * (x_1)));
    return clamp((((mat3x3<f32>(1.60475003719329834f, -0.10208000242710114f, -0.00326999998651445f, -0.53108000755310059f, 1.10812997817993164f, -0.07276000082492828f, -0.07366999983787537f, -0.00604999996721745f, 1.0760200023651123f)) * ((v_0 * (v_0 + vec3<f32>(0.02457859925925732f)) - vec3<f32>(0.0000905370034161f)) / (v_0 * (vec3<f32>(0.98372900485992432f) * v_0 + vec3<f32>(0.43295100331306458f)) + vec3<f32>(0.23808099329471588f))))), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_khronos_neutral_0( input_3 : vec3<f32>) -> vec3<f32>
{
    var _S120 : f32 = min(input_3.x, min(input_3.y, input_3.z));
    var offset_0 : f32;
    if(_S120 < 0.07999999821186066f)
    {
        offset_0 = _S120 - 6.25f * _S120 * _S120;
    }
    else
    {
        offset_0 = 0.03999999910593033f;
    }
    var color_19 : vec3<f32> = input_3 - vec3<f32>(offset_0);
    var _S121 : f32 = max(color_19.x, max(color_19.y, color_19.z));
    if(_S121 < 0.75999999046325684f)
    {
        return color_19;
    }
    var new_peak_0 : f32 = 1.0f - 0.0576000027358532f / (_S121 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_19 * vec3<f32>((new_peak_0 / _S121)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S121 - new_peak_0) + 1.0f))));
}

fn tone_curve_0( x_2 : vec3<f32>,  code_0 : i32) -> vec3<f32>
{
    if(code_0 == i32(1))
    {
        return tone_aces_narkowicz_0(x_2);
    }
    if(code_0 == i32(2))
    {
        return tone_aces_hill_0(x_2);
    }
    if(code_0 == i32(3))
    {
        return tone_aces_hill_0(x_2 / vec3<f32>(0.60000002384185791f));
    }
    if(code_0 == i32(4))
    {
        return tone_khronos_neutral_0(x_2);
    }
    return x_2;
}

fn frame_tone_curve_0( x_3 : vec3<f32>) -> vec3<f32>
{
    return tone_curve_0(x_3, i32(frame_0.display_0.y + 0.5f));
}

fn srgb_to_linear_0( c_2 : vec3<f32>) -> vec3<f32>
{
    return select(pow((c_2 + vec3<f32>(0.05499999970197678f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.40000009536743164f)), c_2 / vec3<f32>(12.92000007629394531f), c_2 <= vec3<f32>(0.04044999927282333f));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_1 : i32) -> vec3<f32>
{
    var _S122 : vec3<f32> = vec3<f32>(0.0f);
    var _S123 : vec3<f32> = vec3<f32>(1.0f);
    var y_0 : vec3<f32> = clamp(shown_0, _S122, _S123);
    if(code_1 == i32(1))
    {
        var y_1 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.43000006675720215f) * y_1 - vec3<f32>(2.50999999046325684f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * y_1 - vec3<f32>(0.02999999932944775f);
        return ((vec3<f32>(0) - (qb_0)) - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * y_1), _S122))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S124 : bool;
    if(code_1 == i32(2))
    {
        _S124 = true;
    }
    else
    {
        _S124 = code_1 == i32(3);
    }
    if(_S124)
    {
        var f_1 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.05926869064569473f, 0.00596190104261041f, 0.31118676066398621f, 0.93143647909164429f, 0.06392901390790939f, 0.04577545821666718f, 0.00929491594433784f, 0.9301183819770813f)) * (y_0))), _S122, _S123);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_1;
        var qb_1 : vec3<f32> = vec3<f32>(0.02457859925925732f) - vec3<f32>(0.43295100331306458f) * f_1;
        var x_4 : vec3<f32> = (((mat3x3<f32>(1.76474094390869141f, -0.14702785015106201f, -0.03633683174848557f, -0.67577767372131348f, 1.16025149822235107f, -0.16243644058704376f, -0.08896329253911972f, -0.01322366017848253f, 1.19877326488494873f)) * (((vec3<f32>(0) - (qb_1)) + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * (vec3<f32>(0) - (vec3<f32>(0.0000905370034161f) + vec3<f32>(0.23808099329471588f) * f_1)), _S122))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_1 == i32(3))
        {
            return x_4 * vec3<f32>(0.60000002384185791f);
        }
        return x_4;
    }
    if(code_1 == i32(4))
    {
        var y_2 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var _S125 : f32 = max(y_2.x, max(y_2.y, y_2.z));
        var color_20 : vec3<f32>;
        if(_S125 >= 0.75999999046325684f)
        {
            var peak_0 : f32 = 0.0576000027358532f / (1.0f - _S125) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S125) + 1.0f);
            color_20 = (y_2 - vec3<f32>((g_0 * _S125))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S125));
        }
        else
        {
            color_20 = y_2;
        }
        var _S126 : f32 = max(min(color_20.x, min(color_20.y, color_20.z)), 0.0f);
        var _S127 : f32 = _S126 + 0.03999999910593033f;
        var original_0 : f32;
        if(_S126 < 0.03999999910593033f)
        {
            original_0 = sqrt(_S126 / 6.25f);
        }
        else
        {
            original_0 = _S127;
        }
        return color_20 + vec3<f32>((original_0 - _S126));
    }
    return y_0;
}

fn untoned_0( shown_1 : vec3<f32>) -> vec3<f32>
{
    var y_3 : vec3<f32> = clamp(shown_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var y_4 : vec3<f32>;
    if((frame_0.display_0.z) > 0.5f)
    {
        y_4 = srgb_to_linear_0(y_3);
    }
    else
    {
        y_4 = y_3;
    }
    return untone_curve_0(y_4, i32(frame_0.display_0.y + 0.5f));
}

fn displayed_x3d_0( color_21 : vec3<f32>) -> vec3<f32>
{
    var hdr_0 : bool = (frame_0.extras_0.w) > 0.5f;
    if((frame_0.ambient_0.w) > 0.5f)
    {
        if(hdr_0)
        {
            return color_21 * vec3<f32>(frame_0.display_0.x);
        }
        return clamp(frame_tone_curve_0(color_21 * vec3<f32>(frame_0.display_0.x)), vec3<f32>(0.0f), vec3<f32>(1.0f));
    }
    if(hdr_0)
    {
        return untoned_0(color_21);
    }
    return color_21;
}

struct pixelOutput_1
{
    @location(0) output_2 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) color_22 : vec3<f32>,
};

@fragment
fn background_fragment( _S128 : pixelInput_0, @invariant @builtin(position) clip_4 : vec4<f32>) -> pixelOutput_1
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S129 : array<f32, i32(4)>;
    _S2(&(_S129));
    zone_share_0 = _S129;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S130 : pixelOutput_1 = pixelOutput_1( vec4<f32>(displayed_x3d_0(_S128.color_22), object_0.base_color_0.w) );
    return _S130;
}

struct FaceOutput_0
{
    @invariant @builtin(position) clip_5 : vec4<f32>,
    @location(0) uv_17 : vec2<f32>,
};

struct vertexInput_10
{
    @location(0) position_23 : vec3<f32>,
    @location(1) uv_18 : vec2<f32>,
};

@vertex
fn face_vertex( _S131 : vertexInput_10) -> FaceOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S132 : array<f32, i32(4)>;
    _S2(&(_S132));
    zone_share_0 = _S132;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_7 : FaceOutput_0;
    result_7.clip_5 = far_clip_0(_S131.position_23);
    result_7.uv_17 = _S131.uv_18;
    return result_7;
}

struct pixelOutput_2
{
    @location(0) output_3 : vec4<f32>,
};

struct pixelInput_1
{
    @location(0) uv_19 : vec2<f32>,
};

@fragment
fn face_fragment( _S133 : pixelInput_1, @invariant @builtin(position) clip_6 : vec4<f32>) -> pixelOutput_2
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S134 : array<f32, i32(4)>;
    _S2(&(_S134));
    zone_share_0 = _S134;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var texel_0 : vec4<f32> = (textureSample((base_texture_0), (base_sampler_0), (_S133.uv_19)));
    var _S135 : pixelOutput_2 = pixelOutput_2( vec4<f32>(displayed_x3d_0(texel_0.xyz), texel_0.w) );
    return _S135;
}

struct PanoramaOutput_0
{
    @invariant @builtin(position) clip_7 : vec4<f32>,
    @location(0) direction_3 : vec3<f32>,
};

struct vertexInput_11
{
    @location(0) position_24 : vec3<f32>,
};

@vertex
fn panorama_vertex( _S136 : vertexInput_11) -> PanoramaOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S137 : array<f32, i32(4)>;
    _S2(&(_S137));
    zone_share_0 = _S137;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_8 : PanoramaOutput_0;
    result_8.clip_7 = far_clip_0(_S136.position_24);
    result_8.direction_3 = _S136.position_24;
    return result_8;
}

fn srgb_encode_0( value_0 : vec3<f32>) -> vec3<f32>
{
    var c_3 : vec3<f32> = clamp(value_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(vec3<f32>(1.0549999475479126f) * pow(c_3, vec3<f32>(0.4166666567325592f)) - vec3<f32>(0.05499999970197678f), c_3 * vec3<f32>(12.92000007629394531f), c_3 <= vec3<f32>(0.00313080009073019f));
}

struct pixelOutput_3
{
    @location(0) output_4 : vec4<f32>,
};

struct pixelInput_2
{
    @location(0) direction_4 : vec3<f32>,
};

@fragment
fn panorama_fragment( _S138 : pixelInput_2, @invariant @builtin(position) clip_8 : vec4<f32>) -> pixelOutput_3
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S139 : array<f32, i32(4)>;
    _S2(&(_S139));
    zone_share_0 = _S139;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var d_1 : vec3<f32> = normalize(_S138.direction_4);
    var color_23 : vec3<f32> = (textureSample((base_texture_0), (base_sampler_0), (vec2<f32>(atan2(d_1.z, d_1.x) * 0.15915490686893463f + 0.5f, acos(clamp(d_1.y, -1.0f, 1.0f)) * 0.31830987334251404f)))).xyz * vec3<f32>(object_0.params_0.x);
    var color_24 : vec3<f32>;
    if((frame_0.extras_0.w) <= 0.5f)
    {
        var color_25 : vec3<f32> = frame_tone_curve_0(color_23);
        if((frame_0.display_0.z) > 0.5f)
        {
            color_24 = srgb_encode_0(color_25);
        }
        else
        {
            color_24 = clamp(color_25, vec3<f32>(0.0f), vec3<f32>(1.0f));
        }
    }
    else
    {
        color_24 = color_23;
    }
    var _S140 : pixelOutput_3 = pixelOutput_3( vec4<f32>(color_24, 1.0f) );
    return _S140;
}

struct LineOutput_0
{
    @invariant @builtin(position) clip_9 : vec4<f32>,
    @location(0) color_26 : vec3<f32>,
    @location(1) eye_3 : vec3<f32>,
    @location(2) local_3 : vec3<f32>,
};

struct vertexInput_12
{
    @location(0) position_25 : vec3<f32>,
    @location(1) color_27 : vec3<f32>,
};

@vertex
fn line_vertex( _S141 : vertexInput_12) -> LineOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S142 : array<f32, i32(4)>;
    _S2(&(_S142));
    zone_share_0 = _S142;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var placed_2 : vec4<f32> = (((vec4<f32>(_S141.position_25, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_9 : LineOutput_0;
    result_9.clip_9 = (((placed_2) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    result_9.color_26 = _S141.color_27;
    result_9.eye_3 = placed_2.xyz;
    result_9.local_3 = _S141.position_25;
    return result_9;
}

fn point_square_0( corner_5 : u32,  position_26 : vec3<f32>) -> vec4<f32>
{
    var placed_3 : vec4<f32> = (((vec4<f32>(position_26, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var clip_10 : vec4<f32> = (((placed_3) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var distance_to_0 : f32 = length(placed_3.xyz);
    var a_1 : vec3<f32> = object_0.params_0.xyz;
    var divisor_0 : f32 = a_1.x + a_1.y * distance_to_0 + a_1.z * distance_to_0 * distance_to_0;
    var _S143 : f32 = object_0.emissive_0.z;
    var size_0 : f32;
    if(divisor_0 > 0.0f)
    {
        size_0 = object_0.emissive_0.x / divisor_0;
    }
    else
    {
        size_0 = _S143;
    }
    var _S144 : f32 = clip_10.w;
    return vec4<f32>(clip_10.xy + QUAD_CORNERS_0[corner_5] * vec2<f32>(clamp(size_0, object_0.emissive_0.y, object_0.emissive_0.z)) * vec2<f32>(2.0f) / frame_0.extras_0.yz * vec2<f32>(_S144), clip_10.z, _S144);
}

struct vertexInput_13
{
    @location(0) position_27 : vec3<f32>,
    @location(1) color_28 : vec3<f32>,
};

@vertex
fn point_vertex( _S145 : vertexInput_13, @builtin(vertex_index) corner_6 : u32) -> LineOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S146 : array<f32, i32(4)>;
    _S2(&(_S146));
    zone_share_0 = _S146;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_10 : LineOutput_0;
    result_10.clip_9 = point_square_0(corner_6, _S145.position_27);
    result_10.color_26 = _S145.color_28;
    result_10.eye_3 = (((vec4<f32>(_S145.position_27, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    result_10.local_3 = _S145.position_27;
    return result_10;
}

struct DrawState_0
{
     fog_1 : vec4<f32>,
     flags_1 : vec4<f32>,
     grid_ambient_0 : vec4<f32>,
     grid_directional_0 : vec4<f32>,
     grid_direction_0 : vec4<f32>,
     planes_0 : array<vec4<f32>, i32(8)>,
     wave0_0 : vec4<f32>,
     wave1_0 : vec4<f32>,
     card_0 : vec4<f32>,
};

fn clip_by_planes_0( state_2 : DrawState_0,  plane_count_0 : u32,  local_4 : vec3<f32>)
{
    var plane_0 : u32 = u32(0);
    for(;;)
    {
        if(plane_0 < plane_count_0)
        {
        }
        else
        {
            break;
        }
        if((dot(state_2.planes_0[plane_0], vec4<f32>(local_4, 1.0f))) < 0.0f)
        {
            discard;
        }
        plane_0 = plane_0 + u32(1);
    }
    return;
}

fn fog_mode_0() -> i32
{
    if(local_fog_mode_0 > 0.5f)
    {
        return i32(local_fog_mode_0 + 0.5f) - i32(1);
    }
    return i32(frame_0.extras_0.x + 0.5f);
}

fn fog_colour_density_0() -> vec4<f32>
{
    if(local_fog_mode_0 > 0.5f)
    {
        return local_fog_0;
    }
    return frame_0.fog_0;
}

fn x3d_fogged_0( color_29 : vec3<f32>,  eye_distance_0 : f32) -> vec3<f32>
{
    var mode_1 : i32 = fog_mode_0();
    var fog_state_0 : vec4<f32> = fog_colour_density_0();
    var density_0 : f32 = fog_state_0.w;
    var _S147 : bool;
    if(mode_1 <= i32(0))
    {
        _S147 = true;
    }
    else
    {
        _S147 = density_0 <= 0.0f;
    }
    if(_S147)
    {
        return color_29;
    }
    if(has_fog_depth_0)
    {
        return mix(color_29, fog_state_0.xyz, vec3<f32>(clamp(vertex_fog_depth_0, 0.0f, 1.0f)));
    }
    var reach_0 : f32 = density_0 * eye_distance_0;
    var fog_2 : f32;
    if(mode_1 == i32(1))
    {
        fog_2 = 1.0f - exp(- reach_0);
    }
    else
    {
        if(mode_1 == i32(2))
        {
            fog_2 = reach_0;
        }
        else
        {
            var clear_0 : f32 = 1.0f - reach_0;
            if(clear_0 > 0.0f)
            {
                fog_2 = 1.0f - exp(- reach_0 / max(clear_0, 9.99999997475242708e-07f));
            }
            else
            {
                fog_2 = 1.0f;
            }
        }
    }
    return mix(color_29, fog_state_0.xyz, vec3<f32>(clamp(fog_2, 0.0f, 1.0f)));
}

struct pixelOutput_4
{
    @location(0) output_5 : vec4<f32>,
};

struct pixelInput_3
{
    @location(0) color_30 : vec3<f32>,
    @location(1) eye_4 : vec3<f32>,
    @location(2) local_5 : vec3<f32>,
};

fn clip_by_planes_1( _S148 : u32,  _S149 : u32,  _S150 : vec3<f32>)
{
    var plane_1 : u32 = u32(0);
    for(;;)
    {
        if(plane_1 < _S149)
        {
        }
        else
        {
            break;
        }
        if((dot(draw_states_0[_S148].planes_0[plane_1], vec4<f32>(_S150, 1.0f))) < 0.0f)
        {
            discard;
        }
        plane_1 = plane_1 + u32(1);
    }
    return;
}

@fragment
fn line_fragment( _S151 : pixelInput_3, @invariant @builtin(position) clip_11 : vec4<f32>) -> pixelOutput_4
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S152 : array<f32, i32(4)>;
    _S2(&(_S152));
    zone_share_0 = _S152;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S153 : u32 = u32(object_0.scope_0.y + 0.5f);
        if(((FEATURES_0 & (u32(2)))) != u32(0))
        {
            clip_by_planes_1(_S153, u32(draw_states_0[_S153].flags_1.z + 0.5f), _S151.local_5);
        }
        local_fog_mode_0 = draw_states_0[_S153].flags_1.x;
        local_fog_0 = draw_states_0[_S153].fog_1;
    }
    var _S154 : pixelOutput_4 = pixelOutput_4( vec4<f32>(displayed_x3d_0(x3d_fogged_0(_S151.color_30, length(_S151.eye_4))), 1.0f) );
    return _S154;
}

fn caster_clip_0( position_28 : vec3<f32>) -> vec4<f32>
{
    return (((vec4<f32>(position_28, 1.0f)) * ((((mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)])))))));
}

struct vertexOutput_1
{
    @invariant @builtin(position) output_6 : vec4<f32>,
};

struct vertexInput_14
{
    @location(0) position_29 : vec3<f32>,
};

@vertex
fn shadow_vertex( _S155 : vertexInput_14) -> vertexOutput_1
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S156 : array<f32, i32(4)>;
    _S2(&(_S156));
    zone_share_0 = _S156;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S157 : vertexOutput_1 = vertexOutput_1( caster_clip_0(_S155.position_29) );
    return _S157;
}

struct vertexOutput_2
{
    @invariant @builtin(position) output_7 : vec4<f32>,
};

struct vertexInput_15
{
    @location(0) position_30 : vec3<f32>,
};

@vertex
fn shadow_instanced_vertex( _S158 : vertexInput_15, @builtin(instance_index) instance_8 : u32) -> vertexOutput_2
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S159 : array<f32, i32(4)>;
    _S2(&(_S159));
    zone_share_0 = _S159;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S160 : CasterView_std430_0 = caster_views_0[instance_8];
    var _S161 : vertexOutput_2 = vertexOutput_2( (((vec4<f32>(_S158.position_30, 1.0f)) * ((((mat4x4<f32>(_S160.view_0.data_2[i32(0)][i32(0)], _S160.view_0.data_2[i32(1)][i32(0)], _S160.view_0.data_2[i32(2)][i32(0)], _S160.view_0.data_2[i32(3)][i32(0)], _S160.view_0.data_2[i32(0)][i32(1)], _S160.view_0.data_2[i32(1)][i32(1)], _S160.view_0.data_2[i32(2)][i32(1)], _S160.view_0.data_2[i32(3)][i32(1)], _S160.view_0.data_2[i32(0)][i32(2)], _S160.view_0.data_2[i32(1)][i32(2)], _S160.view_0.data_2[i32(2)][i32(2)], _S160.view_0.data_2[i32(3)][i32(2)], _S160.view_0.data_2[i32(0)][i32(3)], _S160.view_0.data_2[i32(1)][i32(3)], _S160.view_0.data_2[i32(2)][i32(3)], _S160.view_0.data_2[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))))))) );
    return _S161;
}

struct vertexOutput_3
{
    @invariant @builtin(position) output_8 : vec4<f32>,
};

struct vertexInput_16
{
    @location(0) position_31 : vec3<f32>,
    @location(7) joints_10 : vec4<f32>,
    @location(8) weights_10 : vec4<f32>,
};

@vertex
fn shadow_skinned_instanced_vertex( _S162 : vertexInput_16, @builtin(instance_index) instance_9 : u32) -> vertexOutput_3
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S163 : array<f32, i32(4)>;
    _S2(&(_S163));
    zone_share_0 = _S163;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var record_0 : CasterView_std430_0 = caster_views_0[instance_9];
    var _S164 : f32 = record_0.joint_0.x;
    var posed_2 : vec3<f32>;
    if(_S164 > 0.0f)
    {
        posed_2 = (((vec4<f32>(_S162.position_31, 1.0f)) * (skin_of_0(_S162.joints_10, _S162.weights_10, u32(_S164) - u32(1))))).xyz;
    }
    else
    {
        posed_2 = _S162.position_31;
    }
    var _S165 : vertexOutput_3 = vertexOutput_3( (((vec4<f32>(posed_2, 1.0f)) * ((((mat4x4<f32>(record_0.view_0.data_2[i32(0)][i32(0)], record_0.view_0.data_2[i32(1)][i32(0)], record_0.view_0.data_2[i32(2)][i32(0)], record_0.view_0.data_2[i32(3)][i32(0)], record_0.view_0.data_2[i32(0)][i32(1)], record_0.view_0.data_2[i32(1)][i32(1)], record_0.view_0.data_2[i32(2)][i32(1)], record_0.view_0.data_2[i32(3)][i32(1)], record_0.view_0.data_2[i32(0)][i32(2)], record_0.view_0.data_2[i32(1)][i32(2)], record_0.view_0.data_2[i32(2)][i32(2)], record_0.view_0.data_2[i32(3)][i32(2)], record_0.view_0.data_2[i32(0)][i32(3)], record_0.view_0.data_2[i32(1)][i32(3)], record_0.view_0.data_2[i32(2)][i32(3)], record_0.view_0.data_2[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))))))) );
    return _S165;
}

fn posed_position_0( position_32 : vec3<f32>,  joints_11 : vec4<f32>,  weights_11 : vec4<f32>) -> vec3<f32>
{
    if((object_0.scope_0.w) > 0.0f)
    {
        return (((vec4<f32>(position_32, 1.0f)) * (skin_of_0(joints_11, weights_11, u32(object_0.scope_0.w) - u32(1))))).xyz;
    }
    return position_32;
}

struct vertexOutput_4
{
    @invariant @builtin(position) output_9 : vec4<f32>,
};

struct vertexInput_17
{
    @location(0) position_33 : vec3<f32>,
    @location(7) joints_12 : vec4<f32>,
    @location(8) weights_12 : vec4<f32>,
};

@vertex
fn shadow_skinned_vertex( _S166 : vertexInput_17) -> vertexOutput_4
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S167 : array<f32, i32(4)>;
    _S2(&(_S167));
    zone_share_0 = _S167;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S168 : vertexOutput_4 = vertexOutput_4( caster_clip_0(posed_position_0(_S166.position_33, _S166.joints_12, _S166.weights_12)) );
    return _S168;
}

struct vertexOutput_5
{
    @invariant @builtin(position) output_10 : vec4<f32>,
};

struct vertexInput_18
{
    @location(0) position_34 : vec3<f32>,
};

@vertex
fn shadow_waved_vertex( _S169 : vertexInput_18) -> vertexOutput_5
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S170 : array<f32, i32(4)>;
    _S2(&(_S170));
    zone_share_0 = _S170;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var state_3 : u32 = u32(object_0.scope_0.y + 0.5f);
    var _S171 : vertexOutput_5 = vertexOutput_5( caster_clip_0(waved_0(_S169.position_34, vec3<f32>(0.0f, 1.0f, 0.0f), draw_states_0[state_3].wave0_0, draw_states_0[state_3].wave1_0).position_5) );
    return _S171;
}

struct ShadowClipped_0
{
    @invariant @builtin(position) clip_12 : vec4<f32>,
    @location(0) local_6 : vec3<f32>,
};

fn shadow_clipped_0( position_35 : vec3<f32>) -> ShadowClipped_0
{
    var result_11 : ShadowClipped_0;
    result_11.clip_12 = caster_clip_0(position_35);
    result_11.local_6 = position_35;
    return result_11;
}

struct vertexInput_19
{
    @location(0) position_36 : vec3<f32>,
};

@vertex
fn shadow_clipped_vertex( _S172 : vertexInput_19) -> ShadowClipped_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S173 : array<f32, i32(4)>;
    _S2(&(_S173));
    zone_share_0 = _S173;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return shadow_clipped_0(_S172.position_36);
}

struct vertexInput_20
{
    @location(0) position_37 : vec3<f32>,
    @location(7) joints_13 : vec4<f32>,
    @location(8) weights_13 : vec4<f32>,
};

@vertex
fn shadow_skinned_clipped_vertex( _S174 : vertexInput_20) -> ShadowClipped_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S175 : array<f32, i32(4)>;
    _S2(&(_S175));
    zone_share_0 = _S175;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return shadow_clipped_0(posed_position_0(_S174.position_37, _S174.joints_13, _S174.weights_13));
}

struct pixelInput_4
{
    @location(0) local_7 : vec3<f32>,
};

@fragment
fn shadow_clipped_fragment( _S176 : pixelInput_4, @invariant @builtin(position) clip_13 : vec4<f32>)
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S177 : array<f32, i32(4)>;
    _S2(&(_S177));
    zone_share_0 = _S177;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S178 : u32 = u32(object_0.scope_0.y + 0.5f);
    clip_by_planes_1(_S178, u32(draw_states_0[_S178].flags_1.z + 0.5f), _S176.local_7);
    return;
}

struct vertexOutput_6
{
    @invariant @builtin(position) output_11 : vec4<f32>,
};

struct vertexInput_21
{
    @location(0) position_38 : vec3<f32>,
};

@vertex
fn shadow_point_vertex( _S179 : vertexInput_21, @builtin(vertex_index) corner_7 : u32) -> vertexOutput_6
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S180 : array<f32, i32(4)>;
    _S2(&(_S180));
    zone_share_0 = _S180;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S181 : vertexOutput_6 = vertexOutput_6( point_square_0(corner_7, _S179.position_38) );
    return _S181;
}

struct vertexOutput_7
{
    @invariant @builtin(position) output_12 : vec4<f32>,
};

struct vertexInput_22
{
    @location(0) position_39 : vec3<f32>,
};

@vertex
fn pick_line_vertex( _S182 : vertexInput_22) -> vertexOutput_7
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S183 : array<f32, i32(4)>;
    _S2(&(_S183));
    zone_share_0 = _S183;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S184 : vertexOutput_7 = vertexOutput_7( caster_clip_0(_S182.position_39) );
    return _S184;
}

struct vertexOutput_8
{
    @invariant @builtin(position) output_13 : vec4<f32>,
};

struct vertexInput_23
{
    @location(0) position_40 : vec3<f32>,
};

@vertex
fn pick_point_vertex( _S185 : vertexInput_23, @builtin(vertex_index) corner_8 : u32) -> vertexOutput_8
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S186 : array<f32, i32(4)>;
    _S2(&(_S186));
    zone_share_0 = _S186;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S187 : vertexOutput_8 = vertexOutput_8( point_square_0(corner_8, _S185.position_40) );
    return _S187;
}

fn previous_clip_0( model_view_1 : mat4x4<f32>,  position_41 : vec3<f32>) -> vec4<f32>
{
    return ((((((vec4<f32>(position_41, 1.0f)) * (model_view_1)))) * (mat4x4<f32>(motion_table_0[u32(1)].data_2[i32(0)][i32(0)], motion_table_0[u32(1)].data_2[i32(1)][i32(0)], motion_table_0[u32(1)].data_2[i32(2)][i32(0)], motion_table_0[u32(1)].data_2[i32(3)][i32(0)], motion_table_0[u32(1)].data_2[i32(0)][i32(1)], motion_table_0[u32(1)].data_2[i32(1)][i32(1)], motion_table_0[u32(1)].data_2[i32(2)][i32(1)], motion_table_0[u32(1)].data_2[i32(3)][i32(1)], motion_table_0[u32(1)].data_2[i32(0)][i32(2)], motion_table_0[u32(1)].data_2[i32(1)][i32(2)], motion_table_0[u32(1)].data_2[i32(2)][i32(2)], motion_table_0[u32(1)].data_2[i32(3)][i32(2)], motion_table_0[u32(1)].data_2[i32(0)][i32(3)], motion_table_0[u32(1)].data_2[i32(1)][i32(3)], motion_table_0[u32(1)].data_2[i32(2)][i32(3)], motion_table_0[u32(1)].data_2[i32(3)][i32(3)]))));
}

fn with_previous_0( placed_4 : VertexOutput_0,  model_view_2 : mat4x4<f32>,  position_42 : vec3<f32>) -> VertexOutput_0
{
    var result_12 : VertexOutput_0 = placed_4;
    result_12.previous_0 = previous_clip_0(model_view_2, position_42);
    return result_12;
}

struct vertexInput_24
{
    @location(0) position_43 : vec3<f32>,
    @location(1) normal_23 : vec3<f32>,
    @location(2) uv_20 : vec2<f32>,
    @location(3) color_31 : vec4<f32>,
};

@vertex
fn vertex_motion( _S188 : vertexInput_24, @builtin(instance_index) instance_10 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S189 : array<f32, i32(4)>;
    _S2(&(_S189));
    zone_share_0 = _S189;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S190 : VertexInput_0 = VertexInput_0( _S188.position_43, _S188.normal_23, _S188.uv_20, _S188.color_31 );
    return with_previous_0(place_0(plain_input_0(_S190), instance_10), mat4x4<f32>(motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(3)]), _S188.position_43);
}

struct vertexInput_25
{
    @location(0) position_44 : vec3<f32>,
    @location(1) normal_24 : vec3<f32>,
    @location(2) uv_21 : vec2<f32>,
    @location(3) color_32 : vec4<f32>,
    @location(4) tangent_13 : vec4<f32>,
    @location(5) uv1_11 : vec2<f32>,
    @location(6) uv3_11 : vec4<f32>,
    @location(9) fog_depth_11 : f32,
};

@vertex
fn vertex_motion_mapped( _S191 : vertexInput_25, @builtin(instance_index) instance_11 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S192 : array<f32, i32(4)>;
    _S2(&(_S192));
    zone_share_0 = _S192;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S193 : MappedInput_0 = MappedInput_0( _S191.position_44, _S191.normal_24, _S191.uv_21, _S191.color_32, _S191.tangent_13, _S191.uv1_11, _S191.uv3_11, _S191.fog_depth_11 );
    return with_previous_0(place_0(_S193, instance_11), mat4x4<f32>(motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(3)]), _S191.position_44);
}

fn previous_skin_0( joints_14 : vec4<f32>,  weights_14 : vec4<f32>,  first_1 : u32) -> mat4x4<f32>
{
    var _S194 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(3)]);
    var _S195 : mat4x4<f32> = mat4x4<f32>(weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x);
    var _S196 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(3)]);
    var _S197 : mat4x4<f32> = mat4x4<f32>(weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y);
    var _S198 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(3)]);
    var _S199 : mat4x4<f32> = mat4x4<f32>(weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z);
    var _S200 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(3)]);
    var _S201 : mat4x4<f32> = mat4x4<f32>(weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w);
    return mat4x4<f32>(_S195[0] * _S194[0], _S195[1] * _S194[1], _S195[2] * _S194[2], _S195[3] * _S194[3]) + mat4x4<f32>(_S197[0] * _S196[0], _S197[1] * _S196[1], _S197[2] * _S196[2], _S197[3] * _S196[3]) + mat4x4<f32>(_S199[0] * _S198[0], _S199[1] * _S198[1], _S199[2] * _S198[2], _S199[3] * _S198[3]) + mat4x4<f32>(_S201[0] * _S200[0], _S201[1] * _S200[1], _S201[2] * _S200[2], _S201[3] * _S200[3]);
}

struct vertexInput_26
{
    @location(0) position_45 : vec3<f32>,
    @location(1) normal_25 : vec3<f32>,
    @location(2) uv_22 : vec2<f32>,
    @location(3) color_33 : vec4<f32>,
    @location(4) tangent_14 : vec4<f32>,
    @location(5) uv1_12 : vec2<f32>,
    @location(6) uv3_12 : vec4<f32>,
    @location(9) fog_depth_12 : f32,
    @location(7) joints_15 : vec4<f32>,
    @location(8) weights_15 : vec4<f32>,
};

fn previous_pose_0( _S202 : SkinnedInput_0) -> vec3<f32>
{
    var _S203 : f32 = object_0.scope_0.w;
    if(_S203 > 0.0f)
    {
        return (((vec4<f32>(_S202.position_16, 1.0f)) * (previous_skin_0(_S202.joints_2, _S202.weights_2, u32(_S203) - u32(1))))).xyz;
    }
    return _S202.position_16;
}

@vertex
fn vertex_motion_skinned( _S204 : vertexInput_26, @builtin(instance_index) instance_12 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S205 : array<f32, i32(4)>;
    _S2(&(_S205));
    zone_share_0 = _S205;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S206 : SkinnedInput_0 = SkinnedInput_0( _S204.position_45, _S204.normal_25, _S204.uv_22, _S204.color_33, _S204.tangent_14, _S204.uv1_12, _S204.uv3_12, _S204.fog_depth_12, _S204.joints_15, _S204.weights_15 );
    return with_previous_0(place_0(pose_of_0(_S206), instance_12), mat4x4<f32>(motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(3)]), previous_pose_0(_S206));
}

struct vertexInput_27
{
    @location(0) position_46 : vec3<f32>,
    @location(1) normal_26 : vec3<f32>,
    @location(2) uv_23 : vec2<f32>,
    @location(3) color_34 : vec4<f32>,
};

@vertex
fn vertex_motion_instanced( _S207 : vertexInput_27, @builtin(instance_index) instance_13 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S208 : array<f32, i32(4)>;
    _S2(&(_S208));
    zone_share_0 = _S208;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S209 : VertexInput_0 = VertexInput_0( _S207.position_46, _S207.normal_26, _S207.uv_23, _S207.color_34 );
    return with_previous_0(place_1(plain_input_0(_S209), instance_13, instance_13), mat4x4<f32>(instance_before_0[instance_13].data_2[i32(0)][i32(0)], instance_before_0[instance_13].data_2[i32(1)][i32(0)], instance_before_0[instance_13].data_2[i32(2)][i32(0)], instance_before_0[instance_13].data_2[i32(3)][i32(0)], instance_before_0[instance_13].data_2[i32(0)][i32(1)], instance_before_0[instance_13].data_2[i32(1)][i32(1)], instance_before_0[instance_13].data_2[i32(2)][i32(1)], instance_before_0[instance_13].data_2[i32(3)][i32(1)], instance_before_0[instance_13].data_2[i32(0)][i32(2)], instance_before_0[instance_13].data_2[i32(1)][i32(2)], instance_before_0[instance_13].data_2[i32(2)][i32(2)], instance_before_0[instance_13].data_2[i32(3)][i32(2)], instance_before_0[instance_13].data_2[i32(0)][i32(3)], instance_before_0[instance_13].data_2[i32(1)][i32(3)], instance_before_0[instance_13].data_2[i32(2)][i32(3)], instance_before_0[instance_13].data_2[i32(3)][i32(3)]), _S207.position_46);
}

struct vertexInput_28
{
    @location(0) position_47 : vec3<f32>,
    @location(1) normal_27 : vec3<f32>,
    @location(2) uv_24 : vec2<f32>,
    @location(3) color_35 : vec4<f32>,
    @location(4) tangent_15 : vec4<f32>,
    @location(5) uv1_13 : vec2<f32>,
    @location(6) uv3_13 : vec4<f32>,
    @location(9) fog_depth_13 : f32,
};

@vertex
fn vertex_motion_instanced_mapped( _S210 : vertexInput_28, @builtin(instance_index) instance_14 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S211 : array<f32, i32(4)>;
    _S2(&(_S211));
    zone_share_0 = _S211;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S212 : MappedInput_0 = MappedInput_0( _S210.position_47, _S210.normal_27, _S210.uv_24, _S210.color_35, _S210.tangent_15, _S210.uv1_13, _S210.uv3_13, _S210.fog_depth_13 );
    return with_previous_0(place_1(_S212, instance_14, instance_14), mat4x4<f32>(instance_before_0[instance_14].data_2[i32(0)][i32(0)], instance_before_0[instance_14].data_2[i32(1)][i32(0)], instance_before_0[instance_14].data_2[i32(2)][i32(0)], instance_before_0[instance_14].data_2[i32(3)][i32(0)], instance_before_0[instance_14].data_2[i32(0)][i32(1)], instance_before_0[instance_14].data_2[i32(1)][i32(1)], instance_before_0[instance_14].data_2[i32(2)][i32(1)], instance_before_0[instance_14].data_2[i32(3)][i32(1)], instance_before_0[instance_14].data_2[i32(0)][i32(2)], instance_before_0[instance_14].data_2[i32(1)][i32(2)], instance_before_0[instance_14].data_2[i32(2)][i32(2)], instance_before_0[instance_14].data_2[i32(3)][i32(2)], instance_before_0[instance_14].data_2[i32(0)][i32(3)], instance_before_0[instance_14].data_2[i32(1)][i32(3)], instance_before_0[instance_14].data_2[i32(2)][i32(3)], instance_before_0[instance_14].data_2[i32(3)][i32(3)]), _S210.position_47);
}

struct vertexInput_29
{
    @location(0) position_48 : vec3<f32>,
    @location(1) normal_28 : vec3<f32>,
    @location(2) uv_25 : vec2<f32>,
    @location(3) color_36 : vec4<f32>,
    @location(4) tangent_16 : vec4<f32>,
    @location(5) uv1_14 : vec2<f32>,
    @location(6) uv3_14 : vec4<f32>,
    @location(9) fog_depth_14 : f32,
    @location(7) joints_16 : vec4<f32>,
    @location(8) weights_16 : vec4<f32>,
};

fn previous_pose_1( _S213 : SkinnedInput_0,  _S214 : u32) -> vec3<f32>
{
    var _S215 : f32 = instances_0[_S214].scope_0.w;
    if(_S215 > 0.0f)
    {
        return (((vec4<f32>(_S213.position_16, 1.0f)) * (previous_skin_0(_S213.joints_2, _S213.weights_2, u32(_S215) - u32(1))))).xyz;
    }
    return _S213.position_16;
}

@vertex
fn vertex_motion_skinned_instanced( _S216 : vertexInput_29, @builtin(instance_index) instance_15 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S217 : array<f32, i32(4)>;
    _S2(&(_S217));
    zone_share_0 = _S217;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S218 : SkinnedInput_0 = SkinnedInput_0( _S216.position_48, _S216.normal_28, _S216.uv_25, _S216.color_36, _S216.tangent_16, _S216.uv1_14, _S216.uv3_14, _S216.fog_depth_14, _S216.joints_16, _S216.weights_16 );
    return with_previous_0(place_1(pose_of_1(_S218, instance_15), instance_15, instance_15), mat4x4<f32>(instance_before_0[instance_15].data_2[i32(0)][i32(0)], instance_before_0[instance_15].data_2[i32(1)][i32(0)], instance_before_0[instance_15].data_2[i32(2)][i32(0)], instance_before_0[instance_15].data_2[i32(3)][i32(0)], instance_before_0[instance_15].data_2[i32(0)][i32(1)], instance_before_0[instance_15].data_2[i32(1)][i32(1)], instance_before_0[instance_15].data_2[i32(2)][i32(1)], instance_before_0[instance_15].data_2[i32(3)][i32(1)], instance_before_0[instance_15].data_2[i32(0)][i32(2)], instance_before_0[instance_15].data_2[i32(1)][i32(2)], instance_before_0[instance_15].data_2[i32(2)][i32(2)], instance_before_0[instance_15].data_2[i32(3)][i32(2)], instance_before_0[instance_15].data_2[i32(0)][i32(3)], instance_before_0[instance_15].data_2[i32(1)][i32(3)], instance_before_0[instance_15].data_2[i32(2)][i32(3)], instance_before_0[instance_15].data_2[i32(3)][i32(3)]), previous_pose_1(_S218, instance_15));
}

fn wire_line_corner_0( index_5 : u32) -> u32
{
    return (index_5 % u32(6) / u32(2) + index_5 % u32(2)) % u32(3);
}

fn wire_motion_0( face_9 : u32,  corner_9 : u32,  instance_16 : u32) -> VertexOutput_0
{
    return with_previous_0(wire_vertex_0(face_9, corner_9), mat4x4<f32>(motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(3)]), wire_position_0(face_9, corner_9));
}

@vertex
fn vertex_motion_wire_lines(@builtin(vertex_index) index_6 : u32, @builtin(instance_index) instance_17 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S219 : array<f32, i32(4)>;
    _S2(&(_S219));
    zone_share_0 = _S219;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_motion_0(index_6 / u32(6), wire_line_corner_0(index_6), instance_17);
}

@vertex
fn vertex_motion_wire_points(@builtin(vertex_index) index_7 : u32, @builtin(instance_index) instance_18 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S220 : array<f32, i32(4)>;
    _S2(&(_S220));
    zone_share_0 = _S220;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_motion_0(index_7 / u32(3), index_7 % u32(3), instance_18);
}

fn wire_previous_position_0( face_10 : u32,  corner_10 : u32) -> vec3<f32>
{
    var position_49 : vec3<f32> = wire_position_0(face_10, corner_10);
    if((object_0.scope_0.w) <= 0.0f)
    {
        return position_49;
    }
    var joints_17 : vec4<f32>;
    var weights_17 : vec4<f32>;
    wire_joints_2(wire_indices_0[u32(3) * face_10 + corner_10], &(joints_17), &(weights_17));
    return (((vec4<f32>(position_49, 1.0f)) * (previous_skin_0(joints_17, weights_17, u32(object_0.scope_0.w) - u32(1))))).xyz;
}

fn wire_skinned_motion_0( face_11 : u32,  corner_11 : u32,  instance_19 : u32) -> VertexOutput_0
{
    return with_previous_0(wire_posed_vertex_0(face_11, corner_11), mat4x4<f32>(motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(3)]), wire_previous_position_0(face_11, corner_11));
}

@vertex
fn vertex_motion_wire_skinned_lines(@builtin(vertex_index) index_8 : u32, @builtin(instance_index) instance_20 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S221 : array<f32, i32(4)>;
    _S2(&(_S221));
    zone_share_0 = _S221;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_skinned_motion_0(index_8 / u32(6), wire_line_corner_0(index_8), instance_20);
}

@vertex
fn vertex_motion_wire_skinned_points(@builtin(vertex_index) index_9 : u32, @builtin(instance_index) instance_21 : u32) -> VertexOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S222 : array<f32, i32(4)>;
    _S2(&(_S222));
    zone_share_0 = _S222;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_skinned_motion_0(index_9 / u32(3), index_9 % u32(3), instance_21);
}

fn DrawState_x24init_0( fog_3 : vec4<f32>,  flags_3 : vec4<f32>,  grid_ambient_1 : vec4<f32>,  grid_directional_1 : vec4<f32>,  grid_direction_1 : vec4<f32>,  planes_1 : array<vec4<f32>, i32(8)>,  wave0_2 : vec4<f32>,  wave1_2 : vec4<f32>,  card_3 : vec4<f32>) -> DrawState_0
{
    var _S223 : DrawState_0;
    _S223.fog_1 = fog_3;
    _S223.flags_1 = flags_3;
    _S223.grid_ambient_0 = grid_ambient_1;
    _S223.grid_directional_0 = grid_directional_1;
    _S223.grid_direction_0 = grid_direction_1;
    _S223.planes_0 = planes_1;
    _S223.wave0_0 = wave0_2;
    _S223.wave1_0 = wave1_2;
    _S223.card_0 = card_3;
    return _S223;
}

fn ibl_mode_0() -> f32
{
    if(environment_scoped_out_0)
    {
        return 0.0f;
    }
    return frame_0.ibl_0.x;
}

fn zone_distance_0( i_1 : u32,  p_2 : vec3<f32>) -> f32
{
    var s_0 : vec4<f32> = zone_states_0[zone_slot_0].shape_0[i_1];
    var kind_1 : i32 = i32(zone_states_0[zone_slot_0].kinds_0[i_1] + 0.5f);
    if(kind_1 == i32(1))
    {
        var q_0 : vec3<f32> = abs(p_2) - s_0.xyz;
        return length(max(q_0, vec3<f32>(0.0f))) + min(max(q_0.x, max(q_0.y, q_0.z)), 0.0f);
    }
    if(kind_1 == i32(2))
    {
        return length(p_2) - s_0.x;
    }
    if(kind_1 == i32(3))
    {
        var _S224 : vec3<f32> = s_0.xyz;
        var k0_0 : f32 = length(p_2 / _S224);
        var k1_0 : f32 = length(p_2 / (_S224 * _S224));
        if(k1_0 > 9.99999997475242708e-07f)
        {
            return k0_0 * (k0_0 - 1.0f) / k1_0;
        }
        return - min(s_0.x, min(s_0.y, s_0.z));
    }
    var r1_0 : f32 = s_0.x;
    var r2_0 : f32 = s_0.y;
    var h_3 : f32 = s_0.z;
    var q_1 : vec2<f32> = vec2<f32>(length(p_2.xz), p_2.y);
    var sign_of_0 : f32;
    if(kind_1 == i32(4))
    {
        q_1[i32(1)] = q_1.y + 0.5f * h_3;
        var b_1 : f32 = (r1_0 - r2_0) / max(h_3, 9.99999997475242708e-07f);
        if((abs(b_1)) >= 1.0f)
        {
            var _S225 : vec2<f32> = q_1;
            if(r1_0 >= r2_0)
            {
                sign_of_0 = 0.0f;
            }
            else
            {
                sign_of_0 = h_3;
            }
            return length(_S225 - vec2<f32>(0.0f, sign_of_0)) - max(r1_0, r2_0);
        }
        var a_2 : f32 = sqrt(1.0f - b_1 * b_1);
        var k_0 : f32 = dot(q_1, vec2<f32>(- b_1, a_2));
        if(k_0 < 0.0f)
        {
            return length(q_1) - r1_0;
        }
        if(k_0 > (a_2 * h_3))
        {
            return length(q_1 - vec2<f32>(0.0f, h_3)) - r2_0;
        }
        return dot(q_1, vec2<f32>(a_2, b_1)) - r1_0;
    }
    var half_h_0 : f32 = 0.5f * h_3;
    var k1_1 : vec2<f32> = vec2<f32>(r2_0, half_h_0);
    var k2_0 : vec2<f32> = vec2<f32>(r2_0 - r1_0, 2.0f * half_h_0);
    var _S226 : f32 = q_1.x;
    var _S227 : f32 = q_1.x;
    if((q_1.y) < 0.0f)
    {
        sign_of_0 = r1_0;
    }
    else
    {
        sign_of_0 = r2_0;
    }
    var _S228 : f32 = abs(q_1.y) - half_h_0;
    var ca_0 : vec2<f32> = vec2<f32>(_S226 - min(_S227, sign_of_0), _S228);
    var cb_0 : vec2<f32> = q_1 - k1_1 + k2_0 * vec2<f32>(clamp(dot(k1_1 - q_1, k2_0) / max(dot(k2_0, k2_0), 9.999999960041972e-13f), 0.0f, 1.0f));
    var _S229 : bool;
    if((cb_0.x) < 0.0f)
    {
        _S229 = _S228 < 0.0f;
    }
    else
    {
        _S229 = false;
    }
    if(_S229)
    {
        sign_of_0 = -1.0f;
    }
    else
    {
        sign_of_0 = 1.0f;
    }
    return sign_of_0 * sqrt(min(dot(ca_0, ca_0), dot(cb_0, cb_0)));
}

fn zone_weight_0( i_2 : u32,  world_0 : vec3<f32>) -> f32
{
    if((zone_states_0[zone_slot_0].kinds_0[i_2]) < 0.5f)
    {
        return 1.0f;
    }
    var d_2 : f32 = zone_distance_0(i_2, (((vec4<f32>(world_0, 1.0f)) * (mat4x4<f32>(zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(0)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(1)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(2)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(3)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(0)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(1)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(2)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(3)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(0)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(1)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(2)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(3)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(0)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(1)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(2)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_2].data_2[i32(3)][i32(3)])))).xyz);
    var blend_0 : f32 = zone_states_0[zone_slot_0].light_0[i_2].y;
    if(blend_0 <= 0.0f)
    {
        var _S230 : f32;
        if(d_2 <= 0.0020000000949949f)
        {
            _S230 = 1.0f;
        }
        else
        {
            _S230 = 0.0f;
        }
        return _S230;
    }
    return 1.0f - smoothstep(0.0f, blend_0, d_2);
}

fn zone_shares_0( world_1 : vec3<f32>,  probes_0 : bool)
{
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    var _S231 : u32 = u32(zone_states_0[zone_slot_0].count_0.x + 0.5f);
    zone_count_0 = _S231;
    if(_S231 == u32(0))
    {
        return;
    }
    var left_0 : f32 = 1.0f;
    var scene_0 : f32 = 0.0f;
    var own_2 : f32 = 0.0f;
    var k_1 : i32 = i32(3);
    for(;;)
    {
        if(k_1 >= i32(0))
        {
        }
        else
        {
            break;
        }
        var i_3 : u32 = u32(k_1);
        zone_share_0[i_3] = 0.0f;
        if(i_3 >= zone_count_0)
        {
            k_1 = k_1 - i32(1);
            continue;
        }
        var share_0 : f32 = zone_weight_0(i_3, world_1) * left_0;
        var _S232 : f32 = left_0 - share_0;
        var scaled_0 : f32 = share_0 * zone_states_0[zone_slot_0].light_0[i_3].x;
        var _S233 : f32 = zone_states_0[zone_slot_0].light_0[i_3].z;
        if(_S233 < -1.5f)
        {
            left_0 = _S232;
            k_1 = k_1 - i32(1);
            continue;
        }
        var _S234 : bool;
        if(_S233 < -0.5f)
        {
            _S234 = true;
        }
        else
        {
            _S234 = !probes_0;
        }
        var scene_1 : f32;
        var own_3 : f32;
        if(_S234)
        {
            scene_1 = scene_0 + scaled_0;
            own_3 = own_2;
        }
        else
        {
            zone_share_0[i_3] = scaled_0;
            var _S235 : f32 = own_2 + scaled_0;
            scene_1 = scene_0;
            own_3 = _S235;
        }
        left_0 = _S232;
        scene_0 = scene_1;
        own_2 = own_3;
        k_1 = k_1 - i32(1);
    }
    var _S236 : f32 = scene_0 + left_0;
    zone_scene_0 = _S236;
    zone_all_0 = _S236 + own_2;
    return;
}

fn uv_for_0( channel_0 : u32,  uv0_0 : vec2<f32>,  uv1_15 : vec2<f32>) -> vec2<f32>
{
    var code_2 : u32 = ((((mapping_0.codes_0[channel_0 / u32(6)]) >> ((u32(5) * (channel_0 % u32(6)))))) & (u32(31)));
    var at_9 : vec2<f32>;
    if(((code_2 & (u32(3)))) == u32(1))
    {
        at_9 = uv1_15;
    }
    else
    {
        at_9 = uv0_0;
    }
    var slot_0 : u32 = (code_2 >> (u32(2)));
    if(slot_0 > u32(0))
    {
        var st_0 : vec3<f32> = vec3<f32>(at_9, 1.0f);
        var _S237 : u32 = u32(2) * slot_0;
        at_9 = vec2<f32>(dot(mapping_0.rows_0[_S237 - u32(2)].xyz, st_0), dot(mapping_0.rows_0[_S237 - u32(1)].xyz, st_0));
    }
    return at_9;
}

fn ext_layer_0( which_0 : u32) -> i32
{
    var _S238 : u32 = mapping_0.layers_0.x;
    var word_0 : u32;
    if(which_0 >= u32(12))
    {
        word_0 = mapping_0.layers_0.w;
    }
    else
    {
        if(which_0 >= u32(6))
        {
            word_0 = mapping_0.layers_0.y;
        }
        else
        {
            word_0 = _S238;
        }
    }
    return i32((((word_0 >> ((u32(5) * (which_0 % u32(6)))))) & (u32(31)))) - i32(1);
}

fn ext_texel_0( which_1 : u32,  uv0_1 : vec2<f32>,  uv1_16 : vec2<f32>) -> vec4<f32>
{
    var layer_0 : i32 = ext_layer_0(which_1);
    if(layer_0 < i32(0))
    {
        return vec4<f32>(1.0f);
    }
    var _S239 : vec3<f32> = vec3<f32>(uv_for_0(u32(6) + which_1, uv0_1, uv1_16), f32(layer_0));
    return (textureSampleBias((extension_maps_0), (extension_sampler_0), ((_S239)).xy, i32(((_S239)).z), (frame_0.target_size_0.z)));
}

fn to_world_0( direction_5 : vec3<f32>) -> vec3<f32>
{
    return normalize((((vec4<f32>(direction_5, 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz);
}

fn layer_texture_cube_0( slot_1 : u32,  direction_6 : vec3<f32>) -> vec4<f32>
{
    var at_10 : vec4<f32> = vec4<f32>(direction_6, 0.0f);
    if(slot_1 == u32(0))
    {
        return (textureSample((layer_cube_0), (layer_sampler0_0), ((at_10)).xyz, i32(((at_10)).w)));
    }
    if(slot_1 == u32(1))
    {
        return (textureSample((layer_cube_0), (layer_sampler1_0), ((at_10)).xyz, i32(((at_10)).w)));
    }
    if(slot_1 == u32(2))
    {
        return (textureSample((layer_cube_0), (layer_sampler2_0), ((at_10)).xyz, i32(((at_10)).w)));
    }
    return (textureSample((layer_cube_0), (layer_sampler3_0), ((at_10)).xyz, i32(((at_10)).w)));
}

fn layer_texture_volume_0( slot_2 : u32,  at_11 : vec3<f32>) -> vec4<f32>
{
    if(slot_2 == u32(0))
    {
        return (textureSample((layer_volume_0), (layer_sampler0_0), (at_11)));
    }
    if(slot_2 == u32(1))
    {
        return (textureSample((layer_volume_0), (layer_sampler1_0), (at_11)));
    }
    if(slot_2 == u32(2))
    {
        return (textureSample((layer_volume_0), (layer_sampler2_0), (at_11)));
    }
    return (textureSample((layer_volume_0), (layer_sampler3_0), (at_11)));
}

fn layer_texture_2d_0( slot_3 : u32,  uv_26 : vec2<f32>) -> vec4<f32>
{
    if(slot_3 == u32(0))
    {
        return (textureSample((layer_texture0_0), (layer_sampler0_0), (uv_26)));
    }
    if(slot_3 == u32(1))
    {
        return (textureSample((layer_texture1_0), (layer_sampler1_0), (uv_26)));
    }
    if(slot_3 == u32(2))
    {
        return (textureSample((layer_texture2_0), (layer_sampler2_0), (uv_26)));
    }
    return (textureSample((layer_texture3_0), (layer_sampler3_0), (uv_26)));
}

fn layer_operation_0( mode_2 : u32,  arg1_0 : vec4<f32>,  arg2_0 : vec4<f32>,  diffuse_0 : vec4<f32>,  factor_0 : vec4<f32>) -> vec4<f32>
{
    var _S240 : bool;
    if(mode_2 == u32(2))
    {
        _S240 = true;
    }
    else
    {
        _S240 = mode_2 == u32(18);
    }
    if(_S240)
    {
        return arg1_0;
    }
    if(mode_2 == u32(19))
    {
        _S240 = true;
    }
    else
    {
        _S240 = mode_2 == u32(20);
    }
    if(_S240)
    {
        return arg2_0;
    }
    if(mode_2 == u32(3))
    {
        return arg1_0 * arg2_0 * vec4<f32>(2.0f);
    }
    if(mode_2 == u32(4))
    {
        return arg1_0 * arg2_0 * vec4<f32>(4.0f);
    }
    if(mode_2 == u32(5))
    {
        return arg1_0 + arg2_0;
    }
    if(mode_2 == u32(6))
    {
        return arg1_0 + arg2_0 - vec4<f32>(0.5f);
    }
    if(mode_2 == u32(7))
    {
        return (arg1_0 + arg2_0 - vec4<f32>(0.5f)) * vec4<f32>(2.0f);
    }
    if(mode_2 == u32(8))
    {
        return arg1_0 + (vec4<f32>(1.0f) - arg1_0) * arg2_0;
    }
    if(mode_2 == u32(9))
    {
        return arg1_0 - arg2_0;
    }
    if(mode_2 == u32(10))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(diffuse_0.w));
    }
    if(mode_2 == u32(11))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(arg1_0.w));
    }
    if(mode_2 == u32(12))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(factor_0.w));
    }
    if(mode_2 == u32(13))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(arg2_0.w));
    }
    if(mode_2 == u32(14))
    {
        return arg1_0 + vec4<f32>(arg1_0.w) * arg2_0;
    }
    if(mode_2 == u32(15))
    {
        return vec4<f32>((1.0f - arg1_0.w)) * arg2_0 + arg1_0;
    }
    if(mode_2 == u32(16))
    {
        var _S241 : f32 = arg1_0.w;
        return vec4<f32>((vec3<f32>(1.0f) - arg1_0.xyz) * arg2_0.xyz + vec3<f32>(_S241), (1.0f - _S241) * arg2_0.w + _S241);
    }
    if(mode_2 == u32(17))
    {
        var _S242 : vec3<f32> = vec3<f32>(2.0f);
        var _S243 : vec3<f32> = vec3<f32>(1.0f);
        var product_0 : f32 = dot(arg1_0.xyz * _S242 - _S243, arg2_0.xyz * _S242 - _S243);
        return vec4<f32>(product_0, product_0, product_0, product_0);
    }
    return arg1_0 * arg2_0;
}

fn projected_color_0( eye_position_1 : vec3<f32>,  eye_normal_1 : vec3<f32>,  lights_off_0 : u32) -> vec3<f32>
{
    var _S244 : vec3<f32> = vec3<f32>(1.0f);
    var _S245 : vec3<f32> = (((vec4<f32>(eye_position_1, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S246 : vec3<f32> = (((vec4<f32>(eye_normal_1, 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S247 : u32 = min(frame_0.projector_count_0.x, u32(4));
    var found_0 : vec3<f32> = _S244;
    var i_4 : u32 = u32(0);
    for(;;)
    {
        if(i_4 < _S247)
        {
        }
        else
        {
            break;
        }
        if(((lights_off_0 & (((u32(1) << ((u32(16) + i_4))))))) != u32(0))
        {
            i_4 = i_4 + u32(1);
            continue;
        }
        var clip_14 : vec4<f32> = (((vec4<f32>(_S245, 1.0f)) * (mat4x4<f32>(frame_0.projector_matrices_0.data_1[i_4].data_0[i32(0)][i32(0)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(1)][i32(0)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(2)][i32(0)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(3)][i32(0)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(0)][i32(1)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(1)][i32(1)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(2)][i32(1)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(3)][i32(1)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(0)][i32(2)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(1)][i32(2)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(2)][i32(2)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(3)][i32(2)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(0)][i32(3)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(1)][i32(3)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(2)][i32(3)], frame_0.projector_matrices_0.data_1[i_4].data_0[i32(3)][i32(3)]))));
        var _S248 : f32 = clip_14.w;
        if(_S248 <= 0.0f)
        {
            i_4 = i_4 + u32(1);
            continue;
        }
        var ndc_0 : vec3<f32> = clip_14.xyz / vec3<f32>(_S248);
        var _S249 : bool;
        if((abs(ndc_0.x)) > 1.0f)
        {
            _S249 = true;
        }
        else
        {
            _S249 = (abs(ndc_0.y)) > 1.0f;
        }
        if(_S249)
        {
            i_4 = i_4 + u32(1);
            continue;
        }
        var bounds_1 : u32 = u32(frame_0.projector_aims_0[i_4].w + 0.5f);
        var _S250 : bool;
        if(((bounds_1 & (u32(1)))) != u32(0))
        {
            _S250 = (ndc_0.z) < -1.0f;
        }
        else
        {
            _S250 = false;
        }
        if(_S250)
        {
            i_4 = i_4 + u32(1);
            continue;
        }
        var _S251 : bool;
        if(((bounds_1 & (u32(2)))) != u32(0))
        {
            _S251 = (ndc_0.z) > 1.0f;
        }
        else
        {
            _S251 = false;
        }
        if(_S251)
        {
            i_4 = i_4 + u32(1);
            continue;
        }
        var _S252 : vec3<f32> = (vec3<f32>(0) - (frame_0.projector_aims_0[i_4].xyz));
        var toward_0 : vec3<f32>;
        if((frame_0.projector_places_0[i_4].w) > 0.5f)
        {
            toward_0 = frame_0.projector_places_0[i_4].xyz - _S245;
        }
        else
        {
            toward_0 = _S252;
        }
        if((dot(_S246, toward_0)) <= 0.0f)
        {
            i_4 = i_4 + u32(1);
            continue;
        }
        var _S253 : vec3<f32> = vec3<f32>(ndc_0.xy * vec2<f32>(0.5f) + vec2<f32>(0.5f), f32(i_4));
        var texel_1 : vec4<f32> = (textureSample((projector_images_0), (environment_sampler_0), ((_S253)).xy, i32(((_S253)).z)));
        found_0 = found_0 * mix(_S244, texel_1.xyz * frame_0.projector_colors_0[i_4].xyz, vec3<f32>(clamp(texel_1.w * frame_0.projector_colors_0[i_4].w, 0.0f, 1.0f)));
        i_4 = i_4 + u32(1);
    }
    return found_0;
}

fn hatch_line_0( coordinate_0 : f32) -> bool
{
    return (coordinate_0 - 8.0f * floor(coordinate_0 / 8.0f)) < 1.0f;
}

fn on_hatch_0( style_0 : u32,  pixel_0 : vec2<f32>) -> bool
{
    var _S254 : f32 = floor(pixel_0.x);
    var _S255 : f32 = frame_0.target_size_0.y - 1.0f - floor(pixel_0.y);
    var horizontal_0 : bool = hatch_line_0(_S255);
    var vertical_0 : bool = hatch_line_0(_S254);
    var rising_0 : bool = hatch_line_0(_S254 - _S255);
    var falling_0 : bool = hatch_line_0(_S254 + _S255);
    if(style_0 == u32(1))
    {
        return horizontal_0;
    }
    if(style_0 == u32(2))
    {
        return vertical_0;
    }
    if(style_0 == u32(3))
    {
        return rising_0;
    }
    if(style_0 == u32(4))
    {
        return falling_0;
    }
    var _S256 : bool;
    if(style_0 == u32(5))
    {
        if(horizontal_0)
        {
            _S256 = true;
        }
        else
        {
            _S256 = vertical_0;
        }
        return _S256;
    }
    if(style_0 == u32(6))
    {
        if(rising_0)
        {
            _S256 = true;
        }
        else
        {
            _S256 = falling_0;
        }
        return _S256;
    }
    return false;
}

fn finish_0( color_in_0 : vec3<f32>,  toned_0 : bool,  eye_distance_1 : f32,  draw_linear_0 : bool) -> vec3<f32>
{
    var mode_3 : i32 = fog_mode_0();
    var hdr_1 : bool = (frame_0.extras_0.w) > 0.5f;
    var _S257 : bool;
    if(mode_3 == i32(1))
    {
        _S257 = true;
    }
    else
    {
        if(mode_3 > i32(1))
        {
            _S257 = !draw_linear_0;
        }
        else
        {
            _S257 = false;
        }
    }
    var color_37 : vec3<f32>;
    if(_S257)
    {
        color_37 = x3d_fogged_0(color_in_0, eye_distance_1);
    }
    else
    {
        color_37 = color_in_0;
    }
    if(hdr_1)
    {
        _S257 = toned_0;
    }
    else
    {
        _S257 = false;
    }
    if(_S257)
    {
        _S257 = draw_linear_0 == ((frame_0.display_0.z) > 0.5f);
    }
    else
    {
        _S257 = false;
    }
    if(_S257)
    {
        _S257 = mode_3 <= i32(1);
    }
    else
    {
        _S257 = false;
    }
    if(_S257)
    {
        return color_37;
    }
    if(toned_0)
    {
        color_37 = frame_tone_curve_0(color_37);
    }
    if(draw_linear_0)
    {
        color_37 = srgb_encode_0(color_37);
    }
    else
    {
        color_37 = clamp(color_37, vec3<f32>(0.0f), vec3<f32>(1.0f));
    }
    if(mode_3 > i32(1))
    {
        _S257 = draw_linear_0;
    }
    else
    {
        _S257 = false;
    }
    if(_S257)
    {
        color_37 = x3d_fogged_0(color_37, eye_distance_1);
    }
    if(hdr_1)
    {
        return untoned_0(color_37);
    }
    return color_37;
}

fn wave_gust_0( at_12 : vec2<f32>,  heading_0 : f32,  when_0 : f32,  scale_1 : f32,  speed_0 : f32) -> f32
{
    var _S258 : f32 = speed_0 * 0.60000002384185791f * when_0;
    var total_0 : f32 = 0.0f;
    var i_5 : u32 = u32(0);
    for(;;)
    {
        if(i_5 < u32(2))
        {
        }
        else
        {
            break;
        }
        var angle_1 : f32 = heading_0 + GUST_TRAINS_0[i_5].x;
        var _S259 : f32 = total_0 + sin(6.28318548202514648f * (at_12.x * cos(angle_1) + at_12.y * sin(angle_1) - _S258) / (scale_1 * GUST_TRAINS_0[i_5].y));
        var _S260 : u32 = i_5 + u32(1);
        total_0 = _S259;
        i_5 = _S260;
    }
    return 0.10000000149011612f + 1.5f * (0.5f + 0.25f * total_0);
}

fn wave_ripple_0( surface_2 : vec2<f32>,  footprint_0 : f32,  wave0_3 : vec4<f32>,  wave1_3 : vec4<f32>) -> vec2<f32>
{
    var flowing_0 : bool;
    if((wave0_3.y) <= 0.0f)
    {
        flowing_0 = true;
    }
    else
    {
        flowing_0 = (wave0_3.w) <= 0.0f;
    }
    if(flowing_0)
    {
        return vec2<f32>(0.0f);
    }
    var flow_1 : vec2<f32> = wave1_3.yz;
    if((flow_1.x) != 0.0f)
    {
        flowing_0 = true;
    }
    else
    {
        flowing_0 = (flow_1.y) != 0.0f;
    }
    var moving_0 : bool;
    if((wave0_3.x) != 0.0f)
    {
        moving_0 = (wave0_3.z) != 0.0f;
    }
    else
    {
        moving_0 = false;
    }
    if(moving_0)
    {
        moving_0 = true;
    }
    else
    {
        moving_0 = flowing_0;
    }
    var when_1 : f32;
    if(moving_0)
    {
        when_1 = wave1_3.w;
    }
    else
    {
        when_1 = 0.0f;
    }
    var drift_0 : vec2<f32> = surface_2 - flow_1 * vec2<f32>(when_1);
    var heading_1 : f32 = wave_heading_0(flow_1);
    var _S261 : f32 = max(wave1_3.x, 9.99999997475242708e-07f);
    var _S262 : f32 = wave0_3.w * wave_gust_0(drift_0, heading_1, when_1, _S261, wave0_3.z);
    var slope_1 : vec2<f32> = vec2<f32>(0.0f);
    var i_6 : u32 = u32(0);
    for(;;)
    {
        if(i_6 < u32(6))
        {
        }
        else
        {
            break;
        }
        var _S263 : u32 = i_6;
        var wavelength_0 : f32 = _S261 * RIPPLE_TRAINS_0[i_6].z;
        var shown_2 : f32;
        if(footprint_0 > 0.0f)
        {
            shown_2 = clamp((wavelength_0 / footprint_0 - 2.0f) / 2.0f, 0.0f, 1.0f);
        }
        else
        {
            shown_2 = 1.0f;
        }
        var angle_2 : f32 = heading_1 + RIPPLE_TRAINS_0[_S263].x;
        var number_1 : f32 = 6.28318548202514648f / wavelength_0;
        var _S264 : f32 = cos(angle_2);
        var _S265 : f32 = sin(angle_2);
        var _S266 : vec2<f32> = slope_1 + vec2<f32>((_S262 * RIPPLE_TRAINS_0[_S263].y * shown_2 * cos(number_1 * (drift_0.x * _S264 + drift_0.y * _S265) - sqrt(9.81000041961669922f * number_1) * when_1))) * vec2<f32>(_S264, _S265);
        var _S267 : u32 = i_6 + u32(1);
        slope_1 = _S266;
        i_6 = _S267;
    }
    return slope_1;
}

struct WetSurface_0
{
     albedo_0 : vec3<f32>,
     roughness_0 : f32,
     normal_29 : vec3<f32>,
     film_0 : f32,
     film_normal_0 : vec3<f32>,
     puddle_0 : f32,
};

fn WetSurface_x24init_0( albedo_1 : vec3<f32>,  roughness_1 : f32,  normal_30 : vec3<f32>,  film_1 : f32,  film_normal_1 : vec3<f32>,  puddle_1 : f32) -> WetSurface_0
{
    var _S268 : WetSurface_0;
    _S268.albedo_0 = albedo_1;
    _S268.roughness_0 = roughness_1;
    _S268.normal_29 = normal_30;
    _S268.film_0 = film_1;
    _S268.film_normal_0 = film_normal_1;
    _S268.puddle_0 = puddle_1;
    return _S268;
}

fn weather_hash_0( value_1 : u32) -> u32
{
    var _S269 : u32 = ((value_1 ^ (((value_1 >> (u32(16))))))) * u32(2146121005);
    var _S270 : u32 = ((_S269 ^ (((_S269 >> (u32(15))))))) * u32(2221713035);
    return (_S270 ^ (((_S270 >> (u32(16))))));
}

fn weather_random_0( cell_4 : vec2<i32>,  stream_0 : u32,  which_2 : u32) -> f32
{
    return f32(((weather_hash_0(weather_hash_0(((((u32(cell_4.x) * u32(2654435761)) ^ ((weather_hash_0(u32(cell_4.y) * u32(2246822507) + stream_0 * u32(3266489909)))))) ^ ((which_2 * u32(668265263))))))) & (u32(16777215)))) / 1.6777216e+07f;
}

fn weather_noise_0( p_3 : vec2<f32>,  stream_1 : u32) -> f32
{
    var _S271 : vec2<i32> = vec2<i32>(floor(p_3));
    var at_13 : vec2<f32> = fract(p_3);
    var smooth_at_0 : vec2<f32> = at_13 * at_13 * (vec2<f32>(3.0f) - vec2<f32>(2.0f) * at_13);
    var _S272 : f32 = smooth_at_0.x;
    return mix(mix(weather_random_0(_S271, stream_1, u32(0)), weather_random_0(_S271 + vec2<i32>(i32(1), i32(0)), stream_1, u32(0)), _S272), mix(weather_random_0(_S271 + vec2<i32>(i32(0), i32(1)), stream_1, u32(0)), weather_random_0(_S271 + vec2<i32>(i32(1), i32(1)), stream_1, u32(0)), _S272), smooth_at_0.y);
}

fn puddle_field_0( ground_0 : vec2<f32>,  frequency_0 : f32) -> f32
{
    var p_4 : vec2<f32> = ground_0 * vec2<f32>(frequency_0);
    var _S273 : vec2<f32> = p_4 * vec2<f32>(0.69999998807907104f);
    var p_5 : vec2<f32> = p_4 + (vec2<f32>(weather_noise_0(_S273 + vec2<f32>(5.0f), u32(3)), weather_noise_0(_S273 + vec2<f32>(11.0f), u32(4))) - vec2<f32>(0.5f)) * vec2<f32>(0.89999997615814209f);
    return weather_noise_0(p_5, u32(1)) * 0.64999997615814209f + weather_noise_0(p_5 * vec2<f32>(2.29999995231628418f) + vec2<f32>(17.0f), u32(2)) * 0.34999999403953552f;
}

fn puddle_masks_0( weather0_0 : vec4<f32>,  weather1_0 : vec4<f32>,  world_2 : vec3<f32>,  up_facing_0 : f32,  puddle_2 : ptr<function, f32>,  rim_0 : ptr<function, f32>)
{
    (*puddle_2) = 0.0f;
    (*rim_0) = 0.0f;
    var coverage_0 : f32 = weather0_0.y;
    if(coverage_0 <= 0.0f)
    {
        return;
    }
    var flat_ground_0 : f32 = smoothstep(0.80000001192092896f, 0.97000002861022949f, up_facing_0);
    var height_1 : f32 = puddle_field_0(world_2.xz, weather1_0.x);
    var threshold_0 : f32 = mix(0.94999998807907104f, 0.30000001192092896f, sqrt(coverage_0));
    (*puddle_2) = flat_ground_0 * smoothstep(threshold_0, threshold_0 + 0.05000000074505806f, height_1);
    (*rim_0) = flat_ground_0 * smoothstep(threshold_0 - 0.11999999731779099f, threshold_0, height_1);
    return;
}

fn ripple_slope_0( ground_1 : vec2<f32>,  clock_0 : f32,  rain_0 : f32) -> vec2<f32>
{
    var slope_2 : vec2<f32> = vec2<f32>(0.0f);
    if(rain_0 <= 0.0f)
    {
        return slope_2;
    }
    var slope_3 : vec2<f32> = slope_2;
    var layer_1 : u32 = u32(0);
    for(;;)
    {
        if(layer_1 < u32(2))
        {
        }
        else
        {
            break;
        }
        var _S274 : u32 = layer_1;
        var _S275 : vec2<f32> = vec2<f32>(vec2<f32>(0.55000001192092896f, 0.89999997615814209f)[layer_1]);
        var _S276 : f32 = f32(layer_1);
        var scaled_1 : vec2<f32> = ground_1 / _S275 + vec2<f32>(_S276 * 17.29999923706054688f, _S276 * 9.10000038146972656f);
        var _S277 : vec2<i32> = vec2<i32>(floor(scaled_1));
        var _S278 : vec2<f32> = vec2<f32>(0.5f);
        var inside_0 : vec2<f32> = fract(scaled_1) - _S278;
        var _S279 : u32 = u32(10) + layer_1;
        if((weather_random_0(_S277, _S279, u32(0))) > (rain_0 * 1.14999997615814209f))
        {
            layer_1 = layer_1 + u32(1);
            continue;
        }
        var age_0 : f32 = fract(clock_0 / (0.69999998807907104f + 0.89999997615814209f * weather_random_0(_S277, _S279, u32(1))) + weather_random_0(_S277, _S279, u32(2)));
        var offset_1 : vec2<f32> = (inside_0 - (vec2<f32>(weather_random_0(_S277, _S279, u32(3)), weather_random_0(_S277, _S279, u32(4))) - _S278) * vec2<f32>(0.40000000596046448f)) * _S275;
        var distance_0 : f32 = length(offset_1);
        var away_0 : f32 = distance_0 - age_0 * 0.30000001192092896f * vec2<f32>(0.55000001192092896f, 0.89999997615814209f)[_S274];
        var envelope_0 : f32 = exp(- away_0 * away_0 / 0.00064799992833287f) * pow(1.0f - age_0, 1.5f);
        var wave_0 : f32 = cos(away_0 * 6.28318548202514648f / 0.04500000178813934f);
        var slope_4 : vec2<f32>;
        if(distance_0 > 0.00009999999747379f)
        {
            slope_4 = slope_3 + offset_1 / vec2<f32>(distance_0) * vec2<f32>((wave_0 * envelope_0 * 0.55000001192092896f));
        }
        else
        {
            slope_4 = slope_3;
        }
        slope_3 = slope_4;
        layer_1 = layer_1 + u32(1);
    }
    return slope_3;
}

fn wet_surface_0( weather0_1 : vec4<f32>,  weather1_1 : vec4<f32>,  world_3 : vec3<f32>,  geometric_normal_0 : vec3<f32>,  normal_31 : vec3<f32>,  albedo_2 : vec3<f32>,  roughness_2 : f32,  metallic_0 : f32,  dry_0 : bool) -> WetSurface_0
{
    var result_13 : WetSurface_0;
    result_13.albedo_0 = albedo_2;
    result_13.roughness_0 = roughness_2;
    result_13.normal_29 = normal_31;
    result_13.film_0 = 0.0f;
    result_13.film_normal_0 = geometric_normal_0;
    result_13.puddle_0 = 0.0f;
    var _S280 : bool;
    if(dry_0)
    {
        _S280 = true;
    }
    else
    {
        _S280 = (weather1_1.w) < 0.5f;
    }
    if(_S280)
    {
        return result_13;
    }
    var puddle_3 : f32;
    var rim_1 : f32;
    puddle_masks_0(weather0_1, weather1_1, world_3, geometric_normal_0.y, &(puddle_3), &(rim_1));
    var _S281 : f32 = max(weather0_1.x, max(rim_1, puddle_3));
    if(_S281 <= 0.0f)
    {
        return result_13;
    }
    result_13.albedo_0 = pow(max(albedo_2, vec3<f32>(0.00009999999747379f)), vec3<f32>((1.0f + 0.60000002384185791f * (_S281 * (1.0f - metallic_0))))) * vec3<f32>(mix(1.0f, 0.69999998807907104f, puddle_3));
    result_13.roughness_0 = mix(mix(roughness_2, min(roughness_2, 0.03999999910593033f + 0.14000000059604645f * roughness_2), _S281), 0.02999999932944775f, puddle_3);
    result_13.film_0 = min(_S281 * 0.5f + puddle_3 * 0.44999998807907104f, 0.94999998807907104f);
    const _S282 : vec3<f32> = vec3<f32>(0.0f, 1.0f, 0.0f);
    if(puddle_3 > 0.0f)
    {
        _S280 = (weather0_1.z) > 0.0f;
    }
    else
    {
        _S280 = false;
    }
    var water_0 : vec3<f32>;
    if(_S280)
    {
        var slope_5 : vec2<f32> = ripple_slope_0(world_3.xz, weather0_1.w, weather0_1.z) * vec2<f32>(puddle_3);
        water_0 = normalize(vec3<f32>(- slope_5.x, 1.0f, - slope_5.y));
    }
    else
    {
        water_0 = _S282;
    }
    result_13.normal_29 = normalize(mix(normal_31, water_0, vec3<f32>(puddle_3)));
    result_13.film_normal_0 = normalize(mix(geometric_normal_0, water_0, vec3<f32>(puddle_3)));
    result_13.puddle_0 = puddle_3;
    return result_13;
}

fn world_to_eye_0( direction_7 : vec3<f32>) -> vec3<f32>
{
    var _S283 : mat4x4<f32> = mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]);
    return normalize((((mat3x3<f32>(_S283[i32(0)].xyz, _S283[i32(1)].xyz, _S283[i32(2)].xyz)) * (direction_7))));
}

fn zone_probe_0( i_7 : u32) -> f32
{
    return f32(i32(zone_states_0[zone_slot_0].light_0[i_7].z + 0.5f));
}

fn env_color_0( dir_0 : vec3<f32>) -> vec3<f32>
{
    var t_0 : f32 = clamp(dir_0.y * 0.5f + 0.5f, 0.0f, 1.0f);
    return mix(mix(vec3<f32>(0.31999999284744263f, 0.31999999284744263f, 0.33000001311302185f), vec3<f32>(0.55000001192092896f, 0.56000000238418579f, 0.57999998331069946f), vec3<f32>(smoothstep(0.44999998807907104f, 1.0f, t_0))), vec3<f32>(0.02999999932944775f, 0.02999999932944775f, 0.02999999932944775f), vec3<f32>(smoothstep(0.44999998807907104f, 0.0f, t_0)));
}

fn env_radiance_0( d_3 : vec3<f32>,  rough_0 : f32) -> vec3<f32>
{
    if((ibl_mode_0()) > 1.5f)
    {
        var lod_0 : f32 = rough_0 * frame_0.ibl_0.w;
        var _S284 : vec4<f32> = vec4<f32>(d_3, 0.0f);
        var c_4 : vec3<f32> = (textureSampleLevel((prefilter_map_0), (environment_sampler_0), ((_S284)).xyz, i32(((_S284)).w), (lod_0))).xyz * vec3<f32>(zone_scene_0);
        var i_8 : u32 = u32(0);
        for(;;)
        {
            if(i_8 < zone_count_0)
            {
            }
            else
            {
                break;
            }
            if((zone_share_0[i_8]) > 0.0f)
            {
                var _S285 : vec4<f32> = vec4<f32>(d_3, zone_probe_0(i_8));
                c_4 = c_4 + (textureSampleLevel((prefilter_map_0), (environment_sampler_0), ((_S285)).xyz, i32(((_S285)).w), (lod_0))).xyz * vec3<f32>(zone_share_0[i_8]);
            }
            i_8 = i_8 + u32(1);
        }
        return c_4 * vec3<f32>(frame_0.ibl_0.y);
    }
    if((ibl_mode_0()) > 0.5f)
    {
        return mix(env_color_0(d_3), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((rough_0 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
    }
    return frame_0.ambient_0.xyz * vec3<f32>(zone_all_0);
}

fn planar_sample_0( eye_5 : vec3<f32>,  n_0 : vec3<f32>,  rough_1 : f32) -> vec4<f32>
{
    if(mirror_slot_0 == u32(0))
    {
        return vec4<f32>(0.0f);
    }
    var mirror_0 : MirrorState_std430_0 = mirror_states_0[mirror_slot_0];
    var clip_15 : vec4<f32> = ((((((vec4<f32>(eye_5, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]))))) * (mat4x4<f32>(mirror_0.to_clip_0.data_2[i32(0)][i32(0)], mirror_0.to_clip_0.data_2[i32(1)][i32(0)], mirror_0.to_clip_0.data_2[i32(2)][i32(0)], mirror_0.to_clip_0.data_2[i32(3)][i32(0)], mirror_0.to_clip_0.data_2[i32(0)][i32(1)], mirror_0.to_clip_0.data_2[i32(1)][i32(1)], mirror_0.to_clip_0.data_2[i32(2)][i32(1)], mirror_0.to_clip_0.data_2[i32(3)][i32(1)], mirror_0.to_clip_0.data_2[i32(0)][i32(2)], mirror_0.to_clip_0.data_2[i32(1)][i32(2)], mirror_0.to_clip_0.data_2[i32(2)][i32(2)], mirror_0.to_clip_0.data_2[i32(3)][i32(2)], mirror_0.to_clip_0.data_2[i32(0)][i32(3)], mirror_0.to_clip_0.data_2[i32(1)][i32(3)], mirror_0.to_clip_0.data_2[i32(2)][i32(3)], mirror_0.to_clip_0.data_2[i32(3)][i32(3)]))));
    var _S286 : f32 = clip_15.w;
    if(_S286 <= 0.0f)
    {
        return vec4<f32>(0.0f);
    }
    var _S287 : vec2<f32> = mirror_0.tile_0.xy;
    var uv_27 : vec2<f32> = clip_15.xy / vec2<f32>(_S286) * _S287 + mirror_0.tile_0.zw;
    var _S288 : vec2<f32> = mirror_0.bounds_0.xy;
    var _S289 : bool;
    if((any((uv_27 < _S288))))
    {
        _S289 = true;
    }
    else
    {
        _S289 = (any((uv_27 > (mirror_0.bounds_0.zw))));
    }
    if(_S289)
    {
        return vec4<f32>(0.0f);
    }
    var _S290 : mat4x4<f32> = mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]);
    var level_0 : vec3<f32> = normalize((((mat3x3<f32>(_S290[i32(0)].xyz, _S290[i32(1)].xyz, _S290[i32(2)].xyz)) * (mirror_0.normal_0.xyz))));
    var level_1 : vec3<f32>;
    if((dot(level_0, n_0)) < 0.0f)
    {
        level_1 = (vec3<f32>(0) - (level_0));
    }
    else
    {
        level_1 = level_0;
    }
    return (textureSampleLevel((planar_atlas_0), (environment_sampler_0), (clamp(uv_27 + (n_0 - level_1).xy * vec2<f32>(mirror_0.normal_0.w) * vec2<f32>(2.0f) * _S287, _S288, mirror_0.bounds_0.zw)), (mirror_0.flags_2.z * clamp(rough_1 / 0.60000002384185791f, 0.0f, 1.0f))));
}

fn planar_reflected_0( eye_6 : vec3<f32>,  probe_0 : vec3<f32>,  n_1 : vec3<f32>,  rough_2 : f32) -> vec3<f32>
{
    if(mirror_slot_0 == u32(0))
    {
        return probe_0;
    }
    var mirrored_0 : vec4<f32> = planar_sample_0(eye_6, n_1, rough_2);
    return vec3<f32>(mirror_states_0[mirror_slot_0].flags_2.y) * mix(probe_0, mirrored_0.xyz / vec3<f32>(max(frame_0.display_0.x, 9.99999997475242708e-07f)), vec3<f32>(mirrored_0.w));
}

struct LightWalk_0
{
     count_1 : u32,
     list_0 : u32,
};

fn walk_lights_0( pixel_1 : vec2<f32>) -> LightWalk_0
{
    var walk_0 : LightWalk_0;
    walk_0.list_0 = u32(4294967295);
    walk_0.count_1 = u32(frame_0.display_0.w + 0.5f);
    if((frame_0.light_info_0.y) != u32(4294967295))
    {
        var _S291 : vec2<f32> = vec2<f32>(32.0f);
        var tile_1 : vec2<u32> = min(vec2<u32>(max(pixel_1 - frame_0.area_0.xy, vec2<f32>(0.0f)) / _S291), vec2<u32>(max(ceil(frame_0.area_0.zw / _S291), vec2<f32>(1.0f))) - vec2<u32>(u32(1)));
        var at_14 : u32 = frame_0.light_info_0.y + tile_1.y * frame_0.light_info_0.z + tile_1.x;
        var start_0 : u32 = tile_lists_0[at_14];
        walk_0.list_0 = frame_0.light_info_0.y + start_0;
        walk_0.count_1 = tile_lists_0[at_14 + u32(1)] - start_0;
    }
    return walk_0;
}

fn prepare_shadow_lookup_0()
{
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    var _S292 : u32 = u32(shadows_0.params_1.x + 0.5f);
    var s_1 : u32 = u32(0);
    for(;;)
    {
        if(s_1 < u32(4))
        {
        }
        else
        {
            break;
        }
        if(s_1 >= _S292)
        {
            break;
        }
        var held_0 : u32 = u32(shadows_0.info_0[s_1].x + 0.5f);
        if(held_0 < u32(32))
        {
            mapped_lights_0 = (mapped_lights_0 | (((u32(1) << (held_0)))));
        }
        else
        {
            mapped_late_0 = true;
        }
        s_1 = s_1 + u32(1);
    }
    return;
}

fn walk_index_0( walk_1 : LightWalk_0,  k_2 : u32) -> u32
{
    if((walk_1.list_0) == u32(4294967295))
    {
        return k_2;
    }
    return tile_lists_0[walk_1.list_0 + k_2];
}

struct Light_0
{
     kind_0 : vec4<f32>,
     color_0 : vec4<f32>,
     position_0 : vec4<f32>,
     direction_0 : vec4<f32>,
     attenuation_1 : vec4<f32>,
     spot_0 : vec4<f32>,
};

fn view_light_0( index_10 : u32) -> Light_0
{
    var _S293 : Light_std430_0 = light_list_0[frame_0.light_info_0.x + index_10];
    var _S294 : Light_0 = Light_0( _S293.kind_0, _S293.color_0, _S293.position_0, _S293.direction_0, _S293.attenuation_1, _S293.spot_0 );
    return _S294;
}

fn scoped_out_0( lights_off_1 : u32,  index_11 : u32) -> bool
{
    var _S295 : bool;
    if(index_11 < u32(16))
    {
        _S295 = ((lights_off_1 & (((u32(1) << (index_11)))))) != u32(0);
    }
    else
    {
        _S295 = false;
    }
    return _S295;
}

fn shadows_wanted_0() -> bool
{
    return (shadows_0.params_1.x) > 0.5f;
}

fn light_clip_0( layer_2 : i32,  eye_7 : vec3<f32>) -> vec3<f32>
{
    var lc_0 : vec4<f32> = (((vec4<f32>(eye_7, 1.0f)) * (mat4x4<f32>(shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(3)]))));
    var _S296 : f32 = lc_0.w;
    if(_S296 <= 0.0f)
    {
        return vec3<f32>(-1.0f);
    }
    var _S297 : vec3<f32> = vec3<f32>(0.5f);
    return lc_0.xyz / vec3<f32>(_S296) * _S297 + _S297;
}

fn in_map_0( p_6 : vec3<f32>) -> bool
{
    var _S298 : f32 = p_6.x;
    var _S299 : bool;
    if(_S298 >= 0.0f)
    {
        _S299 = _S298 <= 1.0f;
    }
    else
    {
        _S299 = false;
    }
    if(_S299)
    {
        _S299 = (p_6.y) >= 0.0f;
    }
    else
    {
        _S299 = false;
    }
    if(_S299)
    {
        _S299 = (p_6.y) <= 1.0f;
    }
    else
    {
        _S299 = false;
    }
    if(_S299)
    {
        _S299 = (p_6.z) <= 1.0f;
    }
    else
    {
        _S299 = false;
    }
    return _S299;
}

fn depth_bias_0( layer_3 : i32,  depth_0 : f32) -> f32
{
    var k_3 : vec3<f32> = shadows_0.biases_0[layer_3].xyz;
    return k_3.x * (k_3.y - depth_0) + k_3.z;
}

fn map_uv_0( p_7 : vec3<f32>) -> vec2<f32>
{
    return vec2<f32>(p_7.x, 1.0f - p_7.y);
}

fn blocker_depth_0( uv_28 : vec2<f32>,  layer_4 : i32,  receiver_0 : f32,  bias_0 : f32) -> f32
{
    var width_0 : u32;
    var height_2 : u32;
    var layers_1 : u32;
    {var dim = textureDimensions((shadow_maps_0));((width_0)) = dim.x;((height_2)) = dim.y;((layers_1)) = textureNumLayers((shadow_maps_0));};
    var _S300 : f32 = f32(width_0);
    var _S301 : f32 = max(2.0f, 6.0f);
    var sum_0 : f32 = 0.0f;
    var count_2 : f32 = 0.0f;
    var x_5 : i32 = i32(-2);
    for(;;)
    {
        if(x_5 <= i32(2))
        {
        }
        else
        {
            break;
        }
        var sum_1 : f32 = sum_0;
        var count_3 : f32 = count_2;
        var y_5 : i32 = i32(-2);
        for(;;)
        {
            if(y_5 <= i32(2))
            {
            }
            else
            {
                break;
            }
            var _S302 : vec4<i32> = vec4<i32>(clamp(vec2<i32>(floor((uv_28 + vec2<f32>(f32(x_5), f32(y_5)) * vec2<f32>((_S301 * 0.5f)) * vec2<f32>(shadows_0.params_1.z)) * vec2<f32>(_S300))), vec2<i32>(i32(0)), vec2<i32>((i32(_S300) - i32(1)))), layer_4, i32(0));
            var d_4 : f32 = (textureLoad((shadow_maps_0), ((_S302)).xy, i32(((_S302)).z), ((_S302)).w));
            if(d_4 < (receiver_0 - bias_0))
            {
                var _S303 : f32 = count_3 + 1.0f;
                sum_1 = sum_1 + d_4;
                count_3 = _S303;
            }
            y_5 = y_5 + i32(1);
        }
        var _S304 : i32 = x_5 + i32(1);
        sum_0 = sum_1;
        count_2 = count_3;
        x_5 = _S304;
    }
    if(count_2 > 0.0f)
    {
        return sum_0 / count_2;
    }
    return -1.0f;
}

fn pcf_0( uv_29 : vec2<f32>,  layer_5 : i32,  reference_0 : f32,  radius_texels_0 : f32) -> f32
{
    var r_0 : i32 = i32(clamp(ceil(radius_texels_0 * 0.5f), 1.0f, 2.0f));
    var _S305 : f32 = radius_texels_0 / f32(r_0);
    var _S306 : i32 = - r_0;
    var sum_2 : f32 = 0.0f;
    var count_4 : f32 = 0.0f;
    var x_6 : i32 = _S306;
    for(;;)
    {
        if(x_6 <= r_0)
        {
        }
        else
        {
            break;
        }
        var y_6 : i32 = _S306;
        for(;;)
        {
            if(y_6 <= r_0)
            {
            }
            else
            {
                break;
            }
            var _S307 : vec3<f32> = vec3<f32>(uv_29 + vec2<f32>(f32(x_6), f32(y_6)) * vec2<f32>(_S305) * vec2<f32>(shadows_0.params_1.z), f32(layer_5));
            var _S308 : f32 = sum_2 + (textureSampleCompareLevel((shadow_maps_0), (shadow_sampler_0), ((_S307)).xy, i32(((_S307)).z), (reference_0)));
            var _S309 : f32 = count_4 + 1.0f;
            var _S310 : i32 = y_6 + i32(1);
            sum_2 = _S308;
            count_4 = _S309;
            y_6 = _S310;
        }
        x_6 = x_6 + i32(1);
    }
    return sum_2 / count_4;
}

fn spot_shadow_0( layer_6 : i32,  eye_8 : vec3<f32>) -> f32
{
    var p_8 : vec3<f32> = light_clip_0(layer_6, eye_8);
    if(!in_map_0(p_8))
    {
        return 1.0f;
    }
    var _S311 : f32 = p_8.z;
    var _S312 : f32 = depth_bias_0(layer_6, _S311);
    var reference_1 : f32 = _S311 - _S312;
    var uv_30 : vec2<f32> = map_uv_0(p_8);
    if((shadows_0.params_1.w) > 0.5f)
    {
        var blocker_0 : f32 = blocker_depth_0(uv_30, layer_6, _S311, _S312);
        if(blocker_0 < 0.0f)
        {
            return 1.0f;
        }
        return pcf_0(uv_30, layer_6, reference_1, clamp(3.0f + max(_S311 - blocker_0, 0.0f) * 0.01999999955296516f * 3000.0f, 3.0f, 12.0f));
    }
    return pcf_0(uv_30, layer_6, reference_1, 2.0f);
}

fn directional_shadow_0( slot_4 : u32,  eye_9 : vec3<f32>,  receiver_1 : vec3<f32>) -> f32
{
    var cascade_0 : i32;
    var cascades_0 : i32 = i32(shadows_0.info_0[slot_4].w + 0.5f);
    var first_2 : i32 = i32(shadows_0.fades_0[slot_4].z + 0.5f);
    var _S313 : i32 = cascades_0 - i32(1);
    var depth_1 : f32 = - eye_9.z;
    var i_9 : i32 = i32(0);
    for(;;)
    {
        if(i_9 < cascades_0)
        {
        }
        else
        {
            cascade_0 = _S313;
            break;
        }
        if(depth_1 <= (shadows_0.splits_0[slot_4][i_9]))
        {
            cascade_0 = i_9;
            break;
        }
        i_9 = i_9 + i32(1);
    }
    var layer_7 : i32 = first_2 + cascade_0;
    var p_9 : vec3<f32> = light_clip_0(layer_7, receiver_1);
    if(!in_map_0(p_9))
    {
        return 1.0f;
    }
    var _S314 : f32 = p_9.z;
    var reference_2 : f32 = _S314 - depth_bias_0(layer_7, _S314);
    var radius_0 : f32;
    if((shadows_0.params_1.w) > 0.5f)
    {
        radius_0 = 4.0f;
    }
    else
    {
        radius_0 = 1.0f;
    }
    var lit_0 : f32 = pcf_0(map_uv_0(p_9), layer_7, reference_2, radius_0);
    var fade_0 : vec2<f32> = shadows_0.fades_0[slot_4].xy;
    var _S315 : f32 = fade_0.y;
    var lit_1 : f32;
    if(_S315 > 0.0f)
    {
        lit_1 = mix(lit_0, 1.0f, smoothstep(fade_0.x, _S315, depth_1));
    }
    else
    {
        lit_1 = lit_0;
    }
    return lit_1;
}

fn cube_shadow_0( cube_0 : u32,  receiver_2 : vec3<f32>) -> f32
{
    var centre_0 : vec4<f32> = shadows_0.cube_centres_0[cube_0];
    var range_0 : vec4<f32> = shadows_0.cube_ranges_0[cube_0];
    var direction_8 : vec3<f32> = (((vec4<f32>(receiver_2, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz - shadows_0.cube_centres_0[cube_0].xyz;
    var _S316 : f32 = max(max(abs(direction_8.x), abs(direction_8.y)), abs(direction_8.z));
    if(_S316 <= 0.0f)
    {
        return 1.0f;
    }
    var near_plane_0 : f32 = centre_0.w;
    var far_plane_0 : f32 = range_0.x;
    var depth_2 : f32 = 0.5f * ((2.0f * far_plane_0 * near_plane_0 / _S316 - (far_plane_0 + near_plane_0)) / (near_plane_0 - far_plane_0)) + 0.5f;
    var reference_3 : f32 = depth_2 - (range_0.y * (range_0.z - depth_2) + range_0.w);
    if(reference_3 < 0.0f)
    {
        return 1.0f;
    }
    var _S317 : vec4<f32> = vec4<f32>(direction_8, f32(cube_0));
    return (textureSampleCompareLevel((shadow_cubes_0), (shadow_sampler_0), ((_S317)).xyz, i32(((_S317)).w), (reference_3)));
}

fn mapped_shadow_0( index_12 : u32,  eye_10 : vec3<f32>,  normal_32 : vec3<f32>) -> f32
{
    var _S318 : bool;
    if(index_12 < u32(32))
    {
        _S318 = ((mapped_lights_0 & (((u32(1) << (index_12)))))) == u32(0);
    }
    else
    {
        _S318 = !mapped_late_0;
    }
    if(_S318)
    {
        return 1.0f;
    }
    var _S319 : vec3<f32> = eye_10 + normal_32 * vec3<f32>(shadows_0.params_1.y);
    var _S320 : u32 = u32(shadows_0.params_1.x + 0.5f);
    var s_2 : u32 = u32(0);
    for(;;)
    {
        if(s_2 < _S320)
        {
        }
        else
        {
            break;
        }
        if(u32(shadows_0.info_0[s_2].x + 0.5f) != index_12)
        {
            s_2 = s_2 + u32(1);
            continue;
        }
        var lit_2 : f32;
        if((shadows_0.info_0[s_2].y) < 0.5f)
        {
            lit_2 = spot_shadow_0(i32(shadows_0.fades_0[s_2].z + 0.5f), _S319);
        }
        else
        {
            if((shadows_0.info_0[s_2].y) < 1.5f)
            {
                lit_2 = directional_shadow_0(s_2, eye_10, _S319);
            }
            else
            {
                lit_2 = cube_shadow_0(u32(shadows_0.fades_0[s_2].z + 0.5f), _S319);
            }
        }
        return mix(1.0f, lit_2, shadows_0.info_0[s_2].z);
    }
    return 1.0f;
}

fn shadow_factor_0( index_13 : u32,  eye_11 : vec3<f32>,  normal_33 : vec3<f32>) -> f32
{
    return mapped_shadow_0(index_13, eye_11, normal_33);
}

fn x3d_attenuation_0( light_1 : Light_0,  distance_to_1 : f32) -> f32
{
    var _S321 : f32 = light_1.kind_0.z;
    var _S322 : bool;
    if(_S321 > 0.0f)
    {
        _S322 = distance_to_1 > _S321;
    }
    else
    {
        _S322 = false;
    }
    if(_S322)
    {
        return 0.0f;
    }
    var a_3 : vec3<f32> = light_1.attenuation_1.xyz;
    return 1.0f / max(a_3.x + a_3.y * distance_to_1 + a_3.z * distance_to_1 * distance_to_1, max(light_1.kind_0.w, 0.00009999999747379f));
}

fn x3d_spot_effect_0( light_2 : Light_0,  to_light_0 : vec3<f32>) -> f32
{
    var cos_angle_0 : f32 = dot((vec3<f32>(0) - (to_light_0)), normalize(light_2.direction_0.xyz));
    var cutoff_0 : f32 = cos(light_2.spot_0.y);
    var beam_0 : f32 = cos(light_2.spot_0.x);
    if(cos_angle_0 < cutoff_0)
    {
        return 0.0f;
    }
    if(cos_angle_0 > beam_0)
    {
        return 1.0f;
    }
    return (cos_angle_0 - cutoff_0) / (beam_0 - cutoff_0);
}

fn phong_light_0( light_3 : Light_0,  normal_34 : vec3<f32>,  view_3 : vec3<f32>,  eye_12 : vec3<f32>,  diffuse_1 : vec3<f32>,  ambient_material_0 : vec3<f32>,  specular_material_0 : vec3<f32>,  shininess_0 : f32,  shadow_0 : f32) -> vec3<f32>
{
    var _S323 : i32 = i32(light_3.kind_0.x + 0.5f);
    var attenuation_2 : f32;
    var to_light_1 : vec3<f32>;
    if(_S323 == i32(1))
    {
        var _S324 : vec3<f32> = normalize((vec3<f32>(0) - (light_3.direction_0.xyz)));
        attenuation_2 = 1.0f;
        to_light_1 = _S324;
    }
    else
    {
        var offset_2 : vec3<f32> = light_3.position_0.xyz - eye_12;
        var dist_0 : f32 = length(offset_2);
        var to_light_2 : vec3<f32> = offset_2 / vec3<f32>(max(dist_0, 0.00009999999747379f));
        var attenuation_3 : f32 = x3d_attenuation_0(light_3, dist_0);
        if(_S323 == i32(3))
        {
            attenuation_2 = attenuation_3 * x3d_spot_effect_0(light_3, to_light_2);
        }
        else
        {
            attenuation_2 = attenuation_3;
        }
        to_light_1 = to_light_2;
    }
    if(attenuation_2 <= 0.0f)
    {
        return vec3<f32>(0.0f);
    }
    var _S325 : vec3<f32> = light_3.color_0.xyz;
    var color_38 : vec3<f32> = _S325 * vec3<f32>(light_3.kind_0.y);
    var ambient_1 : vec3<f32> = _S325 * vec3<f32>(light_3.color_0.w) * ambient_material_0;
    var diffuse_light_0 : vec3<f32> = diffuse_1 * color_38 * vec3<f32>(max(dot(normal_34, to_light_1), 0.0f));
    var half_vector_0 : vec3<f32> = to_light_1 + view_3;
    var n_dot_h_0 : f32;
    if((dot(half_vector_0, half_vector_0)) > 9.999999960041972e-13f)
    {
        n_dot_h_0 = max(dot(normal_34, normalize(half_vector_0)), 0.0f);
    }
    else
    {
        n_dot_h_0 = 0.0f;
    }
    var highlight_0 : f32;
    if(shininess_0 > 0.0f)
    {
        highlight_0 = pow(n_dot_h_0, shininess_0 * 128.0f);
    }
    else
    {
        highlight_0 = 1.0f;
    }
    return vec3<f32>((shadow_0 * attenuation_2)) * (ambient_1 + diffuse_light_0 + specular_material_0 * color_38 * vec3<f32>(highlight_0));
}

fn ir_f0_from_ior_0( t_1 : vec3<f32>,  i_10 : f32) -> vec3<f32>
{
    var _S326 : vec3<f32> = vec3<f32>(i_10);
    var r_1 : vec3<f32> = (t_1 - _S326) / (t_1 + _S326);
    return r_1 * r_1;
}

fn ir_schlick_0( f0_0 : vec3<f32>,  vh_0 : f32) -> vec3<f32>
{
    return f0_0 + (vec3<f32>(1.0f) - f0_0) * vec3<f32>(pow(1.0f - vh_0, 5.0f));
}

fn ir_sensitivity_0( opd_0 : f32,  shift_0 : vec3<f32>) -> vec3<f32>
{
    var phase_1 : f32 = 6.28318548202514648f * opd_0 * 9.99999971718068537e-10f;
    const variance_0 : vec3<f32> = vec3<f32>(4.327799808e+09f, 9.304599552e+09f, 6.612100096e+09f);
    var _S327 : vec3<f32> = vec3<f32>(phase_1);
    var _S328 : vec3<f32> = vec3<f32>(5.48560003844900113e-13f, 4.42010008238832852e-13f, 5.24810013155518895e-13f) * sqrt(vec3<f32>(6.28318548202514648f) * variance_0) * cos(vec3<f32>(1.681e+06f, 1.7953e+06f, 2.2084e+06f) * _S327 + shift_0) * exp((vec3<f32>(0) - (variance_0)) * _S327 * _S327);
    var xyz_0 : vec3<f32> = _S328;
    xyz_0[i32(0)] = _S328.x + 9.74699989231449238e-14f * sqrt(2.845152256e+10f) * cos(2.2399e+06f * phase_1 + shift_0.x) * exp(-4.528200192e+09f * phase_1 * phase_1);
    var _S329 : vec3<f32> = xyz_0 / vec3<f32>(1.06850002623559703e-07f);
    xyz_0 = _S329;
    return (((mat3x3<f32>(3.24045419692993164f, -0.96926599740982056f, 0.05564339831471443f, -1.53713846206665039f, 1.87601077556610107f, -0.20402589440345764f, -0.49853140115737915f, 0.04155600070953369f, 1.05722522735595703f)) * (_S329)));
}

fn eval_iridescence_0( outside_ior_0 : f32,  eta2_0 : f32,  cos_theta1_0 : f32,  thickness_0 : f32,  base_f0_0 : vec3<f32>) -> vec3<f32>
{
    var film_ior_0 : f32 = mix(outside_ior_0, eta2_0, smoothstep(0.0f, 0.02999999932944775f, thickness_0));
    var ratio_0 : f32 = outside_ior_0 / film_ior_0;
    var cos_theta2_sq_0 : f32 = 1.0f - ratio_0 * ratio_0 * (1.0f - cos_theta1_0 * cos_theta1_0);
    if(cos_theta2_sq_0 < 0.0f)
    {
        return vec3<f32>(1.0f);
    }
    var cos_theta2_0 : f32 = sqrt(cos_theta2_sq_0);
    var _S330 : vec3<f32> = vec3<f32>(film_ior_0);
    var r12_0 : f32 = ir_schlick_0(vec3<f32>(ir_f0_from_ior_0(_S330, outside_ior_0).x), cos_theta1_0).x;
    var t121_0 : f32 = 1.0f - r12_0;
    var phi12_0 : f32;
    if(film_ior_0 < outside_ior_0)
    {
        phi12_0 = 3.14159274101257324f;
    }
    else
    {
        phi12_0 = 0.0f;
    }
    var _S331 : vec3<f32> = vec3<f32>(0.0f);
    var _S332 : vec3<f32> = vec3<f32>(0.99989998340606689f);
    var root_0 : vec3<f32> = sqrt(clamp(base_f0_0, _S331, _S332));
    var _S333 : vec3<f32> = vec3<f32>(1.0f);
    var base_ior_0 : vec3<f32> = (_S333 + root_0) / (_S333 - root_0);
    var r23_0 : vec3<f32> = ir_schlick_0(ir_f0_from_ior_0(base_ior_0, film_ior_0), cos_theta2_0);
    var _S334 : f32 = 2.0f * film_ior_0 * thickness_0 * cos_theta2_0;
    var _S335 : vec3<f32> = vec3<f32>((3.14159274101257324f - phi12_0)) + select(_S331, vec3<f32>(3.14159274101257324f), base_ior_0 < _S330);
    var _S336 : vec3<f32> = vec3<f32>(r12_0);
    var r123_0 : vec3<f32> = clamp(_S336 * r23_0, vec3<f32>(0.00000999999974738f), _S332);
    var _S337 : vec3<f32> = sqrt(r123_0);
    var rs_0 : vec3<f32> = vec3<f32>((t121_0 * t121_0)) * r23_0 / (_S333 - r123_0);
    var _S338 : vec3<f32> = _S336 + rs_0;
    var cm_0 : vec3<f32> = rs_0 - vec3<f32>(t121_0);
    var intensity_0 : vec3<f32> = _S338;
    var m_3 : i32 = i32(1);
    for(;;)
    {
        if(m_3 <= i32(2))
        {
        }
        else
        {
            break;
        }
        var cm_1 : vec3<f32> = cm_0 * _S337;
        var _S339 : f32 = f32(m_3);
        var _S340 : vec3<f32> = intensity_0 + cm_1 * (vec3<f32>(2.0f) * ir_sensitivity_0(_S339 * _S334, vec3<f32>(_S339) * _S335));
        var _S341 : i32 = m_3 + i32(1);
        cm_0 = cm_1;
        intensity_0 = _S340;
        m_3 = _S341;
    }
    return max(intensity_0, _S331);
}

fn schlick_to_f0_0( f_2 : vec3<f32>,  cos_theta_0 : f32) -> vec3<f32>
{
    var x5_0 : f32 = clamp(pow(clamp(1.0f - cos_theta_0, 0.0f, 1.0f), 5.0f), 0.0f, 0.99989998340606689f);
    return (f_2 - vec3<f32>(x5_0)) / vec3<f32>((1.0f - x5_0));
}

fn multi_to_single_scatter_0( multiscatter_0 : vec3<f32>) -> vec3<f32>
{
    var s_3 : vec3<f32> = vec3<f32>(4.09711980819702148f) + vec3<f32>(4.20863008499145508f) * multiscatter_0 - sqrt(vec3<f32>(9.59216976165771484f) + (vec3<f32>(41.6808013916015625f) + vec3<f32>(17.7126007080078125f) * multiscatter_0) * multiscatter_0);
    return vec3<f32>(1.0f) - s_3 * s_3;
}

struct LightSlot_0
{
     valid_0 : bool,
     index_14 : u32,
     share_1 : f32,
     diffuse_share_0 : f32,
};

fn light_slot_0( walk_2 : LightWalk_0,  k_4 : u32,  rounds_0 : u32) -> LightSlot_0
{
    var slot_5 : LightSlot_0;
    var _S342 : bool = k_4 < rounds_0;
    slot_5.valid_0 = _S342;
    slot_5.index_14 = u32(0);
    slot_5.share_1 = 1.0f;
    slot_5.diffuse_share_0 = 1.0f;
    if(!_S342)
    {
        return slot_5;
    }
    slot_5.index_14 = walk_index_0(walk_2, k_4);
    return slot_5;
}

fn Light_x24init_0( kind_2 : vec4<f32>,  color_39 : vec4<f32>,  position_50 : vec4<f32>,  direction_9 : vec4<f32>,  attenuation_4 : vec4<f32>,  spot_1 : vec4<f32>) -> Light_0
{
    var _S343 : Light_0;
    _S343.kind_0 = kind_2;
    _S343.color_0 = color_39;
    _S343.position_0 = position_50;
    _S343.direction_0 = direction_9;
    _S343.attenuation_1 = attenuation_4;
    _S343.spot_0 = spot_1;
    return _S343;
}

fn spot_attenuation_0( light_4 : Light_0,  to_light_3 : vec3<f32>) -> f32
{
    var cutoff_1 : f32 = cos(light_4.spot_0.y);
    var t_2 : f32 = clamp((dot((vec3<f32>(0) - (to_light_3)), normalize(light_4.direction_0.xyz)) - cutoff_1) / max(cos(light_4.spot_0.x) - cutoff_1, 0.00009999999747379f), 0.0f, 1.0f);
    return t_2 * t_2;
}

fn light_attenuation_0( light_5 : Light_0,  at_15 : vec3<f32>,  l_0 : ptr<function, vec3<f32>>) -> f32
{
    var kind_3 : i32 = i32(light_5.kind_0.x + 0.5f);
    if(kind_3 == i32(1))
    {
        (*l_0) = normalize((vec3<f32>(0) - (light_5.direction_0.xyz)));
        return 1.0f;
    }
    var to_light_4 : vec3<f32> = light_5.position_0.xyz - at_15;
    var dist_1 : f32 = length(to_light_4);
    (*l_0) = to_light_4 / vec3<f32>(max(dist_1, 0.00009999999747379f));
    var a_4 : vec3<f32> = light_5.attenuation_1.xyz;
    var attenuation_5 : f32 = 1.0f / max(a_4.x + a_4.y * dist_1 + a_4.z * dist_1 * dist_1, max(light_5.kind_0.w, 0.00009999999747379f));
    var _S344 : f32 = light_5.attenuation_1.w;
    var attenuation_6 : f32;
    if(_S344 > 0.0f)
    {
        var reach_1 : f32 = dist_1 / _S344;
        var reach_2 : f32 = reach_1 * reach_1;
        attenuation_6 = attenuation_5 * clamp(1.0f - reach_2 * reach_2, 0.0f, 1.0f);
    }
    else
    {
        attenuation_6 = attenuation_5;
    }
    var _S345 : f32 = light_5.kind_0.z;
    var _S346 : bool;
    if(_S345 > 0.0f)
    {
        _S346 = dist_1 > _S345;
    }
    else
    {
        _S346 = false;
    }
    if(_S346)
    {
        attenuation_6 = 0.0f;
    }
    if(kind_3 == i32(3))
    {
        attenuation_6 = attenuation_6 * spot_attenuation_0(light_5, (*l_0));
    }
    return attenuation_6;
}

fn light_attenuation_1( light_6 : Light_0,  at_16 : vec3<f32>,  l_1 : ptr<function, vec3<f32>>) -> f32
{
    var kind_4 : i32 = i32(light_6.kind_0.x + 0.5f);
    if(kind_4 == i32(1))
    {
        (*l_1) = normalize((vec3<f32>(0) - (light_6.direction_0.xyz)));
        return 1.0f;
    }
    var to_light_5 : vec3<f32> = light_6.position_0.xyz - at_16;
    var dist_2 : f32 = length(to_light_5);
    (*l_1) = to_light_5 / vec3<f32>(max(dist_2, 0.00009999999747379f));
    var a_5 : vec3<f32> = light_6.attenuation_1.xyz;
    var attenuation_7 : f32 = 1.0f / max(a_5.x + a_5.y * dist_2 + a_5.z * dist_2 * dist_2, max(light_6.kind_0.w, 0.00009999999747379f));
    var _S347 : f32 = light_6.attenuation_1.w;
    var attenuation_8 : f32;
    if(_S347 > 0.0f)
    {
        var reach_3 : f32 = dist_2 / _S347;
        var reach_4 : f32 = reach_3 * reach_3;
        attenuation_8 = attenuation_7 * clamp(1.0f - reach_4 * reach_4, 0.0f, 1.0f);
    }
    else
    {
        attenuation_8 = attenuation_7;
    }
    var _S348 : f32 = light_6.kind_0.z;
    var _S349 : bool;
    if(_S348 > 0.0f)
    {
        _S349 = dist_2 > _S348;
    }
    else
    {
        _S349 = false;
    }
    if(_S349)
    {
        attenuation_8 = 0.0f;
    }
    if(kind_4 == i32(3))
    {
        attenuation_8 = attenuation_8 * spot_attenuation_0(light_6, (*l_1));
    }
    return attenuation_8;
}

fn f_schlick_0( cos_theta_1 : f32,  f0_1 : vec3<f32>,  f90_0 : f32) -> vec3<f32>
{
    return f0_1 + (vec3<f32>(f90_0) - f0_1) * vec3<f32>(pow(clamp(1.0f - cos_theta_1, 0.0f, 1.0f), 5.0f));
}

fn d_ggx_anisotropic_0( n_dot_h_1 : f32,  t_dot_h_0 : f32,  b_dot_h_0 : f32,  at_17 : f32,  ab_0 : f32) -> f32
{
    var a2_0 : f32 = at_17 * ab_0;
    var f_3 : vec3<f32> = vec3<f32>(ab_0 * t_dot_h_0, at_17 * b_dot_h_0, a2_0 * n_dot_h_1);
    var w2_0 : f32 = a2_0 / max(dot(f_3, f_3), 9.99999971718068537e-10f);
    return a2_0 * w2_0 * w2_0 / 3.14159274101257324f;
}

fn v_ggx_anisotropic_0( n_dot_l_0 : f32,  n_dot_v_0 : f32,  t_dot_v_0 : f32,  b_dot_v_0 : f32,  t_dot_l_0 : f32,  b_dot_l_0 : f32,  at_18 : f32,  ab_1 : f32) -> f32
{
    return clamp(0.5f / max(n_dot_l_0 * length(vec3<f32>(at_18 * t_dot_v_0, ab_1 * b_dot_v_0, n_dot_v_0)) + n_dot_v_0 * length(vec3<f32>(at_18 * t_dot_l_0, ab_1 * b_dot_l_0, n_dot_l_0)), 0.00000999999974738f), 0.0f, 1.0f);
}

fn d_ggx_0( n_dot_h_2 : f32,  alpha_0 : f32) -> f32
{
    var a2_1 : f32 = alpha_0 * alpha_0;
    var d_5 : f32 = n_dot_h_2 * n_dot_h_2 * (a2_1 - 1.0f) + 1.0f;
    return a2_1 / max(3.14159274101257324f * d_5 * d_5, 1.00000001168609742e-07f);
}

fn v_smith_ggx_correlated_0( n_dot_v_1 : f32,  n_dot_l_1 : f32,  alpha_1 : f32) -> f32
{
    var a2_2 : f32 = alpha_1 * alpha_1;
    var _S350 : f32 = 1.0f - a2_2;
    return 0.5f / max(n_dot_l_1 * sqrt(n_dot_v_1 * n_dot_v_1 * _S350 + a2_2) + n_dot_v_1 * sqrt(n_dot_l_1 * n_dot_l_1 * _S350 + a2_2), 0.00000999999974738f);
}

fn d_charlie_0( sheen_roughness_0 : f32,  n_dot_h_3 : f32) -> f32
{
    var _S351 : f32 = max(sheen_roughness_0, 9.99999997475242708e-07f);
    var inv_r_0 : f32 = 1.0f / (_S351 * _S351);
    return (2.0f + inv_r_0) * pow(max(1.0f - n_dot_h_3 * n_dot_h_3, 0.0078125f), inv_r_0 * 0.5f) / 6.28318548202514648f;
}

fn lambda_sheen_helper_0( x_7 : f32,  alpha_g_0 : f32) -> f32
{
    var _S352 : f32 = 1.0f - alpha_g_0;
    var one_minus_alpha_sq_0 : f32 = _S352 * _S352;
    return mix(21.54730033874511719f, 25.32449913024902344f, one_minus_alpha_sq_0) / (1.0f + mix(3.82986998558044434f, 3.32435011863708496f, one_minus_alpha_sq_0) * pow(x_7, mix(0.19822999835014343f, 0.16800999641418457f, one_minus_alpha_sq_0))) + mix(-1.97759997844696045f, -1.27392995357513428f, one_minus_alpha_sq_0) * x_7 + mix(-4.32053995132446289f, -4.85967016220092773f, one_minus_alpha_sq_0);
}

fn lambda_sheen_0( cos_theta_2 : f32,  alpha_g_1 : f32) -> f32
{
    if((abs(cos_theta_2)) < 0.5f)
    {
        return exp(lambda_sheen_helper_0(cos_theta_2, alpha_g_1));
    }
    return exp(2.0f * lambda_sheen_helper_0(0.5f, alpha_g_1) - lambda_sheen_helper_0(1.0f - cos_theta_2, alpha_g_1));
}

fn v_sheen_0( n_dot_l_2 : f32,  n_dot_v_2 : f32,  sheen_roughness_1 : f32) -> f32
{
    var _S353 : f32 = max(sheen_roughness_1, 9.99999997475242708e-07f);
    var alpha_g_2 : f32 = _S353 * _S353;
    return clamp(1.0f / ((1.0f + lambda_sheen_0(n_dot_v_2, alpha_g_2) + lambda_sheen_0(n_dot_l_2, alpha_g_2)) * (4.0f * n_dot_v_2 * n_dot_l_2)), 0.0f, 1.0f);
}

fn env_irradiance_0( d_6 : vec3<f32>) -> vec3<f32>
{
    if((ibl_mode_0()) > 1.5f)
    {
        var _S354 : vec4<f32> = vec4<f32>(d_6, 0.0f);
        var c_5 : vec3<f32> = (textureSampleLevel((irradiance_map_0), (environment_sampler_0), ((_S354)).xyz, i32(((_S354)).w), (0.0f))).xyz * vec3<f32>(zone_scene_0) * vec3<f32>(frame_0.ibl_0.z);
        var i_11 : u32 = u32(0);
        for(;;)
        {
            if(i_11 < zone_count_0)
            {
            }
            else
            {
                break;
            }
            if((zone_share_0[i_11]) > 0.0f)
            {
                var _S355 : vec4<f32> = vec4<f32>(d_6, zone_probe_0(i_11));
                c_5 = c_5 + (textureSampleLevel((irradiance_map_0), (environment_sampler_0), ((_S355)).xyz, i32(((_S355)).w), (0.0f))).xyz * vec3<f32>(zone_share_0[i_11]);
            }
            i_11 = i_11 + u32(1);
        }
        return c_5 * vec3<f32>(frame_0.ibl_0.y);
    }
    if((ibl_mode_0()) > 0.5f)
    {
        return env_color_0(d_6) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0) * vec3<f32>(frame_0.ibl_0.z);
    }
    return frame_0.ambient_0.xyz * vec3<f32>(zone_all_0);
}

fn env_brdf_approx_0( n_dot_v_3 : f32,  rough_3 : f32) -> vec2<f32>
{
    var r_2 : vec4<f32> = vec4<f32>(rough_3) * vec4<f32>(-1.0f, -0.02749999985098839f, -0.57200002670288086f, 0.02199999988079071f) + vec4<f32>(1.0f, 0.04250000044703484f, 1.03999996185302734f, -0.03999999910593033f);
    var _S356 : f32 = r_2.x;
    return vec2<f32>(-1.03999996185302734f, 1.03999996185302734f) * vec2<f32>((min(_S356 * _S356, exp2(-9.27999973297119141f * n_dot_v_3)) * _S356 + r_2.y)) + r_2.zw;
}

fn octahedral_fold_0( code_3 : vec2<f32>) -> vec2<f32>
{
    var _S357 : vec2<f32> = vec2<f32>(1.0f);
    return (_S357 - abs(code_3.yx)) * select(vec2<f32>(-1.0f), _S357, code_3 >= vec2<f32>(0.0f));
}

fn encode_normal_octahedral_0( normal_35 : vec3<f32>) -> vec2<f32>
{
    var n_2 : vec3<f32> = normal_35 / vec3<f32>((abs(normal_35.x) + abs(normal_35.y) + abs(normal_35.z)));
    if((n_2.z) >= 0.0f)
    {
        return n_2.xy;
    }
    return octahedral_fold_0(n_2.xy);
}

fn backdrop_at_0( at_19 : vec3<f32>,  mip_0 : f32) -> vec3<f32>
{
    var clip_16 : vec4<f32> = (((vec4<f32>(at_19, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var ndc_1 : vec2<f32> = clip_16.xy / vec2<f32>(clip_16.w);
    var texel_2 : vec3<f32> = (textureSampleLevel((backdrop_map_0), (environment_sampler_0), (clamp((frame_0.area_0.xy + vec2<f32>(ndc_1.x * 0.5f + 0.5f, 0.5f - ndc_1.y * 0.5f) * frame_0.area_0.zw) / frame_0.target_size_0.xy, vec2<f32>(0.0f), vec2<f32>(1.0f))), (mip_0))).xyz;
    var texel_3 : vec3<f32>;
    if((frame_0.display_0.z) > 0.5f)
    {
        texel_3 = srgb_to_linear_0(texel_2);
    }
    else
    {
        texel_3 = texel_2;
    }
    return texel_3;
}

fn scatter_load_0( uv_31 : vec2<f32>) -> vec4<f32>
{
    var width_1 : u32;
    var height_3 : u32;
    {var dim = textureDimensions((scatter_buffer_0));((width_1)) = dim.x;((height_3)) = dim.y;};
    var _S358 : vec3<i32> = vec3<i32>(clamp(vec2<i32>(floor(frame_0.area_0.xy + vec2<f32>(uv_31.x, 1.0f - uv_31.y) * frame_0.area_0.zw)), vec2<i32>(i32(0)), vec2<i32>(i32(width_1), i32(height_3)) - vec2<i32>(i32(1))), i32(0));
    return (textureLoad((scatter_buffer_0), ((_S358)).xy, ((_S358)).z));
}

fn scatter_view_position_0( uv_32 : vec2<f32>,  in_front_0 : f32) -> vec3<f32>
{
    var ndc_2 : vec2<f32> = uv_32 * vec2<f32>(2.0f) - vec2<f32>(1.0f);
    var z_0 : f32 = - in_front_0;
    var _S359 : mat4x4<f32> = mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]);
    var w_0 : f32 = _S359[i32(3)][i32(2)] * z_0 + _S359[i32(3)][i32(3)];
    return vec3<f32>((ndc_2.x * w_0 - _S359[i32(0)][i32(2)] * z_0 - _S359[i32(0)][i32(3)]) / _S359[i32(0)][i32(0)], (ndc_2.y * w_0 - _S359[i32(1)][i32(2)] * z_0 - _S359[i32(1)][i32(3)]) / _S359[i32(1)][i32(1)], z_0);
}

fn burley_setup_0( radius_1 : vec3<f32>) -> vec3<f32>
{
    var _S360 : vec3<f32> = vec3<f32>(1.0f);
    var a_6 : vec3<f32> = _S360 - vec3<f32>(0.80000001192092896f);
    return vec3<f32>(0.07957746833562851f) * radius_1 / (vec3<f32>(1.89999997615814209f) - _S360 + vec3<f32>(3.5f) * (a_6 * a_6));
}

fn burley_eval_0( d_7 : vec3<f32>,  r_3 : f32) -> vec3<f32>
{
    var third_0 : vec3<f32> = exp(vec3<f32>(- r_3) / (vec3<f32>(3.0f) * d_7));
    return (third_0 * third_0 * third_0 + third_0) / (vec3<f32>(4.0f) * d_7);
}

fn subsurface_light_0( multiscatter_1 : vec3<f32>,  diffuse_color_0 : vec3<f32>,  eye_13 : vec3<f32>,  distance_scale_0 : f32) -> vec3<f32>
{
    var scatter_distance_0 : vec3<f32> = vec3<f32>(distance_scale_0) * multiscatter_1;
    var _S361 : f32 = max(max(scatter_distance_0.x, scatter_distance_0.y), scatter_distance_0.z);
    var clip_17 : vec4<f32> = (((vec4<f32>(eye_13, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var uv_33 : vec2<f32> = clip_17.xy / vec2<f32>(clip_17.w) * vec2<f32>(0.5f) + vec2<f32>(0.5f);
    var texel_4 : vec2<f32> = vec2<f32>(1.0f) / frame_0.area_0.zw;
    var center_0 : vec4<f32> = scatter_load_0(uv_33);
    var _S362 : f32 = center_0.w;
    if(_S362 <= 0.0f)
    {
        return vec3<f32>(0.0f);
    }
    var here_0 : vec3<f32> = scatter_view_position_0(uv_33, _S362);
    var _S363 : f32 = texel_4.x;
    var reach_5 : f32 = _S361 / max(distance(here_0, scatter_view_position_0(uv_33 + vec2<f32>(0.5f * _S363, 0.0f), _S362)), 9.99999993922529029e-09f);
    if(reach_5 <= 1.0f)
    {
        return center_0.xyz * diffuse_color_0;
    }
    var _S364 : vec3<f32> = vec3<f32>(_S361);
    var _S365 : vec3<f32> = burley_setup_0(max(vec3<f32>(scatter_samples_0.taps_0[i32(55)].x), scatter_distance_0 / _S364) * _S364);
    var _S366 : vec3<f32> = vec3<f32>(0.0f);
    var total_weight_0 : vec3<f32> = _S366;
    var total_1 : vec3<f32> = _S366;
    var i_12 : u32 = u32(0);
    for(;;)
    {
        if(i_12 < u32(55))
        {
        }
        else
        {
            break;
        }
        var tap_0 : vec4<f32> = scatter_samples_0.taps_0[i_12];
        var _S367 : f32 = scatter_samples_0.taps_0[i_12].x;
        var at_20 : vec2<f32> = uv_33 + vec2<f32>(cos(_S367), sin(_S367)) * vec2<f32>((scatter_samples_0.taps_0[i_12].y * reach_5 * _S363));
        var found_1 : vec4<f32> = scatter_load_0(at_20);
        var _S368 : f32 = found_1.w;
        if(_S368 <= 0.0f)
        {
            i_12 = i_12 + u32(1);
            continue;
        }
        var weight_0 : vec3<f32> = burley_eval_0(_S365, distance(scatter_view_position_0(at_20, _S368), here_0)) * vec3<f32>(tap_0.z);
        var _S369 : vec3<f32> = total_1 + weight_0 * found_1.xyz;
        total_weight_0 = total_weight_0 + weight_0;
        total_1 = _S369;
        i_12 = i_12 + u32(1);
    }
    return total_1 / max(total_weight_0, vec3<f32>(0.00009999999747379f)) * diffuse_color_0;
}

struct pixelOutput_5
{
    @location(0) output_14 : vec4<f32>,
};

struct pixelInput_5
{
    @location(0) eye_14 : vec3<f32>,
    @location(1) normal_36 : vec3<f32>,
    @location(2) uv_34 : vec2<f32>,
    @location(3) color_40 : vec4<f32>,
    @location(4) tangent_17 : vec4<f32>,
    @location(5) uv1_17 : vec2<f32>,
    @interpolate(flat) @location(6) instance_22 : u32,
    @location(7) uv3_15 : vec4<f32>,
    @location(8) local_8 : vec3<f32>,
    @location(9) fog_depth_15 : f32,
    @location(10) surface_3 : vec2<f32>,
    @location(11) previous_2 : vec4<f32>,
};

fn map_texel_0( _S370 : u32,  _S371 : texture_2d<f32>,  _S372 : sampler,  _S373 : vec2<f32>,  _S374 : f32) -> vec4<f32>
{
    return (textureSampleBias((_S371), (_S372), (_S373), (_S374)));
}

fn local_frame_0( _S375 : vec3<f32>,  _S376 : vec3<f32>) -> LocalFrame_0
{
    var _S377 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    var _S378 : mat3x3<f32> = mat3x3<f32>(_S377[i32(0)].xyz, _S377[i32(1)].xyz, _S377[i32(2)].xyz);
    var result_14 : LocalFrame_0;
    result_14.position_8 = (((_S375 - move_of_0(_S377)) * (inverse3_0(_S378))));
    result_14.normal_11 = (((_S378) * (_S376)));
    result_14.eye_2 = local_eye_0();
    return result_14;
}

fn layer_coordinate_0( _S379 : u32,  _S380 : vec4<u32>,  _S381 : VertexOutput_0,  _S382 : vec3<f32>) -> vec3<f32>
{
    var _S383 : u32 = _S380.x;
    var coordinate_1 : u32 = (((_S383 >> (u32(2)))) & (u32(7)));
    var raw_0 : vec4<f32>;
    if(coordinate_1 == u32(1))
    {
        var _S384 : u32 = u32(2) * _S379;
        raw_0 = vec4<f32>(tex_gen_make_0((((_S383 >> (u32(6)))) & (u32(15))), mapping_0.layer_parameters_0[_S384], mapping_0.layer_parameters_0[_S384 + u32(1)], local_frame_0(_S381.eye_0, _S381.normal_5), _S381.eye_0, _S382), 1.0f);
    }
    else
    {
        if(coordinate_1 == u32(2))
        {
            raw_0 = _S381.uv3_2;
        }
        else
        {
            if(coordinate_1 == u32(3))
            {
                raw_0 = vec4<f32>((local_frame_0(_S381.eye_0, _S381.normal_5).position_8 - mapping_0.layer_box_low_0.xyz) / max(mapping_0.layer_box_size_0.xyz, vec3<f32>(9.99999997475242708e-07f)), 1.0f);
            }
            else
            {
                var _S385 : vec2<f32>;
                if(((((_S383 >> (u32(5)))) & (u32(1)))) == u32(1))
                {
                    _S385 = _S381.uv1_2;
                }
                else
                {
                    _S385 = _S381.uv_4;
                }
                raw_0 = vec4<f32>(_S385, 0.0f, 1.0f);
            }
        }
    }
    var _S386 : u32 = u32(3) * _S379;
    var st_1 : vec3<f32> = vec3<f32>(dot(mapping_0.layer_rows_0[_S386], raw_0), dot(mapping_0.layer_rows_0[_S386 + u32(1)], raw_0), dot(mapping_0.layer_rows_0[_S386 + u32(2)], raw_0));
    var _S387 : f32 = raw_0.w;
    var _S388 : f32;
    if((abs(_S387)) > 9.99999997475242708e-07f)
    {
        _S388 = _S387;
    }
    else
    {
        _S388 = 1.0f;
    }
    return st_1 / vec3<f32>(_S388);
}

fn layer_sample_0( _S389 : u32,  _S390 : vec4<u32>,  _S391 : VertexOutput_0,  _S392 : vec3<f32>) -> vec4<f32>
{
    var kind_5 : u32 = ((_S390.x) & (u32(3)));
    if(kind_5 == u32(2))
    {
        return layer_texture_cube_0(_S389, to_world_0(reflect(normalize(_S391.eye_0), _S392)));
    }
    if(kind_5 == u32(3))
    {
        return layer_texture_volume_0(_S389, layer_coordinate_0(_S389, _S390, _S391, _S392));
    }
    return layer_texture_2d_0(_S389, layer_coordinate_0(_S389, _S390, _S391, _S392).xy);
}

fn texture_layered_0( _S393 : vec3<f32>,  _S394 : f32,  _S395 : vec3<f32>,  _S396 : bool,  _S397 : vec3<f32>,  _S398 : VertexOutput_0) -> vec4<f32>
{
    var start_1 : vec4<f32> = vec4<f32>(_S393, _S394);
    var factor_1 : vec4<f32> = mapping_0.layer_factor_0;
    var factor_2 : vec4<f32>;
    if(_S396)
    {
        factor_2 = vec4<f32>(srgb_to_linear_0(factor_1.xyz), factor_1.w);
    }
    else
    {
        factor_2 = factor_1;
    }
    var _S399 : u32 = min(mapping_0.layer_count_0.x, u32(4));
    var current_0 : vec4<f32> = start_1;
    var i_13 : u32 = u32(0);
    for(;;)
    {
        if(i_13 < _S399)
        {
        }
        else
        {
            break;
        }
        var info_1 : vec4<u32> = mapping_0.layer_info_0[i_13];
        var _S400 : u32 = mapping_0.layer_info_0[i_13].z;
        var source_0 : u32 = (_S400 & (u32(3)));
        var arg1_1 : vec4<f32>;
        if(source_0 == u32(1))
        {
            arg1_1 = start_1;
        }
        else
        {
            if(source_0 == u32(2))
            {
                arg1_1 = vec4<f32>(_S395, _S394);
            }
            else
            {
                if(source_0 == u32(3))
                {
                    arg1_1 = factor_2;
                }
                else
                {
                    if((((info_1.x) & (u32(3)))) == u32(0))
                    {
                        i_13 = i_13 + u32(1);
                        continue;
                    }
                    arg1_1 = layer_sample_0(i_13, info_1, _S398, _S397);
                    if(_S396)
                    {
                        arg1_1 = vec4<f32>(srgb_to_linear_0(arg1_1.xyz), arg1_1.w);
                    }
                }
            }
        }
        var function_code_0 : u32 = (((_S400 >> (u32(2)))) & (u32(3)));
        if(function_code_0 == u32(1))
        {
            arg1_1 = vec4<f32>(1.0f) - arg1_1;
        }
        else
        {
            if(function_code_0 == u32(2))
            {
                arg1_1[i32(3)] = current_0.w;
            }
        }
        var _S401 : u32 = info_1.y;
        current_0 = clamp(vec4<f32>(layer_operation_0((_S401 & (u32(31))), arg1_1, current_0, start_1, factor_2).xyz, layer_operation_0((((_S401 >> (u32(5)))) & (u32(31))), arg1_1, current_0, start_1, factor_2).w), vec4<f32>(0.0f), vec4<f32>(1.0f));
        i_13 = i_13 + u32(1);
    }
    return current_0;
}

fn transmitted_light_0( _S402 : vec3<f32>,  _S403 : vec3<f32>,  _S404 : vec3<f32>,  _S405 : vec3<f32>,  _S406 : f32,  _S407 : vec3<f32>,  _S408 : f32,  _S409 : f32,  _S410 : f32) -> vec3<f32>
{
    var ior_0 : f32 = mapping_0.glass_0.y;
    var thickness_1 : f32 = mapping_0.glass_0.z * _S410 * mean_scale_0(mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]));
    var _S411 : vec3<f32> = vec3<f32>(1.0f);
    var absorption_0 : vec3<f32>;
    if((mapping_0.attenuation_0.w) > 0.0f)
    {
        absorption_0 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S411)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>(thickness_1));
    }
    else
    {
        absorption_0 = _S411;
    }
    var width_2 : u32;
    var height_4 : u32;
    var levels_0 : u32;
    {var dim = textureDimensions((backdrop_map_0), (u32(0)));((width_2)) = dim.x;((height_4)) = dim.y;((levels_0)) = textureNumLevels((backdrop_map_0));};
    var mip_1 : f32 = _S406 * clamp(ior_0 * 2.0f - 2.0f, 0.0f, 1.0f) * f32(levels_0 - u32(1));
    var behind_0 : vec3<f32>;
    var dispersion_0 : f32 = mapping_0.glass_0.w;
    if(dispersion_0 > 0.0f)
    {
        var half_spread_0 : f32 = (ior_0 - 1.0f) * 0.02500000037252903f * dispersion_0;
        var _S412 : vec3<f32> = vec3<f32>(ior_0 - half_spread_0, ior_0, ior_0 + half_spread_0);
        var c_6 : i32 = i32(0);
        for(;;)
        {
            if(c_6 < i32(3))
            {
            }
            else
            {
                break;
            }
            behind_0[c_6] = backdrop_at_0(_S404 + refract((vec3<f32>(0) - (_S403)), _S402, 1.0f / max(_S412[c_6], 1.00010001659393311f)) * vec3<f32>(max(thickness_1, 0.00100000004749745f)), mip_1)[c_6];
            c_6 = c_6 + i32(1);
        }
    }
    else
    {
        behind_0 = backdrop_at_0(_S404 + refract((vec3<f32>(0) - (_S403)), _S402, 1.0f / max(ior_0, 1.00010001659393311f)) * vec3<f32>(max(thickness_1, 0.00100000004749745f)), mip_1);
    }
    var table_0 : vec2<f32> = env_brdf_approx_0(_S409, _S406);
    return behind_0 * _S405 * absorption_0 * (_S411 - (_S407 * vec3<f32>(table_0.x) + vec3<f32>((_S408 * table_0.y))));
}

fn shade_0( _S413 : VertexOutput_0,  _S414 : bool,  _S415 : bool) -> vec4<f32>
{
    var diffuse_sum_0 : vec3<f32>;
    var scatter_light_0 : vec3<f32>;
    var kd_0 : vec3<f32>;
    var spec_0 : vec3<f32>;
    var sheen_sum_0 : vec3<f32>;
    var spec_1 : vec3<f32>;
    var reflect_n_0 : vec3<f32>;
    if(_S414)
    {
        reflect_n_0 = normalize(_S413.normal_5);
    }
    else
    {
        reflect_n_0 = (vec3<f32>(0) - (normalize(_S413.normal_5)));
    }
    var exposure_0 : f32 = frame_0.display_0.x;
    var _S416 : vec4<f32> = object_0.params_0;
    var maps_0 : u32 = u32(object_0.params_0.z + 0.5f);
    var flags_4 : u32 = u32(mapping_0.x3d_1.x + 0.5f);
    var phong_0 : bool = ((flags_4 & (u32(128)))) != u32(0);
    var baked_light_0 : bool = ((flags_4 & (u32(64)))) != u32(0);
    var document_0 : bool = (frame_0.ambient_0.w) > 0.5f;
    var _S417 : vec4<f32> = object_0.flags_0;
    var unlit_0 : bool = (object_0.flags_0.x) > 0.5f;
    var _S418 : vec4<f32> = object_0.scope_0;
    var lights_off_2 : u32 = u32(object_0.scope_0.x + 0.5f);
    environment_scoped_out_0 = (object_0.scope_0.z) > 0.5f;
    var _S419 : vec4<f32> = vec4<f32>(0.0f);
    var _S420 : array<vec4<f32>, i32(8)> = array<vec4<f32>, i32(8)>(_S419, _S419, _S419, _S419, _S419, _S419, _S419, _S419);
    var _S421 : DrawState_0 = DrawState_x24init_0(_S419, _S419, _S419, _S419, _S419, _S420, _S419, _S419, _S419);
    var state_4 : DrawState_0;
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S422 : DrawState_std430_0 = draw_states_0[u32(_S418.y + 0.5f)];
        state_4.fog_1 = _S422.fog_1;
        state_4.flags_1 = _S422.flags_1;
        state_4.grid_ambient_0 = _S422.grid_ambient_0;
        state_4.grid_directional_0 = _S422.grid_directional_0;
        state_4.grid_direction_0 = _S422.grid_direction_0;
        state_4.planes_0 = _S422.planes_0;
        state_4.wave0_0 = _S422.wave0_0;
        state_4.wave1_0 = _S422.wave1_0;
        state_4.card_0 = _S422.card_0;
    }
    else
    {
        state_4 = _S421;
    }
    var plane_count_1 : u32;
    if(((FEATURES_0 & (u32(2)))) != u32(0))
    {
        plane_count_1 = u32(state_4.flags_1.z + 0.5f);
    }
    else
    {
        plane_count_1 = u32(0);
    }
    clip_by_planes_0(state_4, plane_count_1, _S413.local_0);
    if(((FEATURES_0 & (u32(8)))) != u32(0))
    {
        mirror_slot_0 = u32(state_4.grid_ambient_0.w + 0.5f);
    }
    if(((FEATURES_0 & (u32(4)))) != u32(0))
    {
        zone_slot_0 = u32(state_4.grid_direction_0.w + 0.5f);
    }
    if(zone_slot_0 > u32(0))
    {
        zone_shares_0((((vec4<f32>(_S413.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, (ibl_mode_0()) > 1.5f);
    }
    var _S423 : DrawState_0 = state_4;
    local_fog_mode_0 = state_4.flags_1.x;
    local_fog_0 = state_4.fog_1;
    has_fog_depth_0 = (state_4.flags_1.y) > 0.5f;
    vertex_fog_depth_0 = _S413.fog_depth_2;
    var _S424 : bool = (frame_0.display_0.z) > 0.5f;
    var draw_linear_1 : bool;
    if(phong_0)
    {
        draw_linear_1 = true;
    }
    else
    {
        draw_linear_1 = ((flags_4 & (u32(1024)))) != u32(0);
    }
    if(draw_linear_1)
    {
        draw_linear_1 = true;
    }
    else
    {
        if(unlit_0)
        {
            draw_linear_1 = document_0;
        }
        else
        {
            draw_linear_1 = false;
        }
    }
    if(draw_linear_1)
    {
        draw_linear_1 = (frame_0.x3d_0.y) > 0.5f;
    }
    else
    {
        draw_linear_1 = _S424;
    }
    var face_normal_0 : vec3<f32> = normalize(cross(dpdy(_S413.eye_0), dpdx(_S413.eye_0)));
    var footprint_1 : f32;
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        footprint_1 = length((fwidth((_S413.surface_0))));
    }
    else
    {
        footprint_1 = 0.0f;
    }
    var _S425 : vec4<f32> = vec4<f32>(1.0f);
    var _S426 : bool = ((maps_0 & (u32(1)))) != u32(0);
    var base_texel_0 : vec4<f32>;
    if(_S426)
    {
        base_texel_0 = map_texel_0(u32(0), base_texture_0, base_sampler_0, uv_for_0(u32(0), _S413.uv_4, _S413.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        base_texel_0 = _S425;
    }
    var _S427 : bool = ((maps_0 & (u32(2)))) != u32(0);
    var mr_texel_0 : vec4<f32>;
    if(_S427)
    {
        mr_texel_0 = map_texel_0(u32(1), metallic_roughness_texture_0, metallic_roughness_sampler_0, uv_for_0(u32(1), _S413.uv_4, _S413.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        mr_texel_0 = _S425;
    }
    const _S428 : vec3<f32> = vec3<f32>(0.5f, 0.5f, 1.0f);
    var _S429 : bool = ((maps_0 & (u32(4)))) != u32(0);
    var normal_texel_0 : vec3<f32>;
    if(_S429)
    {
        normal_texel_0 = map_texel_0(u32(2), normal_texture_0, normal_sampler_0, uv_for_0(u32(2), _S413.uv_4, _S413.uv1_2), frame_0.target_size_0.z).xyz;
    }
    else
    {
        normal_texel_0 = _S428;
    }
    var occlusion_0 : f32;
    if(((maps_0 & (u32(8)))) != u32(0))
    {
        occlusion_0 = 1.0f + _S417.y * (map_texel_0(u32(3), occlusion_texture_0, occlusion_sampler_0, uv_for_0(u32(3), _S413.uv_4, _S413.uv1_2), frame_0.target_size_0.z).x - 1.0f);
    }
    else
    {
        occlusion_0 = 1.0f;
    }
    var use_aniso_0 : bool;
    if(baked_light_0)
    {
        use_aniso_0 = (_S416.w) > 0.5f;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        occlusion_0 = occlusion_0 * _S413.color_5.w;
    }
    var _S430 : vec3<f32> = vec3<f32>(1.0f);
    var glow_0 : vec3<f32>;
    if(((maps_0 & (u32(16)))) != u32(0))
    {
        var glow_1 : vec3<f32> = map_texel_0(u32(4), emissive_texture_0, emissive_sampler_0, uv_for_0(u32(4), _S413.uv_4, _S413.uv1_2), frame_0.target_size_0.z).xyz;
        if(draw_linear_1)
        {
            glow_0 = srgb_to_linear_0(glow_1);
        }
        else
        {
            glow_0 = glow_1;
        }
    }
    else
    {
        glow_0 = _S430;
    }
    var _S431 : vec3<f32> = vec3<f32>(0.0f);
    var _S432 : u32 = (maps_0 & (u32(32)));
    var _S433 : bool = _S432 != u32(0);
    var light_texel_0 : vec3<f32>;
    var baked_0 : vec3<f32>;
    if(_S433)
    {
        var light_texel_1 : vec3<f32> = map_texel_0(u32(5), light_texture_0, light_sampler_0, uv_for_0(u32(5), _S413.uv_4, _S413.uv1_2), frame_0.target_size_0.z).xyz;
        var _S434 : vec3<f32> = light_texel_1 * vec3<f32>(object_0.emissive_0.w);
        light_texel_0 = light_texel_1;
        baked_0 = _S434;
    }
    else
    {
        light_texel_0 = _S431;
        baked_0 = _S431;
    }
    var transmission_texel_0 : vec4<f32> = ext_texel_0(u32(0), _S413.uv_4, _S413.uv1_2);
    var iridescence_thickness_texel_0 : vec4<f32> = ext_texel_0(u32(1), _S413.uv_4, _S413.uv1_2);
    var clearcoat_texel_0 : vec4<f32> = ext_texel_0(u32(2), _S413.uv_4, _S413.uv1_2);
    var clearcoat_roughness_texel_0 : vec4<f32> = ext_texel_0(u32(3), _S413.uv_4, _S413.uv1_2);
    var thickness_texel_0 : vec4<f32> = ext_texel_0(u32(4), _S413.uv_4, _S413.uv1_2);
    var anisotropy_texel_0 : vec4<f32> = ext_texel_0(u32(5), _S413.uv_4, _S413.uv1_2);
    var specular_texel_0 : vec4<f32> = ext_texel_0(u32(6), _S413.uv_4, _S413.uv1_2);
    var specular_color_texel_0 : vec4<f32> = ext_texel_0(u32(7), _S413.uv_4, _S413.uv1_2);
    var sheen_color_texel_0 : vec4<f32> = ext_texel_0(u32(8), _S413.uv_4, _S413.uv1_2);
    var sheen_roughness_texel_0 : vec4<f32> = ext_texel_0(u32(9), _S413.uv_4, _S413.uv1_2);
    var iridescence_texel_0 : vec4<f32> = ext_texel_0(u32(10), _S413.uv_4, _S413.uv1_2);
    var clearcoat_normal_texel_0 : vec4<f32> = ext_texel_0(u32(11), _S413.uv_4, _S413.uv1_2);
    var translucency_color_texel_0 : vec4<f32> = ext_texel_0(u32(12), _S413.uv_4, _S413.uv1_2);
    var translucency_texel_0 : vec4<f32> = ext_texel_0(u32(13), _S413.uv_4, _S413.uv1_2);
    var retroreflection_texel_0 : vec4<f32> = ext_texel_0(u32(14), _S413.uv_4, _S413.uv1_2);
    var multiscatter_texel_0 : vec4<f32> = ext_texel_0(u32(16), _S413.uv_4, _S413.uv1_2);
    var albedo_3 : vec3<f32> = object_0.base_color_0.xyz;
    var alpha_2 : f32 = object_0.base_color_0.w;
    var albedo_4 : vec3<f32>;
    var alpha_3 : f32;
    if(_S426)
    {
        var rgb_0 : vec3<f32> = base_texel_0.xyz;
        if(draw_linear_1)
        {
            albedo_4 = srgb_to_linear_0(rgb_0);
        }
        else
        {
            albedo_4 = rgb_0;
        }
        var _S435 : f32 = alpha_2 * base_texel_0.w;
        albedo_4 = albedo_3 * albedo_4;
        alpha_3 = _S435;
    }
    else
    {
        albedo_4 = albedo_3;
        alpha_3 = alpha_2;
    }
    var _S436 : bool = (_S416.w) > 0.5f;
    if(_S436)
    {
        if(!baked_light_0)
        {
            albedo_4 = albedo_4 * _S413.color_5.xyz;
        }
        alpha_3 = alpha_3 * _S413.color_5.w;
    }
    var layered_0 : bool = (mapping_0.layer_count_0.x) > u32(0);
    var facing_0 : vec3<f32>;
    if(_S414)
    {
        facing_0 = normalize(_S413.normal_5);
    }
    else
    {
        facing_0 = (vec3<f32>(0) - (normalize(_S413.normal_5)));
    }
    var eye_facing_0 : vec3<f32>;
    if((frame_0.x3d_0.x) > 0.5f)
    {
        eye_facing_0 = face_normal_0;
    }
    else
    {
        eye_facing_0 = facing_0;
    }
    var n_3 : vec3<f32>;
    var n_4 : vec3<f32>;
    var alpha_4 : f32;
    if(layered_0)
    {
        if(phong_0)
        {
            if(_S436)
            {
                n_3 = _S413.color_5.xyz;
            }
            else
            {
                n_3 = albedo_3;
            }
            n_4 = mapping_0.specular_0.xyz;
        }
        else
        {
            n_3 = albedo_4;
            n_4 = _S430;
        }
        var _S437 : vec4<f32> = texture_layered_0(n_3, alpha_3, n_4, draw_linear_1, eye_facing_0, _S413);
        var _S438 : f32 = _S437.w;
        albedo_4 = _S437.xyz;
        alpha_4 = _S438;
    }
    else
    {
        alpha_4 = alpha_3;
    }
    var projected_0 : vec3<f32> = projected_color_0(_S413.eye_0, eye_facing_0, lights_off_2);
    var _S439 : bool = !phong_0;
    if(_S439)
    {
        if(draw_linear_1)
        {
            facing_0 = srgb_to_linear_0(projected_0);
        }
        else
        {
            facing_0 = projected_0;
        }
        albedo_4 = albedo_4 * facing_0;
    }
    var hatch_style_0 : u32 = u32(mapping_0.hatch_0.w + 0.5f);
    if(hatch_style_0 > u32(0))
    {
        use_aniso_0 = on_hatch_0(hatch_style_0, _S413.clip_0.xy);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        return vec4<f32>(mapping_0.hatch_0.xyz, 1.0f);
    }
    if((mapping_0.layers_0.z) != u32(0))
    {
        discard;
    }
    if(alpha_4 < (_S417.w))
    {
        discard;
    }
    var eye_distance_2 : f32 = length(_S413.eye_0);
    if(unlit_0)
    {
        if(document_0)
        {
            reflect_n_0 = albedo_4 * vec3<f32>(exposure_0);
        }
        else
        {
            reflect_n_0 = albedo_4;
        }
        return vec4<f32>(finish_0(reflect_n_0, document_0, eye_distance_2, draw_linear_1), alpha_4);
    }
    var _S440 : vec3<f32> = _S413.normal_5;
    if((dot(_S440, _S440)) > 9.999999960041972e-13f)
    {
        n_3 = normalize(_S413.normal_5);
    }
    else
    {
        n_3 = face_normal_0;
    }
    if(!_S414)
    {
        n_3 = (vec3<f32>(0) - (n_3));
    }
    if((frame_0.x3d_0.x) > 0.5f)
    {
        n_3 = face_normal_0;
    }
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var ripple_0 : vec2<f32> = wave_ripple_0(_S413.surface_0, footprint_1, state_4.wave0_0, state_4.wave1_0);
        var _S441 : f32 = ripple_0.x;
        if(_S441 != 0.0f)
        {
            use_aniso_0 = true;
        }
        else
        {
            use_aniso_0 = (ripple_0.y) != 0.0f;
        }
        if(use_aniso_0)
        {
            var _S442 : mat4x4<f32> = mat4x4<f32>(object_0.normal_matrix_0.data_0[i32(0)][i32(0)], object_0.normal_matrix_0.data_0[i32(1)][i32(0)], object_0.normal_matrix_0.data_0[i32(2)][i32(0)], object_0.normal_matrix_0.data_0[i32(3)][i32(0)], object_0.normal_matrix_0.data_0[i32(0)][i32(1)], object_0.normal_matrix_0.data_0[i32(1)][i32(1)], object_0.normal_matrix_0.data_0[i32(2)][i32(1)], object_0.normal_matrix_0.data_0[i32(3)][i32(1)], object_0.normal_matrix_0.data_0[i32(0)][i32(2)], object_0.normal_matrix_0.data_0[i32(1)][i32(2)], object_0.normal_matrix_0.data_0[i32(2)][i32(2)], object_0.normal_matrix_0.data_0[i32(3)][i32(2)], object_0.normal_matrix_0.data_0[i32(0)][i32(3)], object_0.normal_matrix_0.data_0[i32(1)][i32(3)], object_0.normal_matrix_0.data_0[i32(2)][i32(3)], object_0.normal_matrix_0.data_0[i32(3)][i32(3)]);
            n_3 = normalize(n_3 - vec3<f32>(_S441) * (((vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f)) * (_S442))).xyz - vec3<f32>(ripple_0.y) * (((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (_S442))).xyz);
        }
    }
    var handedness_0 : f32 = _S413.tangent_2.w;
    var handedness_1 : f32;
    if(handedness_0 == 0.0f)
    {
        handedness_1 = 1.0f;
    }
    else
    {
        handedness_1 = handedness_0;
    }
    var _S443 : vec3<f32> = _S413.tangent_2.xyz;
    var has_tangent_0 : bool = (length(_S443)) > 0.0f;
    var tangent_across_0 : vec3<f32> = _S443 - n_3 * vec3<f32>(dot(n_3, _S443));
    if(_S429)
    {
        use_aniso_0 = has_tangent_0;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        use_aniso_0 = (dot(tangent_across_0, tangent_across_0)) > 9.999999960041972e-13f;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        var t_3 : vec3<f32> = normalize(tangent_across_0);
        var tangent_normal_0 : vec3<f32> = normal_texel_0 * vec3<f32>(2.0f) - _S430;
        var mapped_0 : vec3<f32> = (((mat3x3<f32>(t_3, cross(n_3, t_3) * vec3<f32>(handedness_1), n_3)) * (vec3<f32>(tangent_normal_0.xy * vec2<f32>(_S417.z), tangent_normal_0.z))));
        if((dot(mapped_0, mapped_0)) > 9.999999960041972e-13f)
        {
            n_4 = normalize(mapped_0);
        }
        else
        {
            n_4 = n_3;
        }
    }
    else
    {
        n_4 = n_3;
    }
    if((ext_layer_0(u32(11))) >= i32(0))
    {
        use_aniso_0 = has_tangent_0;
    }
    else
    {
        use_aniso_0 = false;
    }
    var n_coat_0 : vec3<f32>;
    if(use_aniso_0)
    {
        var tc_0 : vec3<f32> = normalize(tangent_across_0);
        var coat_normal_0 : vec3<f32> = clearcoat_normal_texel_0.xyz * vec3<f32>(2.0f) - _S430;
        n_coat_0 = normalize((((mat3x3<f32>(tc_0, cross(n_3, tc_0) * vec3<f32>(handedness_1), n_3)) * (vec3<f32>(coat_normal_0.xy * vec2<f32>(mapping_0.coat_0.z), coat_normal_0.z)))));
    }
    else
    {
        n_coat_0 = n_3;
    }
    var metallic_1 : f32 = _S416.x;
    var roughness_factor_0 : f32 = _S416.y;
    var specular_glossiness_0 : bool = ((flags_4 & (u32(512)))) != u32(0);
    var roughness_factor_1 : f32;
    var metallic_2 : f32;
    if(specular_glossiness_0)
    {
        roughness_factor_1 = 1.0f - roughness_factor_0 * specular_color_texel_0.w;
        metallic_2 = 0.0f;
    }
    else
    {
        if(_S427)
        {
            var _S444 : f32 = metallic_1 * mr_texel_0.z;
            roughness_factor_1 = roughness_factor_0 * mr_texel_0.y;
            metallic_2 = _S444;
        }
        else
        {
            roughness_factor_1 = roughness_factor_0;
            metallic_2 = metallic_1;
        }
    }
    var _S445 : WetSurface_0 = WetSurface_x24init_0(_S431, 0.0f, _S431, 0.0f, _S431, 0.0f);
    if(WEATHER_0 != u32(0))
    {
        use_aniso_0 = _S439;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        use_aniso_0 = (frame_0.weather_0[i32(1)].w) > 0.5f;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        use_aniso_0 = mirror_slot_0 == u32(0);
    }
    else
    {
        use_aniso_0 = false;
    }
    var wet_film_normal_0 : vec3<f32>;
    var wet_0 : WetSurface_0;
    if(use_aniso_0)
    {
        var wet_1 : WetSurface_0 = wet_surface_0(frame_0.weather_0[i32(0)], frame_0.weather_0[i32(1)], (((vec4<f32>(_S413.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, to_world_0(face_normal_0), to_world_0(n_4), albedo_4, roughness_factor_1, metallic_2, ((flags_4 & (u32(2048)))) != u32(0));
        var _S446 : vec3<f32> = world_to_eye_0(wet_1.film_normal_0);
        n_3 = world_to_eye_0(wet_1.normal_29);
        albedo_4 = wet_1.albedo_0;
        roughness_factor_1 = wet_1.roughness_0;
        wet_0 = wet_1;
        wet_film_normal_0 = _S446;
    }
    else
    {
        n_3 = n_4;
        wet_0 = _S445;
        wet_film_normal_0 = n_coat_0;
    }
    var v_1 : vec3<f32> = normalize((vec3<f32>(0) - (_S413.eye_0)));
    var _S447 : f32 = max(dot(n_3, v_1), 0.00009999999747379f);
    if(mirror_slot_0 > u32(0))
    {
        use_aniso_0 = (mirror_states_0[mirror_slot_0].flags_2.x) > 0.5f;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        return vec4<f32>(finish_0(planar_reflected_0(_S413.eye_0, env_radiance_0(to_world_0(reflect((vec3<f32>(0) - (v_1)), n_3)), 0.0f), n_3, 0.0f) * vec3<f32>(exposure_0), true, eye_distance_2, draw_linear_1), alpha_4);
    }
    var _S448 : f32 = max(dot(n_coat_0, v_1), 0.00009999999747379f);
    var untextured_0 : vec3<f32>;
    var main_texture_0 : vec3<f32>;
    var ambient_material_1 : vec3<f32>;
    var specular_texel_colour_0 : vec3<f32>;
    var lit_3 : vec3<f32>;
    var diffuse_2 : vec3<f32>;
    var color_41 : vec3<f32>;
    var k_5 : u32;
    var shininess_1 : f32;
    var shadow_1 : f32;
    if(phong_0)
    {
        if(_S436)
        {
            untextured_0 = _S413.color_5.xyz;
        }
        else
        {
            untextured_0 = albedo_3;
        }
        if(_S426)
        {
            var main_texture_1 : vec3<f32> = base_texel_0.xyz;
            if(draw_linear_1)
            {
                main_texture_0 = srgb_to_linear_0(main_texture_1);
            }
            else
            {
                main_texture_0 = main_texture_1;
            }
        }
        else
        {
            main_texture_0 = _S430;
        }
        var gouraud_0 : bool = (frame_0.x3d_0.z) > 0.5f;
        if(!gouraud_0)
        {
            if(layered_0)
            {
                diffuse_2 = albedo_4;
            }
            else
            {
                diffuse_2 = untextured_0 * main_texture_0;
            }
        }
        else
        {
            diffuse_2 = untextured_0;
        }
        if(draw_linear_1)
        {
            normal_texel_0 = srgb_to_linear_0(projected_0);
        }
        else
        {
            normal_texel_0 = projected_0;
        }
        var diffuse_3 : vec3<f32> = normal_texel_0 * diffuse_2;
        var ambient_material_2 : vec3<f32> = vec3<f32>(mapping_0.x3d_1.y) * diffuse_3;
        if(_S433)
        {
            if(draw_linear_1)
            {
                ambient_material_1 = srgb_to_linear_0(light_texel_0);
            }
            else
            {
                ambient_material_1 = light_texel_0;
            }
            ambient_material_1 = ambient_material_2 * ambient_material_1;
        }
        else
        {
            ambient_material_1 = ambient_material_2;
        }
        var shininess_2 : f32 = mapping_0.x3d_1.z;
        if(_S427)
        {
            shininess_1 = shininess_2 * mr_texel_0.w;
        }
        else
        {
            shininess_1 = shininess_2;
        }
        var specular_texel_colour_1 : vec3<f32> = specular_color_texel_0.xyz;
        if(draw_linear_1)
        {
            specular_texel_colour_0 = srgb_to_linear_0(specular_texel_colour_1);
        }
        else
        {
            specular_texel_colour_0 = specular_texel_colour_1;
        }
        var specular_material_1 : vec3<f32> = mapping_0.specular_0.xyz * specular_texel_colour_0;
        var _S449 : LightWalk_0 = walk_lights_0(_S413.clip_0.xy);
        prepare_shadow_lookup_0();
        lit_3 = _S431;
        k_5 = u32(0);
        for(;;)
        {
            if(k_5 < (_S449.count_1))
            {
            }
            else
            {
                break;
            }
            var i_14 : u32 = walk_index_0(_S449, k_5);
            var light_7 : Light_0 = view_light_0(i_14);
            if(i32(light_7.kind_0.x + 0.5f) == i32(0))
            {
                use_aniso_0 = true;
            }
            else
            {
                use_aniso_0 = scoped_out_0(lights_off_2, i_14);
            }
            if(use_aniso_0)
            {
                k_5 = k_5 + u32(1);
                continue;
            }
            if(shadows_wanted_0())
            {
                shadow_1 = shadow_factor_0(i_14, _S413.eye_0, reflect_n_0);
            }
            else
            {
                shadow_1 = 1.0f;
            }
            lit_3 = lit_3 + phong_light_0(light_7, n_3, v_1, _S413.eye_0, diffuse_3, ambient_material_1, specular_material_1, shininess_1, shadow_1);
            k_5 = k_5 + u32(1);
        }
        var color_42 : vec3<f32> = object_0.emissive_0.xyz * glow_0 + vec3<f32>(occlusion_0) * lit_3;
        if(gouraud_0)
        {
            if(layered_0)
            {
                var _S450 : vec4<f32> = texture_layered_0(color_42, alpha_3, specular_material_1, draw_linear_1, eye_facing_0, _S413);
                var _S451 : f32 = _S450.w;
                color_41 = _S450.xyz;
                alpha_3 = _S451;
            }
            else
            {
                color_41 = color_42 * main_texture_0;
                alpha_3 = alpha_4;
            }
        }
        else
        {
            color_41 = color_42;
            alpha_3 = alpha_4;
        }
        if(document_0)
        {
            reflect_n_0 = color_41 * vec3<f32>(exposure_0);
        }
        else
        {
            reflect_n_0 = color_41;
        }
        return vec4<f32>(finish_0(reflect_n_0, document_0, eye_distance_2, draw_linear_1), alpha_3);
    }
    var roughness_3 : f32 = clamp(roughness_factor_1, 0.03999999910593033f, 1.0f);
    var _S452 : f32 = roughness_3 * roughness_3;
    var anisotropy_1 : f32 = mapping_0.anisotropy_0.z;
    if(anisotropy_1 != 0.0f)
    {
        use_aniso_0 = has_tangent_0;
    }
    else
    {
        use_aniso_0 = false;
    }
    var ab_table_0 : vec2<f32>;
    if(use_aniso_0)
    {
        var direction_10 : vec2<f32> = mapping_0.anisotropy_0.xy;
        if((ext_layer_0(u32(5))) >= i32(0))
        {
            var texel_direction_0 : vec2<f32> = anisotropy_texel_0.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f);
            var _S453 : f32 = direction_10.x;
            var _S454 : f32 = texel_direction_0.x;
            var _S455 : f32 = direction_10.y;
            var _S456 : f32 = texel_direction_0.y;
            var _S457 : f32 = anisotropy_1 * anisotropy_texel_0.z;
            ab_table_0 = vec2<f32>(_S453 * _S454 - _S455 * _S456, _S455 * _S454 + _S453 * _S456);
            shininess_1 = _S457;
        }
        else
        {
            ab_table_0 = direction_10;
            shininess_1 = anisotropy_1;
        }
        var t0_0 : vec3<f32> = normalize(_S443 - n_3 * vec3<f32>(dot(n_3, _S443)));
        var raw_1 : vec3<f32> = vec3<f32>(ab_table_0.x) * t0_0 + vec3<f32>(ab_table_0.y) * (cross(n_3, t0_0) * vec3<f32>(handedness_1));
        if((dot(raw_1, raw_1)) > 9.99999993922529029e-09f)
        {
            use_aniso_0 = (dot(t0_0, t0_0)) > 9.99999993922529029e-09f;
        }
        else
        {
            use_aniso_0 = false;
        }
        if(use_aniso_0)
        {
            var ani_t_0 : vec3<f32> = normalize(raw_1);
            var ani_b_0 : vec3<f32> = normalize(cross(n_3, ani_t_0));
            if(shininess_1 != 0.0f)
            {
                use_aniso_0 = (dot(ani_b_0, ani_b_0)) > 9.99999993922529029e-09f;
            }
            else
            {
                use_aniso_0 = false;
            }
            untextured_0 = ani_t_0;
            main_texture_0 = ani_b_0;
        }
        else
        {
            use_aniso_0 = false;
            untextured_0 = _S431;
            main_texture_0 = _S431;
        }
    }
    else
    {
        use_aniso_0 = false;
        shininess_1 = anisotropy_1;
        untextured_0 = _S431;
        main_texture_0 = _S431;
    }
    var specular_to_linear_0 : vec3<f32> = specular_color_texel_0.xyz;
    var sheen_to_linear_0 : vec3<f32> = sheen_color_texel_0.xyz;
    var translucency_to_linear_0 : vec3<f32> = translucency_color_texel_0.xyz;
    if(draw_linear_1)
    {
        var _S458 : vec3<f32> = srgb_to_linear_0(sheen_to_linear_0);
        var _S459 : vec3<f32> = srgb_to_linear_0(translucency_to_linear_0);
        ambient_material_1 = srgb_to_linear_0(specular_to_linear_0);
        specular_texel_colour_0 = _S458;
        lit_3 = _S459;
    }
    else
    {
        ambient_material_1 = specular_to_linear_0;
        specular_texel_colour_0 = sheen_to_linear_0;
        lit_3 = translucency_to_linear_0;
    }
    var specular_weight_0 : f32 = mapping_0.specular_0.w * specular_texel_0.w;
    var specular_colour_0 : vec3<f32> = mapping_0.specular_0.xyz * ambient_material_1;
    var sheen_colour_0 : vec3<f32> = mapping_0.sheen_0.xyz * specular_texel_colour_0;
    var sheen_roughness_2 : f32 = mapping_0.sheen_0.w * sheen_roughness_texel_0.w;
    var ior_1 : f32 = mapping_0.glass_0.y;
    var ior_root_0 : f32 = (ior_1 - 1.0f) / (ior_1 + 1.0f);
    if(specular_glossiness_0)
    {
        normal_texel_0 = specular_colour_0;
    }
    else
    {
        normal_texel_0 = vec3<f32>((ior_root_0 * ior_root_0)) * specular_colour_0;
    }
    var diel_f0_0 : vec3<f32> = min(normal_texel_0, _S430);
    var f0_2 : vec3<f32> = mix(diel_f0_0, albedo_4, vec3<f32>(metallic_2));
    var f90_1 : f32 = mix(specular_weight_0, 1.0f, metallic_2);
    var iridescence_1 : f32 = mapping_0.iridescence_0.x * iridescence_texel_0.x;
    var f0_3 : vec3<f32>;
    var coat_1 : f32;
    if(iridescence_1 > 0.0f)
    {
        var _S460 : f32 = mapping_0.iridescence_0.w;
        if((ext_layer_0(u32(1))) >= i32(0))
        {
            coat_1 = mix(mapping_0.iridescence_0.z, mapping_0.iridescence_0.w, iridescence_thickness_texel_0.y);
        }
        else
        {
            coat_1 = _S460;
        }
        f0_3 = mix(f0_2, clamp(schlick_to_f0_0(eval_iridescence_0(1.0f, mapping_0.iridescence_0.y, _S447, coat_1, f0_2), _S447), _S431, _S430), vec3<f32>(iridescence_1));
    }
    else
    {
        f0_3 = f0_2;
    }
    var coat_2 : f32 = mapping_0.coat_0.x * clearcoat_texel_0.x;
    var _S461 : f32 = mapping_0.coat_0.y * clearcoat_roughness_texel_0.y;
    var _S462 : WetSurface_0 = wet_0;
    var coat_roughness_0 : f32;
    var nc_dot_v_0 : f32;
    if((wet_0.film_0) > coat_2)
    {
        var _S463 : f32 = mix(0.11999999731779099f, 0.02999999932944775f, wet_0.puddle_0);
        var _S464 : f32 = max(dot(wet_film_normal_0, v_1), 0.00009999999747379f);
        coat_1 = _S462.film_0;
        coat_roughness_0 = _S463;
        n_coat_0 = wet_film_normal_0;
        nc_dot_v_0 = _S464;
    }
    else
    {
        coat_1 = coat_2;
        coat_roughness_0 = _S461;
        nc_dot_v_0 = _S448;
    }
    var retro_0 : f32 = mapping_0.coat_0.w * retroreflection_texel_0.x;
    var translucency_1 : f32 = mapping_0.translucency_0.w * translucency_texel_0.w;
    var translucency_tint_0 : vec3<f32> = mapping_0.translucency_0.xyz * lit_3;
    var transmit_0 : vec3<f32>;
    if((mapping_0.attenuation_0.w) > 0.0f)
    {
        transmit_0 = translucency_tint_0 * mapping_0.attenuation_0.xyz;
    }
    else
    {
        transmit_0 = translucency_tint_0;
    }
    var volume_scatter_0 : bool = ((flags_4 & (u32(256)))) != u32(0);
    var multiscatter_2 : vec3<f32> = mapping_0.scatter_0.xyz;
    var multiscatter_3 : vec3<f32>;
    if((ext_layer_0(u32(16))) >= i32(0))
    {
        if(draw_linear_1)
        {
            normal_texel_0 = srgb_to_linear_0(multiscatter_texel_0.xyz);
        }
        else
        {
            normal_texel_0 = multiscatter_texel_0.xyz;
        }
        multiscatter_3 = multiscatter_2 * normal_texel_0;
    }
    else
    {
        multiscatter_3 = multiscatter_2;
    }
    var back_share_0 : vec3<f32>;
    var single_scatter_0 : vec3<f32>;
    var volume_attenuation_0 : vec3<f32>;
    if(volume_scatter_0)
    {
        var single_scatter_1 : vec3<f32> = multi_to_single_scatter_0(multiscatter_3);
        var _S465 : vec3<f32> = _S430 - single_scatter_1;
        if((mapping_0.attenuation_0.w) > 0.0f)
        {
            back_share_0 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S430)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>((mapping_0.glass_0.z * thickness_texel_0.y * mean_scale_0(mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))));
        }
        else
        {
            back_share_0 = _S430;
        }
        var _S466 : vec3<f32> = back_share_0;
        back_share_0 = _S465;
        single_scatter_0 = single_scatter_1;
        volume_attenuation_0 = _S466;
    }
    else
    {
        back_share_0 = _S430;
        single_scatter_0 = _S431;
        volume_attenuation_0 = _S430;
    }
    var walk_3 : LightWalk_0 = walk_lights_0(_S413.clip_0.xy);
    prepare_shadow_lookup_0();
    var count_5 : u32;
    if(GBUFFER_ONLY_0 != u32(0))
    {
        count_5 = u32(0);
    }
    else
    {
        count_5 = walk_3.count_1;
    }
    var following_0 : LightSlot_0 = light_slot_0(walk_3, u32(0), count_5);
    var _S467 : Light_0 = Light_x24init_0(_S419, _S419, _S419, _S419, _S419, _S419);
    var light_following_0 : Light_0;
    if(following_0.valid_0)
    {
        light_following_0 = view_light_0(following_0.index_14);
    }
    else
    {
        light_following_0 = _S467;
    }
    var following_1 : LightSlot_0 = following_0;
    var diffuse_sum_1 : vec3<f32> = _S431;
    var scatter_light_1 : vec3<f32> = _S431;
    var sheen_sum_1 : vec3<f32> = _S431;
    var specular_sum_0 : vec3<f32> = _S431;
    k_5 = u32(0);
    for(;;)
    {
        if(k_5 < count_5)
        {
        }
        else
        {
            break;
        }
        var _S468 : u32 = k_5 + u32(1);
        var following_2 : LightSlot_0 = light_slot_0(walk_3, _S468, count_5);
        var light_following_1 : Light_0;
        if(following_2.valid_0)
        {
            light_following_1 = view_light_0(following_2.index_14);
        }
        else
        {
            light_following_1 = light_following_0;
        }
        if(!following_1.valid_0)
        {
            following_1 = following_2;
            light_following_0 = light_following_1;
            k_5 = _S468;
            continue;
        }
        var _S469 : LightSlot_0 = following_1;
        var _S470 : LightSlot_0 = following_1;
        var _S471 : LightSlot_0 = following_1;
        var _S472 : Light_0 = light_following_0;
        var _S473 : bool;
        if(i32(light_following_0.kind_0.x + 0.5f) == i32(0))
        {
            _S473 = true;
        }
        else
        {
            _S473 = scoped_out_0(lights_off_2, _S469.index_14);
        }
        if(_S473)
        {
            following_1 = following_2;
            light_following_0 = light_following_1;
            k_5 = _S468;
            continue;
        }
        var l_2 : vec3<f32>;
        var attenuation_9 : f32 = light_attenuation_0(light_following_0, _S413.eye_0, &(l_2));
        var _S474 : f32 = max(dot(n_3, l_2), 0.0f);
        if(attenuation_9 <= 0.0f)
        {
            following_1 = following_2;
            light_following_0 = light_following_1;
            k_5 = _S468;
            continue;
        }
        var _S475 : bool;
        if(shadows_wanted_0())
        {
            if(_S474 > 0.0f)
            {
                _S475 = true;
            }
            else
            {
                _S475 = translucency_1 > 0.0f;
            }
        }
        else
        {
            _S475 = false;
        }
        if(_S475)
        {
            shadow_1 = shadow_factor_0(_S469.index_14, _S413.eye_0, reflect_n_0);
        }
        else
        {
            shadow_1 = 1.0f;
        }
        var radiance_base_0 : vec3<f32> = light_following_0.color_0.xyz * vec3<f32>(_S472.kind_0.y) * vec3<f32>(attenuation_9) * vec3<f32>(shadow_1) * vec3<f32>(_S470.share_1);
        if(translucency_1 > 0.0f)
        {
            var _S476 : vec3<f32> = vec3<f32>(translucency_1);
            var _S477 : vec3<f32> = vec3<f32>(0.31830987334251404f);
            var _S478 : vec3<f32> = vec3<f32>(max(dot((vec3<f32>(0) - (n_3)), l_2), 0.0f));
            var _S479 : vec3<f32> = vec3<f32>(_S471.diffuse_share_0);
            var _S480 : vec3<f32> = diffuse_sum_1 + transmit_0 * _S476 * _S477 * _S478 * radiance_base_0 * back_share_0 * _S479;
            if(_S415)
            {
                diffuse_sum_0 = scatter_light_1 + _S479 * translucency_tint_0 * _S477 * radiance_base_0 * single_scatter_0 * (vec3<f32>(_S474) + _S478 * volume_attenuation_0 * (_S430 - single_scatter_0)) * _S476 * (_S430 - f_schlick_0(max(dot(normalize(l_2 + v_1), v_1), 0.0f), diel_f0_0, f90_1));
            }
            else
            {
                diffuse_sum_0 = scatter_light_1;
            }
            var _S481 : vec3<f32> = diffuse_sum_0;
            diffuse_sum_0 = _S480;
            scatter_light_0 = _S481;
        }
        else
        {
            diffuse_sum_0 = diffuse_sum_1;
            scatter_light_0 = scatter_light_1;
        }
        if(_S474 <= 0.0f)
        {
            diffuse_sum_1 = diffuse_sum_0;
            scatter_light_1 = scatter_light_0;
            following_1 = following_2;
            light_following_0 = light_following_1;
            k_5 = _S468;
            continue;
        }
        var h_4 : vec3<f32> = normalize(l_2 + v_1);
        var _S482 : f32 = max(dot(n_3, h_4), 0.0f);
        var _S483 : f32 = max(dot(h_4, v_1), 0.0f);
        var d_8 : f32;
        var vis_0 : f32;
        var at_21 : f32;
        var ab_2 : f32;
        if(use_aniso_0)
        {
            var _S484 : f32 = max(_S452 * (1.0f + shininess_1), 0.00000999999974738f);
            var _S485 : f32 = max(_S452 * (1.0f - shininess_1), 0.00000999999974738f);
            var _S486 : f32 = v_ggx_anisotropic_0(_S474, _S447, dot(untextured_0, v_1), dot(main_texture_0, v_1), dot(untextured_0, l_2), dot(main_texture_0, l_2), _S484, _S485);
            d_8 = d_ggx_anisotropic_0(_S482, dot(untextured_0, h_4), dot(main_texture_0, h_4), _S484, _S485);
            vis_0 = _S486;
            at_21 = _S484;
            ab_2 = _S485;
        }
        else
        {
            var _S487 : f32 = v_smith_ggx_correlated_0(_S447, _S474, _S452);
            d_8 = d_ggx_0(_S482, _S452);
            vis_0 = _S487;
            at_21 = 0.0f;
            ab_2 = 0.0f;
        }
        var f_4 : vec3<f32> = f_schlick_0(_S483, f0_3, f90_1);
        var spec_2 : vec3<f32> = vec3<f32>((d_8 * vis_0)) * f_4;
        var _S488 : vec3<f32> = vec3<f32>((1.0f - metallic_2));
        var kd_1 : vec3<f32> = (_S430 - f_4) * _S488;
        if(retro_0 > 0.0f)
        {
            var vr_0 : vec3<f32> = reflect((vec3<f32>(0) - (v_1)), n_3);
            var hr_0 : vec3<f32> = normalize(l_2 + vr_0);
            var dr_0 : f32;
            if(use_aniso_0)
            {
                dr_0 = d_ggx_anisotropic_0(max(dot(n_3, hr_0), 0.0f), dot(untextured_0, hr_0), dot(main_texture_0, hr_0), at_21, ab_2);
            }
            else
            {
                dr_0 = d_ggx_0(max(dot(n_3, hr_0), 0.0f), _S452);
            }
            var fr_0 : vec3<f32> = f_schlick_0(max(dot(vr_0, hr_0), 0.0f), f0_3, f90_1);
            var _S489 : vec3<f32> = vec3<f32>(retro_0);
            var _S490 : vec3<f32> = mix(spec_2, vec3<f32>((dr_0 * vis_0)) * fr_0, _S489);
            kd_0 = mix(kd_1, (_S430 - fr_0) * _S488, _S489);
            spec_0 = _S490;
        }
        else
        {
            kd_0 = kd_1;
            spec_0 = spec_2;
        }
        var diffuse_4 : vec3<f32> = kd_0 * albedo_4 * vec3<f32>(0.31830987334251404f) * vec3<f32>((1.0f - translucency_1)) * vec3<f32>(_S471.diffuse_share_0);
        if((any((sheen_colour_0 != _S431))))
        {
            var sr_0 : f32 = clamp(sheen_roughness_2, 0.0f, 1.0f);
            sheen_sum_0 = sheen_sum_1 + sheen_colour_0 * vec3<f32>(d_charlie_0(sr_0, _S482)) * vec3<f32>(v_sheen_0(_S474, _S447, sr_0)) * radiance_base_0 * vec3<f32>(_S474);
        }
        else
        {
            sheen_sum_0 = sheen_sum_1;
        }
        if(coat_1 > 0.0f)
        {
            var cc_r_0 : f32 = clamp(coat_roughness_0, 0.03999999910593033f, 1.0f);
            var cc_alpha_0 : f32 = cc_r_0 * cc_r_0;
            var _S491 : f32 = max(dot(n_coat_0, l_2), 0.0f);
            var cc_f_0 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - _S483, 0.0f, 1.0f), 5.0f);
            var _S492 : vec3<f32> = vec3<f32>((1.0f - coat_1 * cc_f_0));
            var _S493 : vec3<f32> = spec_0 * _S492 + vec3<f32>((d_ggx_0(max(dot(n_coat_0, h_4), 0.0f), cc_alpha_0) * v_smith_ggx_correlated_0(nc_dot_v_0, _S491, cc_alpha_0) * cc_f_0 * _S491 * coat_1 / max(_S474, 0.00009999999747379f)));
            diffuse_2 = diffuse_4 * _S492;
            spec_1 = _S493;
        }
        else
        {
            diffuse_2 = diffuse_4;
            spec_1 = spec_0;
        }
        var radiance_0 : vec3<f32> = radiance_base_0 * vec3<f32>(_S474);
        var _S494 : vec3<f32> = specular_sum_0 + spec_1 * radiance_0;
        diffuse_sum_1 = diffuse_sum_0 + diffuse_2 * radiance_0;
        scatter_light_1 = scatter_light_0;
        sheen_sum_1 = sheen_sum_0;
        specular_sum_0 = _S494;
        following_1 = following_2;
        light_following_0 = light_following_1;
        k_5 = _S468;
    }
    if(use_aniso_0)
    {
        var ani_tangent_0 : vec3<f32> = cross(main_texture_0, v_1);
        if((dot(ani_tangent_0, ani_tangent_0)) > 9.99999993922529029e-09f)
        {
            reflect_n_0 = normalize(mix(normalize(cross(ani_tangent_0, main_texture_0)), n_3, vec3<f32>((1.0f - shininess_1 * (1.0f - roughness_3)))));
        }
        else
        {
            reflect_n_0 = n_3;
        }
    }
    else
    {
        reflect_n_0 = n_3;
    }
    var n_world_0 : vec3<f32> = to_world_0(n_3);
    var _S495 : vec3<f32> = (vec3<f32>(0) - (v_1));
    var _S496 : vec3<f32> = reflect(_S495, reflect_n_0);
    var r_world_0 : vec3<f32> = to_world_0(_S496);
    var _S497 : vec3<f32> = vec3<f32>((1.0f - metallic_2));
    var ambient_2 : vec3<f32> = env_irradiance_0(n_world_0) * albedo_4 * _S497 * vec3<f32>(occlusion_0);
    var _S498 : bool = translucency_1 > 0.0f;
    if(_S498)
    {
        diffuse_sum_0 = env_irradiance_0((vec3<f32>(0) - (n_world_0)));
    }
    else
    {
        diffuse_sum_0 = _S431;
    }
    var fill_1 : f32 = frame_0.ibl_0.z;
    if((ibl_mode_0()) > 0.5f)
    {
        if((ibl_mode_0()) > 1.5f)
        {
            ab_table_0 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S447, roughness_3)), (0.0f))).xy;
        }
        else
        {
            ab_table_0 = env_brdf_approx_0(_S447, roughness_3);
        }
        var _S499 : vec3<f32> = vec3<f32>(mix(fill_1, 1.0f, metallic_2));
        var ibl_weight_0 : vec3<f32> = f0_3 * vec3<f32>(ab_table_0.x) + vec3<f32>((f90_1 * ab_table_0.y));
        var reflection_0 : vec3<f32> = planar_reflected_0(_S413.eye_0, env_radiance_0(r_world_0, roughness_3) * _S499, n_3, roughness_3) * ibl_weight_0 * vec3<f32>(occlusion_0);
        if(retro_0 > 0.0f)
        {
            scatter_light_0 = mix(reflection_0, env_radiance_0(to_world_0(reflect(_S496, reflect_n_0)), roughness_3) * _S499 * ibl_weight_0 * vec3<f32>(occlusion_0), vec3<f32>(retro_0));
        }
        else
        {
            scatter_light_0 = reflection_0;
        }
        kd_0 = ibl_weight_0;
    }
    else
    {
        scatter_light_0 = _S431;
        kd_0 = _S431;
    }
    if(GBUFFER_ONLY_0 == u32(2))
    {
        use_aniso_0 = true;
    }
    else
    {
        use_aniso_0 = TRACED_TERMS_0 != u32(0);
    }
    if(use_aniso_0)
    {
        use_aniso_0 = (ibl_mode_0()) <= 0.5f;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        var traced_ab_0 : vec2<f32> = env_brdf_approx_0(_S447, roughness_3);
        kd_0 = f0_3 * vec3<f32>(traced_ab_0.x) + vec3<f32>((f90_1 * traced_ab_0.y));
    }
    if(_S433)
    {
        var baked_ab_0 : vec2<f32> = env_brdf_approx_0(_S447, roughness_3);
        var _S500 : vec3<f32> = scatter_light_0 + baked_0 * (f0_3 * vec3<f32>(baked_ab_0.x) + vec3<f32>((f90_1 * baked_ab_0.y))) * vec3<f32>(occlusion_0);
        var _S501 : vec3<f32> = diffuse_sum_0 + baked_0;
        spec_0 = ambient_2 + baked_0 * albedo_4 * _S497 * vec3<f32>(occlusion_0);
        scatter_light_0 = _S500;
        diffuse_sum_0 = _S501;
    }
    else
    {
        spec_0 = ambient_2;
    }
    if((_S423.flags_1.w) > 0.5f)
    {
        use_aniso_0 = _S432 == u32(0);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        var grid_light_0 : vec3<f32> = state_4.grid_ambient_0.xyz + state_4.grid_directional_0.xyz * vec3<f32>(max(dot(n_world_0, state_4.grid_direction_0.xyz), 0.0f));
        var grid_ab_0 : vec2<f32> = env_brdf_approx_0(_S447, roughness_3);
        var _S502 : vec3<f32> = scatter_light_0 + grid_light_0 * (f0_3 * vec3<f32>(grid_ab_0.x) + vec3<f32>((f90_1 * grid_ab_0.y))) * vec3<f32>(occlusion_0);
        var _S503 : vec3<f32> = diffuse_sum_0 + grid_light_0;
        spec_0 = spec_0 + grid_light_0 * albedo_4 * _S497 * vec3<f32>(occlusion_0);
        diffuse_sum_0 = _S503;
        scatter_light_0 = _S502;
    }
    if(_S498)
    {
        var _S504 : vec3<f32> = vec3<f32>(translucency_1);
        var _S505 : vec3<f32> = spec_0 * vec3<f32>((1.0f - translucency_1)) + transmit_0 * _S504 * _S497 * vec3<f32>(occlusion_0) * diffuse_sum_0 * back_share_0;
        if(_S415)
        {
            var scatter_table_0 : vec2<f32> = env_brdf_approx_0(_S447, roughness_3);
            scatter_light_1 = scatter_light_1 + translucency_tint_0 * _S504 * single_scatter_0 * (env_irradiance_0(n_world_0) + diffuse_sum_0 * volume_attenuation_0 * (_S430 - single_scatter_0)) * (_S430 - (diel_f0_0 * vec3<f32>(scatter_table_0.x) + vec3<f32>((f90_1 * scatter_table_0.y))));
        }
        spec_0 = _S505;
    }
    if(_S415)
    {
        return vec4<f32>(scatter_light_1, - _S413.eye_0.z);
    }
    if(coat_1 > 0.0f)
    {
        var coat_direction_0 : vec3<f32> = to_world_0(reflect(_S495, n_coat_0));
        if((ibl_mode_0()) > 0.5f)
        {
            sheen_sum_0 = env_radiance_0(coat_direction_0, coat_roughness_0);
        }
        else
        {
            sheen_sum_0 = mix(env_color_0(coat_direction_0), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((coat_roughness_0 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
        }
        var coat_f_0 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_0, 0.0f, 1.0f), 5.0f);
        var _S506 : vec3<f32> = vec3<f32>((1.0f - coat_1 * coat_f_0));
        var _S507 : vec3<f32> = scatter_light_0 * _S506 + sheen_sum_0 * vec3<f32>(coat_f_0) * vec3<f32>(coat_1);
        spec_0 = spec_0 * _S506;
        scatter_light_0 = _S507;
    }
    g_colour_0 = albedo_4 * _S497;
    g_normal_0 = encode_normal_octahedral_0(n_3);
    if(mirror_slot_0 > u32(0))
    {
        footprint_1 = 5.0f;
    }
    else
    {
        footprint_1 = 1.0f;
    }
    g_surface_0 = vec4<f32>(roughness_3, metallic_2, footprint_1 / 255.0f, clamp(dot(albedo_4, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f)), 0.0f, 1.0f));
    var _S508 : vec3<f32> = vec3<f32>(exposure_0);
    g_diffuse_0 = spec_0 * _S508;
    g_specular_0 = scatter_light_0 * _S508;
    g_weight_0 = kd_0;
    var diffuse_term_0 : vec3<f32> = spec_0 + diffuse_sum_1;
    var specular_term_0 : vec3<f32> = scatter_light_0 + specular_sum_0;
    if((any((sheen_colour_0 != _S431))))
    {
        var sr_1 : f32 = clamp(sheen_roughness_2, 0.0f, 1.0f);
        if((ibl_mode_0()) > 1.5f)
        {
            shadow_1 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S447, sr_1)), (0.0f))).z;
        }
        else
        {
            shadow_1 = mix(0.03999999910593033f, 0.72000002861022949f, sr_1) * (1.0f - 0.40000000596046448f * _S447);
        }
        var _S509 : vec3<f32> = vec3<f32>((1.0f - max(max(sheen_colour_0.x, sheen_colour_0.y), sheen_colour_0.z) * shadow_1));
        var _S510 : vec3<f32> = specular_term_0 * _S509 + sheen_sum_1 + sheen_colour_0 * env_radiance_0(to_world_0(reflect(_S495, n_3)), sr_1) * vec3<f32>(shadow_1) * vec3<f32>(occlusion_0);
        sheen_sum_0 = diffuse_term_0 * _S509;
        diffuse_2 = _S510;
    }
    else
    {
        sheen_sum_0 = diffuse_term_0;
        diffuse_2 = specular_term_0;
    }
    var _S511 : f32 = transmission_texel_0.x;
    var transmission_0 : f32 = mapping_0.glass_0.x * _S511;
    if(transmission_0 > 0.0f)
    {
        sheen_sum_0 = mix(sheen_sum_0, transmitted_light_0(n_3, v_1, _S413.eye_0, albedo_4, roughness_3, f0_3, f90_1, _S447, thickness_texel_0.y), vec3<f32>(transmission_0));
    }
    var emitted_0 : vec3<f32> = object_0.emissive_0.xyz * glow_0;
    if(baked_light_0)
    {
        use_aniso_0 = _S436;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        spec_1 = emitted_0 + albedo_4 * _S413.color_5.xyz;
    }
    else
    {
        spec_1 = emitted_0;
    }
    var color_43 : vec3<f32> = sheen_sum_0 + diffuse_2 + spec_1;
    if(volume_scatter_0)
    {
        color_41 = color_43 + subsurface_light_0(multiscatter_3, translucency_tint_0, _S413.eye_0, mapping_0.scatter_0.w) * _S497 * vec3<f32>((1.0f - coat_1 * (0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_0, 0.0f, 1.0f), 5.0f)))) * vec3<f32>((1.0f - iridescence_1)) * vec3<f32>((1.0f - mapping_0.glass_0.x * _S511));
    }
    else
    {
        color_41 = color_43;
    }
    return vec4<f32>(finish_0(color_41 * _S508, true, eye_distance_2, draw_linear_1), alpha_4);
}

@fragment
fn fragment_main( _S512 : pixelInput_5, @builtin(front_facing) front_0 : bool, @invariant @builtin(position) clip_18 : vec4<f32>) -> pixelOutput_5
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S513 : array<f32, i32(4)>;
    _S2(&(_S513));
    zone_share_0 = _S513;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S514 : VertexOutput_0 = VertexOutput_0( clip_18, _S512.eye_14, _S512.normal_36, _S512.uv_34, _S512.color_40, _S512.tangent_17, _S512.uv1_17, _S512.instance_22, _S512.uv3_15, _S512.local_8, _S512.fog_depth_15, _S512.surface_3, _S512.previous_2 );
    var _S515 : vec4<f32> = shade_0(_S514, front_0, false);
    var _S516 : pixelOutput_5 = pixelOutput_5( _S515 );
    return _S516;
}

struct pixelOutput_6
{
    @location(0) output_15 : vec4<f32>,
};

struct pixelInput_6
{
    @location(0) eye_15 : vec3<f32>,
    @location(1) normal_37 : vec3<f32>,
    @location(2) uv_35 : vec2<f32>,
    @location(3) color_44 : vec4<f32>,
    @location(4) tangent_18 : vec4<f32>,
    @location(5) uv1_18 : vec2<f32>,
    @interpolate(flat) @location(6) instance_23 : u32,
    @location(7) uv3_16 : vec4<f32>,
    @location(8) local_9 : vec3<f32>,
    @location(9) fog_depth_16 : f32,
    @location(10) surface_4 : vec2<f32>,
    @location(11) previous_3 : vec4<f32>,
};

fn map_texel_1( _S517 : u32,  _S518 : u32,  _S519 : texture_2d<f32>,  _S520 : sampler,  _S521 : vec2<f32>,  _S522 : f32) -> vec4<f32>
{
    return (textureSampleBias((_S519), (_S520), (_S521), (_S522)));
}

fn local_frame_1( _S523 : vec3<f32>,  _S524 : vec3<f32>,  _S525 : u32) -> LocalFrame_0
{
    var _S526 : mat4x4<f32> = mat4x4<f32>(instances_0[_S525].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S525].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S525].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S525].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S525].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S525].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S525].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S525].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S525].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S525].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S525].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S525].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S525].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S525].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S525].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S525].model_view_0.data_2[i32(3)][i32(3)]);
    var _S527 : mat3x3<f32> = mat3x3<f32>(_S526[i32(0)].xyz, _S526[i32(1)].xyz, _S526[i32(2)].xyz);
    var result_15 : LocalFrame_0;
    result_15.position_8 = (((_S523 - move_of_0(_S526)) * (inverse3_0(_S527))));
    result_15.normal_11 = (((_S527) * (_S524)));
    result_15.eye_2 = local_eye_1(_S525);
    return result_15;
}

fn layer_coordinate_1( _S528 : u32,  _S529 : vec4<u32>,  _S530 : VertexOutput_0,  _S531 : vec3<f32>,  _S532 : u32) -> vec3<f32>
{
    var _S533 : u32 = _S529.x;
    var coordinate_2 : u32 = (((_S533 >> (u32(2)))) & (u32(7)));
    var raw_2 : vec4<f32>;
    if(coordinate_2 == u32(1))
    {
        var _S534 : u32 = u32(2) * _S528;
        raw_2 = vec4<f32>(tex_gen_make_0((((_S533 >> (u32(6)))) & (u32(15))), mapping_0.layer_parameters_0[_S534], mapping_0.layer_parameters_0[_S534 + u32(1)], local_frame_1(_S530.eye_0, _S530.normal_5, _S532), _S530.eye_0, _S531), 1.0f);
    }
    else
    {
        if(coordinate_2 == u32(2))
        {
            raw_2 = _S530.uv3_2;
        }
        else
        {
            if(coordinate_2 == u32(3))
            {
                raw_2 = vec4<f32>((local_frame_1(_S530.eye_0, _S530.normal_5, _S532).position_8 - mapping_0.layer_box_low_0.xyz) / max(mapping_0.layer_box_size_0.xyz, vec3<f32>(9.99999997475242708e-07f)), 1.0f);
            }
            else
            {
                var _S535 : vec2<f32>;
                if(((((_S533 >> (u32(5)))) & (u32(1)))) == u32(1))
                {
                    _S535 = _S530.uv1_2;
                }
                else
                {
                    _S535 = _S530.uv_4;
                }
                raw_2 = vec4<f32>(_S535, 0.0f, 1.0f);
            }
        }
    }
    var _S536 : u32 = u32(3) * _S528;
    var st_2 : vec3<f32> = vec3<f32>(dot(mapping_0.layer_rows_0[_S536], raw_2), dot(mapping_0.layer_rows_0[_S536 + u32(1)], raw_2), dot(mapping_0.layer_rows_0[_S536 + u32(2)], raw_2));
    var _S537 : f32 = raw_2.w;
    var _S538 : f32;
    if((abs(_S537)) > 9.99999997475242708e-07f)
    {
        _S538 = _S537;
    }
    else
    {
        _S538 = 1.0f;
    }
    return st_2 / vec3<f32>(_S538);
}

fn layer_sample_1( _S539 : u32,  _S540 : vec4<u32>,  _S541 : VertexOutput_0,  _S542 : vec3<f32>,  _S543 : u32) -> vec4<f32>
{
    var kind_6 : u32 = ((_S540.x) & (u32(3)));
    if(kind_6 == u32(2))
    {
        return layer_texture_cube_0(_S539, to_world_0(reflect(normalize(_S541.eye_0), _S542)));
    }
    if(kind_6 == u32(3))
    {
        return layer_texture_volume_0(_S539, layer_coordinate_1(_S539, _S540, _S541, _S542, _S543));
    }
    return layer_texture_2d_0(_S539, layer_coordinate_1(_S539, _S540, _S541, _S542, _S543).xy);
}

fn texture_layered_1( _S544 : vec3<f32>,  _S545 : f32,  _S546 : vec3<f32>,  _S547 : bool,  _S548 : vec3<f32>,  _S549 : VertexOutput_0,  _S550 : u32) -> vec4<f32>
{
    var start_2 : vec4<f32> = vec4<f32>(_S544, _S545);
    var factor_3 : vec4<f32> = mapping_0.layer_factor_0;
    var factor_4 : vec4<f32>;
    if(_S547)
    {
        factor_4 = vec4<f32>(srgb_to_linear_0(factor_3.xyz), factor_3.w);
    }
    else
    {
        factor_4 = factor_3;
    }
    var _S551 : u32 = min(mapping_0.layer_count_0.x, u32(4));
    var current_1 : vec4<f32> = start_2;
    var i_15 : u32 = u32(0);
    for(;;)
    {
        if(i_15 < _S551)
        {
        }
        else
        {
            break;
        }
        var info_2 : vec4<u32> = mapping_0.layer_info_0[i_15];
        var _S552 : u32 = mapping_0.layer_info_0[i_15].z;
        var source_1 : u32 = (_S552 & (u32(3)));
        var arg1_2 : vec4<f32>;
        if(source_1 == u32(1))
        {
            arg1_2 = start_2;
        }
        else
        {
            if(source_1 == u32(2))
            {
                arg1_2 = vec4<f32>(_S546, _S545);
            }
            else
            {
                if(source_1 == u32(3))
                {
                    arg1_2 = factor_4;
                }
                else
                {
                    if((((info_2.x) & (u32(3)))) == u32(0))
                    {
                        i_15 = i_15 + u32(1);
                        continue;
                    }
                    arg1_2 = layer_sample_1(i_15, info_2, _S549, _S548, _S550);
                    if(_S547)
                    {
                        arg1_2 = vec4<f32>(srgb_to_linear_0(arg1_2.xyz), arg1_2.w);
                    }
                }
            }
        }
        var function_code_1 : u32 = (((_S552 >> (u32(2)))) & (u32(3)));
        if(function_code_1 == u32(1))
        {
            arg1_2 = vec4<f32>(1.0f) - arg1_2;
        }
        else
        {
            if(function_code_1 == u32(2))
            {
                arg1_2[i32(3)] = current_1.w;
            }
        }
        var _S553 : u32 = info_2.y;
        current_1 = clamp(vec4<f32>(layer_operation_0((_S553 & (u32(31))), arg1_2, current_1, start_2, factor_4).xyz, layer_operation_0((((_S553 >> (u32(5)))) & (u32(31))), arg1_2, current_1, start_2, factor_4).w), vec4<f32>(0.0f), vec4<f32>(1.0f));
        i_15 = i_15 + u32(1);
    }
    return current_1;
}

fn transmitted_light_1( _S554 : vec3<f32>,  _S555 : vec3<f32>,  _S556 : vec3<f32>,  _S557 : vec3<f32>,  _S558 : f32,  _S559 : vec3<f32>,  _S560 : f32,  _S561 : f32,  _S562 : f32,  _S563 : u32) -> vec3<f32>
{
    var ior_2 : f32 = mapping_0.glass_0.y;
    var thickness_2 : f32 = mapping_0.glass_0.z * _S562 * mean_scale_0(mat4x4<f32>(instances_0[_S563].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S563].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S563].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S563].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S563].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S563].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S563].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S563].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S563].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S563].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S563].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S563].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S563].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S563].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S563].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S563].model_view_0.data_2[i32(3)][i32(3)]));
    var _S564 : vec3<f32> = vec3<f32>(1.0f);
    var absorption_1 : vec3<f32>;
    if((mapping_0.attenuation_0.w) > 0.0f)
    {
        absorption_1 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S564)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>(thickness_2));
    }
    else
    {
        absorption_1 = _S564;
    }
    var width_3 : u32;
    var height_5 : u32;
    var levels_1 : u32;
    {var dim = textureDimensions((backdrop_map_0), (u32(0)));((width_3)) = dim.x;((height_5)) = dim.y;((levels_1)) = textureNumLevels((backdrop_map_0));};
    var mip_2 : f32 = _S558 * clamp(ior_2 * 2.0f - 2.0f, 0.0f, 1.0f) * f32(levels_1 - u32(1));
    var behind_1 : vec3<f32>;
    var dispersion_1 : f32 = mapping_0.glass_0.w;
    if(dispersion_1 > 0.0f)
    {
        var half_spread_1 : f32 = (ior_2 - 1.0f) * 0.02500000037252903f * dispersion_1;
        var _S565 : vec3<f32> = vec3<f32>(ior_2 - half_spread_1, ior_2, ior_2 + half_spread_1);
        var c_7 : i32 = i32(0);
        for(;;)
        {
            if(c_7 < i32(3))
            {
            }
            else
            {
                break;
            }
            behind_1[c_7] = backdrop_at_0(_S556 + refract((vec3<f32>(0) - (_S555)), _S554, 1.0f / max(_S565[c_7], 1.00010001659393311f)) * vec3<f32>(max(thickness_2, 0.00100000004749745f)), mip_2)[c_7];
            c_7 = c_7 + i32(1);
        }
    }
    else
    {
        behind_1 = backdrop_at_0(_S556 + refract((vec3<f32>(0) - (_S555)), _S554, 1.0f / max(ior_2, 1.00010001659393311f)) * vec3<f32>(max(thickness_2, 0.00100000004749745f)), mip_2);
    }
    var table_1 : vec2<f32> = env_brdf_approx_0(_S561, _S558);
    return behind_1 * _S557 * absorption_1 * (_S564 - (_S559 * vec3<f32>(table_1.x) + vec3<f32>((_S560 * table_1.y))));
}

fn shade_1( _S566 : VertexOutput_0,  _S567 : bool,  _S568 : u32,  _S569 : bool) -> vec4<f32>
{
    var diffuse_sum_2 : vec3<f32>;
    var scatter_light_2 : vec3<f32>;
    var kd_2 : vec3<f32>;
    var spec_3 : vec3<f32>;
    var sheen_sum_2 : vec3<f32>;
    var spec_4 : vec3<f32>;
    var reflect_n_1 : vec3<f32>;
    if(_S567)
    {
        reflect_n_1 = normalize(_S566.normal_5);
    }
    else
    {
        reflect_n_1 = (vec3<f32>(0) - (normalize(_S566.normal_5)));
    }
    var exposure_1 : f32 = frame_0.display_0.x;
    var _S570 : vec4<f32> = instances_0[_S568].params_0;
    var maps_1 : u32 = u32(instances_0[_S568].params_0.z + 0.5f);
    var flags_5 : u32 = u32(mapping_0.x3d_1.x + 0.5f);
    var phong_1 : bool = ((flags_5 & (u32(128)))) != u32(0);
    var baked_light_1 : bool = ((flags_5 & (u32(64)))) != u32(0);
    var document_1 : bool = (frame_0.ambient_0.w) > 0.5f;
    var _S571 : vec4<f32> = instances_0[_S568].flags_0;
    var unlit_1 : bool = (instances_0[_S568].flags_0.x) > 0.5f;
    var _S572 : vec4<f32> = instances_0[_S568].scope_0;
    var lights_off_3 : u32 = u32(instances_0[_S568].scope_0.x + 0.5f);
    environment_scoped_out_0 = (instances_0[_S568].scope_0.z) > 0.5f;
    var _S573 : vec4<f32> = vec4<f32>(0.0f);
    var _S574 : array<vec4<f32>, i32(8)> = array<vec4<f32>, i32(8)>(_S573, _S573, _S573, _S573, _S573, _S573, _S573, _S573);
    var _S575 : DrawState_0 = DrawState_x24init_0(_S573, _S573, _S573, _S573, _S573, _S574, _S573, _S573, _S573);
    var state_5 : DrawState_0;
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S576 : DrawState_std430_0 = draw_states_0[u32(_S572.y + 0.5f)];
        state_5.fog_1 = _S576.fog_1;
        state_5.flags_1 = _S576.flags_1;
        state_5.grid_ambient_0 = _S576.grid_ambient_0;
        state_5.grid_directional_0 = _S576.grid_directional_0;
        state_5.grid_direction_0 = _S576.grid_direction_0;
        state_5.planes_0 = _S576.planes_0;
        state_5.wave0_0 = _S576.wave0_0;
        state_5.wave1_0 = _S576.wave1_0;
        state_5.card_0 = _S576.card_0;
    }
    else
    {
        state_5 = _S575;
    }
    var plane_count_2 : u32;
    if(((FEATURES_0 & (u32(2)))) != u32(0))
    {
        plane_count_2 = u32(state_5.flags_1.z + 0.5f);
    }
    else
    {
        plane_count_2 = u32(0);
    }
    clip_by_planes_0(state_5, plane_count_2, _S566.local_0);
    if(((FEATURES_0 & (u32(8)))) != u32(0))
    {
        mirror_slot_0 = u32(state_5.grid_ambient_0.w + 0.5f);
    }
    if(((FEATURES_0 & (u32(4)))) != u32(0))
    {
        zone_slot_0 = u32(state_5.grid_direction_0.w + 0.5f);
    }
    if(zone_slot_0 > u32(0))
    {
        zone_shares_0((((vec4<f32>(_S566.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, (ibl_mode_0()) > 1.5f);
    }
    var _S577 : DrawState_0 = state_5;
    local_fog_mode_0 = state_5.flags_1.x;
    local_fog_0 = state_5.fog_1;
    has_fog_depth_0 = (state_5.flags_1.y) > 0.5f;
    vertex_fog_depth_0 = _S566.fog_depth_2;
    var _S578 : bool = (frame_0.display_0.z) > 0.5f;
    var draw_linear_2 : bool;
    if(phong_1)
    {
        draw_linear_2 = true;
    }
    else
    {
        draw_linear_2 = ((flags_5 & (u32(1024)))) != u32(0);
    }
    if(draw_linear_2)
    {
        draw_linear_2 = true;
    }
    else
    {
        if(unlit_1)
        {
            draw_linear_2 = document_1;
        }
        else
        {
            draw_linear_2 = false;
        }
    }
    if(draw_linear_2)
    {
        draw_linear_2 = (frame_0.x3d_0.y) > 0.5f;
    }
    else
    {
        draw_linear_2 = _S578;
    }
    var face_normal_1 : vec3<f32> = normalize(cross(dpdy(_S566.eye_0), dpdx(_S566.eye_0)));
    var footprint_2 : f32;
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        footprint_2 = length((fwidth((_S566.surface_0))));
    }
    else
    {
        footprint_2 = 0.0f;
    }
    var _S579 : vec4<f32> = vec4<f32>(1.0f);
    var _S580 : bool = ((maps_1 & (u32(1)))) != u32(0);
    var base_texel_1 : vec4<f32>;
    if(_S580)
    {
        base_texel_1 = map_texel_1(u32(0), _S568, base_texture_0, base_sampler_0, uv_for_0(u32(0), _S566.uv_4, _S566.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        base_texel_1 = _S579;
    }
    var _S581 : bool = ((maps_1 & (u32(2)))) != u32(0);
    var mr_texel_1 : vec4<f32>;
    if(_S581)
    {
        mr_texel_1 = map_texel_1(u32(1), _S568, metallic_roughness_texture_0, metallic_roughness_sampler_0, uv_for_0(u32(1), _S566.uv_4, _S566.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        mr_texel_1 = _S579;
    }
    const _S582 : vec3<f32> = vec3<f32>(0.5f, 0.5f, 1.0f);
    var _S583 : bool = ((maps_1 & (u32(4)))) != u32(0);
    var normal_texel_1 : vec3<f32>;
    if(_S583)
    {
        normal_texel_1 = map_texel_1(u32(2), _S568, normal_texture_0, normal_sampler_0, uv_for_0(u32(2), _S566.uv_4, _S566.uv1_2), frame_0.target_size_0.z).xyz;
    }
    else
    {
        normal_texel_1 = _S582;
    }
    var occlusion_1 : f32;
    if(((maps_1 & (u32(8)))) != u32(0))
    {
        occlusion_1 = 1.0f + _S571.y * (map_texel_1(u32(3), _S568, occlusion_texture_0, occlusion_sampler_0, uv_for_0(u32(3), _S566.uv_4, _S566.uv1_2), frame_0.target_size_0.z).x - 1.0f);
    }
    else
    {
        occlusion_1 = 1.0f;
    }
    var use_aniso_1 : bool;
    if(baked_light_1)
    {
        use_aniso_1 = (_S570.w) > 0.5f;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        occlusion_1 = occlusion_1 * _S566.color_5.w;
    }
    var _S584 : vec3<f32> = vec3<f32>(1.0f);
    var glow_2 : vec3<f32>;
    if(((maps_1 & (u32(16)))) != u32(0))
    {
        var glow_3 : vec3<f32> = map_texel_1(u32(4), _S568, emissive_texture_0, emissive_sampler_0, uv_for_0(u32(4), _S566.uv_4, _S566.uv1_2), frame_0.target_size_0.z).xyz;
        if(draw_linear_2)
        {
            glow_2 = srgb_to_linear_0(glow_3);
        }
        else
        {
            glow_2 = glow_3;
        }
    }
    else
    {
        glow_2 = _S584;
    }
    var _S585 : vec3<f32> = vec3<f32>(0.0f);
    var _S586 : u32 = (maps_1 & (u32(32)));
    var _S587 : bool = _S586 != u32(0);
    var light_texel_2 : vec3<f32>;
    var baked_1 : vec3<f32>;
    if(_S587)
    {
        var light_texel_3 : vec3<f32> = map_texel_1(u32(5), _S568, light_texture_0, light_sampler_0, uv_for_0(u32(5), _S566.uv_4, _S566.uv1_2), frame_0.target_size_0.z).xyz;
        var _S588 : vec3<f32> = light_texel_3 * vec3<f32>(instances_0[_S568].emissive_0.w);
        light_texel_2 = light_texel_3;
        baked_1 = _S588;
    }
    else
    {
        light_texel_2 = _S585;
        baked_1 = _S585;
    }
    var transmission_texel_1 : vec4<f32> = ext_texel_0(u32(0), _S566.uv_4, _S566.uv1_2);
    var iridescence_thickness_texel_1 : vec4<f32> = ext_texel_0(u32(1), _S566.uv_4, _S566.uv1_2);
    var clearcoat_texel_1 : vec4<f32> = ext_texel_0(u32(2), _S566.uv_4, _S566.uv1_2);
    var clearcoat_roughness_texel_1 : vec4<f32> = ext_texel_0(u32(3), _S566.uv_4, _S566.uv1_2);
    var thickness_texel_1 : vec4<f32> = ext_texel_0(u32(4), _S566.uv_4, _S566.uv1_2);
    var anisotropy_texel_1 : vec4<f32> = ext_texel_0(u32(5), _S566.uv_4, _S566.uv1_2);
    var specular_texel_1 : vec4<f32> = ext_texel_0(u32(6), _S566.uv_4, _S566.uv1_2);
    var specular_color_texel_1 : vec4<f32> = ext_texel_0(u32(7), _S566.uv_4, _S566.uv1_2);
    var sheen_color_texel_1 : vec4<f32> = ext_texel_0(u32(8), _S566.uv_4, _S566.uv1_2);
    var sheen_roughness_texel_1 : vec4<f32> = ext_texel_0(u32(9), _S566.uv_4, _S566.uv1_2);
    var iridescence_texel_1 : vec4<f32> = ext_texel_0(u32(10), _S566.uv_4, _S566.uv1_2);
    var clearcoat_normal_texel_1 : vec4<f32> = ext_texel_0(u32(11), _S566.uv_4, _S566.uv1_2);
    var translucency_color_texel_1 : vec4<f32> = ext_texel_0(u32(12), _S566.uv_4, _S566.uv1_2);
    var translucency_texel_1 : vec4<f32> = ext_texel_0(u32(13), _S566.uv_4, _S566.uv1_2);
    var retroreflection_texel_1 : vec4<f32> = ext_texel_0(u32(14), _S566.uv_4, _S566.uv1_2);
    var multiscatter_texel_1 : vec4<f32> = ext_texel_0(u32(16), _S566.uv_4, _S566.uv1_2);
    var albedo_5 : vec3<f32> = instances_0[_S568].base_color_0.xyz;
    var alpha_5 : f32 = instances_0[_S568].base_color_0.w;
    var albedo_6 : vec3<f32>;
    var alpha_6 : f32;
    if(_S580)
    {
        var rgb_1 : vec3<f32> = base_texel_1.xyz;
        if(draw_linear_2)
        {
            albedo_6 = srgb_to_linear_0(rgb_1);
        }
        else
        {
            albedo_6 = rgb_1;
        }
        var _S589 : f32 = alpha_5 * base_texel_1.w;
        albedo_6 = albedo_5 * albedo_6;
        alpha_6 = _S589;
    }
    else
    {
        albedo_6 = albedo_5;
        alpha_6 = alpha_5;
    }
    var _S590 : bool = (_S570.w) > 0.5f;
    if(_S590)
    {
        if(!baked_light_1)
        {
            albedo_6 = albedo_6 * _S566.color_5.xyz;
        }
        alpha_6 = alpha_6 * _S566.color_5.w;
    }
    var layered_1 : bool = (mapping_0.layer_count_0.x) > u32(0);
    var facing_1 : vec3<f32>;
    if(_S567)
    {
        facing_1 = normalize(_S566.normal_5);
    }
    else
    {
        facing_1 = (vec3<f32>(0) - (normalize(_S566.normal_5)));
    }
    var eye_facing_1 : vec3<f32>;
    if((frame_0.x3d_0.x) > 0.5f)
    {
        eye_facing_1 = face_normal_1;
    }
    else
    {
        eye_facing_1 = facing_1;
    }
    var n_5 : vec3<f32>;
    var n_6 : vec3<f32>;
    var alpha_7 : f32;
    if(layered_1)
    {
        if(phong_1)
        {
            if(_S590)
            {
                n_5 = _S566.color_5.xyz;
            }
            else
            {
                n_5 = albedo_5;
            }
            n_6 = mapping_0.specular_0.xyz;
        }
        else
        {
            n_5 = albedo_6;
            n_6 = _S584;
        }
        var _S591 : vec4<f32> = texture_layered_1(n_5, alpha_6, n_6, draw_linear_2, eye_facing_1, _S566, _S568);
        var _S592 : f32 = _S591.w;
        albedo_6 = _S591.xyz;
        alpha_7 = _S592;
    }
    else
    {
        alpha_7 = alpha_6;
    }
    var projected_1 : vec3<f32> = projected_color_0(_S566.eye_0, eye_facing_1, lights_off_3);
    var _S593 : bool = !phong_1;
    if(_S593)
    {
        if(draw_linear_2)
        {
            facing_1 = srgb_to_linear_0(projected_1);
        }
        else
        {
            facing_1 = projected_1;
        }
        albedo_6 = albedo_6 * facing_1;
    }
    var hatch_style_1 : u32 = u32(mapping_0.hatch_0.w + 0.5f);
    if(hatch_style_1 > u32(0))
    {
        use_aniso_1 = on_hatch_0(hatch_style_1, _S566.clip_0.xy);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        return vec4<f32>(mapping_0.hatch_0.xyz, 1.0f);
    }
    if((mapping_0.layers_0.z) != u32(0))
    {
        discard;
    }
    if(alpha_7 < (_S571.w))
    {
        discard;
    }
    var eye_distance_3 : f32 = length(_S566.eye_0);
    if(unlit_1)
    {
        if(document_1)
        {
            reflect_n_1 = albedo_6 * vec3<f32>(exposure_1);
        }
        else
        {
            reflect_n_1 = albedo_6;
        }
        return vec4<f32>(finish_0(reflect_n_1, document_1, eye_distance_3, draw_linear_2), alpha_7);
    }
    var _S594 : vec3<f32> = _S566.normal_5;
    if((dot(_S594, _S594)) > 9.999999960041972e-13f)
    {
        n_5 = normalize(_S566.normal_5);
    }
    else
    {
        n_5 = face_normal_1;
    }
    if(!_S567)
    {
        n_5 = (vec3<f32>(0) - (n_5));
    }
    if((frame_0.x3d_0.x) > 0.5f)
    {
        n_5 = face_normal_1;
    }
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var ripple_1 : vec2<f32> = wave_ripple_0(_S566.surface_0, footprint_2, state_5.wave0_0, state_5.wave1_0);
        var _S595 : f32 = ripple_1.x;
        if(_S595 != 0.0f)
        {
            use_aniso_1 = true;
        }
        else
        {
            use_aniso_1 = (ripple_1.y) != 0.0f;
        }
        if(use_aniso_1)
        {
            var _S596 : mat4x4<f32> = mat4x4<f32>(instances_0[_S568].normal_matrix_0.data_2[i32(0)][i32(0)], instances_0[_S568].normal_matrix_0.data_2[i32(1)][i32(0)], instances_0[_S568].normal_matrix_0.data_2[i32(2)][i32(0)], instances_0[_S568].normal_matrix_0.data_2[i32(3)][i32(0)], instances_0[_S568].normal_matrix_0.data_2[i32(0)][i32(1)], instances_0[_S568].normal_matrix_0.data_2[i32(1)][i32(1)], instances_0[_S568].normal_matrix_0.data_2[i32(2)][i32(1)], instances_0[_S568].normal_matrix_0.data_2[i32(3)][i32(1)], instances_0[_S568].normal_matrix_0.data_2[i32(0)][i32(2)], instances_0[_S568].normal_matrix_0.data_2[i32(1)][i32(2)], instances_0[_S568].normal_matrix_0.data_2[i32(2)][i32(2)], instances_0[_S568].normal_matrix_0.data_2[i32(3)][i32(2)], instances_0[_S568].normal_matrix_0.data_2[i32(0)][i32(3)], instances_0[_S568].normal_matrix_0.data_2[i32(1)][i32(3)], instances_0[_S568].normal_matrix_0.data_2[i32(2)][i32(3)], instances_0[_S568].normal_matrix_0.data_2[i32(3)][i32(3)]);
            n_5 = normalize(n_5 - vec3<f32>(_S595) * (((vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f)) * (_S596))).xyz - vec3<f32>(ripple_1.y) * (((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (_S596))).xyz);
        }
    }
    var handedness_2 : f32 = _S566.tangent_2.w;
    var handedness_3 : f32;
    if(handedness_2 == 0.0f)
    {
        handedness_3 = 1.0f;
    }
    else
    {
        handedness_3 = handedness_2;
    }
    var _S597 : vec3<f32> = _S566.tangent_2.xyz;
    var has_tangent_1 : bool = (length(_S597)) > 0.0f;
    var tangent_across_1 : vec3<f32> = _S597 - n_5 * vec3<f32>(dot(n_5, _S597));
    if(_S583)
    {
        use_aniso_1 = has_tangent_1;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        use_aniso_1 = (dot(tangent_across_1, tangent_across_1)) > 9.999999960041972e-13f;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        var t_4 : vec3<f32> = normalize(tangent_across_1);
        var tangent_normal_1 : vec3<f32> = normal_texel_1 * vec3<f32>(2.0f) - _S584;
        var mapped_1 : vec3<f32> = (((mat3x3<f32>(t_4, cross(n_5, t_4) * vec3<f32>(handedness_3), n_5)) * (vec3<f32>(tangent_normal_1.xy * vec2<f32>(_S571.z), tangent_normal_1.z))));
        if((dot(mapped_1, mapped_1)) > 9.999999960041972e-13f)
        {
            n_6 = normalize(mapped_1);
        }
        else
        {
            n_6 = n_5;
        }
    }
    else
    {
        n_6 = n_5;
    }
    if((ext_layer_0(u32(11))) >= i32(0))
    {
        use_aniso_1 = has_tangent_1;
    }
    else
    {
        use_aniso_1 = false;
    }
    var n_coat_1 : vec3<f32>;
    if(use_aniso_1)
    {
        var tc_1 : vec3<f32> = normalize(tangent_across_1);
        var coat_normal_1 : vec3<f32> = clearcoat_normal_texel_1.xyz * vec3<f32>(2.0f) - _S584;
        n_coat_1 = normalize((((mat3x3<f32>(tc_1, cross(n_5, tc_1) * vec3<f32>(handedness_3), n_5)) * (vec3<f32>(coat_normal_1.xy * vec2<f32>(mapping_0.coat_0.z), coat_normal_1.z)))));
    }
    else
    {
        n_coat_1 = n_5;
    }
    var metallic_3 : f32 = _S570.x;
    var roughness_factor_2 : f32 = _S570.y;
    var specular_glossiness_1 : bool = ((flags_5 & (u32(512)))) != u32(0);
    var roughness_factor_3 : f32;
    var metallic_4 : f32;
    if(specular_glossiness_1)
    {
        roughness_factor_3 = 1.0f - roughness_factor_2 * specular_color_texel_1.w;
        metallic_4 = 0.0f;
    }
    else
    {
        if(_S581)
        {
            var _S598 : f32 = metallic_3 * mr_texel_1.z;
            roughness_factor_3 = roughness_factor_2 * mr_texel_1.y;
            metallic_4 = _S598;
        }
        else
        {
            roughness_factor_3 = roughness_factor_2;
            metallic_4 = metallic_3;
        }
    }
    var _S599 : WetSurface_0 = WetSurface_x24init_0(_S585, 0.0f, _S585, 0.0f, _S585, 0.0f);
    if(WEATHER_0 != u32(0))
    {
        use_aniso_1 = _S593;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        use_aniso_1 = (frame_0.weather_0[i32(1)].w) > 0.5f;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        use_aniso_1 = mirror_slot_0 == u32(0);
    }
    else
    {
        use_aniso_1 = false;
    }
    var wet_film_normal_1 : vec3<f32>;
    var wet_2 : WetSurface_0;
    if(use_aniso_1)
    {
        var wet_3 : WetSurface_0 = wet_surface_0(frame_0.weather_0[i32(0)], frame_0.weather_0[i32(1)], (((vec4<f32>(_S566.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, to_world_0(face_normal_1), to_world_0(n_6), albedo_6, roughness_factor_3, metallic_4, ((flags_5 & (u32(2048)))) != u32(0));
        var _S600 : vec3<f32> = world_to_eye_0(wet_3.film_normal_0);
        n_5 = world_to_eye_0(wet_3.normal_29);
        albedo_6 = wet_3.albedo_0;
        roughness_factor_3 = wet_3.roughness_0;
        wet_2 = wet_3;
        wet_film_normal_1 = _S600;
    }
    else
    {
        n_5 = n_6;
        wet_2 = _S599;
        wet_film_normal_1 = n_coat_1;
    }
    var v_2 : vec3<f32> = normalize((vec3<f32>(0) - (_S566.eye_0)));
    var _S601 : f32 = max(dot(n_5, v_2), 0.00009999999747379f);
    if(mirror_slot_0 > u32(0))
    {
        use_aniso_1 = (mirror_states_0[mirror_slot_0].flags_2.x) > 0.5f;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        return vec4<f32>(finish_0(planar_reflected_0(_S566.eye_0, env_radiance_0(to_world_0(reflect((vec3<f32>(0) - (v_2)), n_5)), 0.0f), n_5, 0.0f) * vec3<f32>(exposure_1), true, eye_distance_3, draw_linear_2), alpha_7);
    }
    var _S602 : f32 = max(dot(n_coat_1, v_2), 0.00009999999747379f);
    var untextured_1 : vec3<f32>;
    var main_texture_2 : vec3<f32>;
    var ambient_material_3 : vec3<f32>;
    var specular_texel_colour_2 : vec3<f32>;
    var lit_4 : vec3<f32>;
    var diffuse_5 : vec3<f32>;
    var color_45 : vec3<f32>;
    var k_6 : u32;
    var shininess_3 : f32;
    var shadow_2 : f32;
    if(phong_1)
    {
        if(_S590)
        {
            untextured_1 = _S566.color_5.xyz;
        }
        else
        {
            untextured_1 = albedo_5;
        }
        if(_S580)
        {
            var main_texture_3 : vec3<f32> = base_texel_1.xyz;
            if(draw_linear_2)
            {
                main_texture_2 = srgb_to_linear_0(main_texture_3);
            }
            else
            {
                main_texture_2 = main_texture_3;
            }
        }
        else
        {
            main_texture_2 = _S584;
        }
        var gouraud_1 : bool = (frame_0.x3d_0.z) > 0.5f;
        if(!gouraud_1)
        {
            if(layered_1)
            {
                diffuse_5 = albedo_6;
            }
            else
            {
                diffuse_5 = untextured_1 * main_texture_2;
            }
        }
        else
        {
            diffuse_5 = untextured_1;
        }
        if(draw_linear_2)
        {
            normal_texel_1 = srgb_to_linear_0(projected_1);
        }
        else
        {
            normal_texel_1 = projected_1;
        }
        var diffuse_6 : vec3<f32> = normal_texel_1 * diffuse_5;
        var ambient_material_4 : vec3<f32> = vec3<f32>(mapping_0.x3d_1.y) * diffuse_6;
        if(_S587)
        {
            if(draw_linear_2)
            {
                ambient_material_3 = srgb_to_linear_0(light_texel_2);
            }
            else
            {
                ambient_material_3 = light_texel_2;
            }
            ambient_material_3 = ambient_material_4 * ambient_material_3;
        }
        else
        {
            ambient_material_3 = ambient_material_4;
        }
        var shininess_4 : f32 = mapping_0.x3d_1.z;
        if(_S581)
        {
            shininess_3 = shininess_4 * mr_texel_1.w;
        }
        else
        {
            shininess_3 = shininess_4;
        }
        var specular_texel_colour_3 : vec3<f32> = specular_color_texel_1.xyz;
        if(draw_linear_2)
        {
            specular_texel_colour_2 = srgb_to_linear_0(specular_texel_colour_3);
        }
        else
        {
            specular_texel_colour_2 = specular_texel_colour_3;
        }
        var specular_material_2 : vec3<f32> = mapping_0.specular_0.xyz * specular_texel_colour_2;
        var _S603 : LightWalk_0 = walk_lights_0(_S566.clip_0.xy);
        prepare_shadow_lookup_0();
        lit_4 = _S585;
        k_6 = u32(0);
        for(;;)
        {
            if(k_6 < (_S603.count_1))
            {
            }
            else
            {
                break;
            }
            var i_16 : u32 = walk_index_0(_S603, k_6);
            var light_8 : Light_0 = view_light_0(i_16);
            if(i32(light_8.kind_0.x + 0.5f) == i32(0))
            {
                use_aniso_1 = true;
            }
            else
            {
                use_aniso_1 = scoped_out_0(lights_off_3, i_16);
            }
            if(use_aniso_1)
            {
                k_6 = k_6 + u32(1);
                continue;
            }
            if(shadows_wanted_0())
            {
                shadow_2 = shadow_factor_0(i_16, _S566.eye_0, reflect_n_1);
            }
            else
            {
                shadow_2 = 1.0f;
            }
            lit_4 = lit_4 + phong_light_0(light_8, n_5, v_2, _S566.eye_0, diffuse_6, ambient_material_3, specular_material_2, shininess_3, shadow_2);
            k_6 = k_6 + u32(1);
        }
        var color_46 : vec3<f32> = instances_0[_S568].emissive_0.xyz * glow_2 + vec3<f32>(occlusion_1) * lit_4;
        if(gouraud_1)
        {
            if(layered_1)
            {
                var _S604 : vec4<f32> = texture_layered_1(color_46, alpha_6, specular_material_2, draw_linear_2, eye_facing_1, _S566, _S568);
                var _S605 : f32 = _S604.w;
                color_45 = _S604.xyz;
                alpha_6 = _S605;
            }
            else
            {
                color_45 = color_46 * main_texture_2;
                alpha_6 = alpha_7;
            }
        }
        else
        {
            color_45 = color_46;
            alpha_6 = alpha_7;
        }
        if(document_1)
        {
            reflect_n_1 = color_45 * vec3<f32>(exposure_1);
        }
        else
        {
            reflect_n_1 = color_45;
        }
        return vec4<f32>(finish_0(reflect_n_1, document_1, eye_distance_3, draw_linear_2), alpha_6);
    }
    var roughness_4 : f32 = clamp(roughness_factor_3, 0.03999999910593033f, 1.0f);
    var _S606 : f32 = roughness_4 * roughness_4;
    var anisotropy_2 : f32 = mapping_0.anisotropy_0.z;
    if(anisotropy_2 != 0.0f)
    {
        use_aniso_1 = has_tangent_1;
    }
    else
    {
        use_aniso_1 = false;
    }
    var ab_table_1 : vec2<f32>;
    if(use_aniso_1)
    {
        var direction_11 : vec2<f32> = mapping_0.anisotropy_0.xy;
        if((ext_layer_0(u32(5))) >= i32(0))
        {
            var texel_direction_1 : vec2<f32> = anisotropy_texel_1.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f);
            var _S607 : f32 = direction_11.x;
            var _S608 : f32 = texel_direction_1.x;
            var _S609 : f32 = direction_11.y;
            var _S610 : f32 = texel_direction_1.y;
            var _S611 : f32 = anisotropy_2 * anisotropy_texel_1.z;
            ab_table_1 = vec2<f32>(_S607 * _S608 - _S609 * _S610, _S609 * _S608 + _S607 * _S610);
            shininess_3 = _S611;
        }
        else
        {
            ab_table_1 = direction_11;
            shininess_3 = anisotropy_2;
        }
        var t0_1 : vec3<f32> = normalize(_S597 - n_5 * vec3<f32>(dot(n_5, _S597)));
        var raw_3 : vec3<f32> = vec3<f32>(ab_table_1.x) * t0_1 + vec3<f32>(ab_table_1.y) * (cross(n_5, t0_1) * vec3<f32>(handedness_3));
        if((dot(raw_3, raw_3)) > 9.99999993922529029e-09f)
        {
            use_aniso_1 = (dot(t0_1, t0_1)) > 9.99999993922529029e-09f;
        }
        else
        {
            use_aniso_1 = false;
        }
        if(use_aniso_1)
        {
            var ani_t_1 : vec3<f32> = normalize(raw_3);
            var ani_b_1 : vec3<f32> = normalize(cross(n_5, ani_t_1));
            if(shininess_3 != 0.0f)
            {
                use_aniso_1 = (dot(ani_b_1, ani_b_1)) > 9.99999993922529029e-09f;
            }
            else
            {
                use_aniso_1 = false;
            }
            untextured_1 = ani_t_1;
            main_texture_2 = ani_b_1;
        }
        else
        {
            use_aniso_1 = false;
            untextured_1 = _S585;
            main_texture_2 = _S585;
        }
    }
    else
    {
        use_aniso_1 = false;
        shininess_3 = anisotropy_2;
        untextured_1 = _S585;
        main_texture_2 = _S585;
    }
    var specular_to_linear_1 : vec3<f32> = specular_color_texel_1.xyz;
    var sheen_to_linear_1 : vec3<f32> = sheen_color_texel_1.xyz;
    var translucency_to_linear_1 : vec3<f32> = translucency_color_texel_1.xyz;
    if(draw_linear_2)
    {
        var _S612 : vec3<f32> = srgb_to_linear_0(sheen_to_linear_1);
        var _S613 : vec3<f32> = srgb_to_linear_0(translucency_to_linear_1);
        ambient_material_3 = srgb_to_linear_0(specular_to_linear_1);
        specular_texel_colour_2 = _S612;
        lit_4 = _S613;
    }
    else
    {
        ambient_material_3 = specular_to_linear_1;
        specular_texel_colour_2 = sheen_to_linear_1;
        lit_4 = translucency_to_linear_1;
    }
    var specular_weight_1 : f32 = mapping_0.specular_0.w * specular_texel_1.w;
    var specular_colour_1 : vec3<f32> = mapping_0.specular_0.xyz * ambient_material_3;
    var sheen_colour_1 : vec3<f32> = mapping_0.sheen_0.xyz * specular_texel_colour_2;
    var sheen_roughness_3 : f32 = mapping_0.sheen_0.w * sheen_roughness_texel_1.w;
    var ior_3 : f32 = mapping_0.glass_0.y;
    var ior_root_1 : f32 = (ior_3 - 1.0f) / (ior_3 + 1.0f);
    if(specular_glossiness_1)
    {
        normal_texel_1 = specular_colour_1;
    }
    else
    {
        normal_texel_1 = vec3<f32>((ior_root_1 * ior_root_1)) * specular_colour_1;
    }
    var diel_f0_1 : vec3<f32> = min(normal_texel_1, _S584);
    var f0_4 : vec3<f32> = mix(diel_f0_1, albedo_6, vec3<f32>(metallic_4));
    var f90_2 : f32 = mix(specular_weight_1, 1.0f, metallic_4);
    var iridescence_2 : f32 = mapping_0.iridescence_0.x * iridescence_texel_1.x;
    var f0_5 : vec3<f32>;
    var coat_3 : f32;
    if(iridescence_2 > 0.0f)
    {
        var _S614 : f32 = mapping_0.iridescence_0.w;
        if((ext_layer_0(u32(1))) >= i32(0))
        {
            coat_3 = mix(mapping_0.iridescence_0.z, mapping_0.iridescence_0.w, iridescence_thickness_texel_1.y);
        }
        else
        {
            coat_3 = _S614;
        }
        f0_5 = mix(f0_4, clamp(schlick_to_f0_0(eval_iridescence_0(1.0f, mapping_0.iridescence_0.y, _S601, coat_3, f0_4), _S601), _S585, _S584), vec3<f32>(iridescence_2));
    }
    else
    {
        f0_5 = f0_4;
    }
    var coat_4 : f32 = mapping_0.coat_0.x * clearcoat_texel_1.x;
    var _S615 : f32 = mapping_0.coat_0.y * clearcoat_roughness_texel_1.y;
    var _S616 : WetSurface_0 = wet_2;
    var coat_roughness_1 : f32;
    var nc_dot_v_1 : f32;
    if((wet_2.film_0) > coat_4)
    {
        var _S617 : f32 = mix(0.11999999731779099f, 0.02999999932944775f, wet_2.puddle_0);
        var _S618 : f32 = max(dot(wet_film_normal_1, v_2), 0.00009999999747379f);
        coat_3 = _S616.film_0;
        coat_roughness_1 = _S617;
        n_coat_1 = wet_film_normal_1;
        nc_dot_v_1 = _S618;
    }
    else
    {
        coat_3 = coat_4;
        coat_roughness_1 = _S615;
        nc_dot_v_1 = _S602;
    }
    var retro_1 : f32 = mapping_0.coat_0.w * retroreflection_texel_1.x;
    var translucency_2 : f32 = mapping_0.translucency_0.w * translucency_texel_1.w;
    var translucency_tint_1 : vec3<f32> = mapping_0.translucency_0.xyz * lit_4;
    var transmit_1 : vec3<f32>;
    if((mapping_0.attenuation_0.w) > 0.0f)
    {
        transmit_1 = translucency_tint_1 * mapping_0.attenuation_0.xyz;
    }
    else
    {
        transmit_1 = translucency_tint_1;
    }
    var volume_scatter_1 : bool = ((flags_5 & (u32(256)))) != u32(0);
    var multiscatter_4 : vec3<f32> = mapping_0.scatter_0.xyz;
    var multiscatter_5 : vec3<f32>;
    if((ext_layer_0(u32(16))) >= i32(0))
    {
        if(draw_linear_2)
        {
            normal_texel_1 = srgb_to_linear_0(multiscatter_texel_1.xyz);
        }
        else
        {
            normal_texel_1 = multiscatter_texel_1.xyz;
        }
        multiscatter_5 = multiscatter_4 * normal_texel_1;
    }
    else
    {
        multiscatter_5 = multiscatter_4;
    }
    var back_share_1 : vec3<f32>;
    var single_scatter_2 : vec3<f32>;
    var volume_attenuation_1 : vec3<f32>;
    if(volume_scatter_1)
    {
        var single_scatter_3 : vec3<f32> = multi_to_single_scatter_0(multiscatter_5);
        var _S619 : vec3<f32> = _S584 - single_scatter_3;
        if((mapping_0.attenuation_0.w) > 0.0f)
        {
            back_share_1 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S584)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>((mapping_0.glass_0.z * thickness_texel_1.y * mean_scale_0(mat4x4<f32>(instances_0[_S568].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S568].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S568].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S568].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S568].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S568].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S568].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S568].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S568].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S568].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S568].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S568].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S568].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S568].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S568].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S568].model_view_0.data_2[i32(3)][i32(3)])))));
        }
        else
        {
            back_share_1 = _S584;
        }
        var _S620 : vec3<f32> = back_share_1;
        back_share_1 = _S619;
        single_scatter_2 = single_scatter_3;
        volume_attenuation_1 = _S620;
    }
    else
    {
        back_share_1 = _S584;
        single_scatter_2 = _S585;
        volume_attenuation_1 = _S584;
    }
    var walk_4 : LightWalk_0 = walk_lights_0(_S566.clip_0.xy);
    prepare_shadow_lookup_0();
    var count_6 : u32;
    if(GBUFFER_ONLY_0 != u32(0))
    {
        count_6 = u32(0);
    }
    else
    {
        count_6 = walk_4.count_1;
    }
    var following_3 : LightSlot_0 = light_slot_0(walk_4, u32(0), count_6);
    var _S621 : Light_0 = Light_x24init_0(_S573, _S573, _S573, _S573, _S573, _S573);
    var light_following_2 : Light_0;
    if(following_3.valid_0)
    {
        light_following_2 = view_light_0(following_3.index_14);
    }
    else
    {
        light_following_2 = _S621;
    }
    var following_4 : LightSlot_0 = following_3;
    var diffuse_sum_3 : vec3<f32> = _S585;
    var scatter_light_3 : vec3<f32> = _S585;
    var sheen_sum_3 : vec3<f32> = _S585;
    var specular_sum_1 : vec3<f32> = _S585;
    k_6 = u32(0);
    for(;;)
    {
        if(k_6 < count_6)
        {
        }
        else
        {
            break;
        }
        var _S622 : u32 = k_6 + u32(1);
        var following_5 : LightSlot_0 = light_slot_0(walk_4, _S622, count_6);
        var light_following_3 : Light_0;
        if(following_5.valid_0)
        {
            light_following_3 = view_light_0(following_5.index_14);
        }
        else
        {
            light_following_3 = light_following_2;
        }
        if(!following_4.valid_0)
        {
            following_4 = following_5;
            light_following_2 = light_following_3;
            k_6 = _S622;
            continue;
        }
        var _S623 : LightSlot_0 = following_4;
        var _S624 : LightSlot_0 = following_4;
        var _S625 : LightSlot_0 = following_4;
        var _S626 : Light_0 = light_following_2;
        var _S627 : bool;
        if(i32(light_following_2.kind_0.x + 0.5f) == i32(0))
        {
            _S627 = true;
        }
        else
        {
            _S627 = scoped_out_0(lights_off_3, _S623.index_14);
        }
        if(_S627)
        {
            following_4 = following_5;
            light_following_2 = light_following_3;
            k_6 = _S622;
            continue;
        }
        var l_3 : vec3<f32>;
        var attenuation_10 : f32 = light_attenuation_1(light_following_2, _S566.eye_0, &(l_3));
        var _S628 : f32 = max(dot(n_5, l_3), 0.0f);
        if(attenuation_10 <= 0.0f)
        {
            following_4 = following_5;
            light_following_2 = light_following_3;
            k_6 = _S622;
            continue;
        }
        var _S629 : bool;
        if(shadows_wanted_0())
        {
            if(_S628 > 0.0f)
            {
                _S629 = true;
            }
            else
            {
                _S629 = translucency_2 > 0.0f;
            }
        }
        else
        {
            _S629 = false;
        }
        if(_S629)
        {
            shadow_2 = shadow_factor_0(_S623.index_14, _S566.eye_0, reflect_n_1);
        }
        else
        {
            shadow_2 = 1.0f;
        }
        var radiance_base_1 : vec3<f32> = light_following_2.color_0.xyz * vec3<f32>(_S626.kind_0.y) * vec3<f32>(attenuation_10) * vec3<f32>(shadow_2) * vec3<f32>(_S624.share_1);
        if(translucency_2 > 0.0f)
        {
            var _S630 : vec3<f32> = vec3<f32>(translucency_2);
            var _S631 : vec3<f32> = vec3<f32>(0.31830987334251404f);
            var _S632 : vec3<f32> = vec3<f32>(max(dot((vec3<f32>(0) - (n_5)), l_3), 0.0f));
            var _S633 : vec3<f32> = vec3<f32>(_S625.diffuse_share_0);
            var _S634 : vec3<f32> = diffuse_sum_3 + transmit_1 * _S630 * _S631 * _S632 * radiance_base_1 * back_share_1 * _S633;
            if(_S569)
            {
                diffuse_sum_2 = scatter_light_3 + _S633 * translucency_tint_1 * _S631 * radiance_base_1 * single_scatter_2 * (vec3<f32>(_S628) + _S632 * volume_attenuation_1 * (_S584 - single_scatter_2)) * _S630 * (_S584 - f_schlick_0(max(dot(normalize(l_3 + v_2), v_2), 0.0f), diel_f0_1, f90_2));
            }
            else
            {
                diffuse_sum_2 = scatter_light_3;
            }
            var _S635 : vec3<f32> = diffuse_sum_2;
            diffuse_sum_2 = _S634;
            scatter_light_2 = _S635;
        }
        else
        {
            diffuse_sum_2 = diffuse_sum_3;
            scatter_light_2 = scatter_light_3;
        }
        if(_S628 <= 0.0f)
        {
            diffuse_sum_3 = diffuse_sum_2;
            scatter_light_3 = scatter_light_2;
            following_4 = following_5;
            light_following_2 = light_following_3;
            k_6 = _S622;
            continue;
        }
        var h_5 : vec3<f32> = normalize(l_3 + v_2);
        var _S636 : f32 = max(dot(n_5, h_5), 0.0f);
        var _S637 : f32 = max(dot(h_5, v_2), 0.0f);
        var d_9 : f32;
        var vis_1 : f32;
        var at_22 : f32;
        var ab_3 : f32;
        if(use_aniso_1)
        {
            var _S638 : f32 = max(_S606 * (1.0f + shininess_3), 0.00000999999974738f);
            var _S639 : f32 = max(_S606 * (1.0f - shininess_3), 0.00000999999974738f);
            var _S640 : f32 = v_ggx_anisotropic_0(_S628, _S601, dot(untextured_1, v_2), dot(main_texture_2, v_2), dot(untextured_1, l_3), dot(main_texture_2, l_3), _S638, _S639);
            d_9 = d_ggx_anisotropic_0(_S636, dot(untextured_1, h_5), dot(main_texture_2, h_5), _S638, _S639);
            vis_1 = _S640;
            at_22 = _S638;
            ab_3 = _S639;
        }
        else
        {
            var _S641 : f32 = v_smith_ggx_correlated_0(_S601, _S628, _S606);
            d_9 = d_ggx_0(_S636, _S606);
            vis_1 = _S641;
            at_22 = 0.0f;
            ab_3 = 0.0f;
        }
        var f_5 : vec3<f32> = f_schlick_0(_S637, f0_5, f90_2);
        var spec_5 : vec3<f32> = vec3<f32>((d_9 * vis_1)) * f_5;
        var _S642 : vec3<f32> = vec3<f32>((1.0f - metallic_4));
        var kd_3 : vec3<f32> = (_S584 - f_5) * _S642;
        if(retro_1 > 0.0f)
        {
            var vr_1 : vec3<f32> = reflect((vec3<f32>(0) - (v_2)), n_5);
            var hr_1 : vec3<f32> = normalize(l_3 + vr_1);
            var dr_1 : f32;
            if(use_aniso_1)
            {
                dr_1 = d_ggx_anisotropic_0(max(dot(n_5, hr_1), 0.0f), dot(untextured_1, hr_1), dot(main_texture_2, hr_1), at_22, ab_3);
            }
            else
            {
                dr_1 = d_ggx_0(max(dot(n_5, hr_1), 0.0f), _S606);
            }
            var fr_1 : vec3<f32> = f_schlick_0(max(dot(vr_1, hr_1), 0.0f), f0_5, f90_2);
            var _S643 : vec3<f32> = vec3<f32>(retro_1);
            var _S644 : vec3<f32> = mix(spec_5, vec3<f32>((dr_1 * vis_1)) * fr_1, _S643);
            kd_2 = mix(kd_3, (_S584 - fr_1) * _S642, _S643);
            spec_3 = _S644;
        }
        else
        {
            kd_2 = kd_3;
            spec_3 = spec_5;
        }
        var diffuse_7 : vec3<f32> = kd_2 * albedo_6 * vec3<f32>(0.31830987334251404f) * vec3<f32>((1.0f - translucency_2)) * vec3<f32>(_S625.diffuse_share_0);
        if((any((sheen_colour_1 != _S585))))
        {
            var sr_2 : f32 = clamp(sheen_roughness_3, 0.0f, 1.0f);
            sheen_sum_2 = sheen_sum_3 + sheen_colour_1 * vec3<f32>(d_charlie_0(sr_2, _S636)) * vec3<f32>(v_sheen_0(_S628, _S601, sr_2)) * radiance_base_1 * vec3<f32>(_S628);
        }
        else
        {
            sheen_sum_2 = sheen_sum_3;
        }
        if(coat_3 > 0.0f)
        {
            var cc_r_1 : f32 = clamp(coat_roughness_1, 0.03999999910593033f, 1.0f);
            var cc_alpha_1 : f32 = cc_r_1 * cc_r_1;
            var _S645 : f32 = max(dot(n_coat_1, l_3), 0.0f);
            var cc_f_1 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - _S637, 0.0f, 1.0f), 5.0f);
            var _S646 : vec3<f32> = vec3<f32>((1.0f - coat_3 * cc_f_1));
            var _S647 : vec3<f32> = spec_3 * _S646 + vec3<f32>((d_ggx_0(max(dot(n_coat_1, h_5), 0.0f), cc_alpha_1) * v_smith_ggx_correlated_0(nc_dot_v_1, _S645, cc_alpha_1) * cc_f_1 * _S645 * coat_3 / max(_S628, 0.00009999999747379f)));
            diffuse_5 = diffuse_7 * _S646;
            spec_4 = _S647;
        }
        else
        {
            diffuse_5 = diffuse_7;
            spec_4 = spec_3;
        }
        var radiance_1 : vec3<f32> = radiance_base_1 * vec3<f32>(_S628);
        var _S648 : vec3<f32> = specular_sum_1 + spec_4 * radiance_1;
        diffuse_sum_3 = diffuse_sum_2 + diffuse_5 * radiance_1;
        scatter_light_3 = scatter_light_2;
        sheen_sum_3 = sheen_sum_2;
        specular_sum_1 = _S648;
        following_4 = following_5;
        light_following_2 = light_following_3;
        k_6 = _S622;
    }
    if(use_aniso_1)
    {
        var ani_tangent_1 : vec3<f32> = cross(main_texture_2, v_2);
        if((dot(ani_tangent_1, ani_tangent_1)) > 9.99999993922529029e-09f)
        {
            reflect_n_1 = normalize(mix(normalize(cross(ani_tangent_1, main_texture_2)), n_5, vec3<f32>((1.0f - shininess_3 * (1.0f - roughness_4)))));
        }
        else
        {
            reflect_n_1 = n_5;
        }
    }
    else
    {
        reflect_n_1 = n_5;
    }
    var n_world_1 : vec3<f32> = to_world_0(n_5);
    var _S649 : vec3<f32> = (vec3<f32>(0) - (v_2));
    var _S650 : vec3<f32> = reflect(_S649, reflect_n_1);
    var r_world_1 : vec3<f32> = to_world_0(_S650);
    var _S651 : vec3<f32> = vec3<f32>((1.0f - metallic_4));
    var ambient_3 : vec3<f32> = env_irradiance_0(n_world_1) * albedo_6 * _S651 * vec3<f32>(occlusion_1);
    var _S652 : bool = translucency_2 > 0.0f;
    if(_S652)
    {
        diffuse_sum_2 = env_irradiance_0((vec3<f32>(0) - (n_world_1)));
    }
    else
    {
        diffuse_sum_2 = _S585;
    }
    var fill_2 : f32 = frame_0.ibl_0.z;
    if((ibl_mode_0()) > 0.5f)
    {
        if((ibl_mode_0()) > 1.5f)
        {
            ab_table_1 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S601, roughness_4)), (0.0f))).xy;
        }
        else
        {
            ab_table_1 = env_brdf_approx_0(_S601, roughness_4);
        }
        var _S653 : vec3<f32> = vec3<f32>(mix(fill_2, 1.0f, metallic_4));
        var ibl_weight_1 : vec3<f32> = f0_5 * vec3<f32>(ab_table_1.x) + vec3<f32>((f90_2 * ab_table_1.y));
        var reflection_1 : vec3<f32> = planar_reflected_0(_S566.eye_0, env_radiance_0(r_world_1, roughness_4) * _S653, n_5, roughness_4) * ibl_weight_1 * vec3<f32>(occlusion_1);
        if(retro_1 > 0.0f)
        {
            scatter_light_2 = mix(reflection_1, env_radiance_0(to_world_0(reflect(_S650, reflect_n_1)), roughness_4) * _S653 * ibl_weight_1 * vec3<f32>(occlusion_1), vec3<f32>(retro_1));
        }
        else
        {
            scatter_light_2 = reflection_1;
        }
        kd_2 = ibl_weight_1;
    }
    else
    {
        scatter_light_2 = _S585;
        kd_2 = _S585;
    }
    if(GBUFFER_ONLY_0 == u32(2))
    {
        use_aniso_1 = true;
    }
    else
    {
        use_aniso_1 = TRACED_TERMS_0 != u32(0);
    }
    if(use_aniso_1)
    {
        use_aniso_1 = (ibl_mode_0()) <= 0.5f;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        var traced_ab_1 : vec2<f32> = env_brdf_approx_0(_S601, roughness_4);
        kd_2 = f0_5 * vec3<f32>(traced_ab_1.x) + vec3<f32>((f90_2 * traced_ab_1.y));
    }
    if(_S587)
    {
        var baked_ab_1 : vec2<f32> = env_brdf_approx_0(_S601, roughness_4);
        var _S654 : vec3<f32> = scatter_light_2 + baked_1 * (f0_5 * vec3<f32>(baked_ab_1.x) + vec3<f32>((f90_2 * baked_ab_1.y))) * vec3<f32>(occlusion_1);
        var _S655 : vec3<f32> = diffuse_sum_2 + baked_1;
        spec_3 = ambient_3 + baked_1 * albedo_6 * _S651 * vec3<f32>(occlusion_1);
        scatter_light_2 = _S654;
        diffuse_sum_2 = _S655;
    }
    else
    {
        spec_3 = ambient_3;
    }
    if((_S577.flags_1.w) > 0.5f)
    {
        use_aniso_1 = _S586 == u32(0);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        var grid_light_1 : vec3<f32> = state_5.grid_ambient_0.xyz + state_5.grid_directional_0.xyz * vec3<f32>(max(dot(n_world_1, state_5.grid_direction_0.xyz), 0.0f));
        var grid_ab_1 : vec2<f32> = env_brdf_approx_0(_S601, roughness_4);
        var _S656 : vec3<f32> = scatter_light_2 + grid_light_1 * (f0_5 * vec3<f32>(grid_ab_1.x) + vec3<f32>((f90_2 * grid_ab_1.y))) * vec3<f32>(occlusion_1);
        var _S657 : vec3<f32> = diffuse_sum_2 + grid_light_1;
        spec_3 = spec_3 + grid_light_1 * albedo_6 * _S651 * vec3<f32>(occlusion_1);
        diffuse_sum_2 = _S657;
        scatter_light_2 = _S656;
    }
    if(_S652)
    {
        var _S658 : vec3<f32> = vec3<f32>(translucency_2);
        var _S659 : vec3<f32> = spec_3 * vec3<f32>((1.0f - translucency_2)) + transmit_1 * _S658 * _S651 * vec3<f32>(occlusion_1) * diffuse_sum_2 * back_share_1;
        if(_S569)
        {
            var scatter_table_1 : vec2<f32> = env_brdf_approx_0(_S601, roughness_4);
            scatter_light_3 = scatter_light_3 + translucency_tint_1 * _S658 * single_scatter_2 * (env_irradiance_0(n_world_1) + diffuse_sum_2 * volume_attenuation_1 * (_S584 - single_scatter_2)) * (_S584 - (diel_f0_1 * vec3<f32>(scatter_table_1.x) + vec3<f32>((f90_2 * scatter_table_1.y))));
        }
        spec_3 = _S659;
    }
    if(_S569)
    {
        return vec4<f32>(scatter_light_3, - _S566.eye_0.z);
    }
    if(coat_3 > 0.0f)
    {
        var coat_direction_1 : vec3<f32> = to_world_0(reflect(_S649, n_coat_1));
        if((ibl_mode_0()) > 0.5f)
        {
            sheen_sum_2 = env_radiance_0(coat_direction_1, coat_roughness_1);
        }
        else
        {
            sheen_sum_2 = mix(env_color_0(coat_direction_1), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((coat_roughness_1 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
        }
        var coat_f_1 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_1, 0.0f, 1.0f), 5.0f);
        var _S660 : vec3<f32> = vec3<f32>((1.0f - coat_3 * coat_f_1));
        var _S661 : vec3<f32> = scatter_light_2 * _S660 + sheen_sum_2 * vec3<f32>(coat_f_1) * vec3<f32>(coat_3);
        spec_3 = spec_3 * _S660;
        scatter_light_2 = _S661;
    }
    g_colour_0 = albedo_6 * _S651;
    g_normal_0 = encode_normal_octahedral_0(n_5);
    if(mirror_slot_0 > u32(0))
    {
        footprint_2 = 5.0f;
    }
    else
    {
        footprint_2 = 1.0f;
    }
    g_surface_0 = vec4<f32>(roughness_4, metallic_4, footprint_2 / 255.0f, clamp(dot(albedo_6, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f)), 0.0f, 1.0f));
    var _S662 : vec3<f32> = vec3<f32>(exposure_1);
    g_diffuse_0 = spec_3 * _S662;
    g_specular_0 = scatter_light_2 * _S662;
    g_weight_0 = kd_2;
    var diffuse_term_1 : vec3<f32> = spec_3 + diffuse_sum_3;
    var specular_term_1 : vec3<f32> = scatter_light_2 + specular_sum_1;
    if((any((sheen_colour_1 != _S585))))
    {
        var sr_3 : f32 = clamp(sheen_roughness_3, 0.0f, 1.0f);
        if((ibl_mode_0()) > 1.5f)
        {
            shadow_2 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S601, sr_3)), (0.0f))).z;
        }
        else
        {
            shadow_2 = mix(0.03999999910593033f, 0.72000002861022949f, sr_3) * (1.0f - 0.40000000596046448f * _S601);
        }
        var _S663 : vec3<f32> = vec3<f32>((1.0f - max(max(sheen_colour_1.x, sheen_colour_1.y), sheen_colour_1.z) * shadow_2));
        var _S664 : vec3<f32> = specular_term_1 * _S663 + sheen_sum_3 + sheen_colour_1 * env_radiance_0(to_world_0(reflect(_S649, n_5)), sr_3) * vec3<f32>(shadow_2) * vec3<f32>(occlusion_1);
        sheen_sum_2 = diffuse_term_1 * _S663;
        diffuse_5 = _S664;
    }
    else
    {
        sheen_sum_2 = diffuse_term_1;
        diffuse_5 = specular_term_1;
    }
    var _S665 : f32 = transmission_texel_1.x;
    var transmission_1 : f32 = mapping_0.glass_0.x * _S665;
    if(transmission_1 > 0.0f)
    {
        sheen_sum_2 = mix(sheen_sum_2, transmitted_light_1(n_5, v_2, _S566.eye_0, albedo_6, roughness_4, f0_5, f90_2, _S601, thickness_texel_1.y, _S568), vec3<f32>(transmission_1));
    }
    var emitted_1 : vec3<f32> = instances_0[_S568].emissive_0.xyz * glow_2;
    if(baked_light_1)
    {
        use_aniso_1 = _S590;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        spec_4 = emitted_1 + albedo_6 * _S566.color_5.xyz;
    }
    else
    {
        spec_4 = emitted_1;
    }
    var color_47 : vec3<f32> = sheen_sum_2 + diffuse_5 + spec_4;
    if(volume_scatter_1)
    {
        color_45 = color_47 + subsurface_light_0(multiscatter_5, translucency_tint_1, _S566.eye_0, mapping_0.scatter_0.w) * _S651 * vec3<f32>((1.0f - coat_3 * (0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_1, 0.0f, 1.0f), 5.0f)))) * vec3<f32>((1.0f - iridescence_2)) * vec3<f32>((1.0f - mapping_0.glass_0.x * _S665));
    }
    else
    {
        color_45 = color_47;
    }
    return vec4<f32>(finish_0(color_45 * _S662, true, eye_distance_3, draw_linear_2), alpha_7);
}

@fragment
fn fragment_instanced( _S666 : pixelInput_6, @builtin(front_facing) front_1 : bool, @invariant @builtin(position) clip_19 : vec4<f32>) -> pixelOutput_6
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S667 : array<f32, i32(4)>;
    _S2(&(_S667));
    zone_share_0 = _S667;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S668 : VertexOutput_0 = VertexOutput_0( clip_19, _S666.eye_15, _S666.normal_37, _S666.uv_35, _S666.color_44, _S666.tangent_18, _S666.uv1_18, _S666.instance_23, _S666.uv3_16, _S666.local_9, _S666.fog_depth_16, _S666.surface_4, _S666.previous_3 );
    var _S669 : vec4<f32> = shade_1(_S668, front_1, _S666.instance_23, false);
    var _S670 : pixelOutput_6 = pixelOutput_6( _S669 );
    return _S670;
}

struct pixelOutput_7
{
    @location(0) output_16 : vec4<f32>,
};

struct pixelInput_7
{
    @location(0) eye_16 : vec3<f32>,
    @location(1) normal_38 : vec3<f32>,
    @location(2) uv_36 : vec2<f32>,
    @location(3) color_48 : vec4<f32>,
    @location(4) tangent_19 : vec4<f32>,
    @location(5) uv1_19 : vec2<f32>,
    @interpolate(flat) @location(6) instance_24 : u32,
    @location(7) uv3_17 : vec4<f32>,
    @location(8) local_10 : vec3<f32>,
    @location(9) fog_depth_17 : f32,
    @location(10) surface_5 : vec2<f32>,
    @location(11) previous_4 : vec4<f32>,
};

@fragment
fn fragment_scatter( _S671 : pixelInput_7, @builtin(front_facing) front_2 : bool, @invariant @builtin(position) clip_20 : vec4<f32>) -> pixelOutput_7
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S672 : array<f32, i32(4)>;
    _S2(&(_S672));
    zone_share_0 = _S672;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S673 : VertexOutput_0 = VertexOutput_0( clip_20, _S671.eye_16, _S671.normal_38, _S671.uv_36, _S671.color_48, _S671.tangent_19, _S671.uv1_19, _S671.instance_24, _S671.uv3_17, _S671.local_10, _S671.fog_depth_17, _S671.surface_5, _S671.previous_4 );
    var _S674 : vec4<f32> = shade_0(_S673, front_2, true);
    var _S675 : pixelOutput_7 = pixelOutput_7( _S674 );
    return _S675;
}

struct pixelOutput_8
{
    @location(0) output_17 : vec4<f32>,
};

struct pixelInput_8
{
    @location(0) eye_17 : vec3<f32>,
    @location(1) normal_39 : vec3<f32>,
    @location(2) uv_37 : vec2<f32>,
    @location(3) color_49 : vec4<f32>,
    @location(4) tangent_20 : vec4<f32>,
    @location(5) uv1_20 : vec2<f32>,
    @interpolate(flat) @location(6) instance_25 : u32,
    @location(7) uv3_18 : vec4<f32>,
    @location(8) local_11 : vec3<f32>,
    @location(9) fog_depth_18 : f32,
    @location(10) surface_6 : vec2<f32>,
    @location(11) previous_5 : vec4<f32>,
};

@fragment
fn fragment_instanced_scatter( _S676 : pixelInput_8, @builtin(front_facing) front_3 : bool, @invariant @builtin(position) clip_21 : vec4<f32>) -> pixelOutput_8
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S677 : array<f32, i32(4)>;
    _S2(&(_S677));
    zone_share_0 = _S677;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S678 : VertexOutput_0 = VertexOutput_0( clip_21, _S676.eye_17, _S676.normal_39, _S676.uv_37, _S676.color_49, _S676.tangent_20, _S676.uv1_20, _S676.instance_25, _S676.uv3_18, _S676.local_11, _S676.fog_depth_18, _S676.surface_6, _S676.previous_5 );
    var _S679 : vec4<f32> = shade_1(_S678, front_3, _S676.instance_25, true);
    var _S680 : pixelOutput_8 = pixelOutput_8( _S679 );
    return _S680;
}

struct LitGBufferOutput_0
{
    @location(0) colour_0 : vec4<f32>,
    @location(1) g_colour_1 : vec4<f32>,
    @location(2) normal_40 : vec4<f32>,
    @location(3) surface_7 : vec4<f32>,
    @location(4) diffuse_8 : vec4<f32>,
    @location(5) specular_1 : vec4<f32>,
    @location(6) weight_1 : vec4<f32>,
};

fn lit_gbuffer_output_0( shaded_0 : vec4<f32>) -> LitGBufferOutput_0
{
    var result_16 : LitGBufferOutput_0;
    result_16.colour_0 = shaded_0;
    result_16.g_colour_1 = vec4<f32>(g_colour_0, 1.0f);
    result_16.normal_40 = vec4<f32>(g_normal_0, 0.0f, 1.0f);
    result_16.surface_7 = g_surface_0;
    result_16.diffuse_8 = vec4<f32>(g_diffuse_0, 1.0f);
    result_16.specular_1 = vec4<f32>(g_specular_0, 1.0f);
    result_16.weight_1 = vec4<f32>(g_weight_0, 1.0f);
    return result_16;
}

struct pixelInput_9
{
    @location(0) eye_18 : vec3<f32>,
    @location(1) normal_41 : vec3<f32>,
    @location(2) uv_38 : vec2<f32>,
    @location(3) color_50 : vec4<f32>,
    @location(4) tangent_21 : vec4<f32>,
    @location(5) uv1_21 : vec2<f32>,
    @interpolate(flat) @location(6) instance_26 : u32,
    @location(7) uv3_19 : vec4<f32>,
    @location(8) local_12 : vec3<f32>,
    @location(9) fog_depth_19 : f32,
    @location(10) surface_8 : vec2<f32>,
    @location(11) previous_6 : vec4<f32>,
};

@fragment
fn fragment_lit_gbuffer( _S681 : pixelInput_9, @builtin(front_facing) front_4 : bool, @invariant @builtin(position) clip_22 : vec4<f32>) -> LitGBufferOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S682 : array<f32, i32(4)>;
    _S2(&(_S682));
    zone_share_0 = _S682;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S683 : VertexOutput_0 = VertexOutput_0( clip_22, _S681.eye_18, _S681.normal_41, _S681.uv_38, _S681.color_50, _S681.tangent_21, _S681.uv1_21, _S681.instance_26, _S681.uv3_19, _S681.local_12, _S681.fog_depth_19, _S681.surface_8, _S681.previous_6 );
    var _S684 : vec4<f32> = shade_0(_S683, front_4, false);
    return lit_gbuffer_output_0(_S684);
}

struct pixelInput_10
{
    @location(0) eye_19 : vec3<f32>,
    @location(1) normal_42 : vec3<f32>,
    @location(2) uv_39 : vec2<f32>,
    @location(3) color_51 : vec4<f32>,
    @location(4) tangent_22 : vec4<f32>,
    @location(5) uv1_22 : vec2<f32>,
    @interpolate(flat) @location(6) instance_27 : u32,
    @location(7) uv3_20 : vec4<f32>,
    @location(8) local_13 : vec3<f32>,
    @location(9) fog_depth_20 : f32,
    @location(10) surface_9 : vec2<f32>,
    @location(11) previous_7 : vec4<f32>,
};

@fragment
fn fragment_instanced_lit_gbuffer( _S685 : pixelInput_10, @builtin(front_facing) front_5 : bool, @invariant @builtin(position) clip_23 : vec4<f32>) -> LitGBufferOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S686 : array<f32, i32(4)>;
    _S2(&(_S686));
    zone_share_0 = _S686;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S687 : VertexOutput_0 = VertexOutput_0( clip_23, _S685.eye_19, _S685.normal_42, _S685.uv_39, _S685.color_51, _S685.tangent_22, _S685.uv1_22, _S685.instance_27, _S685.uv3_20, _S685.local_13, _S685.fog_depth_20, _S685.surface_9, _S685.previous_7 );
    var _S688 : vec4<f32> = shade_1(_S687, front_5, _S685.instance_27, false);
    return lit_gbuffer_output_0(_S688);
}

struct pixelInput_11
{
    @location(0) eye_20 : vec3<f32>,
    @location(1) normal_43 : vec3<f32>,
    @location(2) uv_40 : vec2<f32>,
    @location(3) color_52 : vec4<f32>,
    @location(4) tangent_23 : vec4<f32>,
    @location(5) uv1_23 : vec2<f32>,
    @interpolate(flat) @location(6) instance_28 : u32,
    @location(7) uv3_21 : vec4<f32>,
    @location(8) local_14 : vec3<f32>,
    @location(9) fog_depth_21 : f32,
    @location(10) surface_10 : vec2<f32>,
    @location(11) previous_8 : vec4<f32>,
};

@fragment
fn fragment_depth_cutout( _S689 : pixelInput_11, @builtin(front_facing) front_6 : bool, @invariant @builtin(position) clip_24 : vec4<f32>)
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S690 : array<f32, i32(4)>;
    _S2(&(_S690));
    zone_share_0 = _S690;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S691 : VertexOutput_0 = VertexOutput_0( clip_24, _S689.eye_20, _S689.normal_43, _S689.uv_40, _S689.color_52, _S689.tangent_23, _S689.uv1_23, _S689.instance_28, _S689.uv3_21, _S689.local_14, _S689.fog_depth_21, _S689.surface_10, _S689.previous_8 );
    var _S692 : vec4<f32> = shade_0(_S691, front_6, false);
    return;
}

struct pixelInput_12
{
    @location(0) eye_21 : vec3<f32>,
    @location(1) normal_44 : vec3<f32>,
    @location(2) uv_41 : vec2<f32>,
    @location(3) color_53 : vec4<f32>,
    @location(4) tangent_24 : vec4<f32>,
    @location(5) uv1_24 : vec2<f32>,
    @interpolate(flat) @location(6) instance_29 : u32,
    @location(7) uv3_22 : vec4<f32>,
    @location(8) local_15 : vec3<f32>,
    @location(9) fog_depth_22 : f32,
    @location(10) surface_11 : vec2<f32>,
    @location(11) previous_9 : vec4<f32>,
};

@fragment
fn fragment_instanced_depth_cutout( _S693 : pixelInput_12, @builtin(front_facing) front_7 : bool, @invariant @builtin(position) clip_25 : vec4<f32>)
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S694 : array<f32, i32(4)>;
    _S2(&(_S694));
    zone_share_0 = _S694;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S695 : VertexOutput_0 = VertexOutput_0( clip_25, _S693.eye_21, _S693.normal_44, _S693.uv_41, _S693.color_53, _S693.tangent_24, _S693.uv1_24, _S693.instance_29, _S693.uv3_22, _S693.local_15, _S693.fog_depth_22, _S693.surface_11, _S693.previous_9 );
    var _S696 : vec4<f32> = shade_1(_S695, front_7, _S693.instance_29, false);
    return;
}

struct GBufferOutput_0
{
    @location(0) colour_1 : vec4<f32>,
    @location(1) normal_45 : vec4<f32>,
    @location(2) surface_12 : vec4<f32>,
    @location(3) diffuse_9 : vec4<f32>,
    @location(4) specular_2 : vec4<f32>,
    @location(5) weight_2 : vec4<f32>,
};

fn gbuffer_output_0() -> GBufferOutput_0
{
    var result_17 : GBufferOutput_0;
    result_17.colour_1 = vec4<f32>(g_colour_0, 1.0f);
    result_17.normal_45 = vec4<f32>(g_normal_0, 0.0f, 1.0f);
    result_17.surface_12 = g_surface_0;
    result_17.diffuse_9 = vec4<f32>(g_diffuse_0, 1.0f);
    result_17.specular_2 = vec4<f32>(g_specular_0, 1.0f);
    result_17.weight_2 = vec4<f32>(g_weight_0, 1.0f);
    return result_17;
}

struct pixelInput_13
{
    @location(0) eye_22 : vec3<f32>,
    @location(1) normal_46 : vec3<f32>,
    @location(2) uv_42 : vec2<f32>,
    @location(3) color_54 : vec4<f32>,
    @location(4) tangent_25 : vec4<f32>,
    @location(5) uv1_25 : vec2<f32>,
    @interpolate(flat) @location(6) instance_30 : u32,
    @location(7) uv3_23 : vec4<f32>,
    @location(8) local_16 : vec3<f32>,
    @location(9) fog_depth_23 : f32,
    @location(10) surface_13 : vec2<f32>,
    @location(11) previous_10 : vec4<f32>,
};

@fragment
fn fragment_gbuffer( _S697 : pixelInput_13, @builtin(front_facing) front_8 : bool, @invariant @builtin(position) clip_26 : vec4<f32>) -> GBufferOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S698 : array<f32, i32(4)>;
    _S2(&(_S698));
    zone_share_0 = _S698;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S699 : VertexOutput_0 = VertexOutput_0( clip_26, _S697.eye_22, _S697.normal_46, _S697.uv_42, _S697.color_54, _S697.tangent_25, _S697.uv1_25, _S697.instance_30, _S697.uv3_23, _S697.local_16, _S697.fog_depth_23, _S697.surface_13, _S697.previous_10 );
    var _S700 : vec4<f32> = shade_0(_S699, front_8, false);
    return gbuffer_output_0();
}

struct pixelInput_14
{
    @location(0) eye_23 : vec3<f32>,
    @location(1) normal_47 : vec3<f32>,
    @location(2) uv_43 : vec2<f32>,
    @location(3) color_55 : vec4<f32>,
    @location(4) tangent_26 : vec4<f32>,
    @location(5) uv1_26 : vec2<f32>,
    @interpolate(flat) @location(6) instance_31 : u32,
    @location(7) uv3_24 : vec4<f32>,
    @location(8) local_17 : vec3<f32>,
    @location(9) fog_depth_24 : f32,
    @location(10) surface_14 : vec2<f32>,
    @location(11) previous_11 : vec4<f32>,
};

@fragment
fn fragment_instanced_gbuffer( _S701 : pixelInput_14, @builtin(front_facing) front_9 : bool, @invariant @builtin(position) clip_27 : vec4<f32>) -> GBufferOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S702 : array<f32, i32(4)>;
    _S2(&(_S702));
    zone_share_0 = _S702;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S703 : VertexOutput_0 = VertexOutput_0( clip_27, _S701.eye_23, _S701.normal_47, _S701.uv_43, _S701.color_55, _S701.tangent_26, _S701.uv1_26, _S701.instance_31, _S701.uv3_24, _S701.local_17, _S701.fog_depth_24, _S701.surface_14, _S701.previous_11 );
    var _S704 : vec4<f32> = shade_1(_S703, front_9, _S701.instance_31, false);
    return gbuffer_output_0();
}

fn motion_shift_0( input_4 : VertexOutput_0) -> vec4<f32>
{
    var now_0 : vec4<f32> = (((vec4<f32>(input_4.eye_0, 1.0f)) * (mat4x4<f32>(motion_table_0[u32(0)].data_2[i32(0)][i32(0)], motion_table_0[u32(0)].data_2[i32(1)][i32(0)], motion_table_0[u32(0)].data_2[i32(2)][i32(0)], motion_table_0[u32(0)].data_2[i32(3)][i32(0)], motion_table_0[u32(0)].data_2[i32(0)][i32(1)], motion_table_0[u32(0)].data_2[i32(1)][i32(1)], motion_table_0[u32(0)].data_2[i32(2)][i32(1)], motion_table_0[u32(0)].data_2[i32(3)][i32(1)], motion_table_0[u32(0)].data_2[i32(0)][i32(2)], motion_table_0[u32(0)].data_2[i32(1)][i32(2)], motion_table_0[u32(0)].data_2[i32(2)][i32(2)], motion_table_0[u32(0)].data_2[i32(3)][i32(2)], motion_table_0[u32(0)].data_2[i32(0)][i32(3)], motion_table_0[u32(0)].data_2[i32(1)][i32(3)], motion_table_0[u32(0)].data_2[i32(2)][i32(3)], motion_table_0[u32(0)].data_2[i32(3)][i32(3)]))));
    var _S705 : f32 = now_0.w;
    var _S706 : bool;
    if(_S705 <= 0.00009999999747379f)
    {
        _S706 = true;
    }
    else
    {
        _S706 = (input_4.previous_0.w) <= 0.00009999999747379f;
    }
    if(_S706)
    {
        return vec4<f32>(0.0f);
    }
    return vec4<f32>(now_0.xy / vec2<f32>(_S705) - input_4.previous_0.xy / vec2<f32>(input_4.previous_0.w), 0.0f, 1.0f);
}

struct pixelOutput_9
{
    @location(0) output_18 : vec4<f32>,
};

struct pixelInput_15
{
    @location(0) eye_24 : vec3<f32>,
    @location(1) normal_48 : vec3<f32>,
    @location(2) uv_44 : vec2<f32>,
    @location(3) color_56 : vec4<f32>,
    @location(4) tangent_27 : vec4<f32>,
    @location(5) uv1_27 : vec2<f32>,
    @interpolate(flat) @location(6) instance_32 : u32,
    @location(7) uv3_25 : vec4<f32>,
    @location(8) local_18 : vec3<f32>,
    @location(9) fog_depth_25 : f32,
    @location(10) surface_15 : vec2<f32>,
    @location(11) previous_12 : vec4<f32>,
};

@fragment
fn fragment_motion( _S707 : pixelInput_15, @builtin(front_facing) front_10 : bool, @invariant @builtin(position) clip_28 : vec4<f32>) -> pixelOutput_9
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S708 : array<f32, i32(4)>;
    _S2(&(_S708));
    zone_share_0 = _S708;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S709 : VertexOutput_0 = VertexOutput_0( clip_28, _S707.eye_24, _S707.normal_48, _S707.uv_44, _S707.color_56, _S707.tangent_27, _S707.uv1_27, _S707.instance_32, _S707.uv3_25, _S707.local_18, _S707.fog_depth_25, _S707.surface_15, _S707.previous_12 );
    var _S710 : vec4<f32> = shade_0(_S709, front_10, false);
    var _S711 : pixelOutput_9 = pixelOutput_9( motion_shift_0(_S709) );
    return _S711;
}

struct pixelOutput_10
{
    @location(0) output_19 : vec4<f32>,
};

struct pixelInput_16
{
    @location(0) eye_25 : vec3<f32>,
    @location(1) normal_49 : vec3<f32>,
    @location(2) uv_45 : vec2<f32>,
    @location(3) color_57 : vec4<f32>,
    @location(4) tangent_28 : vec4<f32>,
    @location(5) uv1_28 : vec2<f32>,
    @interpolate(flat) @location(6) instance_33 : u32,
    @location(7) uv3_26 : vec4<f32>,
    @location(8) local_19 : vec3<f32>,
    @location(9) fog_depth_26 : f32,
    @location(10) surface_16 : vec2<f32>,
    @location(11) previous_13 : vec4<f32>,
};

@fragment
fn fragment_instanced_motion( _S712 : pixelInput_16, @builtin(front_facing) front_11 : bool, @invariant @builtin(position) clip_29 : vec4<f32>) -> pixelOutput_10
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S713 : array<f32, i32(4)>;
    _S2(&(_S713));
    zone_share_0 = _S713;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S714 : VertexOutput_0 = VertexOutput_0( clip_29, _S712.eye_25, _S712.normal_49, _S712.uv_45, _S712.color_57, _S712.tangent_28, _S712.uv1_28, _S712.instance_33, _S712.uv3_26, _S712.local_19, _S712.fog_depth_26, _S712.surface_16, _S712.previous_13 );
    var _S715 : vec4<f32> = shade_1(_S714, front_11, _S712.instance_33, false);
    var _S716 : pixelOutput_10 = pixelOutput_10( motion_shift_0(_S714) );
    return _S716;
}

struct PickOutput_0
{
    @location(0) id_0 : u32,
    @location(1) depth_3 : f32,
};

@fragment
fn fragment_pick_stream(@invariant @builtin(position) clip_30 : vec4<f32>) -> PickOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S717 : array<f32, i32(4)>;
    _S2(&(_S717));
    zone_share_0 = _S717;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_18 : PickOutput_0;
    result_18.id_0 = u32(object_0.scope_0.y + 0.5f);
    result_18.depth_3 = clip_30.z;
    return result_18;
}

struct pixelInput_17
{
    @location(0) eye_26 : vec3<f32>,
    @location(1) normal_50 : vec3<f32>,
    @location(2) uv_46 : vec2<f32>,
    @location(3) color_58 : vec4<f32>,
    @location(4) tangent_29 : vec4<f32>,
    @location(5) uv1_29 : vec2<f32>,
    @interpolate(flat) @location(6) instance_34 : u32,
    @location(7) uv3_27 : vec4<f32>,
    @location(8) local_20 : vec3<f32>,
    @location(9) fog_depth_27 : f32,
    @location(10) surface_17 : vec2<f32>,
    @location(11) previous_14 : vec4<f32>,
};

@fragment
fn fragment_pick( _S718 : pixelInput_17, @builtin(front_facing) front_12 : bool, @invariant @builtin(position) clip_31 : vec4<f32>) -> PickOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S719 : array<f32, i32(4)>;
    _S2(&(_S719));
    zone_share_0 = _S719;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S720 : VertexOutput_0 = VertexOutput_0( clip_31, _S718.eye_26, _S718.normal_50, _S718.uv_46, _S718.color_58, _S718.tangent_29, _S718.uv1_29, _S718.instance_34, _S718.uv3_27, _S718.local_20, _S718.fog_depth_27, _S718.surface_17, _S718.previous_14 );
    var _S721 : vec4<f32> = shade_0(_S720, front_12, false);
    var result_19 : PickOutput_0;
    result_19.id_0 = _S718.instance_34;
    result_19.depth_3 = clip_31.z;
    return result_19;
}

struct WeightedOutput_0
{
    @location(0) accumulated_0 : vec4<f32>,
    @location(1) weight_3 : vec4<f32>,
};

struct pixelInput_18
{
    @location(0) eye_27 : vec3<f32>,
    @location(1) normal_51 : vec3<f32>,
    @location(2) uv_47 : vec2<f32>,
    @location(3) color_59 : vec4<f32>,
    @location(4) tangent_30 : vec4<f32>,
    @location(5) uv1_30 : vec2<f32>,
    @interpolate(flat) @location(6) instance_35 : u32,
    @location(7) uv3_28 : vec4<f32>,
    @location(8) local_21 : vec3<f32>,
    @location(9) fog_depth_28 : f32,
    @location(10) surface_18 : vec2<f32>,
    @location(11) previous_15 : vec4<f32>,
};

@fragment
fn fragment_weighted( _S722 : pixelInput_18, @builtin(front_facing) front_13 : bool, @invariant @builtin(position) clip_32 : vec4<f32>) -> WeightedOutput_0
{
    local_fog_mode_0 = 0.0f;
    local_fog_0 = _S1();
    has_fog_depth_0 = false;
    vertex_fog_depth_0 = 0.0f;
    environment_scoped_out_0 = false;
    mirror_slot_0 = u32(0);
    zone_slot_0 = u32(0);
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    zone_count_0 = u32(0);
    var _S723 : array<f32, i32(4)>;
    _S2(&(_S723));
    zone_share_0 = _S723;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S724 : VertexOutput_0 = VertexOutput_0( clip_32, _S722.eye_27, _S722.normal_51, _S722.uv_47, _S722.color_59, _S722.tangent_30, _S722.uv1_30, _S722.instance_35, _S722.uv3_28, _S722.local_21, _S722.fog_depth_28, _S722.surface_18, _S722.previous_15 );
    var _S725 : vec4<f32> = shade_0(_S724, front_13, false);
    var a_7 : f32 = _S725.w;
    var w_1 : f32 = clamp(pow(min(1.0f, a_7 * 10.0f) + 0.00999999977648258f, 3.0f) * 1.0e+08f * pow(1.0f - clip_32.z * 0.89999997615814209f, 3.0f), 0.00999999977648258f, 3000.0f);
    var result_20 : WeightedOutput_0;
    result_20.accumulated_0 = vec4<f32>(_S725.xyz * vec3<f32>(a_7) * vec3<f32>(w_1), a_7);
    result_20.weight_3 = vec4<f32>(a_7 * w_1, 0.0f, 0.0f, 0.0f);
    return result_20;
}

