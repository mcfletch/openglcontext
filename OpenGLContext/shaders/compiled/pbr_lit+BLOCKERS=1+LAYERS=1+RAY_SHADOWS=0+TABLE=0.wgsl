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
    @align(16) wave2_0 : vec4<f32>,
    @align(16) wave3_0 : vec4<f32>,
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

@binding(5) @group(0) var<storage, read> tile_lists_0 : array<u32>;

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

var<private> DETAIL_0 : array<vec4<f32>, i32(16)> = array<vec4<f32>, i32(16)>( vec4<f32>(1.96157729625701904f, -2.13746023178100586f, 0.47679716348648071f, 4.31069231033325195f), vec4<f32>(1.62739658355712891f, -0.31492066383361816f, 0.45931565761566162f, 5.79395103454589844f), vec4<f32>(1.46712577342987061f, 1.50761902332305908f, 0.44988968968391418f, 0.99402463436126709f), vec4<f32>(1.32263898849487305f, -1.06984126567840576f, 0.44065716862678528f, 2.47728347778320312f), vec4<f32>(1.19238150119781494f, 0.75269836187362671f, 0.43161410093307495f, 3.96054220199584961f), vec4<f32>(1.07495236396789551f, -1.82476198673248291f, 0.4227566123008728f, 5.4438014030456543f), vec4<f32>(0.89181995391845703f, -0.00222227885387838f, 0.40725648403167725f, 0.64387470483779907f), vec4<f32>(0.80399090051651001f, 1.82031738758087158f, 0.39889886975288391f, 2.12713360786437988f), vec4<f32>(0.72481149435043335f, -0.75714290142059326f, 0.39071276783943176f, 3.61039233207702637f), vec4<f32>(0.65342992544174194f, 1.06539678573608398f, 0.38269463181495667f, 5.09365129470825195f), vec4<f32>(0.58907824754714966f, -1.51206362247467041f, 0.37484106421470642f, 0.29372480511665344f), vec4<f32>(0.53106409311294556f, 0.31047609448432922f, 0.36714866757392883f, 1.77698361873626709f), vec4<f32>(0.4405902624130249f, 2.13301587104797363f, 0.35368737578392029f, 3.26024246215820312f), vec4<f32>(0.39719963073730469f, -0.44444456696510315f, 0.34642907977104187f, 4.74350118637084961f), vec4<f32>(0.35808226466178894f, 1.37809514999389648f, 0.33931973576545715f, 6.2267603874206543f), vec4<f32>(0.32281726598739624f, -1.19936525821685791f, 0.33235630393028259f, 1.42683374881744385f) );
var<private> GUST_TRAINS_0 : array<vec2<f32>, i32(2)> = array<vec2<f32>, i32(2)>( vec2<f32>(0.40000000596046448f, 23.0f), vec2<f32>(-1.29999995231628418f, 37.0f) );
var<private> QUAD_CORNERS_0 : array<vec2<f32>, i32(6)> = array<vec2<f32>, i32(6)>( vec2<f32>(-0.5f, -0.5f), vec2<f32>(0.5f, -0.5f), vec2<f32>(0.5f, 0.5f), vec2<f32>(-0.5f, -0.5f), vec2<f32>(0.5f, 0.5f), vec2<f32>(-0.5f, 0.5f) );
var<private> SWELL_0 : array<vec4<f32>, i32(40)> = array<vec4<f32>, i32(40)>( vec4<f32>(2.43501567840576172f, -0.126740962266922f, 0.02282679826021194f, 4.95136356353759766f), vec4<f32>(2.37256121635437012f, 0.42666727304458618f, 0.02683242969214916f, 2.55140042304992676f), vec4<f32>(2.26150703430175781f, -0.01260663755238056f, 0.03528005257248878f, 0.15143711864948273f), vec4<f32>(2.20350289344787598f, -0.5737798810005188f, 0.04041507840156555f, 4.03465938568115234f), vec4<f32>(2.14698648452758789f, 0.05993330851197243f, 0.04591957107186317f, 1.63469600677490234f), vec4<f32>(2.0919194221496582f, -0.34552675485610962f, 0.05176933482289314f, 5.51791810989379883f), vec4<f32>(1.99400162696838379f, 0.22522850334644318f, 0.06336504220962524f, 3.11795473098754883f), vec4<f32>(1.94285845756530762f, -0.15545926988124847f, 0.07001914829015732f, 0.71799159049987793f), vec4<f32>(1.89302706718444824f, 0.45678696036338806f, 0.07688054442405701f, 4.60121345520019531f), vec4<f32>(1.84447383880615234f, -0.02064047940075397f, 0.08390516042709351f, 2.20125031471252441f), vec4<f32>(1.75813829898834229f, -0.66172778606414795f, 0.0971391424536705f, 6.08447265625f), vec4<f32>(1.71304476261138916f, 0.05611525103449821f, 0.10437511652708054f, 3.68450927734375f), vec4<f32>(1.66910767555236816f, -0.40338480472564697f, 0.11159588396549225f, 1.28454601764678955f), vec4<f32>(1.62629759311676025f, 0.23035657405853271f, 0.11875634640455246f, 5.16776800155639648f), vec4<f32>(1.55017447471618652f, -0.18752884864807129f, 0.13166519999504089f, 2.76780486106872559f), vec4<f32>(1.51041483879089355f, 0.48299899697303772f, 0.13842575252056122f, 0.36784166097640991f), vec4<f32>(1.47167491912841797f, -0.0311313308775425f, 0.14497402310371399f, 4.25106382369995117f), vec4<f32>(1.4339287281036377f, -0.74786257743835449f, 0.15127791464328766f, 1.85110056400299072f), vec4<f32>(1.36680984497070312f, 0.05086369067430496f, 0.16217388212680817f, 5.73432254791259766f), vec4<f32>(1.33175325393676758f, -0.46552059054374695f, 0.16763892769813538f, 3.33435940742492676f), vec4<f32>(1.29759585857391357f, 0.2349810004234314f, 0.17277008295059204f, 0.93439614772796631f), vec4<f32>(1.26431441307067871f, -0.22116099298000336f, 0.17755287885665894f, 4.81761837005615234f), vec4<f32>(1.20513486862182617f, 0.50540024042129517f, 0.18542826175689697f, 2.41765499114990234f), vec4<f32>(1.17422497272491455f, -0.04409746453166008f, 0.18917094171047211f, 0.01769175380468369f), vec4<f32>(1.14410781860351562f, 0.84315598011016846f, 0.19254045188426971f, 3.90091371536254883f), vec4<f32>(1.11476325988769531f, 0.04405428469181061f, 0.19553741812705994f, 1.50095057487487793f), vec4<f32>(1.0625838041305542f, -0.53202515840530396f, 0.20010077953338623f, 5.38417291641235352f), vec4<f32>(1.03533005714416504f, 0.23686869442462921f, 0.20206166803836823f, 2.98420953750610352f), vec4<f32>(1.00877547264099121f, -0.26012605428695679f, 0.203672856092453f, 0.58424621820449829f), vec4<f32>(0.98290187120437622f, 0.52001237869262695f, 0.20494452118873596f, 4.46746826171875f), vec4<f32>(0.93689453601837158f, -0.0596906840801239f, 0.20643873512744904f, 2.0675051212310791f), vec4<f32>(0.91286462545394897f, 0.88466256856918335f, 0.20681022107601166f, 5.95072698593139648f), vec4<f32>(0.88945102691650391f, 0.03676053509116173f, 0.20689110457897186f, 3.55076384544372559f), vec4<f32>(0.8666379451751709f, -0.59849715232849121f, 0.20669578015804291f, 1.15080070495605469f), vec4<f32>(0.82607263326644897f, 0.23615427315235138f, 0.20566019415855408f, 5.03402280807495117f), vec4<f32>(0.8048851490020752f, -0.30277758836746216f, 0.20476020872592926f, 2.63405942916870117f), vec4<f32>(0.78424102067947388f, 0.53528439998626709f, 0.20364132523536682f, 0.23409630358219147f), vec4<f32>(0.7641264796257019f, -0.07749832421541214f, 0.20231838524341583f, 4.11731815338134766f), vec4<f32>(0.72835946083068848f, 0.92176687717437744f, 0.19939097762107849f, 1.71735513210296631f), vec4<f32>(0.70967817306518555f, 0.02883724123239517f, 0.19756640493869781f, 5.60057735443115234f) );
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

var<private> g_diffuse_share_0 : f32;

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
    g_diffuse_share_0 = 1.0f;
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
    g_diffuse_share_0 = 1.0f;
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
     fold_0 : f32,
};

fn Waved_x24init_0( position_6 : vec3<f32>,  normal_8 : vec3<f32>,  fold_1 : f32) -> Waved_0
{
    var _S19 : Waved_0;
    _S19.position_5 = position_6;
    _S19.normal_7 = normal_8;
    _S19.fold_0 = fold_1;
    return _S19;
}

fn wave_heading_0( flow_0 : vec2<f32>,  wind_0 : f32) -> f32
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
    return wind_0;
}

struct SwellTerms_0
{
     height_0 : f32,
     move_0 : vec2<f32>,
     slope_0 : vec2<f32>,
     bunch_0 : vec3<f32>,
     curvature_0 : vec3<f32>,
};

fn SwellTerms_x24init_0( height_1 : f32,  move_1 : vec2<f32>,  slope_1 : vec2<f32>,  bunch_1 : vec3<f32>,  curvature_1 : vec3<f32>) -> SwellTerms_0
{
    var _S22 : SwellTerms_0;
    _S22.height_0 = height_1;
    _S22.move_0 = move_1;
    _S22.slope_0 = slope_1;
    _S22.bunch_0 = bunch_1;
    _S22.curvature_0 = curvature_1;
    return _S22;
}

fn wave_seed_phase_0( seed_0 : f32,  i_0 : u32) -> f32
{
    return 6.28318548202514648f * fract(seed_0 * 0.32471796870231628f * f32(i_0 + u32(1)));
}

fn swell_terms_0( sheet_0 : vec2<f32>,  wave0_1 : vec4<f32>,  wave1_1 : vec4<f32>,  wave2_1 : vec4<f32>,  wave3_1 : vec4<f32>) -> SwellTerms_0
{
    var _S23 : f32 = wave_heading_0(wave1_1.yz, wave2_1.w);
    var _S24 : f32 = max(wave0_1.y, 9.99999997475242708e-07f);
    var gain_0 : f32 = wave0_1.x * 0.70710676908493042f;
    var crest_0 : f32 = clamp(wave2_1.z, 0.0f, 0.94999998807907104f);
    var steepest_0 : f32 = gain_0 * (6.28318548202514648f / _S24) * 5.35994195938110352f;
    var bunching_0 : f32;
    if(steepest_0 > 0.0f)
    {
        bunching_0 = crest_0 / steepest_0;
    }
    else
    {
        bunching_0 = 0.0f;
    }
    var _S25 : vec2<f32> = vec2<f32>(0.0f);
    var _S26 : vec3<f32> = vec3<f32>(0.0f);
    var terms_0 : SwellTerms_0 = SwellTerms_x24init_0(0.0f, _S25, _S25, _S26, _S26);
    var i_1 : u32 = u32(0);
    for(;;)
    {
        if(i_1 < u32(40))
        {
        }
        else
        {
            break;
        }
        var _S27 : u32 = i_1;
        var _S28 : f32 = wave3_1.x;
        var carried_0 : f32;
        if(_S28 > 0.0f)
        {
            carried_0 = clamp((_S24 * SWELL_0[_S27].x / _S28 - 2.0f) / 2.0f, 0.0f, 1.0f);
        }
        else
        {
            carried_0 = 1.0f;
        }
        if(carried_0 <= 0.0f)
        {
            i_1 = i_1 + u32(1);
            continue;
        }
        var angle_0 : f32 = _S23 + wave2_1.y * SWELL_0[_S27].y;
        var _S29 : f32 = cos(angle_0);
        var _S30 : f32 = sin(angle_0);
        var direction_1 : vec2<f32> = vec2<f32>(_S29, _S30);
        var _S31 : f32 = SWELL_0[_S27].x;
        var number_0 : f32 = 6.28318548202514648f / (_S24 * _S31);
        var amplitude_0 : f32 = gain_0 * SWELL_0[_S27].z * carried_0;
        var phase_0 : f32 = number_0 * dot(sheet_0, direction_1) - number_0 * wave0_1.z * sqrt(_S31) * wave1_1.w + SWELL_0[_S27].w + wave_seed_phase_0(wave2_1.x, i_1);
        var rising_0 : f32 = sin(phase_0);
        var leaning_0 : f32 = cos(phase_0);
        var _S32 : f32 = amplitude_0 * number_0;
        var slope_2 : f32 = _S32 * leaning_0;
        terms_0.height_0 = terms_0.height_0 + amplitude_0 * rising_0;
        terms_0.slope_0 = terms_0.slope_0 + vec2<f32>(slope_2) * direction_1;
        var _S33 : vec3<f32> = vec3<f32>(_S29 * _S29, _S29 * _S30, _S30 * _S30);
        terms_0.curvature_0 = terms_0.curvature_0 - vec3<f32>((_S32 * number_0 * rising_0)) * _S33;
        if(bunching_0 > 0.0f)
        {
            var _S34 : f32 = bunching_0 * amplitude_0;
            terms_0.move_0 = terms_0.move_0 + vec2<f32>((_S34 * leaning_0)) * direction_1;
            terms_0.bunch_0 = terms_0.bunch_0 + vec3<f32>((_S34 * number_0 * rising_0)) * _S33;
        }
        i_1 = i_1 + u32(1);
    }
    return terms_0;
}

fn swell_normal_0( terms_1 : SwellTerms_0) -> vec3<f32>
{
    var drag_x_0 : f32 = 1.0f - terms_1.bunch_0.x;
    var drag_z_0 : f32 = 1.0f - terms_1.bunch_0.z;
    var across_0 : f32 = terms_1.bunch_0.y;
    var _S35 : f32 = terms_1.slope_0.y;
    var _S36 : f32 = terms_1.slope_0.x;
    return normalize(vec3<f32>(- _S35 * across_0 - drag_z_0 * _S36, drag_z_0 * drag_x_0 - across_0 * across_0, - across_0 * _S36 - _S35 * drag_x_0));
}

fn swell_fold_0( terms_2 : SwellTerms_0) -> f32
{
    var _S37 : f32 = terms_2.bunch_0.y;
    return 1.0f - ((1.0f - terms_2.bunch_0.x) * (1.0f - terms_2.bunch_0.z) - _S37 * _S37);
}

fn waved_0( position_7 : vec3<f32>,  normal_9 : vec3<f32>,  wave0_2 : vec4<f32>,  wave1_2 : vec4<f32>,  wave2_2 : vec4<f32>,  wave3_2 : vec4<f32>) -> Waved_0
{
    var result_1 : Waved_0 = Waved_x24init_0(position_7, normal_9, 0.0f);
    if((wave0_2.y) <= 0.0f)
    {
        return result_1;
    }
    var _S38 : vec2<f32> = position_7.xz;
    var terms_3 : SwellTerms_0 = swell_terms_0(_S38, wave0_2, wave1_2, wave2_2, wave3_2);
    var _S39 : vec2<f32> = _S38 + terms_3.move_0;
    result_1.position_5.x = _S39.x;
    result_1.position_5.z = _S39.y;
    result_1.position_5[i32(1)] = position_7.y + terms_3.height_0;
    result_1.normal_7 = swell_normal_0(terms_3);
    result_1.fold_0 = swell_fold_0(terms_3);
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

fn octahedral_uv_0( direction_2 : vec3<f32>,  hemi_0 : bool) -> vec2<f32>
{
    var d_0 : vec3<f32> = normalize(direction_2);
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
            var _S40 : f32 = 1.0f - abs(d_0.z);
            var _S41 : f32;
            if((d_0.x) >= 0.0f)
            {
                _S41 = 1.0f;
            }
            else
            {
                _S41 = -1.0f;
            }
            var _S42 : f32 = _S40 * _S41;
            var _S43 : f32 = 1.0f - abs(d_0.x);
            if((d_0.z) >= 0.0f)
            {
                _S41 = 1.0f;
            }
            else
            {
                _S41 = -1.0f;
            }
            uv_6 = vec2<f32>(_S42, _S43 * _S41);
        }
    }
    var _S44 : vec2<f32> = vec2<f32>(0.5f);
    return clamp(uv_6 * _S44 + _S44, vec2<f32>(0.0f), vec2<f32>(1.0f));
}

fn inverse3_0( m_2 : mat3x3<f32>) -> mat3x3<f32>
{
    var columns_0 : mat3x3<f32> = transpose(m_2);
    var r0_0 : vec3<f32> = cross(columns_0[i32(1)], columns_0[i32(2)]);
    var det_0 : f32 = dot(columns_0[i32(0)], r0_0);
    var _S45 : mat3x3<f32> = mat3x3<f32>(r0_0, cross(columns_0[i32(2)], columns_0[i32(0)]), cross(columns_0[i32(0)], columns_0[i32(1)]));
    var _S46 : f32;
    if((abs(det_0)) > 9.999999960041972e-13f)
    {
        _S46 = det_0;
    }
    else
    {
        _S46 = 9.999999960041972e-13f;
    }
    var _S47 : mat3x3<f32> = mat3x3<f32>(1.0f / _S46, 1.0f / _S46, 1.0f / _S46, 1.0f / _S46, 1.0f / _S46, 1.0f / _S46, 1.0f / _S46, 1.0f / _S46, 1.0f / _S46);
    return mat3x3<f32>(_S45[0] * _S47[0], _S45[1] * _S47[1], _S45[2] * _S47[2]);
}

fn tex_gen_sphere_0( direction_3 : vec3<f32>) -> vec2<f32>
{
    var _S48 : f32 = direction_3.x;
    var _S49 : f32 = direction_3.y;
    var _S50 : f32 = direction_3.z + 1.0f;
    return direction_3.xy / vec2<f32>(max(2.0f * sqrt(_S48 * _S48 + _S49 * _S49 + _S50 * _S50), 9.99999997475242708e-07f)) + vec2<f32>(0.5f);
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
    var _S51 : f32 = u_0.x;
    var _S52 : f32 = u_0.y;
    return mix(mix(mix(tex_gen_hash_0(cell_1), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 0.0f, 0.0f)), _S51), mix(tex_gen_hash_0(cell_1 + vec3<f32>(0.0f, 1.0f, 0.0f)), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 1.0f, 0.0f)), _S51), _S52), mix(mix(tex_gen_hash_0(cell_1 + vec3<f32>(0.0f, 0.0f, 1.0f)), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 0.0f, 1.0f)), _S51), mix(tex_gen_hash_0(cell_1 + vec3<f32>(0.0f, 1.0f, 1.0f)), tex_gen_hash_0(cell_1 + vec3<f32>(1.0f, 1.0f, 1.0f)), _S51), _S52), u_0.z);
}

fn tex_gen_noise_at_0( p_1 : vec3<f32>,  p0_0 : vec4<f32>,  p1_0 : vec4<f32>) -> vec3<f32>
{
    var scale_0 : vec3<f32> = p0_0.xyz;
    var at_0 : vec3<f32> = p_1 * select(vec3<f32>(1.0f), scale_0, (abs(scale_0)) >= vec3<f32>(9.99999997475242708e-07f)) + vec3<f32>(p0_0.w, p1_0.x, p1_0.y);
    return vec3<f32>(tex_gen_noise_0(at_0), tex_gen_noise_0(at_0 + vec3<f32>(17.0f, 31.0f, 47.0f)), tex_gen_noise_0(at_0 + vec3<f32>(59.0f, 3.0f, 23.0f)));
}

fn tex_gen_refracted_0( view_1 : vec3<f32>,  normal_10 : vec3<f32>,  p0_1 : vec4<f32>) -> vec3<f32>
{
    var _S53 : f32 = p0_1.x;
    var eta_0 : f32;
    if(_S53 > 0.0f)
    {
        eta_0 = _S53;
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
    var _S54 : bool;
    if(mode_0 == u32(3))
    {
        _S54 = true;
    }
    else
    {
        _S54 = mode_0 == u32(7);
    }
    if(_S54)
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
    var _S55 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    return (vec3<f32>(0) - ((((move_of_0(_S55)) * (inverse3_0(mat3x3<f32>(_S55[i32(0)].xyz, _S55[i32(1)].xyz, _S55[i32(2)].xyz)))))));
}

fn place_0( _S56 : MappedInput_0,  _S57 : u32) -> VertexOutput_0
{
    var input_1 : MappedInput_0 = _S56;
    var _S58 : vec4<f32> = vec4<f32>(0.0f);
    var _S59 : vec3<f32> = vec3<f32>(0.0f);
    var _S60 : vec2<f32> = vec2<f32>(0.0f);
    var result_2 : VertexOutput_0 = VertexOutput_x24init_0(_S58, _S59, _S59, _S60, _S58, _S58, _S60, u32(0), _S58, _S59, 0.0f, _S60, _S58);
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var state_0 : u32 = u32(object_0.scope_0.y + 0.5f);
        var moved_0 : Waved_0 = waved_0(input_1.position_1, input_1.normal_1, draw_states_0[state_0].wave0_0, draw_states_0[state_0].wave1_0, draw_states_0[state_0].wave2_0, draw_states_0[state_0].wave3_0);
        result_2.surface_0 = input_1.position_1.xz;
        input_1.position_1 = moved_0.position_5;
        input_1.normal_1 = moved_0.normal_7;
    }
    var _S61 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    var _S62 : vec4<f32> = (((vec4<f32>(input_1.position_1, 1.0f)) * (_S61)));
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
        var _S63 : f32 = draw_states_0[u32(object_0.scope_0.y + 0.5f)].card_0.x;
        if(_S63 > 0.0f)
        {
            var origin_0 : vec3<f32> = move_of_0(_S61);
            var cell_2 : vec2<f32> = floor(min(octahedral_uv_0((((mat3x3<f32>(_S61[i32(0)].xyz, _S61[i32(1)].xyz, _S61[i32(2)].xyz)) * ((vec3<f32>(0) - (origin_0))))), (card_1.y) > 0.5f) * vec2<f32>(_S63), vec2<f32>((_S63 - 0.00100000004749745f))));
            var side_0 : f32 = 1.0f / _S63;
            var _S64 : vec4<f32> = vec4<f32>(origin_0 + vec3<f32>(input_1.position_1.xy * vec2<f32>(mean_scale_0(_S61)), 0.0f), 1.0f);
            result_2.normal_5 = vec3<f32>(0.0f, 0.0f, 1.0f);
            var _S65 : f32 = card_1.z;
            result_2.uv_4 = cell_2 * vec2<f32>(side_0) + vec2<f32>(_S65) + input_1.uv_0 * vec2<f32>((side_0 - 2.0f * _S65));
            placed_0 = _S64;
        }
        else
        {
            placed_0 = _S62;
        }
    }
    else
    {
        placed_0 = _S62;
    }
    var _S66 : vec3<f32> = placed_0.xyz;
    result_2.eye_0 = _S66;
    result_2.clip_0 = (((placed_0) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    if((mapping_0.layer_generator_0.x) > u32(0))
    {
        var own_0 : LocalFrame_0;
        own_0.position_8 = input_1.position_1;
        own_0.normal_11 = input_1.normal_1;
        own_0.eye_2 = local_eye_0();
        result_2.uv_4 = tex_gen_make_0(mapping_0.layer_generator_0.x, mapping_0.layer_generator_parameters_0[i32(0)], mapping_0.layer_generator_parameters_0[i32(1)], own_0, _S66, normalize(result_2.normal_5)).xy;
    }
    result_2.color_5 = input_1.color_1;
    var tangent_4 : vec3<f32> = (((vec4<f32>(input_1.tangent_0.xyz, 0.0f)) * (_S61))).xyz;
    var length_of_0 : f32 = length(tangent_4);
    if(length_of_0 > 0.0f)
    {
        unit_0 = tangent_4 / vec3<f32>(length_of_0);
    }
    else
    {
        unit_0 = _S59;
    }
    result_2.tangent_2 = vec4<f32>(unit_0, input_1.tangent_0.w);
    result_2.uv1_2 = input_1.uv1_0;
    result_2.uv3_2 = input_1.uv3_0;
    result_2.instance_0 = _S57;
    result_2.local_0 = input_1.position_1;
    result_2.fog_depth_2 = input_1.fog_depth_0;
    return result_2;
}

@vertex
fn vertex_main( _S67 : vertexInput_0) -> VertexOutput_0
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
    var _S68 : array<f32, i32(4)>;
    _S2(&(_S68));
    zone_share_0 = _S68;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S69 : VertexInput_0 = VertexInput_0( _S67.position_9, _S67.normal_12, _S67.uv_7, _S67.color_7 );
    return place_0(plain_input_0(_S69), u32(0));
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
fn vertex_mapped( _S70 : vertexInput_1) -> VertexOutput_0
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
    var _S71 : array<f32, i32(4)>;
    _S2(&(_S71));
    zone_share_0 = _S71;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S72 : MappedInput_0 = MappedInput_0( _S70.position_10, _S70.normal_13, _S70.uv_8, _S70.color_8, _S70.tangent_5, _S70.uv1_4, _S70.uv3_4, _S70.fog_depth_4 );
    return place_0(_S72, u32(0));
}

struct vertexInput_2
{
    @location(0) position_11 : vec3<f32>,
    @location(1) normal_14 : vec3<f32>,
    @location(2) uv_9 : vec2<f32>,
    @location(3) color_9 : vec4<f32>,
};

fn local_eye_1( _S73 : u32) -> vec3<f32>
{
    var _S74 : mat4x4<f32> = mat4x4<f32>(instances_0[_S73].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S73].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S73].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S73].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S73].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S73].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S73].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S73].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S73].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S73].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S73].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S73].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S73].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S73].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S73].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S73].model_view_0.data_2[i32(3)][i32(3)]);
    return (vec3<f32>(0) - ((((move_of_0(_S74)) * (inverse3_0(mat3x3<f32>(_S74[i32(0)].xyz, _S74[i32(1)].xyz, _S74[i32(2)].xyz)))))));
}

fn place_1( _S75 : MappedInput_0,  _S76 : u32,  _S77 : u32) -> VertexOutput_0
{
    var input_2 : MappedInput_0 = _S75;
    var _S78 : vec4<f32> = vec4<f32>(0.0f);
    var _S79 : vec3<f32> = vec3<f32>(0.0f);
    var _S80 : vec2<f32> = vec2<f32>(0.0f);
    var result_3 : VertexOutput_0 = VertexOutput_x24init_0(_S78, _S79, _S79, _S80, _S78, _S78, _S80, u32(0), _S78, _S79, 0.0f, _S80, _S78);
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var state_1 : u32 = u32(instances_0[_S76].scope_0.y + 0.5f);
        var moved_1 : Waved_0 = waved_0(input_2.position_1, input_2.normal_1, draw_states_0[state_1].wave0_0, draw_states_0[state_1].wave1_0, draw_states_0[state_1].wave2_0, draw_states_0[state_1].wave3_0);
        result_3.surface_0 = input_2.position_1.xz;
        input_2.position_1 = moved_1.position_5;
        input_2.normal_1 = moved_1.normal_7;
    }
    var _S81 : mat4x4<f32> = mat4x4<f32>(instances_0[_S76].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S76].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S76].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S76].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S76].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S76].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S76].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S76].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S76].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S76].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S76].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S76].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S76].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S76].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S76].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S76].model_view_0.data_2[i32(3)][i32(3)]);
    var _S82 : vec4<f32> = (((vec4<f32>(input_2.position_1, 1.0f)) * (_S81)));
    var turned_1 : vec3<f32> = (((vec4<f32>(input_2.normal_1, 0.0f)) * (mat4x4<f32>(instances_0[_S76].normal_matrix_0.data_2[i32(0)][i32(0)], instances_0[_S76].normal_matrix_0.data_2[i32(1)][i32(0)], instances_0[_S76].normal_matrix_0.data_2[i32(2)][i32(0)], instances_0[_S76].normal_matrix_0.data_2[i32(3)][i32(0)], instances_0[_S76].normal_matrix_0.data_2[i32(0)][i32(1)], instances_0[_S76].normal_matrix_0.data_2[i32(1)][i32(1)], instances_0[_S76].normal_matrix_0.data_2[i32(2)][i32(1)], instances_0[_S76].normal_matrix_0.data_2[i32(3)][i32(1)], instances_0[_S76].normal_matrix_0.data_2[i32(0)][i32(2)], instances_0[_S76].normal_matrix_0.data_2[i32(1)][i32(2)], instances_0[_S76].normal_matrix_0.data_2[i32(2)][i32(2)], instances_0[_S76].normal_matrix_0.data_2[i32(3)][i32(2)], instances_0[_S76].normal_matrix_0.data_2[i32(0)][i32(3)], instances_0[_S76].normal_matrix_0.data_2[i32(1)][i32(3)], instances_0[_S76].normal_matrix_0.data_2[i32(2)][i32(3)], instances_0[_S76].normal_matrix_0.data_2[i32(3)][i32(3)])))).xyz;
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
        var card_2 : vec4<f32> = draw_states_0[u32(instances_0[_S76].scope_0.y + 0.5f)].card_0;
        var _S83 : f32 = draw_states_0[u32(instances_0[_S76].scope_0.y + 0.5f)].card_0.x;
        if(_S83 > 0.0f)
        {
            var origin_1 : vec3<f32> = move_of_0(_S81);
            var cell_3 : vec2<f32> = floor(min(octahedral_uv_0((((mat3x3<f32>(_S81[i32(0)].xyz, _S81[i32(1)].xyz, _S81[i32(2)].xyz)) * ((vec3<f32>(0) - (origin_1))))), (card_2.y) > 0.5f) * vec2<f32>(_S83), vec2<f32>((_S83 - 0.00100000004749745f))));
            var side_1 : f32 = 1.0f / _S83;
            var _S84 : vec4<f32> = vec4<f32>(origin_1 + vec3<f32>(input_2.position_1.xy * vec2<f32>(mean_scale_0(_S81)), 0.0f), 1.0f);
            result_3.normal_5 = vec3<f32>(0.0f, 0.0f, 1.0f);
            var _S85 : f32 = card_2.z;
            result_3.uv_4 = cell_3 * vec2<f32>(side_1) + vec2<f32>(_S85) + input_2.uv_0 * vec2<f32>((side_1 - 2.0f * _S85));
            placed_1 = _S84;
        }
        else
        {
            placed_1 = _S82;
        }
    }
    else
    {
        placed_1 = _S82;
    }
    var _S86 : vec3<f32> = placed_1.xyz;
    result_3.eye_0 = _S86;
    result_3.clip_0 = (((placed_1) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    if((mapping_0.layer_generator_0.x) > u32(0))
    {
        var own_1 : LocalFrame_0;
        own_1.position_8 = input_2.position_1;
        own_1.normal_11 = input_2.normal_1;
        own_1.eye_2 = local_eye_1(_S76);
        result_3.uv_4 = tex_gen_make_0(mapping_0.layer_generator_0.x, mapping_0.layer_generator_parameters_0[i32(0)], mapping_0.layer_generator_parameters_0[i32(1)], own_1, _S86, normalize(result_3.normal_5)).xy;
    }
    result_3.color_5 = input_2.color_1;
    var tangent_6 : vec3<f32> = (((vec4<f32>(input_2.tangent_0.xyz, 0.0f)) * (_S81))).xyz;
    var length_of_1 : f32 = length(tangent_6);
    if(length_of_1 > 0.0f)
    {
        unit_1 = tangent_6 / vec3<f32>(length_of_1);
    }
    else
    {
        unit_1 = _S79;
    }
    result_3.tangent_2 = vec4<f32>(unit_1, input_2.tangent_0.w);
    result_3.uv1_2 = input_2.uv1_0;
    result_3.uv3_2 = input_2.uv3_0;
    result_3.instance_0 = _S77;
    result_3.local_0 = input_2.position_1;
    result_3.fog_depth_2 = input_2.fog_depth_0;
    return result_3;
}

@vertex
fn vertex_instanced( _S87 : vertexInput_2, @builtin(instance_index) instance_2 : u32) -> VertexOutput_0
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
    var _S88 : array<f32, i32(4)>;
    _S2(&(_S88));
    zone_share_0 = _S88;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S89 : VertexInput_0 = VertexInput_0( _S87.position_11, _S87.normal_14, _S87.uv_9, _S87.color_9 );
    return place_1(plain_input_0(_S89), instance_2, instance_2);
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
fn vertex_instanced_mapped( _S90 : vertexInput_3, @builtin(instance_index) instance_3 : u32) -> VertexOutput_0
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
    var _S91 : array<f32, i32(4)>;
    _S2(&(_S91));
    zone_share_0 = _S91;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S92 : MappedInput_0 = MappedInput_0( _S90.position_12, _S90.normal_15, _S90.uv_10, _S90.color_10, _S90.tangent_7, _S90.uv1_5, _S90.uv3_5, _S90.fog_depth_5 );
    return place_1(_S92, instance_3, instance_3);
}

struct vertexInput_4
{
    @location(0) position_13 : vec3<f32>,
    @location(1) normal_16 : vec3<f32>,
    @location(2) uv_11 : vec2<f32>,
    @location(3) color_11 : vec4<f32>,
};

@vertex
fn vertex_pick( _S93 : vertexInput_4, @builtin(instance_index) instance_4 : u32) -> VertexOutput_0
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
    var _S94 : array<f32, i32(4)>;
    _S2(&(_S94));
    zone_share_0 = _S94;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S95 : VertexInput_0 = VertexInput_0( _S93.position_13, _S93.normal_16, _S93.uv_11, _S93.color_11 );
    return place_0(plain_input_0(_S95), instance_4);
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
fn vertex_pick_mapped( _S96 : vertexInput_5, @builtin(instance_index) instance_5 : u32) -> VertexOutput_0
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
    var _S97 : array<f32, i32(4)>;
    _S2(&(_S97));
    zone_share_0 = _S97;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S98 : MappedInput_0 = MappedInput_0( _S96.position_14, _S96.normal_17, _S96.uv_12, _S96.color_12, _S96.tangent_8, _S96.uv1_6, _S96.uv3_6, _S96.fog_depth_6 );
    return place_0(_S98, instance_5);
}

fn skin_of_0( joints_0 : vec4<f32>,  weights_0 : vec4<f32>,  first_0 : u32) -> mat4x4<f32>
{
    var _S99 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(3)]);
    var _S100 : mat4x4<f32> = mat4x4<f32>(weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x);
    var _S101 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(3)]);
    var _S102 : mat4x4<f32> = mat4x4<f32>(weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y);
    var _S103 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(3)]);
    var _S104 : mat4x4<f32> = mat4x4<f32>(weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z);
    var _S105 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(3)]);
    var _S106 : mat4x4<f32> = mat4x4<f32>(weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w);
    return mat4x4<f32>(_S100[0] * _S99[0], _S100[1] * _S99[1], _S100[2] * _S99[2], _S100[3] * _S99[3]) + mat4x4<f32>(_S102[0] * _S101[0], _S102[1] * _S101[1], _S102[2] * _S101[2], _S102[3] * _S101[3]) + mat4x4<f32>(_S104[0] * _S103[0], _S104[1] * _S103[1], _S104[2] * _S103[2], _S104[3] * _S103[3]) + mat4x4<f32>(_S106[0] * _S105[0], _S106[1] * _S105[1], _S106[2] * _S105[2], _S106[3] * _S105[3]);
}

fn skin_normal_0( skin_0 : mat4x4<f32>,  normal_18 : vec3<f32>) -> vec3<f32>
{
    var a_0 : vec3<f32> = skin_0[i32(0)].xyz;
    var b_0 : vec3<f32> = skin_0[i32(1)].xyz;
    var c_1 : vec3<f32> = skin_0[i32(2)].xyz;
    var cofactor_0 : mat3x3<f32> = mat3x3<f32>(cross(b_0, c_1), cross(c_1, a_0), cross(a_0, b_0));
    var turned_2 : vec3<f32> = (((normal_18) * (cofactor_0)));
    var turned_3 : vec3<f32>;
    if((dot(a_0, cofactor_0[i32(0)])) < 0.0f)
    {
        turned_3 = (vec3<f32>(0) - (turned_2));
    }
    else
    {
        turned_3 = turned_2;
    }
    if((dot(turned_3, turned_3)) > 9.99999968265522539e-21f)
    {
        turned_3 = normalize(turned_3);
    }
    else
    {
        turned_3 = normal_18;
    }
    return turned_3;
}

struct vertexInput_6
{
    @location(0) position_15 : vec3<f32>,
    @location(1) normal_19 : vec3<f32>,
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
     normal_20 : vec3<f32>,
     uv_14 : vec2<f32>,
     color_14 : vec4<f32>,
     tangent_10 : vec4<f32>,
     uv1_8 : vec2<f32>,
     uv3_8 : vec4<f32>,
     fog_depth_8 : f32,
     joints_2 : vec4<f32>,
     weights_2 : vec4<f32>,
};

fn pose_of_0( _S107 : SkinnedInput_0) -> MappedInput_0
{
    var posed_0 : MappedInput_0 = MappedInput_x24init_0(_S107.position_16, _S107.normal_20, _S107.uv_14, _S107.color_14, _S107.tangent_10, _S107.uv1_8, _S107.uv3_8, _S107.fog_depth_8);
    var _S108 : f32 = object_0.scope_0.w;
    if(_S108 > 0.0f)
    {
        var skin_1 : mat4x4<f32> = skin_of_0(_S107.joints_2, _S107.weights_2, u32(_S108) - u32(1));
        var _S109 : mat3x3<f32> = mat3x3<f32>(skin_1[i32(0)].xyz, skin_1[i32(1)].xyz, skin_1[i32(2)].xyz);
        posed_0.position_1 = (((vec4<f32>(_S107.position_16, 1.0f)) * (skin_1))).xyz;
        posed_0.normal_1 = skin_normal_0(skin_1, _S107.normal_20);
        posed_0.tangent_0 = vec4<f32>((((_S107.tangent_10.xyz) * (_S109))), _S107.tangent_10.w);
    }
    return posed_0;
}

@vertex
fn vertex_skinned( _S110 : vertexInput_6) -> VertexOutput_0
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S112 : SkinnedInput_0 = SkinnedInput_0( _S110.position_15, _S110.normal_19, _S110.uv_13, _S110.color_13, _S110.tangent_9, _S110.uv1_7, _S110.uv3_7, _S110.fog_depth_7, _S110.joints_1, _S110.weights_1 );
    return place_0(pose_of_0(_S112), u32(0));
}

struct vertexInput_7
{
    @location(0) position_17 : vec3<f32>,
    @location(1) normal_21 : vec3<f32>,
    @location(2) uv_15 : vec2<f32>,
    @location(3) color_15 : vec4<f32>,
    @location(4) tangent_11 : vec4<f32>,
    @location(5) uv1_9 : vec2<f32>,
    @location(6) uv3_9 : vec4<f32>,
    @location(9) fog_depth_9 : f32,
    @location(7) joints_3 : vec4<f32>,
    @location(8) weights_3 : vec4<f32>,
};

fn pose_of_1( _S113 : SkinnedInput_0,  _S114 : u32) -> MappedInput_0
{
    var posed_1 : MappedInput_0 = MappedInput_x24init_0(_S113.position_16, _S113.normal_20, _S113.uv_14, _S113.color_14, _S113.tangent_10, _S113.uv1_8, _S113.uv3_8, _S113.fog_depth_8);
    var _S115 : f32 = instances_0[_S114].scope_0.w;
    if(_S115 > 0.0f)
    {
        var skin_2 : mat4x4<f32> = skin_of_0(_S113.joints_2, _S113.weights_2, u32(_S115) - u32(1));
        var _S116 : mat3x3<f32> = mat3x3<f32>(skin_2[i32(0)].xyz, skin_2[i32(1)].xyz, skin_2[i32(2)].xyz);
        posed_1.position_1 = (((vec4<f32>(_S113.position_16, 1.0f)) * (skin_2))).xyz;
        posed_1.normal_1 = skin_normal_0(skin_2, _S113.normal_20);
        posed_1.tangent_0 = vec4<f32>((((_S113.tangent_10.xyz) * (_S116))), _S113.tangent_10.w);
    }
    return posed_1;
}

@vertex
fn vertex_skinned_instanced( _S117 : vertexInput_7, @builtin(instance_index) instance_6 : u32) -> VertexOutput_0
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
    var _S118 : array<f32, i32(4)>;
    _S2(&(_S118));
    zone_share_0 = _S118;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S119 : SkinnedInput_0 = SkinnedInput_0( _S117.position_17, _S117.normal_21, _S117.uv_15, _S117.color_15, _S117.tangent_11, _S117.uv1_9, _S117.uv3_9, _S117.fog_depth_9, _S117.joints_3, _S117.weights_3 );
    return place_1(pose_of_1(_S119, instance_6), instance_6, instance_6);
}

struct vertexInput_8
{
    @location(0) position_18 : vec3<f32>,
    @location(1) normal_22 : vec3<f32>,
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
fn vertex_skinned_pick( _S120 : vertexInput_8, @builtin(instance_index) instance_7 : u32) -> VertexOutput_0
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
    var _S121 : array<f32, i32(4)>;
    _S2(&(_S121));
    zone_share_0 = _S121;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S122 : SkinnedInput_0 = SkinnedInput_0( _S120.position_18, _S120.normal_22, _S120.uv_16, _S120.color_16, _S120.tangent_12, _S120.uv1_10, _S120.uv3_10, _S120.fog_depth_10, _S120.joints_4, _S120.weights_4 );
    return place_0(pose_of_0(_S122), instance_7);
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

fn wire_input_0( at_6 : u32,  position_20 : vec3<f32>,  normal_23 : vec3<f32>) -> MappedInput_0
{
    return unmapped_0(position_20, normal_23, vec2<f32>(wire_vertices_0[at_6 + u32(6)], wire_vertices_0[at_6 + u32(7)]), vec4<f32>(wire_vertices_0[at_6 + u32(8)], wire_vertices_0[at_6 + u32(9)], wire_vertices_0[at_6 + u32(10)], wire_vertices_0[at_6 + u32(11)]));
}

fn wire_wound_away_0( a_1 : vec3<f32>,  b_1 : vec3<f32>,  c_2 : vec3<f32>) -> bool
{
    var winding_0 : f32 = mapping_0.x3d_1.w;
    if(winding_0 == 0.0f)
    {
        return false;
    }
    var ea_0 : vec3<f32> = (((vec4<f32>(a_1, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    return (dot(cross((((vec4<f32>(b_1, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz - ea_0, (((vec4<f32>(c_2, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz - ea_0), (vec3<f32>(0) - (ea_0))) * winding_0) <= 0.0f;
}

fn wire_posed_vertex_0( face_2 : u32,  corner_2 : u32) -> VertexOutput_0
{
    var vertex_3 : u32 = wire_indices_0[u32(3) * face_2 + corner_2];
    var at_7 : u32 = vertex_3 * u32(12);
    var turned_4 : vec3<f32> = wire_normal_0(at_7);
    var turned_5 : vec3<f32>;
    if((object_0.scope_0.w) > 0.0f)
    {
        var joints_9 : vec4<f32>;
        var weights_9 : vec4<f32>;
        wire_joints_1(vertex_3, &(joints_9), &(weights_9));
        turned_5 = skin_normal_0(skin_of_0(joints_9, weights_9, u32(object_0.scope_0.w) - u32(1)), turned_4);
    }
    else
    {
        turned_5 = turned_4;
    }
    var result_4 : VertexOutput_0 = place_0(wire_input_0(at_7, wire_posed_position_0(face_2, corner_2), turned_5), u32(0));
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
    var _S123 : array<f32, i32(4)>;
    _S2(&(_S123));
    zone_share_0 = _S123;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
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
    var _S124 : array<f32, i32(4)>;
    _S2(&(_S124));
    zone_share_0 = _S124;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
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
    var _S125 : array<f32, i32(4)>;
    _S2(&(_S125));
    zone_share_0 = _S125;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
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
    var _S126 : array<f32, i32(4)>;
    _S2(&(_S126));
    zone_share_0 = _S126;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_vertex_0(face_8, index_4);
}

fn far_clip_0( position_21 : vec3<f32>) -> vec4<f32>
{
    var clip_2 : vec4<f32> = (((vec4<f32>(position_21, 1.0f)) * ((((mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)])))))));
    var _S127 : f32 = clip_2.w;
    return vec4<f32>(clip_2.x, clip_2.y, _S127, _S127);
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
fn background_vertex( _S128 : vertexInput_9) -> BackgroundOutput_0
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_6 : BackgroundOutput_0;
    result_6.clip_3 = far_clip_0(_S128.position_22);
    result_6.color_17 = _S128.color_18;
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
    var _S130 : f32 = min(input_3.x, min(input_3.y, input_3.z));
    var offset_0 : f32;
    if(_S130 < 0.07999999821186066f)
    {
        offset_0 = _S130 - 6.25f * _S130 * _S130;
    }
    else
    {
        offset_0 = 0.03999999910593033f;
    }
    var color_19 : vec3<f32> = input_3 - vec3<f32>(offset_0);
    var _S131 : f32 = max(color_19.x, max(color_19.y, color_19.z));
    if(_S131 < 0.75999999046325684f)
    {
        return color_19;
    }
    var new_peak_0 : f32 = 1.0f - 0.0576000027358532f / (_S131 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_19 * vec3<f32>((new_peak_0 / _S131)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S131 - new_peak_0) + 1.0f))));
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

fn srgb_to_linear_0( c_3 : vec3<f32>) -> vec3<f32>
{
    return select(pow((c_3 + vec3<f32>(0.05499999970197678f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.40000009536743164f)), c_3 / vec3<f32>(12.92000007629394531f), c_3 <= vec3<f32>(0.04044999927282333f));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_1 : i32) -> vec3<f32>
{
    var _S132 : vec3<f32> = vec3<f32>(0.0f);
    var _S133 : vec3<f32> = vec3<f32>(1.0f);
    var y_0 : vec3<f32> = clamp(shown_0, _S132, _S133);
    if(code_1 == i32(1))
    {
        var y_1 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.43000006675720215f) * y_1 - vec3<f32>(2.50999999046325684f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * y_1 - vec3<f32>(0.02999999932944775f);
        return ((vec3<f32>(0) - (qb_0)) - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * y_1), _S132))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S134 : bool;
    if(code_1 == i32(2))
    {
        _S134 = true;
    }
    else
    {
        _S134 = code_1 == i32(3);
    }
    if(_S134)
    {
        var f_1 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.05926869064569473f, 0.00596190104261041f, 0.31118676066398621f, 0.93143647909164429f, 0.06392901390790939f, 0.04577545821666718f, 0.00929491594433784f, 0.9301183819770813f)) * (y_0))), _S132, _S133);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_1;
        var qb_1 : vec3<f32> = vec3<f32>(0.02457859925925732f) - vec3<f32>(0.43295100331306458f) * f_1;
        var x_4 : vec3<f32> = (((mat3x3<f32>(1.76474094390869141f, -0.14702785015106201f, -0.03633683174848557f, -0.67577767372131348f, 1.16025149822235107f, -0.16243644058704376f, -0.08896329253911972f, -0.01322366017848253f, 1.19877326488494873f)) * (((vec3<f32>(0) - (qb_1)) + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * (vec3<f32>(0) - (vec3<f32>(0.0000905370034161f) + vec3<f32>(0.23808099329471588f) * f_1)), _S132))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_1 == i32(3))
        {
            return x_4 * vec3<f32>(0.60000002384185791f);
        }
        return x_4;
    }
    if(code_1 == i32(4))
    {
        var y_2 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var _S135 : f32 = max(y_2.x, max(y_2.y, y_2.z));
        var color_20 : vec3<f32>;
        if(_S135 >= 0.75999999046325684f)
        {
            var peak_0 : f32 = 0.0576000027358532f / (1.0f - _S135) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S135) + 1.0f);
            color_20 = (y_2 - vec3<f32>((g_0 * _S135))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S135));
        }
        else
        {
            color_20 = y_2;
        }
        var _S136 : f32 = max(min(color_20.x, min(color_20.y, color_20.z)), 0.0f);
        var _S137 : f32 = _S136 + 0.03999999910593033f;
        var original_0 : f32;
        if(_S136 < 0.03999999910593033f)
        {
            original_0 = sqrt(_S136 / 6.25f);
        }
        else
        {
            original_0 = _S137;
        }
        return color_20 + vec3<f32>((original_0 - _S136));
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
fn background_fragment( _S138 : pixelInput_0, @invariant @builtin(position) clip_4 : vec4<f32>) -> pixelOutput_1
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S140 : pixelOutput_1 = pixelOutput_1( vec4<f32>(displayed_x3d_0(_S138.color_22), object_0.base_color_0.w) );
    return _S140;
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
fn face_vertex( _S141 : vertexInput_10) -> FaceOutput_0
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_7 : FaceOutput_0;
    result_7.clip_5 = far_clip_0(_S141.position_23);
    result_7.uv_17 = _S141.uv_18;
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
fn face_fragment( _S143 : pixelInput_1, @invariant @builtin(position) clip_6 : vec4<f32>) -> pixelOutput_2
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
    var _S144 : array<f32, i32(4)>;
    _S2(&(_S144));
    zone_share_0 = _S144;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var texel_0 : vec4<f32> = (textureSample((base_texture_0), (base_sampler_0), (_S143.uv_19)));
    var _S145 : pixelOutput_2 = pixelOutput_2( vec4<f32>(displayed_x3d_0(texel_0.xyz), texel_0.w) );
    return _S145;
}

struct PanoramaOutput_0
{
    @invariant @builtin(position) clip_7 : vec4<f32>,
    @location(0) direction_4 : vec3<f32>,
};

struct vertexInput_11
{
    @location(0) position_24 : vec3<f32>,
};

@vertex
fn panorama_vertex( _S146 : vertexInput_11) -> PanoramaOutput_0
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
    var _S147 : array<f32, i32(4)>;
    _S2(&(_S147));
    zone_share_0 = _S147;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_8 : PanoramaOutput_0;
    result_8.clip_7 = far_clip_0(_S146.position_24);
    result_8.direction_4 = _S146.position_24;
    return result_8;
}

fn srgb_encode_0( value_0 : vec3<f32>) -> vec3<f32>
{
    var c_4 : vec3<f32> = clamp(value_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(vec3<f32>(1.0549999475479126f) * pow(c_4, vec3<f32>(0.4166666567325592f)) - vec3<f32>(0.05499999970197678f), c_4 * vec3<f32>(12.92000007629394531f), c_4 <= vec3<f32>(0.00313080009073019f));
}

struct pixelOutput_3
{
    @location(0) output_4 : vec4<f32>,
};

struct pixelInput_2
{
    @location(0) direction_5 : vec3<f32>,
};

@fragment
fn panorama_fragment( _S148 : pixelInput_2, @invariant @builtin(position) clip_8 : vec4<f32>) -> pixelOutput_3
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
    var _S149 : array<f32, i32(4)>;
    _S2(&(_S149));
    zone_share_0 = _S149;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var d_1 : vec3<f32> = normalize(_S148.direction_5);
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
    var _S150 : pixelOutput_3 = pixelOutput_3( vec4<f32>(color_24, 1.0f) );
    return _S150;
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
fn line_vertex( _S151 : vertexInput_12) -> LineOutput_0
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var placed_2 : vec4<f32> = (((vec4<f32>(_S151.position_25, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_9 : LineOutput_0;
    result_9.clip_9 = (((placed_2) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    result_9.color_26 = _S151.color_27;
    result_9.eye_3 = placed_2.xyz;
    result_9.local_3 = _S151.position_25;
    return result_9;
}

fn point_square_0( corner_5 : u32,  position_26 : vec3<f32>) -> vec4<f32>
{
    var placed_3 : vec4<f32> = (((vec4<f32>(position_26, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var clip_10 : vec4<f32> = (((placed_3) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var distance_to_0 : f32 = length(placed_3.xyz);
    var a_2 : vec3<f32> = object_0.params_0.xyz;
    var divisor_0 : f32 = a_2.x + a_2.y * distance_to_0 + a_2.z * distance_to_0 * distance_to_0;
    var _S153 : f32 = object_0.emissive_0.z;
    var size_0 : f32;
    if(divisor_0 > 0.0f)
    {
        size_0 = object_0.emissive_0.x / divisor_0;
    }
    else
    {
        size_0 = _S153;
    }
    var _S154 : f32 = clip_10.w;
    return vec4<f32>(clip_10.xy + QUAD_CORNERS_0[corner_5] * vec2<f32>(clamp(size_0, object_0.emissive_0.y, object_0.emissive_0.z)) * vec2<f32>(2.0f) / frame_0.extras_0.yz * vec2<f32>(_S154), clip_10.z, _S154);
}

struct vertexInput_13
{
    @location(0) position_27 : vec3<f32>,
    @location(1) color_28 : vec3<f32>,
};

@vertex
fn point_vertex( _S155 : vertexInput_13, @builtin(vertex_index) corner_6 : u32) -> LineOutput_0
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_10 : LineOutput_0;
    result_10.clip_9 = point_square_0(corner_6, _S155.position_27);
    result_10.color_26 = _S155.color_28;
    result_10.eye_3 = (((vec4<f32>(_S155.position_27, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    result_10.local_3 = _S155.position_27;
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
     wave2_0 : vec4<f32>,
     wave3_0 : vec4<f32>,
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
    var _S157 : bool;
    if(mode_1 <= i32(0))
    {
        _S157 = true;
    }
    else
    {
        _S157 = density_0 <= 0.0f;
    }
    if(_S157)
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

fn clip_by_planes_1( _S158 : u32,  _S159 : u32,  _S160 : vec3<f32>)
{
    var plane_1 : u32 = u32(0);
    for(;;)
    {
        if(plane_1 < _S159)
        {
        }
        else
        {
            break;
        }
        if((dot(draw_states_0[_S158].planes_0[plane_1], vec4<f32>(_S160, 1.0f))) < 0.0f)
        {
            discard;
        }
        plane_1 = plane_1 + u32(1);
    }
    return;
}

@fragment
fn line_fragment( _S161 : pixelInput_3, @invariant @builtin(position) clip_11 : vec4<f32>) -> pixelOutput_4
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
    var _S162 : array<f32, i32(4)>;
    _S2(&(_S162));
    zone_share_0 = _S162;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S163 : u32 = u32(object_0.scope_0.y + 0.5f);
        if(((FEATURES_0 & (u32(2)))) != u32(0))
        {
            clip_by_planes_1(_S163, u32(draw_states_0[_S163].flags_1.z + 0.5f), _S161.local_5);
        }
        local_fog_mode_0 = draw_states_0[_S163].flags_1.x;
        local_fog_0 = draw_states_0[_S163].fog_1;
    }
    var _S164 : pixelOutput_4 = pixelOutput_4( vec4<f32>(displayed_x3d_0(x3d_fogged_0(_S161.color_30, length(_S161.eye_4))), 1.0f) );
    return _S164;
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
fn shadow_vertex( _S165 : vertexInput_14) -> vertexOutput_1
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
    var _S166 : array<f32, i32(4)>;
    _S2(&(_S166));
    zone_share_0 = _S166;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S167 : vertexOutput_1 = vertexOutput_1( caster_clip_0(_S165.position_29) );
    return _S167;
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
fn shadow_instanced_vertex( _S168 : vertexInput_15, @builtin(instance_index) instance_8 : u32) -> vertexOutput_2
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
    var _S169 : array<f32, i32(4)>;
    _S2(&(_S169));
    zone_share_0 = _S169;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S170 : CasterView_std430_0 = caster_views_0[instance_8];
    var _S171 : vertexOutput_2 = vertexOutput_2( (((vec4<f32>(_S168.position_30, 1.0f)) * ((((mat4x4<f32>(_S170.view_0.data_2[i32(0)][i32(0)], _S170.view_0.data_2[i32(1)][i32(0)], _S170.view_0.data_2[i32(2)][i32(0)], _S170.view_0.data_2[i32(3)][i32(0)], _S170.view_0.data_2[i32(0)][i32(1)], _S170.view_0.data_2[i32(1)][i32(1)], _S170.view_0.data_2[i32(2)][i32(1)], _S170.view_0.data_2[i32(3)][i32(1)], _S170.view_0.data_2[i32(0)][i32(2)], _S170.view_0.data_2[i32(1)][i32(2)], _S170.view_0.data_2[i32(2)][i32(2)], _S170.view_0.data_2[i32(3)][i32(2)], _S170.view_0.data_2[i32(0)][i32(3)], _S170.view_0.data_2[i32(1)][i32(3)], _S170.view_0.data_2[i32(2)][i32(3)], _S170.view_0.data_2[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))))))) );
    return _S171;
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
fn shadow_skinned_instanced_vertex( _S172 : vertexInput_16, @builtin(instance_index) instance_9 : u32) -> vertexOutput_3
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var record_0 : CasterView_std430_0 = caster_views_0[instance_9];
    var _S174 : f32 = record_0.joint_0.x;
    var posed_2 : vec3<f32>;
    if(_S174 > 0.0f)
    {
        posed_2 = (((vec4<f32>(_S172.position_31, 1.0f)) * (skin_of_0(_S172.joints_10, _S172.weights_10, u32(_S174) - u32(1))))).xyz;
    }
    else
    {
        posed_2 = _S172.position_31;
    }
    var _S175 : vertexOutput_3 = vertexOutput_3( (((vec4<f32>(posed_2, 1.0f)) * ((((mat4x4<f32>(record_0.view_0.data_2[i32(0)][i32(0)], record_0.view_0.data_2[i32(1)][i32(0)], record_0.view_0.data_2[i32(2)][i32(0)], record_0.view_0.data_2[i32(3)][i32(0)], record_0.view_0.data_2[i32(0)][i32(1)], record_0.view_0.data_2[i32(1)][i32(1)], record_0.view_0.data_2[i32(2)][i32(1)], record_0.view_0.data_2[i32(3)][i32(1)], record_0.view_0.data_2[i32(0)][i32(2)], record_0.view_0.data_2[i32(1)][i32(2)], record_0.view_0.data_2[i32(2)][i32(2)], record_0.view_0.data_2[i32(3)][i32(2)], record_0.view_0.data_2[i32(0)][i32(3)], record_0.view_0.data_2[i32(1)][i32(3)], record_0.view_0.data_2[i32(2)][i32(3)], record_0.view_0.data_2[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))))))) );
    return _S175;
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
fn shadow_skinned_vertex( _S176 : vertexInput_17) -> vertexOutput_4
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S178 : vertexOutput_4 = vertexOutput_4( caster_clip_0(posed_position_0(_S176.position_33, _S176.joints_12, _S176.weights_12)) );
    return _S178;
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
fn shadow_waved_vertex( _S179 : vertexInput_18) -> vertexOutput_5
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var state_3 : u32 = u32(object_0.scope_0.y + 0.5f);
    var _S181 : vertexOutput_5 = vertexOutput_5( caster_clip_0(waved_0(_S179.position_34, vec3<f32>(0.0f, 1.0f, 0.0f), draw_states_0[state_3].wave0_0, draw_states_0[state_3].wave1_0, draw_states_0[state_3].wave2_0, draw_states_0[state_3].wave3_0).position_5) );
    return _S181;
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
fn shadow_clipped_vertex( _S182 : vertexInput_19) -> ShadowClipped_0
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return shadow_clipped_0(_S182.position_36);
}

struct vertexInput_20
{
    @location(0) position_37 : vec3<f32>,
    @location(7) joints_13 : vec4<f32>,
    @location(8) weights_13 : vec4<f32>,
};

@vertex
fn shadow_skinned_clipped_vertex( _S184 : vertexInput_20) -> ShadowClipped_0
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
    var _S185 : array<f32, i32(4)>;
    _S2(&(_S185));
    zone_share_0 = _S185;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return shadow_clipped_0(posed_position_0(_S184.position_37, _S184.joints_13, _S184.weights_13));
}

struct pixelInput_4
{
    @location(0) local_7 : vec3<f32>,
};

@fragment
fn shadow_clipped_fragment( _S186 : pixelInput_4, @invariant @builtin(position) clip_13 : vec4<f32>)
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
    var _S187 : array<f32, i32(4)>;
    _S2(&(_S187));
    zone_share_0 = _S187;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S188 : u32 = u32(object_0.scope_0.y + 0.5f);
    clip_by_planes_1(_S188, u32(draw_states_0[_S188].flags_1.z + 0.5f), _S186.local_7);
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
fn shadow_point_vertex( _S189 : vertexInput_21, @builtin(vertex_index) corner_7 : u32) -> vertexOutput_6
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
    var _S190 : array<f32, i32(4)>;
    _S2(&(_S190));
    zone_share_0 = _S190;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S191 : vertexOutput_6 = vertexOutput_6( point_square_0(corner_7, _S189.position_38) );
    return _S191;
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
fn pick_line_vertex( _S192 : vertexInput_22) -> vertexOutput_7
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
    var _S193 : array<f32, i32(4)>;
    _S2(&(_S193));
    zone_share_0 = _S193;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S194 : vertexOutput_7 = vertexOutput_7( caster_clip_0(_S192.position_39) );
    return _S194;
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
fn pick_point_vertex( _S195 : vertexInput_23, @builtin(vertex_index) corner_8 : u32) -> vertexOutput_8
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
    var _S196 : array<f32, i32(4)>;
    _S2(&(_S196));
    zone_share_0 = _S196;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S197 : vertexOutput_8 = vertexOutput_8( point_square_0(corner_8, _S195.position_40) );
    return _S197;
}

struct LitStreamOutput_0
{
    @invariant @builtin(position) clip_14 : vec4<f32>,
    @location(0) color_31 : vec3<f32>,
    @location(1) eye_5 : vec3<f32>,
    @location(2) local_8 : vec3<f32>,
    @location(3) normal_24 : vec3<f32>,
};

struct vertexInput_24
{
    @location(0) position_41 : vec3<f32>,
    @location(1) color_32 : vec3<f32>,
    @location(2) normal_25 : vec3<f32>,
};

@vertex
fn lit_line_vertex( _S198 : vertexInput_24) -> LitStreamOutput_0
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
    var _S199 : array<f32, i32(4)>;
    _S2(&(_S199));
    zone_share_0 = _S199;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var placed_4 : vec4<f32> = (((vec4<f32>(_S198.position_41, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_12 : LitStreamOutput_0;
    result_12.clip_14 = (((placed_4) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    result_12.color_31 = _S198.color_32;
    result_12.eye_5 = placed_4.xyz;
    result_12.local_8 = _S198.position_41;
    result_12.normal_24 = (((vec4<f32>(_S198.normal_25, 0.0f)) * (mat4x4<f32>(object_0.normal_matrix_0.data_0[i32(0)][i32(0)], object_0.normal_matrix_0.data_0[i32(1)][i32(0)], object_0.normal_matrix_0.data_0[i32(2)][i32(0)], object_0.normal_matrix_0.data_0[i32(3)][i32(0)], object_0.normal_matrix_0.data_0[i32(0)][i32(1)], object_0.normal_matrix_0.data_0[i32(1)][i32(1)], object_0.normal_matrix_0.data_0[i32(2)][i32(1)], object_0.normal_matrix_0.data_0[i32(3)][i32(1)], object_0.normal_matrix_0.data_0[i32(0)][i32(2)], object_0.normal_matrix_0.data_0[i32(1)][i32(2)], object_0.normal_matrix_0.data_0[i32(2)][i32(2)], object_0.normal_matrix_0.data_0[i32(3)][i32(2)], object_0.normal_matrix_0.data_0[i32(0)][i32(3)], object_0.normal_matrix_0.data_0[i32(1)][i32(3)], object_0.normal_matrix_0.data_0[i32(2)][i32(3)], object_0.normal_matrix_0.data_0[i32(3)][i32(3)])))).xyz;
    return result_12;
}

struct vertexInput_25
{
    @location(0) position_42 : vec3<f32>,
    @location(1) color_33 : vec3<f32>,
    @location(2) normal_26 : vec3<f32>,
};

@vertex
fn lit_point_vertex( _S200 : vertexInput_25, @builtin(vertex_index) corner_9 : u32) -> LitStreamOutput_0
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
    var _S201 : array<f32, i32(4)>;
    _S2(&(_S201));
    zone_share_0 = _S201;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_13 : LitStreamOutput_0;
    result_13.clip_14 = point_square_0(corner_9, _S200.position_42);
    result_13.color_31 = _S200.color_33;
    result_13.eye_5 = (((vec4<f32>(_S200.position_42, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    result_13.local_8 = _S200.position_42;
    result_13.normal_24 = (((vec4<f32>(_S200.normal_26, 0.0f)) * (mat4x4<f32>(object_0.normal_matrix_0.data_0[i32(0)][i32(0)], object_0.normal_matrix_0.data_0[i32(1)][i32(0)], object_0.normal_matrix_0.data_0[i32(2)][i32(0)], object_0.normal_matrix_0.data_0[i32(3)][i32(0)], object_0.normal_matrix_0.data_0[i32(0)][i32(1)], object_0.normal_matrix_0.data_0[i32(1)][i32(1)], object_0.normal_matrix_0.data_0[i32(2)][i32(1)], object_0.normal_matrix_0.data_0[i32(3)][i32(1)], object_0.normal_matrix_0.data_0[i32(0)][i32(2)], object_0.normal_matrix_0.data_0[i32(1)][i32(2)], object_0.normal_matrix_0.data_0[i32(2)][i32(2)], object_0.normal_matrix_0.data_0[i32(3)][i32(2)], object_0.normal_matrix_0.data_0[i32(0)][i32(3)], object_0.normal_matrix_0.data_0[i32(1)][i32(3)], object_0.normal_matrix_0.data_0[i32(2)][i32(3)], object_0.normal_matrix_0.data_0[i32(3)][i32(3)])))).xyz;
    return result_13;
}

fn env_brdf_approx_0( n_dot_v_0 : f32,  rough_0 : f32) -> vec2<f32>
{
    var r_0 : vec4<f32> = vec4<f32>(rough_0) * vec4<f32>(-1.0f, -0.02749999985098839f, -0.57200002670288086f, 0.02199999988079071f) + vec4<f32>(1.0f, 0.04250000044703484f, 1.03999996185302734f, -0.03999999910593033f);
    var _S202 : f32 = r_0.x;
    return vec2<f32>(-1.03999996185302734f, 1.03999996185302734f) * vec2<f32>((min(_S202 * _S202, exp2(-9.27999973297119141f * n_dot_v_0)) * _S202 + r_0.y)) + r_0.zw;
}

fn to_world_0( direction_6 : vec3<f32>) -> vec3<f32>
{
    return normalize((((vec4<f32>(direction_6, 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz);
}

fn env_color_0( dir_0 : vec3<f32>) -> vec3<f32>
{
    var t_0 : f32 = clamp(dir_0.y * 0.5f + 0.5f, 0.0f, 1.0f);
    return mix(mix(vec3<f32>(0.31999999284744263f, 0.31999999284744263f, 0.33000001311302185f), vec3<f32>(0.55000001192092896f, 0.56000000238418579f, 0.57999998331069946f), vec3<f32>(smoothstep(0.44999998807907104f, 1.0f, t_0))), vec3<f32>(0.02999999932944775f, 0.02999999932944775f, 0.02999999932944775f), vec3<f32>(smoothstep(0.44999998807907104f, 0.0f, t_0)));
}

struct LightWalk_0
{
     count_1 : u32,
     list_0 : u32,
     listed_0 : u32,
};

fn walk_lights_0( pixel_0 : vec2<f32>) -> LightWalk_0
{
    var walk_0 : LightWalk_0;
    walk_0.list_0 = u32(4294967295);
    walk_0.count_1 = u32(frame_0.display_0.w + 0.5f);
    if((frame_0.light_info_0.y) != u32(4294967295))
    {
        var _S203 : vec2<f32> = vec2<f32>(32.0f);
        var tile_1 : vec2<u32> = min(vec2<u32>(max(pixel_0 - frame_0.area_0.xy, vec2<f32>(0.0f)) / _S203), vec2<u32>(max(ceil(frame_0.area_0.zw / _S203), vec2<f32>(1.0f))) - vec2<u32>(u32(1)));
        var at_9 : u32 = frame_0.light_info_0.y + u32(1) + u32(2) * (tile_1.y * frame_0.light_info_0.z + tile_1.x);
        walk_0.list_0 = frame_0.light_info_0.y + tile_lists_0[at_9];
        var length_0 : u32 = tile_lists_0[at_9 + u32(1)];
        var _S204 : u32 = (length_0 & (u32(65535)));
        walk_0.count_1 = _S204;
        walk_0.listed_0 = max((length_0 >> (u32(16))), _S204);
        return walk_0;
    }
    walk_0.listed_0 = walk_0.count_1;
    return walk_0;
}

fn walk_index_0( walk_1 : LightWalk_0,  k_0 : u32) -> u32
{
    if((walk_1.list_0) == u32(4294967295))
    {
        return k_0;
    }
    return tile_lists_0[walk_1.list_0 + k_0];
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

fn view_light_0( index_5 : u32) -> Light_0
{
    var _S205 : Light_std430_0 = light_list_0[frame_0.light_info_0.x + index_5];
    var _S206 : Light_0 = Light_0( _S205.kind_0, _S205.color_0, _S205.position_0, _S205.direction_0, _S205.attenuation_1, _S205.spot_0 );
    return _S206;
}

fn scoped_out_0( lights_off_0 : u32,  index_6 : u32) -> bool
{
    var _S207 : bool;
    if(index_6 < u32(16))
    {
        _S207 = ((lights_off_0 & (((u32(1) << (index_6)))))) != u32(0);
    }
    else
    {
        _S207 = false;
    }
    return _S207;
}

fn spot_attenuation_0( light_1 : Light_0,  to_light_0 : vec3<f32>) -> f32
{
    var cutoff_0 : f32 = cos(light_1.spot_0.y);
    var t_1 : f32 = clamp((dot((vec3<f32>(0) - (to_light_0)), normalize(light_1.direction_0.xyz)) - cutoff_0) / max(cos(light_1.spot_0.x) - cutoff_0, 0.00009999999747379f), 0.0f, 1.0f);
    return t_1 * t_1;
}

fn light_attenuation_0( light_2 : Light_0,  at_10 : vec3<f32>,  l_0 : ptr<function, vec3<f32>>) -> f32
{
    var kind_1 : i32 = i32(light_2.kind_0.x + 0.5f);
    if(kind_1 == i32(1))
    {
        (*l_0) = normalize((vec3<f32>(0) - (light_2.direction_0.xyz)));
        return 1.0f;
    }
    var to_light_1 : vec3<f32> = light_2.position_0.xyz - at_10;
    var dist_0 : f32 = length(to_light_1);
    (*l_0) = to_light_1 / vec3<f32>(max(dist_0, 0.00009999999747379f));
    var a_3 : vec3<f32> = light_2.attenuation_1.xyz;
    var attenuation_2 : f32 = 1.0f / max(a_3.x + a_3.y * dist_0 + a_3.z * dist_0 * dist_0, max(light_2.kind_0.w, 0.00009999999747379f));
    var _S208 : f32 = light_2.attenuation_1.w;
    var attenuation_3 : f32;
    if(_S208 > 0.0f)
    {
        var reach_1 : f32 = dist_0 / _S208;
        var reach_2 : f32 = reach_1 * reach_1;
        attenuation_3 = attenuation_2 * clamp(1.0f - reach_2 * reach_2, 0.0f, 1.0f);
    }
    else
    {
        attenuation_3 = attenuation_2;
    }
    var _S209 : f32 = light_2.kind_0.z;
    var _S210 : bool;
    if(_S209 > 0.0f)
    {
        _S210 = dist_0 > _S209;
    }
    else
    {
        _S210 = false;
    }
    if(_S210)
    {
        attenuation_3 = 0.0f;
    }
    if(kind_1 == i32(3))
    {
        attenuation_3 = attenuation_3 * spot_attenuation_0(light_2, (*l_0));
    }
    return attenuation_3;
}

fn light_attenuation_1( light_3 : Light_0,  at_11 : vec3<f32>,  l_1 : ptr<function, vec3<f32>>) -> f32
{
    var kind_2 : i32 = i32(light_3.kind_0.x + 0.5f);
    if(kind_2 == i32(1))
    {
        (*l_1) = normalize((vec3<f32>(0) - (light_3.direction_0.xyz)));
        return 1.0f;
    }
    var to_light_2 : vec3<f32> = light_3.position_0.xyz - at_11;
    var dist_1 : f32 = length(to_light_2);
    (*l_1) = to_light_2 / vec3<f32>(max(dist_1, 0.00009999999747379f));
    var a_4 : vec3<f32> = light_3.attenuation_1.xyz;
    var attenuation_4 : f32 = 1.0f / max(a_4.x + a_4.y * dist_1 + a_4.z * dist_1 * dist_1, max(light_3.kind_0.w, 0.00009999999747379f));
    var _S211 : f32 = light_3.attenuation_1.w;
    var attenuation_5 : f32;
    if(_S211 > 0.0f)
    {
        var reach_3 : f32 = dist_1 / _S211;
        var reach_4 : f32 = reach_3 * reach_3;
        attenuation_5 = attenuation_4 * clamp(1.0f - reach_4 * reach_4, 0.0f, 1.0f);
    }
    else
    {
        attenuation_5 = attenuation_4;
    }
    var _S212 : f32 = light_3.kind_0.z;
    var _S213 : bool;
    if(_S212 > 0.0f)
    {
        _S213 = dist_1 > _S212;
    }
    else
    {
        _S213 = false;
    }
    if(_S213)
    {
        attenuation_5 = 0.0f;
    }
    if(kind_2 == i32(3))
    {
        attenuation_5 = attenuation_5 * spot_attenuation_0(light_3, (*l_1));
    }
    return attenuation_5;
}

fn light_attenuation_2( light_4 : Light_0,  at_12 : vec3<f32>,  l_2 : ptr<function, vec3<f32>>) -> f32
{
    var kind_3 : i32 = i32(light_4.kind_0.x + 0.5f);
    if(kind_3 == i32(1))
    {
        (*l_2) = normalize((vec3<f32>(0) - (light_4.direction_0.xyz)));
        return 1.0f;
    }
    var to_light_3 : vec3<f32> = light_4.position_0.xyz - at_12;
    var dist_2 : f32 = length(to_light_3);
    (*l_2) = to_light_3 / vec3<f32>(max(dist_2, 0.00009999999747379f));
    var a_5 : vec3<f32> = light_4.attenuation_1.xyz;
    var attenuation_6 : f32 = 1.0f / max(a_5.x + a_5.y * dist_2 + a_5.z * dist_2 * dist_2, max(light_4.kind_0.w, 0.00009999999747379f));
    var _S214 : f32 = light_4.attenuation_1.w;
    var attenuation_7 : f32;
    if(_S214 > 0.0f)
    {
        var reach_5 : f32 = dist_2 / _S214;
        var reach_6 : f32 = reach_5 * reach_5;
        attenuation_7 = attenuation_6 * clamp(1.0f - reach_6 * reach_6, 0.0f, 1.0f);
    }
    else
    {
        attenuation_7 = attenuation_6;
    }
    var _S215 : f32 = light_4.kind_0.z;
    var _S216 : bool;
    if(_S215 > 0.0f)
    {
        _S216 = dist_2 > _S215;
    }
    else
    {
        _S216 = false;
    }
    if(_S216)
    {
        attenuation_7 = 0.0f;
    }
    if(kind_3 == i32(3))
    {
        attenuation_7 = attenuation_7 * spot_attenuation_0(light_4, (*l_2));
    }
    return attenuation_7;
}

fn f_schlick_0( cos_theta_0 : f32,  f0_0 : vec3<f32>,  f90_0 : f32) -> vec3<f32>
{
    return f0_0 + (vec3<f32>(f90_0) - f0_0) * vec3<f32>(pow(clamp(1.0f - cos_theta_0, 0.0f, 1.0f), 5.0f));
}

fn d_ggx_0( n_dot_h_0 : f32,  alpha_0 : f32) -> f32
{
    var a2_0 : f32 = alpha_0 * alpha_0;
    var d_2 : f32 = n_dot_h_0 * n_dot_h_0 * (a2_0 - 1.0f) + 1.0f;
    return a2_0 / max(3.14159274101257324f * d_2 * d_2, 1.00000001168609742e-07f);
}

fn v_smith_ggx_correlated_0( n_dot_v_1 : f32,  n_dot_l_0 : f32,  alpha_1 : f32) -> f32
{
    var a2_1 : f32 = alpha_1 * alpha_1;
    var _S217 : f32 = 1.0f - a2_1;
    return 0.5f / max(n_dot_l_0 * sqrt(n_dot_v_1 * n_dot_v_1 * _S217 + a2_1) + n_dot_v_1 * sqrt(n_dot_l_0 * n_dot_l_0 * _S217 + a2_1), 0.00000999999974738f);
}

fn finish_0( color_in_0 : vec3<f32>,  toned_0 : bool,  eye_distance_1 : f32,  draw_linear_0 : bool) -> vec3<f32>
{
    var mode_2 : i32 = fog_mode_0();
    var hdr_1 : bool = (frame_0.extras_0.w) > 0.5f;
    var _S218 : bool;
    if(mode_2 == i32(1))
    {
        _S218 = true;
    }
    else
    {
        if(mode_2 > i32(1))
        {
            _S218 = !draw_linear_0;
        }
        else
        {
            _S218 = false;
        }
    }
    var color_34 : vec3<f32>;
    if(_S218)
    {
        color_34 = x3d_fogged_0(color_in_0, eye_distance_1);
    }
    else
    {
        color_34 = color_in_0;
    }
    if(hdr_1)
    {
        _S218 = toned_0;
    }
    else
    {
        _S218 = false;
    }
    if(_S218)
    {
        _S218 = draw_linear_0 == ((frame_0.display_0.z) > 0.5f);
    }
    else
    {
        _S218 = false;
    }
    if(_S218)
    {
        _S218 = mode_2 <= i32(1);
    }
    else
    {
        _S218 = false;
    }
    if(_S218)
    {
        return color_34;
    }
    if(toned_0)
    {
        color_34 = frame_tone_curve_0(color_34);
    }
    if(draw_linear_0)
    {
        color_34 = srgb_encode_0(color_34);
    }
    else
    {
        color_34 = clamp(color_34, vec3<f32>(0.0f), vec3<f32>(1.0f));
    }
    if(mode_2 > i32(1))
    {
        _S218 = draw_linear_0;
    }
    else
    {
        _S218 = false;
    }
    if(_S218)
    {
        color_34 = x3d_fogged_0(color_34, eye_distance_1);
    }
    if(hdr_1)
    {
        return untoned_0(color_34);
    }
    return color_34;
}

struct pixelOutput_5
{
    @location(0) output_14 : vec4<f32>,
};

struct pixelInput_5
{
    @location(0) color_35 : vec3<f32>,
    @location(1) eye_6 : vec3<f32>,
    @location(2) local_9 : vec3<f32>,
    @location(3) normal_27 : vec3<f32>,
};

@fragment
fn lit_stream_fragment( _S219 : pixelInput_5, @invariant @builtin(position) clip_15 : vec4<f32>) -> pixelOutput_5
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
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S221 : u32 = u32(object_0.scope_0.y + 0.5f);
        if(((FEATURES_0 & (u32(2)))) != u32(0))
        {
            clip_by_planes_1(_S221, u32(draw_states_0[_S221].flags_1.z + 0.5f), _S219.local_9);
        }
        local_fog_mode_0 = draw_states_0[_S221].flags_1.x;
        local_fog_0 = draw_states_0[_S221].fog_1;
    }
    var albedo_0 : vec3<f32> = object_0.base_color_0.xyz * _S219.color_35;
    var metallic_0 : f32 = clamp(object_0.flags_0.x, 0.0f, 1.0f);
    var roughness_0 : f32 = clamp(object_0.flags_0.y, 0.03999999910593033f, 1.0f);
    var v_1 : vec3<f32> = normalize((vec3<f32>(0) - (_S219.eye_6)));
    var n_0 : vec3<f32>;
    if((dot(_S219.normal_27, _S219.normal_27)) > 1.00000001335143196e-10f)
    {
        n_0 = normalize(_S219.normal_27);
    }
    else
    {
        n_0 = v_1;
    }
    var _S222 : f32 = max(dot(n_0, v_1), 0.00009999999747379f);
    var f0_1 : vec3<f32> = mix(vec3<f32>(0.03999999910593033f), albedo_0, vec3<f32>(metallic_0));
    var _S223 : f32 = roughness_0 * roughness_0;
    var table_0 : vec2<f32> = env_brdf_approx_0(_S222, roughness_0);
    var sky_0 : f32;
    if((frame_0.ibl_0.x) > 0.5f)
    {
        sky_0 = frame_0.ibl_0.y;
    }
    else
    {
        sky_0 = 0.0f;
    }
    var _S224 : vec3<f32> = vec3<f32>((1.0f - metallic_0));
    var _S225 : vec3<f32> = frame_0.ambient_0.xyz * albedo_0 * _S224 + vec3<f32>(sky_0) * (env_color_0(to_world_0(n_0)) * albedo_0 * _S224 + env_color_0(to_world_0(reflect((vec3<f32>(0) - (v_1)), n_0))) * vec3<f32>(mix(frame_0.ibl_0.z, 1.0f, metallic_0)) * (f0_1 * vec3<f32>(table_0.x) + vec3<f32>(table_0.y)));
    var _S226 : LightWalk_0 = walk_lights_0(clip_15.xy);
    var k_1 : u32 = u32(0);
    var sum_0 : vec3<f32> = _S225;
    for(;;)
    {
        if(k_1 < (_S226.count_1))
        {
        }
        else
        {
            break;
        }
        var i_2 : u32 = walk_index_0(_S226, k_1);
        var light_5 : Light_0 = view_light_0(i_2);
        var _S227 : bool;
        if(i32(light_5.kind_0.x + 0.5f) == i32(0))
        {
            _S227 = true;
        }
        else
        {
            _S227 = scoped_out_0(u32(object_0.scope_0.x + 0.5f), i_2);
        }
        if(_S227)
        {
            k_1 = k_1 + u32(1);
            continue;
        }
        var l_3 : vec3<f32>;
        var attenuation_8 : f32 = light_attenuation_2(light_5, _S219.eye_6, &(l_3));
        var _S228 : f32 = max(dot(n_0, l_3), 0.0f);
        var _S229 : bool;
        if(attenuation_8 <= 0.0f)
        {
            _S229 = true;
        }
        else
        {
            _S229 = _S228 <= 0.0f;
        }
        if(_S229)
        {
            k_1 = k_1 + u32(1);
            continue;
        }
        var h_3 : vec3<f32> = normalize(l_3 + v_1);
        var f_2 : vec3<f32> = f_schlick_0(max(dot(h_3, v_1), 0.0f), f0_1, 1.0f);
        sum_0 = sum_0 + ((vec3<f32>(1.0f) - f_2) * _S224 * albedo_0 * vec3<f32>(0.31830987334251404f) + vec3<f32>((d_ggx_0(max(dot(n_0, h_3), 0.0f), _S223) * v_smith_ggx_correlated_0(_S222, _S228, _S223))) * f_2) * light_5.color_0.xyz * vec3<f32>(light_5.kind_0.y) * vec3<f32>(attenuation_8) * vec3<f32>(_S228);
        k_1 = k_1 + u32(1);
    }
    var _S230 : pixelOutput_5 = pixelOutput_5( vec4<f32>(finish_0(sum_0 * vec3<f32>(frame_0.display_0.x), true, length(_S219.eye_6), (frame_0.display_0.z) > 0.5f), 1.0f) );
    return _S230;
}

fn previous_clip_0( model_view_1 : mat4x4<f32>,  position_43 : vec3<f32>) -> vec4<f32>
{
    return ((((((vec4<f32>(position_43, 1.0f)) * (model_view_1)))) * (mat4x4<f32>(motion_table_0[u32(1)].data_2[i32(0)][i32(0)], motion_table_0[u32(1)].data_2[i32(1)][i32(0)], motion_table_0[u32(1)].data_2[i32(2)][i32(0)], motion_table_0[u32(1)].data_2[i32(3)][i32(0)], motion_table_0[u32(1)].data_2[i32(0)][i32(1)], motion_table_0[u32(1)].data_2[i32(1)][i32(1)], motion_table_0[u32(1)].data_2[i32(2)][i32(1)], motion_table_0[u32(1)].data_2[i32(3)][i32(1)], motion_table_0[u32(1)].data_2[i32(0)][i32(2)], motion_table_0[u32(1)].data_2[i32(1)][i32(2)], motion_table_0[u32(1)].data_2[i32(2)][i32(2)], motion_table_0[u32(1)].data_2[i32(3)][i32(2)], motion_table_0[u32(1)].data_2[i32(0)][i32(3)], motion_table_0[u32(1)].data_2[i32(1)][i32(3)], motion_table_0[u32(1)].data_2[i32(2)][i32(3)], motion_table_0[u32(1)].data_2[i32(3)][i32(3)]))));
}

fn with_previous_0( placed_5 : VertexOutput_0,  model_view_2 : mat4x4<f32>,  position_44 : vec3<f32>) -> VertexOutput_0
{
    var result_14 : VertexOutput_0 = placed_5;
    result_14.previous_0 = previous_clip_0(model_view_2, position_44);
    return result_14;
}

struct vertexInput_26
{
    @location(0) position_45 : vec3<f32>,
    @location(1) normal_28 : vec3<f32>,
    @location(2) uv_20 : vec2<f32>,
    @location(3) color_36 : vec4<f32>,
};

@vertex
fn vertex_motion( _S231 : vertexInput_26, @builtin(instance_index) instance_10 : u32) -> VertexOutput_0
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
    var _S232 : array<f32, i32(4)>;
    _S2(&(_S232));
    zone_share_0 = _S232;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S233 : VertexInput_0 = VertexInput_0( _S231.position_45, _S231.normal_28, _S231.uv_20, _S231.color_36 );
    return with_previous_0(place_0(plain_input_0(_S233), instance_10), mat4x4<f32>(motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(3)]), _S231.position_45);
}

struct vertexInput_27
{
    @location(0) position_46 : vec3<f32>,
    @location(1) normal_29 : vec3<f32>,
    @location(2) uv_21 : vec2<f32>,
    @location(3) color_37 : vec4<f32>,
    @location(4) tangent_13 : vec4<f32>,
    @location(5) uv1_11 : vec2<f32>,
    @location(6) uv3_11 : vec4<f32>,
    @location(9) fog_depth_11 : f32,
};

@vertex
fn vertex_motion_mapped( _S234 : vertexInput_27, @builtin(instance_index) instance_11 : u32) -> VertexOutput_0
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
    var _S235 : array<f32, i32(4)>;
    _S2(&(_S235));
    zone_share_0 = _S235;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S236 : MappedInput_0 = MappedInput_0( _S234.position_46, _S234.normal_29, _S234.uv_21, _S234.color_37, _S234.tangent_13, _S234.uv1_11, _S234.uv3_11, _S234.fog_depth_11 );
    return with_previous_0(place_0(_S236, instance_11), mat4x4<f32>(motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(3)]), _S234.position_46);
}

fn previous_skin_0( joints_14 : vec4<f32>,  weights_14 : vec4<f32>,  first_1 : u32) -> mat4x4<f32>
{
    var _S237 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.x)].data_2[i32(3)][i32(3)]);
    var _S238 : mat4x4<f32> = mat4x4<f32>(weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x, weights_14.x);
    var _S239 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.y)].data_2[i32(3)][i32(3)]);
    var _S240 : mat4x4<f32> = mat4x4<f32>(weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y, weights_14.y);
    var _S241 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.z)].data_2[i32(3)][i32(3)]);
    var _S242 : mat4x4<f32> = mat4x4<f32>(weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z, weights_14.z);
    var _S243 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_14.w)].data_2[i32(3)][i32(3)]);
    var _S244 : mat4x4<f32> = mat4x4<f32>(weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w, weights_14.w);
    return mat4x4<f32>(_S238[0] * _S237[0], _S238[1] * _S237[1], _S238[2] * _S237[2], _S238[3] * _S237[3]) + mat4x4<f32>(_S240[0] * _S239[0], _S240[1] * _S239[1], _S240[2] * _S239[2], _S240[3] * _S239[3]) + mat4x4<f32>(_S242[0] * _S241[0], _S242[1] * _S241[1], _S242[2] * _S241[2], _S242[3] * _S241[3]) + mat4x4<f32>(_S244[0] * _S243[0], _S244[1] * _S243[1], _S244[2] * _S243[2], _S244[3] * _S243[3]);
}

struct vertexInput_28
{
    @location(0) position_47 : vec3<f32>,
    @location(1) normal_30 : vec3<f32>,
    @location(2) uv_22 : vec2<f32>,
    @location(3) color_38 : vec4<f32>,
    @location(4) tangent_14 : vec4<f32>,
    @location(5) uv1_12 : vec2<f32>,
    @location(6) uv3_12 : vec4<f32>,
    @location(9) fog_depth_12 : f32,
    @location(7) joints_15 : vec4<f32>,
    @location(8) weights_15 : vec4<f32>,
};

fn previous_pose_0( _S245 : SkinnedInput_0) -> vec3<f32>
{
    var _S246 : f32 = object_0.scope_0.w;
    if(_S246 > 0.0f)
    {
        return (((vec4<f32>(_S245.position_16, 1.0f)) * (previous_skin_0(_S245.joints_2, _S245.weights_2, u32(_S246) - u32(1))))).xyz;
    }
    return _S245.position_16;
}

@vertex
fn vertex_motion_skinned( _S247 : vertexInput_28, @builtin(instance_index) instance_12 : u32) -> VertexOutput_0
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
    var _S248 : array<f32, i32(4)>;
    _S2(&(_S248));
    zone_share_0 = _S248;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S249 : SkinnedInput_0 = SkinnedInput_0( _S247.position_47, _S247.normal_30, _S247.uv_22, _S247.color_38, _S247.tangent_14, _S247.uv1_12, _S247.uv3_12, _S247.fog_depth_12, _S247.joints_15, _S247.weights_15 );
    return with_previous_0(place_0(pose_of_0(_S249), instance_12), mat4x4<f32>(motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(3)]), previous_pose_0(_S249));
}

struct vertexInput_29
{
    @location(0) position_48 : vec3<f32>,
    @location(1) normal_31 : vec3<f32>,
    @location(2) uv_23 : vec2<f32>,
    @location(3) color_39 : vec4<f32>,
};

@vertex
fn vertex_motion_instanced( _S250 : vertexInput_29, @builtin(instance_index) instance_13 : u32) -> VertexOutput_0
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
    var _S251 : array<f32, i32(4)>;
    _S2(&(_S251));
    zone_share_0 = _S251;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S252 : VertexInput_0 = VertexInput_0( _S250.position_48, _S250.normal_31, _S250.uv_23, _S250.color_39 );
    return with_previous_0(place_1(plain_input_0(_S252), instance_13, instance_13), mat4x4<f32>(instance_before_0[instance_13].data_2[i32(0)][i32(0)], instance_before_0[instance_13].data_2[i32(1)][i32(0)], instance_before_0[instance_13].data_2[i32(2)][i32(0)], instance_before_0[instance_13].data_2[i32(3)][i32(0)], instance_before_0[instance_13].data_2[i32(0)][i32(1)], instance_before_0[instance_13].data_2[i32(1)][i32(1)], instance_before_0[instance_13].data_2[i32(2)][i32(1)], instance_before_0[instance_13].data_2[i32(3)][i32(1)], instance_before_0[instance_13].data_2[i32(0)][i32(2)], instance_before_0[instance_13].data_2[i32(1)][i32(2)], instance_before_0[instance_13].data_2[i32(2)][i32(2)], instance_before_0[instance_13].data_2[i32(3)][i32(2)], instance_before_0[instance_13].data_2[i32(0)][i32(3)], instance_before_0[instance_13].data_2[i32(1)][i32(3)], instance_before_0[instance_13].data_2[i32(2)][i32(3)], instance_before_0[instance_13].data_2[i32(3)][i32(3)]), _S250.position_48);
}

struct vertexInput_30
{
    @location(0) position_49 : vec3<f32>,
    @location(1) normal_32 : vec3<f32>,
    @location(2) uv_24 : vec2<f32>,
    @location(3) color_40 : vec4<f32>,
    @location(4) tangent_15 : vec4<f32>,
    @location(5) uv1_13 : vec2<f32>,
    @location(6) uv3_13 : vec4<f32>,
    @location(9) fog_depth_13 : f32,
};

@vertex
fn vertex_motion_instanced_mapped( _S253 : vertexInput_30, @builtin(instance_index) instance_14 : u32) -> VertexOutput_0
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
    var _S254 : array<f32, i32(4)>;
    _S2(&(_S254));
    zone_share_0 = _S254;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S255 : MappedInput_0 = MappedInput_0( _S253.position_49, _S253.normal_32, _S253.uv_24, _S253.color_40, _S253.tangent_15, _S253.uv1_13, _S253.uv3_13, _S253.fog_depth_13 );
    return with_previous_0(place_1(_S255, instance_14, instance_14), mat4x4<f32>(instance_before_0[instance_14].data_2[i32(0)][i32(0)], instance_before_0[instance_14].data_2[i32(1)][i32(0)], instance_before_0[instance_14].data_2[i32(2)][i32(0)], instance_before_0[instance_14].data_2[i32(3)][i32(0)], instance_before_0[instance_14].data_2[i32(0)][i32(1)], instance_before_0[instance_14].data_2[i32(1)][i32(1)], instance_before_0[instance_14].data_2[i32(2)][i32(1)], instance_before_0[instance_14].data_2[i32(3)][i32(1)], instance_before_0[instance_14].data_2[i32(0)][i32(2)], instance_before_0[instance_14].data_2[i32(1)][i32(2)], instance_before_0[instance_14].data_2[i32(2)][i32(2)], instance_before_0[instance_14].data_2[i32(3)][i32(2)], instance_before_0[instance_14].data_2[i32(0)][i32(3)], instance_before_0[instance_14].data_2[i32(1)][i32(3)], instance_before_0[instance_14].data_2[i32(2)][i32(3)], instance_before_0[instance_14].data_2[i32(3)][i32(3)]), _S253.position_49);
}

struct vertexInput_31
{
    @location(0) position_50 : vec3<f32>,
    @location(1) normal_33 : vec3<f32>,
    @location(2) uv_25 : vec2<f32>,
    @location(3) color_41 : vec4<f32>,
    @location(4) tangent_16 : vec4<f32>,
    @location(5) uv1_14 : vec2<f32>,
    @location(6) uv3_14 : vec4<f32>,
    @location(9) fog_depth_14 : f32,
    @location(7) joints_16 : vec4<f32>,
    @location(8) weights_16 : vec4<f32>,
};

fn previous_pose_1( _S256 : SkinnedInput_0,  _S257 : u32) -> vec3<f32>
{
    var _S258 : f32 = instances_0[_S257].scope_0.w;
    if(_S258 > 0.0f)
    {
        return (((vec4<f32>(_S256.position_16, 1.0f)) * (previous_skin_0(_S256.joints_2, _S256.weights_2, u32(_S258) - u32(1))))).xyz;
    }
    return _S256.position_16;
}

@vertex
fn vertex_motion_skinned_instanced( _S259 : vertexInput_31, @builtin(instance_index) instance_15 : u32) -> VertexOutput_0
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
    var _S260 : array<f32, i32(4)>;
    _S2(&(_S260));
    zone_share_0 = _S260;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S261 : SkinnedInput_0 = SkinnedInput_0( _S259.position_50, _S259.normal_33, _S259.uv_25, _S259.color_41, _S259.tangent_16, _S259.uv1_14, _S259.uv3_14, _S259.fog_depth_14, _S259.joints_16, _S259.weights_16 );
    return with_previous_0(place_1(pose_of_1(_S261, instance_15), instance_15, instance_15), mat4x4<f32>(instance_before_0[instance_15].data_2[i32(0)][i32(0)], instance_before_0[instance_15].data_2[i32(1)][i32(0)], instance_before_0[instance_15].data_2[i32(2)][i32(0)], instance_before_0[instance_15].data_2[i32(3)][i32(0)], instance_before_0[instance_15].data_2[i32(0)][i32(1)], instance_before_0[instance_15].data_2[i32(1)][i32(1)], instance_before_0[instance_15].data_2[i32(2)][i32(1)], instance_before_0[instance_15].data_2[i32(3)][i32(1)], instance_before_0[instance_15].data_2[i32(0)][i32(2)], instance_before_0[instance_15].data_2[i32(1)][i32(2)], instance_before_0[instance_15].data_2[i32(2)][i32(2)], instance_before_0[instance_15].data_2[i32(3)][i32(2)], instance_before_0[instance_15].data_2[i32(0)][i32(3)], instance_before_0[instance_15].data_2[i32(1)][i32(3)], instance_before_0[instance_15].data_2[i32(2)][i32(3)], instance_before_0[instance_15].data_2[i32(3)][i32(3)]), previous_pose_1(_S261, instance_15));
}

fn wire_line_corner_0( index_7 : u32) -> u32
{
    return (index_7 % u32(6) / u32(2) + index_7 % u32(2)) % u32(3);
}

fn wire_motion_0( face_9 : u32,  corner_10 : u32,  instance_16 : u32) -> VertexOutput_0
{
    return with_previous_0(wire_vertex_0(face_9, corner_10), mat4x4<f32>(motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(3)]), wire_position_0(face_9, corner_10));
}

@vertex
fn vertex_motion_wire_lines(@builtin(vertex_index) index_8 : u32, @builtin(instance_index) instance_17 : u32) -> VertexOutput_0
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
    var _S262 : array<f32, i32(4)>;
    _S2(&(_S262));
    zone_share_0 = _S262;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_motion_0(index_8 / u32(6), wire_line_corner_0(index_8), instance_17);
}

@vertex
fn vertex_motion_wire_points(@builtin(vertex_index) index_9 : u32, @builtin(instance_index) instance_18 : u32) -> VertexOutput_0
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
    var _S263 : array<f32, i32(4)>;
    _S2(&(_S263));
    zone_share_0 = _S263;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_motion_0(index_9 / u32(3), index_9 % u32(3), instance_18);
}

fn wire_previous_position_0( face_10 : u32,  corner_11 : u32) -> vec3<f32>
{
    var position_51 : vec3<f32> = wire_position_0(face_10, corner_11);
    if((object_0.scope_0.w) <= 0.0f)
    {
        return position_51;
    }
    var joints_17 : vec4<f32>;
    var weights_17 : vec4<f32>;
    wire_joints_2(wire_indices_0[u32(3) * face_10 + corner_11], &(joints_17), &(weights_17));
    return (((vec4<f32>(position_51, 1.0f)) * (previous_skin_0(joints_17, weights_17, u32(object_0.scope_0.w) - u32(1))))).xyz;
}

fn wire_skinned_motion_0( face_11 : u32,  corner_12 : u32,  instance_19 : u32) -> VertexOutput_0
{
    return with_previous_0(wire_posed_vertex_0(face_11, corner_12), mat4x4<f32>(motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(3)]), wire_previous_position_0(face_11, corner_12));
}

@vertex
fn vertex_motion_wire_skinned_lines(@builtin(vertex_index) index_10 : u32, @builtin(instance_index) instance_20 : u32) -> VertexOutput_0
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
    var _S264 : array<f32, i32(4)>;
    _S2(&(_S264));
    zone_share_0 = _S264;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_skinned_motion_0(index_10 / u32(6), wire_line_corner_0(index_10), instance_20);
}

@vertex
fn vertex_motion_wire_skinned_points(@builtin(vertex_index) index_11 : u32, @builtin(instance_index) instance_21 : u32) -> VertexOutput_0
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
    var _S265 : array<f32, i32(4)>;
    _S2(&(_S265));
    zone_share_0 = _S265;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    return wire_skinned_motion_0(index_11 / u32(3), index_11 % u32(3), instance_21);
}

fn omitted_0( bit_0 : u32) -> bool
{
    return ((FEATURES_0 & (bit_0))) != u32(0);
}

fn DrawState_x24init_0( fog_3 : vec4<f32>,  flags_3 : vec4<f32>,  grid_ambient_1 : vec4<f32>,  grid_directional_1 : vec4<f32>,  grid_direction_1 : vec4<f32>,  planes_1 : array<vec4<f32>, i32(8)>,  wave0_3 : vec4<f32>,  wave1_3 : vec4<f32>,  wave2_3 : vec4<f32>,  wave3_3 : vec4<f32>,  card_3 : vec4<f32>) -> DrawState_0
{
    var _S266 : DrawState_0;
    _S266.fog_1 = fog_3;
    _S266.flags_1 = flags_3;
    _S266.grid_ambient_0 = grid_ambient_1;
    _S266.grid_directional_0 = grid_directional_1;
    _S266.grid_direction_0 = grid_direction_1;
    _S266.planes_0 = planes_1;
    _S266.wave0_0 = wave0_3;
    _S266.wave1_0 = wave1_3;
    _S266.wave2_0 = wave2_3;
    _S266.wave3_0 = wave3_3;
    _S266.card_0 = card_3;
    return _S266;
}

fn ibl_mode_0() -> f32
{
    if(environment_scoped_out_0)
    {
        return 0.0f;
    }
    return frame_0.ibl_0.x;
}

fn zone_distance_0( i_3 : u32,  p_2 : vec3<f32>) -> f32
{
    var s_0 : vec4<f32> = zone_states_0[zone_slot_0].shape_0[i_3];
    var kind_4 : i32 = i32(zone_states_0[zone_slot_0].kinds_0[i_3] + 0.5f);
    if(kind_4 == i32(1))
    {
        var q_0 : vec3<f32> = abs(p_2) - s_0.xyz;
        return length(max(q_0, vec3<f32>(0.0f))) + min(max(q_0.x, max(q_0.y, q_0.z)), 0.0f);
    }
    if(kind_4 == i32(2))
    {
        return length(p_2) - s_0.x;
    }
    if(kind_4 == i32(3))
    {
        var _S267 : vec3<f32> = s_0.xyz;
        var k0_0 : f32 = length(p_2 / _S267);
        var k1_0 : f32 = length(p_2 / (_S267 * _S267));
        if(k1_0 > 9.99999997475242708e-07f)
        {
            return k0_0 * (k0_0 - 1.0f) / k1_0;
        }
        return - min(s_0.x, min(s_0.y, s_0.z));
    }
    var r1_0 : f32 = s_0.x;
    var r2_0 : f32 = s_0.y;
    var h_4 : f32 = s_0.z;
    var q_1 : vec2<f32> = vec2<f32>(length(p_2.xz), p_2.y);
    var sign_of_0 : f32;
    if(kind_4 == i32(4))
    {
        q_1[i32(1)] = q_1.y + 0.5f * h_4;
        var b_2 : f32 = (r1_0 - r2_0) / max(h_4, 9.99999997475242708e-07f);
        if((abs(b_2)) >= 1.0f)
        {
            var _S268 : vec2<f32> = q_1;
            if(r1_0 >= r2_0)
            {
                sign_of_0 = 0.0f;
            }
            else
            {
                sign_of_0 = h_4;
            }
            return length(_S268 - vec2<f32>(0.0f, sign_of_0)) - max(r1_0, r2_0);
        }
        var a_6 : f32 = sqrt(1.0f - b_2 * b_2);
        var k_2 : f32 = dot(q_1, vec2<f32>(- b_2, a_6));
        if(k_2 < 0.0f)
        {
            return length(q_1) - r1_0;
        }
        if(k_2 > (a_6 * h_4))
        {
            return length(q_1 - vec2<f32>(0.0f, h_4)) - r2_0;
        }
        return dot(q_1, vec2<f32>(a_6, b_2)) - r1_0;
    }
    var half_h_0 : f32 = 0.5f * h_4;
    var k1_1 : vec2<f32> = vec2<f32>(r2_0, half_h_0);
    var k2_0 : vec2<f32> = vec2<f32>(r2_0 - r1_0, 2.0f * half_h_0);
    var _S269 : f32 = q_1.x;
    var _S270 : f32 = q_1.x;
    if((q_1.y) < 0.0f)
    {
        sign_of_0 = r1_0;
    }
    else
    {
        sign_of_0 = r2_0;
    }
    var _S271 : f32 = abs(q_1.y) - half_h_0;
    var ca_0 : vec2<f32> = vec2<f32>(_S269 - min(_S270, sign_of_0), _S271);
    var cb_0 : vec2<f32> = q_1 - k1_1 + k2_0 * vec2<f32>(clamp(dot(k1_1 - q_1, k2_0) / max(dot(k2_0, k2_0), 9.999999960041972e-13f), 0.0f, 1.0f));
    var _S272 : bool;
    if((cb_0.x) < 0.0f)
    {
        _S272 = _S271 < 0.0f;
    }
    else
    {
        _S272 = false;
    }
    if(_S272)
    {
        sign_of_0 = -1.0f;
    }
    else
    {
        sign_of_0 = 1.0f;
    }
    return sign_of_0 * sqrt(min(dot(ca_0, ca_0), dot(cb_0, cb_0)));
}

fn zone_weight_0( i_4 : u32,  world_0 : vec3<f32>) -> f32
{
    if((zone_states_0[zone_slot_0].kinds_0[i_4]) < 0.5f)
    {
        return 1.0f;
    }
    var d_3 : f32 = zone_distance_0(i_4, (((vec4<f32>(world_0, 1.0f)) * (mat4x4<f32>(zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(0)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(1)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(2)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(3)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(0)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(1)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(2)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(3)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(0)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(1)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(2)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(3)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(0)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(1)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(2)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_4].data_2[i32(3)][i32(3)])))).xyz);
    var blend_0 : f32 = zone_states_0[zone_slot_0].light_0[i_4].y;
    if(blend_0 <= 0.0f)
    {
        var _S273 : f32;
        if(d_3 <= 0.0020000000949949f)
        {
            _S273 = 1.0f;
        }
        else
        {
            _S273 = 0.0f;
        }
        return _S273;
    }
    return 1.0f - smoothstep(0.0f, blend_0, d_3);
}

fn zone_shares_0( world_1 : vec3<f32>,  probes_0 : bool)
{
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    var _S274 : u32 = u32(zone_states_0[zone_slot_0].count_0.x + 0.5f);
    zone_count_0 = _S274;
    if(_S274 == u32(0))
    {
        return;
    }
    var left_0 : f32 = 1.0f;
    var scene_0 : f32 = 0.0f;
    var own_2 : f32 = 0.0f;
    var k_3 : i32 = i32(3);
    for(;;)
    {
        if(k_3 >= i32(0))
        {
        }
        else
        {
            break;
        }
        var i_5 : u32 = u32(k_3);
        zone_share_0[i_5] = 0.0f;
        if(i_5 >= zone_count_0)
        {
            k_3 = k_3 - i32(1);
            continue;
        }
        var share_0 : f32 = zone_weight_0(i_5, world_1) * left_0;
        var _S275 : f32 = left_0 - share_0;
        var scaled_0 : f32 = share_0 * zone_states_0[zone_slot_0].light_0[i_5].x;
        var _S276 : f32 = zone_states_0[zone_slot_0].light_0[i_5].z;
        if(_S276 < -1.5f)
        {
            left_0 = _S275;
            k_3 = k_3 - i32(1);
            continue;
        }
        var _S277 : bool;
        if(_S276 < -0.5f)
        {
            _S277 = true;
        }
        else
        {
            _S277 = !probes_0;
        }
        var scene_1 : f32;
        var own_3 : f32;
        if(_S277)
        {
            scene_1 = scene_0 + scaled_0;
            own_3 = own_2;
        }
        else
        {
            zone_share_0[i_5] = scaled_0;
            var _S278 : f32 = own_2 + scaled_0;
            scene_1 = scene_0;
            own_3 = _S278;
        }
        left_0 = _S275;
        scene_0 = scene_1;
        own_2 = own_3;
        k_3 = k_3 - i32(1);
    }
    var _S279 : f32 = scene_0 + left_0;
    zone_scene_0 = _S279;
    zone_all_0 = _S279 + own_2;
    return;
}

fn uv_for_0( channel_0 : u32,  uv0_0 : vec2<f32>,  uv1_15 : vec2<f32>) -> vec2<f32>
{
    var code_2 : u32 = ((((mapping_0.codes_0[channel_0 / u32(6)]) >> ((u32(5) * (channel_0 % u32(6)))))) & (u32(31)));
    var at_13 : vec2<f32>;
    if(((code_2 & (u32(3)))) == u32(1))
    {
        at_13 = uv1_15;
    }
    else
    {
        at_13 = uv0_0;
    }
    var slot_0 : u32 = (code_2 >> (u32(2)));
    if(slot_0 > u32(0))
    {
        var st_0 : vec3<f32> = vec3<f32>(at_13, 1.0f);
        var _S280 : u32 = u32(2) * slot_0;
        at_13 = vec2<f32>(dot(mapping_0.rows_0[_S280 - u32(2)].xyz, st_0), dot(mapping_0.rows_0[_S280 - u32(1)].xyz, st_0));
    }
    return at_13;
}

fn ext_layer_0( which_0 : u32) -> i32
{
    if(omitted_0(u32(4096)))
    {
        return i32(-1);
    }
    var _S281 : u32 = mapping_0.layers_0.x;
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
            word_0 = _S281;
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
    var _S282 : vec3<f32> = vec3<f32>(uv_for_0(u32(6) + which_1, uv0_1, uv1_16), f32(layer_0));
    return (textureSampleBias((extension_maps_0), (extension_sampler_0), ((_S282)).xy, i32(((_S282)).z), (frame_0.target_size_0.z)));
}

fn layer_texture_cube_0( slot_1 : u32,  direction_7 : vec3<f32>) -> vec4<f32>
{
    var at_14 : vec4<f32> = vec4<f32>(direction_7, 0.0f);
    if(slot_1 == u32(0))
    {
        return (textureSample((layer_cube_0), (layer_sampler0_0), ((at_14)).xyz, i32(((at_14)).w)));
    }
    if(slot_1 == u32(1))
    {
        return (textureSample((layer_cube_0), (layer_sampler1_0), ((at_14)).xyz, i32(((at_14)).w)));
    }
    if(slot_1 == u32(2))
    {
        return (textureSample((layer_cube_0), (layer_sampler2_0), ((at_14)).xyz, i32(((at_14)).w)));
    }
    return (textureSample((layer_cube_0), (layer_sampler3_0), ((at_14)).xyz, i32(((at_14)).w)));
}

fn layer_texture_volume_0( slot_2 : u32,  at_15 : vec3<f32>) -> vec4<f32>
{
    if(slot_2 == u32(0))
    {
        return (textureSample((layer_volume_0), (layer_sampler0_0), (at_15)));
    }
    if(slot_2 == u32(1))
    {
        return (textureSample((layer_volume_0), (layer_sampler1_0), (at_15)));
    }
    if(slot_2 == u32(2))
    {
        return (textureSample((layer_volume_0), (layer_sampler2_0), (at_15)));
    }
    return (textureSample((layer_volume_0), (layer_sampler3_0), (at_15)));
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

fn layer_operation_0( mode_3 : u32,  arg1_0 : vec4<f32>,  arg2_0 : vec4<f32>,  diffuse_0 : vec4<f32>,  factor_0 : vec4<f32>) -> vec4<f32>
{
    var _S283 : bool;
    if(mode_3 == u32(2))
    {
        _S283 = true;
    }
    else
    {
        _S283 = mode_3 == u32(18);
    }
    if(_S283)
    {
        return arg1_0;
    }
    if(mode_3 == u32(19))
    {
        _S283 = true;
    }
    else
    {
        _S283 = mode_3 == u32(20);
    }
    if(_S283)
    {
        return arg2_0;
    }
    if(mode_3 == u32(3))
    {
        return arg1_0 * arg2_0 * vec4<f32>(2.0f);
    }
    if(mode_3 == u32(4))
    {
        return arg1_0 * arg2_0 * vec4<f32>(4.0f);
    }
    if(mode_3 == u32(5))
    {
        return arg1_0 + arg2_0;
    }
    if(mode_3 == u32(6))
    {
        return arg1_0 + arg2_0 - vec4<f32>(0.5f);
    }
    if(mode_3 == u32(7))
    {
        return (arg1_0 + arg2_0 - vec4<f32>(0.5f)) * vec4<f32>(2.0f);
    }
    if(mode_3 == u32(8))
    {
        return arg1_0 + (vec4<f32>(1.0f) - arg1_0) * arg2_0;
    }
    if(mode_3 == u32(9))
    {
        return arg1_0 - arg2_0;
    }
    if(mode_3 == u32(10))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(diffuse_0.w));
    }
    if(mode_3 == u32(11))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(arg1_0.w));
    }
    if(mode_3 == u32(12))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(factor_0.w));
    }
    if(mode_3 == u32(13))
    {
        return mix(arg2_0, arg1_0, vec4<f32>(arg2_0.w));
    }
    if(mode_3 == u32(14))
    {
        return arg1_0 + vec4<f32>(arg1_0.w) * arg2_0;
    }
    if(mode_3 == u32(15))
    {
        return vec4<f32>((1.0f - arg1_0.w)) * arg2_0 + arg1_0;
    }
    if(mode_3 == u32(16))
    {
        var _S284 : f32 = arg1_0.w;
        return vec4<f32>((vec3<f32>(1.0f) - arg1_0.xyz) * arg2_0.xyz + vec3<f32>(_S284), (1.0f - _S284) * arg2_0.w + _S284);
    }
    if(mode_3 == u32(17))
    {
        var _S285 : vec3<f32> = vec3<f32>(2.0f);
        var _S286 : vec3<f32> = vec3<f32>(1.0f);
        var product_0 : f32 = dot(arg1_0.xyz * _S285 - _S286, arg2_0.xyz * _S285 - _S286);
        return vec4<f32>(product_0, product_0, product_0, product_0);
    }
    return arg1_0 * arg2_0;
}

fn projected_color_0( eye_position_1 : vec3<f32>,  eye_normal_1 : vec3<f32>,  lights_off_1 : u32) -> vec3<f32>
{
    var _S287 : vec3<f32> = vec3<f32>(1.0f);
    var _S288 : vec3<f32> = (((vec4<f32>(eye_position_1, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S289 : vec3<f32> = (((vec4<f32>(eye_normal_1, 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S290 : u32 = min(frame_0.projector_count_0.x, u32(4));
    var found_0 : vec3<f32> = _S287;
    var i_6 : u32 = u32(0);
    for(;;)
    {
        if(i_6 < _S290)
        {
        }
        else
        {
            break;
        }
        if(((lights_off_1 & (((u32(1) << ((u32(16) + i_6))))))) != u32(0))
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var clip_16 : vec4<f32> = (((vec4<f32>(_S288, 1.0f)) * (mat4x4<f32>(frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(3)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(3)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(3)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(3)]))));
        var _S291 : f32 = clip_16.w;
        if(_S291 <= 0.0f)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var ndc_0 : vec3<f32> = clip_16.xyz / vec3<f32>(_S291);
        var _S292 : bool;
        if((abs(ndc_0.x)) > 1.0f)
        {
            _S292 = true;
        }
        else
        {
            _S292 = (abs(ndc_0.y)) > 1.0f;
        }
        if(_S292)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var bounds_1 : u32 = u32(frame_0.projector_aims_0[i_6].w + 0.5f);
        var _S293 : bool;
        if(((bounds_1 & (u32(1)))) != u32(0))
        {
            _S293 = (ndc_0.z) < -1.0f;
        }
        else
        {
            _S293 = false;
        }
        if(_S293)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var _S294 : bool;
        if(((bounds_1 & (u32(2)))) != u32(0))
        {
            _S294 = (ndc_0.z) > 1.0f;
        }
        else
        {
            _S294 = false;
        }
        if(_S294)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var _S295 : vec3<f32> = (vec3<f32>(0) - (frame_0.projector_aims_0[i_6].xyz));
        var toward_0 : vec3<f32>;
        if((frame_0.projector_places_0[i_6].w) > 0.5f)
        {
            toward_0 = frame_0.projector_places_0[i_6].xyz - _S288;
        }
        else
        {
            toward_0 = _S295;
        }
        if((dot(_S289, toward_0)) <= 0.0f)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var _S296 : vec3<f32> = vec3<f32>(ndc_0.xy * vec2<f32>(0.5f) + vec2<f32>(0.5f), f32(i_6));
        var texel_1 : vec4<f32> = (textureSample((projector_images_0), (environment_sampler_0), ((_S296)).xy, i32(((_S296)).z)));
        found_0 = found_0 * mix(_S287, texel_1.xyz * frame_0.projector_colors_0[i_6].xyz, vec3<f32>(clamp(texel_1.w * frame_0.projector_colors_0[i_6].w, 0.0f, 1.0f)));
        i_6 = i_6 + u32(1);
    }
    return found_0;
}

fn hatch_line_0( coordinate_0 : f32) -> bool
{
    return (coordinate_0 - 8.0f * floor(coordinate_0 / 8.0f)) < 1.0f;
}

fn on_hatch_0( style_0 : u32,  pixel_1 : vec2<f32>) -> bool
{
    var _S297 : f32 = floor(pixel_1.x);
    var _S298 : f32 = frame_0.target_size_0.y - 1.0f - floor(pixel_1.y);
    var horizontal_0 : bool = hatch_line_0(_S298);
    var vertical_0 : bool = hatch_line_0(_S297);
    var rising_1 : bool = hatch_line_0(_S297 - _S298);
    var falling_0 : bool = hatch_line_0(_S297 + _S298);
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
        return rising_1;
    }
    if(style_0 == u32(4))
    {
        return falling_0;
    }
    var _S299 : bool;
    if(style_0 == u32(5))
    {
        if(horizontal_0)
        {
            _S299 = true;
        }
        else
        {
            _S299 = vertical_0;
        }
        return _S299;
    }
    if(style_0 == u32(6))
    {
        if(rising_1)
        {
            _S299 = true;
        }
        else
        {
            _S299 = falling_0;
        }
        return _S299;
    }
    return false;
}

struct RippleTerms_0
{
     slope_3 : vec2<f32>,
     curvature_2 : vec3<f32>,
};

fn RippleTerms_x24init_0( slope_4 : vec2<f32>,  curvature_3 : vec3<f32>) -> RippleTerms_0
{
    var _S300 : RippleTerms_0;
    _S300.slope_3 = slope_4;
    _S300.curvature_2 = curvature_3;
    return _S300;
}

fn wave_gust_0( at_16 : vec2<f32>,  heading_0 : f32,  when_0 : f32,  scale_1 : f32,  speed_0 : f32) -> f32
{
    var _S301 : f32 = speed_0 * 0.60000002384185791f * when_0;
    var total_0 : f32 = 0.0f;
    var i_7 : u32 = u32(0);
    for(;;)
    {
        if(i_7 < u32(2))
        {
        }
        else
        {
            break;
        }
        var angle_1 : f32 = heading_0 + GUST_TRAINS_0[i_7].x;
        var _S302 : f32 = total_0 + sin(6.28318548202514648f * (at_16.x * cos(angle_1) + at_16.y * sin(angle_1) - _S301) / (scale_1 * GUST_TRAINS_0[i_7].y));
        var _S303 : u32 = i_7 + u32(1);
        total_0 = _S302;
        i_7 = _S303;
    }
    return 0.10000000149011612f + 1.5f * (0.5f + 0.25f * total_0);
}

fn ripple_terms_0( surface_2 : vec2<f32>,  footprint_0 : f32,  wave0_4 : vec4<f32>,  wave1_4 : vec4<f32>,  wave2_4 : vec4<f32>) -> RippleTerms_0
{
    var none_0 : RippleTerms_0 = RippleTerms_x24init_0(vec2<f32>(0.0f), vec3<f32>(0.0f));
    var flowing_0 : bool;
    if((wave0_4.y) <= 0.0f)
    {
        flowing_0 = true;
    }
    else
    {
        flowing_0 = (wave0_4.w) <= 0.0f;
    }
    if(flowing_0)
    {
        return none_0;
    }
    var flow_1 : vec2<f32> = wave1_4.yz;
    if((flow_1.x) != 0.0f)
    {
        flowing_0 = true;
    }
    else
    {
        flowing_0 = (flow_1.y) != 0.0f;
    }
    var moving_0 : bool;
    if((wave0_4.x) != 0.0f)
    {
        moving_0 = (wave0_4.z) != 0.0f;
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
        when_1 = wave1_4.w;
    }
    else
    {
        when_1 = 0.0f;
    }
    var drift_0 : vec2<f32> = surface_2 - flow_1 * vec2<f32>(when_1);
    var heading_1 : f32 = wave_heading_0(flow_1, wave2_4.w);
    var _S304 : f32 = max(wave1_4.x, 9.99999997475242708e-07f);
    var _S305 : f32 = wave0_4.w * wave_gust_0(drift_0, heading_1, when_1, _S304, wave0_4.z);
    var terms_4 : RippleTerms_0 = none_0;
    var i_8 : u32 = u32(0);
    for(;;)
    {
        if(i_8 < u32(16))
        {
        }
        else
        {
            break;
        }
        var _S306 : u32 = i_8;
        var wavelength_0 : f32 = _S304 * DETAIL_0[i_8].x;
        var shown_2 : f32;
        if(footprint_0 > 0.0f)
        {
            shown_2 = clamp((wavelength_0 / footprint_0 - 2.0f) / 2.0f, 0.0f, 1.0f);
        }
        else
        {
            shown_2 = 1.0f;
        }
        var angle_2 : f32 = heading_1 + DETAIL_0[_S306].y;
        var _S307 : f32 = cos(angle_2);
        var _S308 : f32 = sin(angle_2);
        var direction_8 : vec2<f32> = vec2<f32>(_S307, _S308);
        var number_1 : f32 = 6.28318548202514648f / wavelength_0;
        var phase_1 : f32 = number_1 * dot(drift_0, direction_8) - sqrt(9.81000041961669922f * number_1) * when_1 + DETAIL_0[_S306].w + wave_seed_phase_0(wave2_4.x, i_8);
        var share_1 : f32 = _S305 * DETAIL_0[_S306].z * shown_2;
        terms_4.slope_3 = terms_4.slope_3 + vec2<f32>((share_1 * cos(phase_1))) * direction_8;
        terms_4.curvature_2 = terms_4.curvature_2 - vec3<f32>((share_1 * number_1 * sin(phase_1))) * vec3<f32>(_S307 * _S307, _S307 * _S308, _S308 * _S308);
        i_8 = i_8 + u32(1);
    }
    return terms_4;
}

fn wave_ripple_0( surface_3 : vec2<f32>,  footprint_1 : f32,  wave0_5 : vec4<f32>,  wave1_5 : vec4<f32>,  wave2_5 : vec4<f32>) -> vec2<f32>
{
    return ripple_terms_0(surface_3, footprint_1, wave0_5, wave1_5, wave2_5).slope_3;
}

struct WetSurface_0
{
     albedo_1 : vec3<f32>,
     roughness_1 : f32,
     normal_34 : vec3<f32>,
     film_0 : f32,
     film_normal_0 : vec3<f32>,
     film_roughness_0 : f32,
     puddle_0 : f32,
};

fn WetSurface_x24init_0( albedo_2 : vec3<f32>,  roughness_2 : f32,  normal_35 : vec3<f32>,  film_1 : f32,  film_normal_1 : vec3<f32>,  film_roughness_1 : f32,  puddle_1 : f32) -> WetSurface_0
{
    var _S309 : WetSurface_0;
    _S309.albedo_1 = albedo_2;
    _S309.roughness_1 = roughness_2;
    _S309.normal_34 = normal_35;
    _S309.film_0 = film_1;
    _S309.film_normal_0 = film_normal_1;
    _S309.film_roughness_0 = film_roughness_1;
    _S309.puddle_0 = puddle_1;
    return _S309;
}

fn weather_hash_0( value_1 : u32) -> u32
{
    var _S310 : u32 = ((value_1 ^ (((value_1 >> (u32(16))))))) * u32(2146121005);
    var _S311 : u32 = ((_S310 ^ (((_S310 >> (u32(15))))))) * u32(2221713035);
    return (_S311 ^ (((_S311 >> (u32(16))))));
}

fn weather_random_0( cell_4 : vec2<i32>,  stream_0 : u32,  which_2 : u32) -> f32
{
    return f32(((weather_hash_0(weather_hash_0(((((u32(cell_4.x) * u32(2654435761)) ^ ((weather_hash_0(u32(cell_4.y) * u32(2246822507) + stream_0 * u32(3266489909)))))) ^ ((which_2 * u32(668265263))))))) & (u32(16777215)))) / 1.6777216e+07f;
}

fn weather_noise_0( p_3 : vec2<f32>,  stream_1 : u32) -> f32
{
    var _S312 : vec2<i32> = vec2<i32>(floor(p_3));
    var at_17 : vec2<f32> = fract(p_3);
    var smooth_at_0 : vec2<f32> = at_17 * at_17 * (vec2<f32>(3.0f) - vec2<f32>(2.0f) * at_17);
    var _S313 : f32 = smooth_at_0.x;
    return mix(mix(weather_random_0(_S312, stream_1, u32(0)), weather_random_0(_S312 + vec2<i32>(i32(1), i32(0)), stream_1, u32(0)), _S313), mix(weather_random_0(_S312 + vec2<i32>(i32(0), i32(1)), stream_1, u32(0)), weather_random_0(_S312 + vec2<i32>(i32(1), i32(1)), stream_1, u32(0)), _S313), smooth_at_0.y);
}

fn puddle_field_0( ground_0 : vec2<f32>,  frequency_0 : f32) -> f32
{
    var p_4 : vec2<f32> = ground_0 * vec2<f32>(frequency_0);
    var _S314 : vec2<f32> = p_4 * vec2<f32>(0.69999998807907104f);
    var p_5 : vec2<f32> = p_4 + (vec2<f32>(weather_noise_0(_S314 + vec2<f32>(5.0f), u32(3)), weather_noise_0(_S314 + vec2<f32>(11.0f), u32(4))) - vec2<f32>(0.5f)) * vec2<f32>(0.89999997615814209f);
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
    var height_2 : f32 = puddle_field_0(world_2.xz, weather1_0.x);
    var threshold_0 : f32 = mix(0.94999998807907104f, 0.30000001192092896f, sqrt(coverage_0));
    (*puddle_2) = flat_ground_0 * smoothstep(threshold_0, threshold_0 + 0.05000000074505806f, height_2);
    (*rim_0) = flat_ground_0 * smoothstep(threshold_0 - 0.11999999731779099f, threshold_0, height_2);
    return;
}

fn pool_mask_0( weather1_1 : vec4<f32>,  world_3 : vec3<f32>,  wet_0 : f32) -> f32
{
    var _S315 : vec2<f32> = world_3.xz * vec2<f32>(weather1_1.x);
    var level_0 : f32 = mix(0.85000002384185791f, 0.44999998807907104f, wet_0 * wet_0);
    return smoothstep(level_0, level_0 + 0.10000000149011612f, weather_noise_0(_S315 * vec2<f32>(11.0f), u32(5)) * 0.60000002384185791f + weather_noise_0(_S315 * vec2<f32>(29.0f) + vec2<f32>(3.0f), u32(6)) * 0.40000000596046448f);
}

fn ripple_slope_0( ground_1 : vec2<f32>,  clock_0 : f32,  rain_0 : f32) -> vec2<f32>
{
    var slope_5 : vec2<f32> = vec2<f32>(0.0f);
    if(rain_0 <= 0.0f)
    {
        return slope_5;
    }
    var slope_6 : vec2<f32> = slope_5;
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
        var _S316 : u32 = layer_1;
        var _S317 : vec2<f32> = vec2<f32>(vec2<f32>(0.55000001192092896f, 0.89999997615814209f)[layer_1]);
        var _S318 : f32 = f32(layer_1);
        var scaled_1 : vec2<f32> = ground_1 / _S317 + vec2<f32>(_S318 * 17.29999923706054688f, _S318 * 9.10000038146972656f);
        var _S319 : vec2<i32> = vec2<i32>(floor(scaled_1));
        var _S320 : vec2<f32> = vec2<f32>(0.5f);
        var inside_0 : vec2<f32> = fract(scaled_1) - _S320;
        var _S321 : u32 = u32(10) + layer_1;
        if((weather_random_0(_S319, _S321, u32(0))) > (rain_0 * 1.14999997615814209f))
        {
            layer_1 = layer_1 + u32(1);
            continue;
        }
        var age_0 : f32 = fract(clock_0 / (0.69999998807907104f + 0.89999997615814209f * weather_random_0(_S319, _S321, u32(1))) + weather_random_0(_S319, _S321, u32(2)));
        var offset_1 : vec2<f32> = (inside_0 - (vec2<f32>(weather_random_0(_S319, _S321, u32(3)), weather_random_0(_S319, _S321, u32(4))) - _S320) * vec2<f32>(0.40000000596046448f)) * _S317;
        var distance_0 : f32 = length(offset_1);
        var away_0 : f32 = distance_0 - age_0 * 0.30000001192092896f * vec2<f32>(0.55000001192092896f, 0.89999997615814209f)[_S316];
        var envelope_0 : f32 = exp(- away_0 * away_0 / 0.00064799992833287f) * pow(1.0f - age_0, 1.5f);
        var wave_0 : f32 = cos(away_0 * 6.28318548202514648f / 0.04500000178813934f);
        var slope_7 : vec2<f32>;
        if(distance_0 > 0.00009999999747379f)
        {
            slope_7 = slope_6 + offset_1 / vec2<f32>(distance_0) * vec2<f32>((wave_0 * envelope_0 * 0.55000001192092896f));
        }
        else
        {
            slope_7 = slope_6;
        }
        slope_6 = slope_7;
        layer_1 = layer_1 + u32(1);
    }
    return slope_6;
}

fn wet_surface_0( weather0_1 : vec4<f32>,  weather1_2 : vec4<f32>,  world_4 : vec3<f32>,  geometric_normal_0 : vec3<f32>,  normal_36 : vec3<f32>,  albedo_3 : vec3<f32>,  roughness_3 : f32,  metallic_1 : f32,  dry_0 : bool) -> WetSurface_0
{
    var result_15 : WetSurface_0;
    result_15.albedo_1 = albedo_3;
    result_15.roughness_1 = roughness_3;
    result_15.normal_34 = normal_36;
    result_15.film_0 = 0.0f;
    result_15.film_normal_0 = geometric_normal_0;
    result_15.film_roughness_0 = 0.31999999284744263f;
    result_15.puddle_0 = 0.0f;
    var _S322 : bool;
    if(dry_0)
    {
        _S322 = true;
    }
    else
    {
        _S322 = (weather1_2.w) < 0.5f;
    }
    if(_S322)
    {
        return result_15;
    }
    var _S323 : f32 = geometric_normal_0.y;
    var puddle_3 : f32;
    var rim_1 : f32;
    puddle_masks_0(weather0_1, weather1_2, world_4, _S323, &(puddle_3), &(rim_1));
    var _S324 : f32 = weather0_1.x;
    var _S325 : f32 = max(_S324, max(rim_1, puddle_3));
    if(_S325 <= 0.0f)
    {
        return result_15;
    }
    result_15.albedo_1 = pow(max(albedo_3, vec3<f32>(0.00009999999747379f)), vec3<f32>((1.0f + 0.60000002384185791f * (_S325 * (1.0f - metallic_1))))) * vec3<f32>(mix(1.0f, 0.69999998807907104f, puddle_3));
    result_15.roughness_1 = mix(mix(roughness_3, min(roughness_3, 0.03999999910593033f + 0.14000000059604645f * roughness_3), _S325), 0.02999999932944775f, puddle_3);
    result_15.film_0 = min(_S325 * 0.5f + puddle_3 * 0.44999998807907104f, 0.94999998807907104f) * smoothstep(-0.20000000298023224f, 0.60000002384185791f, _S323);
    var pool_0 : f32 = pool_mask_0(weather1_2, world_4, _S324) * smoothstep(0.80000001192092896f, 0.97000002861022949f, _S323) * _S324;
    result_15.film_roughness_0 = mix(mix(clamp(0.05000000074505806f + 0.30000001192092896f * roughness_3, 0.11999999731779099f, 1.0f), 0.09000000357627869f, pool_0), 0.02999999932944775f, puddle_3);
    var _S326 : f32 = max(pool_0 * 0.75f, puddle_3);
    const _S327 : vec3<f32> = vec3<f32>(0.0f, 1.0f, 0.0f);
    if(puddle_3 > 0.0f)
    {
        _S322 = (weather0_1.z) > 0.0f;
    }
    else
    {
        _S322 = false;
    }
    var water_0 : vec3<f32>;
    if(_S322)
    {
        var slope_8 : vec2<f32> = ripple_slope_0(world_4.xz, weather0_1.w, weather0_1.z) * vec2<f32>(puddle_3);
        water_0 = normalize(vec3<f32>(- slope_8.x, 1.0f, - slope_8.y));
    }
    else
    {
        water_0 = _S327;
    }
    result_15.normal_34 = normalize(mix(normal_36, water_0, vec3<f32>(puddle_3)));
    result_15.film_normal_0 = normalize(mix(normal_36, mix(geometric_normal_0, water_0, vec3<f32>(puddle_3)), vec3<f32>(_S326)));
    result_15.puddle_0 = puddle_3;
    return result_15;
}

fn world_to_eye_0( direction_9 : vec3<f32>) -> vec3<f32>
{
    var _S328 : mat4x4<f32> = mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]);
    return normalize((((mat3x3<f32>(_S328[i32(0)].xyz, _S328[i32(1)].xyz, _S328[i32(2)].xyz)) * (direction_9))));
}

fn zone_probe_0( i_9 : u32) -> f32
{
    return f32(i32(zone_states_0[zone_slot_0].light_0[i_9].z + 0.5f));
}

fn env_radiance_0( d_4 : vec3<f32>,  rough_1 : f32) -> vec3<f32>
{
    if((ibl_mode_0()) > 1.5f)
    {
        var lod_0 : f32 = rough_1 * frame_0.ibl_0.w;
        var _S329 : vec4<f32> = vec4<f32>(d_4, 0.0f);
        var c_5 : vec3<f32> = (textureSampleLevel((prefilter_map_0), (environment_sampler_0), ((_S329)).xyz, i32(((_S329)).w), (lod_0))).xyz * vec3<f32>(zone_scene_0);
        var i_10 : u32 = u32(0);
        for(;;)
        {
            if(i_10 < zone_count_0)
            {
            }
            else
            {
                break;
            }
            if((zone_share_0[i_10]) > 0.0f)
            {
                var _S330 : vec4<f32> = vec4<f32>(d_4, zone_probe_0(i_10));
                c_5 = c_5 + (textureSampleLevel((prefilter_map_0), (environment_sampler_0), ((_S330)).xyz, i32(((_S330)).w), (lod_0))).xyz * vec3<f32>(zone_share_0[i_10]);
            }
            i_10 = i_10 + u32(1);
        }
        return c_5 * vec3<f32>(frame_0.ibl_0.y);
    }
    if((ibl_mode_0()) > 0.5f)
    {
        return mix(env_color_0(d_4), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((rough_1 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
    }
    return frame_0.ambient_0.xyz * vec3<f32>(zone_all_0);
}

fn planar_sample_0( eye_7 : vec3<f32>,  n_1 : vec3<f32>,  rough_2 : f32) -> vec4<f32>
{
    if(mirror_slot_0 == u32(0))
    {
        return vec4<f32>(0.0f);
    }
    var mirror_0 : MirrorState_std430_0 = mirror_states_0[mirror_slot_0];
    var clip_17 : vec4<f32> = ((((((vec4<f32>(eye_7, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]))))) * (mat4x4<f32>(mirror_0.to_clip_0.data_2[i32(0)][i32(0)], mirror_0.to_clip_0.data_2[i32(1)][i32(0)], mirror_0.to_clip_0.data_2[i32(2)][i32(0)], mirror_0.to_clip_0.data_2[i32(3)][i32(0)], mirror_0.to_clip_0.data_2[i32(0)][i32(1)], mirror_0.to_clip_0.data_2[i32(1)][i32(1)], mirror_0.to_clip_0.data_2[i32(2)][i32(1)], mirror_0.to_clip_0.data_2[i32(3)][i32(1)], mirror_0.to_clip_0.data_2[i32(0)][i32(2)], mirror_0.to_clip_0.data_2[i32(1)][i32(2)], mirror_0.to_clip_0.data_2[i32(2)][i32(2)], mirror_0.to_clip_0.data_2[i32(3)][i32(2)], mirror_0.to_clip_0.data_2[i32(0)][i32(3)], mirror_0.to_clip_0.data_2[i32(1)][i32(3)], mirror_0.to_clip_0.data_2[i32(2)][i32(3)], mirror_0.to_clip_0.data_2[i32(3)][i32(3)]))));
    var _S331 : f32 = clip_17.w;
    if(_S331 <= 0.0f)
    {
        return vec4<f32>(0.0f);
    }
    var _S332 : vec2<f32> = mirror_0.tile_0.xy;
    var uv_27 : vec2<f32> = clip_17.xy / vec2<f32>(_S331) * _S332 + mirror_0.tile_0.zw;
    var _S333 : vec2<f32> = mirror_0.bounds_0.xy;
    var _S334 : bool;
    if((any((uv_27 < _S333))))
    {
        _S334 = true;
    }
    else
    {
        _S334 = (any((uv_27 > (mirror_0.bounds_0.zw))));
    }
    if(_S334)
    {
        return vec4<f32>(0.0f);
    }
    var _S335 : mat4x4<f32> = mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]);
    var level_1 : vec3<f32> = normalize((((mat3x3<f32>(_S335[i32(0)].xyz, _S335[i32(1)].xyz, _S335[i32(2)].xyz)) * (mirror_0.normal_0.xyz))));
    var level_2 : vec3<f32>;
    if((dot(level_1, n_1)) < 0.0f)
    {
        level_2 = (vec3<f32>(0) - (level_1));
    }
    else
    {
        level_2 = level_1;
    }
    return (textureSampleLevel((planar_atlas_0), (environment_sampler_0), (clamp(uv_27 + (n_1 - level_2).xy * vec2<f32>(mirror_0.normal_0.w) * vec2<f32>(2.0f) * _S332, _S333, mirror_0.bounds_0.zw)), (mirror_0.flags_2.z * clamp(rough_2 / 0.60000002384185791f, 0.0f, 1.0f))));
}

fn planar_reflected_0( eye_8 : vec3<f32>,  probe_0 : vec3<f32>,  n_2 : vec3<f32>,  rough_3 : f32) -> vec3<f32>
{
    if(mirror_slot_0 == u32(0))
    {
        return probe_0;
    }
    var mirrored_0 : vec4<f32> = planar_sample_0(eye_8, n_2, rough_3);
    return vec3<f32>(mirror_states_0[mirror_slot_0].flags_2.y) * mix(probe_0, mirrored_0.xyz / vec3<f32>(max(frame_0.display_0.x, 9.99999997475242708e-07f)), vec3<f32>(mirrored_0.w));
}

fn prepare_shadow_lookup_0()
{
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    var _S336 : u32 = u32(shadows_0.params_1.x + 0.5f);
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
        if(s_1 >= _S336)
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

fn shadows_wanted_0() -> bool
{
    return (shadows_0.params_1.x) > 0.5f;
}

fn light_clip_0( layer_2 : i32,  eye_9 : vec3<f32>) -> vec3<f32>
{
    var lc_0 : vec4<f32> = (((vec4<f32>(eye_9, 1.0f)) * (mat4x4<f32>(shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(3)]))));
    var _S337 : f32 = lc_0.w;
    if(_S337 <= 0.0f)
    {
        return vec3<f32>(-1.0f);
    }
    var _S338 : vec3<f32> = vec3<f32>(0.5f);
    return lc_0.xyz / vec3<f32>(_S337) * _S338 + _S338;
}

fn in_map_0( p_6 : vec3<f32>) -> bool
{
    var _S339 : f32 = p_6.x;
    var _S340 : bool;
    if(_S339 >= 0.0f)
    {
        _S340 = _S339 <= 1.0f;
    }
    else
    {
        _S340 = false;
    }
    if(_S340)
    {
        _S340 = (p_6.y) >= 0.0f;
    }
    else
    {
        _S340 = false;
    }
    if(_S340)
    {
        _S340 = (p_6.y) <= 1.0f;
    }
    else
    {
        _S340 = false;
    }
    if(_S340)
    {
        _S340 = (p_6.z) <= 1.0f;
    }
    else
    {
        _S340 = false;
    }
    return _S340;
}

fn depth_bias_0( layer_3 : i32,  depth_0 : f32) -> f32
{
    var k_4 : vec3<f32> = shadows_0.biases_0[layer_3].xyz;
    return k_4.x * (k_4.y - depth_0) + k_4.z;
}

fn map_uv_0( p_7 : vec3<f32>) -> vec2<f32>
{
    return vec2<f32>(p_7.x, 1.0f - p_7.y);
}

fn blocker_depth_0( uv_28 : vec2<f32>,  layer_4 : i32,  receiver_0 : f32,  bias_0 : f32) -> f32
{
    var width_0 : u32;
    var height_3 : u32;
    var layers_1 : u32;
    {var dim = textureDimensions((shadow_maps_0));((width_0)) = dim.x;((height_3)) = dim.y;((layers_1)) = textureNumLayers((shadow_maps_0));};
    var _S341 : f32 = f32(width_0);
    var _S342 : f32 = max(2.0f, 6.0f);
    var sum_1 : f32 = 0.0f;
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
        var sum_2 : f32 = sum_1;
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
            var _S343 : vec4<i32> = vec4<i32>(clamp(vec2<i32>(floor((uv_28 + vec2<f32>(f32(x_5), f32(y_5)) * vec2<f32>((_S342 * 0.5f)) * vec2<f32>(shadows_0.params_1.z)) * vec2<f32>(_S341))), vec2<i32>(i32(0)), vec2<i32>((i32(_S341) - i32(1)))), layer_4, i32(0));
            var d_5 : f32 = (textureLoad((shadow_maps_0), ((_S343)).xy, i32(((_S343)).z), ((_S343)).w));
            if(d_5 < (receiver_0 - bias_0))
            {
                var _S344 : f32 = count_3 + 1.0f;
                sum_2 = sum_2 + d_5;
                count_3 = _S344;
            }
            y_5 = y_5 + i32(1);
        }
        var _S345 : i32 = x_5 + i32(1);
        sum_1 = sum_2;
        count_2 = count_3;
        x_5 = _S345;
    }
    if(count_2 > 0.0f)
    {
        return sum_1 / count_2;
    }
    return -1.0f;
}

fn pcf_0( uv_29 : vec2<f32>,  layer_5 : i32,  reference_0 : f32,  radius_texels_0 : f32) -> f32
{
    var r_1 : i32 = i32(clamp(ceil(radius_texels_0 * 0.5f), 1.0f, 2.0f));
    var _S346 : f32 = radius_texels_0 / f32(r_1);
    var _S347 : i32 = - r_1;
    var sum_3 : f32 = 0.0f;
    var count_4 : f32 = 0.0f;
    var x_6 : i32 = _S347;
    for(;;)
    {
        if(x_6 <= r_1)
        {
        }
        else
        {
            break;
        }
        var y_6 : i32 = _S347;
        for(;;)
        {
            if(y_6 <= r_1)
            {
            }
            else
            {
                break;
            }
            var _S348 : vec3<f32> = vec3<f32>(uv_29 + vec2<f32>(f32(x_6), f32(y_6)) * vec2<f32>(_S346) * vec2<f32>(shadows_0.params_1.z), f32(layer_5));
            var _S349 : f32 = sum_3 + (textureSampleCompareLevel((shadow_maps_0), (shadow_sampler_0), ((_S348)).xy, i32(((_S348)).z), (reference_0)));
            var _S350 : f32 = count_4 + 1.0f;
            var _S351 : i32 = y_6 + i32(1);
            sum_3 = _S349;
            count_4 = _S350;
            y_6 = _S351;
        }
        x_6 = x_6 + i32(1);
    }
    return sum_3 / count_4;
}

fn spot_shadow_0( layer_6 : i32,  eye_10 : vec3<f32>) -> f32
{
    var p_8 : vec3<f32> = light_clip_0(layer_6, eye_10);
    if(!in_map_0(p_8))
    {
        return 1.0f;
    }
    var _S352 : f32 = p_8.z;
    var _S353 : f32 = depth_bias_0(layer_6, _S352);
    var reference_1 : f32 = _S352 - _S353;
    var uv_30 : vec2<f32> = map_uv_0(p_8);
    if((shadows_0.params_1.w) > 0.5f)
    {
        var blocker_0 : f32 = blocker_depth_0(uv_30, layer_6, _S352, _S353);
        if(blocker_0 < 0.0f)
        {
            return 1.0f;
        }
        return pcf_0(uv_30, layer_6, reference_1, clamp(3.0f + max(_S352 - blocker_0, 0.0f) * 0.01999999955296516f * 3000.0f, 3.0f, 12.0f));
    }
    return pcf_0(uv_30, layer_6, reference_1, 2.0f);
}

fn directional_shadow_0( slot_4 : u32,  eye_11 : vec3<f32>,  receiver_1 : vec3<f32>) -> f32
{
    var cascade_0 : i32;
    var cascades_0 : i32 = i32(shadows_0.info_0[slot_4].w + 0.5f);
    var first_2 : i32 = i32(shadows_0.fades_0[slot_4].z + 0.5f);
    var _S354 : i32 = cascades_0 - i32(1);
    var depth_1 : f32 = - eye_11.z;
    var i_11 : i32 = i32(0);
    for(;;)
    {
        if(i_11 < cascades_0)
        {
        }
        else
        {
            cascade_0 = _S354;
            break;
        }
        if(depth_1 <= (shadows_0.splits_0[slot_4][i_11]))
        {
            cascade_0 = i_11;
            break;
        }
        i_11 = i_11 + i32(1);
    }
    var layer_7 : i32 = first_2 + cascade_0;
    var p_9 : vec3<f32> = light_clip_0(layer_7, receiver_1);
    if(!in_map_0(p_9))
    {
        return 1.0f;
    }
    var _S355 : f32 = p_9.z;
    var reference_2 : f32 = _S355 - depth_bias_0(layer_7, _S355);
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
    var _S356 : f32 = fade_0.y;
    var lit_1 : f32;
    if(_S356 > 0.0f)
    {
        lit_1 = mix(lit_0, 1.0f, smoothstep(fade_0.x, _S356, depth_1));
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
    var direction_10 : vec3<f32> = (((vec4<f32>(receiver_2, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz - shadows_0.cube_centres_0[cube_0].xyz;
    var _S357 : f32 = max(max(abs(direction_10.x), abs(direction_10.y)), abs(direction_10.z));
    if(_S357 <= 0.0f)
    {
        return 1.0f;
    }
    var near_plane_0 : f32 = centre_0.w;
    var far_plane_0 : f32 = range_0.x;
    var depth_2 : f32 = 0.5f * ((2.0f * far_plane_0 * near_plane_0 / _S357 - (far_plane_0 + near_plane_0)) / (near_plane_0 - far_plane_0)) + 0.5f;
    var reference_3 : f32 = depth_2 - (range_0.y * (range_0.z - depth_2) + range_0.w);
    if(reference_3 < 0.0f)
    {
        return 1.0f;
    }
    var _S358 : vec4<f32> = vec4<f32>(direction_10, f32(cube_0));
    return (textureSampleCompareLevel((shadow_cubes_0), (shadow_sampler_0), ((_S358)).xyz, i32(((_S358)).w), (reference_3)));
}

fn mapped_shadow_0( index_12 : u32,  eye_12 : vec3<f32>,  normal_37 : vec3<f32>) -> f32
{
    var _S359 : bool;
    if(index_12 < u32(32))
    {
        _S359 = ((mapped_lights_0 & (((u32(1) << (index_12)))))) == u32(0);
    }
    else
    {
        _S359 = !mapped_late_0;
    }
    if(_S359)
    {
        return 1.0f;
    }
    var _S360 : vec3<f32> = eye_12 + normal_37 * vec3<f32>(shadows_0.params_1.y);
    var _S361 : u32 = u32(shadows_0.params_1.x + 0.5f);
    var s_2 : u32 = u32(0);
    for(;;)
    {
        if(s_2 < _S361)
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
            lit_2 = spot_shadow_0(i32(shadows_0.fades_0[s_2].z + 0.5f), _S360);
        }
        else
        {
            if((shadows_0.info_0[s_2].y) < 1.5f)
            {
                lit_2 = directional_shadow_0(s_2, eye_12, _S360);
            }
            else
            {
                lit_2 = cube_shadow_0(u32(shadows_0.fades_0[s_2].z + 0.5f), _S360);
            }
        }
        return mix(1.0f, lit_2, shadows_0.info_0[s_2].z);
    }
    return 1.0f;
}

fn shadow_factor_0( index_13 : u32,  eye_13 : vec3<f32>,  normal_38 : vec3<f32>,  far_side_0 : bool) -> f32
{
    return mapped_shadow_0(index_13, eye_13, normal_38);
}

fn x3d_attenuation_0( light_6 : Light_0,  distance_to_1 : f32) -> f32
{
    var _S362 : f32 = light_6.kind_0.z;
    var _S363 : bool;
    if(_S362 > 0.0f)
    {
        _S363 = distance_to_1 > _S362;
    }
    else
    {
        _S363 = false;
    }
    if(_S363)
    {
        return 0.0f;
    }
    var a_7 : vec3<f32> = light_6.attenuation_1.xyz;
    return 1.0f / max(a_7.x + a_7.y * distance_to_1 + a_7.z * distance_to_1 * distance_to_1, max(light_6.kind_0.w, 0.00009999999747379f));
}

fn x3d_spot_effect_0( light_7 : Light_0,  to_light_4 : vec3<f32>) -> f32
{
    var cos_angle_0 : f32 = dot((vec3<f32>(0) - (to_light_4)), normalize(light_7.direction_0.xyz));
    var cutoff_1 : f32 = cos(light_7.spot_0.y);
    var beam_0 : f32 = cos(light_7.spot_0.x);
    if(cos_angle_0 < cutoff_1)
    {
        return 0.0f;
    }
    if(cos_angle_0 > beam_0)
    {
        return 1.0f;
    }
    return (cos_angle_0 - cutoff_1) / (beam_0 - cutoff_1);
}

fn phong_light_0( light_8 : Light_0,  normal_39 : vec3<f32>,  view_3 : vec3<f32>,  eye_14 : vec3<f32>,  diffuse_1 : vec3<f32>,  ambient_material_0 : vec3<f32>,  specular_material_0 : vec3<f32>,  shininess_0 : f32,  shadow_0 : f32) -> vec3<f32>
{
    var _S364 : i32 = i32(light_8.kind_0.x + 0.5f);
    var attenuation_9 : f32;
    var to_light_5 : vec3<f32>;
    if(_S364 == i32(1))
    {
        var _S365 : vec3<f32> = normalize((vec3<f32>(0) - (light_8.direction_0.xyz)));
        attenuation_9 = 1.0f;
        to_light_5 = _S365;
    }
    else
    {
        var offset_2 : vec3<f32> = light_8.position_0.xyz - eye_14;
        var dist_3 : f32 = length(offset_2);
        var to_light_6 : vec3<f32> = offset_2 / vec3<f32>(max(dist_3, 0.00009999999747379f));
        var attenuation_10 : f32 = x3d_attenuation_0(light_8, dist_3);
        if(_S364 == i32(3))
        {
            attenuation_9 = attenuation_10 * x3d_spot_effect_0(light_8, to_light_6);
        }
        else
        {
            attenuation_9 = attenuation_10;
        }
        to_light_5 = to_light_6;
    }
    if(attenuation_9 <= 0.0f)
    {
        return vec3<f32>(0.0f);
    }
    var _S366 : vec3<f32> = light_8.color_0.xyz;
    var color_42 : vec3<f32> = _S366 * vec3<f32>(light_8.kind_0.y);
    var ambient_1 : vec3<f32> = _S366 * vec3<f32>(light_8.color_0.w) * ambient_material_0;
    var diffuse_light_0 : vec3<f32> = diffuse_1 * color_42 * vec3<f32>(max(dot(normal_39, to_light_5), 0.0f));
    var half_vector_0 : vec3<f32> = to_light_5 + view_3;
    var n_dot_h_1 : f32;
    if((dot(half_vector_0, half_vector_0)) > 9.999999960041972e-13f)
    {
        n_dot_h_1 = max(dot(normal_39, normalize(half_vector_0)), 0.0f);
    }
    else
    {
        n_dot_h_1 = 0.0f;
    }
    var highlight_0 : f32;
    if(shininess_0 > 0.0f)
    {
        highlight_0 = pow(n_dot_h_1, shininess_0 * 128.0f);
    }
    else
    {
        highlight_0 = 1.0f;
    }
    return vec3<f32>((shadow_0 * attenuation_9)) * (ambient_1 + diffuse_light_0 + specular_material_0 * color_42 * vec3<f32>(highlight_0));
}

fn ir_f0_from_ior_0( t_2 : vec3<f32>,  i_12 : f32) -> vec3<f32>
{
    var _S367 : vec3<f32> = vec3<f32>(i_12);
    var r_2 : vec3<f32> = (t_2 - _S367) / (t_2 + _S367);
    return r_2 * r_2;
}

fn ir_schlick_0( f0_2 : vec3<f32>,  vh_0 : f32) -> vec3<f32>
{
    return f0_2 + (vec3<f32>(1.0f) - f0_2) * vec3<f32>(pow(1.0f - vh_0, 5.0f));
}

fn ir_sensitivity_0( opd_0 : f32,  shift_0 : vec3<f32>) -> vec3<f32>
{
    var phase_2 : f32 = 6.28318548202514648f * opd_0 * 9.99999971718068537e-10f;
    const variance_0 : vec3<f32> = vec3<f32>(4.327799808e+09f, 9.304599552e+09f, 6.612100096e+09f);
    var _S368 : vec3<f32> = vec3<f32>(phase_2);
    var _S369 : vec3<f32> = vec3<f32>(5.48560003844900113e-13f, 4.42010008238832852e-13f, 5.24810013155518895e-13f) * sqrt(vec3<f32>(6.28318548202514648f) * variance_0) * cos(vec3<f32>(1.681e+06f, 1.7953e+06f, 2.2084e+06f) * _S368 + shift_0) * exp((vec3<f32>(0) - (variance_0)) * _S368 * _S368);
    var xyz_0 : vec3<f32> = _S369;
    xyz_0[i32(0)] = _S369.x + 9.74699989231449238e-14f * sqrt(2.845152256e+10f) * cos(2.2399e+06f * phase_2 + shift_0.x) * exp(-4.528200192e+09f * phase_2 * phase_2);
    var _S370 : vec3<f32> = xyz_0 / vec3<f32>(1.06850002623559703e-07f);
    xyz_0 = _S370;
    return (((mat3x3<f32>(3.24045419692993164f, -0.96926599740982056f, 0.05564339831471443f, -1.53713846206665039f, 1.87601077556610107f, -0.20402589440345764f, -0.49853140115737915f, 0.04155600070953369f, 1.05722522735595703f)) * (_S370)));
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
    var _S371 : vec3<f32> = vec3<f32>(film_ior_0);
    var r12_0 : f32 = ir_schlick_0(vec3<f32>(ir_f0_from_ior_0(_S371, outside_ior_0).x), cos_theta1_0).x;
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
    var _S372 : vec3<f32> = vec3<f32>(0.0f);
    var _S373 : vec3<f32> = vec3<f32>(0.99989998340606689f);
    var root_0 : vec3<f32> = sqrt(clamp(base_f0_0, _S372, _S373));
    var _S374 : vec3<f32> = vec3<f32>(1.0f);
    var base_ior_0 : vec3<f32> = (_S374 + root_0) / (_S374 - root_0);
    var r23_0 : vec3<f32> = ir_schlick_0(ir_f0_from_ior_0(base_ior_0, film_ior_0), cos_theta2_0);
    var _S375 : f32 = 2.0f * film_ior_0 * thickness_0 * cos_theta2_0;
    var _S376 : vec3<f32> = vec3<f32>((3.14159274101257324f - phi12_0)) + select(_S372, vec3<f32>(3.14159274101257324f), base_ior_0 < _S371);
    var _S377 : vec3<f32> = vec3<f32>(r12_0);
    var r123_0 : vec3<f32> = clamp(_S377 * r23_0, vec3<f32>(0.00000999999974738f), _S373);
    var _S378 : vec3<f32> = sqrt(r123_0);
    var rs_0 : vec3<f32> = vec3<f32>((t121_0 * t121_0)) * r23_0 / (_S374 - r123_0);
    var _S379 : vec3<f32> = _S377 + rs_0;
    var cm_0 : vec3<f32> = rs_0 - vec3<f32>(t121_0);
    var intensity_0 : vec3<f32> = _S379;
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
        var cm_1 : vec3<f32> = cm_0 * _S378;
        var _S380 : f32 = f32(m_3);
        var _S381 : vec3<f32> = intensity_0 + cm_1 * (vec3<f32>(2.0f) * ir_sensitivity_0(_S380 * _S375, vec3<f32>(_S380) * _S376));
        var _S382 : i32 = m_3 + i32(1);
        cm_0 = cm_1;
        intensity_0 = _S381;
        m_3 = _S382;
    }
    return max(intensity_0, _S372);
}

fn schlick_to_f0_0( f_3 : vec3<f32>,  cos_theta_1 : f32) -> vec3<f32>
{
    var x5_0 : f32 = clamp(pow(clamp(1.0f - cos_theta_1, 0.0f, 1.0f), 5.0f), 0.0f, 0.99989998340606689f);
    return (f_3 - vec3<f32>(x5_0)) / vec3<f32>((1.0f - x5_0));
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
     share_2 : f32,
     diffuse_share_0 : f32,
};

fn light_slot_0( walk_2 : LightWalk_0,  k_5 : u32,  rounds_0 : u32) -> LightSlot_0
{
    var slot_5 : LightSlot_0;
    var _S383 : bool = k_5 < rounds_0;
    slot_5.valid_0 = _S383;
    slot_5.index_14 = u32(0);
    slot_5.share_2 = 1.0f;
    slot_5.diffuse_share_0 = 1.0f;
    if(!_S383)
    {
        return slot_5;
    }
    slot_5.index_14 = walk_index_0(walk_2, k_5);
    return slot_5;
}

fn d_ggx_anisotropic_0( n_dot_h_2 : f32,  t_dot_h_0 : f32,  b_dot_h_0 : f32,  at_18 : f32,  ab_0 : f32) -> f32
{
    var a2_2 : f32 = at_18 * ab_0;
    var f_4 : vec3<f32> = vec3<f32>(ab_0 * t_dot_h_0, at_18 * b_dot_h_0, a2_2 * n_dot_h_2);
    var w2_0 : f32 = a2_2 / max(dot(f_4, f_4), 9.99999971718068537e-10f);
    return a2_2 * w2_0 * w2_0 / 3.14159274101257324f;
}

fn v_ggx_anisotropic_0( n_dot_l_1 : f32,  n_dot_v_2 : f32,  t_dot_v_0 : f32,  b_dot_v_0 : f32,  t_dot_l_0 : f32,  b_dot_l_0 : f32,  at_19 : f32,  ab_1 : f32) -> f32
{
    return clamp(0.5f / max(n_dot_l_1 * length(vec3<f32>(at_19 * t_dot_v_0, ab_1 * b_dot_v_0, n_dot_v_2)) + n_dot_v_2 * length(vec3<f32>(at_19 * t_dot_l_0, ab_1 * b_dot_l_0, n_dot_l_1)), 0.00000999999974738f), 0.0f, 1.0f);
}

fn d_charlie_0( sheen_roughness_0 : f32,  n_dot_h_3 : f32) -> f32
{
    var _S384 : f32 = max(sheen_roughness_0, 9.99999997475242708e-07f);
    var inv_r_0 : f32 = 1.0f / (_S384 * _S384);
    return (2.0f + inv_r_0) * pow(max(1.0f - n_dot_h_3 * n_dot_h_3, 0.0078125f), inv_r_0 * 0.5f) / 6.28318548202514648f;
}

fn lambda_sheen_helper_0( x_7 : f32,  alpha_g_0 : f32) -> f32
{
    var _S385 : f32 = 1.0f - alpha_g_0;
    var one_minus_alpha_sq_0 : f32 = _S385 * _S385;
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

fn v_sheen_0( n_dot_l_2 : f32,  n_dot_v_3 : f32,  sheen_roughness_1 : f32) -> f32
{
    var _S386 : f32 = max(sheen_roughness_1, 9.99999997475242708e-07f);
    var alpha_g_2 : f32 = _S386 * _S386;
    return clamp(1.0f / ((1.0f + lambda_sheen_0(n_dot_v_3, alpha_g_2) + lambda_sheen_0(n_dot_l_2, alpha_g_2)) * (4.0f * n_dot_v_3 * n_dot_l_2)), 0.0f, 1.0f);
}

fn env_irradiance_0( d_6 : vec3<f32>) -> vec3<f32>
{
    if((ibl_mode_0()) > 1.5f)
    {
        var _S387 : vec4<f32> = vec4<f32>(d_6, 0.0f);
        var c_6 : vec3<f32> = (textureSampleLevel((irradiance_map_0), (environment_sampler_0), ((_S387)).xyz, i32(((_S387)).w), (0.0f))).xyz * vec3<f32>(zone_scene_0) * vec3<f32>(frame_0.ibl_0.z);
        var i_13 : u32 = u32(0);
        for(;;)
        {
            if(i_13 < zone_count_0)
            {
            }
            else
            {
                break;
            }
            if((zone_share_0[i_13]) > 0.0f)
            {
                var _S388 : vec4<f32> = vec4<f32>(d_6, zone_probe_0(i_13));
                c_6 = c_6 + (textureSampleLevel((irradiance_map_0), (environment_sampler_0), ((_S388)).xyz, i32(((_S388)).w), (0.0f))).xyz * vec3<f32>(zone_share_0[i_13]);
            }
            i_13 = i_13 + u32(1);
        }
        return c_6 * vec3<f32>(frame_0.ibl_0.y);
    }
    if((ibl_mode_0()) > 0.5f)
    {
        return env_color_0(d_6) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0) * vec3<f32>(frame_0.ibl_0.z);
    }
    return frame_0.ambient_0.xyz * vec3<f32>(zone_all_0);
}

fn octahedral_fold_0( code_3 : vec2<f32>) -> vec2<f32>
{
    var _S389 : vec2<f32> = vec2<f32>(1.0f);
    return (_S389 - abs(code_3.yx)) * select(vec2<f32>(-1.0f), _S389, code_3 >= vec2<f32>(0.0f));
}

fn encode_normal_octahedral_0( normal_40 : vec3<f32>) -> vec2<f32>
{
    var n_3 : vec3<f32> = normal_40 / vec3<f32>((abs(normal_40.x) + abs(normal_40.y) + abs(normal_40.z)));
    if((n_3.z) >= 0.0f)
    {
        return n_3.xy;
    }
    return octahedral_fold_0(n_3.xy);
}

fn backdrop_at_0( at_20 : vec3<f32>,  mip_0 : f32) -> vec3<f32>
{
    var clip_18 : vec4<f32> = (((vec4<f32>(at_20, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var ndc_1 : vec2<f32> = clip_18.xy / vec2<f32>(clip_18.w);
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
    var height_4 : u32;
    {var dim = textureDimensions((scatter_buffer_0));((width_1)) = dim.x;((height_4)) = dim.y;};
    var _S390 : vec3<i32> = vec3<i32>(clamp(vec2<i32>(floor(frame_0.area_0.xy + vec2<f32>(uv_31.x, 1.0f - uv_31.y) * frame_0.area_0.zw)), vec2<i32>(i32(0)), vec2<i32>(i32(width_1), i32(height_4)) - vec2<i32>(i32(1))), i32(0));
    return (textureLoad((scatter_buffer_0), ((_S390)).xy, ((_S390)).z));
}

fn scatter_view_position_0( uv_32 : vec2<f32>,  in_front_0 : f32) -> vec3<f32>
{
    var ndc_2 : vec2<f32> = uv_32 * vec2<f32>(2.0f) - vec2<f32>(1.0f);
    var z_0 : f32 = - in_front_0;
    var _S391 : mat4x4<f32> = mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]);
    var w_0 : f32 = _S391[i32(3)][i32(2)] * z_0 + _S391[i32(3)][i32(3)];
    return vec3<f32>((ndc_2.x * w_0 - _S391[i32(0)][i32(2)] * z_0 - _S391[i32(0)][i32(3)]) / _S391[i32(0)][i32(0)], (ndc_2.y * w_0 - _S391[i32(1)][i32(2)] * z_0 - _S391[i32(1)][i32(3)]) / _S391[i32(1)][i32(1)], z_0);
}

fn burley_setup_0( radius_1 : vec3<f32>) -> vec3<f32>
{
    var _S392 : vec3<f32> = vec3<f32>(1.0f);
    var a_8 : vec3<f32> = _S392 - vec3<f32>(0.80000001192092896f);
    return vec3<f32>(0.07957746833562851f) * radius_1 / (vec3<f32>(1.89999997615814209f) - _S392 + vec3<f32>(3.5f) * (a_8 * a_8));
}

fn burley_eval_0( d_7 : vec3<f32>,  r_3 : f32) -> vec3<f32>
{
    var third_0 : vec3<f32> = exp(vec3<f32>(- r_3) / (vec3<f32>(3.0f) * d_7));
    return (third_0 * third_0 * third_0 + third_0) / (vec3<f32>(4.0f) * d_7);
}

fn subsurface_light_0( multiscatter_1 : vec3<f32>,  diffuse_color_0 : vec3<f32>,  eye_15 : vec3<f32>,  distance_scale_0 : f32) -> vec3<f32>
{
    var scatter_distance_0 : vec3<f32> = vec3<f32>(distance_scale_0) * multiscatter_1;
    var _S393 : f32 = max(max(scatter_distance_0.x, scatter_distance_0.y), scatter_distance_0.z);
    var clip_19 : vec4<f32> = (((vec4<f32>(eye_15, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var uv_33 : vec2<f32> = clip_19.xy / vec2<f32>(clip_19.w) * vec2<f32>(0.5f) + vec2<f32>(0.5f);
    var texel_4 : vec2<f32> = vec2<f32>(1.0f) / frame_0.area_0.zw;
    var center_0 : vec4<f32> = scatter_load_0(uv_33);
    var _S394 : f32 = center_0.w;
    if(_S394 <= 0.0f)
    {
        return vec3<f32>(0.0f);
    }
    var here_0 : vec3<f32> = scatter_view_position_0(uv_33, _S394);
    var _S395 : f32 = texel_4.x;
    var reach_7 : f32 = _S393 / max(distance(here_0, scatter_view_position_0(uv_33 + vec2<f32>(0.5f * _S395, 0.0f), _S394)), 9.99999993922529029e-09f);
    if(reach_7 <= 1.0f)
    {
        return center_0.xyz * diffuse_color_0;
    }
    var _S396 : vec3<f32> = vec3<f32>(_S393);
    var _S397 : vec3<f32> = burley_setup_0(max(vec3<f32>(scatter_samples_0.taps_0[i32(55)].x), scatter_distance_0 / _S396) * _S396);
    var _S398 : vec3<f32> = vec3<f32>(0.0f);
    var total_weight_0 : vec3<f32> = _S398;
    var total_1 : vec3<f32> = _S398;
    var i_14 : u32 = u32(0);
    for(;;)
    {
        if(i_14 < u32(55))
        {
        }
        else
        {
            break;
        }
        var tap_0 : vec4<f32> = scatter_samples_0.taps_0[i_14];
        var _S399 : f32 = scatter_samples_0.taps_0[i_14].x;
        var at_21 : vec2<f32> = uv_33 + vec2<f32>(cos(_S399), sin(_S399)) * vec2<f32>((scatter_samples_0.taps_0[i_14].y * reach_7 * _S395));
        var found_1 : vec4<f32> = scatter_load_0(at_21);
        var _S400 : f32 = found_1.w;
        if(_S400 <= 0.0f)
        {
            i_14 = i_14 + u32(1);
            continue;
        }
        var weight_0 : vec3<f32> = burley_eval_0(_S397, distance(scatter_view_position_0(at_21, _S400), here_0)) * vec3<f32>(tap_0.z);
        var _S401 : vec3<f32> = total_1 + weight_0 * found_1.xyz;
        total_weight_0 = total_weight_0 + weight_0;
        total_1 = _S401;
        i_14 = i_14 + u32(1);
    }
    return total_1 / max(total_weight_0, vec3<f32>(0.00009999999747379f)) * diffuse_color_0;
}

struct pixelOutput_6
{
    @location(0) output_15 : vec4<f32>,
};

struct pixelInput_6
{
    @location(0) eye_16 : vec3<f32>,
    @location(1) normal_41 : vec3<f32>,
    @location(2) uv_34 : vec2<f32>,
    @location(3) color_43 : vec4<f32>,
    @location(4) tangent_17 : vec4<f32>,
    @location(5) uv1_17 : vec2<f32>,
    @interpolate(flat) @location(6) instance_22 : u32,
    @location(7) uv3_15 : vec4<f32>,
    @location(8) local_10 : vec3<f32>,
    @location(9) fog_depth_15 : f32,
    @location(10) surface_4 : vec2<f32>,
    @location(11) previous_2 : vec4<f32>,
};

fn map_texel_0( _S402 : u32,  _S403 : texture_2d<f32>,  _S404 : sampler,  _S405 : vec2<f32>,  _S406 : f32) -> vec4<f32>
{
    return (textureSampleBias((_S403), (_S404), (_S405), (_S406)));
}

fn local_frame_0( _S407 : vec3<f32>,  _S408 : vec3<f32>) -> LocalFrame_0
{
    var _S409 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    var _S410 : mat3x3<f32> = mat3x3<f32>(_S409[i32(0)].xyz, _S409[i32(1)].xyz, _S409[i32(2)].xyz);
    var result_16 : LocalFrame_0;
    result_16.position_8 = (((_S407 - move_of_0(_S409)) * (inverse3_0(_S410))));
    result_16.normal_11 = (((_S410) * (_S408)));
    result_16.eye_2 = local_eye_0();
    return result_16;
}

fn layer_coordinate_0( _S411 : u32,  _S412 : vec4<u32>,  _S413 : VertexOutput_0,  _S414 : vec3<f32>) -> vec3<f32>
{
    var _S415 : u32 = _S412.x;
    var coordinate_1 : u32 = (((_S415 >> (u32(2)))) & (u32(7)));
    var raw_0 : vec4<f32>;
    if(coordinate_1 == u32(1))
    {
        var _S416 : u32 = u32(2) * _S411;
        raw_0 = vec4<f32>(tex_gen_make_0((((_S415 >> (u32(6)))) & (u32(15))), mapping_0.layer_parameters_0[_S416], mapping_0.layer_parameters_0[_S416 + u32(1)], local_frame_0(_S413.eye_0, _S413.normal_5), _S413.eye_0, _S414), 1.0f);
    }
    else
    {
        if(coordinate_1 == u32(2))
        {
            raw_0 = _S413.uv3_2;
        }
        else
        {
            if(coordinate_1 == u32(3))
            {
                raw_0 = vec4<f32>((local_frame_0(_S413.eye_0, _S413.normal_5).position_8 - mapping_0.layer_box_low_0.xyz) / max(mapping_0.layer_box_size_0.xyz, vec3<f32>(9.99999997475242708e-07f)), 1.0f);
            }
            else
            {
                var _S417 : vec2<f32>;
                if(((((_S415 >> (u32(5)))) & (u32(1)))) == u32(1))
                {
                    _S417 = _S413.uv1_2;
                }
                else
                {
                    _S417 = _S413.uv_4;
                }
                raw_0 = vec4<f32>(_S417, 0.0f, 1.0f);
            }
        }
    }
    var _S418 : u32 = u32(3) * _S411;
    var st_1 : vec3<f32> = vec3<f32>(dot(mapping_0.layer_rows_0[_S418], raw_0), dot(mapping_0.layer_rows_0[_S418 + u32(1)], raw_0), dot(mapping_0.layer_rows_0[_S418 + u32(2)], raw_0));
    var _S419 : f32 = raw_0.w;
    var _S420 : f32;
    if((abs(_S419)) > 9.99999997475242708e-07f)
    {
        _S420 = _S419;
    }
    else
    {
        _S420 = 1.0f;
    }
    return st_1 / vec3<f32>(_S420);
}

fn layer_sample_0( _S421 : u32,  _S422 : vec4<u32>,  _S423 : VertexOutput_0,  _S424 : vec3<f32>) -> vec4<f32>
{
    var kind_5 : u32 = ((_S422.x) & (u32(3)));
    if(kind_5 == u32(2))
    {
        return layer_texture_cube_0(_S421, to_world_0(reflect(normalize(_S423.eye_0), _S424)));
    }
    if(kind_5 == u32(3))
    {
        return layer_texture_volume_0(_S421, layer_coordinate_0(_S421, _S422, _S423, _S424));
    }
    return layer_texture_2d_0(_S421, layer_coordinate_0(_S421, _S422, _S423, _S424).xy);
}

fn texture_layered_0( _S425 : vec3<f32>,  _S426 : f32,  _S427 : vec3<f32>,  _S428 : bool,  _S429 : vec3<f32>,  _S430 : VertexOutput_0) -> vec4<f32>
{
    var start_0 : vec4<f32> = vec4<f32>(_S425, _S426);
    var factor_1 : vec4<f32> = mapping_0.layer_factor_0;
    var factor_2 : vec4<f32>;
    if(_S428)
    {
        factor_2 = vec4<f32>(srgb_to_linear_0(factor_1.xyz), factor_1.w);
    }
    else
    {
        factor_2 = factor_1;
    }
    var _S431 : u32 = min(mapping_0.layer_count_0.x, u32(4));
    var current_0 : vec4<f32> = start_0;
    var i_15 : u32 = u32(0);
    for(;;)
    {
        if(i_15 < _S431)
        {
        }
        else
        {
            break;
        }
        var info_1 : vec4<u32> = mapping_0.layer_info_0[i_15];
        var _S432 : u32 = mapping_0.layer_info_0[i_15].z;
        var source_0 : u32 = (_S432 & (u32(3)));
        var arg1_1 : vec4<f32>;
        if(source_0 == u32(1))
        {
            arg1_1 = start_0;
        }
        else
        {
            if(source_0 == u32(2))
            {
                arg1_1 = vec4<f32>(_S427, _S426);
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
                        i_15 = i_15 + u32(1);
                        continue;
                    }
                    arg1_1 = layer_sample_0(i_15, info_1, _S430, _S429);
                    if(_S428)
                    {
                        arg1_1 = vec4<f32>(srgb_to_linear_0(arg1_1.xyz), arg1_1.w);
                    }
                }
            }
        }
        var function_code_0 : u32 = (((_S432 >> (u32(2)))) & (u32(3)));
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
        var _S433 : u32 = info_1.y;
        current_0 = clamp(vec4<f32>(layer_operation_0((_S433 & (u32(31))), arg1_1, current_0, start_0, factor_2).xyz, layer_operation_0((((_S433 >> (u32(5)))) & (u32(31))), arg1_1, current_0, start_0, factor_2).w), vec4<f32>(0.0f), vec4<f32>(1.0f));
        i_15 = i_15 + u32(1);
    }
    return current_0;
}

fn transmitted_light_0( _S434 : vec3<f32>,  _S435 : vec3<f32>,  _S436 : vec3<f32>,  _S437 : vec3<f32>,  _S438 : f32,  _S439 : vec3<f32>,  _S440 : f32,  _S441 : f32,  _S442 : f32) -> vec3<f32>
{
    var ior_0 : f32 = mapping_0.glass_0.y;
    var thickness_1 : f32 = mapping_0.glass_0.z * _S442 * mean_scale_0(mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]));
    var _S443 : vec3<f32> = vec3<f32>(1.0f);
    var absorption_0 : vec3<f32>;
    if((mapping_0.attenuation_0.w) > 0.0f)
    {
        absorption_0 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S443)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>(thickness_1));
    }
    else
    {
        absorption_0 = _S443;
    }
    var width_2 : u32;
    var height_5 : u32;
    var levels_0 : u32;
    {var dim = textureDimensions((backdrop_map_0), (u32(0)));((width_2)) = dim.x;((height_5)) = dim.y;((levels_0)) = textureNumLevels((backdrop_map_0));};
    var mip_1 : f32 = _S438 * clamp(ior_0 * 2.0f - 2.0f, 0.0f, 1.0f) * f32(levels_0 - u32(1));
    var behind_0 : vec3<f32>;
    var dispersion_0 : f32 = mapping_0.glass_0.w;
    if(dispersion_0 > 0.0f)
    {
        var half_spread_0 : f32 = (ior_0 - 1.0f) * 0.02500000037252903f * dispersion_0;
        var _S444 : vec3<f32> = vec3<f32>(ior_0 - half_spread_0, ior_0, ior_0 + half_spread_0);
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
            behind_0[c_7] = backdrop_at_0(_S436 + refract((vec3<f32>(0) - (_S435)), _S434, 1.0f / max(_S444[c_7], 1.00010001659393311f)) * vec3<f32>(max(thickness_1, 0.00100000004749745f)), mip_1)[c_7];
            c_7 = c_7 + i32(1);
        }
    }
    else
    {
        behind_0 = backdrop_at_0(_S436 + refract((vec3<f32>(0) - (_S435)), _S434, 1.0f / max(ior_0, 1.00010001659393311f)) * vec3<f32>(max(thickness_1, 0.00100000004749745f)), mip_1);
    }
    var table_1 : vec2<f32> = env_brdf_approx_0(_S441, _S438);
    return behind_0 * _S437 * absorption_0 * (_S443 - (_S439 * vec3<f32>(table_1.x) + vec3<f32>((_S440 * table_1.y))));
}

fn shade_0( _S445 : VertexOutput_0,  _S446 : bool,  _S447 : bool) -> vec4<f32>
{
    var diffuse_sum_0 : vec3<f32>;
    var scatter_light_0 : vec3<f32>;
    var kd_0 : vec3<f32>;
    var spec_0 : vec3<f32>;
    var sheen_sum_0 : vec3<f32>;
    var spec_1 : vec3<f32>;
    var d_8 : f32;
    var vis_0 : f32;
    var at_22 : f32;
    var reflect_n_0 : vec3<f32>;
    if(_S446)
    {
        reflect_n_0 = normalize(_S445.normal_5);
    }
    else
    {
        reflect_n_0 = (vec3<f32>(0) - (normalize(_S445.normal_5)));
    }
    var exposure_0 : f32 = frame_0.display_0.x;
    var _S448 : vec4<f32> = object_0.params_0;
    var maps_0 : u32 = u32(object_0.params_0.z + 0.5f);
    var flags_4 : u32 = u32(mapping_0.x3d_1.x + 0.5f);
    var _S449 : bool = omitted_0(u32(8192));
    var _S450 : bool = !_S449;
    var phong_0 : bool;
    if(_S450)
    {
        phong_0 = ((flags_4 & (u32(128)))) != u32(0);
    }
    else
    {
        phong_0 = false;
    }
    var baked_light_0 : bool = ((flags_4 & (u32(64)))) != u32(0);
    var document_0 : bool = (frame_0.ambient_0.w) > 0.5f;
    var _S451 : vec4<f32> = object_0.flags_0;
    var unlit_0 : bool = (object_0.flags_0.x) > 0.5f;
    var _S452 : vec4<f32> = object_0.scope_0;
    var lights_off_2 : u32 = u32(object_0.scope_0.x + 0.5f);
    environment_scoped_out_0 = (object_0.scope_0.z) > 0.5f;
    var _S453 : vec4<f32> = vec4<f32>(0.0f);
    var _S454 : array<vec4<f32>, i32(8)> = array<vec4<f32>, i32(8)>(_S453, _S453, _S453, _S453, _S453, _S453, _S453, _S453);
    var _S455 : DrawState_0 = DrawState_x24init_0(_S453, _S453, _S453, _S453, _S453, _S454, _S453, _S453, _S453, _S453, _S453);
    var state_4 : DrawState_0;
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S456 : DrawState_std430_0 = draw_states_0[u32(_S452.y + 0.5f)];
        state_4.fog_1 = _S456.fog_1;
        state_4.flags_1 = _S456.flags_1;
        state_4.grid_ambient_0 = _S456.grid_ambient_0;
        state_4.grid_directional_0 = _S456.grid_directional_0;
        state_4.grid_direction_0 = _S456.grid_direction_0;
        state_4.planes_0 = _S456.planes_0;
        state_4.wave0_0 = _S456.wave0_0;
        state_4.wave1_0 = _S456.wave1_0;
        state_4.wave2_0 = _S456.wave2_0;
        state_4.wave3_0 = _S456.wave3_0;
        state_4.card_0 = _S456.card_0;
    }
    else
    {
        state_4 = _S455;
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
    clip_by_planes_0(state_4, plane_count_1, _S445.local_0);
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
        zone_shares_0((((vec4<f32>(_S445.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, (ibl_mode_0()) > 1.5f);
    }
    var _S457 : DrawState_0 = state_4;
    local_fog_mode_0 = state_4.flags_1.x;
    local_fog_0 = state_4.fog_1;
    has_fog_depth_0 = (state_4.flags_1.y) > 0.5f;
    vertex_fog_depth_0 = _S445.fog_depth_2;
    var _S458 : bool = (frame_0.display_0.z) > 0.5f;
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
        draw_linear_1 = _S458;
    }
    var face_normal_0 : vec3<f32> = normalize(cross(dpdy(_S445.eye_0), dpdx(_S445.eye_0)));
    var footprint_2 : f32;
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        footprint_2 = length((fwidth((_S445.surface_0))));
    }
    else
    {
        footprint_2 = 0.0f;
    }
    var _S459 : vec4<f32> = vec4<f32>(1.0f);
    var _S460 : bool = ((maps_0 & (u32(1)))) != u32(0);
    var base_texel_0 : vec4<f32>;
    if(_S460)
    {
        base_texel_0 = map_texel_0(u32(0), base_texture_0, base_sampler_0, uv_for_0(u32(0), _S445.uv_4, _S445.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        base_texel_0 = _S459;
    }
    var _S461 : bool = ((maps_0 & (u32(2)))) != u32(0);
    var mr_texel_0 : vec4<f32>;
    if(_S461)
    {
        mr_texel_0 = map_texel_0(u32(1), metallic_roughness_texture_0, metallic_roughness_sampler_0, uv_for_0(u32(1), _S445.uv_4, _S445.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        mr_texel_0 = _S459;
    }
    const _S462 : vec3<f32> = vec3<f32>(0.5f, 0.5f, 1.0f);
    var _S463 : bool = ((maps_0 & (u32(4)))) != u32(0);
    var normal_texel_0 : vec3<f32>;
    if(_S463)
    {
        normal_texel_0 = map_texel_0(u32(2), normal_texture_0, normal_sampler_0, uv_for_0(u32(2), _S445.uv_4, _S445.uv1_2), frame_0.target_size_0.z).xyz;
    }
    else
    {
        normal_texel_0 = _S462;
    }
    var occlusion_0 : f32;
    if(((maps_0 & (u32(8)))) != u32(0))
    {
        occlusion_0 = 1.0f + _S451.y * (map_texel_0(u32(3), occlusion_texture_0, occlusion_sampler_0, uv_for_0(u32(3), _S445.uv_4, _S445.uv1_2), frame_0.target_size_0.z).x - 1.0f);
    }
    else
    {
        occlusion_0 = 1.0f;
    }
    var layered_0 : bool;
    if(baked_light_0)
    {
        layered_0 = (_S448.w) > 0.5f;
    }
    else
    {
        layered_0 = false;
    }
    if(layered_0)
    {
        occlusion_0 = occlusion_0 * _S445.color_5.w;
    }
    var _S464 : vec3<f32> = vec3<f32>(1.0f);
    var glow_0 : vec3<f32>;
    if(((maps_0 & (u32(16)))) != u32(0))
    {
        var glow_1 : vec3<f32> = map_texel_0(u32(4), emissive_texture_0, emissive_sampler_0, uv_for_0(u32(4), _S445.uv_4, _S445.uv1_2), frame_0.target_size_0.z).xyz;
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
        glow_0 = _S464;
    }
    var _S465 : vec3<f32> = vec3<f32>(0.0f);
    var _S466 : u32 = (maps_0 & (u32(32)));
    var _S467 : bool = _S466 != u32(0);
    var light_texel_0 : vec3<f32>;
    var baked_0 : vec3<f32>;
    if(_S467)
    {
        var light_texel_1 : vec3<f32> = map_texel_0(u32(5), light_texture_0, light_sampler_0, uv_for_0(u32(5), _S445.uv_4, _S445.uv1_2), frame_0.target_size_0.z).xyz;
        var _S468 : vec3<f32> = light_texel_1 * vec3<f32>(object_0.emissive_0.w);
        light_texel_0 = light_texel_1;
        baked_0 = _S468;
    }
    else
    {
        light_texel_0 = _S465;
        baked_0 = _S465;
    }
    var transmission_texel_0 : vec4<f32> = ext_texel_0(u32(0), _S445.uv_4, _S445.uv1_2);
    var iridescence_thickness_texel_0 : vec4<f32> = ext_texel_0(u32(1), _S445.uv_4, _S445.uv1_2);
    var clearcoat_texel_0 : vec4<f32> = ext_texel_0(u32(2), _S445.uv_4, _S445.uv1_2);
    var clearcoat_roughness_texel_0 : vec4<f32> = ext_texel_0(u32(3), _S445.uv_4, _S445.uv1_2);
    var thickness_texel_0 : vec4<f32> = ext_texel_0(u32(4), _S445.uv_4, _S445.uv1_2);
    var anisotropy_texel_0 : vec4<f32> = ext_texel_0(u32(5), _S445.uv_4, _S445.uv1_2);
    var specular_texel_0 : vec4<f32> = ext_texel_0(u32(6), _S445.uv_4, _S445.uv1_2);
    var specular_color_texel_0 : vec4<f32> = ext_texel_0(u32(7), _S445.uv_4, _S445.uv1_2);
    var sheen_color_texel_0 : vec4<f32> = ext_texel_0(u32(8), _S445.uv_4, _S445.uv1_2);
    var sheen_roughness_texel_0 : vec4<f32> = ext_texel_0(u32(9), _S445.uv_4, _S445.uv1_2);
    var iridescence_texel_0 : vec4<f32> = ext_texel_0(u32(10), _S445.uv_4, _S445.uv1_2);
    var clearcoat_normal_texel_0 : vec4<f32> = ext_texel_0(u32(11), _S445.uv_4, _S445.uv1_2);
    var translucency_color_texel_0 : vec4<f32> = ext_texel_0(u32(12), _S445.uv_4, _S445.uv1_2);
    var translucency_texel_0 : vec4<f32> = ext_texel_0(u32(13), _S445.uv_4, _S445.uv1_2);
    var retroreflection_texel_0 : vec4<f32> = ext_texel_0(u32(14), _S445.uv_4, _S445.uv1_2);
    var multiscatter_texel_0 : vec4<f32> = ext_texel_0(u32(16), _S445.uv_4, _S445.uv1_2);
    var albedo_4 : vec3<f32> = object_0.base_color_0.xyz;
    var alpha_2 : f32 = object_0.base_color_0.w;
    var albedo_5 : vec3<f32>;
    var alpha_3 : f32;
    if(_S460)
    {
        var rgb_0 : vec3<f32> = base_texel_0.xyz;
        if(draw_linear_1)
        {
            albedo_5 = srgb_to_linear_0(rgb_0);
        }
        else
        {
            albedo_5 = rgb_0;
        }
        var _S469 : f32 = alpha_2 * base_texel_0.w;
        albedo_5 = albedo_4 * albedo_5;
        alpha_3 = _S469;
    }
    else
    {
        albedo_5 = albedo_4;
        alpha_3 = alpha_2;
    }
    var _S470 : bool = (_S448.w) > 0.5f;
    if(_S470)
    {
        if(!baked_light_0)
        {
            albedo_5 = albedo_5 * _S445.color_5.xyz;
        }
        alpha_3 = alpha_3 * _S445.color_5.w;
    }
    if(_S450)
    {
        layered_0 = (mapping_0.layer_count_0.x) > u32(0);
    }
    else
    {
        layered_0 = false;
    }
    var facing_0 : vec3<f32>;
    if(_S446)
    {
        facing_0 = normalize(_S445.normal_5);
    }
    else
    {
        facing_0 = (vec3<f32>(0) - (normalize(_S445.normal_5)));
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
    var n_4 : vec3<f32>;
    var n_5 : vec3<f32>;
    var alpha_4 : f32;
    if(layered_0)
    {
        if(phong_0)
        {
            if(_S470)
            {
                n_4 = _S445.color_5.xyz;
            }
            else
            {
                n_4 = albedo_4;
            }
            n_5 = mapping_0.specular_0.xyz;
        }
        else
        {
            n_4 = albedo_5;
            n_5 = _S464;
        }
        var _S471 : vec4<f32> = texture_layered_0(n_4, alpha_3, n_5, draw_linear_1, eye_facing_0, _S445);
        var _S472 : f32 = _S471.w;
        albedo_5 = _S471.xyz;
        alpha_4 = _S472;
    }
    else
    {
        alpha_4 = alpha_3;
    }
    var projected_0 : vec3<f32> = projected_color_0(_S445.eye_0, eye_facing_0, lights_off_2);
    var _S473 : bool = !phong_0;
    if(_S473)
    {
        if(draw_linear_1)
        {
            facing_0 = srgb_to_linear_0(projected_0);
        }
        else
        {
            facing_0 = projected_0;
        }
        albedo_5 = albedo_5 * facing_0;
    }
    var hatch_style_0 : u32;
    if(_S449)
    {
        hatch_style_0 = u32(0);
    }
    else
    {
        hatch_style_0 = u32(mapping_0.hatch_0.w + 0.5f);
    }
    var use_aniso_0 : bool;
    if(hatch_style_0 > u32(0))
    {
        use_aniso_0 = on_hatch_0(hatch_style_0, _S445.clip_0.xy);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        return vec4<f32>(mapping_0.hatch_0.xyz, 1.0f);
    }
    if(_S450)
    {
        use_aniso_0 = (mapping_0.layers_0.z) != u32(0);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        discard;
    }
    if(alpha_4 < (_S451.w))
    {
        discard;
    }
    var eye_distance_2 : f32 = length(_S445.eye_0);
    if(unlit_0)
    {
        if(document_0)
        {
            reflect_n_0 = albedo_5 * vec3<f32>(exposure_0);
        }
        else
        {
            reflect_n_0 = albedo_5;
        }
        return vec4<f32>(finish_0(reflect_n_0, document_0, eye_distance_2, draw_linear_1), alpha_4);
    }
    var _S474 : vec3<f32> = _S445.normal_5;
    if((dot(_S474, _S474)) > 9.999999960041972e-13f)
    {
        n_4 = normalize(_S445.normal_5);
    }
    else
    {
        n_4 = face_normal_0;
    }
    if(!_S446)
    {
        n_4 = (vec3<f32>(0) - (n_4));
    }
    if((frame_0.x3d_0.x) > 0.5f)
    {
        n_4 = face_normal_0;
    }
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var ripple_0 : vec2<f32> = wave_ripple_0(_S445.surface_0, footprint_2, state_4.wave0_0, state_4.wave1_0, state_4.wave2_0);
        var _S475 : f32 = ripple_0.x;
        if(_S475 != 0.0f)
        {
            use_aniso_0 = true;
        }
        else
        {
            use_aniso_0 = (ripple_0.y) != 0.0f;
        }
        if(use_aniso_0)
        {
            var _S476 : mat4x4<f32> = mat4x4<f32>(object_0.normal_matrix_0.data_0[i32(0)][i32(0)], object_0.normal_matrix_0.data_0[i32(1)][i32(0)], object_0.normal_matrix_0.data_0[i32(2)][i32(0)], object_0.normal_matrix_0.data_0[i32(3)][i32(0)], object_0.normal_matrix_0.data_0[i32(0)][i32(1)], object_0.normal_matrix_0.data_0[i32(1)][i32(1)], object_0.normal_matrix_0.data_0[i32(2)][i32(1)], object_0.normal_matrix_0.data_0[i32(3)][i32(1)], object_0.normal_matrix_0.data_0[i32(0)][i32(2)], object_0.normal_matrix_0.data_0[i32(1)][i32(2)], object_0.normal_matrix_0.data_0[i32(2)][i32(2)], object_0.normal_matrix_0.data_0[i32(3)][i32(2)], object_0.normal_matrix_0.data_0[i32(0)][i32(3)], object_0.normal_matrix_0.data_0[i32(1)][i32(3)], object_0.normal_matrix_0.data_0[i32(2)][i32(3)], object_0.normal_matrix_0.data_0[i32(3)][i32(3)]);
            n_4 = normalize(n_4 - vec3<f32>(_S475) * (((vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f)) * (_S476))).xyz - vec3<f32>(ripple_0.y) * (((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (_S476))).xyz);
        }
    }
    var handedness_0 : f32 = _S445.tangent_2.w;
    var handedness_1 : f32;
    if(handedness_0 == 0.0f)
    {
        handedness_1 = 1.0f;
    }
    else
    {
        handedness_1 = handedness_0;
    }
    var _S477 : vec3<f32> = _S445.tangent_2.xyz;
    var has_tangent_0 : bool = (length(_S477)) > 0.0f;
    var tangent_across_0 : vec3<f32> = _S477 - n_4 * vec3<f32>(dot(n_4, _S477));
    if(_S463)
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
        var tangent_normal_0 : vec3<f32> = normal_texel_0 * vec3<f32>(2.0f) - _S464;
        var mapped_0 : vec3<f32> = (((mat3x3<f32>(t_3, cross(n_4, t_3) * vec3<f32>(handedness_1), n_4)) * (vec3<f32>(tangent_normal_0.xy * vec2<f32>(_S451.z), tangent_normal_0.z))));
        if((dot(mapped_0, mapped_0)) > 9.999999960041972e-13f)
        {
            n_5 = normalize(mapped_0);
        }
        else
        {
            n_5 = n_4;
        }
    }
    else
    {
        n_5 = n_4;
    }
    if((ext_layer_0(u32(11))) >= i32(0))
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
    var n_coat_0 : vec3<f32>;
    if(use_aniso_0)
    {
        var tc_0 : vec3<f32> = normalize(tangent_across_0);
        var coat_normal_0 : vec3<f32> = clearcoat_normal_texel_0.xyz * vec3<f32>(2.0f) - _S464;
        var coat_mapped_0 : vec3<f32> = (((mat3x3<f32>(tc_0, cross(n_4, tc_0) * vec3<f32>(handedness_1), n_4)) * (vec3<f32>(coat_normal_0.xy * vec2<f32>(mapping_0.coat_0.z), coat_normal_0.z))));
        if((dot(coat_mapped_0, coat_mapped_0)) > 9.999999960041972e-13f)
        {
            n_coat_0 = normalize(coat_mapped_0);
        }
        else
        {
            n_coat_0 = n_4;
        }
    }
    else
    {
        n_coat_0 = n_4;
    }
    var metallic_2 : f32 = _S448.x;
    var roughness_factor_0 : f32 = _S448.y;
    var specular_glossiness_0 : bool = ((flags_4 & (u32(512)))) != u32(0);
    var roughness_factor_1 : f32;
    var metallic_3 : f32;
    if(specular_glossiness_0)
    {
        roughness_factor_1 = 1.0f - roughness_factor_0 * specular_color_texel_0.w;
        metallic_3 = 0.0f;
    }
    else
    {
        if(_S461)
        {
            var _S478 : f32 = metallic_2 * mr_texel_0.z;
            roughness_factor_1 = roughness_factor_0 * mr_texel_0.y;
            metallic_3 = _S478;
        }
        else
        {
            roughness_factor_1 = roughness_factor_0;
            metallic_3 = metallic_2;
        }
    }
    var _S479 : WetSurface_0 = WetSurface_x24init_0(_S465, 0.0f, _S465, 0.0f, _S465, 0.0f, 0.0f);
    if(WEATHER_0 != u32(0))
    {
        use_aniso_0 = _S473;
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
    var wet_1 : WetSurface_0;
    if(use_aniso_0)
    {
        var wet_2 : WetSurface_0 = wet_surface_0(frame_0.weather_0[i32(0)], frame_0.weather_0[i32(1)], (((vec4<f32>(_S445.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, to_world_0(face_normal_0), to_world_0(n_5), albedo_5, roughness_factor_1, metallic_3, ((flags_4 & (u32(2048)))) != u32(0));
        var _S480 : vec3<f32> = world_to_eye_0(wet_2.film_normal_0);
        n_4 = world_to_eye_0(wet_2.normal_34);
        albedo_5 = wet_2.albedo_1;
        roughness_factor_1 = wet_2.roughness_1;
        wet_1 = wet_2;
        wet_film_normal_0 = _S480;
    }
    else
    {
        n_4 = n_5;
        wet_1 = _S479;
        wet_film_normal_0 = n_coat_0;
    }
    var v_2 : vec3<f32> = normalize((vec3<f32>(0) - (_S445.eye_0)));
    var _S481 : f32 = max(dot(n_4, v_2), 0.00009999999747379f);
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
        return vec4<f32>(finish_0(planar_reflected_0(_S445.eye_0, env_radiance_0(to_world_0(reflect((vec3<f32>(0) - (v_2)), n_4)), 0.0f), n_4, 0.0f) * vec3<f32>(exposure_0), true, eye_distance_2, draw_linear_1), alpha_4);
    }
    var _S482 : f32 = max(dot(n_coat_0, v_2), 0.00009999999747379f);
    var untextured_0 : vec3<f32>;
    var main_texture_0 : vec3<f32>;
    var ambient_material_1 : vec3<f32>;
    var specular_texel_colour_0 : vec3<f32>;
    var lit_3 : vec3<f32>;
    var diffuse_2 : vec3<f32>;
    var color_44 : vec3<f32>;
    var k_6 : u32;
    var shininess_1 : f32;
    var shadow_1 : f32;
    if(phong_0)
    {
        if(_S470)
        {
            untextured_0 = _S445.color_5.xyz;
        }
        else
        {
            untextured_0 = albedo_4;
        }
        if(_S460)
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
            main_texture_0 = _S464;
        }
        var gouraud_0 : bool = (frame_0.x3d_0.z) > 0.5f;
        if(!gouraud_0)
        {
            if(layered_0)
            {
                diffuse_2 = albedo_5;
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
        if(_S467)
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
        if(_S461)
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
        var _S483 : LightWalk_0 = walk_lights_0(_S445.clip_0.xy);
        prepare_shadow_lookup_0();
        lit_3 = _S465;
        k_6 = u32(0);
        for(;;)
        {
            if(k_6 < (_S483.count_1))
            {
            }
            else
            {
                break;
            }
            var i_16 : u32 = walk_index_0(_S483, k_6);
            var light_9 : Light_0 = view_light_0(i_16);
            if(i32(light_9.kind_0.x + 0.5f) == i32(0))
            {
                phong_0 = true;
            }
            else
            {
                phong_0 = scoped_out_0(lights_off_2, i_16);
            }
            if(phong_0)
            {
                k_6 = k_6 + u32(1);
                continue;
            }
            if(shadows_wanted_0())
            {
                shadow_1 = shadow_factor_0(i_16, _S445.eye_0, reflect_n_0, false);
            }
            else
            {
                shadow_1 = 1.0f;
            }
            lit_3 = lit_3 + phong_light_0(light_9, n_4, v_2, _S445.eye_0, diffuse_3, ambient_material_1, specular_material_1, shininess_1, shadow_1);
            k_6 = k_6 + u32(1);
        }
        var color_45 : vec3<f32> = object_0.emissive_0.xyz * glow_0 + vec3<f32>(occlusion_0) * lit_3;
        if(gouraud_0)
        {
            if(layered_0)
            {
                var _S484 : vec4<f32> = texture_layered_0(color_45, alpha_3, specular_material_1, draw_linear_1, eye_facing_0, _S445);
                var _S485 : f32 = _S484.w;
                color_44 = _S484.xyz;
                alpha_3 = _S485;
            }
            else
            {
                color_44 = color_45 * main_texture_0;
                alpha_3 = alpha_4;
            }
        }
        else
        {
            color_44 = color_45;
            alpha_3 = alpha_4;
        }
        if(document_0)
        {
            reflect_n_0 = color_44 * vec3<f32>(exposure_0);
        }
        else
        {
            reflect_n_0 = color_44;
        }
        return vec4<f32>(finish_0(reflect_n_0, document_0, eye_distance_2, draw_linear_1), alpha_3);
    }
    var roughness_4 : f32 = clamp(roughness_factor_1, 0.03999999910593033f, 1.0f);
    var _S486 : f32 = roughness_4 * roughness_4;
    var anisotropy_1 : f32 = mapping_0.anisotropy_0.z;
    if(!omitted_0(u32(256)))
    {
        phong_0 = anisotropy_1 != 0.0f;
    }
    else
    {
        phong_0 = false;
    }
    if(phong_0)
    {
        phong_0 = has_tangent_0;
    }
    else
    {
        phong_0 = false;
    }
    var ab_table_0 : vec2<f32>;
    if(phong_0)
    {
        var direction_11 : vec2<f32> = mapping_0.anisotropy_0.xy;
        if((ext_layer_0(u32(5))) >= i32(0))
        {
            var texel_direction_0 : vec2<f32> = anisotropy_texel_0.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f);
            var _S487 : f32 = direction_11.x;
            var _S488 : f32 = texel_direction_0.x;
            var _S489 : f32 = direction_11.y;
            var _S490 : f32 = texel_direction_0.y;
            var _S491 : f32 = anisotropy_1 * anisotropy_texel_0.z;
            ab_table_0 = vec2<f32>(_S487 * _S488 - _S489 * _S490, _S489 * _S488 + _S487 * _S490);
            shininess_1 = _S491;
        }
        else
        {
            ab_table_0 = direction_11;
            shininess_1 = anisotropy_1;
        }
        var across_1 : vec3<f32> = _S477 - n_4 * vec3<f32>(dot(n_4, _S477));
        if((dot(across_1, across_1)) > 9.999999960041972e-13f)
        {
            untextured_0 = normalize(across_1);
        }
        else
        {
            untextured_0 = _S465;
        }
        var raw_1 : vec3<f32> = vec3<f32>(ab_table_0.x) * untextured_0 + vec3<f32>(ab_table_0.y) * (cross(n_4, untextured_0) * vec3<f32>(handedness_1));
        if((dot(raw_1, raw_1)) > 9.99999993922529029e-09f)
        {
            phong_0 = (dot(untextured_0, untextured_0)) > 9.99999993922529029e-09f;
        }
        else
        {
            phong_0 = false;
        }
        if(phong_0)
        {
            var ani_t_0 : vec3<f32> = normalize(raw_1);
            var ani_b_0 : vec3<f32> = normalize(cross(n_4, ani_t_0));
            if(shininess_1 != 0.0f)
            {
                phong_0 = (dot(ani_b_0, ani_b_0)) > 9.99999993922529029e-09f;
            }
            else
            {
                phong_0 = false;
            }
            use_aniso_0 = phong_0;
            main_texture_0 = ani_t_0;
            ambient_material_1 = ani_b_0;
        }
        else
        {
            use_aniso_0 = false;
            main_texture_0 = _S465;
            ambient_material_1 = _S465;
        }
    }
    else
    {
        use_aniso_0 = false;
        shininess_1 = anisotropy_1;
        main_texture_0 = _S465;
        ambient_material_1 = _S465;
    }
    var specular_to_linear_0 : vec3<f32> = specular_color_texel_0.xyz;
    var sheen_to_linear_0 : vec3<f32> = sheen_color_texel_0.xyz;
    var translucency_to_linear_0 : vec3<f32> = translucency_color_texel_0.xyz;
    if(draw_linear_1)
    {
        var _S492 : vec3<f32> = srgb_to_linear_0(sheen_to_linear_0);
        var _S493 : vec3<f32> = srgb_to_linear_0(translucency_to_linear_0);
        untextured_0 = srgb_to_linear_0(specular_to_linear_0);
        specular_texel_colour_0 = _S492;
        lit_3 = _S493;
    }
    else
    {
        untextured_0 = specular_to_linear_0;
        specular_texel_colour_0 = sheen_to_linear_0;
        lit_3 = translucency_to_linear_0;
    }
    var specular_weight_0 : f32 = mapping_0.specular_0.w * specular_texel_0.w;
    var specular_colour_0 : vec3<f32> = mapping_0.specular_0.xyz * untextured_0;
    var sheen_colour_0 : vec3<f32>;
    if(omitted_0(u32(128)))
    {
        sheen_colour_0 = _S465;
    }
    else
    {
        sheen_colour_0 = mapping_0.sheen_0.xyz * specular_texel_colour_0;
    }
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
    var diel_f0_0 : vec3<f32> = min(normal_texel_0, _S464);
    var f0_3 : vec3<f32> = mix(diel_f0_0, albedo_5, vec3<f32>(metallic_3));
    var f90_1 : f32 = mix(specular_weight_0, 1.0f, metallic_3);
    var iridescence_1 : f32;
    if(omitted_0(u32(512)))
    {
        iridescence_1 = 0.0f;
    }
    else
    {
        iridescence_1 = mapping_0.iridescence_0.x * iridescence_texel_0.x;
    }
    var f0_4 : vec3<f32>;
    var coat_1 : f32;
    if(iridescence_1 > 0.0f)
    {
        var _S494 : f32 = mapping_0.iridescence_0.w;
        if((ext_layer_0(u32(1))) >= i32(0))
        {
            coat_1 = mix(mapping_0.iridescence_0.z, mapping_0.iridescence_0.w, iridescence_thickness_texel_0.y);
        }
        else
        {
            coat_1 = _S494;
        }
        f0_4 = mix(f0_3, clamp(schlick_to_f0_0(eval_iridescence_0(1.0f, mapping_0.iridescence_0.y, _S481, coat_1, f0_3), _S481), _S465, _S464), vec3<f32>(iridescence_1));
    }
    else
    {
        f0_4 = f0_3;
    }
    var _S495 : bool = omitted_0(u32(64));
    if(_S495)
    {
        coat_1 = 0.0f;
    }
    else
    {
        coat_1 = mapping_0.coat_0.x * clearcoat_texel_0.x;
    }
    var _S496 : f32 = mapping_0.coat_0.y * clearcoat_roughness_texel_0.y;
    var _S497 : WetSurface_0 = wet_1;
    var coat_roughness_0 : f32;
    var nc_dot_v_0 : f32;
    if((wet_1.film_0) > coat_1)
    {
        var _S498 : f32 = max(dot(wet_film_normal_0, v_2), 0.00009999999747379f);
        coat_1 = _S497.film_0;
        coat_roughness_0 = wet_1.film_roughness_0;
        n_coat_0 = wet_film_normal_0;
        nc_dot_v_0 = _S498;
    }
    else
    {
        coat_roughness_0 = _S496;
        nc_dot_v_0 = _S482;
    }
    var retro_0 : f32;
    if(_S495)
    {
        retro_0 = 0.0f;
    }
    else
    {
        retro_0 = mapping_0.coat_0.w * retroreflection_texel_0.x;
    }
    var _S499 : bool = omitted_0(u32(1024));
    var translucency_1 : f32;
    if(_S499)
    {
        translucency_1 = 0.0f;
    }
    else
    {
        translucency_1 = mapping_0.translucency_0.w * translucency_texel_0.w;
    }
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
    var volume_scatter_0 : bool;
    if(!_S499)
    {
        volume_scatter_0 = ((flags_4 & (u32(256)))) != u32(0);
    }
    else
    {
        volume_scatter_0 = false;
    }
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
        var _S500 : vec3<f32> = _S464 - single_scatter_1;
        if((mapping_0.attenuation_0.w) > 0.0f)
        {
            back_share_0 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S464)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>((mapping_0.glass_0.z * thickness_texel_0.y * mean_scale_0(mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))));
        }
        else
        {
            back_share_0 = _S464;
        }
        var _S501 : vec3<f32> = back_share_0;
        back_share_0 = _S500;
        single_scatter_0 = single_scatter_1;
        volume_attenuation_0 = _S501;
    }
    else
    {
        back_share_0 = _S464;
        single_scatter_0 = _S465;
        volume_attenuation_0 = _S464;
    }
    var walk_3 : LightWalk_0 = walk_lights_0(_S445.clip_0.xy);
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
    var diffuse_sum_1 : vec3<f32> = _S465;
    var scatter_light_1 : vec3<f32> = _S465;
    var sheen_sum_1 : vec3<f32> = _S465;
    var specular_sum_0 : vec3<f32> = _S465;
    k_6 = u32(0);
    for(;;)
    {
        if(k_6 < count_5)
        {
        }
        else
        {
            break;
        }
        var slot_6 : LightSlot_0 = light_slot_0(walk_3, k_6, count_5);
        if(!slot_6.valid_0)
        {
            k_6 = k_6 + u32(1);
            continue;
        }
        var light_10 : Light_0 = view_light_0(slot_6.index_14);
        if(i32(light_10.kind_0.x + 0.5f) == i32(0))
        {
            phong_0 = true;
        }
        else
        {
            phong_0 = scoped_out_0(lights_off_2, slot_6.index_14);
        }
        if(phong_0)
        {
            k_6 = k_6 + u32(1);
            continue;
        }
        var l_4 : vec3<f32>;
        var attenuation_11 : f32 = light_attenuation_0(light_10, _S445.eye_0, &(l_4));
        var _S502 : f32 = max(dot(n_4, l_4), 0.0f);
        if(attenuation_11 <= 0.0f)
        {
            k_6 = k_6 + u32(1);
            continue;
        }
        if(shadows_wanted_0())
        {
            if(_S502 > 0.0f)
            {
                layered_0 = true;
            }
            else
            {
                layered_0 = translucency_1 > 0.0f;
            }
        }
        else
        {
            layered_0 = false;
        }
        if(layered_0)
        {
            shadow_1 = shadow_factor_0(slot_6.index_14, _S445.eye_0, reflect_n_0, false);
        }
        else
        {
            shadow_1 = 1.0f;
        }
        var radiance_base_0 : vec3<f32> = light_10.color_0.xyz * vec3<f32>(light_10.kind_0.y) * vec3<f32>(attenuation_11) * vec3<f32>(shadow_1) * vec3<f32>(slot_6.share_2);
        if(translucency_1 > 0.0f)
        {
            var _S503 : vec3<f32> = vec3<f32>(0.31830987334251404f);
            var _S504 : vec3<f32> = vec3<f32>(max(dot((vec3<f32>(0) - (n_4)), l_4), 0.0f));
            var _S505 : vec3<f32> = vec3<f32>(slot_6.diffuse_share_0);
            var _S506 : vec3<f32> = diffuse_sum_1 + transmit_0 * vec3<f32>(translucency_1) * _S503 * _S504 * radiance_base_0 * back_share_0 * _S505;
            if(_S447)
            {
                diffuse_sum_0 = scatter_light_1 + _S505 * translucency_tint_0 * _S503 * radiance_base_0 * single_scatter_0 * (vec3<f32>(_S502) + _S504 * volume_attenuation_0 * (_S464 - single_scatter_0)) * vec3<f32>(translucency_1) * (_S464 - f_schlick_0(max(dot(normalize(l_4 + v_2), v_2), 0.0f), diel_f0_0, f90_1));
            }
            else
            {
                diffuse_sum_0 = scatter_light_1;
            }
            var _S507 : vec3<f32> = diffuse_sum_0;
            diffuse_sum_0 = _S506;
            scatter_light_0 = _S507;
        }
        else
        {
            diffuse_sum_0 = diffuse_sum_1;
            scatter_light_0 = scatter_light_1;
        }
        if(_S502 <= 0.0f)
        {
            diffuse_sum_1 = diffuse_sum_0;
            scatter_light_1 = scatter_light_0;
            k_6 = k_6 + u32(1);
            continue;
        }
        var h_5 : vec3<f32> = normalize(l_4 + v_2);
        var _S508 : f32 = max(dot(n_4, h_5), 0.0f);
        var _S509 : f32 = max(dot(h_5, v_2), 0.0f);
        var ab_2 : f32;
        if(use_aniso_0)
        {
            var _S510 : f32 = max(_S486 * (1.0f + shininess_1), 0.00000999999974738f);
            var _S511 : f32 = max(_S486 * (1.0f - shininess_1), 0.00000999999974738f);
            var _S512 : f32 = v_ggx_anisotropic_0(_S502, _S481, dot(main_texture_0, v_2), dot(ambient_material_1, v_2), dot(main_texture_0, l_4), dot(ambient_material_1, l_4), _S510, _S511);
            d_8 = d_ggx_anisotropic_0(_S508, dot(main_texture_0, h_5), dot(ambient_material_1, h_5), _S510, _S511);
            vis_0 = _S512;
            at_22 = _S510;
            ab_2 = _S511;
        }
        else
        {
            var _S513 : f32 = v_smith_ggx_correlated_0(_S481, _S502, _S486);
            d_8 = d_ggx_0(_S508, _S486);
            vis_0 = _S513;
            at_22 = 0.0f;
            ab_2 = 0.0f;
        }
        var f_5 : vec3<f32> = f_schlick_0(_S509, f0_4, f90_1);
        var spec_2 : vec3<f32> = vec3<f32>((d_8 * vis_0)) * f_5;
        var _S514 : vec3<f32> = vec3<f32>((1.0f - metallic_3));
        var kd_1 : vec3<f32> = (_S464 - f_5) * _S514;
        if(retro_0 > 0.0f)
        {
            var vr_0 : vec3<f32> = reflect((vec3<f32>(0) - (v_2)), n_4);
            var hr_0 : vec3<f32> = normalize(l_4 + vr_0);
            var dr_0 : f32;
            if(use_aniso_0)
            {
                dr_0 = d_ggx_anisotropic_0(max(dot(n_4, hr_0), 0.0f), dot(main_texture_0, hr_0), dot(ambient_material_1, hr_0), at_22, ab_2);
            }
            else
            {
                dr_0 = d_ggx_0(max(dot(n_4, hr_0), 0.0f), _S486);
            }
            var fr_0 : vec3<f32> = f_schlick_0(max(dot(vr_0, hr_0), 0.0f), f0_4, f90_1);
            var _S515 : vec3<f32> = vec3<f32>(retro_0);
            var _S516 : vec3<f32> = mix(spec_2, vec3<f32>((dr_0 * vis_0)) * fr_0, _S515);
            kd_0 = mix(kd_1, (_S464 - fr_0) * _S514, _S515);
            spec_0 = _S516;
        }
        else
        {
            kd_0 = kd_1;
            spec_0 = spec_2;
        }
        var diffuse_4 : vec3<f32> = kd_0 * albedo_5 * vec3<f32>(0.31830987334251404f) * vec3<f32>((1.0f - translucency_1)) * vec3<f32>(slot_6.diffuse_share_0);
        if((any((sheen_colour_0 != _S465))))
        {
            var sr_0 : f32 = clamp(sheen_roughness_2, 0.0f, 1.0f);
            sheen_sum_0 = sheen_sum_1 + sheen_colour_0 * vec3<f32>(d_charlie_0(sr_0, _S508)) * vec3<f32>(v_sheen_0(_S502, _S481, sr_0)) * radiance_base_0 * vec3<f32>(_S502);
        }
        else
        {
            sheen_sum_0 = sheen_sum_1;
        }
        if(coat_1 > 0.0f)
        {
            var cc_r_0 : f32 = clamp(coat_roughness_0, 0.03999999910593033f, 1.0f);
            var cc_alpha_0 : f32 = cc_r_0 * cc_r_0;
            var _S517 : f32 = max(dot(n_coat_0, l_4), 0.0f);
            var cc_f_0 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - _S509, 0.0f, 1.0f), 5.0f);
            var _S518 : vec3<f32> = vec3<f32>((1.0f - coat_1 * cc_f_0));
            var _S519 : vec3<f32> = spec_0 * _S518 + vec3<f32>((d_ggx_0(max(dot(n_coat_0, h_5), 0.0f), cc_alpha_0) * v_smith_ggx_correlated_0(nc_dot_v_0, _S517, cc_alpha_0) * cc_f_0 * _S517 * coat_1 / max(_S502, 0.00009999999747379f)));
            diffuse_2 = diffuse_4 * _S518;
            spec_1 = _S519;
        }
        else
        {
            diffuse_2 = diffuse_4;
            spec_1 = spec_0;
        }
        var radiance_0 : vec3<f32> = radiance_base_0 * vec3<f32>(_S502);
        var _S520 : vec3<f32> = specular_sum_0 + spec_1 * radiance_0;
        diffuse_sum_1 = diffuse_sum_0 + diffuse_2 * radiance_0;
        scatter_light_1 = scatter_light_0;
        sheen_sum_1 = sheen_sum_0;
        specular_sum_0 = _S520;
        k_6 = k_6 + u32(1);
    }
    if(use_aniso_0)
    {
        var ani_tangent_0 : vec3<f32> = cross(ambient_material_1, v_2);
        if((dot(ani_tangent_0, ani_tangent_0)) > 9.99999993922529029e-09f)
        {
            reflect_n_0 = normalize(mix(normalize(cross(ani_tangent_0, ambient_material_1)), n_4, vec3<f32>((1.0f - shininess_1 * (1.0f - roughness_4)))));
        }
        else
        {
            reflect_n_0 = n_4;
        }
    }
    else
    {
        reflect_n_0 = n_4;
    }
    var n_world_0 : vec3<f32> = to_world_0(n_4);
    var _S521 : vec3<f32> = (vec3<f32>(0) - (v_2));
    var _S522 : vec3<f32> = reflect(_S521, reflect_n_0);
    var r_world_0 : vec3<f32> = to_world_0(_S522);
    var _S523 : vec3<f32> = vec3<f32>((1.0f - metallic_3));
    var ambient_2 : vec3<f32> = env_irradiance_0(n_world_0) * albedo_5 * _S523 * vec3<f32>(occlusion_0);
    var _S524 : bool = translucency_1 > 0.0f;
    if(_S524)
    {
        diffuse_sum_0 = env_irradiance_0((vec3<f32>(0) - (n_world_0)));
    }
    else
    {
        diffuse_sum_0 = _S465;
    }
    var fill_1 : f32 = frame_0.ibl_0.z;
    if((ibl_mode_0()) > 0.5f)
    {
        if((ibl_mode_0()) > 1.5f)
        {
            ab_table_0 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S481, roughness_4)), (0.0f))).xy;
        }
        else
        {
            ab_table_0 = env_brdf_approx_0(_S481, roughness_4);
        }
        var _S525 : vec3<f32> = vec3<f32>(mix(fill_1, 1.0f, metallic_3));
        var ibl_weight_0 : vec3<f32> = f0_4 * vec3<f32>(ab_table_0.x) + vec3<f32>((f90_1 * ab_table_0.y));
        var reflection_0 : vec3<f32> = planar_reflected_0(_S445.eye_0, env_radiance_0(r_world_0, roughness_4) * _S525, n_4, roughness_4) * ibl_weight_0 * vec3<f32>(occlusion_0);
        if(retro_0 > 0.0f)
        {
            scatter_light_0 = mix(reflection_0, env_radiance_0(to_world_0(reflect(_S522, reflect_n_0)), roughness_4) * _S525 * ibl_weight_0 * vec3<f32>(occlusion_0), vec3<f32>(retro_0));
        }
        else
        {
            scatter_light_0 = reflection_0;
        }
        kd_0 = ibl_weight_0;
    }
    else
    {
        scatter_light_0 = _S465;
        kd_0 = _S465;
    }
    if(GBUFFER_ONLY_0 == u32(2))
    {
        phong_0 = true;
    }
    else
    {
        phong_0 = TRACED_TERMS_0 != u32(0);
    }
    if(phong_0)
    {
        phong_0 = (ibl_mode_0()) <= 0.5f;
    }
    else
    {
        phong_0 = false;
    }
    if(phong_0)
    {
        var traced_ab_0 : vec2<f32> = env_brdf_approx_0(_S481, roughness_4);
        kd_0 = f0_4 * vec3<f32>(traced_ab_0.x) + vec3<f32>((f90_1 * traced_ab_0.y));
    }
    if(_S467)
    {
        var baked_ab_0 : vec2<f32> = env_brdf_approx_0(_S481, roughness_4);
        var _S526 : vec3<f32> = scatter_light_0 + baked_0 * (f0_4 * vec3<f32>(baked_ab_0.x) + vec3<f32>((f90_1 * baked_ab_0.y))) * vec3<f32>(occlusion_0);
        var _S527 : vec3<f32> = diffuse_sum_0 + baked_0;
        spec_0 = ambient_2 + baked_0 * albedo_5 * _S523 * vec3<f32>(occlusion_0);
        scatter_light_0 = _S526;
        diffuse_sum_0 = _S527;
    }
    else
    {
        spec_0 = ambient_2;
    }
    if((_S457.flags_1.w) > 0.5f)
    {
        phong_0 = _S466 == u32(0);
    }
    else
    {
        phong_0 = false;
    }
    if(phong_0)
    {
        var grid_light_0 : vec3<f32> = state_4.grid_ambient_0.xyz + state_4.grid_directional_0.xyz * vec3<f32>(max(dot(n_world_0, state_4.grid_direction_0.xyz), 0.0f));
        var grid_ab_0 : vec2<f32> = env_brdf_approx_0(_S481, roughness_4);
        var _S528 : vec3<f32> = scatter_light_0 + grid_light_0 * (f0_4 * vec3<f32>(grid_ab_0.x) + vec3<f32>((f90_1 * grid_ab_0.y))) * vec3<f32>(occlusion_0);
        var _S529 : vec3<f32> = diffuse_sum_0 + grid_light_0;
        spec_0 = spec_0 + grid_light_0 * albedo_5 * _S523 * vec3<f32>(occlusion_0);
        diffuse_sum_0 = _S529;
        scatter_light_0 = _S528;
    }
    var ambient_passed_0 : f32 = 1.0f - translucency_1;
    if(_S524)
    {
        var _S530 : vec3<f32> = spec_0 * vec3<f32>(ambient_passed_0) + transmit_0 * vec3<f32>(translucency_1) * _S523 * vec3<f32>(occlusion_0) * diffuse_sum_0 * back_share_0;
        if(_S447)
        {
            var scatter_table_0 : vec2<f32> = env_brdf_approx_0(_S481, roughness_4);
            scatter_light_1 = scatter_light_1 + translucency_tint_0 * vec3<f32>(translucency_1) * single_scatter_0 * (env_irradiance_0(n_world_0) + diffuse_sum_0 * volume_attenuation_0 * (_S464 - single_scatter_0)) * (_S464 - (diel_f0_0 * vec3<f32>(scatter_table_0.x) + vec3<f32>((f90_1 * scatter_table_0.y))));
        }
        sheen_sum_0 = _S530;
    }
    else
    {
        sheen_sum_0 = spec_0;
    }
    if(_S447)
    {
        return vec4<f32>(scatter_light_1, - _S445.eye_0.z);
    }
    if(coat_1 > 0.0f)
    {
        var coat_direction_0 : vec3<f32> = to_world_0(reflect(_S521, n_coat_0));
        if((ibl_mode_0()) > 0.5f)
        {
            diffuse_2 = env_radiance_0(coat_direction_0, coat_roughness_0);
        }
        else
        {
            diffuse_2 = mix(env_color_0(coat_direction_0), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((coat_roughness_0 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
        }
        var coat_f_0 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_0, 0.0f, 1.0f), 5.0f);
        var coat_attenuation_0 : f32 = 1.0f - coat_1 * coat_f_0;
        var _S531 : vec3<f32> = vec3<f32>(coat_attenuation_0);
        var _S532 : vec3<f32> = sheen_sum_0 * _S531;
        var _S533 : f32 = ambient_passed_0 * coat_attenuation_0;
        var _S534 : vec3<f32> = scatter_light_0 * _S531 + diffuse_2 * vec3<f32>(coat_f_0) * vec3<f32>(coat_1);
        var _S535 : vec3<f32> = kd_0 * _S531;
        var base_share_0 : f32 = dot(_S535, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f));
        var coat_share_0 : f32 = coat_f_0 * coat_1;
        if((ibl_mode_0()) > 0.5f)
        {
            phong_0 = true;
        }
        else
        {
            phong_0 = GBUFFER_ONLY_0 == u32(2);
        }
        if(phong_0)
        {
            phong_0 = true;
        }
        else
        {
            phong_0 = TRACED_TERMS_0 != u32(0);
        }
        if(phong_0)
        {
            var coat_weight_0 : f32 = coat_share_0 / max(coat_share_0 + base_share_0, 0.00009999999747379f);
            var _S536 : f32 = mix(roughness_4, clamp(coat_roughness_0, 0.03999999910593033f, 1.0f), coat_weight_0);
            var _S537 : vec3<f32> = _S535 + vec3<f32>(coat_share_0);
            spec_1 = normalize(mix(n_4, n_coat_0, vec3<f32>(coat_weight_0)));
            shadow_1 = _S536;
            kd_0 = _S537;
        }
        else
        {
            spec_1 = n_4;
            shadow_1 = roughness_4;
        }
        var _S538 : f32 = shadow_1;
        shadow_1 = _S533;
        d_8 = _S538;
        sheen_sum_0 = _S532;
        scatter_light_0 = _S534;
    }
    else
    {
        shadow_1 = ambient_passed_0;
        spec_1 = n_4;
        d_8 = roughness_4;
    }
    g_colour_0 = albedo_5 * _S523 * vec3<f32>(occlusion_0) * vec3<f32>(shadow_1);
    g_normal_0 = encode_normal_octahedral_0(spec_1);
    if(mirror_slot_0 > u32(0))
    {
        footprint_2 = 5.0f;
    }
    else
    {
        footprint_2 = 1.0f;
    }
    const _S539 : vec3<f32> = vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f);
    g_surface_0 = vec4<f32>(d_8, metallic_3, footprint_2 / 255.0f, clamp(dot(albedo_5, _S539), 0.0f, 1.0f));
    var front_light_0 : vec3<f32> = spec_0 * vec3<f32>(shadow_1);
    var front_level_0 : f32 = dot(front_light_0, _S539);
    var _S540 : vec3<f32> = sheen_sum_0 - front_light_0;
    var _S541 : f32 = max(dot(_S540, _S539), 0.0f);
    if(front_level_0 > 9.99999993922529029e-09f)
    {
        vis_0 = min(_S541 / front_level_0, 2.0f);
    }
    else
    {
        vis_0 = 0.0f;
    }
    if(_S541 > 0.0f)
    {
        diffuse_2 = _S540 * vec3<f32>((vis_0 * front_level_0 / _S541));
    }
    else
    {
        diffuse_2 = _S465;
    }
    var _S542 : vec3<f32> = vec3<f32>(exposure_0);
    g_diffuse_0 = (front_light_0 + diffuse_2) * _S542;
    g_diffuse_share_0 = 1.0f + vis_0;
    g_specular_0 = scatter_light_0 * _S542;
    g_weight_0 = kd_0;
    var diffuse_term_0 : vec3<f32> = sheen_sum_0 + diffuse_sum_1;
    var specular_term_0 : vec3<f32> = scatter_light_0 + specular_sum_0;
    var diffuse_term_1 : vec3<f32>;
    var specular_term_1 : vec3<f32>;
    if((any((sheen_colour_0 != _S465))))
    {
        var sr_1 : f32 = clamp(sheen_roughness_2, 0.0f, 1.0f);
        if((ibl_mode_0()) > 1.5f)
        {
            at_22 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S481, sr_1)), (0.0f))).z;
        }
        else
        {
            at_22 = mix(0.03999999910593033f, 0.72000002861022949f, sr_1) * (1.0f - 0.40000000596046448f * _S481);
        }
        var _S543 : vec3<f32> = vec3<f32>((1.0f - max(max(sheen_colour_0.x, sheen_colour_0.y), sheen_colour_0.z) * at_22));
        var _S544 : vec3<f32> = specular_term_0 * _S543 + sheen_sum_1 + sheen_colour_0 * env_radiance_0(to_world_0(reflect(_S521, n_4)), sr_1) * vec3<f32>(at_22) * vec3<f32>(occlusion_0);
        diffuse_term_1 = diffuse_term_0 * _S543;
        specular_term_1 = _S544;
    }
    else
    {
        diffuse_term_1 = diffuse_term_0;
        specular_term_1 = specular_term_0;
    }
    if(omitted_0(u32(2048)))
    {
        at_22 = 0.0f;
    }
    else
    {
        at_22 = mapping_0.glass_0.x * transmission_texel_0.x;
    }
    if(at_22 > 0.0f)
    {
        diffuse_term_1 = mix(diffuse_term_1, transmitted_light_0(n_4, v_2, _S445.eye_0, albedo_5, roughness_4, f0_4, f90_1, _S481, thickness_texel_0.y), vec3<f32>(at_22));
    }
    var emitted_0 : vec3<f32> = object_0.emissive_0.xyz * glow_0;
    if(baked_light_0)
    {
        phong_0 = _S470;
    }
    else
    {
        phong_0 = false;
    }
    var emitted_1 : vec3<f32>;
    if(phong_0)
    {
        emitted_1 = emitted_0 + albedo_5 * _S445.color_5.xyz;
    }
    else
    {
        emitted_1 = emitted_0;
    }
    var color_46 : vec3<f32> = diffuse_term_1 + specular_term_1 + emitted_1;
    if(volume_scatter_0)
    {
        color_44 = color_46 + subsurface_light_0(multiscatter_3, translucency_tint_0 * multiscatter_3 / max(single_scatter_0, vec3<f32>(0.00100000004749745f)), _S445.eye_0, mapping_0.scatter_0.w) * _S523 * vec3<f32>((1.0f - coat_1 * (0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_0, 0.0f, 1.0f), 5.0f)))) * vec3<f32>((1.0f - iridescence_1)) * vec3<f32>((1.0f - mapping_0.glass_0.x * transmission_texel_0.x));
    }
    else
    {
        color_44 = color_46;
    }
    return vec4<f32>(finish_0(color_44 * _S542, true, eye_distance_2, draw_linear_1), alpha_4);
}

@fragment
fn fragment_main( _S545 : pixelInput_6, @builtin(front_facing) front_0 : bool, @invariant @builtin(position) clip_20 : vec4<f32>) -> pixelOutput_6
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
    var _S546 : array<f32, i32(4)>;
    _S2(&(_S546));
    zone_share_0 = _S546;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S547 : VertexOutput_0 = VertexOutput_0( clip_20, _S545.eye_16, _S545.normal_41, _S545.uv_34, _S545.color_43, _S545.tangent_17, _S545.uv1_17, _S545.instance_22, _S545.uv3_15, _S545.local_10, _S545.fog_depth_15, _S545.surface_4, _S545.previous_2 );
    var _S548 : vec4<f32> = shade_0(_S547, front_0, false);
    var _S549 : pixelOutput_6 = pixelOutput_6( _S548 );
    return _S549;
}

struct pixelOutput_7
{
    @location(0) output_16 : vec4<f32>,
};

struct pixelInput_7
{
    @location(0) eye_17 : vec3<f32>,
    @location(1) normal_42 : vec3<f32>,
    @location(2) uv_35 : vec2<f32>,
    @location(3) color_47 : vec4<f32>,
    @location(4) tangent_18 : vec4<f32>,
    @location(5) uv1_18 : vec2<f32>,
    @interpolate(flat) @location(6) instance_23 : u32,
    @location(7) uv3_16 : vec4<f32>,
    @location(8) local_11 : vec3<f32>,
    @location(9) fog_depth_16 : f32,
    @location(10) surface_5 : vec2<f32>,
    @location(11) previous_3 : vec4<f32>,
};

fn map_texel_1( _S550 : u32,  _S551 : u32,  _S552 : texture_2d<f32>,  _S553 : sampler,  _S554 : vec2<f32>,  _S555 : f32) -> vec4<f32>
{
    return (textureSampleBias((_S552), (_S553), (_S554), (_S555)));
}

fn local_frame_1( _S556 : vec3<f32>,  _S557 : vec3<f32>,  _S558 : u32) -> LocalFrame_0
{
    var _S559 : mat4x4<f32> = mat4x4<f32>(instances_0[_S558].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S558].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S558].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S558].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S558].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S558].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S558].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S558].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S558].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S558].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S558].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S558].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S558].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S558].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S558].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S558].model_view_0.data_2[i32(3)][i32(3)]);
    var _S560 : mat3x3<f32> = mat3x3<f32>(_S559[i32(0)].xyz, _S559[i32(1)].xyz, _S559[i32(2)].xyz);
    var result_17 : LocalFrame_0;
    result_17.position_8 = (((_S556 - move_of_0(_S559)) * (inverse3_0(_S560))));
    result_17.normal_11 = (((_S560) * (_S557)));
    result_17.eye_2 = local_eye_1(_S558);
    return result_17;
}

fn layer_coordinate_1( _S561 : u32,  _S562 : vec4<u32>,  _S563 : VertexOutput_0,  _S564 : vec3<f32>,  _S565 : u32) -> vec3<f32>
{
    var _S566 : u32 = _S562.x;
    var coordinate_2 : u32 = (((_S566 >> (u32(2)))) & (u32(7)));
    var raw_2 : vec4<f32>;
    if(coordinate_2 == u32(1))
    {
        var _S567 : u32 = u32(2) * _S561;
        raw_2 = vec4<f32>(tex_gen_make_0((((_S566 >> (u32(6)))) & (u32(15))), mapping_0.layer_parameters_0[_S567], mapping_0.layer_parameters_0[_S567 + u32(1)], local_frame_1(_S563.eye_0, _S563.normal_5, _S565), _S563.eye_0, _S564), 1.0f);
    }
    else
    {
        if(coordinate_2 == u32(2))
        {
            raw_2 = _S563.uv3_2;
        }
        else
        {
            if(coordinate_2 == u32(3))
            {
                raw_2 = vec4<f32>((local_frame_1(_S563.eye_0, _S563.normal_5, _S565).position_8 - mapping_0.layer_box_low_0.xyz) / max(mapping_0.layer_box_size_0.xyz, vec3<f32>(9.99999997475242708e-07f)), 1.0f);
            }
            else
            {
                var _S568 : vec2<f32>;
                if(((((_S566 >> (u32(5)))) & (u32(1)))) == u32(1))
                {
                    _S568 = _S563.uv1_2;
                }
                else
                {
                    _S568 = _S563.uv_4;
                }
                raw_2 = vec4<f32>(_S568, 0.0f, 1.0f);
            }
        }
    }
    var _S569 : u32 = u32(3) * _S561;
    var st_2 : vec3<f32> = vec3<f32>(dot(mapping_0.layer_rows_0[_S569], raw_2), dot(mapping_0.layer_rows_0[_S569 + u32(1)], raw_2), dot(mapping_0.layer_rows_0[_S569 + u32(2)], raw_2));
    var _S570 : f32 = raw_2.w;
    var _S571 : f32;
    if((abs(_S570)) > 9.99999997475242708e-07f)
    {
        _S571 = _S570;
    }
    else
    {
        _S571 = 1.0f;
    }
    return st_2 / vec3<f32>(_S571);
}

fn layer_sample_1( _S572 : u32,  _S573 : vec4<u32>,  _S574 : VertexOutput_0,  _S575 : vec3<f32>,  _S576 : u32) -> vec4<f32>
{
    var kind_6 : u32 = ((_S573.x) & (u32(3)));
    if(kind_6 == u32(2))
    {
        return layer_texture_cube_0(_S572, to_world_0(reflect(normalize(_S574.eye_0), _S575)));
    }
    if(kind_6 == u32(3))
    {
        return layer_texture_volume_0(_S572, layer_coordinate_1(_S572, _S573, _S574, _S575, _S576));
    }
    return layer_texture_2d_0(_S572, layer_coordinate_1(_S572, _S573, _S574, _S575, _S576).xy);
}

fn texture_layered_1( _S577 : vec3<f32>,  _S578 : f32,  _S579 : vec3<f32>,  _S580 : bool,  _S581 : vec3<f32>,  _S582 : VertexOutput_0,  _S583 : u32) -> vec4<f32>
{
    var start_1 : vec4<f32> = vec4<f32>(_S577, _S578);
    var factor_3 : vec4<f32> = mapping_0.layer_factor_0;
    var factor_4 : vec4<f32>;
    if(_S580)
    {
        factor_4 = vec4<f32>(srgb_to_linear_0(factor_3.xyz), factor_3.w);
    }
    else
    {
        factor_4 = factor_3;
    }
    var _S584 : u32 = min(mapping_0.layer_count_0.x, u32(4));
    var current_1 : vec4<f32> = start_1;
    var i_17 : u32 = u32(0);
    for(;;)
    {
        if(i_17 < _S584)
        {
        }
        else
        {
            break;
        }
        var info_2 : vec4<u32> = mapping_0.layer_info_0[i_17];
        var _S585 : u32 = mapping_0.layer_info_0[i_17].z;
        var source_1 : u32 = (_S585 & (u32(3)));
        var arg1_2 : vec4<f32>;
        if(source_1 == u32(1))
        {
            arg1_2 = start_1;
        }
        else
        {
            if(source_1 == u32(2))
            {
                arg1_2 = vec4<f32>(_S579, _S578);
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
                        i_17 = i_17 + u32(1);
                        continue;
                    }
                    arg1_2 = layer_sample_1(i_17, info_2, _S582, _S581, _S583);
                    if(_S580)
                    {
                        arg1_2 = vec4<f32>(srgb_to_linear_0(arg1_2.xyz), arg1_2.w);
                    }
                }
            }
        }
        var function_code_1 : u32 = (((_S585 >> (u32(2)))) & (u32(3)));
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
        var _S586 : u32 = info_2.y;
        current_1 = clamp(vec4<f32>(layer_operation_0((_S586 & (u32(31))), arg1_2, current_1, start_1, factor_4).xyz, layer_operation_0((((_S586 >> (u32(5)))) & (u32(31))), arg1_2, current_1, start_1, factor_4).w), vec4<f32>(0.0f), vec4<f32>(1.0f));
        i_17 = i_17 + u32(1);
    }
    return current_1;
}

fn transmitted_light_1( _S587 : vec3<f32>,  _S588 : vec3<f32>,  _S589 : vec3<f32>,  _S590 : vec3<f32>,  _S591 : f32,  _S592 : vec3<f32>,  _S593 : f32,  _S594 : f32,  _S595 : f32,  _S596 : u32) -> vec3<f32>
{
    var ior_2 : f32 = mapping_0.glass_0.y;
    var thickness_2 : f32 = mapping_0.glass_0.z * _S595 * mean_scale_0(mat4x4<f32>(instances_0[_S596].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S596].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S596].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S596].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S596].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S596].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S596].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S596].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S596].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S596].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S596].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S596].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S596].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S596].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S596].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S596].model_view_0.data_2[i32(3)][i32(3)]));
    var _S597 : vec3<f32> = vec3<f32>(1.0f);
    var absorption_1 : vec3<f32>;
    if((mapping_0.attenuation_0.w) > 0.0f)
    {
        absorption_1 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S597)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>(thickness_2));
    }
    else
    {
        absorption_1 = _S597;
    }
    var width_3 : u32;
    var height_6 : u32;
    var levels_1 : u32;
    {var dim = textureDimensions((backdrop_map_0), (u32(0)));((width_3)) = dim.x;((height_6)) = dim.y;((levels_1)) = textureNumLevels((backdrop_map_0));};
    var mip_2 : f32 = _S591 * clamp(ior_2 * 2.0f - 2.0f, 0.0f, 1.0f) * f32(levels_1 - u32(1));
    var behind_1 : vec3<f32>;
    var dispersion_1 : f32 = mapping_0.glass_0.w;
    if(dispersion_1 > 0.0f)
    {
        var half_spread_1 : f32 = (ior_2 - 1.0f) * 0.02500000037252903f * dispersion_1;
        var _S598 : vec3<f32> = vec3<f32>(ior_2 - half_spread_1, ior_2, ior_2 + half_spread_1);
        var c_8 : i32 = i32(0);
        for(;;)
        {
            if(c_8 < i32(3))
            {
            }
            else
            {
                break;
            }
            behind_1[c_8] = backdrop_at_0(_S589 + refract((vec3<f32>(0) - (_S588)), _S587, 1.0f / max(_S598[c_8], 1.00010001659393311f)) * vec3<f32>(max(thickness_2, 0.00100000004749745f)), mip_2)[c_8];
            c_8 = c_8 + i32(1);
        }
    }
    else
    {
        behind_1 = backdrop_at_0(_S589 + refract((vec3<f32>(0) - (_S588)), _S587, 1.0f / max(ior_2, 1.00010001659393311f)) * vec3<f32>(max(thickness_2, 0.00100000004749745f)), mip_2);
    }
    var table_2 : vec2<f32> = env_brdf_approx_0(_S594, _S591);
    return behind_1 * _S590 * absorption_1 * (_S597 - (_S592 * vec3<f32>(table_2.x) + vec3<f32>((_S593 * table_2.y))));
}

fn shade_1( _S599 : VertexOutput_0,  _S600 : bool,  _S601 : u32,  _S602 : bool) -> vec4<f32>
{
    var diffuse_sum_2 : vec3<f32>;
    var scatter_light_2 : vec3<f32>;
    var kd_2 : vec3<f32>;
    var spec_3 : vec3<f32>;
    var sheen_sum_2 : vec3<f32>;
    var spec_4 : vec3<f32>;
    var d_9 : f32;
    var vis_1 : f32;
    var at_23 : f32;
    var reflect_n_1 : vec3<f32>;
    if(_S600)
    {
        reflect_n_1 = normalize(_S599.normal_5);
    }
    else
    {
        reflect_n_1 = (vec3<f32>(0) - (normalize(_S599.normal_5)));
    }
    var exposure_1 : f32 = frame_0.display_0.x;
    var _S603 : vec4<f32> = instances_0[_S601].params_0;
    var maps_1 : u32 = u32(instances_0[_S601].params_0.z + 0.5f);
    var flags_5 : u32 = u32(mapping_0.x3d_1.x + 0.5f);
    var _S604 : bool = omitted_0(u32(8192));
    var _S605 : bool = !_S604;
    var phong_1 : bool;
    if(_S605)
    {
        phong_1 = ((flags_5 & (u32(128)))) != u32(0);
    }
    else
    {
        phong_1 = false;
    }
    var baked_light_1 : bool = ((flags_5 & (u32(64)))) != u32(0);
    var document_1 : bool = (frame_0.ambient_0.w) > 0.5f;
    var _S606 : vec4<f32> = instances_0[_S601].flags_0;
    var unlit_1 : bool = (instances_0[_S601].flags_0.x) > 0.5f;
    var _S607 : vec4<f32> = instances_0[_S601].scope_0;
    var lights_off_3 : u32 = u32(instances_0[_S601].scope_0.x + 0.5f);
    environment_scoped_out_0 = (instances_0[_S601].scope_0.z) > 0.5f;
    var _S608 : vec4<f32> = vec4<f32>(0.0f);
    var _S609 : array<vec4<f32>, i32(8)> = array<vec4<f32>, i32(8)>(_S608, _S608, _S608, _S608, _S608, _S608, _S608, _S608);
    var _S610 : DrawState_0 = DrawState_x24init_0(_S608, _S608, _S608, _S608, _S608, _S609, _S608, _S608, _S608, _S608, _S608);
    var state_5 : DrawState_0;
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S611 : DrawState_std430_0 = draw_states_0[u32(_S607.y + 0.5f)];
        state_5.fog_1 = _S611.fog_1;
        state_5.flags_1 = _S611.flags_1;
        state_5.grid_ambient_0 = _S611.grid_ambient_0;
        state_5.grid_directional_0 = _S611.grid_directional_0;
        state_5.grid_direction_0 = _S611.grid_direction_0;
        state_5.planes_0 = _S611.planes_0;
        state_5.wave0_0 = _S611.wave0_0;
        state_5.wave1_0 = _S611.wave1_0;
        state_5.wave2_0 = _S611.wave2_0;
        state_5.wave3_0 = _S611.wave3_0;
        state_5.card_0 = _S611.card_0;
    }
    else
    {
        state_5 = _S610;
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
    clip_by_planes_0(state_5, plane_count_2, _S599.local_0);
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
        zone_shares_0((((vec4<f32>(_S599.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, (ibl_mode_0()) > 1.5f);
    }
    var _S612 : DrawState_0 = state_5;
    local_fog_mode_0 = state_5.flags_1.x;
    local_fog_0 = state_5.fog_1;
    has_fog_depth_0 = (state_5.flags_1.y) > 0.5f;
    vertex_fog_depth_0 = _S599.fog_depth_2;
    var _S613 : bool = (frame_0.display_0.z) > 0.5f;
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
        draw_linear_2 = _S613;
    }
    var face_normal_1 : vec3<f32> = normalize(cross(dpdy(_S599.eye_0), dpdx(_S599.eye_0)));
    var footprint_3 : f32;
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        footprint_3 = length((fwidth((_S599.surface_0))));
    }
    else
    {
        footprint_3 = 0.0f;
    }
    var _S614 : vec4<f32> = vec4<f32>(1.0f);
    var _S615 : bool = ((maps_1 & (u32(1)))) != u32(0);
    var base_texel_1 : vec4<f32>;
    if(_S615)
    {
        base_texel_1 = map_texel_1(u32(0), _S601, base_texture_0, base_sampler_0, uv_for_0(u32(0), _S599.uv_4, _S599.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        base_texel_1 = _S614;
    }
    var _S616 : bool = ((maps_1 & (u32(2)))) != u32(0);
    var mr_texel_1 : vec4<f32>;
    if(_S616)
    {
        mr_texel_1 = map_texel_1(u32(1), _S601, metallic_roughness_texture_0, metallic_roughness_sampler_0, uv_for_0(u32(1), _S599.uv_4, _S599.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        mr_texel_1 = _S614;
    }
    const _S617 : vec3<f32> = vec3<f32>(0.5f, 0.5f, 1.0f);
    var _S618 : bool = ((maps_1 & (u32(4)))) != u32(0);
    var normal_texel_1 : vec3<f32>;
    if(_S618)
    {
        normal_texel_1 = map_texel_1(u32(2), _S601, normal_texture_0, normal_sampler_0, uv_for_0(u32(2), _S599.uv_4, _S599.uv1_2), frame_0.target_size_0.z).xyz;
    }
    else
    {
        normal_texel_1 = _S617;
    }
    var occlusion_1 : f32;
    if(((maps_1 & (u32(8)))) != u32(0))
    {
        occlusion_1 = 1.0f + _S606.y * (map_texel_1(u32(3), _S601, occlusion_texture_0, occlusion_sampler_0, uv_for_0(u32(3), _S599.uv_4, _S599.uv1_2), frame_0.target_size_0.z).x - 1.0f);
    }
    else
    {
        occlusion_1 = 1.0f;
    }
    var layered_1 : bool;
    if(baked_light_1)
    {
        layered_1 = (_S603.w) > 0.5f;
    }
    else
    {
        layered_1 = false;
    }
    if(layered_1)
    {
        occlusion_1 = occlusion_1 * _S599.color_5.w;
    }
    var _S619 : vec3<f32> = vec3<f32>(1.0f);
    var glow_2 : vec3<f32>;
    if(((maps_1 & (u32(16)))) != u32(0))
    {
        var glow_3 : vec3<f32> = map_texel_1(u32(4), _S601, emissive_texture_0, emissive_sampler_0, uv_for_0(u32(4), _S599.uv_4, _S599.uv1_2), frame_0.target_size_0.z).xyz;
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
        glow_2 = _S619;
    }
    var _S620 : vec3<f32> = vec3<f32>(0.0f);
    var _S621 : u32 = (maps_1 & (u32(32)));
    var _S622 : bool = _S621 != u32(0);
    var light_texel_2 : vec3<f32>;
    var baked_1 : vec3<f32>;
    if(_S622)
    {
        var light_texel_3 : vec3<f32> = map_texel_1(u32(5), _S601, light_texture_0, light_sampler_0, uv_for_0(u32(5), _S599.uv_4, _S599.uv1_2), frame_0.target_size_0.z).xyz;
        var _S623 : vec3<f32> = light_texel_3 * vec3<f32>(instances_0[_S601].emissive_0.w);
        light_texel_2 = light_texel_3;
        baked_1 = _S623;
    }
    else
    {
        light_texel_2 = _S620;
        baked_1 = _S620;
    }
    var transmission_texel_1 : vec4<f32> = ext_texel_0(u32(0), _S599.uv_4, _S599.uv1_2);
    var iridescence_thickness_texel_1 : vec4<f32> = ext_texel_0(u32(1), _S599.uv_4, _S599.uv1_2);
    var clearcoat_texel_1 : vec4<f32> = ext_texel_0(u32(2), _S599.uv_4, _S599.uv1_2);
    var clearcoat_roughness_texel_1 : vec4<f32> = ext_texel_0(u32(3), _S599.uv_4, _S599.uv1_2);
    var thickness_texel_1 : vec4<f32> = ext_texel_0(u32(4), _S599.uv_4, _S599.uv1_2);
    var anisotropy_texel_1 : vec4<f32> = ext_texel_0(u32(5), _S599.uv_4, _S599.uv1_2);
    var specular_texel_1 : vec4<f32> = ext_texel_0(u32(6), _S599.uv_4, _S599.uv1_2);
    var specular_color_texel_1 : vec4<f32> = ext_texel_0(u32(7), _S599.uv_4, _S599.uv1_2);
    var sheen_color_texel_1 : vec4<f32> = ext_texel_0(u32(8), _S599.uv_4, _S599.uv1_2);
    var sheen_roughness_texel_1 : vec4<f32> = ext_texel_0(u32(9), _S599.uv_4, _S599.uv1_2);
    var iridescence_texel_1 : vec4<f32> = ext_texel_0(u32(10), _S599.uv_4, _S599.uv1_2);
    var clearcoat_normal_texel_1 : vec4<f32> = ext_texel_0(u32(11), _S599.uv_4, _S599.uv1_2);
    var translucency_color_texel_1 : vec4<f32> = ext_texel_0(u32(12), _S599.uv_4, _S599.uv1_2);
    var translucency_texel_1 : vec4<f32> = ext_texel_0(u32(13), _S599.uv_4, _S599.uv1_2);
    var retroreflection_texel_1 : vec4<f32> = ext_texel_0(u32(14), _S599.uv_4, _S599.uv1_2);
    var multiscatter_texel_1 : vec4<f32> = ext_texel_0(u32(16), _S599.uv_4, _S599.uv1_2);
    var albedo_6 : vec3<f32> = instances_0[_S601].base_color_0.xyz;
    var alpha_5 : f32 = instances_0[_S601].base_color_0.w;
    var albedo_7 : vec3<f32>;
    var alpha_6 : f32;
    if(_S615)
    {
        var rgb_1 : vec3<f32> = base_texel_1.xyz;
        if(draw_linear_2)
        {
            albedo_7 = srgb_to_linear_0(rgb_1);
        }
        else
        {
            albedo_7 = rgb_1;
        }
        var _S624 : f32 = alpha_5 * base_texel_1.w;
        albedo_7 = albedo_6 * albedo_7;
        alpha_6 = _S624;
    }
    else
    {
        albedo_7 = albedo_6;
        alpha_6 = alpha_5;
    }
    var _S625 : bool = (_S603.w) > 0.5f;
    if(_S625)
    {
        if(!baked_light_1)
        {
            albedo_7 = albedo_7 * _S599.color_5.xyz;
        }
        alpha_6 = alpha_6 * _S599.color_5.w;
    }
    if(_S605)
    {
        layered_1 = (mapping_0.layer_count_0.x) > u32(0);
    }
    else
    {
        layered_1 = false;
    }
    var facing_1 : vec3<f32>;
    if(_S600)
    {
        facing_1 = normalize(_S599.normal_5);
    }
    else
    {
        facing_1 = (vec3<f32>(0) - (normalize(_S599.normal_5)));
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
    var n_6 : vec3<f32>;
    var n_7 : vec3<f32>;
    var alpha_7 : f32;
    if(layered_1)
    {
        if(phong_1)
        {
            if(_S625)
            {
                n_6 = _S599.color_5.xyz;
            }
            else
            {
                n_6 = albedo_6;
            }
            n_7 = mapping_0.specular_0.xyz;
        }
        else
        {
            n_6 = albedo_7;
            n_7 = _S619;
        }
        var _S626 : vec4<f32> = texture_layered_1(n_6, alpha_6, n_7, draw_linear_2, eye_facing_1, _S599, _S601);
        var _S627 : f32 = _S626.w;
        albedo_7 = _S626.xyz;
        alpha_7 = _S627;
    }
    else
    {
        alpha_7 = alpha_6;
    }
    var projected_1 : vec3<f32> = projected_color_0(_S599.eye_0, eye_facing_1, lights_off_3);
    var _S628 : bool = !phong_1;
    if(_S628)
    {
        if(draw_linear_2)
        {
            facing_1 = srgb_to_linear_0(projected_1);
        }
        else
        {
            facing_1 = projected_1;
        }
        albedo_7 = albedo_7 * facing_1;
    }
    var hatch_style_1 : u32;
    if(_S604)
    {
        hatch_style_1 = u32(0);
    }
    else
    {
        hatch_style_1 = u32(mapping_0.hatch_0.w + 0.5f);
    }
    var use_aniso_1 : bool;
    if(hatch_style_1 > u32(0))
    {
        use_aniso_1 = on_hatch_0(hatch_style_1, _S599.clip_0.xy);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        return vec4<f32>(mapping_0.hatch_0.xyz, 1.0f);
    }
    if(_S605)
    {
        use_aniso_1 = (mapping_0.layers_0.z) != u32(0);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        discard;
    }
    if(alpha_7 < (_S606.w))
    {
        discard;
    }
    var eye_distance_3 : f32 = length(_S599.eye_0);
    if(unlit_1)
    {
        if(document_1)
        {
            reflect_n_1 = albedo_7 * vec3<f32>(exposure_1);
        }
        else
        {
            reflect_n_1 = albedo_7;
        }
        return vec4<f32>(finish_0(reflect_n_1, document_1, eye_distance_3, draw_linear_2), alpha_7);
    }
    var _S629 : vec3<f32> = _S599.normal_5;
    if((dot(_S629, _S629)) > 9.999999960041972e-13f)
    {
        n_6 = normalize(_S599.normal_5);
    }
    else
    {
        n_6 = face_normal_1;
    }
    if(!_S600)
    {
        n_6 = (vec3<f32>(0) - (n_6));
    }
    if((frame_0.x3d_0.x) > 0.5f)
    {
        n_6 = face_normal_1;
    }
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var ripple_1 : vec2<f32> = wave_ripple_0(_S599.surface_0, footprint_3, state_5.wave0_0, state_5.wave1_0, state_5.wave2_0);
        var _S630 : f32 = ripple_1.x;
        if(_S630 != 0.0f)
        {
            use_aniso_1 = true;
        }
        else
        {
            use_aniso_1 = (ripple_1.y) != 0.0f;
        }
        if(use_aniso_1)
        {
            var _S631 : mat4x4<f32> = mat4x4<f32>(instances_0[_S601].normal_matrix_0.data_2[i32(0)][i32(0)], instances_0[_S601].normal_matrix_0.data_2[i32(1)][i32(0)], instances_0[_S601].normal_matrix_0.data_2[i32(2)][i32(0)], instances_0[_S601].normal_matrix_0.data_2[i32(3)][i32(0)], instances_0[_S601].normal_matrix_0.data_2[i32(0)][i32(1)], instances_0[_S601].normal_matrix_0.data_2[i32(1)][i32(1)], instances_0[_S601].normal_matrix_0.data_2[i32(2)][i32(1)], instances_0[_S601].normal_matrix_0.data_2[i32(3)][i32(1)], instances_0[_S601].normal_matrix_0.data_2[i32(0)][i32(2)], instances_0[_S601].normal_matrix_0.data_2[i32(1)][i32(2)], instances_0[_S601].normal_matrix_0.data_2[i32(2)][i32(2)], instances_0[_S601].normal_matrix_0.data_2[i32(3)][i32(2)], instances_0[_S601].normal_matrix_0.data_2[i32(0)][i32(3)], instances_0[_S601].normal_matrix_0.data_2[i32(1)][i32(3)], instances_0[_S601].normal_matrix_0.data_2[i32(2)][i32(3)], instances_0[_S601].normal_matrix_0.data_2[i32(3)][i32(3)]);
            n_6 = normalize(n_6 - vec3<f32>(_S630) * (((vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f)) * (_S631))).xyz - vec3<f32>(ripple_1.y) * (((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (_S631))).xyz);
        }
    }
    var handedness_2 : f32 = _S599.tangent_2.w;
    var handedness_3 : f32;
    if(handedness_2 == 0.0f)
    {
        handedness_3 = 1.0f;
    }
    else
    {
        handedness_3 = handedness_2;
    }
    var _S632 : vec3<f32> = _S599.tangent_2.xyz;
    var has_tangent_1 : bool = (length(_S632)) > 0.0f;
    var tangent_across_1 : vec3<f32> = _S632 - n_6 * vec3<f32>(dot(n_6, _S632));
    if(_S618)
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
        var tangent_normal_1 : vec3<f32> = normal_texel_1 * vec3<f32>(2.0f) - _S619;
        var mapped_1 : vec3<f32> = (((mat3x3<f32>(t_4, cross(n_6, t_4) * vec3<f32>(handedness_3), n_6)) * (vec3<f32>(tangent_normal_1.xy * vec2<f32>(_S606.z), tangent_normal_1.z))));
        if((dot(mapped_1, mapped_1)) > 9.999999960041972e-13f)
        {
            n_7 = normalize(mapped_1);
        }
        else
        {
            n_7 = n_6;
        }
    }
    else
    {
        n_7 = n_6;
    }
    if((ext_layer_0(u32(11))) >= i32(0))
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
    var n_coat_1 : vec3<f32>;
    if(use_aniso_1)
    {
        var tc_1 : vec3<f32> = normalize(tangent_across_1);
        var coat_normal_1 : vec3<f32> = clearcoat_normal_texel_1.xyz * vec3<f32>(2.0f) - _S619;
        var coat_mapped_1 : vec3<f32> = (((mat3x3<f32>(tc_1, cross(n_6, tc_1) * vec3<f32>(handedness_3), n_6)) * (vec3<f32>(coat_normal_1.xy * vec2<f32>(mapping_0.coat_0.z), coat_normal_1.z))));
        if((dot(coat_mapped_1, coat_mapped_1)) > 9.999999960041972e-13f)
        {
            n_coat_1 = normalize(coat_mapped_1);
        }
        else
        {
            n_coat_1 = n_6;
        }
    }
    else
    {
        n_coat_1 = n_6;
    }
    var metallic_4 : f32 = _S603.x;
    var roughness_factor_2 : f32 = _S603.y;
    var specular_glossiness_1 : bool = ((flags_5 & (u32(512)))) != u32(0);
    var roughness_factor_3 : f32;
    var metallic_5 : f32;
    if(specular_glossiness_1)
    {
        roughness_factor_3 = 1.0f - roughness_factor_2 * specular_color_texel_1.w;
        metallic_5 = 0.0f;
    }
    else
    {
        if(_S616)
        {
            var _S633 : f32 = metallic_4 * mr_texel_1.z;
            roughness_factor_3 = roughness_factor_2 * mr_texel_1.y;
            metallic_5 = _S633;
        }
        else
        {
            roughness_factor_3 = roughness_factor_2;
            metallic_5 = metallic_4;
        }
    }
    var _S634 : WetSurface_0 = WetSurface_x24init_0(_S620, 0.0f, _S620, 0.0f, _S620, 0.0f, 0.0f);
    if(WEATHER_0 != u32(0))
    {
        use_aniso_1 = _S628;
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
    var wet_3 : WetSurface_0;
    if(use_aniso_1)
    {
        var wet_4 : WetSurface_0 = wet_surface_0(frame_0.weather_0[i32(0)], frame_0.weather_0[i32(1)], (((vec4<f32>(_S599.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, to_world_0(face_normal_1), to_world_0(n_7), albedo_7, roughness_factor_3, metallic_5, ((flags_5 & (u32(2048)))) != u32(0));
        var _S635 : vec3<f32> = world_to_eye_0(wet_4.film_normal_0);
        n_6 = world_to_eye_0(wet_4.normal_34);
        albedo_7 = wet_4.albedo_1;
        roughness_factor_3 = wet_4.roughness_1;
        wet_3 = wet_4;
        wet_film_normal_1 = _S635;
    }
    else
    {
        n_6 = n_7;
        wet_3 = _S634;
        wet_film_normal_1 = n_coat_1;
    }
    var v_3 : vec3<f32> = normalize((vec3<f32>(0) - (_S599.eye_0)));
    var _S636 : f32 = max(dot(n_6, v_3), 0.00009999999747379f);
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
        return vec4<f32>(finish_0(planar_reflected_0(_S599.eye_0, env_radiance_0(to_world_0(reflect((vec3<f32>(0) - (v_3)), n_6)), 0.0f), n_6, 0.0f) * vec3<f32>(exposure_1), true, eye_distance_3, draw_linear_2), alpha_7);
    }
    var _S637 : f32 = max(dot(n_coat_1, v_3), 0.00009999999747379f);
    var untextured_1 : vec3<f32>;
    var main_texture_2 : vec3<f32>;
    var ambient_material_3 : vec3<f32>;
    var specular_texel_colour_2 : vec3<f32>;
    var lit_4 : vec3<f32>;
    var diffuse_5 : vec3<f32>;
    var color_48 : vec3<f32>;
    var k_7 : u32;
    var shininess_3 : f32;
    var shadow_2 : f32;
    if(phong_1)
    {
        if(_S625)
        {
            untextured_1 = _S599.color_5.xyz;
        }
        else
        {
            untextured_1 = albedo_6;
        }
        if(_S615)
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
            main_texture_2 = _S619;
        }
        var gouraud_1 : bool = (frame_0.x3d_0.z) > 0.5f;
        if(!gouraud_1)
        {
            if(layered_1)
            {
                diffuse_5 = albedo_7;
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
        if(_S622)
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
        if(_S616)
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
        var _S638 : LightWalk_0 = walk_lights_0(_S599.clip_0.xy);
        prepare_shadow_lookup_0();
        lit_4 = _S620;
        k_7 = u32(0);
        for(;;)
        {
            if(k_7 < (_S638.count_1))
            {
            }
            else
            {
                break;
            }
            var i_18 : u32 = walk_index_0(_S638, k_7);
            var light_11 : Light_0 = view_light_0(i_18);
            if(i32(light_11.kind_0.x + 0.5f) == i32(0))
            {
                phong_1 = true;
            }
            else
            {
                phong_1 = scoped_out_0(lights_off_3, i_18);
            }
            if(phong_1)
            {
                k_7 = k_7 + u32(1);
                continue;
            }
            if(shadows_wanted_0())
            {
                shadow_2 = shadow_factor_0(i_18, _S599.eye_0, reflect_n_1, false);
            }
            else
            {
                shadow_2 = 1.0f;
            }
            lit_4 = lit_4 + phong_light_0(light_11, n_6, v_3, _S599.eye_0, diffuse_6, ambient_material_3, specular_material_2, shininess_3, shadow_2);
            k_7 = k_7 + u32(1);
        }
        var color_49 : vec3<f32> = instances_0[_S601].emissive_0.xyz * glow_2 + vec3<f32>(occlusion_1) * lit_4;
        if(gouraud_1)
        {
            if(layered_1)
            {
                var _S639 : vec4<f32> = texture_layered_1(color_49, alpha_6, specular_material_2, draw_linear_2, eye_facing_1, _S599, _S601);
                var _S640 : f32 = _S639.w;
                color_48 = _S639.xyz;
                alpha_6 = _S640;
            }
            else
            {
                color_48 = color_49 * main_texture_2;
                alpha_6 = alpha_7;
            }
        }
        else
        {
            color_48 = color_49;
            alpha_6 = alpha_7;
        }
        if(document_1)
        {
            reflect_n_1 = color_48 * vec3<f32>(exposure_1);
        }
        else
        {
            reflect_n_1 = color_48;
        }
        return vec4<f32>(finish_0(reflect_n_1, document_1, eye_distance_3, draw_linear_2), alpha_6);
    }
    var roughness_5 : f32 = clamp(roughness_factor_3, 0.03999999910593033f, 1.0f);
    var _S641 : f32 = roughness_5 * roughness_5;
    var anisotropy_2 : f32 = mapping_0.anisotropy_0.z;
    if(!omitted_0(u32(256)))
    {
        phong_1 = anisotropy_2 != 0.0f;
    }
    else
    {
        phong_1 = false;
    }
    if(phong_1)
    {
        phong_1 = has_tangent_1;
    }
    else
    {
        phong_1 = false;
    }
    var ab_table_1 : vec2<f32>;
    if(phong_1)
    {
        var direction_12 : vec2<f32> = mapping_0.anisotropy_0.xy;
        if((ext_layer_0(u32(5))) >= i32(0))
        {
            var texel_direction_1 : vec2<f32> = anisotropy_texel_1.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f);
            var _S642 : f32 = direction_12.x;
            var _S643 : f32 = texel_direction_1.x;
            var _S644 : f32 = direction_12.y;
            var _S645 : f32 = texel_direction_1.y;
            var _S646 : f32 = anisotropy_2 * anisotropy_texel_1.z;
            ab_table_1 = vec2<f32>(_S642 * _S643 - _S644 * _S645, _S644 * _S643 + _S642 * _S645);
            shininess_3 = _S646;
        }
        else
        {
            ab_table_1 = direction_12;
            shininess_3 = anisotropy_2;
        }
        var across_2 : vec3<f32> = _S632 - n_6 * vec3<f32>(dot(n_6, _S632));
        if((dot(across_2, across_2)) > 9.999999960041972e-13f)
        {
            untextured_1 = normalize(across_2);
        }
        else
        {
            untextured_1 = _S620;
        }
        var raw_3 : vec3<f32> = vec3<f32>(ab_table_1.x) * untextured_1 + vec3<f32>(ab_table_1.y) * (cross(n_6, untextured_1) * vec3<f32>(handedness_3));
        if((dot(raw_3, raw_3)) > 9.99999993922529029e-09f)
        {
            phong_1 = (dot(untextured_1, untextured_1)) > 9.99999993922529029e-09f;
        }
        else
        {
            phong_1 = false;
        }
        if(phong_1)
        {
            var ani_t_1 : vec3<f32> = normalize(raw_3);
            var ani_b_1 : vec3<f32> = normalize(cross(n_6, ani_t_1));
            if(shininess_3 != 0.0f)
            {
                phong_1 = (dot(ani_b_1, ani_b_1)) > 9.99999993922529029e-09f;
            }
            else
            {
                phong_1 = false;
            }
            use_aniso_1 = phong_1;
            main_texture_2 = ani_t_1;
            ambient_material_3 = ani_b_1;
        }
        else
        {
            use_aniso_1 = false;
            main_texture_2 = _S620;
            ambient_material_3 = _S620;
        }
    }
    else
    {
        use_aniso_1 = false;
        shininess_3 = anisotropy_2;
        main_texture_2 = _S620;
        ambient_material_3 = _S620;
    }
    var specular_to_linear_1 : vec3<f32> = specular_color_texel_1.xyz;
    var sheen_to_linear_1 : vec3<f32> = sheen_color_texel_1.xyz;
    var translucency_to_linear_1 : vec3<f32> = translucency_color_texel_1.xyz;
    if(draw_linear_2)
    {
        var _S647 : vec3<f32> = srgb_to_linear_0(sheen_to_linear_1);
        var _S648 : vec3<f32> = srgb_to_linear_0(translucency_to_linear_1);
        untextured_1 = srgb_to_linear_0(specular_to_linear_1);
        specular_texel_colour_2 = _S647;
        lit_4 = _S648;
    }
    else
    {
        untextured_1 = specular_to_linear_1;
        specular_texel_colour_2 = sheen_to_linear_1;
        lit_4 = translucency_to_linear_1;
    }
    var specular_weight_1 : f32 = mapping_0.specular_0.w * specular_texel_1.w;
    var specular_colour_1 : vec3<f32> = mapping_0.specular_0.xyz * untextured_1;
    var sheen_colour_1 : vec3<f32>;
    if(omitted_0(u32(128)))
    {
        sheen_colour_1 = _S620;
    }
    else
    {
        sheen_colour_1 = mapping_0.sheen_0.xyz * specular_texel_colour_2;
    }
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
    var diel_f0_1 : vec3<f32> = min(normal_texel_1, _S619);
    var f0_5 : vec3<f32> = mix(diel_f0_1, albedo_7, vec3<f32>(metallic_5));
    var f90_2 : f32 = mix(specular_weight_1, 1.0f, metallic_5);
    var iridescence_2 : f32;
    if(omitted_0(u32(512)))
    {
        iridescence_2 = 0.0f;
    }
    else
    {
        iridescence_2 = mapping_0.iridescence_0.x * iridescence_texel_1.x;
    }
    var f0_6 : vec3<f32>;
    var coat_2 : f32;
    if(iridescence_2 > 0.0f)
    {
        var _S649 : f32 = mapping_0.iridescence_0.w;
        if((ext_layer_0(u32(1))) >= i32(0))
        {
            coat_2 = mix(mapping_0.iridescence_0.z, mapping_0.iridescence_0.w, iridescence_thickness_texel_1.y);
        }
        else
        {
            coat_2 = _S649;
        }
        f0_6 = mix(f0_5, clamp(schlick_to_f0_0(eval_iridescence_0(1.0f, mapping_0.iridescence_0.y, _S636, coat_2, f0_5), _S636), _S620, _S619), vec3<f32>(iridescence_2));
    }
    else
    {
        f0_6 = f0_5;
    }
    var _S650 : bool = omitted_0(u32(64));
    if(_S650)
    {
        coat_2 = 0.0f;
    }
    else
    {
        coat_2 = mapping_0.coat_0.x * clearcoat_texel_1.x;
    }
    var _S651 : f32 = mapping_0.coat_0.y * clearcoat_roughness_texel_1.y;
    var _S652 : WetSurface_0 = wet_3;
    var coat_roughness_1 : f32;
    var nc_dot_v_1 : f32;
    if((wet_3.film_0) > coat_2)
    {
        var _S653 : f32 = max(dot(wet_film_normal_1, v_3), 0.00009999999747379f);
        coat_2 = _S652.film_0;
        coat_roughness_1 = wet_3.film_roughness_0;
        n_coat_1 = wet_film_normal_1;
        nc_dot_v_1 = _S653;
    }
    else
    {
        coat_roughness_1 = _S651;
        nc_dot_v_1 = _S637;
    }
    var retro_1 : f32;
    if(_S650)
    {
        retro_1 = 0.0f;
    }
    else
    {
        retro_1 = mapping_0.coat_0.w * retroreflection_texel_1.x;
    }
    var _S654 : bool = omitted_0(u32(1024));
    var translucency_2 : f32;
    if(_S654)
    {
        translucency_2 = 0.0f;
    }
    else
    {
        translucency_2 = mapping_0.translucency_0.w * translucency_texel_1.w;
    }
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
    var volume_scatter_1 : bool;
    if(!_S654)
    {
        volume_scatter_1 = ((flags_5 & (u32(256)))) != u32(0);
    }
    else
    {
        volume_scatter_1 = false;
    }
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
        var _S655 : vec3<f32> = _S619 - single_scatter_3;
        if((mapping_0.attenuation_0.w) > 0.0f)
        {
            back_share_1 = exp((vec3<f32>(0) - ((vec3<f32>(0) - (log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(0.00009999999747379f), _S619)))) / vec3<f32>(mapping_0.attenuation_0.w))) * vec3<f32>((mapping_0.glass_0.z * thickness_texel_1.y * mean_scale_0(mat4x4<f32>(instances_0[_S601].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S601].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S601].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S601].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S601].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S601].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S601].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S601].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S601].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S601].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S601].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S601].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S601].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S601].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S601].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S601].model_view_0.data_2[i32(3)][i32(3)])))));
        }
        else
        {
            back_share_1 = _S619;
        }
        var _S656 : vec3<f32> = back_share_1;
        back_share_1 = _S655;
        single_scatter_2 = single_scatter_3;
        volume_attenuation_1 = _S656;
    }
    else
    {
        back_share_1 = _S619;
        single_scatter_2 = _S620;
        volume_attenuation_1 = _S619;
    }
    var walk_4 : LightWalk_0 = walk_lights_0(_S599.clip_0.xy);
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
    var diffuse_sum_3 : vec3<f32> = _S620;
    var scatter_light_3 : vec3<f32> = _S620;
    var sheen_sum_3 : vec3<f32> = _S620;
    var specular_sum_1 : vec3<f32> = _S620;
    k_7 = u32(0);
    for(;;)
    {
        if(k_7 < count_6)
        {
        }
        else
        {
            break;
        }
        var slot_7 : LightSlot_0 = light_slot_0(walk_4, k_7, count_6);
        if(!slot_7.valid_0)
        {
            k_7 = k_7 + u32(1);
            continue;
        }
        var light_12 : Light_0 = view_light_0(slot_7.index_14);
        if(i32(light_12.kind_0.x + 0.5f) == i32(0))
        {
            phong_1 = true;
        }
        else
        {
            phong_1 = scoped_out_0(lights_off_3, slot_7.index_14);
        }
        if(phong_1)
        {
            k_7 = k_7 + u32(1);
            continue;
        }
        var l_5 : vec3<f32>;
        var attenuation_12 : f32 = light_attenuation_1(light_12, _S599.eye_0, &(l_5));
        var _S657 : f32 = max(dot(n_6, l_5), 0.0f);
        if(attenuation_12 <= 0.0f)
        {
            k_7 = k_7 + u32(1);
            continue;
        }
        if(shadows_wanted_0())
        {
            if(_S657 > 0.0f)
            {
                layered_1 = true;
            }
            else
            {
                layered_1 = translucency_2 > 0.0f;
            }
        }
        else
        {
            layered_1 = false;
        }
        if(layered_1)
        {
            shadow_2 = shadow_factor_0(slot_7.index_14, _S599.eye_0, reflect_n_1, false);
        }
        else
        {
            shadow_2 = 1.0f;
        }
        var radiance_base_1 : vec3<f32> = light_12.color_0.xyz * vec3<f32>(light_12.kind_0.y) * vec3<f32>(attenuation_12) * vec3<f32>(shadow_2) * vec3<f32>(slot_7.share_2);
        if(translucency_2 > 0.0f)
        {
            var _S658 : vec3<f32> = vec3<f32>(0.31830987334251404f);
            var _S659 : vec3<f32> = vec3<f32>(max(dot((vec3<f32>(0) - (n_6)), l_5), 0.0f));
            var _S660 : vec3<f32> = vec3<f32>(slot_7.diffuse_share_0);
            var _S661 : vec3<f32> = diffuse_sum_3 + transmit_1 * vec3<f32>(translucency_2) * _S658 * _S659 * radiance_base_1 * back_share_1 * _S660;
            if(_S602)
            {
                diffuse_sum_2 = scatter_light_3 + _S660 * translucency_tint_1 * _S658 * radiance_base_1 * single_scatter_2 * (vec3<f32>(_S657) + _S659 * volume_attenuation_1 * (_S619 - single_scatter_2)) * vec3<f32>(translucency_2) * (_S619 - f_schlick_0(max(dot(normalize(l_5 + v_3), v_3), 0.0f), diel_f0_1, f90_2));
            }
            else
            {
                diffuse_sum_2 = scatter_light_3;
            }
            var _S662 : vec3<f32> = diffuse_sum_2;
            diffuse_sum_2 = _S661;
            scatter_light_2 = _S662;
        }
        else
        {
            diffuse_sum_2 = diffuse_sum_3;
            scatter_light_2 = scatter_light_3;
        }
        if(_S657 <= 0.0f)
        {
            diffuse_sum_3 = diffuse_sum_2;
            scatter_light_3 = scatter_light_2;
            k_7 = k_7 + u32(1);
            continue;
        }
        var h_6 : vec3<f32> = normalize(l_5 + v_3);
        var _S663 : f32 = max(dot(n_6, h_6), 0.0f);
        var _S664 : f32 = max(dot(h_6, v_3), 0.0f);
        var ab_3 : f32;
        if(use_aniso_1)
        {
            var _S665 : f32 = max(_S641 * (1.0f + shininess_3), 0.00000999999974738f);
            var _S666 : f32 = max(_S641 * (1.0f - shininess_3), 0.00000999999974738f);
            var _S667 : f32 = v_ggx_anisotropic_0(_S657, _S636, dot(main_texture_2, v_3), dot(ambient_material_3, v_3), dot(main_texture_2, l_5), dot(ambient_material_3, l_5), _S665, _S666);
            d_9 = d_ggx_anisotropic_0(_S663, dot(main_texture_2, h_6), dot(ambient_material_3, h_6), _S665, _S666);
            vis_1 = _S667;
            at_23 = _S665;
            ab_3 = _S666;
        }
        else
        {
            var _S668 : f32 = v_smith_ggx_correlated_0(_S636, _S657, _S641);
            d_9 = d_ggx_0(_S663, _S641);
            vis_1 = _S668;
            at_23 = 0.0f;
            ab_3 = 0.0f;
        }
        var f_6 : vec3<f32> = f_schlick_0(_S664, f0_6, f90_2);
        var spec_5 : vec3<f32> = vec3<f32>((d_9 * vis_1)) * f_6;
        var _S669 : vec3<f32> = vec3<f32>((1.0f - metallic_5));
        var kd_3 : vec3<f32> = (_S619 - f_6) * _S669;
        if(retro_1 > 0.0f)
        {
            var vr_1 : vec3<f32> = reflect((vec3<f32>(0) - (v_3)), n_6);
            var hr_1 : vec3<f32> = normalize(l_5 + vr_1);
            var dr_1 : f32;
            if(use_aniso_1)
            {
                dr_1 = d_ggx_anisotropic_0(max(dot(n_6, hr_1), 0.0f), dot(main_texture_2, hr_1), dot(ambient_material_3, hr_1), at_23, ab_3);
            }
            else
            {
                dr_1 = d_ggx_0(max(dot(n_6, hr_1), 0.0f), _S641);
            }
            var fr_1 : vec3<f32> = f_schlick_0(max(dot(vr_1, hr_1), 0.0f), f0_6, f90_2);
            var _S670 : vec3<f32> = vec3<f32>(retro_1);
            var _S671 : vec3<f32> = mix(spec_5, vec3<f32>((dr_1 * vis_1)) * fr_1, _S670);
            kd_2 = mix(kd_3, (_S619 - fr_1) * _S669, _S670);
            spec_3 = _S671;
        }
        else
        {
            kd_2 = kd_3;
            spec_3 = spec_5;
        }
        var diffuse_7 : vec3<f32> = kd_2 * albedo_7 * vec3<f32>(0.31830987334251404f) * vec3<f32>((1.0f - translucency_2)) * vec3<f32>(slot_7.diffuse_share_0);
        if((any((sheen_colour_1 != _S620))))
        {
            var sr_2 : f32 = clamp(sheen_roughness_3, 0.0f, 1.0f);
            sheen_sum_2 = sheen_sum_3 + sheen_colour_1 * vec3<f32>(d_charlie_0(sr_2, _S663)) * vec3<f32>(v_sheen_0(_S657, _S636, sr_2)) * radiance_base_1 * vec3<f32>(_S657);
        }
        else
        {
            sheen_sum_2 = sheen_sum_3;
        }
        if(coat_2 > 0.0f)
        {
            var cc_r_1 : f32 = clamp(coat_roughness_1, 0.03999999910593033f, 1.0f);
            var cc_alpha_1 : f32 = cc_r_1 * cc_r_1;
            var _S672 : f32 = max(dot(n_coat_1, l_5), 0.0f);
            var cc_f_1 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - _S664, 0.0f, 1.0f), 5.0f);
            var _S673 : vec3<f32> = vec3<f32>((1.0f - coat_2 * cc_f_1));
            var _S674 : vec3<f32> = spec_3 * _S673 + vec3<f32>((d_ggx_0(max(dot(n_coat_1, h_6), 0.0f), cc_alpha_1) * v_smith_ggx_correlated_0(nc_dot_v_1, _S672, cc_alpha_1) * cc_f_1 * _S672 * coat_2 / max(_S657, 0.00009999999747379f)));
            diffuse_5 = diffuse_7 * _S673;
            spec_4 = _S674;
        }
        else
        {
            diffuse_5 = diffuse_7;
            spec_4 = spec_3;
        }
        var radiance_1 : vec3<f32> = radiance_base_1 * vec3<f32>(_S657);
        var _S675 : vec3<f32> = specular_sum_1 + spec_4 * radiance_1;
        diffuse_sum_3 = diffuse_sum_2 + diffuse_5 * radiance_1;
        scatter_light_3 = scatter_light_2;
        sheen_sum_3 = sheen_sum_2;
        specular_sum_1 = _S675;
        k_7 = k_7 + u32(1);
    }
    if(use_aniso_1)
    {
        var ani_tangent_1 : vec3<f32> = cross(ambient_material_3, v_3);
        if((dot(ani_tangent_1, ani_tangent_1)) > 9.99999993922529029e-09f)
        {
            reflect_n_1 = normalize(mix(normalize(cross(ani_tangent_1, ambient_material_3)), n_6, vec3<f32>((1.0f - shininess_3 * (1.0f - roughness_5)))));
        }
        else
        {
            reflect_n_1 = n_6;
        }
    }
    else
    {
        reflect_n_1 = n_6;
    }
    var n_world_1 : vec3<f32> = to_world_0(n_6);
    var _S676 : vec3<f32> = (vec3<f32>(0) - (v_3));
    var _S677 : vec3<f32> = reflect(_S676, reflect_n_1);
    var r_world_1 : vec3<f32> = to_world_0(_S677);
    var _S678 : vec3<f32> = vec3<f32>((1.0f - metallic_5));
    var ambient_3 : vec3<f32> = env_irradiance_0(n_world_1) * albedo_7 * _S678 * vec3<f32>(occlusion_1);
    var _S679 : bool = translucency_2 > 0.0f;
    if(_S679)
    {
        diffuse_sum_2 = env_irradiance_0((vec3<f32>(0) - (n_world_1)));
    }
    else
    {
        diffuse_sum_2 = _S620;
    }
    var fill_2 : f32 = frame_0.ibl_0.z;
    if((ibl_mode_0()) > 0.5f)
    {
        if((ibl_mode_0()) > 1.5f)
        {
            ab_table_1 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S636, roughness_5)), (0.0f))).xy;
        }
        else
        {
            ab_table_1 = env_brdf_approx_0(_S636, roughness_5);
        }
        var _S680 : vec3<f32> = vec3<f32>(mix(fill_2, 1.0f, metallic_5));
        var ibl_weight_1 : vec3<f32> = f0_6 * vec3<f32>(ab_table_1.x) + vec3<f32>((f90_2 * ab_table_1.y));
        var reflection_1 : vec3<f32> = planar_reflected_0(_S599.eye_0, env_radiance_0(r_world_1, roughness_5) * _S680, n_6, roughness_5) * ibl_weight_1 * vec3<f32>(occlusion_1);
        if(retro_1 > 0.0f)
        {
            scatter_light_2 = mix(reflection_1, env_radiance_0(to_world_0(reflect(_S677, reflect_n_1)), roughness_5) * _S680 * ibl_weight_1 * vec3<f32>(occlusion_1), vec3<f32>(retro_1));
        }
        else
        {
            scatter_light_2 = reflection_1;
        }
        kd_2 = ibl_weight_1;
    }
    else
    {
        scatter_light_2 = _S620;
        kd_2 = _S620;
    }
    if(GBUFFER_ONLY_0 == u32(2))
    {
        phong_1 = true;
    }
    else
    {
        phong_1 = TRACED_TERMS_0 != u32(0);
    }
    if(phong_1)
    {
        phong_1 = (ibl_mode_0()) <= 0.5f;
    }
    else
    {
        phong_1 = false;
    }
    if(phong_1)
    {
        var traced_ab_1 : vec2<f32> = env_brdf_approx_0(_S636, roughness_5);
        kd_2 = f0_6 * vec3<f32>(traced_ab_1.x) + vec3<f32>((f90_2 * traced_ab_1.y));
    }
    if(_S622)
    {
        var baked_ab_1 : vec2<f32> = env_brdf_approx_0(_S636, roughness_5);
        var _S681 : vec3<f32> = scatter_light_2 + baked_1 * (f0_6 * vec3<f32>(baked_ab_1.x) + vec3<f32>((f90_2 * baked_ab_1.y))) * vec3<f32>(occlusion_1);
        var _S682 : vec3<f32> = diffuse_sum_2 + baked_1;
        spec_3 = ambient_3 + baked_1 * albedo_7 * _S678 * vec3<f32>(occlusion_1);
        scatter_light_2 = _S681;
        diffuse_sum_2 = _S682;
    }
    else
    {
        spec_3 = ambient_3;
    }
    if((_S612.flags_1.w) > 0.5f)
    {
        phong_1 = _S621 == u32(0);
    }
    else
    {
        phong_1 = false;
    }
    if(phong_1)
    {
        var grid_light_1 : vec3<f32> = state_5.grid_ambient_0.xyz + state_5.grid_directional_0.xyz * vec3<f32>(max(dot(n_world_1, state_5.grid_direction_0.xyz), 0.0f));
        var grid_ab_1 : vec2<f32> = env_brdf_approx_0(_S636, roughness_5);
        var _S683 : vec3<f32> = scatter_light_2 + grid_light_1 * (f0_6 * vec3<f32>(grid_ab_1.x) + vec3<f32>((f90_2 * grid_ab_1.y))) * vec3<f32>(occlusion_1);
        var _S684 : vec3<f32> = diffuse_sum_2 + grid_light_1;
        spec_3 = spec_3 + grid_light_1 * albedo_7 * _S678 * vec3<f32>(occlusion_1);
        diffuse_sum_2 = _S684;
        scatter_light_2 = _S683;
    }
    var ambient_passed_1 : f32 = 1.0f - translucency_2;
    if(_S679)
    {
        var _S685 : vec3<f32> = spec_3 * vec3<f32>(ambient_passed_1) + transmit_1 * vec3<f32>(translucency_2) * _S678 * vec3<f32>(occlusion_1) * diffuse_sum_2 * back_share_1;
        if(_S602)
        {
            var scatter_table_1 : vec2<f32> = env_brdf_approx_0(_S636, roughness_5);
            scatter_light_3 = scatter_light_3 + translucency_tint_1 * vec3<f32>(translucency_2) * single_scatter_2 * (env_irradiance_0(n_world_1) + diffuse_sum_2 * volume_attenuation_1 * (_S619 - single_scatter_2)) * (_S619 - (diel_f0_1 * vec3<f32>(scatter_table_1.x) + vec3<f32>((f90_2 * scatter_table_1.y))));
        }
        sheen_sum_2 = _S685;
    }
    else
    {
        sheen_sum_2 = spec_3;
    }
    if(_S602)
    {
        return vec4<f32>(scatter_light_3, - _S599.eye_0.z);
    }
    if(coat_2 > 0.0f)
    {
        var coat_direction_1 : vec3<f32> = to_world_0(reflect(_S676, n_coat_1));
        if((ibl_mode_0()) > 0.5f)
        {
            diffuse_5 = env_radiance_0(coat_direction_1, coat_roughness_1);
        }
        else
        {
            diffuse_5 = mix(env_color_0(coat_direction_1), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((coat_roughness_1 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
        }
        var coat_f_1 : f32 = 0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_1, 0.0f, 1.0f), 5.0f);
        var coat_attenuation_1 : f32 = 1.0f - coat_2 * coat_f_1;
        var _S686 : vec3<f32> = vec3<f32>(coat_attenuation_1);
        var _S687 : vec3<f32> = sheen_sum_2 * _S686;
        var _S688 : f32 = ambient_passed_1 * coat_attenuation_1;
        var _S689 : vec3<f32> = scatter_light_2 * _S686 + diffuse_5 * vec3<f32>(coat_f_1) * vec3<f32>(coat_2);
        var _S690 : vec3<f32> = kd_2 * _S686;
        var base_share_1 : f32 = dot(_S690, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f));
        var coat_share_1 : f32 = coat_f_1 * coat_2;
        if((ibl_mode_0()) > 0.5f)
        {
            phong_1 = true;
        }
        else
        {
            phong_1 = GBUFFER_ONLY_0 == u32(2);
        }
        if(phong_1)
        {
            phong_1 = true;
        }
        else
        {
            phong_1 = TRACED_TERMS_0 != u32(0);
        }
        if(phong_1)
        {
            var coat_weight_1 : f32 = coat_share_1 / max(coat_share_1 + base_share_1, 0.00009999999747379f);
            var _S691 : f32 = mix(roughness_5, clamp(coat_roughness_1, 0.03999999910593033f, 1.0f), coat_weight_1);
            var _S692 : vec3<f32> = _S690 + vec3<f32>(coat_share_1);
            spec_4 = normalize(mix(n_6, n_coat_1, vec3<f32>(coat_weight_1)));
            shadow_2 = _S691;
            kd_2 = _S692;
        }
        else
        {
            spec_4 = n_6;
            shadow_2 = roughness_5;
        }
        var _S693 : f32 = shadow_2;
        shadow_2 = _S688;
        d_9 = _S693;
        sheen_sum_2 = _S687;
        scatter_light_2 = _S689;
    }
    else
    {
        shadow_2 = ambient_passed_1;
        spec_4 = n_6;
        d_9 = roughness_5;
    }
    g_colour_0 = albedo_7 * _S678 * vec3<f32>(occlusion_1) * vec3<f32>(shadow_2);
    g_normal_0 = encode_normal_octahedral_0(spec_4);
    if(mirror_slot_0 > u32(0))
    {
        footprint_3 = 5.0f;
    }
    else
    {
        footprint_3 = 1.0f;
    }
    const _S694 : vec3<f32> = vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.07220000028610229f);
    g_surface_0 = vec4<f32>(d_9, metallic_5, footprint_3 / 255.0f, clamp(dot(albedo_7, _S694), 0.0f, 1.0f));
    var front_light_1 : vec3<f32> = spec_3 * vec3<f32>(shadow_2);
    var front_level_1 : f32 = dot(front_light_1, _S694);
    var _S695 : vec3<f32> = sheen_sum_2 - front_light_1;
    var _S696 : f32 = max(dot(_S695, _S694), 0.0f);
    if(front_level_1 > 9.99999993922529029e-09f)
    {
        vis_1 = min(_S696 / front_level_1, 2.0f);
    }
    else
    {
        vis_1 = 0.0f;
    }
    if(_S696 > 0.0f)
    {
        diffuse_5 = _S695 * vec3<f32>((vis_1 * front_level_1 / _S696));
    }
    else
    {
        diffuse_5 = _S620;
    }
    var _S697 : vec3<f32> = vec3<f32>(exposure_1);
    g_diffuse_0 = (front_light_1 + diffuse_5) * _S697;
    g_diffuse_share_0 = 1.0f + vis_1;
    g_specular_0 = scatter_light_2 * _S697;
    g_weight_0 = kd_2;
    var diffuse_term_2 : vec3<f32> = sheen_sum_2 + diffuse_sum_3;
    var specular_term_2 : vec3<f32> = scatter_light_2 + specular_sum_1;
    var diffuse_term_3 : vec3<f32>;
    var specular_term_3 : vec3<f32>;
    if((any((sheen_colour_1 != _S620))))
    {
        var sr_3 : f32 = clamp(sheen_roughness_3, 0.0f, 1.0f);
        if((ibl_mode_0()) > 1.5f)
        {
            at_23 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S636, sr_3)), (0.0f))).z;
        }
        else
        {
            at_23 = mix(0.03999999910593033f, 0.72000002861022949f, sr_3) * (1.0f - 0.40000000596046448f * _S636);
        }
        var _S698 : vec3<f32> = vec3<f32>((1.0f - max(max(sheen_colour_1.x, sheen_colour_1.y), sheen_colour_1.z) * at_23));
        var _S699 : vec3<f32> = specular_term_2 * _S698 + sheen_sum_3 + sheen_colour_1 * env_radiance_0(to_world_0(reflect(_S676, n_6)), sr_3) * vec3<f32>(at_23) * vec3<f32>(occlusion_1);
        diffuse_term_3 = diffuse_term_2 * _S698;
        specular_term_3 = _S699;
    }
    else
    {
        diffuse_term_3 = diffuse_term_2;
        specular_term_3 = specular_term_2;
    }
    if(omitted_0(u32(2048)))
    {
        at_23 = 0.0f;
    }
    else
    {
        at_23 = mapping_0.glass_0.x * transmission_texel_1.x;
    }
    if(at_23 > 0.0f)
    {
        diffuse_term_3 = mix(diffuse_term_3, transmitted_light_1(n_6, v_3, _S599.eye_0, albedo_7, roughness_5, f0_6, f90_2, _S636, thickness_texel_1.y, _S601), vec3<f32>(at_23));
    }
    var emitted_2 : vec3<f32> = instances_0[_S601].emissive_0.xyz * glow_2;
    if(baked_light_1)
    {
        phong_1 = _S625;
    }
    else
    {
        phong_1 = false;
    }
    var emitted_3 : vec3<f32>;
    if(phong_1)
    {
        emitted_3 = emitted_2 + albedo_7 * _S599.color_5.xyz;
    }
    else
    {
        emitted_3 = emitted_2;
    }
    var color_50 : vec3<f32> = diffuse_term_3 + specular_term_3 + emitted_3;
    if(volume_scatter_1)
    {
        color_48 = color_50 + subsurface_light_0(multiscatter_5, translucency_tint_1 * multiscatter_5 / max(single_scatter_2, vec3<f32>(0.00100000004749745f)), _S599.eye_0, mapping_0.scatter_0.w) * _S678 * vec3<f32>((1.0f - coat_2 * (0.03999999910593033f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_1, 0.0f, 1.0f), 5.0f)))) * vec3<f32>((1.0f - iridescence_2)) * vec3<f32>((1.0f - mapping_0.glass_0.x * transmission_texel_1.x));
    }
    else
    {
        color_48 = color_50;
    }
    return vec4<f32>(finish_0(color_48 * _S697, true, eye_distance_3, draw_linear_2), alpha_7);
}

@fragment
fn fragment_instanced( _S700 : pixelInput_7, @builtin(front_facing) front_1 : bool, @invariant @builtin(position) clip_21 : vec4<f32>) -> pixelOutput_7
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
    var _S701 : array<f32, i32(4)>;
    _S2(&(_S701));
    zone_share_0 = _S701;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S702 : VertexOutput_0 = VertexOutput_0( clip_21, _S700.eye_17, _S700.normal_42, _S700.uv_35, _S700.color_47, _S700.tangent_18, _S700.uv1_18, _S700.instance_23, _S700.uv3_16, _S700.local_11, _S700.fog_depth_16, _S700.surface_5, _S700.previous_3 );
    var _S703 : vec4<f32> = shade_1(_S702, front_1, _S700.instance_23, false);
    var _S704 : pixelOutput_7 = pixelOutput_7( _S703 );
    return _S704;
}

struct pixelOutput_8
{
    @location(0) output_17 : vec4<f32>,
};

struct pixelInput_8
{
    @location(0) eye_18 : vec3<f32>,
    @location(1) normal_43 : vec3<f32>,
    @location(2) uv_36 : vec2<f32>,
    @location(3) color_51 : vec4<f32>,
    @location(4) tangent_19 : vec4<f32>,
    @location(5) uv1_19 : vec2<f32>,
    @interpolate(flat) @location(6) instance_24 : u32,
    @location(7) uv3_17 : vec4<f32>,
    @location(8) local_12 : vec3<f32>,
    @location(9) fog_depth_17 : f32,
    @location(10) surface_6 : vec2<f32>,
    @location(11) previous_4 : vec4<f32>,
};

@fragment
fn fragment_scatter( _S705 : pixelInput_8, @builtin(front_facing) front_2 : bool, @invariant @builtin(position) clip_22 : vec4<f32>) -> pixelOutput_8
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
    var _S706 : array<f32, i32(4)>;
    _S2(&(_S706));
    zone_share_0 = _S706;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S707 : VertexOutput_0 = VertexOutput_0( clip_22, _S705.eye_18, _S705.normal_43, _S705.uv_36, _S705.color_51, _S705.tangent_19, _S705.uv1_19, _S705.instance_24, _S705.uv3_17, _S705.local_12, _S705.fog_depth_17, _S705.surface_6, _S705.previous_4 );
    var _S708 : vec4<f32> = shade_0(_S707, front_2, true);
    var _S709 : pixelOutput_8 = pixelOutput_8( _S708 );
    return _S709;
}

struct pixelOutput_9
{
    @location(0) output_18 : vec4<f32>,
};

struct pixelInput_9
{
    @location(0) eye_19 : vec3<f32>,
    @location(1) normal_44 : vec3<f32>,
    @location(2) uv_37 : vec2<f32>,
    @location(3) color_52 : vec4<f32>,
    @location(4) tangent_20 : vec4<f32>,
    @location(5) uv1_20 : vec2<f32>,
    @interpolate(flat) @location(6) instance_25 : u32,
    @location(7) uv3_18 : vec4<f32>,
    @location(8) local_13 : vec3<f32>,
    @location(9) fog_depth_18 : f32,
    @location(10) surface_7 : vec2<f32>,
    @location(11) previous_5 : vec4<f32>,
};

@fragment
fn fragment_instanced_scatter( _S710 : pixelInput_9, @builtin(front_facing) front_3 : bool, @invariant @builtin(position) clip_23 : vec4<f32>) -> pixelOutput_9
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
    var _S711 : array<f32, i32(4)>;
    _S2(&(_S711));
    zone_share_0 = _S711;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S712 : VertexOutput_0 = VertexOutput_0( clip_23, _S710.eye_19, _S710.normal_44, _S710.uv_37, _S710.color_52, _S710.tangent_20, _S710.uv1_20, _S710.instance_25, _S710.uv3_18, _S710.local_13, _S710.fog_depth_18, _S710.surface_7, _S710.previous_5 );
    var _S713 : vec4<f32> = shade_1(_S712, front_3, _S710.instance_25, true);
    var _S714 : pixelOutput_9 = pixelOutput_9( _S713 );
    return _S714;
}

struct LitGBufferOutput_0
{
    @location(0) colour_0 : vec4<f32>,
    @location(1) g_colour_1 : vec4<f32>,
    @location(2) normal_45 : vec4<f32>,
    @location(3) surface_8 : vec4<f32>,
    @location(4) diffuse_8 : vec4<f32>,
    @location(5) specular_1 : vec4<f32>,
    @location(6) weight_1 : vec4<f32>,
};

fn lit_gbuffer_output_0( shaded_0 : vec4<f32>) -> LitGBufferOutput_0
{
    var result_18 : LitGBufferOutput_0;
    result_18.colour_0 = shaded_0;
    result_18.g_colour_1 = vec4<f32>(g_colour_0, 1.0f);
    result_18.normal_45 = vec4<f32>(g_normal_0, 0.0f, 1.0f);
    result_18.surface_8 = g_surface_0;
    result_18.diffuse_8 = vec4<f32>(g_diffuse_0, g_diffuse_share_0);
    result_18.specular_1 = vec4<f32>(g_specular_0, 1.0f);
    result_18.weight_1 = vec4<f32>(g_weight_0, 1.0f);
    return result_18;
}

struct pixelInput_10
{
    @location(0) eye_20 : vec3<f32>,
    @location(1) normal_46 : vec3<f32>,
    @location(2) uv_38 : vec2<f32>,
    @location(3) color_53 : vec4<f32>,
    @location(4) tangent_21 : vec4<f32>,
    @location(5) uv1_21 : vec2<f32>,
    @interpolate(flat) @location(6) instance_26 : u32,
    @location(7) uv3_19 : vec4<f32>,
    @location(8) local_14 : vec3<f32>,
    @location(9) fog_depth_19 : f32,
    @location(10) surface_9 : vec2<f32>,
    @location(11) previous_6 : vec4<f32>,
};

@fragment
fn fragment_lit_gbuffer( _S715 : pixelInput_10, @builtin(front_facing) front_4 : bool, @invariant @builtin(position) clip_24 : vec4<f32>) -> LitGBufferOutput_0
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
    var _S716 : array<f32, i32(4)>;
    _S2(&(_S716));
    zone_share_0 = _S716;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S717 : VertexOutput_0 = VertexOutput_0( clip_24, _S715.eye_20, _S715.normal_46, _S715.uv_38, _S715.color_53, _S715.tangent_21, _S715.uv1_21, _S715.instance_26, _S715.uv3_19, _S715.local_14, _S715.fog_depth_19, _S715.surface_9, _S715.previous_6 );
    var _S718 : vec4<f32> = shade_0(_S717, front_4, false);
    return lit_gbuffer_output_0(_S718);
}

struct pixelInput_11
{
    @location(0) eye_21 : vec3<f32>,
    @location(1) normal_47 : vec3<f32>,
    @location(2) uv_39 : vec2<f32>,
    @location(3) color_54 : vec4<f32>,
    @location(4) tangent_22 : vec4<f32>,
    @location(5) uv1_22 : vec2<f32>,
    @interpolate(flat) @location(6) instance_27 : u32,
    @location(7) uv3_20 : vec4<f32>,
    @location(8) local_15 : vec3<f32>,
    @location(9) fog_depth_20 : f32,
    @location(10) surface_10 : vec2<f32>,
    @location(11) previous_7 : vec4<f32>,
};

@fragment
fn fragment_instanced_lit_gbuffer( _S719 : pixelInput_11, @builtin(front_facing) front_5 : bool, @invariant @builtin(position) clip_25 : vec4<f32>) -> LitGBufferOutput_0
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
    var _S720 : array<f32, i32(4)>;
    _S2(&(_S720));
    zone_share_0 = _S720;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S721 : VertexOutput_0 = VertexOutput_0( clip_25, _S719.eye_21, _S719.normal_47, _S719.uv_39, _S719.color_54, _S719.tangent_22, _S719.uv1_22, _S719.instance_27, _S719.uv3_20, _S719.local_15, _S719.fog_depth_20, _S719.surface_10, _S719.previous_7 );
    var _S722 : vec4<f32> = shade_1(_S721, front_5, _S719.instance_27, false);
    return lit_gbuffer_output_0(_S722);
}

struct pixelInput_12
{
    @location(0) eye_22 : vec3<f32>,
    @location(1) normal_48 : vec3<f32>,
    @location(2) uv_40 : vec2<f32>,
    @location(3) color_55 : vec4<f32>,
    @location(4) tangent_23 : vec4<f32>,
    @location(5) uv1_23 : vec2<f32>,
    @interpolate(flat) @location(6) instance_28 : u32,
    @location(7) uv3_21 : vec4<f32>,
    @location(8) local_16 : vec3<f32>,
    @location(9) fog_depth_21 : f32,
    @location(10) surface_11 : vec2<f32>,
    @location(11) previous_8 : vec4<f32>,
};

@fragment
fn fragment_depth_cutout( _S723 : pixelInput_12, @builtin(front_facing) front_6 : bool, @invariant @builtin(position) clip_26 : vec4<f32>)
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
    var _S724 : array<f32, i32(4)>;
    _S2(&(_S724));
    zone_share_0 = _S724;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S725 : VertexOutput_0 = VertexOutput_0( clip_26, _S723.eye_22, _S723.normal_48, _S723.uv_40, _S723.color_55, _S723.tangent_23, _S723.uv1_23, _S723.instance_28, _S723.uv3_21, _S723.local_16, _S723.fog_depth_21, _S723.surface_11, _S723.previous_8 );
    var _S726 : vec4<f32> = shade_0(_S725, front_6, false);
    return;
}

struct pixelInput_13
{
    @location(0) eye_23 : vec3<f32>,
    @location(1) normal_49 : vec3<f32>,
    @location(2) uv_41 : vec2<f32>,
    @location(3) color_56 : vec4<f32>,
    @location(4) tangent_24 : vec4<f32>,
    @location(5) uv1_24 : vec2<f32>,
    @interpolate(flat) @location(6) instance_29 : u32,
    @location(7) uv3_22 : vec4<f32>,
    @location(8) local_17 : vec3<f32>,
    @location(9) fog_depth_22 : f32,
    @location(10) surface_12 : vec2<f32>,
    @location(11) previous_9 : vec4<f32>,
};

@fragment
fn fragment_instanced_depth_cutout( _S727 : pixelInput_13, @builtin(front_facing) front_7 : bool, @invariant @builtin(position) clip_27 : vec4<f32>)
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
    var _S728 : array<f32, i32(4)>;
    _S2(&(_S728));
    zone_share_0 = _S728;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S729 : VertexOutput_0 = VertexOutput_0( clip_27, _S727.eye_23, _S727.normal_49, _S727.uv_41, _S727.color_56, _S727.tangent_24, _S727.uv1_24, _S727.instance_29, _S727.uv3_22, _S727.local_17, _S727.fog_depth_22, _S727.surface_12, _S727.previous_9 );
    var _S730 : vec4<f32> = shade_1(_S729, front_7, _S727.instance_29, false);
    return;
}

struct GBufferOutput_0
{
    @location(0) colour_1 : vec4<f32>,
    @location(1) normal_50 : vec4<f32>,
    @location(2) surface_13 : vec4<f32>,
    @location(3) diffuse_9 : vec4<f32>,
    @location(4) specular_2 : vec4<f32>,
    @location(5) weight_2 : vec4<f32>,
};

fn gbuffer_output_0() -> GBufferOutput_0
{
    var result_19 : GBufferOutput_0;
    result_19.colour_1 = vec4<f32>(g_colour_0, 1.0f);
    result_19.normal_50 = vec4<f32>(g_normal_0, 0.0f, 1.0f);
    result_19.surface_13 = g_surface_0;
    result_19.diffuse_9 = vec4<f32>(g_diffuse_0, g_diffuse_share_0);
    result_19.specular_2 = vec4<f32>(g_specular_0, 1.0f);
    result_19.weight_2 = vec4<f32>(g_weight_0, 1.0f);
    return result_19;
}

struct pixelInput_14
{
    @location(0) eye_24 : vec3<f32>,
    @location(1) normal_51 : vec3<f32>,
    @location(2) uv_42 : vec2<f32>,
    @location(3) color_57 : vec4<f32>,
    @location(4) tangent_25 : vec4<f32>,
    @location(5) uv1_25 : vec2<f32>,
    @interpolate(flat) @location(6) instance_30 : u32,
    @location(7) uv3_23 : vec4<f32>,
    @location(8) local_18 : vec3<f32>,
    @location(9) fog_depth_23 : f32,
    @location(10) surface_14 : vec2<f32>,
    @location(11) previous_10 : vec4<f32>,
};

@fragment
fn fragment_gbuffer( _S731 : pixelInput_14, @builtin(front_facing) front_8 : bool, @invariant @builtin(position) clip_28 : vec4<f32>) -> GBufferOutput_0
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
    var _S732 : array<f32, i32(4)>;
    _S2(&(_S732));
    zone_share_0 = _S732;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S733 : VertexOutput_0 = VertexOutput_0( clip_28, _S731.eye_24, _S731.normal_51, _S731.uv_42, _S731.color_57, _S731.tangent_25, _S731.uv1_25, _S731.instance_30, _S731.uv3_23, _S731.local_18, _S731.fog_depth_23, _S731.surface_14, _S731.previous_10 );
    var _S734 : vec4<f32> = shade_0(_S733, front_8, false);
    return gbuffer_output_0();
}

struct pixelInput_15
{
    @location(0) eye_25 : vec3<f32>,
    @location(1) normal_52 : vec3<f32>,
    @location(2) uv_43 : vec2<f32>,
    @location(3) color_58 : vec4<f32>,
    @location(4) tangent_26 : vec4<f32>,
    @location(5) uv1_26 : vec2<f32>,
    @interpolate(flat) @location(6) instance_31 : u32,
    @location(7) uv3_24 : vec4<f32>,
    @location(8) local_19 : vec3<f32>,
    @location(9) fog_depth_24 : f32,
    @location(10) surface_15 : vec2<f32>,
    @location(11) previous_11 : vec4<f32>,
};

@fragment
fn fragment_instanced_gbuffer( _S735 : pixelInput_15, @builtin(front_facing) front_9 : bool, @invariant @builtin(position) clip_29 : vec4<f32>) -> GBufferOutput_0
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
    var _S736 : array<f32, i32(4)>;
    _S2(&(_S736));
    zone_share_0 = _S736;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S737 : VertexOutput_0 = VertexOutput_0( clip_29, _S735.eye_25, _S735.normal_52, _S735.uv_43, _S735.color_58, _S735.tangent_26, _S735.uv1_26, _S735.instance_31, _S735.uv3_24, _S735.local_19, _S735.fog_depth_24, _S735.surface_15, _S735.previous_11 );
    var _S738 : vec4<f32> = shade_1(_S737, front_9, _S735.instance_31, false);
    return gbuffer_output_0();
}

fn motion_shift_0( input_4 : VertexOutput_0) -> vec4<f32>
{
    var now_0 : vec4<f32> = (((vec4<f32>(input_4.eye_0, 1.0f)) * (mat4x4<f32>(motion_table_0[u32(0)].data_2[i32(0)][i32(0)], motion_table_0[u32(0)].data_2[i32(1)][i32(0)], motion_table_0[u32(0)].data_2[i32(2)][i32(0)], motion_table_0[u32(0)].data_2[i32(3)][i32(0)], motion_table_0[u32(0)].data_2[i32(0)][i32(1)], motion_table_0[u32(0)].data_2[i32(1)][i32(1)], motion_table_0[u32(0)].data_2[i32(2)][i32(1)], motion_table_0[u32(0)].data_2[i32(3)][i32(1)], motion_table_0[u32(0)].data_2[i32(0)][i32(2)], motion_table_0[u32(0)].data_2[i32(1)][i32(2)], motion_table_0[u32(0)].data_2[i32(2)][i32(2)], motion_table_0[u32(0)].data_2[i32(3)][i32(2)], motion_table_0[u32(0)].data_2[i32(0)][i32(3)], motion_table_0[u32(0)].data_2[i32(1)][i32(3)], motion_table_0[u32(0)].data_2[i32(2)][i32(3)], motion_table_0[u32(0)].data_2[i32(3)][i32(3)]))));
    var _S739 : f32 = now_0.w;
    var _S740 : bool;
    if(_S739 <= 0.00009999999747379f)
    {
        _S740 = true;
    }
    else
    {
        _S740 = (input_4.previous_0.w) <= 0.00009999999747379f;
    }
    if(_S740)
    {
        return vec4<f32>(0.0f);
    }
    return vec4<f32>(now_0.xy / vec2<f32>(_S739) - input_4.previous_0.xy / vec2<f32>(input_4.previous_0.w), 0.0f, 1.0f);
}

struct pixelOutput_10
{
    @location(0) output_19 : vec4<f32>,
};

struct pixelInput_16
{
    @location(0) eye_26 : vec3<f32>,
    @location(1) normal_53 : vec3<f32>,
    @location(2) uv_44 : vec2<f32>,
    @location(3) color_59 : vec4<f32>,
    @location(4) tangent_27 : vec4<f32>,
    @location(5) uv1_27 : vec2<f32>,
    @interpolate(flat) @location(6) instance_32 : u32,
    @location(7) uv3_25 : vec4<f32>,
    @location(8) local_20 : vec3<f32>,
    @location(9) fog_depth_25 : f32,
    @location(10) surface_16 : vec2<f32>,
    @location(11) previous_12 : vec4<f32>,
};

@fragment
fn fragment_motion( _S741 : pixelInput_16, @builtin(front_facing) front_10 : bool, @invariant @builtin(position) clip_30 : vec4<f32>) -> pixelOutput_10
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
    var _S742 : array<f32, i32(4)>;
    _S2(&(_S742));
    zone_share_0 = _S742;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S743 : VertexOutput_0 = VertexOutput_0( clip_30, _S741.eye_26, _S741.normal_53, _S741.uv_44, _S741.color_59, _S741.tangent_27, _S741.uv1_27, _S741.instance_32, _S741.uv3_25, _S741.local_20, _S741.fog_depth_25, _S741.surface_16, _S741.previous_12 );
    var _S744 : vec4<f32> = shade_0(_S743, front_10, false);
    var _S745 : pixelOutput_10 = pixelOutput_10( motion_shift_0(_S743) );
    return _S745;
}

struct pixelOutput_11
{
    @location(0) output_20 : vec4<f32>,
};

struct pixelInput_17
{
    @location(0) eye_27 : vec3<f32>,
    @location(1) normal_54 : vec3<f32>,
    @location(2) uv_45 : vec2<f32>,
    @location(3) color_60 : vec4<f32>,
    @location(4) tangent_28 : vec4<f32>,
    @location(5) uv1_28 : vec2<f32>,
    @interpolate(flat) @location(6) instance_33 : u32,
    @location(7) uv3_26 : vec4<f32>,
    @location(8) local_21 : vec3<f32>,
    @location(9) fog_depth_26 : f32,
    @location(10) surface_17 : vec2<f32>,
    @location(11) previous_13 : vec4<f32>,
};

@fragment
fn fragment_instanced_motion( _S746 : pixelInput_17, @builtin(front_facing) front_11 : bool, @invariant @builtin(position) clip_31 : vec4<f32>) -> pixelOutput_11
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
    var _S747 : array<f32, i32(4)>;
    _S2(&(_S747));
    zone_share_0 = _S747;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S748 : VertexOutput_0 = VertexOutput_0( clip_31, _S746.eye_27, _S746.normal_54, _S746.uv_45, _S746.color_60, _S746.tangent_28, _S746.uv1_28, _S746.instance_33, _S746.uv3_26, _S746.local_21, _S746.fog_depth_26, _S746.surface_17, _S746.previous_13 );
    var _S749 : vec4<f32> = shade_1(_S748, front_11, _S746.instance_33, false);
    var _S750 : pixelOutput_11 = pixelOutput_11( motion_shift_0(_S748) );
    return _S750;
}

struct pixelOutput_12
{
    @location(0) output_21 : vec4<f32>,
};

struct pixelInput_18
{
    @location(0) eye_28 : vec3<f32>,
    @location(1) normal_55 : vec3<f32>,
    @location(2) uv_46 : vec2<f32>,
    @location(3) color_61 : vec4<f32>,
    @location(4) tangent_29 : vec4<f32>,
    @location(5) uv1_29 : vec2<f32>,
    @interpolate(flat) @location(6) instance_34 : u32,
    @location(7) uv3_27 : vec4<f32>,
    @location(8) local_22 : vec3<f32>,
    @location(9) fog_depth_27 : f32,
    @location(10) surface_18 : vec2<f32>,
    @location(11) previous_14 : vec4<f32>,
};

@fragment
fn fragment_motion_shift( _S751 : pixelInput_18, @invariant @builtin(position) clip_32 : vec4<f32>) -> pixelOutput_12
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
    var _S752 : array<f32, i32(4)>;
    _S2(&(_S752));
    zone_share_0 = _S752;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S753 : VertexOutput_0 = VertexOutput_0( clip_32, _S751.eye_28, _S751.normal_55, _S751.uv_46, _S751.color_61, _S751.tangent_29, _S751.uv1_29, _S751.instance_34, _S751.uv3_27, _S751.local_22, _S751.fog_depth_27, _S751.surface_18, _S751.previous_14 );
    var _S754 : pixelOutput_12 = pixelOutput_12( motion_shift_0(_S753) );
    return _S754;
}

struct PickOutput_0
{
    @location(0) id_0 : u32,
    @location(1) depth_3 : f32,
};

@fragment
fn fragment_pick_stream(@invariant @builtin(position) clip_33 : vec4<f32>) -> PickOutput_0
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
    var _S755 : array<f32, i32(4)>;
    _S2(&(_S755));
    zone_share_0 = _S755;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var result_20 : PickOutput_0;
    result_20.id_0 = u32(object_0.scope_0.y + 0.5f);
    result_20.depth_3 = clip_33.z;
    return result_20;
}

struct pixelInput_19
{
    @location(0) eye_29 : vec3<f32>,
    @location(1) normal_56 : vec3<f32>,
    @location(2) uv_47 : vec2<f32>,
    @location(3) color_62 : vec4<f32>,
    @location(4) tangent_30 : vec4<f32>,
    @location(5) uv1_30 : vec2<f32>,
    @interpolate(flat) @location(6) instance_35 : u32,
    @location(7) uv3_28 : vec4<f32>,
    @location(8) local_23 : vec3<f32>,
    @location(9) fog_depth_28 : f32,
    @location(10) surface_19 : vec2<f32>,
    @location(11) previous_15 : vec4<f32>,
};

@fragment
fn fragment_pick( _S756 : pixelInput_19, @builtin(front_facing) front_12 : bool, @invariant @builtin(position) clip_34 : vec4<f32>) -> PickOutput_0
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
    var _S757 : array<f32, i32(4)>;
    _S2(&(_S757));
    zone_share_0 = _S757;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S758 : VertexOutput_0 = VertexOutput_0( clip_34, _S756.eye_29, _S756.normal_56, _S756.uv_47, _S756.color_62, _S756.tangent_30, _S756.uv1_30, _S756.instance_35, _S756.uv3_28, _S756.local_23, _S756.fog_depth_28, _S756.surface_19, _S756.previous_15 );
    var _S759 : vec4<f32> = shade_0(_S758, front_12, false);
    var result_21 : PickOutput_0;
    result_21.id_0 = _S756.instance_35;
    result_21.depth_3 = clip_34.z;
    return result_21;
}

struct WeightedOutput_0
{
    @location(0) accumulated_0 : vec4<f32>,
    @location(1) weight_3 : vec4<f32>,
};

struct pixelInput_20
{
    @location(0) eye_30 : vec3<f32>,
    @location(1) normal_57 : vec3<f32>,
    @location(2) uv_48 : vec2<f32>,
    @location(3) color_63 : vec4<f32>,
    @location(4) tangent_31 : vec4<f32>,
    @location(5) uv1_31 : vec2<f32>,
    @interpolate(flat) @location(6) instance_36 : u32,
    @location(7) uv3_29 : vec4<f32>,
    @location(8) local_24 : vec3<f32>,
    @location(9) fog_depth_29 : f32,
    @location(10) surface_20 : vec2<f32>,
    @location(11) previous_16 : vec4<f32>,
};

@fragment
fn fragment_weighted( _S760 : pixelInput_20, @builtin(front_facing) front_13 : bool, @invariant @builtin(position) clip_35 : vec4<f32>) -> WeightedOutput_0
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
    var _S761 : array<f32, i32(4)>;
    _S2(&(_S761));
    zone_share_0 = _S761;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_weight_0 = _S9();
    var _S762 : VertexOutput_0 = VertexOutput_0( clip_35, _S760.eye_30, _S760.normal_57, _S760.uv_48, _S760.color_63, _S760.tangent_31, _S760.uv1_31, _S760.instance_36, _S760.uv3_29, _S760.local_24, _S760.fog_depth_29, _S760.surface_20, _S760.previous_16 );
    var _S763 : vec4<f32> = shade_0(_S762, front_13, false);
    var a_9 : f32 = _S763.w;
    var w_1 : f32 = clamp(pow(min(1.0f, a_9 * 10.0f) + 0.00999999977648258f, 3.0f) * 1.0e+08f * pow(1.0f - clip_35.z * 0.89999997615814209f, 3.0f), 0.00999999977648258f, 3000.0f);
    var result_22 : WeightedOutput_0;
    result_22.accumulated_0 = vec4<f32>(_S763.xyz * vec3<f32>(a_9) * vec3<f32>(w_1), a_9);
    result_22.weight_3 = vec4<f32>(a_9 * w_1, 0.0f, 0.0f, 0.0f);
    return result_22;
}

