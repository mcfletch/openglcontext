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
    @align(16) environment_turn_0 : array<vec4<f32>, i32(3)>,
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
    @align(16) point_size_0 : vec4<f32>,
    @align(16) point_attenuation_0 : vec4<f32>,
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

struct _Array_std140_matrixx3Cfloatx2C4x2C4x3E32_0
{
    @align(16) data_4 : array<_MatrixStorage_float4x4_ColMajorstd140_0, i32(32)>,
};

struct Shadows_std140_0
{
    @align(16) params_1 : vec4<f32>,
    @align(16) info_0 : array<vec4<f32>, i32(8)>,
    @align(16) fades_0 : array<vec4<f32>, i32(8)>,
    @align(16) splits_0 : array<vec4<f32>, i32(8)>,
    @align(16) matrices_0 : _Array_std140_matrixx3Cfloatx2C4x2C4x3E32_0,
    @align(16) biases_0 : array<vec4<f32>, i32(32)>,
    @align(16) cube_centres_0 : array<vec4<f32>, i32(8)>,
    @align(16) cube_ranges_0 : array<vec4<f32>, i32(8)>,
    @align(16) cube_sources_0 : array<vec4<f32>, i32(8)>,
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

struct ProbeGrid_std140_0
{
    @align(16) counts_0 : vec4<f32>,
    @align(16) minimum_0 : vec4<f32>,
    @align(16) spacing_0 : vec4<f32>,
    @align(16) box_minimum_0 : vec4<f32>,
    @align(16) box_maximum_0 : vec4<f32>,
};

@binding(9) @group(3) var<uniform> probe_grid_0 : ProbeGrid_std140_0;
@binding(10) @group(3) var<storage, read> probe_grid_probes_0 : array<vec4<f32>>;

@binding(6) @group(3) var scatter_buffer_0 : texture_2d<f32>;

@binding(4) @group(3) var backdrop_map_0 : texture_2d<f32>;

struct ScatterSamples_std140_0
{
    @align(16) taps_0 : array<vec4<f32>, i32(56)>,
};

@binding(7) @group(3) var<uniform> scatter_samples_0 : ScatterSamples_std140_0;
@id(0) override FEATURES_0 : u32 = u32(15);

@id(3) override TRACED_TERMS_0 : u32 = u32(0);

@id(1) override GBUFFER_ONLY_0 : u32 = u32(0);

@id(7) override SHADOW_MAPS_0 : u32 = u32(1);

@id(40) override WEATHER_0 : u32 = u32(0);

const DETAIL_0 : array<vec4<f32>, i32(16)> = array<vec4<f32>, i32(16)>( vec4<f32>(1.961577296257019f, -2.1374602317810059f, 0.47679716348648071f, 4.310692310333252f), vec4<f32>(1.6273965835571289f, -0.31492066383361816f, 0.45931565761566162f, 5.7939510345458984f), vec4<f32>(1.4671257734298706f, 1.5076190233230591f, 0.44988968968391418f, 0.99402463436126709f), vec4<f32>(1.322638988494873f, -1.0698412656784058f, 0.44065716862678528f, 2.4772834777832031f), vec4<f32>(1.1923815011978149f, 0.75269836187362671f, 0.43161410093307495f, 3.9605422019958496f), vec4<f32>(1.0749523639678955f, -1.8247619867324829f, 0.4227566123008728f, 5.4438014030456543f), vec4<f32>(0.89181995391845703f, -0.0022222788538783789f, 0.40725648403167725f, 0.64387470483779907f), vec4<f32>(0.80399090051651001f, 1.8203173875808716f, 0.39889886975288391f, 2.1271336078643799f), vec4<f32>(0.72481149435043335f, -0.75714290142059326f, 0.39071276783943176f, 3.6103923320770264f), vec4<f32>(0.65342992544174194f, 1.065396785736084f, 0.38269463181495667f, 5.093651294708252f), vec4<f32>(0.58907824754714966f, -1.5120636224746704f, 0.37484106421470642f, 0.29372480511665344f), vec4<f32>(0.53106409311294556f, 0.31047609448432922f, 0.36714866757392883f, 1.7769836187362671f), vec4<f32>(0.4405902624130249f, 2.1330158710479736f, 0.35368737578392029f, 3.2602424621582031f), vec4<f32>(0.39719963073730469f, -0.44444456696510315f, 0.34642907977104187f, 4.7435011863708496f), vec4<f32>(0.35808226466178894f, 1.3780951499938965f, 0.33931973576545715f, 6.2267603874206543f), vec4<f32>(0.32281726598739624f, -1.1993652582168579f, 0.33235630393028259f, 1.4268337488174438f) );
const GUST_TRAINS_0 : array<vec2<f32>, i32(2)> = array<vec2<f32>, i32(2)>( vec2<f32>(0.40000000596046448f, 23.0f), vec2<f32>(-1.2999999523162842f, 37.0f) );
@id(4) override STREAM_0 : u32 = u32(0);

const QUAD_CORNERS_0 : array<vec2<f32>, i32(6)> = array<vec2<f32>, i32(6)>( vec2<f32>(-0.5f, -0.5f), vec2<f32>(0.5f, -0.5f), vec2<f32>(0.5f, 0.5f), vec2<f32>(-0.5f, -0.5f), vec2<f32>(0.5f, 0.5f), vec2<f32>(-0.5f, 0.5f) );
const SWELL_0 : array<vec4<f32>, i32(40)> = array<vec4<f32>, i32(40)>( vec4<f32>(2.4350156784057617f, -0.126740962266922f, 0.022826798260211945f, 4.9513635635375977f), vec4<f32>(2.3725612163543701f, 0.42666727304458618f, 0.026832429692149162f, 2.5514004230499268f), vec4<f32>(2.2615070343017578f, -0.012606637552380562f, 0.035280052572488785f, 0.15143711864948273f), vec4<f32>(2.203502893447876f, -0.5737798810005188f, 0.040415078401565552f, 4.0346593856811523f), vec4<f32>(2.1469864845275879f, 0.059933308511972427f, 0.045919571071863174f, 1.6346960067749023f), vec4<f32>(2.0919194221496582f, -0.34552675485610962f, 0.051769334822893143f, 5.5179181098937988f), vec4<f32>(1.9940016269683838f, 0.22522850334644318f, 0.063365042209625244f, 3.1179547309875488f), vec4<f32>(1.9428584575653076f, -0.15545926988124847f, 0.070019148290157318f, 0.71799159049987793f), vec4<f32>(1.8930270671844482f, 0.45678696036338806f, 0.076880544424057007f, 4.6012134552001953f), vec4<f32>(1.8444738388061523f, -0.020640479400753975f, 0.083905160427093506f, 2.2012503147125244f), vec4<f32>(1.7581382989883423f, -0.66172778606414795f, 0.097139142453670502f, 6.08447265625f), vec4<f32>(1.7130447626113892f, 0.056115251034498215f, 0.10437511652708054f, 3.68450927734375f), vec4<f32>(1.6691076755523682f, -0.40338480472564697f, 0.11159588396549225f, 1.2845460176467896f), vec4<f32>(1.6262975931167603f, 0.23035657405853271f, 0.11875634640455246f, 5.1677680015563965f), vec4<f32>(1.5501744747161865f, -0.18752884864807129f, 0.13166519999504089f, 2.7678048610687256f), vec4<f32>(1.5104148387908936f, 0.48299899697303772f, 0.13842575252056122f, 0.36784166097640991f), vec4<f32>(1.471674919128418f, -0.031131330877542496f, 0.14497402310371399f, 4.2510638236999512f), vec4<f32>(1.4339287281036377f, -0.74786257743835449f, 0.15127791464328766f, 1.8511005640029907f), vec4<f32>(1.3668098449707031f, 0.050863690674304962f, 0.16217388212680817f, 5.7343225479125977f), vec4<f32>(1.3317532539367676f, -0.46552059054374695f, 0.16763892769813538f, 3.3343594074249268f), vec4<f32>(1.2975958585739136f, 0.2349810004234314f, 0.17277008295059204f, 0.93439614772796631f), vec4<f32>(1.2643144130706787f, -0.22116099298000336f, 0.17755287885665894f, 4.8176183700561523f), vec4<f32>(1.2051348686218262f, 0.50540024042129517f, 0.18542826175689697f, 2.4176549911499023f), vec4<f32>(1.1742249727249146f, -0.04409746453166008f, 0.18917094171047211f, 0.017691753804683685f), vec4<f32>(1.1441078186035156f, 0.84315598011016846f, 0.19254045188426971f, 3.9009137153625488f), vec4<f32>(1.1147632598876953f, 0.044054284691810608f, 0.19553741812705994f, 1.5009505748748779f), vec4<f32>(1.0625838041305542f, -0.53202515840530396f, 0.20010077953338623f, 5.3841729164123535f), vec4<f32>(1.035330057144165f, 0.23686869442462921f, 0.20206166803836823f, 2.9842095375061035f), vec4<f32>(1.0087754726409912f, -0.26012605428695679f, 0.203672856092453f, 0.58424621820449829f), vec4<f32>(0.98290187120437622f, 0.52001237869262695f, 0.20494452118873596f, 4.46746826171875f), vec4<f32>(0.93689453601837158f, -0.059690684080123901f, 0.20643873512744904f, 2.0675051212310791f), vec4<f32>(0.91286462545394897f, 0.88466256856918335f, 0.20681022107601166f, 5.9507269859313965f), vec4<f32>(0.88945102691650391f, 0.036760535091161728f, 0.20689110457897186f, 3.5507638454437256f), vec4<f32>(0.8666379451751709f, -0.59849715232849121f, 0.20669578015804291f, 1.1508007049560547f), vec4<f32>(0.82607263326644897f, 0.23615427315235138f, 0.20566019415855408f, 5.0340228080749512f), vec4<f32>(0.8048851490020752f, -0.30277758836746216f, 0.20476020872592926f, 2.6340594291687012f), vec4<f32>(0.78424102067947388f, 0.53528439998626709f, 0.20364132523536682f, 0.23409630358219147f), vec4<f32>(0.7641264796257019f, -0.07749832421541214f, 0.20231838524341583f, 4.1173181533813477f), vec4<f32>(0.72835946083068848f, 0.92176687717437744f, 0.19939097762107849f, 1.7173551321029663f), vec4<f32>(0.70967817306518555f, 0.028837241232395172f, 0.19756640493869781f, 5.6005773544311523f) );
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

var<private> source_turn_0 : f32;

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

var<private> g_irradiance_0 : f32;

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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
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
    return 6.2831854820251465f * fract(seed_0 * 0.32471796870231628f * f32(i_0 + u32(1)));
}

fn swell_terms_0( sheet_0 : vec2<f32>,  wave0_1 : vec4<f32>,  wave1_1 : vec4<f32>,  wave2_1 : vec4<f32>,  wave3_1 : vec4<f32>) -> SwellTerms_0
{
    var _S23 : f32 = wave_heading_0(wave1_1.yz, wave2_1.w);
    var _S24 : f32 = max(wave0_1.y, 9.99999997475242708e-07f);
    var gain_0 : f32 = wave0_1.x * 0.70710676908493042f;
    var crest_0 : f32 = clamp(wave2_1.z, 0.0f, 0.94999998807907104f);
    var steepest_0 : f32 = gain_0 * (6.2831854820251465f / _S24) * 5.3599419593811035f;
    var bunching_0 : f32;
    if((steepest_0 > 0.0f))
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
    loop
    {
        if((i_1 < u32(40)))
        {
        }
        else
        {
            break;
        }
        var _S27 : u32 = i_1;
        var _S28 : f32 = wave3_1.x;
        var carried_0 : f32;
        if((_S28 > 0.0f))
        {
            carried_0 = clamp((_S24 * SWELL_0[_S27].x / _S28 - 2.0f) / 2.0f, 0.0f, 1.0f);
        }
        else
        {
            carried_0 = 1.0f;
        }
        if((carried_0 <= 0.0f))
        {
            i_1 = i_1 + u32(1);
            continue;
        }
        var angle_0 : f32 = _S23 + wave2_1.y * SWELL_0[_S27].y;
        var _S29 : f32 = cos(angle_0);
        var _S30 : f32 = sin(angle_0);
        var direction_1 : vec2<f32> = vec2<f32>(_S29, _S30);
        var _S31 : f32 = SWELL_0[_S27].x;
        var number_0 : f32 = 6.2831854820251465f / (_S24 * _S31);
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
        if((bunching_0 > 0.0f))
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
    if(((wave0_2.y) <= 0.0f))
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
        if(((d_0.y) >= 0.0f))
        {
            uv_6 = d_0.xz;
        }
        else
        {
            var _S40 : f32 = 1.0f - abs(d_0.z);
            var _S41 : f32;
            if(((d_0.x) >= 0.0f))
            {
                _S41 = 1.0f;
            }
            else
            {
                _S41 = -1.0f;
            }
            var _S42 : f32 = _S40 * _S41;
            var _S43 : f32 = 1.0f - abs(d_0.x);
            if(((d_0.z) >= 0.0f))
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
    if(((abs(det_0)) > 9.999999960041972e-13f))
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
    var at_0 : vec3<f32> = p_1 * select(vec3<f32>(1.0f), scale_0, ((abs(scale_0)) >= vec3<f32>(9.99999997475242708e-07f))) + vec3<f32>(p0_0.w, p1_0.x, p1_0.y);
    return vec3<f32>(tex_gen_noise_0(at_0), tex_gen_noise_0(at_0 + vec3<f32>(17.0f, 31.0f, 47.0f)), tex_gen_noise_0(at_0 + vec3<f32>(59.0f, 3.0f, 23.0f)));
}

fn tex_gen_refracted_0( view_1 : vec3<f32>,  normal_10 : vec3<f32>,  p0_1 : vec4<f32>) -> vec3<f32>
{
    var _S53 : f32 = p0_1.x;
    var eta_0 : f32;
    if((_S53 > 0.0f))
    {
        eta_0 = _S53;
    }
    else
    {
        eta_0 = 1.0f;
    }
    var bent_0 : vec3<f32> = refract(view_1, normal_10, 1.0f / eta_0);
    var bent_1 : vec3<f32>;
    if(((dot(bent_0, bent_0)) < 9.999999960041972e-13f))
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
    return - (((move_of_0(_S55)) * (inverse3_0(mat3x3<f32>(_S55[i32(0)].xyz, _S55[i32(1)].xyz, _S55[i32(2)].xyz)))));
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
    if((turned_length_0 > 0.0f))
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
        if((_S63 > 0.0f))
        {
            var origin_0 : vec3<f32> = move_of_0(_S61);
            var cell_2 : vec2<f32> = floor(min(octahedral_uv_0((((mat3x3<f32>(_S61[i32(0)].xyz, _S61[i32(1)].xyz, _S61[i32(2)].xyz)) * (- origin_0))), ((card_1.y) > 0.5f)) * vec2<f32>(_S63), vec2<f32>((_S63 - 0.0010000000474974513f))));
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
    if(((mapping_0.layer_generator_0.x) > u32(0)))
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
    if((length_of_0 > 0.0f))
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
    var _S68 : VertexInput_0 = VertexInput_0( _S67.position_9, _S67.normal_12, _S67.uv_7, _S67.color_7 );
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
    var _S69 : array<f32, i32(4)>;
    _S2(&(_S69));
    zone_share_0 = _S69;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_0(plain_input_0(_S68), u32(0));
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
    var _S71 : MappedInput_0 = MappedInput_0( _S70.position_10, _S70.normal_13, _S70.uv_8, _S70.color_8, _S70.tangent_5, _S70.uv1_4, _S70.uv3_4, _S70.fog_depth_4 );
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
    var _S72 : array<f32, i32(4)>;
    _S2(&(_S72));
    zone_share_0 = _S72;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_0(_S71, u32(0));
}

fn square_corner_0( corner_0 : u32,  clip_2 : vec4<f32>,  distance_to_0 : f32,  sizes_0 : vec3<f32>,  attenuation_2 : vec3<f32>) -> vec4<f32>
{
    var divisor_0 : f32 = attenuation_2.x + attenuation_2.y * distance_to_0 + attenuation_2.z * distance_to_0 * distance_to_0;
    var _S73 : f32 = sizes_0.z;
    var size_0 : f32;
    if((divisor_0 > 0.0f))
    {
        size_0 = sizes_0.x / divisor_0;
    }
    else
    {
        size_0 = _S73;
    }
    var _S74 : f32 = clip_2.w;
    return vec4<f32>(clip_2.xy + QUAD_CORNERS_0[corner_0] * vec2<f32>(clamp(size_0, sizes_0.y, _S73)) * vec2<f32>(2.0f) / frame_0.extras_0.yz * vec2<f32>(_S74), clip_2.z, _S74);
}

fn squared_0( centre_0 : VertexOutput_0,  corner_1 : u32) -> VertexOutput_0
{
    var result_3 : VertexOutput_0 = centre_0;
    result_3.clip_0 = square_corner_0(corner_1, centre_0.clip_0, length(centre_0.eye_0), mapping_0.point_size_0.xyz, mapping_0.point_attenuation_0.xyz);
    return result_3;
}

struct vertexInput_2
{
    @location(0) position_11 : vec3<f32>,
    @location(1) normal_14 : vec3<f32>,
    @location(2) uv_9 : vec2<f32>,
    @location(3) color_9 : vec4<f32>,
};

@vertex
fn vertex_sprite( _S75 : vertexInput_2, @builtin(vertex_index) corner_2 : u32) -> VertexOutput_0
{
    var _S76 : VertexInput_0 = VertexInput_0( _S75.position_11, _S75.normal_14, _S75.uv_9, _S75.color_9 );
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
    var _S77 : array<f32, i32(4)>;
    _S2(&(_S77));
    zone_share_0 = _S77;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return squared_0(place_0(plain_input_0(_S76), u32(0)), corner_2);
}

struct vertexInput_3
{
    @location(0) position_12 : vec3<f32>,
    @location(1) normal_15 : vec3<f32>,
    @location(2) uv_10 : vec2<f32>,
    @location(3) color_10 : vec4<f32>,
    @location(4) tangent_6 : vec4<f32>,
    @location(5) uv1_5 : vec2<f32>,
    @location(6) uv3_5 : vec4<f32>,
    @location(9) fog_depth_5 : f32,
};

@vertex
fn vertex_sprite_mapped( _S78 : vertexInput_3, @builtin(vertex_index) corner_3 : u32) -> VertexOutput_0
{
    var _S79 : MappedInput_0 = MappedInput_0( _S78.position_12, _S78.normal_15, _S78.uv_10, _S78.color_10, _S78.tangent_6, _S78.uv1_5, _S78.uv3_5, _S78.fog_depth_5 );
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
    var _S80 : array<f32, i32(4)>;
    _S2(&(_S80));
    zone_share_0 = _S80;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return squared_0(place_0(_S79, u32(0)), corner_3);
}

struct vertexInput_4
{
    @location(0) position_13 : vec3<f32>,
    @location(1) normal_16 : vec3<f32>,
    @location(2) uv_11 : vec2<f32>,
    @location(3) color_11 : vec4<f32>,
};

fn local_eye_1( _S81 : u32) -> vec3<f32>
{
    var _S82 : mat4x4<f32> = mat4x4<f32>(instances_0[_S81].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S81].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S81].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S81].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S81].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S81].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S81].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S81].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S81].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S81].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S81].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S81].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S81].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S81].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S81].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S81].model_view_0.data_2[i32(3)][i32(3)]);
    return - (((move_of_0(_S82)) * (inverse3_0(mat3x3<f32>(_S82[i32(0)].xyz, _S82[i32(1)].xyz, _S82[i32(2)].xyz)))));
}

fn place_1( _S83 : MappedInput_0,  _S84 : u32,  _S85 : u32) -> VertexOutput_0
{
    var input_2 : MappedInput_0 = _S83;
    var _S86 : vec4<f32> = vec4<f32>(0.0f);
    var _S87 : vec3<f32> = vec3<f32>(0.0f);
    var _S88 : vec2<f32> = vec2<f32>(0.0f);
    var result_4 : VertexOutput_0 = VertexOutput_x24init_0(_S86, _S87, _S87, _S88, _S86, _S86, _S88, u32(0), _S86, _S87, 0.0f, _S88, _S86);
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var state_1 : u32 = u32(instances_0[_S84].scope_0.y + 0.5f);
        var moved_1 : Waved_0 = waved_0(input_2.position_1, input_2.normal_1, draw_states_0[state_1].wave0_0, draw_states_0[state_1].wave1_0, draw_states_0[state_1].wave2_0, draw_states_0[state_1].wave3_0);
        result_4.surface_0 = input_2.position_1.xz;
        input_2.position_1 = moved_1.position_5;
        input_2.normal_1 = moved_1.normal_7;
    }
    var _S89 : mat4x4<f32> = mat4x4<f32>(instances_0[_S84].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S84].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S84].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S84].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S84].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S84].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S84].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S84].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S84].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S84].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S84].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S84].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S84].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S84].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S84].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S84].model_view_0.data_2[i32(3)][i32(3)]);
    var _S90 : vec4<f32> = (((vec4<f32>(input_2.position_1, 1.0f)) * (_S89)));
    var turned_1 : vec3<f32> = (((vec4<f32>(input_2.normal_1, 0.0f)) * (mat4x4<f32>(instances_0[_S84].normal_matrix_0.data_2[i32(0)][i32(0)], instances_0[_S84].normal_matrix_0.data_2[i32(1)][i32(0)], instances_0[_S84].normal_matrix_0.data_2[i32(2)][i32(0)], instances_0[_S84].normal_matrix_0.data_2[i32(3)][i32(0)], instances_0[_S84].normal_matrix_0.data_2[i32(0)][i32(1)], instances_0[_S84].normal_matrix_0.data_2[i32(1)][i32(1)], instances_0[_S84].normal_matrix_0.data_2[i32(2)][i32(1)], instances_0[_S84].normal_matrix_0.data_2[i32(3)][i32(1)], instances_0[_S84].normal_matrix_0.data_2[i32(0)][i32(2)], instances_0[_S84].normal_matrix_0.data_2[i32(1)][i32(2)], instances_0[_S84].normal_matrix_0.data_2[i32(2)][i32(2)], instances_0[_S84].normal_matrix_0.data_2[i32(3)][i32(2)], instances_0[_S84].normal_matrix_0.data_2[i32(0)][i32(3)], instances_0[_S84].normal_matrix_0.data_2[i32(1)][i32(3)], instances_0[_S84].normal_matrix_0.data_2[i32(2)][i32(3)], instances_0[_S84].normal_matrix_0.data_2[i32(3)][i32(3)])))).xyz;
    var turned_length_1 : f32 = length(turned_1);
    var unit_1 : vec3<f32>;
    if((turned_length_1 > 0.0f))
    {
        unit_1 = turned_1 / vec3<f32>(turned_length_1);
    }
    else
    {
        unit_1 = turned_1;
    }
    result_4.normal_5 = unit_1;
    result_4.uv_4 = input_2.uv_0;
    var placed_1 : vec4<f32>;
    if(((FEATURES_0 & (u32(32)))) != u32(0))
    {
        var card_2 : vec4<f32> = draw_states_0[u32(instances_0[_S84].scope_0.y + 0.5f)].card_0;
        var _S91 : f32 = draw_states_0[u32(instances_0[_S84].scope_0.y + 0.5f)].card_0.x;
        if((_S91 > 0.0f))
        {
            var origin_1 : vec3<f32> = move_of_0(_S89);
            var cell_3 : vec2<f32> = floor(min(octahedral_uv_0((((mat3x3<f32>(_S89[i32(0)].xyz, _S89[i32(1)].xyz, _S89[i32(2)].xyz)) * (- origin_1))), ((card_2.y) > 0.5f)) * vec2<f32>(_S91), vec2<f32>((_S91 - 0.0010000000474974513f))));
            var side_1 : f32 = 1.0f / _S91;
            var _S92 : vec4<f32> = vec4<f32>(origin_1 + vec3<f32>(input_2.position_1.xy * vec2<f32>(mean_scale_0(_S89)), 0.0f), 1.0f);
            result_4.normal_5 = vec3<f32>(0.0f, 0.0f, 1.0f);
            var _S93 : f32 = card_2.z;
            result_4.uv_4 = cell_3 * vec2<f32>(side_1) + vec2<f32>(_S93) + input_2.uv_0 * vec2<f32>((side_1 - 2.0f * _S93));
            placed_1 = _S92;
        }
        else
        {
            placed_1 = _S90;
        }
    }
    else
    {
        placed_1 = _S90;
    }
    var _S94 : vec3<f32> = placed_1.xyz;
    result_4.eye_0 = _S94;
    result_4.clip_0 = (((placed_1) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    if(((mapping_0.layer_generator_0.x) > u32(0)))
    {
        var own_1 : LocalFrame_0;
        own_1.position_8 = input_2.position_1;
        own_1.normal_11 = input_2.normal_1;
        own_1.eye_2 = local_eye_1(_S84);
        result_4.uv_4 = tex_gen_make_0(mapping_0.layer_generator_0.x, mapping_0.layer_generator_parameters_0[i32(0)], mapping_0.layer_generator_parameters_0[i32(1)], own_1, _S94, normalize(result_4.normal_5)).xy;
    }
    result_4.color_5 = input_2.color_1;
    var tangent_7 : vec3<f32> = (((vec4<f32>(input_2.tangent_0.xyz, 0.0f)) * (_S89))).xyz;
    var length_of_1 : f32 = length(tangent_7);
    if((length_of_1 > 0.0f))
    {
        unit_1 = tangent_7 / vec3<f32>(length_of_1);
    }
    else
    {
        unit_1 = _S87;
    }
    result_4.tangent_2 = vec4<f32>(unit_1, input_2.tangent_0.w);
    result_4.uv1_2 = input_2.uv1_0;
    result_4.uv3_2 = input_2.uv3_0;
    result_4.instance_0 = _S85;
    result_4.local_0 = input_2.position_1;
    result_4.fog_depth_2 = input_2.fog_depth_0;
    return result_4;
}

@vertex
fn vertex_instanced( _S95 : vertexInput_4, @builtin(instance_index) instance_2 : u32) -> VertexOutput_0
{
    var _S96 : VertexInput_0 = VertexInput_0( _S95.position_13, _S95.normal_16, _S95.uv_11, _S95.color_11 );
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_1(plain_input_0(_S96), instance_2, instance_2);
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
fn vertex_instanced_mapped( _S98 : vertexInput_5, @builtin(instance_index) instance_3 : u32) -> VertexOutput_0
{
    var _S99 : MappedInput_0 = MappedInput_0( _S98.position_14, _S98.normal_17, _S98.uv_12, _S98.color_12, _S98.tangent_8, _S98.uv1_6, _S98.uv3_6, _S98.fog_depth_6 );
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
    var _S100 : array<f32, i32(4)>;
    _S2(&(_S100));
    zone_share_0 = _S100;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_1(_S99, instance_3, instance_3);
}

struct vertexInput_6
{
    @location(0) position_15 : vec3<f32>,
    @location(1) normal_18 : vec3<f32>,
    @location(2) uv_13 : vec2<f32>,
    @location(3) color_13 : vec4<f32>,
};

@vertex
fn vertex_pick( _S101 : vertexInput_6, @builtin(instance_index) instance_4 : u32) -> VertexOutput_0
{
    var _S102 : VertexInput_0 = VertexInput_0( _S101.position_15, _S101.normal_18, _S101.uv_13, _S101.color_13 );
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
    var _S103 : array<f32, i32(4)>;
    _S2(&(_S103));
    zone_share_0 = _S103;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_0(plain_input_0(_S102), instance_4);
}

struct vertexInput_7
{
    @location(0) position_16 : vec3<f32>,
    @location(1) normal_19 : vec3<f32>,
    @location(2) uv_14 : vec2<f32>,
    @location(3) color_14 : vec4<f32>,
    @location(4) tangent_9 : vec4<f32>,
    @location(5) uv1_7 : vec2<f32>,
    @location(6) uv3_7 : vec4<f32>,
    @location(9) fog_depth_7 : f32,
};

@vertex
fn vertex_pick_mapped( _S104 : vertexInput_7, @builtin(instance_index) instance_5 : u32) -> VertexOutput_0
{
    var _S105 : MappedInput_0 = MappedInput_0( _S104.position_16, _S104.normal_19, _S104.uv_14, _S104.color_14, _S104.tangent_9, _S104.uv1_7, _S104.uv3_7, _S104.fog_depth_7 );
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
    var _S106 : array<f32, i32(4)>;
    _S2(&(_S106));
    zone_share_0 = _S106;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_0(_S105, instance_5);
}

fn skin_of_0( joints_0 : vec4<f32>,  weights_0 : vec4<f32>,  first_0 : u32) -> mat4x4<f32>
{
    var _S107 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.x)].data_2[i32(3)][i32(3)]);
    var _S108 : mat4x4<f32> = mat4x4<f32>(weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x, weights_0.x);
    var _S109 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.y)].data_2[i32(3)][i32(3)]);
    var _S110 : mat4x4<f32> = mat4x4<f32>(weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y, weights_0.y);
    var _S111 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.z)].data_2[i32(3)][i32(3)]);
    var _S112 : mat4x4<f32> = mat4x4<f32>(weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z, weights_0.z);
    var _S113 : mat4x4<f32> = mat4x4<f32>(joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(0)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(1)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(2)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(0)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(1)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(2)][i32(3)], joint_palette_0[first_0 + u32(joints_0.w)].data_2[i32(3)][i32(3)]);
    var _S114 : mat4x4<f32> = mat4x4<f32>(weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w, weights_0.w);
    return mat4x4<f32>(_S108[0] * _S107[0], _S108[1] * _S107[1], _S108[2] * _S107[2], _S108[3] * _S107[3]) + mat4x4<f32>(_S110[0] * _S109[0], _S110[1] * _S109[1], _S110[2] * _S109[2], _S110[3] * _S109[3]) + mat4x4<f32>(_S112[0] * _S111[0], _S112[1] * _S111[1], _S112[2] * _S111[2], _S112[3] * _S111[3]) + mat4x4<f32>(_S114[0] * _S113[0], _S114[1] * _S113[1], _S114[2] * _S113[2], _S114[3] * _S113[3]);
}

fn skin_normal_0( skin_0 : mat4x4<f32>,  normal_20 : vec3<f32>) -> vec3<f32>
{
    var a_0 : vec3<f32> = skin_0[i32(0)].xyz;
    var b_0 : vec3<f32> = skin_0[i32(1)].xyz;
    var c_1 : vec3<f32> = skin_0[i32(2)].xyz;
    var cofactor_0 : mat3x3<f32> = mat3x3<f32>(cross(b_0, c_1), cross(c_1, a_0), cross(a_0, b_0));
    var turned_2 : vec3<f32> = (((normal_20) * (cofactor_0)));
    var turned_3 : vec3<f32>;
    if(((dot(a_0, cofactor_0[i32(0)])) < 0.0f))
    {
        turned_3 = - turned_2;
    }
    else
    {
        turned_3 = turned_2;
    }
    if(((dot(turned_3, turned_3)) > 9.99999968265522539e-21f))
    {
        turned_3 = normalize(turned_3);
    }
    else
    {
        turned_3 = normal_20;
    }
    return turned_3;
}

struct vertexInput_8
{
    @location(0) position_17 : vec3<f32>,
    @location(1) normal_21 : vec3<f32>,
    @location(2) uv_15 : vec2<f32>,
    @location(3) color_15 : vec4<f32>,
    @location(4) tangent_10 : vec4<f32>,
    @location(5) uv1_8 : vec2<f32>,
    @location(6) uv3_8 : vec4<f32>,
    @location(9) fog_depth_8 : f32,
    @location(7) joints_1 : vec4<f32>,
    @location(8) weights_1 : vec4<f32>,
};

struct SkinnedInput_0
{
     position_18 : vec3<f32>,
     normal_22 : vec3<f32>,
     uv_16 : vec2<f32>,
     color_16 : vec4<f32>,
     tangent_11 : vec4<f32>,
     uv1_9 : vec2<f32>,
     uv3_9 : vec4<f32>,
     fog_depth_9 : f32,
     joints_2 : vec4<f32>,
     weights_2 : vec4<f32>,
};

fn pose_of_0( _S115 : SkinnedInput_0) -> MappedInput_0
{
    var posed_0 : MappedInput_0 = MappedInput_x24init_0(_S115.position_18, _S115.normal_22, _S115.uv_16, _S115.color_16, _S115.tangent_11, _S115.uv1_9, _S115.uv3_9, _S115.fog_depth_9);
    var _S116 : f32 = object_0.scope_0.w;
    if((_S116 > 0.0f))
    {
        var skin_1 : mat4x4<f32> = skin_of_0(_S115.joints_2, _S115.weights_2, u32(_S116) - u32(1));
        var _S117 : mat3x3<f32> = mat3x3<f32>(skin_1[i32(0)].xyz, skin_1[i32(1)].xyz, skin_1[i32(2)].xyz);
        posed_0.position_1 = (((vec4<f32>(_S115.position_18, 1.0f)) * (skin_1))).xyz;
        posed_0.normal_1 = skin_normal_0(skin_1, _S115.normal_22);
        posed_0.tangent_0 = vec4<f32>((((_S115.tangent_11.xyz) * (_S117))), _S115.tangent_11.w);
    }
    return posed_0;
}

@vertex
fn vertex_skinned( _S118 : vertexInput_8) -> VertexOutput_0
{
    var _S119 : SkinnedInput_0 = SkinnedInput_0( _S118.position_17, _S118.normal_21, _S118.uv_15, _S118.color_15, _S118.tangent_10, _S118.uv1_8, _S118.uv3_8, _S118.fog_depth_8, _S118.joints_1, _S118.weights_1 );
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
    var _S120 : array<f32, i32(4)>;
    _S2(&(_S120));
    zone_share_0 = _S120;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_0(pose_of_0(_S119), u32(0));
}

struct vertexInput_9
{
    @location(0) position_19 : vec3<f32>,
    @location(1) normal_23 : vec3<f32>,
    @location(2) uv_17 : vec2<f32>,
    @location(3) color_17 : vec4<f32>,
    @location(4) tangent_12 : vec4<f32>,
    @location(5) uv1_10 : vec2<f32>,
    @location(6) uv3_10 : vec4<f32>,
    @location(9) fog_depth_10 : f32,
    @location(7) joints_3 : vec4<f32>,
    @location(8) weights_3 : vec4<f32>,
};

fn pose_of_1( _S121 : SkinnedInput_0,  _S122 : u32) -> MappedInput_0
{
    var posed_1 : MappedInput_0 = MappedInput_x24init_0(_S121.position_18, _S121.normal_22, _S121.uv_16, _S121.color_16, _S121.tangent_11, _S121.uv1_9, _S121.uv3_9, _S121.fog_depth_9);
    var _S123 : f32 = instances_0[_S122].scope_0.w;
    if((_S123 > 0.0f))
    {
        var skin_2 : mat4x4<f32> = skin_of_0(_S121.joints_2, _S121.weights_2, u32(_S123) - u32(1));
        var _S124 : mat3x3<f32> = mat3x3<f32>(skin_2[i32(0)].xyz, skin_2[i32(1)].xyz, skin_2[i32(2)].xyz);
        posed_1.position_1 = (((vec4<f32>(_S121.position_18, 1.0f)) * (skin_2))).xyz;
        posed_1.normal_1 = skin_normal_0(skin_2, _S121.normal_22);
        posed_1.tangent_0 = vec4<f32>((((_S121.tangent_11.xyz) * (_S124))), _S121.tangent_11.w);
    }
    return posed_1;
}

@vertex
fn vertex_skinned_instanced( _S125 : vertexInput_9, @builtin(instance_index) instance_6 : u32) -> VertexOutput_0
{
    var _S126 : SkinnedInput_0 = SkinnedInput_0( _S125.position_19, _S125.normal_23, _S125.uv_17, _S125.color_17, _S125.tangent_12, _S125.uv1_10, _S125.uv3_10, _S125.fog_depth_10, _S125.joints_3, _S125.weights_3 );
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
    var _S127 : array<f32, i32(4)>;
    _S2(&(_S127));
    zone_share_0 = _S127;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_1(pose_of_1(_S126, instance_6), instance_6, instance_6);
}

struct vertexInput_10
{
    @location(0) position_20 : vec3<f32>,
    @location(1) normal_24 : vec3<f32>,
    @location(2) uv_18 : vec2<f32>,
    @location(3) color_18 : vec4<f32>,
    @location(4) tangent_13 : vec4<f32>,
    @location(5) uv1_11 : vec2<f32>,
    @location(6) uv3_11 : vec4<f32>,
    @location(9) fog_depth_11 : f32,
    @location(7) joints_4 : vec4<f32>,
    @location(8) weights_4 : vec4<f32>,
};

@vertex
fn vertex_skinned_pick( _S128 : vertexInput_10, @builtin(instance_index) instance_7 : u32) -> VertexOutput_0
{
    var _S129 : SkinnedInput_0 = SkinnedInput_0( _S128.position_20, _S128.normal_24, _S128.uv_18, _S128.color_18, _S128.tangent_13, _S128.uv1_11, _S128.uv3_11, _S128.fog_depth_11, _S128.joints_4, _S128.weights_4 );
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
    var _S130 : array<f32, i32(4)>;
    _S2(&(_S130));
    zone_share_0 = _S130;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return place_0(pose_of_0(_S129), instance_7);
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

fn wire_position_0( face_0 : u32,  corner_4 : u32) -> vec3<f32>
{
    var at_3 : u32 = wire_indices_0[u32(3) * face_0 + corner_4] * u32(12);
    return vec3<f32>(wire_vertices_0[at_3], wire_vertices_0[at_3 + u32(1)], wire_vertices_0[at_3 + u32(2)]);
}

fn wire_posed_position_0( face_1 : u32,  corner_5 : u32) -> vec3<f32>
{
    var position_21 : vec3<f32> = wire_position_0(face_1, corner_5);
    if(((object_0.scope_0.w) <= 0.0f))
    {
        return position_21;
    }
    var joints_6 : vec4<f32>;
    var weights_6 : vec4<f32>;
    wire_joints_0(wire_indices_0[u32(3) * face_1 + corner_5], &(joints_6), &(weights_6));
    return (((vec4<f32>(position_21, 1.0f)) * (skin_of_0(joints_6, weights_6, u32(object_0.scope_0.w) - u32(1))))).xyz;
}

fn wire_input_0( at_4 : u32,  position_22 : vec3<f32>,  normal_25 : vec3<f32>) -> MappedInput_0
{
    return unmapped_0(position_22, normal_25, vec2<f32>(wire_vertices_0[at_4 + u32(6)], wire_vertices_0[at_4 + u32(7)]), vec4<f32>(wire_vertices_0[at_4 + u32(8)], wire_vertices_0[at_4 + u32(9)], wire_vertices_0[at_4 + u32(10)], wire_vertices_0[at_4 + u32(11)]));
}

fn wire_wound_away_0( a_1 : vec3<f32>,  b_1 : vec3<f32>,  c_2 : vec3<f32>) -> bool
{
    var winding_0 : f32 = mapping_0.x3d_1.w;
    if(winding_0 == 0.0f)
    {
        return false;
    }
    var ea_0 : vec3<f32> = (((vec4<f32>(a_1, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    return ((dot(cross((((vec4<f32>(b_1, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz - ea_0, (((vec4<f32>(c_2, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz - ea_0), - ea_0) * winding_0) <= 0.0f);
}

fn wire_posed_vertex_0( face_2 : u32,  corner_6 : u32) -> VertexOutput_0
{
    var vertex_1 : u32 = wire_indices_0[u32(3) * face_2 + corner_6];
    var at_5 : u32 = vertex_1 * u32(12);
    var turned_4 : vec3<f32> = wire_normal_0(at_5);
    var turned_5 : vec3<f32>;
    if(((object_0.scope_0.w) > 0.0f))
    {
        var joints_7 : vec4<f32>;
        var weights_7 : vec4<f32>;
        wire_joints_0(vertex_1, &(joints_7), &(weights_7));
        turned_5 = skin_normal_0(skin_of_0(joints_7, weights_7, u32(object_0.scope_0.w) - u32(1)), turned_4);
    }
    else
    {
        turned_5 = turned_4;
    }
    var result_5 : VertexOutput_0 = place_0(wire_input_0(at_5, wire_posed_position_0(face_2, corner_6), turned_5), u32(0));
    if(wire_wound_away_0(wire_posed_position_0(face_2, u32(0)), wire_posed_position_0(face_2, u32(1)), wire_posed_position_0(face_2, u32(2))))
    {
        result_5.clip_0 = vec4<f32>(0.0f, 0.0f, 2.0f, 1.0f);
    }
    return result_5;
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
    var _S131 : array<f32, i32(4)>;
    _S2(&(_S131));
    zone_share_0 = _S131;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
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
    var _S132 : array<f32, i32(4)>;
    _S2(&(_S132));
    zone_share_0 = _S132;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return wire_posed_vertex_0(face_4, index_2);
}

fn wire_corner_0( face_5 : u32,  corner_7 : u32) -> VertexOutput_0
{
    var at_6 : u32 = wire_indices_0[u32(3) * face_5 + corner_7] * u32(12);
    return place_0(wire_input_0(at_6, wire_position_0(face_5, corner_7), wire_normal_0(at_6)), u32(0));
}

fn wire_vertex_0( face_6 : u32,  corner_8 : u32) -> VertexOutput_0
{
    var result_6 : VertexOutput_0 = wire_corner_0(face_6, corner_8);
    if(wire_wound_away_0(wire_position_0(face_6, u32(0)), wire_position_0(face_6, u32(1)), wire_position_0(face_6, u32(2))))
    {
        result_6.clip_0 = vec4<f32>(0.0f, 0.0f, 2.0f, 1.0f);
    }
    return result_6;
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
    var _S133 : array<f32, i32(4)>;
    _S2(&(_S133));
    zone_share_0 = _S133;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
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
    var _S134 : array<f32, i32(4)>;
    _S2(&(_S134));
    zone_share_0 = _S134;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return wire_vertex_0(face_8, index_4);
}

fn far_clip_0( position_23 : vec3<f32>) -> vec4<f32>
{
    var clip_3 : vec4<f32> = (((vec4<f32>(position_23, 1.0f)) * ((((mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)])))))));
    var _S135 : f32 = clip_3.w;
    return vec4<f32>(clip_3.x, clip_3.y, _S135, _S135);
}

struct BackgroundOutput_0
{
    @invariant @builtin(position) clip_4 : vec4<f32>,
    @location(0) color_19 : vec3<f32>,
};

struct vertexInput_11
{
    @location(0) position_24 : vec3<f32>,
    @location(1) color_20 : vec3<f32>,
};

@vertex
fn background_vertex( _S136 : vertexInput_11) -> BackgroundOutput_0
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var result_7 : BackgroundOutput_0;
    result_7.clip_4 = far_clip_0(_S136.position_24);
    result_7.color_19 = _S136.color_20;
    return result_7;
}

fn tone_aces_narkowicz_0( x_0 : vec3<f32>) -> vec3<f32>
{
    return clamp(x_0 * (vec3<f32>(2.5099999904632568f) * x_0 + vec3<f32>(0.029999999329447746f)) / (x_0 * (vec3<f32>(2.4300000667572021f) * x_0 + vec3<f32>(0.5899999737739563f)) + vec3<f32>(0.14000000059604645f)), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_aces_hill_0( x_1 : vec3<f32>) -> vec3<f32>
{
    var v_0 : vec3<f32> = (((mat3x3<f32>(0.59719002246856689f, 0.075999997556209564f, 0.028400000184774399f, 0.35457998514175415f, 0.9083399772644043f, 0.1338299959897995f, 0.048229999840259552f, 0.01565999910235405f, 0.83776998519897461f)) * (x_1)));
    return clamp((((mat3x3<f32>(1.6047500371932983f, -0.10208000242710114f, -0.0032699999865144491f, -0.53108000755310059f, 1.1081299781799316f, -0.072760000824928284f, -0.073669999837875366f, -0.0060499999672174454f, 1.0760200023651123f)) * ((v_0 * (v_0 + vec3<f32>(0.024578599259257317f)) - vec3<f32>(9.053700341610238e-05f)) / (v_0 * (vec3<f32>(0.98372900485992432f) * v_0 + vec3<f32>(0.43295100331306458f)) + vec3<f32>(0.23808099329471588f))))), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn tone_khronos_neutral_0( input_3 : vec3<f32>) -> vec3<f32>
{
    var _S138 : f32 = min(input_3.x, min(input_3.y, input_3.z));
    var offset_0 : f32;
    if((_S138 < 0.079999998211860657f))
    {
        offset_0 = _S138 - 6.25f * _S138 * _S138;
    }
    else
    {
        offset_0 = 0.039999999105930328f;
    }
    var color_21 : vec3<f32> = input_3 - vec3<f32>(offset_0);
    var _S139 : f32 = max(color_21.x, max(color_21.y, color_21.z));
    if((_S139 < 0.75999999046325684f))
    {
        return color_21;
    }
    var new_peak_0 : f32 = 1.0f - 0.057600002735853195f / (_S139 + 0.24000000953674316f - 0.75999999046325684f);
    return mix(color_21 * vec3<f32>((new_peak_0 / _S139)), vec3<f32>(new_peak_0), vec3<f32>((1.0f - 1.0f / (0.15000000596046448f * (_S139 - new_peak_0) + 1.0f))));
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
    return select(pow((c_3 + vec3<f32>(0.054999999701976776f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.4000000953674316f)), c_3 / vec3<f32>(12.920000076293945f), (c_3 <= vec3<f32>(0.040449999272823334f)));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_1 : i32) -> vec3<f32>
{
    var _S140 : vec3<f32> = vec3<f32>(0.0f);
    var _S141 : vec3<f32> = vec3<f32>(1.0f);
    var y_0 : vec3<f32> = clamp(shown_0, _S140, _S141);
    if(code_1 == i32(1))
    {
        var _S142 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.4300000667572021f) * _S142 - vec3<f32>(2.5099999904632568f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * _S142 - vec3<f32>(0.029999999329447746f);
        return (- qb_0 - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * _S142), _S140))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S143 : bool;
    if(code_1 == i32(2))
    {
        _S143 = true;
    }
    else
    {
        _S143 = code_1 == i32(3);
    }
    if(_S143)
    {
        var f_1 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.059268690645694733f, 0.0059619010426104069f, 0.31118676066398621f, 0.93143647909164429f, 0.063929013907909393f, 0.045775458216667175f, 0.0092949159443378448f, 0.9301183819770813f)) * (y_0))), _S140, _S141);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_1;
        var qb_1 : vec3<f32> = vec3<f32>(0.024578599259257317f) - vec3<f32>(0.43295100331306458f) * f_1;
        var x_4 : vec3<f32> = (((mat3x3<f32>(1.7647409439086914f, -0.14702785015106201f, -0.036336831748485565f, -0.67577767372131348f, 1.1602514982223511f, -0.16243644058704376f, -0.08896329253911972f, -0.013223660178482533f, 1.1987732648849487f)) * ((- qb_1 + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * - (vec3<f32>(9.053700341610238e-05f) + vec3<f32>(0.23808099329471588f) * f_1), _S140))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_1 == i32(3))
        {
            return x_4 * vec3<f32>(0.60000002384185791f);
        }
        return x_4;
    }
    if(code_1 == i32(4))
    {
        var _S144 : vec3<f32> = min(y_0, vec3<f32>(0.99999898672103882f));
        var _S145 : f32 = max(_S144.x, max(_S144.y, _S144.z));
        var color_22 : vec3<f32>;
        if((_S145 >= 0.75999999046325684f))
        {
            var peak_0 : f32 = 0.057600002735853195f / (1.0f - _S145) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S145) + 1.0f);
            color_22 = (_S144 - vec3<f32>((g_0 * _S145))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S145));
        }
        else
        {
            color_22 = _S144;
        }
        var _S146 : f32 = max(min(color_22.x, min(color_22.y, color_22.z)), 0.0f);
        var _S147 : f32 = _S146 + 0.039999999105930328f;
        var original_0 : f32;
        if((_S146 < 0.039999999105930328f))
        {
            original_0 = sqrt(_S146 / 6.25f);
        }
        else
        {
            original_0 = _S147;
        }
        return color_22 + vec3<f32>((original_0 - _S146));
    }
    return y_0;
}

fn untoned_0( shown_1 : vec3<f32>) -> vec3<f32>
{
    var y_1 : vec3<f32> = clamp(shown_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var y_2 : vec3<f32>;
    if(((frame_0.display_0.z) > 0.5f))
    {
        y_2 = srgb_to_linear_0(y_1);
    }
    else
    {
        y_2 = y_1;
    }
    return untone_curve_0(y_2, i32(frame_0.display_0.y + 0.5f));
}

fn displayed_x3d_0( color_23 : vec3<f32>) -> vec3<f32>
{
    var hdr_0 : bool = ((frame_0.extras_0.w) > 0.5f);
    if(((frame_0.ambient_0.w) > 0.5f))
    {
        if(hdr_0)
        {
            return color_23 * vec3<f32>(frame_0.display_0.x);
        }
        return clamp(frame_tone_curve_0(color_23 * vec3<f32>(frame_0.display_0.x)), vec3<f32>(0.0f), vec3<f32>(1.0f));
    }
    if(hdr_0)
    {
        return untoned_0(color_23);
    }
    return color_23;
}

struct pixelOutput_1
{
    @location(0) output_2 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) color_24 : vec3<f32>,
};

@fragment
fn background_fragment( _S148 : pixelInput_0, @invariant @builtin(position) clip_5 : vec4<f32>) -> pixelOutput_1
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S150 : pixelOutput_1 = pixelOutput_1( vec4<f32>(displayed_x3d_0(_S148.color_24), object_0.base_color_0.w) );
    return _S150;
}

struct FaceOutput_0
{
    @invariant @builtin(position) clip_6 : vec4<f32>,
    @location(0) uv_19 : vec2<f32>,
};

struct vertexInput_12
{
    @location(0) position_25 : vec3<f32>,
    @location(1) uv_20 : vec2<f32>,
};

@vertex
fn face_vertex( _S151 : vertexInput_12) -> FaceOutput_0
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var result_8 : FaceOutput_0;
    result_8.clip_6 = far_clip_0(_S151.position_25);
    result_8.uv_19 = _S151.uv_20;
    return result_8;
}

struct pixelOutput_2
{
    @location(0) output_3 : vec4<f32>,
};

struct pixelInput_1
{
    @location(0) uv_21 : vec2<f32>,
};

@fragment
fn face_fragment( _S153 : pixelInput_1, @invariant @builtin(position) clip_7 : vec4<f32>) -> pixelOutput_2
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
    var _S154 : array<f32, i32(4)>;
    _S2(&(_S154));
    zone_share_0 = _S154;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var texel_0 : vec4<f32> = (textureSample((base_texture_0), (base_sampler_0), (_S153.uv_21)));
    var _S155 : pixelOutput_2 = pixelOutput_2( vec4<f32>(displayed_x3d_0(texel_0.xyz), texel_0.w) );
    return _S155;
}

struct PanoramaOutput_0
{
    @invariant @builtin(position) clip_8 : vec4<f32>,
    @location(0) direction_4 : vec3<f32>,
};

struct vertexInput_13
{
    @location(0) position_26 : vec3<f32>,
};

@vertex
fn panorama_vertex( _S156 : vertexInput_13) -> PanoramaOutput_0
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
    var _S157 : array<f32, i32(4)>;
    _S2(&(_S157));
    zone_share_0 = _S157;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var result_9 : PanoramaOutput_0;
    result_9.clip_8 = far_clip_0(_S156.position_26);
    result_9.direction_4 = _S156.position_26;
    return result_9;
}

fn srgb_encode_0( value_0 : vec3<f32>) -> vec3<f32>
{
    var c_4 : vec3<f32> = clamp(value_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(vec3<f32>(1.0549999475479126f) * pow(c_4, vec3<f32>(0.4166666567325592f)) - vec3<f32>(0.054999999701976776f), c_4 * vec3<f32>(12.920000076293945f), (c_4 <= vec3<f32>(0.0031308000907301903f)));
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
fn panorama_fragment( _S158 : pixelInput_2, @invariant @builtin(position) clip_9 : vec4<f32>) -> pixelOutput_3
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var d_1 : vec3<f32> = normalize(_S158.direction_5);
    var color_25 : vec3<f32> = (textureSample((base_texture_0), (base_sampler_0), (vec2<f32>(atan2(d_1.z, d_1.x) * 0.15915490686893463f + 0.5f, acos(clamp(d_1.y, -1.0f, 1.0f)) * 0.31830987334251404f)))).xyz * vec3<f32>(object_0.params_0.x);
    var color_26 : vec3<f32>;
    if(((frame_0.extras_0.w) <= 0.5f))
    {
        var color_27 : vec3<f32> = frame_tone_curve_0(color_25);
        if(((frame_0.display_0.z) > 0.5f))
        {
            color_26 = srgb_encode_0(color_27);
        }
        else
        {
            color_26 = clamp(color_27, vec3<f32>(0.0f), vec3<f32>(1.0f));
        }
    }
    else
    {
        color_26 = color_25;
    }
    var _S160 : pixelOutput_3 = pixelOutput_3( vec4<f32>(color_26, 1.0f) );
    return _S160;
}

struct LineOutput_0
{
    @invariant @builtin(position) clip_10 : vec4<f32>,
    @location(0) color_28 : vec3<f32>,
    @location(1) eye_3 : vec3<f32>,
    @location(2) local_3 : vec3<f32>,
};

struct vertexInput_14
{
    @location(0) position_27 : vec3<f32>,
    @location(1) color_29 : vec3<f32>,
};

@vertex
fn line_vertex( _S161 : vertexInput_14) -> LineOutput_0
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var placed_2 : vec4<f32> = (((vec4<f32>(_S161.position_27, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var result_10 : LineOutput_0;
    result_10.clip_10 = (((placed_2) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    result_10.color_28 = _S161.color_29;
    result_10.eye_3 = placed_2.xyz;
    result_10.local_3 = _S161.position_27;
    return result_10;
}

fn point_square_0( corner_9 : u32,  position_28 : vec3<f32>) -> vec4<f32>
{
    var placed_3 : vec4<f32> = (((vec4<f32>(position_28, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]))));
    return square_corner_0(corner_9, (((placed_3) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)])))), length(placed_3.xyz), object_0.emissive_0.xyz, object_0.params_0.xyz);
}

struct vertexInput_15
{
    @location(0) position_29 : vec3<f32>,
    @location(1) color_30 : vec3<f32>,
};

@vertex
fn point_vertex( _S163 : vertexInput_15, @builtin(vertex_index) corner_10 : u32) -> LineOutput_0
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
    var _S164 : array<f32, i32(4)>;
    _S2(&(_S164));
    zone_share_0 = _S164;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var result_11 : LineOutput_0;
    result_11.clip_10 = point_square_0(corner_10, _S163.position_29);
    result_11.color_28 = _S163.color_30;
    result_11.eye_3 = (((vec4<f32>(_S163.position_29, 1.0f)) * (mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))).xyz;
    result_11.local_3 = _S163.position_29;
    return result_11;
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
    loop
    {
        if((plane_0 < plane_count_0))
        {
        }
        else
        {
            break;
        }
        if(((dot(state_2.planes_0[plane_0], vec4<f32>(local_4, 1.0f))) < 0.0f))
        {
            discard;
        }
        plane_0 = plane_0 + u32(1);
    }
    return;
}

fn fog_mode_0() -> i32
{
    if((local_fog_mode_0 > 0.5f))
    {
        return i32(local_fog_mode_0 + 0.5f) - i32(1);
    }
    return i32(frame_0.extras_0.x + 0.5f);
}

fn fog_colour_density_0() -> vec4<f32>
{
    if((local_fog_mode_0 > 0.5f))
    {
        return local_fog_0;
    }
    return frame_0.fog_0;
}

fn x3d_fogged_0( color_31 : vec3<f32>,  eye_distance_0 : f32) -> vec3<f32>
{
    var mode_1 : i32 = fog_mode_0();
    var fog_state_0 : vec4<f32> = fog_colour_density_0();
    var density_0 : f32 = fog_state_0.w;
    var _S165 : bool;
    if((mode_1 <= i32(0)))
    {
        _S165 = true;
    }
    else
    {
        _S165 = (density_0 <= 0.0f);
    }
    if(_S165)
    {
        return color_31;
    }
    if(has_fog_depth_0)
    {
        return mix(color_31, fog_state_0.xyz, vec3<f32>(clamp(vertex_fog_depth_0, 0.0f, 1.0f)));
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
            if((clear_0 > 0.0f))
            {
                fog_2 = 1.0f - exp(- reach_0 / max(clear_0, 9.99999997475242708e-07f));
            }
            else
            {
                fog_2 = 1.0f;
            }
        }
    }
    return mix(color_31, fog_state_0.xyz, vec3<f32>(clamp(fog_2, 0.0f, 1.0f)));
}

struct pixelOutput_4
{
    @location(0) output_5 : vec4<f32>,
};

struct pixelInput_3
{
    @location(0) color_32 : vec3<f32>,
    @location(1) eye_4 : vec3<f32>,
    @location(2) local_5 : vec3<f32>,
};

fn clip_by_planes_1( _S166 : u32,  _S167 : u32,  _S168 : vec3<f32>)
{
    var plane_1 : u32 = u32(0);
    loop
    {
        if((plane_1 < _S167))
        {
        }
        else
        {
            break;
        }
        if(((dot(draw_states_0[_S166].planes_0[plane_1], vec4<f32>(_S168, 1.0f))) < 0.0f))
        {
            discard;
        }
        plane_1 = plane_1 + u32(1);
    }
    return;
}

@fragment
fn line_fragment( _S169 : pixelInput_3, @invariant @builtin(position) clip_11 : vec4<f32>) -> pixelOutput_4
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S171 : u32 = u32(object_0.scope_0.y + 0.5f);
        if(((FEATURES_0 & (u32(2)))) != u32(0))
        {
            clip_by_planes_1(_S171, u32(draw_states_0[_S171].flags_1.z + 0.5f), _S169.local_5);
        }
        local_fog_mode_0 = draw_states_0[_S171].flags_1.x;
        local_fog_0 = draw_states_0[_S171].fog_1;
    }
    var _S172 : pixelOutput_4 = pixelOutput_4( vec4<f32>(displayed_x3d_0(x3d_fogged_0(_S169.color_32, length(_S169.eye_4))), 1.0f) );
    return _S172;
}

fn caster_clip_0( position_30 : vec3<f32>) -> vec4<f32>
{
    return (((vec4<f32>(position_30, 1.0f)) * ((((mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)])))))));
}

struct vertexOutput_1
{
    @invariant @builtin(position) output_6 : vec4<f32>,
};

struct vertexInput_16
{
    @location(0) position_31 : vec3<f32>,
};

@vertex
fn shadow_vertex( _S173 : vertexInput_16) -> vertexOutput_1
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
    var _S174 : array<f32, i32(4)>;
    _S2(&(_S174));
    zone_share_0 = _S174;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S175 : vertexOutput_1 = vertexOutput_1( caster_clip_0(_S173.position_31) );
    return _S175;
}

struct vertexOutput_2
{
    @invariant @builtin(position) output_7 : vec4<f32>,
};

struct vertexInput_17
{
    @location(0) position_32 : vec3<f32>,
};

@vertex
fn shadow_instanced_vertex( _S176 : vertexInput_17, @builtin(instance_index) instance_8 : u32) -> vertexOutput_2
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S178 : CasterView_std430_0 = caster_views_0[instance_8];
    var _S179 : vertexOutput_2 = vertexOutput_2( (((vec4<f32>(_S176.position_32, 1.0f)) * ((((mat4x4<f32>(_S178.view_0.data_2[i32(0)][i32(0)], _S178.view_0.data_2[i32(1)][i32(0)], _S178.view_0.data_2[i32(2)][i32(0)], _S178.view_0.data_2[i32(3)][i32(0)], _S178.view_0.data_2[i32(0)][i32(1)], _S178.view_0.data_2[i32(1)][i32(1)], _S178.view_0.data_2[i32(2)][i32(1)], _S178.view_0.data_2[i32(3)][i32(1)], _S178.view_0.data_2[i32(0)][i32(2)], _S178.view_0.data_2[i32(1)][i32(2)], _S178.view_0.data_2[i32(2)][i32(2)], _S178.view_0.data_2[i32(3)][i32(2)], _S178.view_0.data_2[i32(0)][i32(3)], _S178.view_0.data_2[i32(1)][i32(3)], _S178.view_0.data_2[i32(2)][i32(3)], _S178.view_0.data_2[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))))))) );
    return _S179;
}

struct vertexOutput_3
{
    @invariant @builtin(position) output_8 : vec4<f32>,
};

struct vertexInput_18
{
    @location(0) position_33 : vec3<f32>,
    @location(7) joints_8 : vec4<f32>,
    @location(8) weights_8 : vec4<f32>,
};

@vertex
fn shadow_skinned_instanced_vertex( _S180 : vertexInput_18, @builtin(instance_index) instance_9 : u32) -> vertexOutput_3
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
    var _S181 : array<f32, i32(4)>;
    _S2(&(_S181));
    zone_share_0 = _S181;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var record_0 : CasterView_std430_0 = caster_views_0[instance_9];
    var _S182 : f32 = record_0.joint_0.x;
    var posed_2 : vec3<f32>;
    if((_S182 > 0.0f))
    {
        posed_2 = (((vec4<f32>(_S180.position_33, 1.0f)) * (skin_of_0(_S180.joints_8, _S180.weights_8, u32(_S182) - u32(1))))).xyz;
    }
    else
    {
        posed_2 = _S180.position_33;
    }
    var _S183 : vertexOutput_3 = vertexOutput_3( (((vec4<f32>(posed_2, 1.0f)) * ((((mat4x4<f32>(record_0.view_0.data_2[i32(0)][i32(0)], record_0.view_0.data_2[i32(1)][i32(0)], record_0.view_0.data_2[i32(2)][i32(0)], record_0.view_0.data_2[i32(3)][i32(0)], record_0.view_0.data_2[i32(0)][i32(1)], record_0.view_0.data_2[i32(1)][i32(1)], record_0.view_0.data_2[i32(2)][i32(1)], record_0.view_0.data_2[i32(3)][i32(1)], record_0.view_0.data_2[i32(0)][i32(2)], record_0.view_0.data_2[i32(1)][i32(2)], record_0.view_0.data_2[i32(2)][i32(2)], record_0.view_0.data_2[i32(3)][i32(2)], record_0.view_0.data_2[i32(0)][i32(3)], record_0.view_0.data_2[i32(1)][i32(3)], record_0.view_0.data_2[i32(2)][i32(3)], record_0.view_0.data_2[i32(3)][i32(3)])) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))))))) );
    return _S183;
}

fn posed_position_0( position_34 : vec3<f32>,  joints_9 : vec4<f32>,  weights_9 : vec4<f32>) -> vec3<f32>
{
    if(((object_0.scope_0.w) > 0.0f))
    {
        return (((vec4<f32>(position_34, 1.0f)) * (skin_of_0(joints_9, weights_9, u32(object_0.scope_0.w) - u32(1))))).xyz;
    }
    return position_34;
}

struct vertexOutput_4
{
    @invariant @builtin(position) output_9 : vec4<f32>,
};

struct vertexInput_19
{
    @location(0) position_35 : vec3<f32>,
    @location(7) joints_10 : vec4<f32>,
    @location(8) weights_10 : vec4<f32>,
};

@vertex
fn shadow_skinned_vertex( _S184 : vertexInput_19) -> vertexOutput_4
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S186 : vertexOutput_4 = vertexOutput_4( caster_clip_0(posed_position_0(_S184.position_35, _S184.joints_10, _S184.weights_10)) );
    return _S186;
}

struct vertexOutput_5
{
    @invariant @builtin(position) output_10 : vec4<f32>,
};

struct vertexInput_20
{
    @location(0) position_36 : vec3<f32>,
};

@vertex
fn shadow_waved_vertex( _S187 : vertexInput_20) -> vertexOutput_5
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
    var _S188 : array<f32, i32(4)>;
    _S2(&(_S188));
    zone_share_0 = _S188;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var state_3 : u32 = u32(object_0.scope_0.y + 0.5f);
    var _S189 : vertexOutput_5 = vertexOutput_5( caster_clip_0(waved_0(_S187.position_36, vec3<f32>(0.0f, 1.0f, 0.0f), draw_states_0[state_3].wave0_0, draw_states_0[state_3].wave1_0, draw_states_0[state_3].wave2_0, draw_states_0[state_3].wave3_0).position_5) );
    return _S189;
}

struct ShadowClipped_0
{
    @invariant @builtin(position) clip_12 : vec4<f32>,
    @location(0) local_6 : vec3<f32>,
};

fn shadow_clipped_0( position_37 : vec3<f32>) -> ShadowClipped_0
{
    var result_12 : ShadowClipped_0;
    result_12.clip_12 = caster_clip_0(position_37);
    result_12.local_6 = position_37;
    return result_12;
}

struct vertexInput_21
{
    @location(0) position_38 : vec3<f32>,
};

@vertex
fn shadow_clipped_vertex( _S190 : vertexInput_21) -> ShadowClipped_0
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
    var _S191 : array<f32, i32(4)>;
    _S2(&(_S191));
    zone_share_0 = _S191;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return shadow_clipped_0(_S190.position_38);
}

struct vertexInput_22
{
    @location(0) position_39 : vec3<f32>,
    @location(7) joints_11 : vec4<f32>,
    @location(8) weights_11 : vec4<f32>,
};

@vertex
fn shadow_skinned_clipped_vertex( _S192 : vertexInput_22) -> ShadowClipped_0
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return shadow_clipped_0(posed_position_0(_S192.position_39, _S192.joints_11, _S192.weights_11));
}

struct pixelInput_4
{
    @location(0) local_7 : vec3<f32>,
};

@fragment
fn shadow_clipped_fragment( _S194 : pixelInput_4, @invariant @builtin(position) clip_13 : vec4<f32>)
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
    var _S195 : array<f32, i32(4)>;
    _S2(&(_S195));
    zone_share_0 = _S195;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S196 : u32 = u32(object_0.scope_0.y + 0.5f);
    clip_by_planes_1(_S196, u32(draw_states_0[_S196].flags_1.z + 0.5f), _S194.local_7);
    return;
}

struct vertexOutput_6
{
    @invariant @builtin(position) output_11 : vec4<f32>,
};

struct vertexInput_23
{
    @location(0) position_40 : vec3<f32>,
};

@vertex
fn shadow_point_vertex( _S197 : vertexInput_23, @builtin(vertex_index) corner_11 : u32) -> vertexOutput_6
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
    var _S198 : array<f32, i32(4)>;
    _S2(&(_S198));
    zone_share_0 = _S198;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S199 : vertexOutput_6 = vertexOutput_6( point_square_0(corner_11, _S197.position_40) );
    return _S199;
}

struct vertexOutput_7
{
    @invariant @builtin(position) output_12 : vec4<f32>,
};

struct vertexInput_24
{
    @location(0) position_41 : vec3<f32>,
};

@vertex
fn pick_line_vertex( _S200 : vertexInput_24) -> vertexOutput_7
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S202 : vertexOutput_7 = vertexOutput_7( caster_clip_0(_S200.position_41) );
    return _S202;
}

struct vertexOutput_8
{
    @invariant @builtin(position) output_13 : vec4<f32>,
};

struct vertexInput_25
{
    @location(0) position_42 : vec3<f32>,
};

@vertex
fn pick_point_vertex( _S203 : vertexInput_25, @builtin(vertex_index) corner_12 : u32) -> vertexOutput_8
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
    var _S204 : array<f32, i32(4)>;
    _S2(&(_S204));
    zone_share_0 = _S204;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S205 : vertexOutput_8 = vertexOutput_8( point_square_0(corner_12, _S203.position_42) );
    return _S205;
}

fn previous_clip_0( model_view_1 : mat4x4<f32>,  position_43 : vec3<f32>) -> vec4<f32>
{
    return ((((((vec4<f32>(position_43, 1.0f)) * (model_view_1)))) * (mat4x4<f32>(motion_table_0[u32(1)].data_2[i32(0)][i32(0)], motion_table_0[u32(1)].data_2[i32(1)][i32(0)], motion_table_0[u32(1)].data_2[i32(2)][i32(0)], motion_table_0[u32(1)].data_2[i32(3)][i32(0)], motion_table_0[u32(1)].data_2[i32(0)][i32(1)], motion_table_0[u32(1)].data_2[i32(1)][i32(1)], motion_table_0[u32(1)].data_2[i32(2)][i32(1)], motion_table_0[u32(1)].data_2[i32(3)][i32(1)], motion_table_0[u32(1)].data_2[i32(0)][i32(2)], motion_table_0[u32(1)].data_2[i32(1)][i32(2)], motion_table_0[u32(1)].data_2[i32(2)][i32(2)], motion_table_0[u32(1)].data_2[i32(3)][i32(2)], motion_table_0[u32(1)].data_2[i32(0)][i32(3)], motion_table_0[u32(1)].data_2[i32(1)][i32(3)], motion_table_0[u32(1)].data_2[i32(2)][i32(3)], motion_table_0[u32(1)].data_2[i32(3)][i32(3)]))));
}

fn with_previous_0( placed_4 : VertexOutput_0,  model_view_2 : mat4x4<f32>,  position_44 : vec3<f32>) -> VertexOutput_0
{
    var result_13 : VertexOutput_0 = placed_4;
    result_13.previous_0 = previous_clip_0(model_view_2, position_44);
    return result_13;
}

struct vertexInput_26
{
    @location(0) position_45 : vec3<f32>,
    @location(1) normal_26 : vec3<f32>,
    @location(2) uv_22 : vec2<f32>,
    @location(3) color_33 : vec4<f32>,
};

@vertex
fn vertex_motion( _S206 : vertexInput_26, @builtin(instance_index) instance_10 : u32) -> VertexOutput_0
{
    var _S207 : VertexInput_0 = VertexInput_0( _S206.position_45, _S206.normal_26, _S206.uv_22, _S206.color_33 );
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return with_previous_0(place_0(plain_input_0(_S207), instance_10), mat4x4<f32>(motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_10].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_10].data_2[i32(3)][i32(3)]), _S206.position_45);
}

struct vertexInput_27
{
    @location(0) position_46 : vec3<f32>,
    @location(1) normal_27 : vec3<f32>,
    @location(2) uv_23 : vec2<f32>,
    @location(3) color_34 : vec4<f32>,
    @location(4) tangent_14 : vec4<f32>,
    @location(5) uv1_12 : vec2<f32>,
    @location(6) uv3_12 : vec4<f32>,
    @location(9) fog_depth_12 : f32,
};

@vertex
fn vertex_motion_mapped( _S209 : vertexInput_27, @builtin(instance_index) instance_11 : u32) -> VertexOutput_0
{
    var _S210 : MappedInput_0 = MappedInput_0( _S209.position_46, _S209.normal_27, _S209.uv_23, _S209.color_34, _S209.tangent_14, _S209.uv1_12, _S209.uv3_12, _S209.fog_depth_12 );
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
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return with_previous_0(place_0(_S210, instance_11), mat4x4<f32>(motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_11].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_11].data_2[i32(3)][i32(3)]), _S209.position_46);
}

fn previous_skin_0( joints_12 : vec4<f32>,  weights_12 : vec4<f32>,  first_1 : u32) -> mat4x4<f32>
{
    var _S212 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_12.x)].data_2[i32(3)][i32(3)]);
    var _S213 : mat4x4<f32> = mat4x4<f32>(weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x, weights_12.x);
    var _S214 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_12.y)].data_2[i32(3)][i32(3)]);
    var _S215 : mat4x4<f32> = mat4x4<f32>(weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y, weights_12.y);
    var _S216 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_12.z)].data_2[i32(3)][i32(3)]);
    var _S217 : mat4x4<f32> = mat4x4<f32>(weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z, weights_12.z);
    var _S218 : mat4x4<f32> = mat4x4<f32>(previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(0)][i32(0)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(1)][i32(0)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(2)][i32(0)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(3)][i32(0)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(0)][i32(1)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(1)][i32(1)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(2)][i32(1)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(3)][i32(1)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(0)][i32(2)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(1)][i32(2)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(2)][i32(2)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(3)][i32(2)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(0)][i32(3)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(1)][i32(3)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(2)][i32(3)], previous_palette_0[first_1 + u32(joints_12.w)].data_2[i32(3)][i32(3)]);
    var _S219 : mat4x4<f32> = mat4x4<f32>(weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w, weights_12.w);
    return mat4x4<f32>(_S213[0] * _S212[0], _S213[1] * _S212[1], _S213[2] * _S212[2], _S213[3] * _S212[3]) + mat4x4<f32>(_S215[0] * _S214[0], _S215[1] * _S214[1], _S215[2] * _S214[2], _S215[3] * _S214[3]) + mat4x4<f32>(_S217[0] * _S216[0], _S217[1] * _S216[1], _S217[2] * _S216[2], _S217[3] * _S216[3]) + mat4x4<f32>(_S219[0] * _S218[0], _S219[1] * _S218[1], _S219[2] * _S218[2], _S219[3] * _S218[3]);
}

struct vertexInput_28
{
    @location(0) position_47 : vec3<f32>,
    @location(1) normal_28 : vec3<f32>,
    @location(2) uv_24 : vec2<f32>,
    @location(3) color_35 : vec4<f32>,
    @location(4) tangent_15 : vec4<f32>,
    @location(5) uv1_13 : vec2<f32>,
    @location(6) uv3_13 : vec4<f32>,
    @location(9) fog_depth_13 : f32,
    @location(7) joints_13 : vec4<f32>,
    @location(8) weights_13 : vec4<f32>,
};

fn previous_pose_0( _S220 : SkinnedInput_0) -> vec3<f32>
{
    var _S221 : f32 = object_0.scope_0.w;
    if((_S221 > 0.0f))
    {
        return (((vec4<f32>(_S220.position_18, 1.0f)) * (previous_skin_0(_S220.joints_2, _S220.weights_2, u32(_S221) - u32(1))))).xyz;
    }
    return _S220.position_18;
}

@vertex
fn vertex_motion_skinned( _S222 : vertexInput_28, @builtin(instance_index) instance_12 : u32) -> VertexOutput_0
{
    var _S223 : SkinnedInput_0 = SkinnedInput_0( _S222.position_47, _S222.normal_28, _S222.uv_24, _S222.color_35, _S222.tangent_15, _S222.uv1_13, _S222.uv3_13, _S222.fog_depth_13, _S222.joints_13, _S222.weights_13 );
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
    var _S224 : array<f32, i32(4)>;
    _S2(&(_S224));
    zone_share_0 = _S224;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return with_previous_0(place_0(pose_of_0(_S223), instance_12), mat4x4<f32>(motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_12].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_12].data_2[i32(3)][i32(3)]), previous_pose_0(_S223));
}

struct vertexInput_29
{
    @location(0) position_48 : vec3<f32>,
    @location(1) normal_29 : vec3<f32>,
    @location(2) uv_25 : vec2<f32>,
    @location(3) color_36 : vec4<f32>,
};

@vertex
fn vertex_motion_instanced( _S225 : vertexInput_29, @builtin(instance_index) instance_13 : u32) -> VertexOutput_0
{
    var _S226 : VertexInput_0 = VertexInput_0( _S225.position_48, _S225.normal_29, _S225.uv_25, _S225.color_36 );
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
    var _S227 : array<f32, i32(4)>;
    _S2(&(_S227));
    zone_share_0 = _S227;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return with_previous_0(place_1(plain_input_0(_S226), instance_13, instance_13), mat4x4<f32>(instance_before_0[instance_13].data_2[i32(0)][i32(0)], instance_before_0[instance_13].data_2[i32(1)][i32(0)], instance_before_0[instance_13].data_2[i32(2)][i32(0)], instance_before_0[instance_13].data_2[i32(3)][i32(0)], instance_before_0[instance_13].data_2[i32(0)][i32(1)], instance_before_0[instance_13].data_2[i32(1)][i32(1)], instance_before_0[instance_13].data_2[i32(2)][i32(1)], instance_before_0[instance_13].data_2[i32(3)][i32(1)], instance_before_0[instance_13].data_2[i32(0)][i32(2)], instance_before_0[instance_13].data_2[i32(1)][i32(2)], instance_before_0[instance_13].data_2[i32(2)][i32(2)], instance_before_0[instance_13].data_2[i32(3)][i32(2)], instance_before_0[instance_13].data_2[i32(0)][i32(3)], instance_before_0[instance_13].data_2[i32(1)][i32(3)], instance_before_0[instance_13].data_2[i32(2)][i32(3)], instance_before_0[instance_13].data_2[i32(3)][i32(3)]), _S225.position_48);
}

struct vertexInput_30
{
    @location(0) position_49 : vec3<f32>,
    @location(1) normal_30 : vec3<f32>,
    @location(2) uv_26 : vec2<f32>,
    @location(3) color_37 : vec4<f32>,
    @location(4) tangent_16 : vec4<f32>,
    @location(5) uv1_14 : vec2<f32>,
    @location(6) uv3_14 : vec4<f32>,
    @location(9) fog_depth_14 : f32,
};

@vertex
fn vertex_motion_instanced_mapped( _S228 : vertexInput_30, @builtin(instance_index) instance_14 : u32) -> VertexOutput_0
{
    var _S229 : MappedInput_0 = MappedInput_0( _S228.position_49, _S228.normal_30, _S228.uv_26, _S228.color_37, _S228.tangent_16, _S228.uv1_14, _S228.uv3_14, _S228.fog_depth_14 );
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
    var _S230 : array<f32, i32(4)>;
    _S2(&(_S230));
    zone_share_0 = _S230;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return with_previous_0(place_1(_S229, instance_14, instance_14), mat4x4<f32>(instance_before_0[instance_14].data_2[i32(0)][i32(0)], instance_before_0[instance_14].data_2[i32(1)][i32(0)], instance_before_0[instance_14].data_2[i32(2)][i32(0)], instance_before_0[instance_14].data_2[i32(3)][i32(0)], instance_before_0[instance_14].data_2[i32(0)][i32(1)], instance_before_0[instance_14].data_2[i32(1)][i32(1)], instance_before_0[instance_14].data_2[i32(2)][i32(1)], instance_before_0[instance_14].data_2[i32(3)][i32(1)], instance_before_0[instance_14].data_2[i32(0)][i32(2)], instance_before_0[instance_14].data_2[i32(1)][i32(2)], instance_before_0[instance_14].data_2[i32(2)][i32(2)], instance_before_0[instance_14].data_2[i32(3)][i32(2)], instance_before_0[instance_14].data_2[i32(0)][i32(3)], instance_before_0[instance_14].data_2[i32(1)][i32(3)], instance_before_0[instance_14].data_2[i32(2)][i32(3)], instance_before_0[instance_14].data_2[i32(3)][i32(3)]), _S228.position_49);
}

struct vertexInput_31
{
    @location(0) position_50 : vec3<f32>,
    @location(1) normal_31 : vec3<f32>,
    @location(2) uv_27 : vec2<f32>,
    @location(3) color_38 : vec4<f32>,
    @location(4) tangent_17 : vec4<f32>,
    @location(5) uv1_15 : vec2<f32>,
    @location(6) uv3_15 : vec4<f32>,
    @location(9) fog_depth_15 : f32,
    @location(7) joints_14 : vec4<f32>,
    @location(8) weights_14 : vec4<f32>,
};

fn previous_pose_1( _S231 : SkinnedInput_0,  _S232 : u32) -> vec3<f32>
{
    var _S233 : f32 = instances_0[_S232].scope_0.w;
    if((_S233 > 0.0f))
    {
        return (((vec4<f32>(_S231.position_18, 1.0f)) * (previous_skin_0(_S231.joints_2, _S231.weights_2, u32(_S233) - u32(1))))).xyz;
    }
    return _S231.position_18;
}

@vertex
fn vertex_motion_skinned_instanced( _S234 : vertexInput_31, @builtin(instance_index) instance_15 : u32) -> VertexOutput_0
{
    var _S235 : SkinnedInput_0 = SkinnedInput_0( _S234.position_50, _S234.normal_31, _S234.uv_27, _S234.color_38, _S234.tangent_17, _S234.uv1_15, _S234.uv3_15, _S234.fog_depth_15, _S234.joints_14, _S234.weights_14 );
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
    var _S236 : array<f32, i32(4)>;
    _S2(&(_S236));
    zone_share_0 = _S236;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return with_previous_0(place_1(pose_of_1(_S235, instance_15), instance_15, instance_15), mat4x4<f32>(instance_before_0[instance_15].data_2[i32(0)][i32(0)], instance_before_0[instance_15].data_2[i32(1)][i32(0)], instance_before_0[instance_15].data_2[i32(2)][i32(0)], instance_before_0[instance_15].data_2[i32(3)][i32(0)], instance_before_0[instance_15].data_2[i32(0)][i32(1)], instance_before_0[instance_15].data_2[i32(1)][i32(1)], instance_before_0[instance_15].data_2[i32(2)][i32(1)], instance_before_0[instance_15].data_2[i32(3)][i32(1)], instance_before_0[instance_15].data_2[i32(0)][i32(2)], instance_before_0[instance_15].data_2[i32(1)][i32(2)], instance_before_0[instance_15].data_2[i32(2)][i32(2)], instance_before_0[instance_15].data_2[i32(3)][i32(2)], instance_before_0[instance_15].data_2[i32(0)][i32(3)], instance_before_0[instance_15].data_2[i32(1)][i32(3)], instance_before_0[instance_15].data_2[i32(2)][i32(3)], instance_before_0[instance_15].data_2[i32(3)][i32(3)]), previous_pose_1(_S235, instance_15));
}

fn wire_line_corner_0( index_5 : u32) -> u32
{
    return (index_5 % u32(6) / u32(2) + index_5 % u32(2)) % u32(3);
}

fn wire_motion_0( face_9 : u32,  corner_13 : u32,  instance_16 : u32) -> VertexOutput_0
{
    return with_previous_0(wire_vertex_0(face_9, corner_13), mat4x4<f32>(motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_16].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_16].data_2[i32(3)][i32(3)]), wire_position_0(face_9, corner_13));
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
    var _S237 : array<f32, i32(4)>;
    _S2(&(_S237));
    zone_share_0 = _S237;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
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
    var _S238 : array<f32, i32(4)>;
    _S2(&(_S238));
    zone_share_0 = _S238;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return wire_motion_0(index_7 / u32(3), index_7 % u32(3), instance_18);
}

fn wire_previous_position_0( face_10 : u32,  corner_14 : u32) -> vec3<f32>
{
    var position_51 : vec3<f32> = wire_position_0(face_10, corner_14);
    if(((object_0.scope_0.w) <= 0.0f))
    {
        return position_51;
    }
    var joints_15 : vec4<f32>;
    var weights_15 : vec4<f32>;
    wire_joints_0(wire_indices_0[u32(3) * face_10 + corner_14], &(joints_15), &(weights_15));
    return (((vec4<f32>(position_51, 1.0f)) * (previous_skin_0(joints_15, weights_15, u32(object_0.scope_0.w) - u32(1))))).xyz;
}

fn wire_skinned_motion_0( face_11 : u32,  corner_15 : u32,  instance_19 : u32) -> VertexOutput_0
{
    return with_previous_0(wire_posed_vertex_0(face_11, corner_15), mat4x4<f32>(motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(0)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(1)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(2)], motion_table_0[u32(2) + instance_19].data_2[i32(0)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(1)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(2)][i32(3)], motion_table_0[u32(2) + instance_19].data_2[i32(3)][i32(3)]), wire_previous_position_0(face_11, corner_15));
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
    var _S239 : array<f32, i32(4)>;
    _S2(&(_S239));
    zone_share_0 = _S239;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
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
    var _S240 : array<f32, i32(4)>;
    _S2(&(_S240));
    zone_share_0 = _S240;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    return wire_skinned_motion_0(index_9 / u32(3), index_9 % u32(3), instance_21);
}

fn omitted_0( bit_0 : u32) -> bool
{
    return ((FEATURES_0 & (bit_0))) != u32(0);
}

fn DrawState_x24init_0( fog_3 : vec4<f32>,  flags_3 : vec4<f32>,  grid_ambient_1 : vec4<f32>,  grid_directional_1 : vec4<f32>,  grid_direction_1 : vec4<f32>,  planes_1 : array<vec4<f32>, i32(8)>,  wave0_3 : vec4<f32>,  wave1_3 : vec4<f32>,  wave2_3 : vec4<f32>,  wave3_3 : vec4<f32>,  card_3 : vec4<f32>) -> DrawState_0
{
    var _S241 : DrawState_0;
    _S241.fog_1 = fog_3;
    _S241.flags_1 = flags_3;
    _S241.grid_ambient_0 = grid_ambient_1;
    _S241.grid_directional_0 = grid_directional_1;
    _S241.grid_direction_0 = grid_direction_1;
    _S241.planes_0 = planes_1;
    _S241.wave0_0 = wave0_3;
    _S241.wave1_0 = wave1_3;
    _S241.wave2_0 = wave2_3;
    _S241.wave3_0 = wave3_3;
    _S241.card_0 = card_3;
    return _S241;
}

fn ibl_mode_0() -> f32
{
    if(environment_scoped_out_0)
    {
        return 0.0f;
    }
    return frame_0.ibl_0.x;
}

fn zone_distance_0( i_2 : u32,  p_2 : vec3<f32>) -> f32
{
    var s_0 : vec4<f32> = zone_states_0[zone_slot_0].shape_0[i_2];
    var kind_1 : i32 = i32(zone_states_0[zone_slot_0].kinds_0[i_2] + 0.5f);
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
        var _S242 : vec3<f32> = s_0.xyz;
        var k0_0 : f32 = length(p_2 / _S242);
        var k1_0 : f32 = length(p_2 / (_S242 * _S242));
        if((k1_0 > 9.99999997475242708e-07f))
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
        var b_2 : f32 = (r1_0 - r2_0) / max(h_3, 9.99999997475242708e-07f);
        if(((abs(b_2)) >= 1.0f))
        {
            var _S243 : vec2<f32> = q_1;
            if((r1_0 >= r2_0))
            {
                sign_of_0 = 0.0f;
            }
            else
            {
                sign_of_0 = h_3;
            }
            return length(_S243 - vec2<f32>(0.0f, sign_of_0)) - max(r1_0, r2_0);
        }
        var a_2 : f32 = sqrt(1.0f - b_2 * b_2);
        var k_0 : f32 = dot(q_1, vec2<f32>(- b_2, a_2));
        if((k_0 < 0.0f))
        {
            return length(q_1) - r1_0;
        }
        if((k_0 > (a_2 * h_3)))
        {
            return length(q_1 - vec2<f32>(0.0f, h_3)) - r2_0;
        }
        return dot(q_1, vec2<f32>(a_2, b_2)) - r1_0;
    }
    var half_h_0 : f32 = 0.5f * h_3;
    var k1_1 : vec2<f32> = vec2<f32>(r2_0, half_h_0);
    var k2_0 : vec2<f32> = vec2<f32>(r2_0 - r1_0, 2.0f * half_h_0);
    var _S244 : f32 = q_1.x;
    var _S245 : f32 = q_1.x;
    if(((q_1.y) < 0.0f))
    {
        sign_of_0 = r1_0;
    }
    else
    {
        sign_of_0 = r2_0;
    }
    var _S246 : f32 = abs(q_1.y) - half_h_0;
    var ca_0 : vec2<f32> = vec2<f32>(_S244 - min(_S245, sign_of_0), _S246);
    var cb_0 : vec2<f32> = q_1 - k1_1 + k2_0 * vec2<f32>(clamp(dot(k1_1 - q_1, k2_0) / max(dot(k2_0, k2_0), 9.999999960041972e-13f), 0.0f, 1.0f));
    var _S247 : bool;
    if(((cb_0.x) < 0.0f))
    {
        _S247 = (_S246 < 0.0f);
    }
    else
    {
        _S247 = false;
    }
    if(_S247)
    {
        sign_of_0 = -1.0f;
    }
    else
    {
        sign_of_0 = 1.0f;
    }
    return sign_of_0 * sqrt(min(dot(ca_0, ca_0), dot(cb_0, cb_0)));
}

fn zone_weight_0( i_3 : u32,  world_0 : vec3<f32>) -> f32
{
    if(((zone_states_0[zone_slot_0].kinds_0[i_3]) < 0.5f))
    {
        return 1.0f;
    }
    var d_2 : f32 = zone_distance_0(i_3, (((vec4<f32>(world_0, 1.0f)) * (mat4x4<f32>(zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(0)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(1)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(2)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(3)][i32(0)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(0)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(1)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(2)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(3)][i32(1)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(0)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(1)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(2)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(3)][i32(2)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(0)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(1)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(2)][i32(3)], zone_states_0[zone_slot_0].to_local_0.data_3[i_3].data_2[i32(3)][i32(3)])))).xyz);
    var blend_0 : f32 = zone_states_0[zone_slot_0].light_0[i_3].y;
    if((blend_0 <= 0.0f))
    {
        var _S248 : f32;
        if((d_2 <= 0.0020000000949949026f))
        {
            _S248 = 1.0f;
        }
        else
        {
            _S248 = 0.0f;
        }
        return _S248;
    }
    return 1.0f - smoothstep(0.0f, blend_0, d_2);
}

fn zone_shares_0( world_1 : vec3<f32>,  probes_0 : bool)
{
    zone_scene_0 = 1.0f;
    zone_all_0 = 1.0f;
    var _S249 : u32 = u32(zone_states_0[zone_slot_0].count_0.x + 0.5f);
    zone_count_0 = _S249;
    if(_S249 == u32(0))
    {
        return;
    }
    var left_0 : f32 = 1.0f;
    var scene_0 : f32 = 0.0f;
    var own_2 : f32 = 0.0f;
    var k_1 : i32 = i32(3);
    loop
    {
        if((k_1 >= i32(0)))
        {
        }
        else
        {
            break;
        }
        var i_4 : u32 = u32(k_1);
        zone_share_0[i_4] = 0.0f;
        if((i_4 >= zone_count_0))
        {
            k_1 = k_1 - i32(1);
            continue;
        }
        var share_0 : f32 = zone_weight_0(i_4, world_1) * left_0;
        var _S250 : f32 = left_0 - share_0;
        var scaled_0 : f32 = share_0 * zone_states_0[zone_slot_0].light_0[i_4].x;
        var _S251 : f32 = zone_states_0[zone_slot_0].light_0[i_4].z;
        if((_S251 < -1.5f))
        {
            left_0 = _S250;
            k_1 = k_1 - i32(1);
            continue;
        }
        var _S252 : bool;
        if((_S251 < -0.5f))
        {
            _S252 = true;
        }
        else
        {
            _S252 = !probes_0;
        }
        var scene_1 : f32;
        var own_3 : f32;
        if(_S252)
        {
            scene_1 = scene_0 + scaled_0;
            own_3 = own_2;
        }
        else
        {
            zone_share_0[i_4] = scaled_0;
            var _S253 : f32 = own_2 + scaled_0;
            scene_1 = scene_0;
            own_3 = _S253;
        }
        left_0 = _S250;
        scene_0 = scene_1;
        own_2 = own_3;
        k_1 = k_1 - i32(1);
    }
    var _S254 : f32 = scene_0 + left_0;
    zone_scene_0 = _S254;
    zone_all_0 = _S254 + own_2;
    return;
}

fn uv_for_0( channel_0 : u32,  uv0_0 : vec2<f32>,  uv1_16 : vec2<f32>) -> vec2<f32>
{
    var code_2 : u32 = ((((mapping_0.codes_0[channel_0 / u32(6)]) >> ((u32(5) * (channel_0 % u32(6)))))) & (u32(31)));
    var at_7 : vec2<f32>;
    if(((code_2 & (u32(3)))) == u32(1))
    {
        at_7 = uv1_16;
    }
    else
    {
        at_7 = uv0_0;
    }
    var slot_0 : u32 = (code_2 >> (u32(2)));
    if((slot_0 > u32(0)))
    {
        var st_0 : vec3<f32> = vec3<f32>(at_7, 1.0f);
        var _S255 : u32 = u32(2) * slot_0;
        at_7 = vec2<f32>(dot(mapping_0.rows_0[_S255 - u32(2)].xyz, st_0), dot(mapping_0.rows_0[_S255 - u32(1)].xyz, st_0));
    }
    return at_7;
}

fn ext_layer_0( which_0 : u32) -> i32
{
    if(omitted_0(u32(4096)))
    {
        return i32(-1);
    }
    var _S256 : u32 = mapping_0.layers_0.x;
    var word_0 : u32;
    if((which_0 >= u32(12)))
    {
        word_0 = mapping_0.layers_0.w;
    }
    else
    {
        if((which_0 >= u32(6)))
        {
            word_0 = mapping_0.layers_0.y;
        }
        else
        {
            word_0 = _S256;
        }
    }
    return i32((((word_0 >> ((u32(5) * (which_0 % u32(6)))))) & (u32(31)))) - i32(1);
}

fn ext_texel_0( which_1 : u32,  uv0_1 : vec2<f32>,  uv1_17 : vec2<f32>) -> vec4<f32>
{
    var layer_0 : i32 = ext_layer_0(which_1);
    if((layer_0 < i32(0)))
    {
        return vec4<f32>(1.0f);
    }
    var _S257 : vec3<f32> = vec3<f32>(uv_for_0(u32(6) + which_1, uv0_1, uv1_17), f32(layer_0));
    return (textureSampleBias((extension_maps_0), (extension_sampler_0), ((_S257)).xy, i32(((_S257)).z), (frame_0.target_size_0.z)));
}

struct LayerPoint_0
{
     input_4 : VertexOutput_0,
     eye_normal_1 : vec3<f32>,
};

fn LayerPoint_x24init_0( input_5 : VertexOutput_0,  eye_normal_2 : vec3<f32>) -> LayerPoint_0
{
    var _S258 : LayerPoint_0;
    _S258.input_4 = input_5;
    _S258.eye_normal_1 = eye_normal_2;
    return _S258;
}

fn to_world_0( direction_6 : vec3<f32>) -> vec3<f32>
{
    return normalize((((vec4<f32>(direction_6, 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz);
}

fn cube_axis_0( direction_7 : vec3<f32>) -> vec3<f32>
{
    var extent_0 : vec3<f32> = abs(direction_7);
    var _S259 : f32 = extent_0.x;
    var _S260 : f32 = extent_0.y;
    var _S261 : bool;
    if((_S259 >= _S260))
    {
        _S261 = (_S259 >= (extent_0.z));
    }
    else
    {
        _S261 = false;
    }
    if(_S261)
    {
        return vec3<f32>(f32((i32(sign((direction_7.x))))), 0.0f, 0.0f);
    }
    if((_S260 >= (extent_0.z)))
    {
        return vec3<f32>(0.0f, f32((i32(sign((direction_7.y))))), 0.0f);
    }
    return vec3<f32>(0.0f, 0.0f, f32((i32(sign((direction_7.z))))));
}

fn cube_level_0( direction_8 : vec3<f32>,  across_1 : vec3<f32>,  down_0 : vec3<f32>,  size_1 : f32) -> f32
{
    var face_12 : vec3<f32> = cube_axis_0(direction_8);
    var _S262 : f32 = max(dot(direction_8, face_12), 9.99999997475242708e-07f);
    var on_face_0 : vec3<f32> = direction_8 / vec3<f32>(_S262);
    var _S263 : vec3<f32> = across_1 - direction_8;
    var _S264 : vec3<f32> = down_0 - direction_8;
    var _S265 : vec3<f32> = max(abs(_S263 - on_face_0 * vec3<f32>(dot(_S263, face_12))), abs(_S264 - on_face_0 * vec3<f32>(dot(_S264, face_12))));
    return log2(max(max(_S265.x, max(_S265.y, _S265.z)) / _S262 * 0.5f * size_1, 9.99999997475242708e-07f));
}

fn layer_texture_cube_0( slot_1 : u32,  direction_9 : vec3<f32>,  across_2 : vec3<f32>,  down_1 : vec3<f32>) -> vec4<f32>
{
    var at_8 : vec4<f32> = vec4<f32>(direction_9, 0.0f);
    var width_0 : u32;
    var height_2 : u32;
    var cubes_0 : u32;
    {var dim = textureDimensions((layer_cube_0));((width_0)) = dim.x;((height_2)) = dim.y;((cubes_0)) = textureNumLayers((layer_cube_0));};
    var level_0 : f32 = cube_level_0(direction_9, direction_9 + across_2, direction_9 + down_1, f32(width_0));
    if(slot_1 == u32(0))
    {
        return (textureSampleLevel((layer_cube_0), (layer_sampler0_0), ((at_8)).xyz, i32(((at_8)).w), (level_0)));
    }
    if(slot_1 == u32(1))
    {
        return (textureSampleLevel((layer_cube_0), (layer_sampler1_0), ((at_8)).xyz, i32(((at_8)).w), (level_0)));
    }
    if(slot_1 == u32(2))
    {
        return (textureSampleLevel((layer_cube_0), (layer_sampler2_0), ((at_8)).xyz, i32(((at_8)).w), (level_0)));
    }
    return (textureSampleLevel((layer_cube_0), (layer_sampler3_0), ((at_8)).xyz, i32(((at_8)).w), (level_0)));
}

fn layer_texture_volume_0( slot_2 : u32,  at_9 : vec3<f32>,  across_3 : vec3<f32>,  down_2 : vec3<f32>) -> vec4<f32>
{
    if(slot_2 == u32(0))
    {
        return (textureSampleGrad((layer_volume_0), (layer_sampler0_0), (at_9), (across_3), (down_2)));
    }
    if(slot_2 == u32(1))
    {
        return (textureSampleGrad((layer_volume_0), (layer_sampler1_0), (at_9), (across_3), (down_2)));
    }
    if(slot_2 == u32(2))
    {
        return (textureSampleGrad((layer_volume_0), (layer_sampler2_0), (at_9), (across_3), (down_2)));
    }
    return (textureSampleGrad((layer_volume_0), (layer_sampler3_0), (at_9), (across_3), (down_2)));
}

fn layer_texture_2d_0( slot_3 : u32,  uv_28 : vec2<f32>,  across_4 : vec2<f32>,  down_3 : vec2<f32>) -> vec4<f32>
{
    if(slot_3 == u32(0))
    {
        return (textureSampleGrad((layer_texture0_0), (layer_sampler0_0), (uv_28), (across_4), (down_3)));
    }
    if(slot_3 == u32(1))
    {
        return (textureSampleGrad((layer_texture1_0), (layer_sampler1_0), (uv_28), (across_4), (down_3)));
    }
    if(slot_3 == u32(2))
    {
        return (textureSampleGrad((layer_texture2_0), (layer_sampler2_0), (uv_28), (across_4), (down_3)));
    }
    return (textureSampleGrad((layer_texture3_0), (layer_sampler3_0), (uv_28), (across_4), (down_3)));
}

fn layer_operation_0( mode_2 : u32,  arg1_0 : vec4<f32>,  arg2_0 : vec4<f32>,  diffuse_0 : vec4<f32>,  factor_0 : vec4<f32>) -> vec4<f32>
{
    var _S266 : bool;
    if(mode_2 == u32(2))
    {
        _S266 = true;
    }
    else
    {
        _S266 = mode_2 == u32(18);
    }
    if(_S266)
    {
        return arg1_0;
    }
    if(mode_2 == u32(19))
    {
        _S266 = true;
    }
    else
    {
        _S266 = mode_2 == u32(20);
    }
    if(_S266)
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
        var _S267 : f32 = arg1_0.w;
        return vec4<f32>((vec3<f32>(1.0f) - arg1_0.xyz) * arg2_0.xyz + vec3<f32>(_S267), (1.0f - _S267) * arg2_0.w + _S267);
    }
    if(mode_2 == u32(17))
    {
        var _S268 : vec3<f32> = vec3<f32>(2.0f);
        var _S269 : vec3<f32> = vec3<f32>(1.0f);
        var product_0 : f32 = dot(arg1_0.xyz * _S268 - _S269, arg2_0.xyz * _S268 - _S269);
        return vec4<f32>(product_0, product_0, product_0, product_0);
    }
    return arg1_0 * arg2_0;
}

fn projector_place_0( i_5 : u32,  world_2 : vec3<f32>) -> vec2<f32>
{
    var clip_14 : vec4<f32> = (((vec4<f32>(world_2, 1.0f)) * (mat4x4<f32>(frame_0.projector_matrices_0.data_1[i_5].data_0[i32(0)][i32(0)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(1)][i32(0)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(2)][i32(0)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(3)][i32(0)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(0)][i32(1)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(1)][i32(1)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(2)][i32(1)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(3)][i32(1)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(0)][i32(2)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(1)][i32(2)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(2)][i32(2)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(3)][i32(2)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(0)][i32(3)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(1)][i32(3)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(2)][i32(3)], frame_0.projector_matrices_0.data_1[i_5].data_0[i32(3)][i32(3)]))));
    return clip_14.xy / vec2<f32>(clip_14.w) * vec2<f32>(0.5f) + vec2<f32>(0.5f);
}

fn projected_color_0( eye_position_1 : vec3<f32>,  eye_normal_3 : vec3<f32>,  lights_off_0 : u32) -> vec3<f32>
{
    var _S270 : vec3<f32> = vec3<f32>(1.0f);
    var world_3 : vec3<f32> = (((vec4<f32>(eye_position_1, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S271 : vec3<f32> = (((vec4<f32>(eye_normal_3, 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S272 : u32 = min(frame_0.projector_count_0.x, u32(4));
    var _S273 : vec3<f32> = world_3 + (((vec4<f32>(dpdx(eye_position_1), 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var _S274 : vec3<f32> = world_3 + (((vec4<f32>(dpdy(eye_position_1), 0.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    var found_0 : vec3<f32> = _S270;
    var i_6 : u32 = u32(0);
    loop
    {
        if((i_6 < _S272))
        {
        }
        else
        {
            break;
        }
        if(((lights_off_0 & (((u32(1) << ((u32(16) + i_6))))))) != u32(0))
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var clip_15 : vec4<f32> = (((vec4<f32>(world_3, 1.0f)) * (mat4x4<f32>(frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(0)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(1)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(2)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(0)][i32(3)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(1)][i32(3)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(2)][i32(3)], frame_0.projector_matrices_0.data_1[i_6].data_0[i32(3)][i32(3)]))));
        var _S275 : f32 = clip_15.w;
        if((_S275 <= 0.0f))
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var ndc_0 : vec3<f32> = clip_15.xyz / vec3<f32>(_S275);
        var _S276 : bool;
        if(((abs(ndc_0.x)) > 1.0f))
        {
            _S276 = true;
        }
        else
        {
            _S276 = ((abs(ndc_0.y)) > 1.0f);
        }
        if(_S276)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var _S277 : u32 = i_6;
        var bounds_1 : u32 = u32(frame_0.projector_aims_0[_S277].w + 0.5f);
        var _S278 : bool;
        if(((bounds_1 & (u32(1)))) != u32(0))
        {
            _S278 = ((ndc_0.z) < -1.0f);
        }
        else
        {
            _S278 = false;
        }
        if(_S278)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var _S279 : bool;
        if(((bounds_1 & (u32(2)))) != u32(0))
        {
            _S279 = ((ndc_0.z) > 1.0f);
        }
        else
        {
            _S279 = false;
        }
        if(_S279)
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var _S280 : vec3<f32> = - frame_0.projector_aims_0[_S277].xyz;
        var _S281 : u32 = i_6;
        var toward_0 : vec3<f32>;
        if(((frame_0.projector_places_0[_S281].w) > 0.5f))
        {
            toward_0 = frame_0.projector_places_0[_S281].xyz - world_3;
        }
        else
        {
            toward_0 = _S280;
        }
        if(((dot(_S271, toward_0)) <= 0.0f))
        {
            i_6 = i_6 + u32(1);
            continue;
        }
        var place_2 : vec2<f32> = ndc_0.xy * vec2<f32>(0.5f) + vec2<f32>(0.5f);
        var _S282 : vec3<f32> = vec3<f32>(place_2, f32(i_6));
        var texel_1 : vec4<f32> = (textureSampleGrad((projector_images_0), (environment_sampler_0), ((_S282)).xy, i32(((_S282)).z), (projector_place_0(i_6, _S273) - place_2), (projector_place_0(i_6, _S274) - place_2)));
        found_0 = found_0 * mix(_S270, texel_1.xyz * frame_0.projector_colors_0[i_6].xyz, vec3<f32>(clamp(texel_1.w * frame_0.projector_colors_0[i_6].w, 0.0f, 1.0f)));
        i_6 = i_6 + u32(1);
    }
    return found_0;
}

fn hatch_line_0( coordinate_0 : f32) -> bool
{
    return ((coordinate_0 - 8.0f * floor(coordinate_0 / 8.0f)) < 1.0f);
}

fn on_hatch_0( style_0 : u32,  pixel_0 : vec2<f32>) -> bool
{
    var _S283 : f32 = floor(pixel_0.x);
    var _S284 : f32 = frame_0.target_size_0.y - 1.0f - floor(pixel_0.y);
    var horizontal_0 : bool = hatch_line_0(_S284);
    var vertical_0 : bool = hatch_line_0(_S283);
    var rising_1 : bool = hatch_line_0(_S283 - _S284);
    var falling_0 : bool = hatch_line_0(_S283 + _S284);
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
    var _S285 : bool;
    if(style_0 == u32(5))
    {
        if(horizontal_0)
        {
            _S285 = true;
        }
        else
        {
            _S285 = vertical_0;
        }
        return _S285;
    }
    if(style_0 == u32(6))
    {
        if(rising_1)
        {
            _S285 = true;
        }
        else
        {
            _S285 = falling_0;
        }
        return _S285;
    }
    return false;
}

fn finish_0( color_in_0 : vec3<f32>,  toned_0 : bool,  eye_distance_1 : f32,  draw_linear_0 : bool) -> vec3<f32>
{
    var mode_3 : i32 = fog_mode_0();
    var hdr_1 : bool = ((frame_0.extras_0.w) > 0.5f);
    var _S286 : bool;
    if(mode_3 == i32(1))
    {
        _S286 = true;
    }
    else
    {
        if((mode_3 > i32(1)))
        {
            _S286 = !draw_linear_0;
        }
        else
        {
            _S286 = false;
        }
    }
    var color_39 : vec3<f32>;
    if(_S286)
    {
        color_39 = x3d_fogged_0(color_in_0, eye_distance_1);
    }
    else
    {
        color_39 = color_in_0;
    }
    if(hdr_1)
    {
        _S286 = toned_0;
    }
    else
    {
        _S286 = false;
    }
    if(_S286)
    {
        _S286 = draw_linear_0 == ((frame_0.display_0.z) > 0.5f);
    }
    else
    {
        _S286 = false;
    }
    if(_S286)
    {
        _S286 = (mode_3 <= i32(1));
    }
    else
    {
        _S286 = false;
    }
    if(_S286)
    {
        return color_39;
    }
    if(toned_0)
    {
        color_39 = frame_tone_curve_0(color_39);
    }
    if(draw_linear_0)
    {
        color_39 = srgb_encode_0(color_39);
    }
    else
    {
        color_39 = clamp(color_39, vec3<f32>(0.0f), vec3<f32>(1.0f));
    }
    if((mode_3 > i32(1)))
    {
        _S286 = draw_linear_0;
    }
    else
    {
        _S286 = false;
    }
    if(_S286)
    {
        color_39 = x3d_fogged_0(color_39, eye_distance_1);
    }
    if(hdr_1)
    {
        return untoned_0(color_39);
    }
    return color_39;
}

struct RippleTerms_0
{
     slope_3 : vec2<f32>,
     curvature_2 : vec3<f32>,
};

fn RippleTerms_x24init_0( slope_4 : vec2<f32>,  curvature_3 : vec3<f32>) -> RippleTerms_0
{
    var _S287 : RippleTerms_0;
    _S287.slope_3 = slope_4;
    _S287.curvature_2 = curvature_3;
    return _S287;
}

fn wave_gust_0( at_10 : vec2<f32>,  heading_0 : f32,  when_0 : f32,  scale_1 : f32,  speed_0 : f32) -> f32
{
    var _S288 : f32 = speed_0 * 0.60000002384185791f * when_0;
    var total_0 : f32 = 0.0f;
    var i_7 : u32 = u32(0);
    loop
    {
        if((i_7 < u32(2)))
        {
        }
        else
        {
            break;
        }
        var angle_1 : f32 = heading_0 + GUST_TRAINS_0[i_7].x;
        var _S289 : f32 = total_0 + sin(6.2831854820251465f * (at_10.x * cos(angle_1) + at_10.y * sin(angle_1) - _S288) / (scale_1 * GUST_TRAINS_0[i_7].y));
        var _S290 : u32 = i_7 + u32(1);
        total_0 = _S289;
        i_7 = _S290;
    }
    return 0.10000000149011612f + 1.5f * (0.5f + 0.25f * total_0);
}

fn ripple_terms_0( surface_2 : vec2<f32>,  footprint_0 : f32,  wave0_4 : vec4<f32>,  wave1_4 : vec4<f32>,  wave2_4 : vec4<f32>) -> RippleTerms_0
{
    var none_0 : RippleTerms_0 = RippleTerms_x24init_0(vec2<f32>(0.0f), vec3<f32>(0.0f));
    var flowing_0 : bool;
    if(((wave0_4.y) <= 0.0f))
    {
        flowing_0 = true;
    }
    else
    {
        flowing_0 = ((wave0_4.w) <= 0.0f);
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
    var _S291 : f32 = max(wave1_4.x, 9.99999997475242708e-07f);
    var _S292 : f32 = wave0_4.w * wave_gust_0(drift_0, heading_1, when_1, _S291, wave0_4.z);
    var terms_4 : RippleTerms_0 = none_0;
    var i_8 : u32 = u32(0);
    loop
    {
        if((i_8 < u32(16)))
        {
        }
        else
        {
            break;
        }
        var _S293 : u32 = i_8;
        var wavelength_0 : f32 = _S291 * DETAIL_0[i_8].x;
        var shown_2 : f32;
        if((footprint_0 > 0.0f))
        {
            shown_2 = clamp((wavelength_0 / footprint_0 - 2.0f) / 2.0f, 0.0f, 1.0f);
        }
        else
        {
            shown_2 = 1.0f;
        }
        var angle_2 : f32 = heading_1 + DETAIL_0[_S293].y;
        var _S294 : f32 = cos(angle_2);
        var _S295 : f32 = sin(angle_2);
        var direction_10 : vec2<f32> = vec2<f32>(_S294, _S295);
        var number_1 : f32 = 6.2831854820251465f / wavelength_0;
        var phase_1 : f32 = number_1 * dot(drift_0, direction_10) - sqrt(9.8100004196166992f * number_1) * when_1 + DETAIL_0[_S293].w + wave_seed_phase_0(wave2_4.x, i_8);
        var share_1 : f32 = _S292 * DETAIL_0[_S293].z * shown_2;
        terms_4.slope_3 = terms_4.slope_3 + vec2<f32>((share_1 * cos(phase_1))) * direction_10;
        terms_4.curvature_2 = terms_4.curvature_2 - vec3<f32>((share_1 * number_1 * sin(phase_1))) * vec3<f32>(_S294 * _S294, _S294 * _S295, _S295 * _S295);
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
     albedo_0 : vec3<f32>,
     roughness_0 : f32,
     normal_32 : vec3<f32>,
     film_0 : f32,
     film_normal_0 : vec3<f32>,
     film_roughness_0 : f32,
     puddle_0 : f32,
};

fn WetSurface_x24init_0( albedo_1 : vec3<f32>,  roughness_1 : f32,  normal_33 : vec3<f32>,  film_1 : f32,  film_normal_1 : vec3<f32>,  film_roughness_1 : f32,  puddle_1 : f32) -> WetSurface_0
{
    var _S296 : WetSurface_0;
    _S296.albedo_0 = albedo_1;
    _S296.roughness_0 = roughness_1;
    _S296.normal_32 = normal_33;
    _S296.film_0 = film_1;
    _S296.film_normal_0 = film_normal_1;
    _S296.film_roughness_0 = film_roughness_1;
    _S296.puddle_0 = puddle_1;
    return _S296;
}

fn weather_hash_0( value_1 : u32) -> u32
{
    var _S297 : u32 = ((value_1 ^ (((value_1 >> (u32(16))))))) * u32(2146121005);
    var _S298 : u32 = ((_S297 ^ (((_S297 >> (u32(15))))))) * u32(2221713035);
    return (_S298 ^ (((_S298 >> (u32(16))))));
}

fn weather_random_0( cell_4 : vec2<i32>,  stream_0 : u32,  which_2 : u32) -> f32
{
    return f32(((weather_hash_0(weather_hash_0(((((u32(cell_4.x) * u32(2654435761)) ^ ((weather_hash_0(u32(cell_4.y) * u32(2246822507) + stream_0 * u32(3266489909)))))) ^ ((which_2 * u32(668265263))))))) & (u32(16777215)))) / 1.6777216e+07f;
}

fn weather_noise_0( p_3 : vec2<f32>,  stream_1 : u32) -> f32
{
    var _S299 : vec2<i32> = vec2<i32>(floor(p_3));
    var at_11 : vec2<f32> = fract(p_3);
    var smooth_at_0 : vec2<f32> = at_11 * at_11 * (vec2<f32>(3.0f) - vec2<f32>(2.0f) * at_11);
    var _S300 : f32 = smooth_at_0.x;
    return mix(mix(weather_random_0(_S299, stream_1, u32(0)), weather_random_0(_S299 + vec2<i32>(i32(1), i32(0)), stream_1, u32(0)), _S300), mix(weather_random_0(_S299 + vec2<i32>(i32(0), i32(1)), stream_1, u32(0)), weather_random_0(_S299 + vec2<i32>(i32(1), i32(1)), stream_1, u32(0)), _S300), smooth_at_0.y);
}

fn puddle_field_0( ground_0 : vec2<f32>,  frequency_0 : f32) -> f32
{
    var p_4 : vec2<f32> = ground_0 * vec2<f32>(frequency_0);
    var _S301 : vec2<f32> = p_4 * vec2<f32>(0.69999998807907104f);
    var p_5 : vec2<f32> = p_4 + (vec2<f32>(weather_noise_0(_S301 + vec2<f32>(5.0f), u32(3)), weather_noise_0(_S301 + vec2<f32>(11.0f), u32(4))) - vec2<f32>(0.5f)) * vec2<f32>(0.89999997615814209f);
    return weather_noise_0(p_5, u32(1)) * 0.64999997615814209f + weather_noise_0(p_5 * vec2<f32>(2.2999999523162842f) + vec2<f32>(17.0f), u32(2)) * 0.34999999403953552f;
}

fn puddle_masks_0( weather0_0 : vec4<f32>,  weather1_0 : vec4<f32>,  world_4 : vec3<f32>,  up_facing_0 : f32,  puddle_2 : ptr<function, f32>,  rim_0 : ptr<function, f32>)
{
    (*puddle_2) = 0.0f;
    (*rim_0) = 0.0f;
    var coverage_0 : f32 = weather0_0.y;
    if((coverage_0 <= 0.0f))
    {
        return;
    }
    var flat_ground_0 : f32 = smoothstep(0.80000001192092896f, 0.97000002861022949f, up_facing_0);
    var height_3 : f32 = puddle_field_0(world_4.xz, weather1_0.x);
    var threshold_0 : f32 = mix(0.94999998807907104f, 0.30000001192092896f, sqrt(coverage_0));
    (*puddle_2) = flat_ground_0 * smoothstep(threshold_0, threshold_0 + 0.05000000074505806f, height_3);
    (*rim_0) = flat_ground_0 * smoothstep(threshold_0 - 0.11999999731779099f, threshold_0, height_3);
    return;
}

fn pool_mask_0( weather1_1 : vec4<f32>,  world_5 : vec3<f32>,  wet_0 : f32) -> f32
{
    var _S302 : vec2<f32> = world_5.xz * vec2<f32>(weather1_1.x);
    var level_1 : f32 = mix(0.85000002384185791f, 0.44999998807907104f, wet_0 * wet_0);
    return smoothstep(level_1, level_1 + 0.10000000149011612f, weather_noise_0(_S302 * vec2<f32>(11.0f), u32(5)) * 0.60000002384185791f + weather_noise_0(_S302 * vec2<f32>(29.0f) + vec2<f32>(3.0f), u32(6)) * 0.40000000596046448f);
}

fn ripple_slope_0( ground_1 : vec2<f32>,  clock_0 : f32,  rain_0 : f32) -> vec2<f32>
{
    var slope_5 : vec2<f32> = vec2<f32>(0.0f);
    if((rain_0 <= 0.0f))
    {
        return slope_5;
    }
    var slope_6 : vec2<f32> = slope_5;
    var layer_1 : u32 = u32(0);
    loop
    {
        if((layer_1 < u32(2)))
        {
        }
        else
        {
            break;
        }
        var _S303 : u32 = layer_1;
        var _S304 : vec2<f32> = vec2<f32>(vec2<f32>(0.55000001192092896f, 0.89999997615814209f)[layer_1]);
        var _S305 : f32 = f32(layer_1);
        var scaled_1 : vec2<f32> = ground_1 / _S304 + vec2<f32>(_S305 * 17.299999237060547f, _S305 * 9.1000003814697266f);
        var _S306 : vec2<i32> = vec2<i32>(floor(scaled_1));
        var _S307 : vec2<f32> = vec2<f32>(0.5f);
        var inside_0 : vec2<f32> = fract(scaled_1) - _S307;
        var _S308 : u32 = u32(10) + layer_1;
        if(((weather_random_0(_S306, _S308, u32(0))) > (rain_0 * 1.1499999761581421f)))
        {
            layer_1 = layer_1 + u32(1);
            continue;
        }
        var age_0 : f32 = fract(clock_0 / (0.69999998807907104f + 0.89999997615814209f * weather_random_0(_S306, _S308, u32(1))) + weather_random_0(_S306, _S308, u32(2)));
        var offset_1 : vec2<f32> = (inside_0 - (vec2<f32>(weather_random_0(_S306, _S308, u32(3)), weather_random_0(_S306, _S308, u32(4))) - _S307) * vec2<f32>(0.40000000596046448f)) * _S304;
        var distance_0 : f32 = length(offset_1);
        var away_0 : f32 = distance_0 - age_0 * 0.30000001192092896f * vec2<f32>(0.55000001192092896f, 0.89999997615814209f)[_S303];
        var envelope_0 : f32 = exp(- away_0 * away_0 / 0.00064799992833286524f) * pow(1.0f - age_0, 1.5f);
        var wave_0 : f32 = cos(away_0 * 6.2831854820251465f / 0.045000001788139343f);
        var slope_7 : vec2<f32>;
        if((distance_0 > 9.9999997473787516e-05f))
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

fn wet_surface_0( weather0_1 : vec4<f32>,  weather1_2 : vec4<f32>,  world_6 : vec3<f32>,  geometric_normal_0 : vec3<f32>,  normal_34 : vec3<f32>,  albedo_2 : vec3<f32>,  roughness_2 : f32,  metallic_0 : f32,  dry_0 : bool) -> WetSurface_0
{
    var result_14 : WetSurface_0;
    result_14.albedo_0 = albedo_2;
    result_14.roughness_0 = roughness_2;
    result_14.normal_32 = normal_34;
    result_14.film_0 = 0.0f;
    result_14.film_normal_0 = geometric_normal_0;
    result_14.film_roughness_0 = 0.31999999284744263f;
    result_14.puddle_0 = 0.0f;
    var _S309 : bool;
    if(dry_0)
    {
        _S309 = true;
    }
    else
    {
        _S309 = ((weather1_2.w) < 0.5f);
    }
    if(_S309)
    {
        return result_14;
    }
    var _S310 : f32 = geometric_normal_0.y;
    var puddle_3 : f32;
    var rim_1 : f32;
    puddle_masks_0(weather0_1, weather1_2, world_6, _S310, &(puddle_3), &(rim_1));
    var _S311 : f32 = weather0_1.x;
    var _S312 : f32 = max(_S311, max(rim_1, puddle_3));
    if((_S312 <= 0.0f))
    {
        return result_14;
    }
    result_14.albedo_0 = pow(max(albedo_2, vec3<f32>(9.9999997473787516e-05f)), vec3<f32>((1.0f + 0.60000002384185791f * (_S312 * (1.0f - metallic_0))))) * vec3<f32>(mix(1.0f, 0.69999998807907104f, puddle_3));
    result_14.roughness_0 = mix(mix(roughness_2, min(roughness_2, 0.039999999105930328f + 0.14000000059604645f * roughness_2), _S312), 0.029999999329447746f, puddle_3);
    result_14.film_0 = min(_S312 * 0.5f + puddle_3 * 0.44999998807907104f, 0.94999998807907104f) * smoothstep(-0.20000000298023224f, 0.60000002384185791f, _S310);
    var pool_0 : f32 = pool_mask_0(weather1_2, world_6, _S311) * smoothstep(0.80000001192092896f, 0.97000002861022949f, _S310) * _S311;
    result_14.film_roughness_0 = mix(mix(clamp(0.05000000074505806f + 0.30000001192092896f * roughness_2, 0.11999999731779099f, 1.0f), 0.090000003576278687f, pool_0), 0.029999999329447746f, puddle_3);
    var _S313 : f32 = max(pool_0 * 0.75f, puddle_3);
    const _S314 : vec3<f32> = vec3<f32>(0.0f, 1.0f, 0.0f);
    if((puddle_3 > 0.0f))
    {
        _S309 = ((weather0_1.z) > 0.0f);
    }
    else
    {
        _S309 = false;
    }
    var water_0 : vec3<f32>;
    if(_S309)
    {
        var slope_8 : vec2<f32> = ripple_slope_0(world_6.xz, weather0_1.w, weather0_1.z) * vec2<f32>(puddle_3);
        water_0 = normalize(vec3<f32>(- slope_8.x, 1.0f, - slope_8.y));
    }
    else
    {
        water_0 = _S314;
    }
    result_14.normal_32 = normalize(mix(normal_34, water_0, vec3<f32>(puddle_3)));
    result_14.film_normal_0 = normalize(mix(normal_34, mix(geometric_normal_0, water_0, vec3<f32>(puddle_3)), vec3<f32>(_S313)));
    result_14.puddle_0 = puddle_3;
    return result_14;
}

fn world_to_eye_0( direction_11 : vec3<f32>) -> vec3<f32>
{
    var _S315 : mat4x4<f32> = mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]);
    return normalize((((mat3x3<f32>(_S315[i32(0)].xyz, _S315[i32(1)].xyz, _S315[i32(2)].xyz)) * (direction_11))));
}

fn environment_direction_0( d_3 : vec3<f32>) -> vec3<f32>
{
    return vec3<f32>(d_3.x) * frame_0.environment_turn_0[i32(0)].xyz + vec3<f32>(d_3.y) * frame_0.environment_turn_0[i32(1)].xyz + vec3<f32>(d_3.z) * frame_0.environment_turn_0[i32(2)].xyz;
}

fn zone_probe_0( i_9 : u32) -> f32
{
    return f32(i32(zone_states_0[zone_slot_0].light_0[i_9].z + 0.5f));
}

fn env_color_0( dir_0 : vec3<f32>) -> vec3<f32>
{
    var t_0 : f32 = clamp(dir_0.y * 0.5f + 0.5f, 0.0f, 1.0f);
    return mix(mix(vec3<f32>(0.31999999284744263f, 0.31999999284744263f, 0.33000001311302185f), vec3<f32>(0.55000001192092896f, 0.56000000238418579f, 0.57999998331069946f), vec3<f32>(smoothstep(0.44999998807907104f, 1.0f, t_0))), vec3<f32>(0.029999999329447746f, 0.029999999329447746f, 0.029999999329447746f), vec3<f32>(smoothstep(0.44999998807907104f, 0.0f, t_0)));
}

fn env_radiance_0( d_4 : vec3<f32>,  rough_0 : f32) -> vec3<f32>
{
    if(((ibl_mode_0()) > 1.5f))
    {
        var lod_0 : f32 = rough_0 * frame_0.ibl_0.w;
        var _S316 : vec4<f32> = vec4<f32>(environment_direction_0(d_4), 0.0f);
        var c_5 : vec3<f32> = (textureSampleLevel((prefilter_map_0), (environment_sampler_0), ((_S316)).xyz, i32(((_S316)).w), (lod_0))).xyz * vec3<f32>(zone_scene_0);
        var i_10 : u32 = u32(0);
        loop
        {
            if((i_10 < zone_count_0))
            {
            }
            else
            {
                break;
            }
            var _S317 : u32 = i_10;
            if(((zone_share_0[_S317]) > 0.0f))
            {
                var _S318 : vec4<f32> = vec4<f32>(d_4, zone_probe_0(i_10));
                c_5 = c_5 + (textureSampleLevel((prefilter_map_0), (environment_sampler_0), ((_S318)).xyz, i32(((_S318)).w), (lod_0))).xyz * vec3<f32>(zone_share_0[_S317]);
            }
            i_10 = i_10 + u32(1);
        }
        return c_5 * vec3<f32>(frame_0.ibl_0.y);
    }
    if(((ibl_mode_0()) > 0.5f))
    {
        return mix(env_color_0(d_4), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((rough_0 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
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
    var clip_16 : vec4<f32> = ((((((vec4<f32>(eye_5, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]))))) * (mat4x4<f32>(mirror_0.to_clip_0.data_2[i32(0)][i32(0)], mirror_0.to_clip_0.data_2[i32(1)][i32(0)], mirror_0.to_clip_0.data_2[i32(2)][i32(0)], mirror_0.to_clip_0.data_2[i32(3)][i32(0)], mirror_0.to_clip_0.data_2[i32(0)][i32(1)], mirror_0.to_clip_0.data_2[i32(1)][i32(1)], mirror_0.to_clip_0.data_2[i32(2)][i32(1)], mirror_0.to_clip_0.data_2[i32(3)][i32(1)], mirror_0.to_clip_0.data_2[i32(0)][i32(2)], mirror_0.to_clip_0.data_2[i32(1)][i32(2)], mirror_0.to_clip_0.data_2[i32(2)][i32(2)], mirror_0.to_clip_0.data_2[i32(3)][i32(2)], mirror_0.to_clip_0.data_2[i32(0)][i32(3)], mirror_0.to_clip_0.data_2[i32(1)][i32(3)], mirror_0.to_clip_0.data_2[i32(2)][i32(3)], mirror_0.to_clip_0.data_2[i32(3)][i32(3)]))));
    var _S319 : f32 = clip_16.w;
    if((_S319 <= 0.0f))
    {
        return vec4<f32>(0.0f);
    }
    var _S320 : vec2<f32> = mirror_0.tile_0.xy;
    var uv_29 : vec2<f32> = clip_16.xy / vec2<f32>(_S319) * _S320 + mirror_0.tile_0.zw;
    var _S321 : vec2<f32> = mirror_0.bounds_0.xy;
    var _S322 : bool;
    if((any(((uv_29 < _S321)))))
    {
        _S322 = true;
    }
    else
    {
        _S322 = (any(((uv_29 > (mirror_0.bounds_0.zw)))));
    }
    if(_S322)
    {
        return vec4<f32>(0.0f);
    }
    var _S323 : mat4x4<f32> = mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)]);
    var level_2 : vec3<f32> = normalize((((mat3x3<f32>(_S323[i32(0)].xyz, _S323[i32(1)].xyz, _S323[i32(2)].xyz)) * (mirror_0.normal_0.xyz))));
    var level_3 : vec3<f32>;
    if(((dot(level_2, n_0)) < 0.0f))
    {
        level_3 = - level_2;
    }
    else
    {
        level_3 = level_2;
    }
    return (textureSampleLevel((planar_atlas_0), (environment_sampler_0), (clamp(uv_29 + (n_0 - level_3).xy * vec2<f32>(mirror_0.normal_0.w) * vec2<f32>(2.0f) * _S320, _S321, mirror_0.bounds_0.zw)), (mirror_0.flags_2.z * clamp(rough_1 / 0.60000002384185791f, 0.0f, 1.0f))));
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
     listed_0 : u32,
};

fn walk_lights_0( pixel_1 : vec2<f32>) -> LightWalk_0
{
    var walk_0 : LightWalk_0;
    walk_0.list_0 = u32(4294967295);
    walk_0.count_1 = u32(frame_0.display_0.w + 0.5f);
    if((frame_0.light_info_0.y) != u32(4294967295))
    {
        var _S324 : vec2<f32> = vec2<f32>(32.0f);
        var _S325 : vec2<u32> = min(vec2<u32>(max(pixel_1 - frame_0.area_0.xy, vec2<f32>(0.0f)) / _S324), vec2<u32>(max(ceil(frame_0.area_0.zw / _S324), vec2<f32>(1.0f))) - vec2<u32>(u32(1)));
        var at_12 : u32 = frame_0.light_info_0.y + u32(1) + u32(2) * (_S325.y * frame_0.light_info_0.z + _S325.x);
        walk_0.list_0 = frame_0.light_info_0.y + tile_lists_0[at_12];
        var length_0 : u32 = tile_lists_0[at_12 + u32(1)];
        var _S326 : u32 = (length_0 & (u32(65535)));
        walk_0.count_1 = _S326;
        walk_0.listed_0 = max((length_0 >> (u32(16))), _S326);
        return walk_0;
    }
    walk_0.listed_0 = walk_0.count_1;
    return walk_0;
}

fn prepare_shadow_lookup_0( pixel_2 : vec2<f32>)
{
    var row_0 : f32;
    if(((frame_0.target_size_0.w) > 0.5f))
    {
        row_0 = pixel_2.y;
    }
    else
    {
        row_0 = frame_0.extras_0.z - pixel_2.y;
    }
    source_turn_0 = 6.2831854820251465f * fract(52.982917785644531f * fract(dot(vec2<f32>(pixel_2.x, row_0), vec2<f32>(0.067110560834407806f, 0.0058371499180793762f))));
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    var _S327 : u32 = u32(shadows_0.params_1.x + 0.5f);
    var s_1 : u32 = u32(0);
    loop
    {
        if((s_1 < u32(8)))
        {
        }
        else
        {
            break;
        }
        if((s_1 >= _S327))
        {
            break;
        }
        var held_0 : u32 = u32(shadows_0.info_0[s_1].x + 0.5f);
        if((held_0 >= u32(65535)))
        {
            s_1 = s_1 + u32(1);
            continue;
        }
        if((held_0 < u32(32)))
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
    var _S328 : Light_std430_0 = light_list_0[frame_0.light_info_0.x + index_10];
    var _S329 : Light_0 = Light_0( _S328.kind_0, _S328.color_0, _S328.position_0, _S328.direction_0, _S328.attenuation_1, _S328.spot_0 );
    return _S329;
}

fn scoped_out_0( lights_off_1 : u32,  index_11 : u32) -> bool
{
    var _S330 : bool;
    if((index_11 < u32(16)))
    {
        _S330 = ((lights_off_1 & (((u32(1) << (index_11)))))) != u32(0);
    }
    else
    {
        _S330 = false;
    }
    return _S330;
}

fn shadows_wanted_0() -> bool
{
    return ((shadows_0.params_1.x) > 0.5f);
}

fn light_clip_0( layer_2 : i32,  eye_7 : vec3<f32>) -> vec3<f32>
{
    var lc_0 : vec4<f32> = (((vec4<f32>(eye_7, 1.0f)) * (mat4x4<f32>(shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(0)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(1)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(2)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(0)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(1)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(2)][i32(3)], shadows_0.matrices_0.data_4[layer_2].data_0[i32(3)][i32(3)]))));
    var _S331 : f32 = lc_0.w;
    if((_S331 <= 0.0f))
    {
        return vec3<f32>(-1.0f);
    }
    var _S332 : vec3<f32> = vec3<f32>(0.5f);
    return lc_0.xyz / vec3<f32>(_S331) * _S332 + _S332;
}

fn in_map_0( p_6 : vec3<f32>) -> bool
{
    var _S333 : f32 = p_6.x;
    var _S334 : bool;
    if((_S333 >= 0.0f))
    {
        _S334 = (_S333 <= 1.0f);
    }
    else
    {
        _S334 = false;
    }
    if(_S334)
    {
        _S334 = ((p_6.y) >= 0.0f);
    }
    else
    {
        _S334 = false;
    }
    if(_S334)
    {
        _S334 = ((p_6.y) <= 1.0f);
    }
    else
    {
        _S334 = false;
    }
    if(_S334)
    {
        _S334 = ((p_6.z) <= 1.0f);
    }
    else
    {
        _S334 = false;
    }
    return _S334;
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

fn blocker_depth_0( uv_30 : vec2<f32>,  layer_4 : i32,  receiver_0 : f32,  bias_0 : f32) -> f32
{
    var width_1 : u32;
    var height_4 : u32;
    var layers_1 : u32;
    {var dim = textureDimensions((shadow_maps_0));((width_1)) = dim.x;((height_4)) = dim.y;((layers_1)) = textureNumLayers((shadow_maps_0));};
    var _S335 : f32 = f32(width_1);
    var _S336 : f32 = max(2.0f, 6.0f);
    var sum_0 : f32 = 0.0f;
    var count_2 : f32 = 0.0f;
    var x_5 : i32 = i32(-2);
    loop
    {
        if((x_5 <= i32(2)))
        {
        }
        else
        {
            break;
        }
        var sum_1 : f32 = sum_0;
        var count_3 : f32 = count_2;
        var y_3 : i32 = i32(-2);
        loop
        {
            if((y_3 <= i32(2)))
            {
            }
            else
            {
                break;
            }
            var _S337 : vec4<i32> = vec4<i32>(clamp(vec2<i32>(floor((uv_30 + vec2<f32>(f32(x_5), f32(y_3)) * vec2<f32>((_S336 * 0.5f)) * vec2<f32>(shadows_0.params_1.z)) * vec2<f32>(_S335))), vec2<i32>(i32(0)), vec2<i32>((i32(_S335) - i32(1)))), layer_4, i32(0));
            var d_5 : f32 = (textureLoad((shadow_maps_0), ((_S337)).xy, i32(((_S337)).z), ((_S337)).w));
            if((d_5 < (receiver_0 - bias_0)))
            {
                var _S338 : f32 = count_3 + 1.0f;
                sum_1 = sum_1 + d_5;
                count_3 = _S338;
            }
            y_3 = y_3 + i32(1);
        }
        var _S339 : i32 = x_5 + i32(1);
        sum_0 = sum_1;
        count_2 = count_3;
        x_5 = _S339;
    }
    if((count_2 > 0.0f))
    {
        return sum_0 / count_2;
    }
    return -1.0f;
}

fn pcf_0( uv_31 : vec2<f32>,  layer_5 : i32,  reference_0 : f32,  radius_texels_0 : f32) -> f32
{
    var r_0 : i32 = i32(clamp(ceil(radius_texels_0 * 0.5f), 1.0f, 2.0f));
    var _S340 : f32 = radius_texels_0 / f32(r_0);
    var _S341 : i32 = - r_0;
    var sum_2 : f32 = 0.0f;
    var count_4 : f32 = 0.0f;
    var x_6 : i32 = _S341;
    loop
    {
        if((x_6 <= r_0))
        {
        }
        else
        {
            break;
        }
        var y_4 : i32 = _S341;
        loop
        {
            if((y_4 <= r_0))
            {
            }
            else
            {
                break;
            }
            var _S342 : vec3<f32> = vec3<f32>(uv_31 + vec2<f32>(f32(x_6), f32(y_4)) * vec2<f32>(_S340) * vec2<f32>(shadows_0.params_1.z), f32(layer_5));
            var _S343 : f32 = sum_2 + (textureSampleCompareLevel((shadow_maps_0), (shadow_sampler_0), ((_S342)).xy, i32(((_S342)).z), (reference_0)));
            var _S344 : f32 = count_4 + 1.0f;
            var _S345 : i32 = y_4 + i32(1);
            sum_2 = _S343;
            count_4 = _S344;
            y_4 = _S345;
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
    var _S346 : f32 = p_8.z;
    var _S347 : f32 = depth_bias_0(layer_6, _S346);
    var reference_1 : f32 = _S346 - _S347;
    var uv_32 : vec2<f32> = map_uv_0(p_8);
    if(((shadows_0.params_1.w) > 0.5f))
    {
        var blocker_0 : f32 = blocker_depth_0(uv_32, layer_6, _S346, _S347);
        if((blocker_0 < 0.0f))
        {
            return 1.0f;
        }
        return pcf_0(uv_32, layer_6, reference_1, clamp(3.0f + max(_S346 - blocker_0, 0.0f) * 0.019999999552965164f * 3000.0f, 3.0f, 12.0f));
    }
    return pcf_0(uv_32, layer_6, reference_1, 2.0f);
}

fn directional_shadow_0( slot_4 : u32,  eye_9 : vec3<f32>,  receiver_1 : vec3<f32>) -> f32
{
    var cascade_0 : i32;
    var _S348 : bool;
    var cascades_0 : i32 = i32(shadows_0.info_0[slot_4].w + 0.5f);
    var first_2 : i32 = i32(shadows_0.fades_0[slot_4].z + 0.5f);
    var by_fit_0 : bool = ((shadows_0.fades_0[slot_4].w) > 0.5f);
    var _S349 : i32 = cascades_0 - i32(1);
    var depth_1 : f32 = - eye_9.z;
    var i_11 : i32 = i32(0);
    loop
    {
        if((i_11 < cascades_0))
        {
        }
        else
        {
            cascade_0 = _S349;
            break;
        }
        if(by_fit_0)
        {
            _S348 = in_map_0(light_clip_0(first_2 + i_11, receiver_1));
        }
        else
        {
            _S348 = (depth_1 <= (shadows_0.splits_0[slot_4][i_11]));
        }
        if(_S348)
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
    var _S350 : f32 = p_9.z;
    var reference_2 : f32 = _S350 - depth_bias_0(layer_7, _S350);
    var radius_0 : f32;
    if(((shadows_0.params_1.w) > 0.5f))
    {
        radius_0 = 4.0f;
    }
    else
    {
        radius_0 = 1.0f;
    }
    var lit_0 : f32 = pcf_0(map_uv_0(p_9), layer_7, reference_2, radius_0);
    var fade_0 : vec2<f32> = shadows_0.fades_0[slot_4].xy;
    var _S351 : f32 = fade_0.y;
    if((_S351 > 0.0f))
    {
        _S348 = !by_fit_0;
    }
    else
    {
        _S348 = false;
    }
    var lit_1 : f32;
    if(_S348)
    {
        lit_1 = mix(lit_0, 1.0f, smoothstep(fade_0.x, _S351, depth_1));
    }
    else
    {
        lit_1 = lit_0;
    }
    return lit_1;
}

fn cube_read_0( cube_0 : u32,  direction_12 : vec3<f32>,  reference_3 : f32) -> f32
{
    var _S352 : vec4<f32> = vec4<f32>(direction_12, f32(cube_0));
    return (textureSampleCompareLevel((shadow_cubes_0), (shadow_sampler_0), ((_S352)).xyz, i32(((_S352)).w), (reference_3)));
}

fn cube_shadow_0( cube_1 : u32,  receiver_2 : vec3<f32>) -> f32
{
    var centre_1 : vec4<f32> = shadows_0.cube_centres_0[cube_1];
    var range_0 : vec4<f32> = shadows_0.cube_ranges_0[cube_1];
    var direction_13 : vec3<f32> = (((vec4<f32>(receiver_2, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz - shadows_0.cube_centres_0[cube_1].xyz;
    var _S353 : f32 = max(max(abs(direction_13.x), abs(direction_13.y)), abs(direction_13.z));
    if((_S353 <= 0.0f))
    {
        return 1.0f;
    }
    var near_plane_0 : f32 = centre_1.w;
    var far_plane_0 : f32 = range_0.x;
    var depth_2 : f32 = 0.5f * ((2.0f * far_plane_0 * near_plane_0 / _S353 - (far_plane_0 + near_plane_0)) / (near_plane_0 - far_plane_0)) + 0.5f;
    var reference_4 : f32 = depth_2 - (range_0.y * (range_0.z - depth_2) + range_0.w);
    if((reference_4 < 0.0f))
    {
        return 1.0f;
    }
    var source_0 : vec2<f32> = shadows_0.cube_sources_0[cube_1].xy;
    var _S354 : f32 = source_0.x;
    if((_S354 <= 0.0f))
    {
        return cube_read_0(cube_1, direction_13, reference_4);
    }
    if((depth_2 > 1.0f))
    {
        return 1.0f;
    }
    var axis_0 : vec3<f32> = normalize(direction_13);
    var _S355 : vec3<f32>;
    if(((abs(axis_0.y)) < 0.89999997615814209f))
    {
        _S355 = vec3<f32>(0.0f, 1.0f, 0.0f);
    }
    else
    {
        _S355 = vec3<f32>(1.0f, 0.0f, 0.0f);
    }
    var side_2 : vec3<f32> = normalize(cross(_S355, axis_0));
    var _S356 : vec3<f32> = cross(axis_0, side_2);
    var taps_1 : u32 = clamp((u32(source_0.y + 0.5f) + u32(3)) / u32(4) * u32(4), u32(4), u32(32));
    var _S357 : f32 = f32(taps_1);
    var _S358 : f32 = _S354 * _S354 / _S357;
    var i_12 : u32 = u32(0);
    var lit_2 : f32 = 0.0f;
    loop
    {
        if((i_12 < taps_1))
        {
        }
        else
        {
            break;
        }
        var _S359 : f32 = f32(i_12);
        var angle_3 : f32 = source_turn_0 + _S359 * 2.3999631404876709f;
        var lit_3 : f32 = lit_2 + cube_read_0(cube_1, direction_13 + (side_2 * vec3<f32>(cos(angle_3)) + _S356 * vec3<f32>(sin(angle_3))) * vec3<f32>(sqrt((_S359 + 0.5f) * _S358)), reference_4);
        i_12 = i_12 + u32(1);
        lit_2 = lit_3;
    }
    return lit_2 / _S357;
}

fn mapped_shadow_0( index_12 : u32,  eye_10 : vec3<f32>,  normal_35 : vec3<f32>) -> f32
{
    var _S360 : bool;
    if((index_12 < u32(32)))
    {
        _S360 = ((mapped_lights_0 & (((u32(1) << (index_12)))))) == u32(0);
    }
    else
    {
        _S360 = !mapped_late_0;
    }
    if(_S360)
    {
        return 1.0f;
    }
    var _S361 : vec3<f32> = eye_10 + normal_35 * vec3<f32>(shadows_0.params_1.y);
    var _S362 : u32 = u32(shadows_0.params_1.x + 0.5f);
    var s_2 : u32 = u32(0);
    loop
    {
        if((s_2 < _S362))
        {
        }
        else
        {
            break;
        }
        var _S363 : u32 = s_2;
        if(u32(shadows_0.info_0[_S363].x + 0.5f) != index_12)
        {
            s_2 = s_2 + u32(1);
            continue;
        }
        var lit_4 : f32;
        if(((shadows_0.info_0[_S363].y) < 0.5f))
        {
            lit_4 = spot_shadow_0(i32(shadows_0.fades_0[s_2].z + 0.5f), _S361);
        }
        else
        {
            if(((shadows_0.info_0[_S363].y) < 1.5f))
            {
                lit_4 = directional_shadow_0(s_2, eye_10, _S361);
            }
            else
            {
                lit_4 = cube_shadow_0(u32(shadows_0.fades_0[s_2].z + 0.5f), _S361);
            }
        }
        return mix(1.0f, lit_4, shadows_0.info_0[_S363].z);
    }
    return 1.0f;
}

fn shadow_factor_0( index_13 : u32,  eye_11 : vec3<f32>,  normal_36 : vec3<f32>,  far_side_0 : bool) -> f32
{
    if(SHADOW_MAPS_0 == u32(0))
    {
        return 1.0f;
    }
    return mapped_shadow_0(index_13, eye_11, normal_36);
}

fn x3d_attenuation_0( light_1 : Light_0,  distance_to_1 : f32) -> f32
{
    var _S364 : f32 = light_1.kind_0.z;
    var _S365 : bool;
    if((_S364 > 0.0f))
    {
        _S365 = (distance_to_1 > _S364);
    }
    else
    {
        _S365 = false;
    }
    if(_S365)
    {
        return 0.0f;
    }
    var a_3 : vec3<f32> = light_1.attenuation_1.xyz;
    return 1.0f / max(a_3.x + a_3.y * distance_to_1 + a_3.z * distance_to_1 * distance_to_1, max(light_1.kind_0.w, 9.9999997473787516e-05f));
}

fn x3d_spot_effect_0( light_2 : Light_0,  to_light_0 : vec3<f32>) -> f32
{
    var cos_angle_0 : f32 = dot(- to_light_0, normalize(light_2.direction_0.xyz));
    var cutoff_0 : f32 = cos(light_2.spot_0.y);
    var beam_0 : f32 = cos(light_2.spot_0.x);
    if((cos_angle_0 < cutoff_0))
    {
        return 0.0f;
    }
    if((cos_angle_0 > beam_0))
    {
        return 1.0f;
    }
    return (cos_angle_0 - cutoff_0) / (beam_0 - cutoff_0);
}

fn phong_light_0( light_3 : Light_0,  normal_37 : vec3<f32>,  view_3 : vec3<f32>,  eye_12 : vec3<f32>,  diffuse_1 : vec3<f32>,  ambient_material_0 : vec3<f32>,  specular_material_0 : vec3<f32>,  shininess_0 : f32,  shadow_0 : f32) -> vec3<f32>
{
    var _S366 : i32 = i32(light_3.kind_0.x + 0.5f);
    var attenuation_3 : f32;
    var to_light_1 : vec3<f32>;
    if(_S366 == i32(1))
    {
        var _S367 : vec3<f32> = normalize(- light_3.direction_0.xyz);
        attenuation_3 = 1.0f;
        to_light_1 = _S367;
    }
    else
    {
        var offset_2 : vec3<f32> = light_3.position_0.xyz - eye_12;
        var dist_0 : f32 = length(offset_2);
        var to_light_2 : vec3<f32> = offset_2 / vec3<f32>(max(dist_0, 9.9999997473787516e-05f));
        var attenuation_4 : f32 = x3d_attenuation_0(light_3, dist_0);
        if(_S366 == i32(3))
        {
            attenuation_3 = attenuation_4 * x3d_spot_effect_0(light_3, to_light_2);
        }
        else
        {
            attenuation_3 = attenuation_4;
        }
        to_light_1 = to_light_2;
    }
    if((attenuation_3 <= 0.0f))
    {
        return vec3<f32>(0.0f);
    }
    var _S368 : vec3<f32> = light_3.color_0.xyz;
    var color_40 : vec3<f32> = _S368 * vec3<f32>(light_3.kind_0.y);
    var ambient_1 : vec3<f32> = _S368 * vec3<f32>(light_3.color_0.w) * ambient_material_0;
    var diffuse_light_0 : vec3<f32> = diffuse_1 * color_40 * vec3<f32>(max(dot(normal_37, to_light_1), 0.0f));
    var half_vector_0 : vec3<f32> = to_light_1 + view_3;
    var n_dot_h_0 : f32;
    if(((dot(half_vector_0, half_vector_0)) > 9.999999960041972e-13f))
    {
        n_dot_h_0 = max(dot(normal_37, normalize(half_vector_0)), 0.0f);
    }
    else
    {
        n_dot_h_0 = 0.0f;
    }
    var highlight_0 : f32;
    if((shininess_0 > 0.0f))
    {
        highlight_0 = pow(n_dot_h_0, shininess_0 * 128.0f);
    }
    else
    {
        highlight_0 = 1.0f;
    }
    return vec3<f32>((shadow_0 * attenuation_3)) * (ambient_1 + diffuse_light_0 + specular_material_0 * color_40 * vec3<f32>(highlight_0));
}

fn ir_f0_from_ior_0( t_1 : vec3<f32>,  i_13 : f32) -> vec3<f32>
{
    var _S369 : vec3<f32> = vec3<f32>(i_13);
    var r_1 : vec3<f32> = (t_1 - _S369) / (t_1 + _S369);
    return r_1 * r_1;
}

fn ir_schlick_0( f0_0 : vec3<f32>,  vh_0 : f32) -> vec3<f32>
{
    return f0_0 + (vec3<f32>(1.0f) - f0_0) * vec3<f32>(pow(1.0f - vh_0, 5.0f));
}

fn ir_sensitivity_0( opd_0 : f32,  shift_0 : vec3<f32>) -> vec3<f32>
{
    var phase_2 : f32 = 6.2831854820251465f * opd_0 * 9.99999971718068537e-10f;
    const variance_0 : vec3<f32> = vec3<f32>(4.327799808e+09f, 9.304599552e+09f, 6.612100096e+09f);
    var _S370 : vec3<f32> = vec3<f32>(phase_2);
    var _S371 : vec3<f32> = vec3<f32>(5.48560003844900113e-13f, 4.42010008238832852e-13f, 5.24810013155518895e-13f) * sqrt(vec3<f32>(6.2831854820251465f) * variance_0) * cos(vec3<f32>(1.681e+06f, 1.7953e+06f, 2.2084e+06f) * _S370 + shift_0) * exp(- variance_0 * _S370 * _S370);
    var xyz_0 : vec3<f32> = _S371;
    xyz_0[i32(0)] = _S371.x + 9.74699989231449238e-14f * sqrt(2.845152256e+10f) * cos(2.2399e+06f * phase_2 + shift_0.x) * exp(-4.528200192e+09f * phase_2 * phase_2);
    var _S372 : vec3<f32> = xyz_0 / vec3<f32>(1.06850002623559703e-07f);
    xyz_0 = _S372;
    return (((mat3x3<f32>(3.2404541969299316f, -0.96926599740982056f, 0.055643398314714432f, -1.5371384620666504f, 1.8760107755661011f, -0.20402589440345764f, -0.49853140115737915f, 0.041556000709533691f, 1.057225227355957f)) * (_S372)));
}

fn eval_iridescence_0( outside_ior_0 : f32,  eta2_0 : f32,  cos_theta1_0 : f32,  thickness_0 : f32,  base_f0_0 : vec3<f32>) -> vec3<f32>
{
    var film_ior_0 : f32 = mix(outside_ior_0, eta2_0, smoothstep(0.0f, 0.029999999329447746f, thickness_0));
    var ratio_0 : f32 = outside_ior_0 / film_ior_0;
    var cos_theta2_sq_0 : f32 = 1.0f - ratio_0 * ratio_0 * (1.0f - cos_theta1_0 * cos_theta1_0);
    if((cos_theta2_sq_0 < 0.0f))
    {
        return vec3<f32>(1.0f);
    }
    var cos_theta2_0 : f32 = sqrt(cos_theta2_sq_0);
    var _S373 : vec3<f32> = vec3<f32>(film_ior_0);
    var r12_0 : f32 = ir_schlick_0(vec3<f32>(ir_f0_from_ior_0(_S373, outside_ior_0).x), cos_theta1_0).x;
    var t121_0 : f32 = 1.0f - r12_0;
    var phi12_0 : f32;
    if((film_ior_0 < outside_ior_0))
    {
        phi12_0 = 3.1415927410125732f;
    }
    else
    {
        phi12_0 = 0.0f;
    }
    var _S374 : vec3<f32> = vec3<f32>(0.0f);
    var _S375 : vec3<f32> = vec3<f32>(0.99989998340606689f);
    var root_0 : vec3<f32> = sqrt(clamp(base_f0_0, _S374, _S375));
    var _S376 : vec3<f32> = vec3<f32>(1.0f);
    var base_ior_0 : vec3<f32> = (_S376 + root_0) / (_S376 - root_0);
    var r23_0 : vec3<f32> = ir_schlick_0(ir_f0_from_ior_0(base_ior_0, film_ior_0), cos_theta2_0);
    var _S377 : f32 = 2.0f * film_ior_0 * thickness_0 * cos_theta2_0;
    var _S378 : vec3<f32> = vec3<f32>((3.1415927410125732f - phi12_0)) + select(_S374, vec3<f32>(3.1415927410125732f), (base_ior_0 < _S373));
    var _S379 : vec3<f32> = vec3<f32>(r12_0);
    var r123_0 : vec3<f32> = clamp(_S379 * r23_0, vec3<f32>(9.9999997473787516e-06f), _S375);
    var _S380 : vec3<f32> = sqrt(r123_0);
    var rs_0 : vec3<f32> = vec3<f32>((t121_0 * t121_0)) * r23_0 / (_S376 - r123_0);
    var _S381 : vec3<f32> = _S379 + rs_0;
    var cm_0 : vec3<f32> = rs_0 - vec3<f32>(t121_0);
    var intensity_0 : vec3<f32> = _S381;
    var m_3 : i32 = i32(1);
    loop
    {
        if((m_3 <= i32(2)))
        {
        }
        else
        {
            break;
        }
        var cm_1 : vec3<f32> = cm_0 * _S380;
        var _S382 : f32 = f32(m_3);
        var _S383 : vec3<f32> = intensity_0 + cm_1 * (vec3<f32>(2.0f) * ir_sensitivity_0(_S382 * _S377, vec3<f32>(_S382) * _S378));
        var _S384 : i32 = m_3 + i32(1);
        cm_0 = cm_1;
        intensity_0 = _S383;
        m_3 = _S384;
    }
    return max(intensity_0, _S374);
}

fn schlick_to_f0_0( f_2 : vec3<f32>,  cos_theta_0 : f32) -> vec3<f32>
{
    var x5_0 : f32 = clamp(pow(clamp(1.0f - cos_theta_0, 0.0f, 1.0f), 5.0f), 0.0f, 0.99989998340606689f);
    return (f_2 - vec3<f32>(x5_0)) / vec3<f32>((1.0f - x5_0));
}

fn multi_to_single_scatter_0( multiscatter_0 : vec3<f32>) -> vec3<f32>
{
    var s_3 : vec3<f32> = vec3<f32>(4.0971198081970215f) + vec3<f32>(4.2086300849914551f) * multiscatter_0 - sqrt(vec3<f32>(9.5921697616577148f) + (vec3<f32>(41.680801391601562f) + vec3<f32>(17.712600708007812f) * multiscatter_0) * multiscatter_0);
    return vec3<f32>(1.0f) - s_3 * s_3;
}

struct LightSlot_0
{
     valid_0 : bool,
     index_14 : u32,
     share_2 : f32,
     diffuse_share_0 : f32,
};

fn light_slot_0( walk_2 : LightWalk_0,  k_4 : u32,  rounds_0 : u32) -> LightSlot_0
{
    var slot_5 : LightSlot_0;
    var _S385 : bool = (k_4 < rounds_0);
    slot_5.valid_0 = _S385;
    slot_5.index_14 = u32(0);
    slot_5.share_2 = 1.0f;
    slot_5.diffuse_share_0 = 1.0f;
    if(!_S385)
    {
        return slot_5;
    }
    slot_5.index_14 = walk_index_0(walk_2, k_4);
    return slot_5;
}

fn spot_attenuation_0( light_4 : Light_0,  to_light_3 : vec3<f32>) -> f32
{
    var cutoff_1 : f32 = cos(light_4.spot_0.y);
    var t_2 : f32 = clamp((dot(- to_light_3, normalize(light_4.direction_0.xyz)) - cutoff_1) / max(cos(light_4.spot_0.x) - cutoff_1, 9.9999997473787516e-05f), 0.0f, 1.0f);
    return t_2 * t_2;
}

fn light_flags_0( light_5 : Light_0) -> u32
{
    return u32(max(light_5.position_0.w, 0.0f) + 0.5f);
}

fn light_attenuation_0( light_6 : Light_0,  at_13 : vec3<f32>,  l_0 : ptr<function, vec3<f32>>) -> f32
{
    var kind_2 : i32 = i32(light_6.kind_0.x + 0.5f);
    if(kind_2 == i32(1))
    {
        (*l_0) = normalize(- light_6.direction_0.xyz);
        return 1.0f;
    }
    var to_light_4 : vec3<f32> = light_6.position_0.xyz - at_13;
    var dist_1 : f32 = length(to_light_4);
    (*l_0) = to_light_4 / vec3<f32>(max(dist_1, 9.9999997473787516e-05f));
    var a_4 : vec3<f32> = light_6.attenuation_1.xyz;
    var attenuation_5 : f32 = 1.0f / max(a_4.x + a_4.y * dist_1 + a_4.z * dist_1 * dist_1, max(light_6.kind_0.w, 9.9999997473787516e-05f));
    var _S386 : f32 = light_6.attenuation_1.w;
    var attenuation_6 : f32;
    if((_S386 > 0.0f))
    {
        var reach_1 : f32 = dist_1 / _S386;
        var reach_2 : f32 = reach_1 * reach_1;
        attenuation_6 = attenuation_5 * clamp(1.0f - reach_2 * reach_2, 0.0f, 1.0f);
    }
    else
    {
        attenuation_6 = attenuation_5;
    }
    var _S387 : f32 = light_6.kind_0.z;
    var _S388 : bool;
    if((_S387 > 0.0f))
    {
        _S388 = (dist_1 > _S387);
    }
    else
    {
        _S388 = false;
    }
    if(_S388)
    {
        attenuation_6 = 0.0f;
    }
    if(kind_2 == i32(3))
    {
        attenuation_6 = attenuation_6 * spot_attenuation_0(light_6, (*l_0));
    }
    else
    {
        if((((light_flags_0(light_6)) & (u32(1)))) != u32(0))
        {
            attenuation_6 = attenuation_6 * max(dot(- (*l_0), normalize(light_6.direction_0.xyz)), 0.0f);
        }
    }
    return attenuation_6;
}

fn f_schlick_0( cos_theta_1 : f32,  f0_1 : vec3<f32>,  f90_0 : f32) -> vec3<f32>
{
    return f0_1 + (vec3<f32>(f90_0) - f0_1) * vec3<f32>(pow(clamp(1.0f - cos_theta_1, 0.0f, 1.0f), 5.0f));
}

fn d_ggx_anisotropic_0( n_dot_h_1 : f32,  t_dot_h_0 : f32,  b_dot_h_0 : f32,  at_14 : f32,  ab_0 : f32) -> f32
{
    var a2_0 : f32 = at_14 * ab_0;
    var f_3 : vec3<f32> = vec3<f32>(ab_0 * t_dot_h_0, at_14 * b_dot_h_0, a2_0 * n_dot_h_1);
    var w2_0 : f32 = a2_0 / max(dot(f_3, f_3), 9.99999971718068537e-10f);
    return a2_0 * w2_0 * w2_0 / 3.1415927410125732f;
}

fn v_ggx_anisotropic_0( n_dot_l_0 : f32,  n_dot_v_0 : f32,  t_dot_v_0 : f32,  b_dot_v_0 : f32,  t_dot_l_0 : f32,  b_dot_l_0 : f32,  at_15 : f32,  ab_1 : f32) -> f32
{
    return clamp(0.5f / max(n_dot_l_0 * length(vec3<f32>(at_15 * t_dot_v_0, ab_1 * b_dot_v_0, n_dot_v_0)) + n_dot_v_0 * length(vec3<f32>(at_15 * t_dot_l_0, ab_1 * b_dot_l_0, n_dot_l_0)), 9.9999997473787516e-06f), 0.0f, 1.0f);
}

fn d_ggx_0( n_dot_h_2 : f32,  alpha_0 : f32) -> f32
{
    var a2_1 : f32 = alpha_0 * alpha_0;
    var d_6 : f32 = n_dot_h_2 * n_dot_h_2 * (a2_1 - 1.0f) + 1.0f;
    return a2_1 / max(3.1415927410125732f * d_6 * d_6, 1.00000001168609742e-07f);
}

fn v_smith_ggx_correlated_0( n_dot_v_1 : f32,  n_dot_l_1 : f32,  alpha_1 : f32) -> f32
{
    var a2_2 : f32 = alpha_1 * alpha_1;
    var _S389 : f32 = 1.0f - a2_2;
    return 0.5f / max(n_dot_l_1 * sqrt(n_dot_v_1 * n_dot_v_1 * _S389 + a2_2) + n_dot_v_1 * sqrt(n_dot_l_1 * n_dot_l_1 * _S389 + a2_2), 9.9999997473787516e-06f);
}

fn d_charlie_0( sheen_roughness_0 : f32,  n_dot_h_3 : f32) -> f32
{
    var _S390 : f32 = max(sheen_roughness_0, 9.99999997475242708e-07f);
    var inv_r_0 : f32 = 1.0f / (_S390 * _S390);
    return (2.0f + inv_r_0) * pow(max(1.0f - n_dot_h_3 * n_dot_h_3, 0.0078125f), inv_r_0 * 0.5f) / 6.2831854820251465f;
}

fn lambda_sheen_helper_0( x_7 : f32,  alpha_g_0 : f32) -> f32
{
    var _S391 : f32 = 1.0f - alpha_g_0;
    var one_minus_alpha_sq_0 : f32 = _S391 * _S391;
    return mix(21.547300338745117f, 25.324499130249023f, one_minus_alpha_sq_0) / (1.0f + mix(3.8298699855804443f, 3.324350118637085f, one_minus_alpha_sq_0) * pow(x_7, mix(0.19822999835014343f, 0.16800999641418457f, one_minus_alpha_sq_0))) + mix(-1.9775999784469604f, -1.2739299535751343f, one_minus_alpha_sq_0) * x_7 + mix(-4.3205399513244629f, -4.8596701622009277f, one_minus_alpha_sq_0);
}

fn lambda_sheen_0( cos_theta_2 : f32,  alpha_g_1 : f32) -> f32
{
    if(((abs(cos_theta_2)) < 0.5f))
    {
        return exp(lambda_sheen_helper_0(cos_theta_2, alpha_g_1));
    }
    return exp(2.0f * lambda_sheen_helper_0(0.5f, alpha_g_1) - lambda_sheen_helper_0(1.0f - cos_theta_2, alpha_g_1));
}

fn v_sheen_0( n_dot_l_2 : f32,  n_dot_v_2 : f32,  sheen_roughness_1 : f32) -> f32
{
    var _S392 : f32 = max(sheen_roughness_1, 9.99999997475242708e-07f);
    var alpha_g_2 : f32 = _S392 * _S392;
    return clamp(1.0f / ((1.0f + lambda_sheen_0(n_dot_v_2, alpha_g_2) + lambda_sheen_0(n_dot_l_2, alpha_g_2)) * (4.0f * n_dot_v_2 * n_dot_l_2)), 0.0f, 1.0f);
}

fn env_irradiance_0( d_7 : vec3<f32>) -> vec3<f32>
{
    if(((ibl_mode_0()) > 1.5f))
    {
        var _S393 : vec4<f32> = vec4<f32>(environment_direction_0(d_7), 0.0f);
        var c_6 : vec3<f32> = (textureSampleLevel((irradiance_map_0), (environment_sampler_0), ((_S393)).xyz, i32(((_S393)).w), (0.0f))).xyz * vec3<f32>(zone_scene_0) * vec3<f32>(frame_0.ibl_0.z);
        var i_14 : u32 = u32(0);
        loop
        {
            if((i_14 < zone_count_0))
            {
            }
            else
            {
                break;
            }
            var _S394 : u32 = i_14;
            if(((zone_share_0[_S394]) > 0.0f))
            {
                var _S395 : vec4<f32> = vec4<f32>(d_7, zone_probe_0(i_14));
                c_6 = c_6 + (textureSampleLevel((irradiance_map_0), (environment_sampler_0), ((_S395)).xyz, i32(((_S395)).w), (0.0f))).xyz * vec3<f32>(zone_share_0[_S394]);
            }
            i_14 = i_14 + u32(1);
        }
        return c_6 * vec3<f32>(frame_0.ibl_0.y);
    }
    if(((ibl_mode_0()) > 0.5f))
    {
        return env_color_0(d_7) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0) * vec3<f32>(frame_0.ibl_0.z);
    }
    return frame_0.ambient_0.xyz * vec3<f32>(zone_all_0);
}

fn env_brdf_approx_0( n_dot_v_3 : f32,  rough_3 : f32) -> vec2<f32>
{
    var r_2 : vec4<f32> = vec4<f32>(rough_3) * vec4<f32>(-1.0f, -0.027499999850988388f, -0.57200002670288086f, 0.02199999988079071f) + vec4<f32>(1.0f, 0.042500000447034836f, 1.0399999618530273f, -0.039999999105930328f);
    var _S396 : f32 = r_2.x;
    return vec2<f32>(-1.0399999618530273f, 1.0399999618530273f) * vec2<f32>((min(_S396 * _S396, exp2(-9.2799997329711914f * n_dot_v_3)) * _S396 + r_2.y)) + r_2.zw;
}

fn probe_grid_present_0() -> bool
{
    return ((probe_grid_0.counts_0.x) > 0.0f);
}

fn probe_grid_coverage_0( world_7 : vec3<f32>) -> f32
{
    if(!probe_grid_present_0())
    {
        return 0.0f;
    }
    return 1.0f - smoothstep(0.0f, probe_grid_0.spacing_0.w, length(max(max(probe_grid_0.box_minimum_0.xyz - world_7, world_7 - probe_grid_0.box_maximum_0.xyz), vec3<f32>(0.0f))));
}

fn probe_grid_share_0() -> f32
{
    return clamp(1.0f - (zone_all_0 - zone_scene_0), 0.0f, 1.0f);
}

fn octahedral_fold_0( code_3 : vec2<f32>) -> vec2<f32>
{
    var _S397 : vec2<f32> = vec2<f32>(1.0f);
    return (_S397 - abs(code_3.yx)) * select(vec2<f32>(-1.0f), _S397, (code_3 >= vec2<f32>(0.0f)));
}

fn encode_normal_octahedral_0( normal_38 : vec3<f32>) -> vec2<f32>
{
    var n_2 : vec3<f32> = normal_38 / vec3<f32>((abs(normal_38.x) + abs(normal_38.y) + abs(normal_38.z)));
    if(((n_2.z) >= 0.0f))
    {
        return n_2.xy;
    }
    return octahedral_fold_0(n_2.xy);
}

fn probe_grid_row_0( cell_5 : vec3<i32>) -> i32
{
    var _S398 : vec3<i32> = vec3<i32>(probe_grid_0.counts_0.xyz + vec3<f32>(0.5f));
    return i32(41) * (cell_5.x + _S398.x * (cell_5.y + _S398.y * cell_5.z));
}

fn probe_grid_texel_0( row_1 : i32,  x_8 : i32,  y_5 : i32) -> vec2<f32>
{
    var at_16 : i32 = i32(8) * y_5 + x_8;
    var pair_0 : vec4<f32> = probe_grid_probes_0[row_1 + i32(9) + at_16 / i32(2)];
    var _S399 : vec2<f32>;
    if(((at_16 & (i32(1)))) == i32(0))
    {
        _S399 = pair_0.xy;
    }
    else
    {
        _S399 = pair_0.zw;
    }
    return _S399;
}

fn probe_grid_record_0( cell_6 : vec3<i32>,  dir_1 : vec3<f32>) -> vec2<f32>
{
    var _S400 : vec2<f32> = vec2<f32>(0.5f);
    var at_17 : vec2<f32> = vec2<f32>(0.5f) + (encode_normal_octahedral_0(dir_1) * _S400 + _S400) * vec2<f32>(6.0f);
    var _S401 : vec2<i32> = vec2<i32>(floor(at_17));
    var f_4 : vec2<f32> = at_17 - vec2<f32>(_S401);
    var row_2 : i32 = probe_grid_row_0(cell_6);
    var _S402 : i32 = _S401.x;
    var _S403 : i32 = _S401.y;
    var _S404 : i32 = _S402 + i32(1);
    var _S405 : vec2<f32> = vec2<f32>(f_4.x);
    var _S406 : i32 = _S403 + i32(1);
    return mix(mix(probe_grid_texel_0(row_2, _S402, _S403), probe_grid_texel_0(row_2, _S404, _S403), _S405), mix(probe_grid_texel_0(row_2, _S402, _S406), probe_grid_texel_0(row_2, _S404, _S406), _S405), vec2<f32>(f_4.y));
}

fn probe_grid_visible_0( distance_1 : f32,  record_1 : vec2<f32>) -> f32
{
    var _S407 : f32 = record_1.x;
    if((distance_1 <= _S407))
    {
        return 1.0f;
    }
    var variance_1 : f32 = abs(record_1.y - _S407 * _S407);
    var gap_0 : f32 = distance_1 - _S407;
    var bound_0 : f32 = variance_1 / (variance_1 + gap_0 * gap_0);
    return bound_0 * bound_0 * bound_0;
}

fn probe_grid_weight_0( cell_7 : vec3<i32>,  spatial_0 : f32,  receiver_3 : vec3<f32>,  n_3 : vec3<f32>) -> f32
{
    if((spatial_0 <= 0.0f))
    {
        return 0.0f;
    }
    var to_receiver_0 : vec3<f32> = receiver_3 - (probe_grid_0.minimum_0.xyz + vec3<f32>(cell_7) * probe_grid_0.spacing_0.xyz);
    var distance_2 : f32 = length(to_receiver_0);
    var dir_2 : vec3<f32>;
    if((distance_2 > 9.99999971718068537e-10f))
    {
        dir_2 = to_receiver_0 / vec3<f32>(distance_2);
    }
    else
    {
        dir_2 = vec3<f32>(0.0f, 0.0f, 1.0f);
    }
    var wrap_0 : f32 = (dot(- dir_2, n_3) + 1.0f) * 0.5f;
    var weight_0 : f32 = spatial_0 * (wrap_0 * wrap_0 + 0.20000000298023224f);
    var weight_1 : f32;
    if(((probe_grid_0.minimum_0.w) > 0.5f))
    {
        weight_1 = weight_0 * max(probe_grid_visible_0(distance_2, probe_grid_record_0(cell_7, dir_2)), 9.99999997475242708e-07f);
    }
    else
    {
        weight_1 = weight_0;
    }
    return weight_1;
}

fn probe_grid_basis_0( n_4 : vec3<f32>,  basis_0 : ptr<function, array<f32, i32(9)>>)
{
    var x_9 : f32 = n_4.x;
    var y_6 : f32 = n_4.y;
    var z_0 : f32 = n_4.z;
    (*basis_0)[i32(0)] = 0.282094806432724f;
    (*basis_0)[i32(1)] = 0.48860251903533936f * y_6;
    (*basis_0)[i32(2)] = 0.48860251903533936f * z_0;
    (*basis_0)[i32(3)] = 0.48860251903533936f * x_9;
    var _S408 : f32 = 1.0925484895706177f * x_9;
    (*basis_0)[i32(4)] = _S408 * y_6;
    (*basis_0)[i32(5)] = 1.0925484895706177f * y_6 * z_0;
    (*basis_0)[i32(6)] = 0.31539157032966614f * (3.0f * z_0 * z_0 - 1.0f);
    (*basis_0)[i32(7)] = _S408 * z_0;
    (*basis_0)[i32(8)] = 0.54627424478530884f * (x_9 * x_9 - y_6 * y_6);
    return;
}

fn probe_grid_diffuse_0( world_8 : vec3<f32>,  n_5 : vec3<f32>) -> vec3<f32>
{
    if(!probe_grid_present_0())
    {
        return vec3<f32>(0.0f);
    }
    var receiver_4 : vec3<f32> = world_8 + n_5 * vec3<f32>(probe_grid_0.box_minimum_0.w);
    var _S409 : vec3<i32> = vec3<i32>(probe_grid_0.counts_0.xyz + vec3<f32>(0.5f));
    var spacing_1 : vec3<f32> = probe_grid_0.spacing_0.xyz;
    var _S410 : vec3<f32> = vec3<f32>(9.99999971718068537e-10f);
    var _S411 : vec3<f32> = vec3<f32>(0.0f);
    var g_1 : vec3<f32> = clamp((receiver_4 - probe_grid_0.minimum_0.xyz) / max(spacing_1, _S410) * step(_S410, spacing_1), _S411, vec3<f32>(_S409 - vec3<i32>(i32(1))));
    var _S412 : vec3<i32> = vec3<i32>(i32(0));
    var base_0 : vec3<i32> = clamp(vec3<i32>(floor(g_1)), _S412, max(_S409 - vec3<i32>(i32(2)), _S412));
    var f_5 : vec3<f32> = g_1 - vec3<f32>(base_0);
    var k_5 : i32;
    if(((_S409.x) > i32(1)))
    {
        k_5 = i32(1);
    }
    else
    {
        k_5 = i32(0);
    }
    var r0_1 : i32;
    if(((_S409.y) > i32(1)))
    {
        r0_1 = i32(1);
    }
    else
    {
        r0_1 = i32(0);
    }
    var r1_1 : i32;
    if(((_S409.z) > i32(1)))
    {
        r1_1 = i32(1);
    }
    else
    {
        r1_1 = i32(0);
    }
    var more_0 : vec3<i32> = vec3<i32>(k_5, r0_1, r1_1);
    var cells_0 : array<vec3<i32>, i32(8)>;
    var weights_16 : array<f32, i32(8)>;
    var used_0 : u32;
    if(((probe_grid_0.counts_0.w) > 0.5f))
    {
        var _S413 : f32 = f_5.x;
        var _S414 : f32 = f_5.y;
        if((_S413 >= _S414))
        {
            if((_S413 >= (f_5.z)))
            {
                k_5 = i32(0);
            }
            else
            {
                k_5 = i32(2);
            }
        }
        else
        {
            if((_S414 >= (f_5.z)))
            {
                k_5 = i32(1);
            }
            else
            {
                k_5 = i32(2);
            }
        }
        var _S415 : bool = k_5 == i32(0);
        if(_S415)
        {
            r0_1 = i32(1);
        }
        else
        {
            r0_1 = i32(0);
        }
        var _S416 : bool = k_5 == i32(2);
        if(_S416)
        {
            r1_1 = i32(1);
        }
        else
        {
            r1_1 = i32(2);
        }
        var a2_3 : i32;
        if(((f_5[r0_1]) >= (f_5[r1_1])))
        {
            a2_3 = r0_1;
        }
        else
        {
            a2_3 = r1_1;
        }
        var a3_0 : i32;
        if(a2_3 == r0_1)
        {
            a3_0 = r1_1;
        }
        else
        {
            a3_0 = r0_1;
        }
        cells_0[i32(0)] = base_0;
        if(_S415)
        {
            r0_1 = i32(1);
        }
        else
        {
            r0_1 = i32(0);
        }
        if(k_5 == i32(1))
        {
            r1_1 = i32(1);
        }
        else
        {
            r1_1 = i32(0);
        }
        var _S417 : i32;
        if(_S416)
        {
            _S417 = i32(1);
        }
        else
        {
            _S417 = i32(0);
        }
        var _S418 : vec3<i32> = base_0 + more_0 * vec3<i32>(r0_1, r1_1, _S417);
        cells_0[i32(1)] = _S418;
        if(a2_3 == i32(0))
        {
            r0_1 = i32(1);
        }
        else
        {
            r0_1 = i32(0);
        }
        if(a2_3 == i32(1))
        {
            r1_1 = i32(1);
        }
        else
        {
            r1_1 = i32(0);
        }
        if(a2_3 == i32(2))
        {
            _S417 = i32(1);
        }
        else
        {
            _S417 = i32(0);
        }
        cells_0[i32(2)] = _S418 + more_0 * vec3<i32>(r0_1, r1_1, _S417);
        cells_0[i32(3)] = base_0 + more_0;
        weights_16[i32(0)] = 1.0f - f_5[k_5];
        weights_16[i32(1)] = f_5[k_5] - f_5[a2_3];
        weights_16[i32(2)] = f_5[a2_3] - f_5[a3_0];
        weights_16[i32(3)] = f_5[a3_0];
        used_0 = u32(4);
    }
    else
    {
        used_0 = u32(0);
        loop
        {
            if((used_0 < u32(8)))
            {
            }
            else
            {
                break;
            }
            var bits_0 : vec3<i32> = vec3<i32>(i32((used_0 & (u32(1)))), i32((((used_0 >> (u32(1)))) & (u32(1)))), i32((((used_0 >> (u32(2)))) & (u32(1)))));
            var share_3 : vec3<f32> = mix(vec3<f32>(1.0f) - f_5, f_5, vec3<f32>(bits_0));
            cells_0[used_0] = base_0 + bits_0 * more_0;
            weights_16[used_0] = share_3.x * share_3.y * share_3.z;
            used_0 = used_0 + u32(1);
        }
        used_0 = u32(8);
    }
    var heaviest_0 : f32 = 0.0f;
    var i_15 : u32 = u32(0);
    loop
    {
        if((i_15 < used_0))
        {
        }
        else
        {
            break;
        }
        var _S419 : f32 = probe_grid_weight_0(cells_0[i_15], weights_16[i_15], receiver_4, n_5);
        weights_16[i_15] = _S419;
        var _S420 : f32 = max(heaviest_0, _S419);
        var _S421 : u32 = i_15 + u32(1);
        heaviest_0 = _S420;
        i_15 = _S421;
    }
    var _S422 : f32 = heaviest_0 * 9.9999997473787516e-05f;
    var basis_1 : array<f32, i32(9)>;
    probe_grid_basis_0(n_5, &(basis_1));
    i_15 = u32(0);
    var sum_3 : vec3<f32> = _S411;
    var kept_0 : f32 = 0.0f;
    loop
    {
        if((i_15 < used_0))
        {
        }
        else
        {
            break;
        }
        var weight_2 : f32 = weights_16[i_15];
        var _S423 : bool;
        if(((weights_16[i_15]) <= 0.0f))
        {
            _S423 = true;
        }
        else
        {
            _S423 = (weight_2 < _S422);
        }
        if(_S423)
        {
            i_15 = i_15 + u32(1);
            continue;
        }
        var _S424 : i32 = probe_grid_row_0(cells_0[i_15]);
        k_5 = i32(0);
        var found_1 : vec3<f32> = _S411;
        loop
        {
            if((k_5 < i32(9)))
            {
            }
            else
            {
                break;
            }
            var found_2 : vec3<f32> = found_1 + vec3<f32>(basis_1[k_5]) * probe_grid_probes_0[_S424 + k_5].xyz;
            k_5 = k_5 + i32(1);
            found_1 = found_2;
        }
        var kept_1 : f32 = kept_0 + weight_2;
        sum_3 = sum_3 + vec3<f32>(weight_2) * max(found_1, _S411);
        kept_0 = kept_1;
        i_15 = i_15 + u32(1);
    }
    return sum_3 / vec3<f32>(max(kept_0, 1.00000000317107685e-30f));
}

fn probe_grid_intensity_0() -> f32
{
    return probe_grid_0.box_maximum_0.w;
}

fn probe_grid_normalisation_0( world_9 : vec3<f32>,  grid_along_0 : vec3<f32>,  probe_along_0 : vec3<f32>,  direct_0 : vec3<f32>) -> vec3<f32>
{
    var coverage_1 : f32 = probe_grid_coverage_0(world_9);
    if((coverage_1 <= 0.0f))
    {
        return vec3<f32>(1.0f);
    }
    var _S425 : vec3<f32> = vec3<f32>(9.9999997473787516e-05f);
    var _S426 : vec3<f32> = vec3<f32>(1.0f);
    return mix(_S426, select(_S426, clamp((grid_along_0 * vec3<f32>(probe_grid_intensity_0()) + direct_0) / max(probe_along_0, _S425), vec3<f32>(0.0f), _S426), (probe_along_0 > _S425)), vec3<f32>(coverage_1));
}

fn probe_grid_reflection_scale_0( world_10 : vec3<f32>,  r_3 : vec3<f32>,  direct_1 : vec3<f32>) -> vec3<f32>
{
    var along_0 : vec3<f32>;
    if(((probe_grid_coverage_0(world_10)) > 0.0f))
    {
        along_0 = probe_grid_diffuse_0(world_10, r_3);
    }
    else
    {
        along_0 = vec3<f32>(0.0f);
    }
    return probe_grid_normalisation_0(world_10, along_0, env_irradiance_0(r_3), direct_1);
}

fn probe_grid_reflected_0( world_11 : vec3<f32>,  r_4 : vec3<f32>) -> vec3<f32>
{
    var share_4 : f32 = probe_grid_coverage_0(world_11) * probe_grid_share_0();
    var _S427 : vec3<f32>;
    if((share_4 > 0.0f))
    {
        _S427 = vec3<f32>((share_4 * probe_grid_intensity_0())) * probe_grid_diffuse_0(world_11, r_4);
    }
    else
    {
        _S427 = vec3<f32>(0.0f);
    }
    return _S427;
}

fn mirror_reflected_0( eye_13 : vec3<f32>,  surroundings_0 : vec3<f32>,  weight_3 : vec3<f32>,  n_6 : vec3<f32>,  rough_4 : f32) -> vec3<f32>
{
    if(mirror_slot_0 == u32(0))
    {
        return surroundings_0;
    }
    var mirrored_1 : vec4<f32> = planar_sample_0(eye_13, n_6, rough_4);
    return vec3<f32>(mirror_states_0[mirror_slot_0].flags_2.y) * mix(surroundings_0, mirrored_1.xyz / vec3<f32>(max(frame_0.display_0.x, 9.99999997475242708e-07f)) * weight_3, vec3<f32>(mirrored_1.w));
}

fn scatter_load_0( uv_33 : vec2<f32>) -> vec4<f32>
{
    var width_2 : u32;
    var height_5 : u32;
    {var dim = textureDimensions((scatter_buffer_0));((width_2)) = dim.x;((height_5)) = dim.y;};
    var _S428 : vec3<i32> = vec3<i32>(clamp(vec2<i32>(floor(frame_0.area_0.xy + vec2<f32>(uv_33.x, 1.0f - uv_33.y) * frame_0.area_0.zw)), vec2<i32>(i32(0)), vec2<i32>(i32(width_2), i32(height_5)) - vec2<i32>(i32(1))), i32(0));
    return (textureLoad((scatter_buffer_0), ((_S428)).xy, ((_S428)).z));
}

fn measured_thickness_0( declared_0 : f32,  eye_14 : vec3<f32>) -> f32
{
    var clip_17 : vec4<f32> = (((vec4<f32>(eye_14, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var back_0 : vec4<f32> = scatter_load_0(clip_17.xy / vec2<f32>(clip_17.w) * vec2<f32>(0.5f) + vec2<f32>(0.5f));
    var _S429 : bool;
    if(((back_0.w) <= 0.0f))
    {
        _S429 = true;
    }
    else
    {
        _S429 = ((back_0.z) >= (eye_14.z));
    }
    if(_S429)
    {
        return declared_0;
    }
    return min(declared_0, distance(back_0.xyz, eye_14));
}

fn backdrop_at_0( at_18 : vec3<f32>,  mip_0 : f32) -> vec3<f32>
{
    var clip_18 : vec4<f32> = (((vec4<f32>(at_18, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var ndc_1 : vec2<f32> = clip_18.xy / vec2<f32>(clip_18.w);
    var texel_2 : vec3<f32> = (textureSampleLevel((backdrop_map_0), (environment_sampler_0), (clamp((frame_0.area_0.xy + vec2<f32>(ndc_1.x * 0.5f + 0.5f, 0.5f - ndc_1.y * 0.5f) * frame_0.area_0.zw) / frame_0.target_size_0.xy, vec2<f32>(0.0f), vec2<f32>(1.0f))), (mip_0))).xyz;
    var light_7 : vec3<f32>;
    if(((frame_0.extras_0.w) > 0.5f))
    {
        light_7 = texel_2;
    }
    else
    {
        light_7 = untoned_0(texel_2);
    }
    return light_7 / vec3<f32>(max(frame_0.display_0.x, 9.99999997475242708e-07f));
}

fn transmitted_light_0( n_7 : vec3<f32>,  v_1 : vec3<f32>,  eye_15 : vec3<f32>,  albedo_3 : vec3<f32>,  roughness_3 : f32,  f0_2 : vec3<f32>,  f90_1 : f32,  n_dot_v_4 : f32,  thickness_1 : f32) -> vec3<f32>
{
    var ior_0 : f32 = mapping_0.glass_0.y;
    var _S430 : vec3<f32> = vec3<f32>(1.0f);
    var absorption_0 : vec3<f32>;
    if(((mapping_0.attenuation_0.w) > 0.0f))
    {
        absorption_0 = exp(- (- log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(9.9999997473787516e-05f), _S430)) / vec3<f32>(mapping_0.attenuation_0.w)) * vec3<f32>(thickness_1));
    }
    else
    {
        absorption_0 = _S430;
    }
    var width_3 : u32;
    var height_6 : u32;
    var levels_0 : u32;
    {var dim = textureDimensions((backdrop_map_0), (u32(0)));((width_3)) = dim.x;((height_6)) = dim.y;((levels_0)) = textureNumLevels((backdrop_map_0));};
    var mip_1 : f32 = roughness_3 * clamp(ior_0 * 2.0f - 2.0f, 0.0f, 1.0f) * f32(levels_0 - u32(1));
    var behind_0 : vec3<f32>;
    var dispersion_0 : f32 = mapping_0.glass_0.w;
    if((dispersion_0 > 0.0f))
    {
        var half_spread_0 : f32 = (ior_0 - 1.0f) * 0.02500000037252903f * dispersion_0;
        var _S431 : vec3<f32> = vec3<f32>(ior_0 - half_spread_0, ior_0, ior_0 + half_spread_0);
        var c_7 : i32 = i32(0);
        loop
        {
            if((c_7 < i32(3)))
            {
            }
            else
            {
                break;
            }
            behind_0[c_7] = backdrop_at_0(eye_15 + refract(- v_1, n_7, 1.0f / max(_S431[c_7], 1.0001000165939331f)) * vec3<f32>(max(thickness_1, 0.0010000000474974513f)), mip_1)[c_7];
            c_7 = c_7 + i32(1);
        }
    }
    else
    {
        behind_0 = backdrop_at_0(eye_15 + refract(- v_1, n_7, 1.0f / max(ior_0, 1.0001000165939331f)) * vec3<f32>(max(thickness_1, 0.0010000000474974513f)), mip_1);
    }
    var table_0 : vec2<f32> = env_brdf_approx_0(n_dot_v_4, roughness_3);
    return behind_0 * albedo_3 * absorption_0 * (_S430 - (f0_2 * vec3<f32>(table_0.x) + vec3<f32>((f90_1 * table_0.y))));
}

fn scatter_view_position_0( uv_34 : vec2<f32>,  in_front_0 : f32) -> vec3<f32>
{
    var ndc_2 : vec2<f32> = uv_34 * vec2<f32>(2.0f) - vec2<f32>(1.0f);
    var z_1 : f32 = - in_front_0;
    var _S432 : mat4x4<f32> = mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]);
    var w_0 : f32 = _S432[i32(3)][i32(2)] * z_1 + _S432[i32(3)][i32(3)];
    return vec3<f32>((ndc_2.x * w_0 - _S432[i32(0)][i32(2)] * z_1 - _S432[i32(0)][i32(3)]) / _S432[i32(0)][i32(0)], (ndc_2.y * w_0 - _S432[i32(1)][i32(2)] * z_1 - _S432[i32(1)][i32(3)]) / _S432[i32(1)][i32(1)], z_1);
}

fn burley_setup_0( radius_1 : vec3<f32>) -> vec3<f32>
{
    var _S433 : vec3<f32> = vec3<f32>(1.0f);
    var a_5 : vec3<f32> = _S433 - vec3<f32>(0.80000001192092896f);
    return vec3<f32>(0.07957746833562851f) * radius_1 / (vec3<f32>(1.8999999761581421f) - _S433 + vec3<f32>(3.5f) * (a_5 * a_5));
}

fn burley_eval_0( d_8 : vec3<f32>,  r_5 : f32) -> vec3<f32>
{
    var third_0 : vec3<f32> = exp(vec3<f32>(- r_5) / (vec3<f32>(3.0f) * d_8));
    return (third_0 * third_0 * third_0 + third_0) / (vec3<f32>(4.0f) * d_8);
}

fn subsurface_light_0( multiscatter_1 : vec3<f32>,  diffuse_color_0 : vec3<f32>,  eye_16 : vec3<f32>,  distance_scale_0 : f32) -> vec3<f32>
{
    var scatter_distance_0 : vec3<f32> = vec3<f32>(distance_scale_0) * multiscatter_1;
    var _S434 : f32 = max(max(scatter_distance_0.x, scatter_distance_0.y), scatter_distance_0.z);
    var clip_19 : vec4<f32> = (((vec4<f32>(eye_16, 1.0f)) * (mat4x4<f32>(frame_0.projection_0.data_0[i32(0)][i32(0)], frame_0.projection_0.data_0[i32(1)][i32(0)], frame_0.projection_0.data_0[i32(2)][i32(0)], frame_0.projection_0.data_0[i32(3)][i32(0)], frame_0.projection_0.data_0[i32(0)][i32(1)], frame_0.projection_0.data_0[i32(1)][i32(1)], frame_0.projection_0.data_0[i32(2)][i32(1)], frame_0.projection_0.data_0[i32(3)][i32(1)], frame_0.projection_0.data_0[i32(0)][i32(2)], frame_0.projection_0.data_0[i32(1)][i32(2)], frame_0.projection_0.data_0[i32(2)][i32(2)], frame_0.projection_0.data_0[i32(3)][i32(2)], frame_0.projection_0.data_0[i32(0)][i32(3)], frame_0.projection_0.data_0[i32(1)][i32(3)], frame_0.projection_0.data_0[i32(2)][i32(3)], frame_0.projection_0.data_0[i32(3)][i32(3)]))));
    var uv_35 : vec2<f32> = clip_19.xy / vec2<f32>(clip_19.w) * vec2<f32>(0.5f) + vec2<f32>(0.5f);
    var texel_3 : vec2<f32> = vec2<f32>(1.0f) / frame_0.area_0.zw;
    var center_0 : vec4<f32> = scatter_load_0(uv_35);
    var _S435 : f32 = center_0.w;
    if((_S435 <= 0.0f))
    {
        return vec3<f32>(0.0f);
    }
    var here_0 : vec3<f32> = scatter_view_position_0(uv_35, _S435);
    var _S436 : f32 = texel_3.x;
    var reach_3 : f32 = _S434 / max(distance(here_0, scatter_view_position_0(uv_35 + vec2<f32>(0.5f * _S436, 0.0f), _S435)), 9.99999993922529029e-09f);
    if((reach_3 <= 1.0f))
    {
        return center_0.xyz * diffuse_color_0;
    }
    var _S437 : vec3<f32> = vec3<f32>(_S434);
    var _S438 : vec3<f32> = burley_setup_0(max(vec3<f32>(scatter_samples_0.taps_0[i32(55)].x), scatter_distance_0 / _S437) * _S437);
    var _S439 : vec3<f32> = vec3<f32>(0.0f);
    var total_weight_0 : vec3<f32> = _S439;
    var total_1 : vec3<f32> = _S439;
    var i_16 : u32 = u32(0);
    loop
    {
        if((i_16 < u32(55)))
        {
        }
        else
        {
            break;
        }
        var tap_0 : vec4<f32> = scatter_samples_0.taps_0[i_16];
        var _S440 : f32 = scatter_samples_0.taps_0[i_16].x;
        var at_19 : vec2<f32> = uv_35 + vec2<f32>(cos(_S440), sin(_S440)) * vec2<f32>((scatter_samples_0.taps_0[i_16].y * reach_3 * _S436));
        var found_3 : vec4<f32> = scatter_load_0(at_19);
        var _S441 : f32 = found_3.w;
        if((_S441 <= 0.0f))
        {
            i_16 = i_16 + u32(1);
            continue;
        }
        var weight_4 : vec3<f32> = burley_eval_0(_S438, distance(scatter_view_position_0(at_19, _S441), here_0)) * vec3<f32>(tap_0.z);
        var _S442 : vec3<f32> = total_1 + weight_4 * found_3.xyz;
        total_weight_0 = total_weight_0 + weight_4;
        total_1 = _S442;
        i_16 = i_16 + u32(1);
    }
    return total_1 / max(total_weight_0, vec3<f32>(9.9999997473787516e-05f)) * diffuse_color_0;
}

struct pixelOutput_5
{
    @location(0) output_14 : vec4<f32>,
};

struct pixelInput_5
{
    @location(0) eye_17 : vec3<f32>,
    @location(1) normal_39 : vec3<f32>,
    @location(2) uv_36 : vec2<f32>,
    @location(3) color_41 : vec4<f32>,
    @location(4) tangent_18 : vec4<f32>,
    @location(5) uv1_18 : vec2<f32>,
    @interpolate(flat) @location(6) instance_22 : u32,
    @location(7) uv3_16 : vec4<f32>,
    @location(8) local_8 : vec3<f32>,
    @location(9) fog_depth_16 : f32,
    @location(10) surface_4 : vec2<f32>,
    @location(11) previous_2 : vec4<f32>,
};

fn map_texel_0( _S443 : u32,  _S444 : texture_2d<f32>,  _S445 : sampler,  _S446 : vec2<f32>,  _S447 : f32) -> vec4<f32>
{
    return (textureSampleBias((_S444), (_S445), (_S446), (_S447)));
}

fn local_frame_0( _S448 : vec3<f32>,  _S449 : vec3<f32>) -> LocalFrame_0
{
    var _S450 : mat4x4<f32> = mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]);
    var _S451 : mat3x3<f32> = mat3x3<f32>(_S450[i32(0)].xyz, _S450[i32(1)].xyz, _S450[i32(2)].xyz);
    var result_15 : LocalFrame_0;
    result_15.position_8 = (((_S448 - move_of_0(_S450)) * (inverse3_0(_S451))));
    result_15.normal_11 = (((_S451) * (_S449)));
    result_15.eye_2 = local_eye_0();
    return result_15;
}

fn layer_coordinate_0( _S452 : u32,  _S453 : vec4<u32>,  _S454 : VertexOutput_0,  _S455 : vec3<f32>) -> vec3<f32>
{
    var _S456 : u32 = _S453.x;
    var coordinate_1 : u32 = (((_S456 >> (u32(2)))) & (u32(7)));
    var raw_0 : vec4<f32>;
    if(coordinate_1 == u32(1))
    {
        var _S457 : u32 = u32(2) * _S452;
        raw_0 = vec4<f32>(tex_gen_make_0((((_S456 >> (u32(6)))) & (u32(15))), mapping_0.layer_parameters_0[_S457], mapping_0.layer_parameters_0[_S457 + u32(1)], local_frame_0(_S454.eye_0, _S454.normal_5), _S454.eye_0, _S455), 1.0f);
    }
    else
    {
        if(coordinate_1 == u32(2))
        {
            raw_0 = _S454.uv3_2;
        }
        else
        {
            if(coordinate_1 == u32(3))
            {
                raw_0 = vec4<f32>((local_frame_0(_S454.eye_0, _S454.normal_5).position_8 - mapping_0.layer_box_low_0.xyz) / max(mapping_0.layer_box_size_0.xyz, vec3<f32>(9.99999997475242708e-07f)), 1.0f);
            }
            else
            {
                var _S458 : vec2<f32>;
                if(((((_S456 >> (u32(5)))) & (u32(1)))) == u32(1))
                {
                    _S458 = _S454.uv1_2;
                }
                else
                {
                    _S458 = _S454.uv_4;
                }
                raw_0 = vec4<f32>(_S458, 0.0f, 1.0f);
            }
        }
    }
    var _S459 : u32 = u32(3) * _S452;
    var st_1 : vec3<f32> = vec3<f32>(dot(mapping_0.layer_rows_0[_S459], raw_0), dot(mapping_0.layer_rows_0[_S459 + u32(1)], raw_0), dot(mapping_0.layer_rows_0[_S459 + u32(2)], raw_0));
    var _S460 : f32 = raw_0.w;
    var _S461 : f32;
    if(((abs(_S460)) > 9.99999997475242708e-07f))
    {
        _S461 = _S460;
    }
    else
    {
        _S461 = 1.0f;
    }
    return st_1 / vec3<f32>(_S461);
}

fn layer_lookup_0( _S462 : u32,  _S463 : vec4<u32>,  _S464 : LayerPoint_0) -> vec3<f32>
{
    if((((_S463.x) & (u32(3)))) == u32(2))
    {
        return to_world_0(reflect(normalize(_S464.input_4.eye_0), _S464.eye_normal_1));
    }
    return layer_coordinate_0(_S462, _S463, _S464.input_4, _S464.eye_normal_1);
}

fn layer_sample_0( _S465 : u32,  _S466 : vec4<u32>,  _S467 : LayerPoint_0,  _S468 : LayerPoint_0,  _S469 : LayerPoint_0) -> vec4<f32>
{
    var _S470 : vec3<f32> = layer_lookup_0(_S465, _S466, _S467);
    var dx_0 : vec3<f32> = layer_lookup_0(_S465, _S466, _S468) - _S470;
    var dy_0 : vec3<f32> = layer_lookup_0(_S465, _S466, _S469) - _S470;
    var kind_3 : u32 = ((_S466.x) & (u32(3)));
    if(kind_3 == u32(2))
    {
        return layer_texture_cube_0(_S465, _S470, dx_0, dy_0);
    }
    if(kind_3 == u32(3))
    {
        return layer_texture_volume_0(_S465, _S470, dx_0, dy_0);
    }
    return layer_texture_2d_0(_S465, _S470.xy, dx_0.xy, dy_0.xy);
}

fn texture_layered_0( _S471 : vec3<f32>,  _S472 : f32,  _S473 : vec3<f32>,  _S474 : bool,  _S475 : vec3<f32>,  _S476 : VertexOutput_0) -> vec4<f32>
{
    var start_0 : vec4<f32> = vec4<f32>(_S471, _S472);
    var factor_1 : vec4<f32> = mapping_0.layer_factor_0;
    var factor_2 : vec4<f32>;
    if(_S474)
    {
        factor_2 = vec4<f32>(srgb_to_linear_0(factor_1.xyz), factor_1.w);
    }
    else
    {
        factor_2 = factor_1;
    }
    var here_1 : LayerPoint_0 = LayerPoint_x24init_0(_S476, _S475);
    var across_5 : LayerPoint_0 = here_1;
    var down_4 : LayerPoint_0 = here_1;
    across_5.input_4.eye_0 = across_5.input_4.eye_0 + dpdx(_S476.eye_0);
    down_4.input_4.eye_0 = down_4.input_4.eye_0 + dpdy(_S476.eye_0);
    across_5.input_4.normal_5 = across_5.input_4.normal_5 + dpdx(_S476.normal_5);
    down_4.input_4.normal_5 = down_4.input_4.normal_5 + dpdy(_S476.normal_5);
    across_5.input_4.uv_4 = across_5.input_4.uv_4 + dpdx(_S476.uv_4);
    down_4.input_4.uv_4 = down_4.input_4.uv_4 + dpdy(_S476.uv_4);
    across_5.input_4.uv1_2 = across_5.input_4.uv1_2 + dpdx(_S476.uv1_2);
    down_4.input_4.uv1_2 = down_4.input_4.uv1_2 + dpdy(_S476.uv1_2);
    across_5.input_4.uv3_2 = across_5.input_4.uv3_2 + dpdx(_S476.uv3_2);
    down_4.input_4.uv3_2 = down_4.input_4.uv3_2 + dpdy(_S476.uv3_2);
    across_5.eye_normal_1 = across_5.eye_normal_1 + dpdx(_S475);
    down_4.eye_normal_1 = down_4.eye_normal_1 + dpdy(_S475);
    var _S477 : u32 = min(mapping_0.layer_count_0.x, u32(4));
    var current_0 : vec4<f32> = start_0;
    var i_17 : u32 = u32(0);
    loop
    {
        if((i_17 < _S477))
        {
        }
        else
        {
            break;
        }
        var info_1 : vec4<u32> = mapping_0.layer_info_0[i_17];
        var _S478 : u32 = mapping_0.layer_info_0[i_17].z;
        var source_1 : u32 = (_S478 & (u32(3)));
        var arg1_1 : vec4<f32>;
        if(source_1 == u32(1))
        {
            arg1_1 = start_0;
        }
        else
        {
            if(source_1 == u32(2))
            {
                arg1_1 = vec4<f32>(_S473, _S472);
            }
            else
            {
                if(source_1 == u32(3))
                {
                    arg1_1 = factor_2;
                }
                else
                {
                    if((((info_1.x) & (u32(3)))) == u32(0))
                    {
                        i_17 = i_17 + u32(1);
                        continue;
                    }
                    arg1_1 = layer_sample_0(i_17, info_1, here_1, across_5, down_4);
                    if(_S474)
                    {
                        arg1_1 = vec4<f32>(srgb_to_linear_0(arg1_1.xyz), arg1_1.w);
                    }
                }
            }
        }
        var function_code_0 : u32 = (((_S478 >> (u32(2)))) & (u32(3)));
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
        var _S479 : u32 = info_1.y;
        current_0 = clamp(vec4<f32>(layer_operation_0((_S479 & (u32(31))), arg1_1, current_0, start_0, factor_2).xyz, layer_operation_0((((_S479 >> (u32(5)))) & (u32(31))), arg1_1, current_0, start_0, factor_2).w), vec4<f32>(0.0f), vec4<f32>(1.0f));
        i_17 = i_17 + u32(1);
    }
    return current_0;
}

fn directional_lightmap_0( _S480 : texture_2d<f32>,  _S481 : sampler,  _S482 : vec2<f32>,  _S483 : vec3<f32>) -> vec3<f32>
{
    var width_4 : u32;
    var height_7 : u32;
    {var dim = textureDimensions((_S480));((width_4)) = dim.x;((height_7)) = dim.y;};
    var half_texel_0 : f32 = 0.5f / f32(width_4);
    var u_1 : f32 = clamp(saturate(_S482.x) * 0.5f, half_texel_0, 0.5f - half_texel_0);
    var _S484 : f32 = _S482.y;
    var first_3 : vec4<f32> = (textureSampleLevel((_S480), (_S481), (vec2<f32>(u_1, _S484)), (0.0f)));
    var second_0 : vec4<f32> = (textureSampleLevel((_S480), (_S481), (vec2<f32>(u_1 + 0.5f, _S484)), (0.0f)));
    var _S485 : vec3<f32> = first_3.xyz;
    var ambient_2 : vec3<f32> = vec3<f32>(8.0f) * _S485 * _S485;
    var held_1 : vec3<f32> = (second_0.xyz * vec3<f32>(255.0f) - vec3<f32>(128.0f)) / vec3<f32>(127.0f);
    var strength_0 : f32 = length(held_1);
    var direction_14 : vec3<f32>;
    if((strength_0 > 9.99999997475242708e-07f))
    {
        direction_14 = held_1 / vec3<f32>(strength_0);
    }
    else
    {
        direction_14 = vec3<f32>(0.0f, 1.0f, 0.0f);
    }
    var _S486 : f32 = first_3.w;
    var _S487 : f32 = second_0.w;
    return ambient_2 + vec3<f32>((24.0f * strength_0 * strength_0)) * vec3<f32>(_S486, _S487, saturate(1.0f - _S486 - _S487)) * vec3<f32>(max(dot(_S483, direction_14), 0.0f));
}

fn shade_0( _S488 : VertexOutput_0,  _S489 : bool,  _S490 : bool) -> vec4<f32>
{
    var local_light_0 : vec3<f32>;
    var diffuse_sum_0 : vec3<f32>;
    var scatter_light_0 : vec3<f32>;
    var kd_0 : vec3<f32>;
    var spec_0 : vec3<f32>;
    var sheen_sum_0 : vec3<f32>;
    var spec_1 : vec3<f32>;
    var d_9 : f32;
    var vis_0 : f32;
    var at_20 : f32;
    var ab_2 : f32;
    var front_0 : bool;
    if(STREAM_0 != u32(0))
    {
        front_0 = true;
    }
    else
    {
        front_0 = _S489;
    }
    var reflect_n_0 : vec3<f32>;
    if(front_0)
    {
        reflect_n_0 = normalize(_S488.normal_5);
    }
    else
    {
        reflect_n_0 = - normalize(_S488.normal_5);
    }
    var exposure_0 : f32 = frame_0.display_0.x;
    var _S491 : vec4<f32> = object_0.params_0;
    var maps_0 : u32 = u32(object_0.params_0.z + 0.5f);
    var flags_4 : u32 = u32(mapping_0.x3d_1.x + 0.5f);
    var _S492 : bool = omitted_0(u32(8192));
    var _S493 : bool = !_S492;
    var phong_0 : bool;
    if(_S493)
    {
        phong_0 = ((flags_4 & (u32(128)))) != u32(0);
    }
    else
    {
        phong_0 = false;
    }
    var baked_light_0 : bool = ((flags_4 & (u32(64)))) != u32(0);
    var document_0 : bool = ((frame_0.ambient_0.w) > 0.5f);
    var _S494 : vec4<f32> = object_0.flags_0;
    var unlit_0 : bool = ((object_0.flags_0.x) > 0.5f);
    var _S495 : vec4<f32> = object_0.scope_0;
    var lights_off_2 : u32 = u32(object_0.scope_0.x + 0.5f);
    environment_scoped_out_0 = ((object_0.scope_0.z) > 0.5f);
    var _S496 : vec4<f32> = vec4<f32>(0.0f);
    var _S497 : array<vec4<f32>, i32(8)> = array<vec4<f32>, i32(8)>(_S496, _S496, _S496, _S496, _S496, _S496, _S496, _S496);
    var _S498 : DrawState_0 = DrawState_x24init_0(_S496, _S496, _S496, _S496, _S496, _S497, _S496, _S496, _S496, _S496, _S496);
    var state_4 : DrawState_0;
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S499 : DrawState_std430_0 = draw_states_0[u32(_S495.y + 0.5f)];
        state_4.fog_1 = _S499.fog_1;
        state_4.flags_1 = _S499.flags_1;
        state_4.grid_ambient_0 = _S499.grid_ambient_0;
        state_4.grid_directional_0 = _S499.grid_directional_0;
        state_4.grid_direction_0 = _S499.grid_direction_0;
        state_4.planes_0 = _S499.planes_0;
        state_4.wave0_0 = _S499.wave0_0;
        state_4.wave1_0 = _S499.wave1_0;
        state_4.wave2_0 = _S499.wave2_0;
        state_4.wave3_0 = _S499.wave3_0;
        state_4.card_0 = _S499.card_0;
    }
    else
    {
        state_4 = _S498;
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
    clip_by_planes_0(state_4, plane_count_1, _S488.local_0);
    if(((FEATURES_0 & (u32(8)))) != u32(0))
    {
        mirror_slot_0 = u32(state_4.grid_ambient_0.w + 0.5f);
    }
    if(((FEATURES_0 & (u32(4)))) != u32(0))
    {
        zone_slot_0 = u32(state_4.grid_direction_0.w + 0.5f);
    }
    if((zone_slot_0 > u32(0)))
    {
        zone_shares_0((((vec4<f32>(_S488.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, ((ibl_mode_0()) > 1.5f));
    }
    var _S500 : DrawState_0 = state_4;
    local_fog_mode_0 = state_4.flags_1.x;
    local_fog_0 = state_4.fog_1;
    has_fog_depth_0 = ((state_4.flags_1.y) > 0.5f);
    vertex_fog_depth_0 = _S488.fog_depth_2;
    var _S501 : bool = ((frame_0.display_0.z) > 0.5f);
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
        draw_linear_1 = ((frame_0.x3d_0.y) > 0.5f);
    }
    else
    {
        draw_linear_1 = _S501;
    }
    var face_normal_0 : vec3<f32>;
    if(STREAM_0 != u32(0))
    {
        face_normal_0 = normalize(- _S488.eye_0);
    }
    else
    {
        face_normal_0 = normalize(cross(dpdy(_S488.eye_0), dpdx(_S488.eye_0)));
    }
    var footprint_2 : f32;
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        footprint_2 = length((fwidth((_S488.surface_0))));
    }
    else
    {
        footprint_2 = 0.0f;
    }
    var _S502 : vec4<f32> = vec4<f32>(1.0f);
    var _S503 : bool = ((maps_0 & (u32(1)))) != u32(0);
    var base_texel_0 : vec4<f32>;
    if(_S503)
    {
        base_texel_0 = map_texel_0(u32(0), base_texture_0, base_sampler_0, uv_for_0(u32(0), _S488.uv_4, _S488.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        base_texel_0 = _S502;
    }
    var _S504 : bool = ((maps_0 & (u32(2)))) != u32(0);
    var mr_texel_0 : vec4<f32>;
    if(_S504)
    {
        mr_texel_0 = map_texel_0(u32(1), metallic_roughness_texture_0, metallic_roughness_sampler_0, uv_for_0(u32(1), _S488.uv_4, _S488.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        mr_texel_0 = _S502;
    }
    const _S505 : vec3<f32> = vec3<f32>(0.5f, 0.5f, 1.0f);
    var _S506 : bool = ((maps_0 & (u32(4)))) != u32(0);
    var normal_texel_0 : vec3<f32>;
    if(_S506)
    {
        normal_texel_0 = map_texel_0(u32(2), normal_texture_0, normal_sampler_0, uv_for_0(u32(2), _S488.uv_4, _S488.uv1_2), frame_0.target_size_0.z).xyz;
    }
    else
    {
        normal_texel_0 = _S505;
    }
    var occlusion_0 : f32;
    if(((maps_0 & (u32(8)))) != u32(0))
    {
        occlusion_0 = 1.0f + _S494.y * (map_texel_0(u32(3), occlusion_texture_0, occlusion_sampler_0, uv_for_0(u32(3), _S488.uv_4, _S488.uv1_2), frame_0.target_size_0.z).x - 1.0f);
    }
    else
    {
        occlusion_0 = 1.0f;
    }
    var layered_0 : bool;
    if(baked_light_0)
    {
        layered_0 = ((_S491.w) > 0.5f);
    }
    else
    {
        layered_0 = false;
    }
    if(layered_0)
    {
        occlusion_0 = occlusion_0 * _S488.color_5.w;
    }
    var _S507 : vec3<f32> = vec3<f32>(1.0f);
    var glow_0 : vec3<f32>;
    if(((maps_0 & (u32(16)))) != u32(0))
    {
        var glow_1 : vec3<f32> = map_texel_0(u32(4), emissive_texture_0, emissive_sampler_0, uv_for_0(u32(4), _S488.uv_4, _S488.uv1_2), frame_0.target_size_0.z).xyz;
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
        glow_0 = _S507;
    }
    var _S508 : vec3<f32> = vec3<f32>(0.0f);
    var _S509 : u32 = (maps_0 & (u32(32)));
    var _S510 : bool = _S509 != u32(0);
    var light_texel_0 : vec3<f32>;
    var baked_0 : vec3<f32>;
    if(_S510)
    {
        var light_texel_1 : vec3<f32> = map_texel_0(u32(5), light_texture_0, light_sampler_0, uv_for_0(u32(5), _S488.uv_4, _S488.uv1_2), frame_0.target_size_0.z).xyz;
        var _S511 : vec3<f32> = light_texel_1 * vec3<f32>(object_0.emissive_0.w);
        light_texel_0 = light_texel_1;
        baked_0 = _S511;
    }
    else
    {
        light_texel_0 = _S508;
        baked_0 = _S508;
    }
    var transmission_texel_0 : vec4<f32> = ext_texel_0(u32(0), _S488.uv_4, _S488.uv1_2);
    var iridescence_thickness_texel_0 : vec4<f32> = ext_texel_0(u32(1), _S488.uv_4, _S488.uv1_2);
    var clearcoat_texel_0 : vec4<f32> = ext_texel_0(u32(2), _S488.uv_4, _S488.uv1_2);
    var clearcoat_roughness_texel_0 : vec4<f32> = ext_texel_0(u32(3), _S488.uv_4, _S488.uv1_2);
    var thickness_texel_0 : vec4<f32> = ext_texel_0(u32(4), _S488.uv_4, _S488.uv1_2);
    var anisotropy_texel_0 : vec4<f32> = ext_texel_0(u32(5), _S488.uv_4, _S488.uv1_2);
    var specular_texel_0 : vec4<f32> = ext_texel_0(u32(6), _S488.uv_4, _S488.uv1_2);
    var specular_color_texel_0 : vec4<f32> = ext_texel_0(u32(7), _S488.uv_4, _S488.uv1_2);
    var sheen_color_texel_0 : vec4<f32> = ext_texel_0(u32(8), _S488.uv_4, _S488.uv1_2);
    var sheen_roughness_texel_0 : vec4<f32> = ext_texel_0(u32(9), _S488.uv_4, _S488.uv1_2);
    var iridescence_texel_0 : vec4<f32> = ext_texel_0(u32(10), _S488.uv_4, _S488.uv1_2);
    var clearcoat_normal_texel_0 : vec4<f32> = ext_texel_0(u32(11), _S488.uv_4, _S488.uv1_2);
    var translucency_color_texel_0 : vec4<f32> = ext_texel_0(u32(12), _S488.uv_4, _S488.uv1_2);
    var translucency_texel_0 : vec4<f32> = ext_texel_0(u32(13), _S488.uv_4, _S488.uv1_2);
    var retroreflection_texel_0 : vec4<f32> = ext_texel_0(u32(14), _S488.uv_4, _S488.uv1_2);
    var multiscatter_texel_0 : vec4<f32> = ext_texel_0(u32(16), _S488.uv_4, _S488.uv1_2);
    var albedo_4 : vec3<f32> = object_0.base_color_0.xyz;
    var alpha_2 : f32 = object_0.base_color_0.w;
    var albedo_5 : vec3<f32>;
    var alpha_3 : f32;
    if(_S503)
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
        var _S512 : f32 = alpha_2 * base_texel_0.w;
        albedo_5 = albedo_4 * albedo_5;
        alpha_3 = _S512;
    }
    else
    {
        albedo_5 = albedo_4;
        alpha_3 = alpha_2;
    }
    var _S513 : bool = ((_S491.w) > 0.5f);
    if(_S513)
    {
        if(!baked_light_0)
        {
            albedo_5 = albedo_5 * _S488.color_5.xyz;
        }
        alpha_3 = alpha_3 * _S488.color_5.w;
    }
    if(_S493)
    {
        layered_0 = ((mapping_0.layer_count_0.x) > u32(0));
    }
    else
    {
        layered_0 = false;
    }
    var facing_0 : vec3<f32>;
    if(front_0)
    {
        facing_0 = normalize(_S488.normal_5);
    }
    else
    {
        facing_0 = - normalize(_S488.normal_5);
    }
    var eye_facing_0 : vec3<f32>;
    if(((frame_0.x3d_0.x) > 0.5f))
    {
        eye_facing_0 = face_normal_0;
    }
    else
    {
        eye_facing_0 = facing_0;
    }
    var n_8 : vec3<f32>;
    var n_9 : vec3<f32>;
    var alpha_4 : f32;
    if(layered_0)
    {
        if(phong_0)
        {
            if(_S513)
            {
                n_8 = _S488.color_5.xyz;
            }
            else
            {
                n_8 = albedo_4;
            }
            n_9 = mapping_0.specular_0.xyz;
        }
        else
        {
            n_8 = albedo_5;
            n_9 = _S507;
        }
        var _S514 : vec4<f32> = texture_layered_0(n_8, alpha_3, n_9, draw_linear_1, eye_facing_0, _S488);
        var _S515 : f32 = _S514.w;
        albedo_5 = _S514.xyz;
        alpha_4 = _S515;
    }
    else
    {
        alpha_4 = alpha_3;
    }
    var projected_0 : vec3<f32> = projected_color_0(_S488.eye_0, eye_facing_0, lights_off_2);
    var _S516 : bool = !phong_0;
    if(_S516)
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
    if(_S492)
    {
        hatch_style_0 = u32(0);
    }
    else
    {
        hatch_style_0 = u32(mapping_0.hatch_0.w + 0.5f);
    }
    var use_aniso_0 : bool;
    if((hatch_style_0 > u32(0)))
    {
        use_aniso_0 = on_hatch_0(hatch_style_0, _S488.clip_0.xy);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        return vec4<f32>(mapping_0.hatch_0.xyz, 1.0f);
    }
    if(_S493)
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
    if((alpha_4 < (_S494.w)))
    {
        discard;
    }
    var eye_distance_2 : f32 = length(_S488.eye_0);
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
    var _S517 : vec3<f32> = _S488.normal_5;
    if(((dot(_S517, _S517)) > 9.999999960041972e-13f))
    {
        n_8 = normalize(_S488.normal_5);
    }
    else
    {
        n_8 = face_normal_0;
    }
    if(!front_0)
    {
        n_8 = - n_8;
    }
    if(((frame_0.x3d_0.x) > 0.5f))
    {
        n_8 = face_normal_0;
    }
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var ripple_0 : vec2<f32> = wave_ripple_0(_S488.surface_0, footprint_2, state_4.wave0_0, state_4.wave1_0, state_4.wave2_0);
        var _S518 : f32 = ripple_0.x;
        if(_S518 != 0.0f)
        {
            use_aniso_0 = true;
        }
        else
        {
            use_aniso_0 = (ripple_0.y) != 0.0f;
        }
        if(use_aniso_0)
        {
            var _S519 : mat4x4<f32> = mat4x4<f32>(object_0.normal_matrix_0.data_0[i32(0)][i32(0)], object_0.normal_matrix_0.data_0[i32(1)][i32(0)], object_0.normal_matrix_0.data_0[i32(2)][i32(0)], object_0.normal_matrix_0.data_0[i32(3)][i32(0)], object_0.normal_matrix_0.data_0[i32(0)][i32(1)], object_0.normal_matrix_0.data_0[i32(1)][i32(1)], object_0.normal_matrix_0.data_0[i32(2)][i32(1)], object_0.normal_matrix_0.data_0[i32(3)][i32(1)], object_0.normal_matrix_0.data_0[i32(0)][i32(2)], object_0.normal_matrix_0.data_0[i32(1)][i32(2)], object_0.normal_matrix_0.data_0[i32(2)][i32(2)], object_0.normal_matrix_0.data_0[i32(3)][i32(2)], object_0.normal_matrix_0.data_0[i32(0)][i32(3)], object_0.normal_matrix_0.data_0[i32(1)][i32(3)], object_0.normal_matrix_0.data_0[i32(2)][i32(3)], object_0.normal_matrix_0.data_0[i32(3)][i32(3)]);
            n_8 = normalize(n_8 - vec3<f32>(_S518) * (((vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f)) * (_S519))).xyz - vec3<f32>(ripple_0.y) * (((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (_S519))).xyz);
        }
    }
    var handedness_0 : f32 = _S488.tangent_2.w;
    var handedness_1 : f32;
    if(handedness_0 == 0.0f)
    {
        handedness_1 = 1.0f;
    }
    else
    {
        handedness_1 = handedness_0;
    }
    var _S520 : vec3<f32> = _S488.tangent_2.xyz;
    var has_tangent_0 : bool = ((length(_S520)) > 0.0f);
    var tangent_across_0 : vec3<f32> = _S520 - n_8 * vec3<f32>(dot(n_8, _S520));
    if(_S506)
    {
        use_aniso_0 = has_tangent_0;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        use_aniso_0 = ((dot(tangent_across_0, tangent_across_0)) > 9.999999960041972e-13f);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        var t_3 : vec3<f32> = normalize(tangent_across_0);
        var tangent_normal_0 : vec3<f32> = normal_texel_0 * vec3<f32>(2.0f) - _S507;
        var mapped_0 : vec3<f32> = (((mat3x3<f32>(t_3, cross(n_8, t_3) * vec3<f32>(handedness_1), n_8)) * (vec3<f32>(tangent_normal_0.xy * vec2<f32>(_S494.z), tangent_normal_0.z))));
        if(((dot(mapped_0, mapped_0)) > 9.999999960041972e-13f))
        {
            n_9 = normalize(mapped_0);
        }
        else
        {
            n_9 = n_8;
        }
    }
    else
    {
        n_9 = n_8;
    }
    if(((ext_layer_0(u32(11))) >= i32(0)))
    {
        use_aniso_0 = has_tangent_0;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        use_aniso_0 = ((dot(tangent_across_0, tangent_across_0)) > 9.999999960041972e-13f);
    }
    else
    {
        use_aniso_0 = false;
    }
    var n_coat_0 : vec3<f32>;
    if(use_aniso_0)
    {
        var tc_0 : vec3<f32> = normalize(tangent_across_0);
        var coat_normal_0 : vec3<f32> = clearcoat_normal_texel_0.xyz * vec3<f32>(2.0f) - _S507;
        var coat_mapped_0 : vec3<f32> = (((mat3x3<f32>(tc_0, cross(n_8, tc_0) * vec3<f32>(handedness_1), n_8)) * (vec3<f32>(coat_normal_0.xy * vec2<f32>(mapping_0.coat_0.z), coat_normal_0.z))));
        if(((dot(coat_mapped_0, coat_mapped_0)) > 9.999999960041972e-13f))
        {
            n_coat_0 = normalize(coat_mapped_0);
        }
        else
        {
            n_coat_0 = n_8;
        }
    }
    else
    {
        n_coat_0 = n_8;
    }
    var metallic_1 : f32 = _S491.x;
    var roughness_factor_0 : f32 = _S491.y;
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
        if(_S504)
        {
            var _S521 : f32 = metallic_1 * mr_texel_0.z;
            roughness_factor_1 = roughness_factor_0 * mr_texel_0.y;
            metallic_2 = _S521;
        }
        else
        {
            roughness_factor_1 = roughness_factor_0;
            metallic_2 = metallic_1;
        }
    }
    var _S522 : WetSurface_0 = WetSurface_x24init_0(_S508, 0.0f, _S508, 0.0f, _S508, 0.0f, 0.0f);
    if(WEATHER_0 != u32(0))
    {
        use_aniso_0 = _S516;
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        use_aniso_0 = ((frame_0.weather_0[i32(1)].w) > 0.5f);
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
        var wet_2 : WetSurface_0 = wet_surface_0(frame_0.weather_0[i32(0)], frame_0.weather_0[i32(1)], (((vec4<f32>(_S488.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, to_world_0(face_normal_0), to_world_0(n_9), albedo_5, roughness_factor_1, metallic_2, ((flags_4 & (u32(2048)))) != u32(0));
        var _S523 : vec3<f32> = world_to_eye_0(wet_2.film_normal_0);
        n_8 = world_to_eye_0(wet_2.normal_32);
        albedo_5 = wet_2.albedo_0;
        roughness_factor_1 = wet_2.roughness_0;
        wet_1 = wet_2;
        wet_film_normal_0 = _S523;
    }
    else
    {
        n_8 = n_9;
        wet_1 = _S522;
        wet_film_normal_0 = n_coat_0;
    }
    var v_2 : vec3<f32> = normalize(- _S488.eye_0);
    var _S524 : f32 = max(dot(n_8, v_2), 9.9999997473787516e-05f);
    if((mirror_slot_0 > u32(0)))
    {
        use_aniso_0 = ((mirror_states_0[mirror_slot_0].flags_2.x) > 0.5f);
    }
    else
    {
        use_aniso_0 = false;
    }
    if(use_aniso_0)
    {
        return vec4<f32>(finish_0(planar_reflected_0(_S488.eye_0, env_radiance_0(to_world_0(reflect(- v_2, n_8)), 0.0f), n_8, 0.0f) * vec3<f32>(exposure_0), true, eye_distance_2, draw_linear_1), alpha_4);
    }
    var _S525 : f32 = max(dot(n_coat_0, v_2), 9.9999997473787516e-05f);
    var untextured_0 : vec3<f32>;
    var main_texture_0 : vec3<f32>;
    var ambient_material_1 : vec3<f32>;
    var specular_texel_colour_0 : vec3<f32>;
    var lit_5 : vec3<f32>;
    var diffuse_2 : vec3<f32>;
    var color_42 : vec3<f32>;
    var k_6 : u32;
    var shininess_1 : f32;
    var shadow_1 : f32;
    if(phong_0)
    {
        if(_S513)
        {
            untextured_0 = _S488.color_5.xyz;
        }
        else
        {
            untextured_0 = albedo_4;
        }
        if(_S503)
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
            main_texture_0 = _S507;
        }
        var gouraud_0 : bool = ((frame_0.x3d_0.z) > 0.5f);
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
            face_normal_0 = srgb_to_linear_0(projected_0);
        }
        else
        {
            face_normal_0 = projected_0;
        }
        var diffuse_3 : vec3<f32> = face_normal_0 * diffuse_2;
        var ambient_material_2 : vec3<f32> = vec3<f32>(mapping_0.x3d_1.y) * diffuse_3;
        if(_S510)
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
        if(_S504)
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
        var _S526 : vec2<f32> = _S488.clip_0.xy;
        var _S527 : LightWalk_0 = walk_lights_0(_S526);
        prepare_shadow_lookup_0(_S526);
        lit_5 = _S508;
        k_6 = u32(0);
        loop
        {
            if((k_6 < (_S527.count_1)))
            {
            }
            else
            {
                break;
            }
            var i_18 : u32 = walk_index_0(_S527, k_6);
            var light_8 : Light_0 = view_light_0(i_18);
            if(i32(light_8.kind_0.x + 0.5f) == i32(0))
            {
                front_0 = true;
            }
            else
            {
                front_0 = scoped_out_0(lights_off_2, i_18);
            }
            if(front_0)
            {
                k_6 = k_6 + u32(1);
                continue;
            }
            if(shadows_wanted_0())
            {
                shadow_1 = shadow_factor_0(i_18, _S488.eye_0, reflect_n_0, false);
            }
            else
            {
                shadow_1 = 1.0f;
            }
            lit_5 = lit_5 + phong_light_0(light_8, n_8, v_2, _S488.eye_0, diffuse_3, ambient_material_1, specular_material_1, shininess_1, shadow_1);
            k_6 = k_6 + u32(1);
        }
        var color_43 : vec3<f32> = object_0.emissive_0.xyz * glow_0 + vec3<f32>(occlusion_0) * lit_5;
        if(((flags_4 & (u32(4096)))) != u32(0))
        {
            color_42 = color_43 + vec3<f32>(0.20000000298023224f) * ambient_material_1;
        }
        else
        {
            color_42 = color_43;
        }
        if(gouraud_0)
        {
            if(layered_0)
            {
                var _S528 : vec4<f32> = texture_layered_0(color_42, alpha_3, specular_material_1, draw_linear_1, eye_facing_0, _S488);
                var _S529 : f32 = _S528.w;
                color_42 = _S528.xyz;
                alpha_3 = _S529;
            }
            else
            {
                color_42 = color_42 * main_texture_0;
                alpha_3 = alpha_4;
            }
        }
        else
        {
            alpha_3 = alpha_4;
        }
        if(document_0)
        {
            reflect_n_0 = color_42 * vec3<f32>(exposure_0);
        }
        else
        {
            reflect_n_0 = color_42;
        }
        return vec4<f32>(finish_0(reflect_n_0, document_0, eye_distance_2, draw_linear_1), alpha_3);
    }
    var roughness_4 : f32 = clamp(roughness_factor_1, 0.039999999105930328f, 1.0f);
    var _S530 : f32 = roughness_4 * roughness_4;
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
        var direction_15 : vec2<f32> = mapping_0.anisotropy_0.xy;
        if(((ext_layer_0(u32(5))) >= i32(0)))
        {
            var texel_direction_0 : vec2<f32> = anisotropy_texel_0.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f);
            var _S531 : f32 = direction_15.x;
            var _S532 : f32 = texel_direction_0.x;
            var _S533 : f32 = direction_15.y;
            var _S534 : f32 = texel_direction_0.y;
            var _S535 : f32 = anisotropy_1 * anisotropy_texel_0.z;
            ab_table_0 = vec2<f32>(_S531 * _S532 - _S533 * _S534, _S533 * _S532 + _S531 * _S534);
            shininess_1 = _S535;
        }
        else
        {
            ab_table_0 = direction_15;
            shininess_1 = anisotropy_1;
        }
        var across_6 : vec3<f32> = _S520 - n_8 * vec3<f32>(dot(n_8, _S520));
        if(((dot(across_6, across_6)) > 9.999999960041972e-13f))
        {
            untextured_0 = normalize(across_6);
        }
        else
        {
            untextured_0 = _S508;
        }
        var raw_1 : vec3<f32> = vec3<f32>(ab_table_0.x) * untextured_0 + vec3<f32>(ab_table_0.y) * (cross(n_8, untextured_0) * vec3<f32>(handedness_1));
        if(((dot(raw_1, raw_1)) > 9.99999993922529029e-09f))
        {
            phong_0 = ((dot(untextured_0, untextured_0)) > 9.99999993922529029e-09f);
        }
        else
        {
            phong_0 = false;
        }
        if(phong_0)
        {
            var ani_t_0 : vec3<f32> = normalize(raw_1);
            var ani_b_0 : vec3<f32> = normalize(cross(n_8, ani_t_0));
            if(shininess_1 != 0.0f)
            {
                phong_0 = ((dot(ani_b_0, ani_b_0)) > 9.99999993922529029e-09f);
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
            main_texture_0 = _S508;
            ambient_material_1 = _S508;
        }
    }
    else
    {
        use_aniso_0 = false;
        shininess_1 = anisotropy_1;
        main_texture_0 = _S508;
        ambient_material_1 = _S508;
    }
    var specular_to_linear_0 : vec3<f32> = specular_color_texel_0.xyz;
    var sheen_to_linear_0 : vec3<f32> = sheen_color_texel_0.xyz;
    var translucency_to_linear_0 : vec3<f32> = translucency_color_texel_0.xyz;
    if(draw_linear_1)
    {
        var _S536 : vec3<f32> = srgb_to_linear_0(sheen_to_linear_0);
        var _S537 : vec3<f32> = srgb_to_linear_0(translucency_to_linear_0);
        untextured_0 = srgb_to_linear_0(specular_to_linear_0);
        specular_texel_colour_0 = _S536;
        lit_5 = _S537;
    }
    else
    {
        untextured_0 = specular_to_linear_0;
        specular_texel_colour_0 = sheen_to_linear_0;
        lit_5 = translucency_to_linear_0;
    }
    var specular_weight_0 : f32 = mapping_0.specular_0.w * specular_texel_0.w;
    var specular_colour_0 : vec3<f32> = mapping_0.specular_0.xyz * untextured_0;
    var sheen_colour_0 : vec3<f32>;
    if(omitted_0(u32(128)))
    {
        sheen_colour_0 = _S508;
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
        face_normal_0 = specular_colour_0;
    }
    else
    {
        face_normal_0 = vec3<f32>((ior_root_0 * ior_root_0)) * specular_colour_0;
    }
    var diel_f0_0 : vec3<f32> = min(face_normal_0, _S507) * vec3<f32>(specular_weight_0);
    var f0_3 : vec3<f32> = mix(diel_f0_0, albedo_5, vec3<f32>(metallic_2));
    var f90_2 : f32 = mix(specular_weight_0, 1.0f, metallic_2);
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
    if((iridescence_1 > 0.0f))
    {
        var _S538 : f32 = mapping_0.iridescence_0.w;
        if(((ext_layer_0(u32(1))) >= i32(0)))
        {
            coat_1 = mix(mapping_0.iridescence_0.z, mapping_0.iridescence_0.w, iridescence_thickness_texel_0.y);
        }
        else
        {
            coat_1 = _S538;
        }
        f0_4 = mix(f0_3, clamp(schlick_to_f0_0(eval_iridescence_0(1.0f, mapping_0.iridescence_0.y, _S524, coat_1, f0_3), _S524), _S508, _S507), vec3<f32>(iridescence_1));
    }
    else
    {
        f0_4 = f0_3;
    }
    var _S539 : bool = omitted_0(u32(64));
    if(_S539)
    {
        coat_1 = 0.0f;
    }
    else
    {
        coat_1 = mapping_0.coat_0.x * clearcoat_texel_0.x;
    }
    var _S540 : f32 = mapping_0.coat_0.y * clearcoat_roughness_texel_0.y;
    var _S541 : WetSurface_0 = wet_1;
    var coat_roughness_0 : f32;
    var nc_dot_v_0 : f32;
    if(((wet_1.film_0) > coat_1))
    {
        var _S542 : f32 = max(dot(wet_film_normal_0, v_2), 9.9999997473787516e-05f);
        coat_1 = _S541.film_0;
        coat_roughness_0 = wet_1.film_roughness_0;
        n_coat_0 = wet_film_normal_0;
        nc_dot_v_0 = _S542;
    }
    else
    {
        coat_roughness_0 = _S540;
        nc_dot_v_0 = _S525;
    }
    var retro_0 : f32;
    if(_S539)
    {
        retro_0 = 0.0f;
    }
    else
    {
        retro_0 = mapping_0.coat_0.w * retroreflection_texel_0.x;
    }
    var _S543 : bool = omitted_0(u32(1024));
    var translucency_1 : f32;
    if(_S543)
    {
        translucency_1 = 0.0f;
    }
    else
    {
        translucency_1 = mapping_0.translucency_0.w * translucency_texel_0.w;
    }
    var translucency_tint_0 : vec3<f32> = mapping_0.translucency_0.xyz * lit_5;
    var transmit_0 : vec3<f32>;
    if(((mapping_0.attenuation_0.w) > 0.0f))
    {
        transmit_0 = translucency_tint_0 * mapping_0.attenuation_0.xyz;
    }
    else
    {
        transmit_0 = translucency_tint_0;
    }
    var volume_scatter_0 : bool;
    if(!_S543)
    {
        volume_scatter_0 = ((flags_4 & (u32(256)))) != u32(0);
    }
    else
    {
        volume_scatter_0 = false;
    }
    var multiscatter_2 : vec3<f32> = mapping_0.scatter_0.xyz;
    var multiscatter_3 : vec3<f32>;
    if(((ext_layer_0(u32(16))) >= i32(0)))
    {
        if(draw_linear_1)
        {
            face_normal_0 = srgb_to_linear_0(multiscatter_texel_0.xyz);
        }
        else
        {
            face_normal_0 = multiscatter_texel_0.xyz;
        }
        multiscatter_3 = multiscatter_2 * face_normal_0;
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
        var _S544 : vec3<f32> = _S507 - single_scatter_1;
        if(((mapping_0.attenuation_0.w) > 0.0f))
        {
            back_share_0 = exp(- (- log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(9.9999997473787516e-05f), _S507)) / vec3<f32>(mapping_0.attenuation_0.w)) * vec3<f32>((mapping_0.glass_0.z * thickness_texel_0.y * mean_scale_0(mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)])))));
        }
        else
        {
            back_share_0 = _S507;
        }
        var _S545 : vec3<f32> = back_share_0;
        back_share_0 = _S544;
        single_scatter_0 = single_scatter_1;
        volume_attenuation_0 = _S545;
    }
    else
    {
        back_share_0 = _S507;
        single_scatter_0 = _S508;
        volume_attenuation_0 = _S507;
    }
    var _S546 : vec2<f32> = _S488.clip_0.xy;
    var walk_3 : LightWalk_0 = walk_lights_0(_S546);
    prepare_shadow_lookup_0(_S546);
    var count_5 : u32;
    if(GBUFFER_ONLY_0 != u32(0))
    {
        count_5 = u32(0);
    }
    else
    {
        count_5 = walk_3.count_1;
    }
    var diffuse_sum_1 : vec3<f32> = _S508;
    var scatter_light_1 : vec3<f32> = _S508;
    var sheen_sum_1 : vec3<f32> = _S508;
    var specular_sum_0 : vec3<f32> = _S508;
    k_6 = u32(0);
    var local_light_1 : vec3<f32> = _S508;
    loop
    {
        if((k_6 < count_5))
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
        var light_9 : Light_0 = view_light_0(slot_6.index_14);
        var kind_4 : i32 = i32(light_9.kind_0.x + 0.5f);
        if(kind_4 == i32(0))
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
        var l_1 : vec3<f32>;
        var attenuation_7 : f32 = light_attenuation_0(light_9, _S488.eye_0, &(l_1));
        var _S547 : f32 = max(dot(n_8, l_1), 0.0f);
        if((attenuation_7 <= 0.0f))
        {
            k_6 = k_6 + u32(1);
            continue;
        }
        if(shadows_wanted_0())
        {
            if((_S547 > 0.0f))
            {
                layered_0 = true;
            }
            else
            {
                layered_0 = (translucency_1 > 0.0f);
            }
        }
        else
        {
            layered_0 = false;
        }
        if(layered_0)
        {
            shadow_1 = shadow_factor_0(slot_6.index_14, _S488.eye_0, reflect_n_0, false);
        }
        else
        {
            shadow_1 = 1.0f;
        }
        var radiance_base_0 : vec3<f32> = light_9.color_0.xyz * vec3<f32>(light_9.kind_0.y) * vec3<f32>(attenuation_7) * vec3<f32>(shadow_1) * vec3<f32>(slot_6.share_2);
        if(kind_4 != i32(1))
        {
            local_light_0 = local_light_1 + radiance_base_0 * vec3<f32>(_S547) * vec3<f32>(0.31830987334251404f);
        }
        else
        {
            local_light_0 = local_light_1;
        }
        if((translucency_1 > 0.0f))
        {
            var _S548 : vec3<f32> = vec3<f32>(0.31830987334251404f);
            var _S549 : vec3<f32> = vec3<f32>(max(dot(- n_8, l_1), 0.0f));
            var _S550 : vec3<f32> = vec3<f32>(slot_6.diffuse_share_0);
            var _S551 : vec3<f32> = diffuse_sum_1 + transmit_0 * vec3<f32>(translucency_1) * _S548 * _S549 * radiance_base_0 * back_share_0 * _S550;
            if(_S490)
            {
                diffuse_sum_0 = scatter_light_1 + _S550 * translucency_tint_0 * _S548 * radiance_base_0 * single_scatter_0 * (vec3<f32>(_S547) + _S549 * volume_attenuation_0 * (_S507 - single_scatter_0)) * vec3<f32>(translucency_1) * (_S507 - f_schlick_0(max(dot(normalize(l_1 + v_2), v_2), 0.0f), diel_f0_0, f90_2));
            }
            else
            {
                diffuse_sum_0 = scatter_light_1;
            }
            var _S552 : vec3<f32> = diffuse_sum_0;
            diffuse_sum_0 = _S551;
            scatter_light_0 = _S552;
        }
        else
        {
            diffuse_sum_0 = diffuse_sum_1;
            scatter_light_0 = scatter_light_1;
        }
        if((_S547 <= 0.0f))
        {
            diffuse_sum_1 = diffuse_sum_0;
            scatter_light_1 = scatter_light_0;
            local_light_1 = local_light_0;
            k_6 = k_6 + u32(1);
            continue;
        }
        var h_4 : vec3<f32> = normalize(l_1 + v_2);
        var _S553 : f32 = max(dot(n_8, h_4), 0.0f);
        var _S554 : f32 = max(dot(h_4, v_2), 0.0f);
        if(use_aniso_0)
        {
            var _S555 : f32 = max(_S530 * (1.0f + shininess_1), 9.9999997473787516e-06f);
            var _S556 : f32 = max(_S530 * (1.0f - shininess_1), 9.9999997473787516e-06f);
            var _S557 : f32 = v_ggx_anisotropic_0(_S547, _S524, dot(main_texture_0, v_2), dot(ambient_material_1, v_2), dot(main_texture_0, l_1), dot(ambient_material_1, l_1), _S555, _S556);
            d_9 = d_ggx_anisotropic_0(_S553, dot(main_texture_0, h_4), dot(ambient_material_1, h_4), _S555, _S556);
            vis_0 = _S557;
            at_20 = _S555;
            ab_2 = _S556;
        }
        else
        {
            var _S558 : f32 = v_smith_ggx_correlated_0(_S524, _S547, _S530);
            d_9 = d_ggx_0(_S553, _S530);
            vis_0 = _S558;
            at_20 = 0.0f;
            ab_2 = 0.0f;
        }
        var f_6 : vec3<f32> = f_schlick_0(_S554, f0_4, f90_2);
        var spec_2 : vec3<f32> = vec3<f32>((d_9 * vis_0)) * f_6;
        var _S559 : vec3<f32> = vec3<f32>((1.0f - metallic_2));
        var kd_1 : vec3<f32> = (_S507 - f_6) * _S559;
        if((retro_0 > 0.0f))
        {
            var vr_0 : vec3<f32> = reflect(- v_2, n_8);
            var hr_0 : vec3<f32> = normalize(l_1 + vr_0);
            var dr_0 : f32;
            if(use_aniso_0)
            {
                dr_0 = d_ggx_anisotropic_0(max(dot(n_8, hr_0), 0.0f), dot(main_texture_0, hr_0), dot(ambient_material_1, hr_0), at_20, ab_2);
            }
            else
            {
                dr_0 = d_ggx_0(max(dot(n_8, hr_0), 0.0f), _S530);
            }
            var fr_0 : vec3<f32> = f_schlick_0(max(dot(vr_0, hr_0), 0.0f), f0_4, f90_2);
            var _S560 : vec3<f32> = vec3<f32>(retro_0);
            var _S561 : vec3<f32> = mix(spec_2, vec3<f32>((dr_0 * vis_0)) * fr_0, _S560);
            kd_0 = mix(kd_1, (_S507 - fr_0) * _S559, _S560);
            spec_0 = _S561;
        }
        else
        {
            kd_0 = kd_1;
            spec_0 = spec_2;
        }
        var diffuse_4 : vec3<f32> = kd_0 * albedo_5 * vec3<f32>(0.31830987334251404f) * vec3<f32>((1.0f - translucency_1)) * vec3<f32>(slot_6.diffuse_share_0);
        if((any((sheen_colour_0 != _S508))))
        {
            var sr_0 : f32 = clamp(sheen_roughness_2, 0.0f, 1.0f);
            sheen_sum_0 = sheen_sum_1 + sheen_colour_0 * vec3<f32>(d_charlie_0(sr_0, _S553)) * vec3<f32>(v_sheen_0(_S547, _S524, sr_0)) * radiance_base_0 * vec3<f32>(_S547);
        }
        else
        {
            sheen_sum_0 = sheen_sum_1;
        }
        if((coat_1 > 0.0f))
        {
            var cc_r_0 : f32 = clamp(coat_roughness_0, 0.039999999105930328f, 1.0f);
            var cc_alpha_0 : f32 = cc_r_0 * cc_r_0;
            var _S562 : f32 = max(dot(n_coat_0, l_1), 0.0f);
            var cc_f_0 : f32 = 0.039999999105930328f + 0.95999997854232788f * pow(clamp(1.0f - _S554, 0.0f, 1.0f), 5.0f);
            var _S563 : vec3<f32> = vec3<f32>((1.0f - coat_1 * cc_f_0));
            var _S564 : vec3<f32> = spec_0 * _S563 + vec3<f32>((d_ggx_0(max(dot(n_coat_0, h_4), 0.0f), cc_alpha_0) * v_smith_ggx_correlated_0(nc_dot_v_0, _S562, cc_alpha_0) * cc_f_0 * _S562 * coat_1 / max(_S547, 9.9999997473787516e-05f)));
            diffuse_2 = diffuse_4 * _S563;
            spec_1 = _S564;
        }
        else
        {
            diffuse_2 = diffuse_4;
            spec_1 = spec_0;
        }
        var radiance_0 : vec3<f32> = radiance_base_0 * vec3<f32>(_S547);
        var _S565 : vec3<f32> = specular_sum_0 + spec_1 * radiance_0;
        diffuse_sum_1 = diffuse_sum_0 + diffuse_2 * radiance_0;
        scatter_light_1 = scatter_light_0;
        sheen_sum_1 = sheen_sum_0;
        specular_sum_0 = _S565;
        local_light_1 = local_light_0;
        k_6 = k_6 + u32(1);
    }
    if(use_aniso_0)
    {
        var ani_tangent_0 : vec3<f32> = cross(ambient_material_1, v_2);
        if(((dot(ani_tangent_0, ani_tangent_0)) > 9.99999993922529029e-09f))
        {
            reflect_n_0 = normalize(mix(normalize(cross(ani_tangent_0, ambient_material_1)), n_8, vec3<f32>((1.0f - shininess_1 * (1.0f - roughness_4)))));
        }
        else
        {
            reflect_n_0 = n_8;
        }
    }
    else
    {
        reflect_n_0 = n_8;
    }
    var n_world_0 : vec3<f32> = to_world_0(n_8);
    var _S566 : vec3<f32> = - v_2;
    var _S567 : vec3<f32> = reflect(_S566, reflect_n_0);
    var r_world_0 : vec3<f32> = to_world_0(_S567);
    var _S568 : vec3<f32> = vec3<f32>((1.0f - metallic_2));
    var _S569 : vec3<f32> = env_irradiance_0(n_world_0) * albedo_5 * _S568 * vec3<f32>(occlusion_0);
    var _S570 : bool = (translucency_1 > 0.0f);
    if(_S570)
    {
        local_light_0 = env_irradiance_0(- n_world_0);
    }
    else
    {
        local_light_0 = _S508;
    }
    var fill_1 : f32 = frame_0.ibl_0.z;
    if(((ibl_mode_0()) > 1.5f))
    {
        ab_table_0 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S524, roughness_4)), (0.0f))).xy;
    }
    else
    {
        ab_table_0 = env_brdf_approx_0(_S524, roughness_4);
    }
    if(((ibl_mode_0()) > 0.5f))
    {
        var _S571 : vec3<f32> = vec3<f32>(mix(fill_1, 1.0f, metallic_2));
        var ibl_weight_0 : vec3<f32> = f0_4 * vec3<f32>(ab_table_0.x) + vec3<f32>((f90_2 * ab_table_0.y));
        var reflection_0 : vec3<f32> = env_radiance_0(r_world_0, roughness_4) * _S571 * ibl_weight_0 * vec3<f32>(occlusion_0);
        if((retro_0 > 0.0f))
        {
            diffuse_sum_0 = mix(reflection_0, env_radiance_0(to_world_0(reflect(_S567, reflect_n_0)), roughness_4) * _S571 * ibl_weight_0 * vec3<f32>(occlusion_0), vec3<f32>(retro_0));
        }
        else
        {
            diffuse_sum_0 = reflection_0;
        }
        scatter_light_0 = ibl_weight_0;
    }
    else
    {
        diffuse_sum_0 = _S508;
        scatter_light_0 = _S508;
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
        phong_0 = ((ibl_mode_0()) <= 0.5f);
    }
    else
    {
        phong_0 = false;
    }
    if(phong_0)
    {
        var traced_ab_0 : vec2<f32> = env_brdf_approx_0(_S524, roughness_4);
        scatter_light_0 = f0_4 * vec3<f32>(traced_ab_0.x) + vec3<f32>((f90_2 * traced_ab_0.y));
    }
    if(_S510)
    {
        var baked_ab_0 : vec2<f32> = env_brdf_approx_0(_S524, roughness_4);
        if(((maps_0 & (u32(64)))) != u32(0))
        {
            var _S572 : vec3<f32> = directional_lightmap_0(light_texture_0, light_sampler_0, uv_for_0(u32(5), _S488.uv_4, _S488.uv1_2), n_world_0) * vec3<f32>(object_0.emissive_0.w);
            kd_0 = _S508;
            baked_0 = _S572;
        }
        else
        {
            kd_0 = _S569;
        }
        var _S573 : vec3<f32> = diffuse_sum_0 + baked_0 * (f0_4 * vec3<f32>(baked_ab_0.x) + vec3<f32>((f90_2 * baked_ab_0.y))) * vec3<f32>(occlusion_0);
        var _S574 : vec3<f32> = local_light_0 + baked_0;
        kd_0 = kd_0 + baked_0 * albedo_5 * _S568 * vec3<f32>(occlusion_0);
        diffuse_sum_0 = _S573;
        local_light_0 = _S574;
    }
    else
    {
        kd_0 = _S569;
    }
    var _S575 : f32 = _S500.flags_1.w;
    if((_S575 > 0.5f))
    {
        phong_0 = _S509 == u32(0);
    }
    else
    {
        phong_0 = false;
    }
    if(phong_0)
    {
        var grid_light_0 : vec3<f32> = state_4.grid_ambient_0.xyz + state_4.grid_directional_0.xyz * vec3<f32>(max(dot(n_world_0, state_4.grid_direction_0.xyz), 0.0f));
        var grid_ab_0 : vec2<f32> = env_brdf_approx_0(_S524, roughness_4);
        var _S576 : vec3<f32> = kd_0 + grid_light_0 * albedo_5 * _S568 * vec3<f32>(occlusion_0);
        var _S577 : vec3<f32> = local_light_0 + grid_light_0;
        diffuse_sum_0 = diffuse_sum_0 + grid_light_0 * (f0_4 * vec3<f32>(grid_ab_0.x) + vec3<f32>((f90_2 * grid_ab_0.y))) * vec3<f32>(occlusion_0);
        kd_0 = _S576;
        local_light_0 = _S577;
    }
    if(probe_grid_present_0())
    {
        phong_0 = _S509 == u32(0);
    }
    else
    {
        phong_0 = false;
    }
    var grid_lights_0 : bool;
    if(phong_0)
    {
        grid_lights_0 = (_S575 <= 0.5f);
    }
    else
    {
        grid_lights_0 = false;
    }
    var grid_world_0 : vec3<f32> = (((vec4<f32>(_S488.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    if(grid_lights_0)
    {
        var _S578 : f32 = probe_grid_coverage_0(grid_world_0);
        var share_5 : f32 = _S578 * probe_grid_share_0();
        if((_S578 > 0.0f))
        {
            spec_0 = probe_grid_diffuse_0(grid_world_0, n_world_0);
        }
        else
        {
            spec_0 = _S508;
        }
        if((any(((diffuse_sum_0 > _S508)))))
        {
            diffuse_sum_0 = diffuse_sum_0 * probe_grid_reflection_scale_0(grid_world_0, r_world_0, local_light_1);
        }
        var _S579 : vec3<f32> = mix(kd_0, spec_0 * vec3<f32>(probe_grid_intensity_0()) * albedo_5 * _S568 * vec3<f32>(occlusion_0), vec3<f32>(share_5));
        if(((ibl_mode_0()) <= 0.5f))
        {
            var reflected_ab_0 : vec2<f32> = env_brdf_approx_0(_S524, roughness_4);
            diffuse_sum_0 = diffuse_sum_0 + probe_grid_reflected_0(grid_world_0, r_world_0) * (f0_4 * vec3<f32>(reflected_ab_0.x) + vec3<f32>((f90_2 * reflected_ab_0.y))) * vec3<f32>(occlusion_0);
        }
        kd_0 = _S579;
    }
    var reflection_1 : vec3<f32> = mirror_reflected_0(_S488.eye_0, diffuse_sum_0, (f0_4 * vec3<f32>(ab_table_0.x) + vec3<f32>((f90_2 * ab_table_0.y))) * vec3<f32>(occlusion_0), n_8, roughness_4);
    var ambient_passed_0 : f32 = 1.0f - translucency_1;
    if(_S570)
    {
        var _S580 : vec3<f32> = kd_0 * vec3<f32>(ambient_passed_0) + transmit_0 * vec3<f32>(translucency_1) * _S568 * vec3<f32>(occlusion_0) * local_light_0 * back_share_0;
        if(_S490)
        {
            var scatter_table_0 : vec2<f32> = env_brdf_approx_0(_S524, roughness_4);
            scatter_light_1 = scatter_light_1 + translucency_tint_0 * vec3<f32>(translucency_1) * single_scatter_0 * (env_irradiance_0(n_world_0) + local_light_0 * volume_attenuation_0 * (_S507 - single_scatter_0)) * (_S507 - (diel_f0_0 * vec3<f32>(scatter_table_0.x) + vec3<f32>((f90_2 * scatter_table_0.y))));
        }
        spec_0 = _S580;
    }
    else
    {
        spec_0 = kd_0;
    }
    if(_S490)
    {
        return vec4<f32>(scatter_light_1, - _S488.eye_0.z);
    }
    if((coat_1 > 0.0f))
    {
        var coat_direction_0 : vec3<f32> = to_world_0(reflect(_S566, n_coat_0));
        if(((ibl_mode_0()) > 0.5f))
        {
            var coat_environment_0 : vec3<f32> = env_radiance_0(coat_direction_0, coat_roughness_0);
            if(grid_lights_0)
            {
                sheen_sum_0 = coat_environment_0 * probe_grid_reflection_scale_0(grid_world_0, coat_direction_0, local_light_1);
            }
            else
            {
                sheen_sum_0 = coat_environment_0;
            }
        }
        else
        {
            var coat_environment_1 : vec3<f32> = mix(env_color_0(coat_direction_0), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((coat_roughness_0 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
            if(grid_lights_0)
            {
                sheen_sum_0 = mix(coat_environment_1, probe_grid_reflected_0(grid_world_0, coat_direction_0), vec3<f32>((probe_grid_coverage_0(grid_world_0) * probe_grid_share_0())));
            }
            else
            {
                sheen_sum_0 = coat_environment_1;
            }
        }
        var coat_f_0 : f32 = 0.039999999105930328f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_0, 0.0f, 1.0f), 5.0f);
        var coat_attenuation_0 : f32 = 1.0f - coat_1 * coat_f_0;
        var _S581 : vec3<f32> = vec3<f32>(coat_attenuation_0);
        var _S582 : vec3<f32> = spec_0 * _S581;
        var _S583 : f32 = ambient_passed_0 * coat_attenuation_0;
        var _S584 : vec3<f32> = reflection_1 * _S581 + sheen_sum_0 * vec3<f32>(coat_f_0) * vec3<f32>(coat_1);
        var _S585 : vec3<f32> = scatter_light_0 * _S581;
        var base_share_0 : f32 = dot(_S585, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f));
        var coat_share_0 : f32 = coat_f_0 * coat_1;
        if(((ibl_mode_0()) > 0.5f))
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
            var coat_weight_0 : f32 = coat_share_0 / max(coat_share_0 + base_share_0, 9.9999997473787516e-05f);
            var _S586 : f32 = mix(roughness_4, clamp(coat_roughness_0, 0.039999999105930328f, 1.0f), coat_weight_0);
            var _S587 : vec3<f32> = _S585 + vec3<f32>(coat_share_0);
            diffuse_2 = normalize(mix(n_8, n_coat_0, vec3<f32>(coat_weight_0)));
            shadow_1 = _S586;
            scatter_light_0 = _S587;
        }
        else
        {
            diffuse_2 = n_8;
            shadow_1 = roughness_4;
        }
        var _S588 : f32 = shadow_1;
        shadow_1 = _S583;
        d_9 = _S588;
        spec_0 = _S582;
        diffuse_sum_0 = _S584;
    }
    else
    {
        shadow_1 = ambient_passed_0;
        diffuse_2 = n_8;
        d_9 = roughness_4;
        diffuse_sum_0 = reflection_1;
    }
    g_colour_0 = albedo_5 * _S568 * vec3<f32>(occlusion_0) * vec3<f32>(shadow_1);
    g_normal_0 = encode_normal_octahedral_0(diffuse_2);
    if((mirror_slot_0 > u32(0)))
    {
        footprint_2 = 5.0f;
    }
    else
    {
        footprint_2 = 1.0f;
    }
    const _S589 : vec3<f32> = vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f);
    g_surface_0 = vec4<f32>(d_9, metallic_2, footprint_2 / 255.0f, clamp(dot(albedo_5, _S589), 0.0f, 1.0f));
    var front_light_0 : vec3<f32> = kd_0 * vec3<f32>(shadow_1);
    var front_level_0 : f32 = dot(front_light_0, _S589);
    var _S590 : vec3<f32> = spec_0 - front_light_0;
    var _S591 : f32 = max(dot(_S590, _S589), 0.0f);
    if((front_level_0 > 9.99999993922529029e-09f))
    {
        vis_0 = min(_S591 / front_level_0, 2.0f);
    }
    else
    {
        vis_0 = 0.0f;
    }
    if((_S591 > 0.0f))
    {
        sheen_sum_0 = _S590 * vec3<f32>((vis_0 * front_level_0 / _S591));
    }
    else
    {
        sheen_sum_0 = _S508;
    }
    var _S592 : vec3<f32> = vec3<f32>(exposure_0);
    g_diffuse_0 = (front_light_0 + sheen_sum_0) * _S592;
    g_diffuse_share_0 = 1.0f + vis_0;
    g_specular_0 = diffuse_sum_0 * _S592;
    g_irradiance_0 = dot(env_irradiance_0(n_world_0), _S589) * exposure_0;
    g_weight_0 = scatter_light_0;
    var diffuse_term_0 : vec3<f32> = spec_0 + diffuse_sum_1;
    var specular_term_0 : vec3<f32> = diffuse_sum_0 + specular_sum_0;
    var specular_term_1 : vec3<f32>;
    if((any((sheen_colour_0 != _S508))))
    {
        var sr_1 : f32 = clamp(sheen_roughness_2, 0.0f, 1.0f);
        if(((ibl_mode_0()) > 1.5f))
        {
            at_20 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S524, sr_1)), (0.0f))).z;
        }
        else
        {
            at_20 = mix(0.039999999105930328f, 0.72000002861022949f, sr_1) * (1.0f - 0.40000000596046448f * _S524);
        }
        var _S593 : vec3<f32> = vec3<f32>((1.0f - max(max(sheen_colour_0.x, sheen_colour_0.y), sheen_colour_0.z) * at_20));
        var _S594 : vec3<f32> = specular_term_0 * _S593 + sheen_sum_1 + sheen_colour_0 * env_radiance_0(to_world_0(reflect(_S566, n_8)), sr_1) * vec3<f32>(at_20) * vec3<f32>(occlusion_0);
        spec_1 = diffuse_term_0 * _S593;
        specular_term_1 = _S594;
    }
    else
    {
        spec_1 = diffuse_term_0;
        specular_term_1 = specular_term_0;
    }
    if(omitted_0(u32(2048)))
    {
        at_20 = 0.0f;
    }
    else
    {
        at_20 = mapping_0.glass_0.x * transmission_texel_0.x;
    }
    if((at_20 > 0.0f))
    {
        var thickness_2 : f32 = mapping_0.glass_0.z * thickness_texel_0.y * mean_scale_0(mat4x4<f32>(object_0.model_view_0.data_0[i32(0)][i32(0)], object_0.model_view_0.data_0[i32(1)][i32(0)], object_0.model_view_0.data_0[i32(2)][i32(0)], object_0.model_view_0.data_0[i32(3)][i32(0)], object_0.model_view_0.data_0[i32(0)][i32(1)], object_0.model_view_0.data_0[i32(1)][i32(1)], object_0.model_view_0.data_0[i32(2)][i32(1)], object_0.model_view_0.data_0[i32(3)][i32(1)], object_0.model_view_0.data_0[i32(0)][i32(2)], object_0.model_view_0.data_0[i32(1)][i32(2)], object_0.model_view_0.data_0[i32(2)][i32(2)], object_0.model_view_0.data_0[i32(3)][i32(2)], object_0.model_view_0.data_0[i32(0)][i32(3)], object_0.model_view_0.data_0[i32(1)][i32(3)], object_0.model_view_0.data_0[i32(2)][i32(3)], object_0.model_view_0.data_0[i32(3)][i32(3)]));
        if(((flags_4 & (u32(256)))) == u32(0))
        {
        }
        else
        {
            front_0 = false;
        }
        if(front_0)
        {
            ab_2 = measured_thickness_0(thickness_2, _S488.eye_0);
        }
        else
        {
            ab_2 = thickness_2;
        }
        spec_1 = mix(spec_1, transmitted_light_0(n_8, v_2, _S488.eye_0, albedo_5, roughness_4, f0_4, f90_2, _S524, ab_2), vec3<f32>(at_20));
    }
    var _S595 : vec4<f32> = object_0.emissive_0;
    var _S596 : vec3<f32> = object_0.emissive_0.xyz * glow_0;
    if(((frame_0.x3d_0.w) > 0.0f))
    {
        front_0 = ((max(_S595.x, max(_S595.y, _S595.z))) >= (frame_0.x3d_0.w));
    }
    else
    {
        front_0 = false;
    }
    var emitted_0 : vec3<f32>;
    if(front_0)
    {
        emitted_0 = _S508;
    }
    else
    {
        emitted_0 = _S596;
    }
    if(baked_light_0)
    {
        front_0 = _S513;
    }
    else
    {
        front_0 = false;
    }
    if(front_0)
    {
        emitted_0 = emitted_0 + albedo_5 * _S488.color_5.xyz;
    }
    var color_44 : vec3<f32> = spec_1 + specular_term_1 + emitted_0;
    if(volume_scatter_0)
    {
        color_42 = color_44 + subsurface_light_0(multiscatter_3, translucency_tint_0 * multiscatter_3 / max(single_scatter_0, vec3<f32>(0.0010000000474974513f)), _S488.eye_0, mapping_0.scatter_0.w) * _S568 * vec3<f32>((1.0f - coat_1 * (0.039999999105930328f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_0, 0.0f, 1.0f), 5.0f)))) * vec3<f32>((1.0f - iridescence_1)) * vec3<f32>((1.0f - mapping_0.glass_0.x * transmission_texel_0.x));
    }
    else
    {
        color_42 = color_44;
    }
    return vec4<f32>(finish_0(color_42 * _S592, true, eye_distance_2, draw_linear_1), alpha_4);
}

@fragment
fn fragment_main( _S597 : pixelInput_5, @builtin(front_facing) front_1 : bool, @invariant @builtin(position) clip_20 : vec4<f32>) -> pixelOutput_5
{
    var _S598 : VertexOutput_0 = VertexOutput_0( clip_20, _S597.eye_17, _S597.normal_39, _S597.uv_36, _S597.color_41, _S597.tangent_18, _S597.uv1_18, _S597.instance_22, _S597.uv3_16, _S597.local_8, _S597.fog_depth_16, _S597.surface_4, _S597.previous_2 );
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
    var _S599 : array<f32, i32(4)>;
    _S2(&(_S599));
    zone_share_0 = _S599;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S600 : vec4<f32> = shade_0(_S598, front_1, false);
    var _S601 : pixelOutput_5 = pixelOutput_5( _S600 );
    return _S601;
}

struct pixelOutput_6
{
    @location(0) output_15 : vec4<f32>,
};

struct pixelInput_6
{
    @location(0) eye_18 : vec3<f32>,
    @location(1) normal_40 : vec3<f32>,
    @location(2) uv_37 : vec2<f32>,
    @location(3) color_45 : vec4<f32>,
    @location(4) tangent_19 : vec4<f32>,
    @location(5) uv1_19 : vec2<f32>,
    @interpolate(flat) @location(6) instance_23 : u32,
    @location(7) uv3_17 : vec4<f32>,
    @location(8) local_9 : vec3<f32>,
    @location(9) fog_depth_17 : f32,
    @location(10) surface_5 : vec2<f32>,
    @location(11) previous_3 : vec4<f32>,
};

fn map_texel_1( _S602 : u32,  _S603 : u32,  _S604 : texture_2d<f32>,  _S605 : sampler,  _S606 : vec2<f32>,  _S607 : f32) -> vec4<f32>
{
    return (textureSampleBias((_S604), (_S605), (_S606), (_S607)));
}

fn local_frame_1( _S608 : vec3<f32>,  _S609 : vec3<f32>,  _S610 : u32) -> LocalFrame_0
{
    var _S611 : mat4x4<f32> = mat4x4<f32>(instances_0[_S610].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S610].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S610].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S610].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S610].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S610].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S610].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S610].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S610].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S610].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S610].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S610].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S610].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S610].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S610].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S610].model_view_0.data_2[i32(3)][i32(3)]);
    var _S612 : mat3x3<f32> = mat3x3<f32>(_S611[i32(0)].xyz, _S611[i32(1)].xyz, _S611[i32(2)].xyz);
    var result_16 : LocalFrame_0;
    result_16.position_8 = (((_S608 - move_of_0(_S611)) * (inverse3_0(_S612))));
    result_16.normal_11 = (((_S612) * (_S609)));
    result_16.eye_2 = local_eye_1(_S610);
    return result_16;
}

fn layer_coordinate_1( _S613 : u32,  _S614 : vec4<u32>,  _S615 : VertexOutput_0,  _S616 : vec3<f32>,  _S617 : u32) -> vec3<f32>
{
    var _S618 : u32 = _S614.x;
    var coordinate_2 : u32 = (((_S618 >> (u32(2)))) & (u32(7)));
    var raw_2 : vec4<f32>;
    if(coordinate_2 == u32(1))
    {
        var _S619 : u32 = u32(2) * _S613;
        raw_2 = vec4<f32>(tex_gen_make_0((((_S618 >> (u32(6)))) & (u32(15))), mapping_0.layer_parameters_0[_S619], mapping_0.layer_parameters_0[_S619 + u32(1)], local_frame_1(_S615.eye_0, _S615.normal_5, _S617), _S615.eye_0, _S616), 1.0f);
    }
    else
    {
        if(coordinate_2 == u32(2))
        {
            raw_2 = _S615.uv3_2;
        }
        else
        {
            if(coordinate_2 == u32(3))
            {
                raw_2 = vec4<f32>((local_frame_1(_S615.eye_0, _S615.normal_5, _S617).position_8 - mapping_0.layer_box_low_0.xyz) / max(mapping_0.layer_box_size_0.xyz, vec3<f32>(9.99999997475242708e-07f)), 1.0f);
            }
            else
            {
                var _S620 : vec2<f32>;
                if(((((_S618 >> (u32(5)))) & (u32(1)))) == u32(1))
                {
                    _S620 = _S615.uv1_2;
                }
                else
                {
                    _S620 = _S615.uv_4;
                }
                raw_2 = vec4<f32>(_S620, 0.0f, 1.0f);
            }
        }
    }
    var _S621 : u32 = u32(3) * _S613;
    var st_2 : vec3<f32> = vec3<f32>(dot(mapping_0.layer_rows_0[_S621], raw_2), dot(mapping_0.layer_rows_0[_S621 + u32(1)], raw_2), dot(mapping_0.layer_rows_0[_S621 + u32(2)], raw_2));
    var _S622 : f32 = raw_2.w;
    var _S623 : f32;
    if(((abs(_S622)) > 9.99999997475242708e-07f))
    {
        _S623 = _S622;
    }
    else
    {
        _S623 = 1.0f;
    }
    return st_2 / vec3<f32>(_S623);
}

fn layer_lookup_1( _S624 : u32,  _S625 : vec4<u32>,  _S626 : LayerPoint_0,  _S627 : u32) -> vec3<f32>
{
    if((((_S625.x) & (u32(3)))) == u32(2))
    {
        return to_world_0(reflect(normalize(_S626.input_4.eye_0), _S626.eye_normal_1));
    }
    return layer_coordinate_1(_S624, _S625, _S626.input_4, _S626.eye_normal_1, _S627);
}

fn layer_sample_1( _S628 : u32,  _S629 : vec4<u32>,  _S630 : LayerPoint_0,  _S631 : LayerPoint_0,  _S632 : LayerPoint_0,  _S633 : u32) -> vec4<f32>
{
    var _S634 : vec3<f32> = layer_lookup_1(_S628, _S629, _S630, _S633);
    var dx_1 : vec3<f32> = layer_lookup_1(_S628, _S629, _S631, _S633) - _S634;
    var dy_1 : vec3<f32> = layer_lookup_1(_S628, _S629, _S632, _S633) - _S634;
    var kind_5 : u32 = ((_S629.x) & (u32(3)));
    if(kind_5 == u32(2))
    {
        return layer_texture_cube_0(_S628, _S634, dx_1, dy_1);
    }
    if(kind_5 == u32(3))
    {
        return layer_texture_volume_0(_S628, _S634, dx_1, dy_1);
    }
    return layer_texture_2d_0(_S628, _S634.xy, dx_1.xy, dy_1.xy);
}

fn texture_layered_1( _S635 : vec3<f32>,  _S636 : f32,  _S637 : vec3<f32>,  _S638 : bool,  _S639 : vec3<f32>,  _S640 : VertexOutput_0,  _S641 : u32) -> vec4<f32>
{
    var start_1 : vec4<f32> = vec4<f32>(_S635, _S636);
    var factor_3 : vec4<f32> = mapping_0.layer_factor_0;
    var factor_4 : vec4<f32>;
    if(_S638)
    {
        factor_4 = vec4<f32>(srgb_to_linear_0(factor_3.xyz), factor_3.w);
    }
    else
    {
        factor_4 = factor_3;
    }
    var here_2 : LayerPoint_0 = LayerPoint_x24init_0(_S640, _S639);
    var across_7 : LayerPoint_0 = here_2;
    var down_5 : LayerPoint_0 = here_2;
    across_7.input_4.eye_0 = across_7.input_4.eye_0 + dpdx(_S640.eye_0);
    down_5.input_4.eye_0 = down_5.input_4.eye_0 + dpdy(_S640.eye_0);
    across_7.input_4.normal_5 = across_7.input_4.normal_5 + dpdx(_S640.normal_5);
    down_5.input_4.normal_5 = down_5.input_4.normal_5 + dpdy(_S640.normal_5);
    across_7.input_4.uv_4 = across_7.input_4.uv_4 + dpdx(_S640.uv_4);
    down_5.input_4.uv_4 = down_5.input_4.uv_4 + dpdy(_S640.uv_4);
    across_7.input_4.uv1_2 = across_7.input_4.uv1_2 + dpdx(_S640.uv1_2);
    down_5.input_4.uv1_2 = down_5.input_4.uv1_2 + dpdy(_S640.uv1_2);
    across_7.input_4.uv3_2 = across_7.input_4.uv3_2 + dpdx(_S640.uv3_2);
    down_5.input_4.uv3_2 = down_5.input_4.uv3_2 + dpdy(_S640.uv3_2);
    across_7.eye_normal_1 = across_7.eye_normal_1 + dpdx(_S639);
    down_5.eye_normal_1 = down_5.eye_normal_1 + dpdy(_S639);
    var _S642 : u32 = min(mapping_0.layer_count_0.x, u32(4));
    var current_1 : vec4<f32> = start_1;
    var i_19 : u32 = u32(0);
    loop
    {
        if((i_19 < _S642))
        {
        }
        else
        {
            break;
        }
        var info_2 : vec4<u32> = mapping_0.layer_info_0[i_19];
        var _S643 : u32 = mapping_0.layer_info_0[i_19].z;
        var source_2 : u32 = (_S643 & (u32(3)));
        var arg1_2 : vec4<f32>;
        if(source_2 == u32(1))
        {
            arg1_2 = start_1;
        }
        else
        {
            if(source_2 == u32(2))
            {
                arg1_2 = vec4<f32>(_S637, _S636);
            }
            else
            {
                if(source_2 == u32(3))
                {
                    arg1_2 = factor_4;
                }
                else
                {
                    if((((info_2.x) & (u32(3)))) == u32(0))
                    {
                        i_19 = i_19 + u32(1);
                        continue;
                    }
                    arg1_2 = layer_sample_1(i_19, info_2, here_2, across_7, down_5, _S641);
                    if(_S638)
                    {
                        arg1_2 = vec4<f32>(srgb_to_linear_0(arg1_2.xyz), arg1_2.w);
                    }
                }
            }
        }
        var function_code_1 : u32 = (((_S643 >> (u32(2)))) & (u32(3)));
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
        var _S644 : u32 = info_2.y;
        current_1 = clamp(vec4<f32>(layer_operation_0((_S644 & (u32(31))), arg1_2, current_1, start_1, factor_4).xyz, layer_operation_0((((_S644 >> (u32(5)))) & (u32(31))), arg1_2, current_1, start_1, factor_4).w), vec4<f32>(0.0f), vec4<f32>(1.0f));
        i_19 = i_19 + u32(1);
    }
    return current_1;
}

fn directional_lightmap_1( _S645 : u32,  _S646 : texture_2d<f32>,  _S647 : sampler,  _S648 : vec2<f32>,  _S649 : vec3<f32>) -> vec3<f32>
{
    var width_5 : u32;
    var height_8 : u32;
    {var dim = textureDimensions((_S646));((width_5)) = dim.x;((height_8)) = dim.y;};
    var half_texel_1 : f32 = 0.5f / f32(width_5);
    var u_2 : f32 = clamp(saturate(_S648.x) * 0.5f, half_texel_1, 0.5f - half_texel_1);
    var _S650 : f32 = _S648.y;
    var first_4 : vec4<f32> = (textureSampleLevel((_S646), (_S647), (vec2<f32>(u_2, _S650)), (0.0f)));
    var second_1 : vec4<f32> = (textureSampleLevel((_S646), (_S647), (vec2<f32>(u_2 + 0.5f, _S650)), (0.0f)));
    var _S651 : vec3<f32> = first_4.xyz;
    var ambient_3 : vec3<f32> = vec3<f32>(8.0f) * _S651 * _S651;
    var held_2 : vec3<f32> = (second_1.xyz * vec3<f32>(255.0f) - vec3<f32>(128.0f)) / vec3<f32>(127.0f);
    var strength_1 : f32 = length(held_2);
    var direction_16 : vec3<f32>;
    if((strength_1 > 9.99999997475242708e-07f))
    {
        direction_16 = held_2 / vec3<f32>(strength_1);
    }
    else
    {
        direction_16 = vec3<f32>(0.0f, 1.0f, 0.0f);
    }
    var _S652 : f32 = first_4.w;
    var _S653 : f32 = second_1.w;
    return ambient_3 + vec3<f32>((24.0f * strength_1 * strength_1)) * vec3<f32>(_S652, _S653, saturate(1.0f - _S652 - _S653)) * vec3<f32>(max(dot(_S649, direction_16), 0.0f));
}

fn shade_1( _S654 : VertexOutput_0,  _S655 : bool,  _S656 : u32,  _S657 : bool) -> vec4<f32>
{
    var local_light_2 : vec3<f32>;
    var diffuse_sum_2 : vec3<f32>;
    var scatter_light_2 : vec3<f32>;
    var kd_2 : vec3<f32>;
    var spec_3 : vec3<f32>;
    var sheen_sum_2 : vec3<f32>;
    var spec_4 : vec3<f32>;
    var d_10 : f32;
    var vis_1 : f32;
    var at_21 : f32;
    var ab_3 : f32;
    var front_2 : bool;
    if(STREAM_0 != u32(0))
    {
        front_2 = true;
    }
    else
    {
        front_2 = _S655;
    }
    var reflect_n_1 : vec3<f32>;
    if(front_2)
    {
        reflect_n_1 = normalize(_S654.normal_5);
    }
    else
    {
        reflect_n_1 = - normalize(_S654.normal_5);
    }
    var exposure_1 : f32 = frame_0.display_0.x;
    var _S658 : vec4<f32> = instances_0[_S656].params_0;
    var maps_1 : u32 = u32(instances_0[_S656].params_0.z + 0.5f);
    var flags_5 : u32 = u32(mapping_0.x3d_1.x + 0.5f);
    var _S659 : bool = omitted_0(u32(8192));
    var _S660 : bool = !_S659;
    var phong_1 : bool;
    if(_S660)
    {
        phong_1 = ((flags_5 & (u32(128)))) != u32(0);
    }
    else
    {
        phong_1 = false;
    }
    var baked_light_1 : bool = ((flags_5 & (u32(64)))) != u32(0);
    var document_1 : bool = ((frame_0.ambient_0.w) > 0.5f);
    var _S661 : vec4<f32> = instances_0[_S656].flags_0;
    var unlit_1 : bool = ((instances_0[_S656].flags_0.x) > 0.5f);
    var _S662 : vec4<f32> = instances_0[_S656].scope_0;
    var lights_off_3 : u32 = u32(instances_0[_S656].scope_0.x + 0.5f);
    environment_scoped_out_0 = ((instances_0[_S656].scope_0.z) > 0.5f);
    var _S663 : vec4<f32> = vec4<f32>(0.0f);
    var _S664 : array<vec4<f32>, i32(8)> = array<vec4<f32>, i32(8)>(_S663, _S663, _S663, _S663, _S663, _S663, _S663, _S663);
    var _S665 : DrawState_0 = DrawState_x24init_0(_S663, _S663, _S663, _S663, _S663, _S664, _S663, _S663, _S663, _S663, _S663);
    var state_5 : DrawState_0;
    if(((FEATURES_0 & (u32(1)))) != u32(0))
    {
        var _S666 : DrawState_std430_0 = draw_states_0[u32(_S662.y + 0.5f)];
        state_5.fog_1 = _S666.fog_1;
        state_5.flags_1 = _S666.flags_1;
        state_5.grid_ambient_0 = _S666.grid_ambient_0;
        state_5.grid_directional_0 = _S666.grid_directional_0;
        state_5.grid_direction_0 = _S666.grid_direction_0;
        state_5.planes_0 = _S666.planes_0;
        state_5.wave0_0 = _S666.wave0_0;
        state_5.wave1_0 = _S666.wave1_0;
        state_5.wave2_0 = _S666.wave2_0;
        state_5.wave3_0 = _S666.wave3_0;
        state_5.card_0 = _S666.card_0;
    }
    else
    {
        state_5 = _S665;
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
    clip_by_planes_0(state_5, plane_count_2, _S654.local_0);
    if(((FEATURES_0 & (u32(8)))) != u32(0))
    {
        mirror_slot_0 = u32(state_5.grid_ambient_0.w + 0.5f);
    }
    if(((FEATURES_0 & (u32(4)))) != u32(0))
    {
        zone_slot_0 = u32(state_5.grid_direction_0.w + 0.5f);
    }
    if((zone_slot_0 > u32(0)))
    {
        zone_shares_0((((vec4<f32>(_S654.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, ((ibl_mode_0()) > 1.5f));
    }
    var _S667 : DrawState_0 = state_5;
    local_fog_mode_0 = state_5.flags_1.x;
    local_fog_0 = state_5.fog_1;
    has_fog_depth_0 = ((state_5.flags_1.y) > 0.5f);
    vertex_fog_depth_0 = _S654.fog_depth_2;
    var _S668 : bool = ((frame_0.display_0.z) > 0.5f);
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
        draw_linear_2 = ((frame_0.x3d_0.y) > 0.5f);
    }
    else
    {
        draw_linear_2 = _S668;
    }
    var face_normal_1 : vec3<f32>;
    if(STREAM_0 != u32(0))
    {
        face_normal_1 = normalize(- _S654.eye_0);
    }
    else
    {
        face_normal_1 = normalize(cross(dpdy(_S654.eye_0), dpdx(_S654.eye_0)));
    }
    var footprint_3 : f32;
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        footprint_3 = length((fwidth((_S654.surface_0))));
    }
    else
    {
        footprint_3 = 0.0f;
    }
    var _S669 : vec4<f32> = vec4<f32>(1.0f);
    var _S670 : bool = ((maps_1 & (u32(1)))) != u32(0);
    var base_texel_1 : vec4<f32>;
    if(_S670)
    {
        base_texel_1 = map_texel_1(u32(0), _S656, base_texture_0, base_sampler_0, uv_for_0(u32(0), _S654.uv_4, _S654.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        base_texel_1 = _S669;
    }
    var _S671 : bool = ((maps_1 & (u32(2)))) != u32(0);
    var mr_texel_1 : vec4<f32>;
    if(_S671)
    {
        mr_texel_1 = map_texel_1(u32(1), _S656, metallic_roughness_texture_0, metallic_roughness_sampler_0, uv_for_0(u32(1), _S654.uv_4, _S654.uv1_2), frame_0.target_size_0.z);
    }
    else
    {
        mr_texel_1 = _S669;
    }
    const _S672 : vec3<f32> = vec3<f32>(0.5f, 0.5f, 1.0f);
    var _S673 : bool = ((maps_1 & (u32(4)))) != u32(0);
    var normal_texel_1 : vec3<f32>;
    if(_S673)
    {
        normal_texel_1 = map_texel_1(u32(2), _S656, normal_texture_0, normal_sampler_0, uv_for_0(u32(2), _S654.uv_4, _S654.uv1_2), frame_0.target_size_0.z).xyz;
    }
    else
    {
        normal_texel_1 = _S672;
    }
    var occlusion_1 : f32;
    if(((maps_1 & (u32(8)))) != u32(0))
    {
        occlusion_1 = 1.0f + _S661.y * (map_texel_1(u32(3), _S656, occlusion_texture_0, occlusion_sampler_0, uv_for_0(u32(3), _S654.uv_4, _S654.uv1_2), frame_0.target_size_0.z).x - 1.0f);
    }
    else
    {
        occlusion_1 = 1.0f;
    }
    var layered_1 : bool;
    if(baked_light_1)
    {
        layered_1 = ((_S658.w) > 0.5f);
    }
    else
    {
        layered_1 = false;
    }
    if(layered_1)
    {
        occlusion_1 = occlusion_1 * _S654.color_5.w;
    }
    var _S674 : vec3<f32> = vec3<f32>(1.0f);
    var glow_2 : vec3<f32>;
    if(((maps_1 & (u32(16)))) != u32(0))
    {
        var glow_3 : vec3<f32> = map_texel_1(u32(4), _S656, emissive_texture_0, emissive_sampler_0, uv_for_0(u32(4), _S654.uv_4, _S654.uv1_2), frame_0.target_size_0.z).xyz;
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
        glow_2 = _S674;
    }
    var _S675 : vec3<f32> = vec3<f32>(0.0f);
    var _S676 : u32 = (maps_1 & (u32(32)));
    var _S677 : bool = _S676 != u32(0);
    var light_texel_2 : vec3<f32>;
    var baked_1 : vec3<f32>;
    if(_S677)
    {
        var light_texel_3 : vec3<f32> = map_texel_1(u32(5), _S656, light_texture_0, light_sampler_0, uv_for_0(u32(5), _S654.uv_4, _S654.uv1_2), frame_0.target_size_0.z).xyz;
        var _S678 : vec3<f32> = light_texel_3 * vec3<f32>(instances_0[_S656].emissive_0.w);
        light_texel_2 = light_texel_3;
        baked_1 = _S678;
    }
    else
    {
        light_texel_2 = _S675;
        baked_1 = _S675;
    }
    var transmission_texel_1 : vec4<f32> = ext_texel_0(u32(0), _S654.uv_4, _S654.uv1_2);
    var iridescence_thickness_texel_1 : vec4<f32> = ext_texel_0(u32(1), _S654.uv_4, _S654.uv1_2);
    var clearcoat_texel_1 : vec4<f32> = ext_texel_0(u32(2), _S654.uv_4, _S654.uv1_2);
    var clearcoat_roughness_texel_1 : vec4<f32> = ext_texel_0(u32(3), _S654.uv_4, _S654.uv1_2);
    var thickness_texel_1 : vec4<f32> = ext_texel_0(u32(4), _S654.uv_4, _S654.uv1_2);
    var anisotropy_texel_1 : vec4<f32> = ext_texel_0(u32(5), _S654.uv_4, _S654.uv1_2);
    var specular_texel_1 : vec4<f32> = ext_texel_0(u32(6), _S654.uv_4, _S654.uv1_2);
    var specular_color_texel_1 : vec4<f32> = ext_texel_0(u32(7), _S654.uv_4, _S654.uv1_2);
    var sheen_color_texel_1 : vec4<f32> = ext_texel_0(u32(8), _S654.uv_4, _S654.uv1_2);
    var sheen_roughness_texel_1 : vec4<f32> = ext_texel_0(u32(9), _S654.uv_4, _S654.uv1_2);
    var iridescence_texel_1 : vec4<f32> = ext_texel_0(u32(10), _S654.uv_4, _S654.uv1_2);
    var clearcoat_normal_texel_1 : vec4<f32> = ext_texel_0(u32(11), _S654.uv_4, _S654.uv1_2);
    var translucency_color_texel_1 : vec4<f32> = ext_texel_0(u32(12), _S654.uv_4, _S654.uv1_2);
    var translucency_texel_1 : vec4<f32> = ext_texel_0(u32(13), _S654.uv_4, _S654.uv1_2);
    var retroreflection_texel_1 : vec4<f32> = ext_texel_0(u32(14), _S654.uv_4, _S654.uv1_2);
    var multiscatter_texel_1 : vec4<f32> = ext_texel_0(u32(16), _S654.uv_4, _S654.uv1_2);
    var albedo_6 : vec3<f32> = instances_0[_S656].base_color_0.xyz;
    var alpha_5 : f32 = instances_0[_S656].base_color_0.w;
    var albedo_7 : vec3<f32>;
    var alpha_6 : f32;
    if(_S670)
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
        var _S679 : f32 = alpha_5 * base_texel_1.w;
        albedo_7 = albedo_6 * albedo_7;
        alpha_6 = _S679;
    }
    else
    {
        albedo_7 = albedo_6;
        alpha_6 = alpha_5;
    }
    var _S680 : bool = ((_S658.w) > 0.5f);
    if(_S680)
    {
        if(!baked_light_1)
        {
            albedo_7 = albedo_7 * _S654.color_5.xyz;
        }
        alpha_6 = alpha_6 * _S654.color_5.w;
    }
    if(_S660)
    {
        layered_1 = ((mapping_0.layer_count_0.x) > u32(0));
    }
    else
    {
        layered_1 = false;
    }
    var facing_1 : vec3<f32>;
    if(front_2)
    {
        facing_1 = normalize(_S654.normal_5);
    }
    else
    {
        facing_1 = - normalize(_S654.normal_5);
    }
    var eye_facing_1 : vec3<f32>;
    if(((frame_0.x3d_0.x) > 0.5f))
    {
        eye_facing_1 = face_normal_1;
    }
    else
    {
        eye_facing_1 = facing_1;
    }
    var n_10 : vec3<f32>;
    var n_11 : vec3<f32>;
    var alpha_7 : f32;
    if(layered_1)
    {
        if(phong_1)
        {
            if(_S680)
            {
                n_10 = _S654.color_5.xyz;
            }
            else
            {
                n_10 = albedo_6;
            }
            n_11 = mapping_0.specular_0.xyz;
        }
        else
        {
            n_10 = albedo_7;
            n_11 = _S674;
        }
        var _S681 : vec4<f32> = texture_layered_1(n_10, alpha_6, n_11, draw_linear_2, eye_facing_1, _S654, _S656);
        var _S682 : f32 = _S681.w;
        albedo_7 = _S681.xyz;
        alpha_7 = _S682;
    }
    else
    {
        alpha_7 = alpha_6;
    }
    var projected_1 : vec3<f32> = projected_color_0(_S654.eye_0, eye_facing_1, lights_off_3);
    var _S683 : bool = !phong_1;
    if(_S683)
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
    if(_S659)
    {
        hatch_style_1 = u32(0);
    }
    else
    {
        hatch_style_1 = u32(mapping_0.hatch_0.w + 0.5f);
    }
    var use_aniso_1 : bool;
    if((hatch_style_1 > u32(0)))
    {
        use_aniso_1 = on_hatch_0(hatch_style_1, _S654.clip_0.xy);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        return vec4<f32>(mapping_0.hatch_0.xyz, 1.0f);
    }
    if(_S660)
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
    if((alpha_7 < (_S661.w)))
    {
        discard;
    }
    var eye_distance_3 : f32 = length(_S654.eye_0);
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
    var _S684 : vec3<f32> = _S654.normal_5;
    if(((dot(_S684, _S684)) > 9.999999960041972e-13f))
    {
        n_10 = normalize(_S654.normal_5);
    }
    else
    {
        n_10 = face_normal_1;
    }
    if(!front_2)
    {
        n_10 = - n_10;
    }
    if(((frame_0.x3d_0.x) > 0.5f))
    {
        n_10 = face_normal_1;
    }
    if(((FEATURES_0 & (u32(16)))) != u32(0))
    {
        var ripple_1 : vec2<f32> = wave_ripple_0(_S654.surface_0, footprint_3, state_5.wave0_0, state_5.wave1_0, state_5.wave2_0);
        var _S685 : f32 = ripple_1.x;
        if(_S685 != 0.0f)
        {
            use_aniso_1 = true;
        }
        else
        {
            use_aniso_1 = (ripple_1.y) != 0.0f;
        }
        if(use_aniso_1)
        {
            var _S686 : mat4x4<f32> = mat4x4<f32>(instances_0[_S656].normal_matrix_0.data_2[i32(0)][i32(0)], instances_0[_S656].normal_matrix_0.data_2[i32(1)][i32(0)], instances_0[_S656].normal_matrix_0.data_2[i32(2)][i32(0)], instances_0[_S656].normal_matrix_0.data_2[i32(3)][i32(0)], instances_0[_S656].normal_matrix_0.data_2[i32(0)][i32(1)], instances_0[_S656].normal_matrix_0.data_2[i32(1)][i32(1)], instances_0[_S656].normal_matrix_0.data_2[i32(2)][i32(1)], instances_0[_S656].normal_matrix_0.data_2[i32(3)][i32(1)], instances_0[_S656].normal_matrix_0.data_2[i32(0)][i32(2)], instances_0[_S656].normal_matrix_0.data_2[i32(1)][i32(2)], instances_0[_S656].normal_matrix_0.data_2[i32(2)][i32(2)], instances_0[_S656].normal_matrix_0.data_2[i32(3)][i32(2)], instances_0[_S656].normal_matrix_0.data_2[i32(0)][i32(3)], instances_0[_S656].normal_matrix_0.data_2[i32(1)][i32(3)], instances_0[_S656].normal_matrix_0.data_2[i32(2)][i32(3)], instances_0[_S656].normal_matrix_0.data_2[i32(3)][i32(3)]);
            n_10 = normalize(n_10 - vec3<f32>(_S685) * (((vec4<f32>(1.0f, 0.0f, 0.0f, 0.0f)) * (_S686))).xyz - vec3<f32>(ripple_1.y) * (((vec4<f32>(0.0f, 0.0f, 1.0f, 0.0f)) * (_S686))).xyz);
        }
    }
    var handedness_2 : f32 = _S654.tangent_2.w;
    var handedness_3 : f32;
    if(handedness_2 == 0.0f)
    {
        handedness_3 = 1.0f;
    }
    else
    {
        handedness_3 = handedness_2;
    }
    var _S687 : vec3<f32> = _S654.tangent_2.xyz;
    var has_tangent_1 : bool = ((length(_S687)) > 0.0f);
    var tangent_across_1 : vec3<f32> = _S687 - n_10 * vec3<f32>(dot(n_10, _S687));
    if(_S673)
    {
        use_aniso_1 = has_tangent_1;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        use_aniso_1 = ((dot(tangent_across_1, tangent_across_1)) > 9.999999960041972e-13f);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        var t_4 : vec3<f32> = normalize(tangent_across_1);
        var tangent_normal_1 : vec3<f32> = normal_texel_1 * vec3<f32>(2.0f) - _S674;
        var mapped_1 : vec3<f32> = (((mat3x3<f32>(t_4, cross(n_10, t_4) * vec3<f32>(handedness_3), n_10)) * (vec3<f32>(tangent_normal_1.xy * vec2<f32>(_S661.z), tangent_normal_1.z))));
        if(((dot(mapped_1, mapped_1)) > 9.999999960041972e-13f))
        {
            n_11 = normalize(mapped_1);
        }
        else
        {
            n_11 = n_10;
        }
    }
    else
    {
        n_11 = n_10;
    }
    if(((ext_layer_0(u32(11))) >= i32(0)))
    {
        use_aniso_1 = has_tangent_1;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        use_aniso_1 = ((dot(tangent_across_1, tangent_across_1)) > 9.999999960041972e-13f);
    }
    else
    {
        use_aniso_1 = false;
    }
    var n_coat_1 : vec3<f32>;
    if(use_aniso_1)
    {
        var tc_1 : vec3<f32> = normalize(tangent_across_1);
        var coat_normal_1 : vec3<f32> = clearcoat_normal_texel_1.xyz * vec3<f32>(2.0f) - _S674;
        var coat_mapped_1 : vec3<f32> = (((mat3x3<f32>(tc_1, cross(n_10, tc_1) * vec3<f32>(handedness_3), n_10)) * (vec3<f32>(coat_normal_1.xy * vec2<f32>(mapping_0.coat_0.z), coat_normal_1.z))));
        if(((dot(coat_mapped_1, coat_mapped_1)) > 9.999999960041972e-13f))
        {
            n_coat_1 = normalize(coat_mapped_1);
        }
        else
        {
            n_coat_1 = n_10;
        }
    }
    else
    {
        n_coat_1 = n_10;
    }
    var metallic_3 : f32 = _S658.x;
    var roughness_factor_2 : f32 = _S658.y;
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
        if(_S671)
        {
            var _S688 : f32 = metallic_3 * mr_texel_1.z;
            roughness_factor_3 = roughness_factor_2 * mr_texel_1.y;
            metallic_4 = _S688;
        }
        else
        {
            roughness_factor_3 = roughness_factor_2;
            metallic_4 = metallic_3;
        }
    }
    var _S689 : WetSurface_0 = WetSurface_x24init_0(_S675, 0.0f, _S675, 0.0f, _S675, 0.0f, 0.0f);
    if(WEATHER_0 != u32(0))
    {
        use_aniso_1 = _S683;
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        use_aniso_1 = ((frame_0.weather_0[i32(1)].w) > 0.5f);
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
        var wet_4 : WetSurface_0 = wet_surface_0(frame_0.weather_0[i32(0)], frame_0.weather_0[i32(1)], (((vec4<f32>(_S654.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz, to_world_0(face_normal_1), to_world_0(n_11), albedo_7, roughness_factor_3, metallic_4, ((flags_5 & (u32(2048)))) != u32(0));
        var _S690 : vec3<f32> = world_to_eye_0(wet_4.film_normal_0);
        n_10 = world_to_eye_0(wet_4.normal_32);
        albedo_7 = wet_4.albedo_0;
        roughness_factor_3 = wet_4.roughness_0;
        wet_3 = wet_4;
        wet_film_normal_1 = _S690;
    }
    else
    {
        n_10 = n_11;
        wet_3 = _S689;
        wet_film_normal_1 = n_coat_1;
    }
    var v_3 : vec3<f32> = normalize(- _S654.eye_0);
    var _S691 : f32 = max(dot(n_10, v_3), 9.9999997473787516e-05f);
    if((mirror_slot_0 > u32(0)))
    {
        use_aniso_1 = ((mirror_states_0[mirror_slot_0].flags_2.x) > 0.5f);
    }
    else
    {
        use_aniso_1 = false;
    }
    if(use_aniso_1)
    {
        return vec4<f32>(finish_0(planar_reflected_0(_S654.eye_0, env_radiance_0(to_world_0(reflect(- v_3, n_10)), 0.0f), n_10, 0.0f) * vec3<f32>(exposure_1), true, eye_distance_3, draw_linear_2), alpha_7);
    }
    var _S692 : f32 = max(dot(n_coat_1, v_3), 9.9999997473787516e-05f);
    var untextured_1 : vec3<f32>;
    var main_texture_2 : vec3<f32>;
    var ambient_material_3 : vec3<f32>;
    var specular_texel_colour_2 : vec3<f32>;
    var lit_6 : vec3<f32>;
    var diffuse_5 : vec3<f32>;
    var color_46 : vec3<f32>;
    var k_7 : u32;
    var shininess_3 : f32;
    var shadow_2 : f32;
    if(phong_1)
    {
        if(_S680)
        {
            untextured_1 = _S654.color_5.xyz;
        }
        else
        {
            untextured_1 = albedo_6;
        }
        if(_S670)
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
            main_texture_2 = _S674;
        }
        var gouraud_1 : bool = ((frame_0.x3d_0.z) > 0.5f);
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
            face_normal_1 = srgb_to_linear_0(projected_1);
        }
        else
        {
            face_normal_1 = projected_1;
        }
        var diffuse_6 : vec3<f32> = face_normal_1 * diffuse_5;
        var ambient_material_4 : vec3<f32> = vec3<f32>(mapping_0.x3d_1.y) * diffuse_6;
        if(_S677)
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
        if(_S671)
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
        var _S693 : vec2<f32> = _S654.clip_0.xy;
        var _S694 : LightWalk_0 = walk_lights_0(_S693);
        prepare_shadow_lookup_0(_S693);
        lit_6 = _S675;
        k_7 = u32(0);
        loop
        {
            if((k_7 < (_S694.count_1)))
            {
            }
            else
            {
                break;
            }
            var i_20 : u32 = walk_index_0(_S694, k_7);
            var light_10 : Light_0 = view_light_0(i_20);
            if(i32(light_10.kind_0.x + 0.5f) == i32(0))
            {
                front_2 = true;
            }
            else
            {
                front_2 = scoped_out_0(lights_off_3, i_20);
            }
            if(front_2)
            {
                k_7 = k_7 + u32(1);
                continue;
            }
            if(shadows_wanted_0())
            {
                shadow_2 = shadow_factor_0(i_20, _S654.eye_0, reflect_n_1, false);
            }
            else
            {
                shadow_2 = 1.0f;
            }
            lit_6 = lit_6 + phong_light_0(light_10, n_10, v_3, _S654.eye_0, diffuse_6, ambient_material_3, specular_material_2, shininess_3, shadow_2);
            k_7 = k_7 + u32(1);
        }
        var color_47 : vec3<f32> = instances_0[_S656].emissive_0.xyz * glow_2 + vec3<f32>(occlusion_1) * lit_6;
        if(((flags_5 & (u32(4096)))) != u32(0))
        {
            color_46 = color_47 + vec3<f32>(0.20000000298023224f) * ambient_material_3;
        }
        else
        {
            color_46 = color_47;
        }
        if(gouraud_1)
        {
            if(layered_1)
            {
                var _S695 : vec4<f32> = texture_layered_1(color_46, alpha_6, specular_material_2, draw_linear_2, eye_facing_1, _S654, _S656);
                var _S696 : f32 = _S695.w;
                color_46 = _S695.xyz;
                alpha_6 = _S696;
            }
            else
            {
                color_46 = color_46 * main_texture_2;
                alpha_6 = alpha_7;
            }
        }
        else
        {
            alpha_6 = alpha_7;
        }
        if(document_1)
        {
            reflect_n_1 = color_46 * vec3<f32>(exposure_1);
        }
        else
        {
            reflect_n_1 = color_46;
        }
        return vec4<f32>(finish_0(reflect_n_1, document_1, eye_distance_3, draw_linear_2), alpha_6);
    }
    var roughness_5 : f32 = clamp(roughness_factor_3, 0.039999999105930328f, 1.0f);
    var _S697 : f32 = roughness_5 * roughness_5;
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
        var direction_17 : vec2<f32> = mapping_0.anisotropy_0.xy;
        if(((ext_layer_0(u32(5))) >= i32(0)))
        {
            var texel_direction_1 : vec2<f32> = anisotropy_texel_1.xy * vec2<f32>(2.0f) - vec2<f32>(1.0f);
            var _S698 : f32 = direction_17.x;
            var _S699 : f32 = texel_direction_1.x;
            var _S700 : f32 = direction_17.y;
            var _S701 : f32 = texel_direction_1.y;
            var _S702 : f32 = anisotropy_2 * anisotropy_texel_1.z;
            ab_table_1 = vec2<f32>(_S698 * _S699 - _S700 * _S701, _S700 * _S699 + _S698 * _S701);
            shininess_3 = _S702;
        }
        else
        {
            ab_table_1 = direction_17;
            shininess_3 = anisotropy_2;
        }
        var across_8 : vec3<f32> = _S687 - n_10 * vec3<f32>(dot(n_10, _S687));
        if(((dot(across_8, across_8)) > 9.999999960041972e-13f))
        {
            untextured_1 = normalize(across_8);
        }
        else
        {
            untextured_1 = _S675;
        }
        var raw_3 : vec3<f32> = vec3<f32>(ab_table_1.x) * untextured_1 + vec3<f32>(ab_table_1.y) * (cross(n_10, untextured_1) * vec3<f32>(handedness_3));
        if(((dot(raw_3, raw_3)) > 9.99999993922529029e-09f))
        {
            phong_1 = ((dot(untextured_1, untextured_1)) > 9.99999993922529029e-09f);
        }
        else
        {
            phong_1 = false;
        }
        if(phong_1)
        {
            var ani_t_1 : vec3<f32> = normalize(raw_3);
            var ani_b_1 : vec3<f32> = normalize(cross(n_10, ani_t_1));
            if(shininess_3 != 0.0f)
            {
                phong_1 = ((dot(ani_b_1, ani_b_1)) > 9.99999993922529029e-09f);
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
            main_texture_2 = _S675;
            ambient_material_3 = _S675;
        }
    }
    else
    {
        use_aniso_1 = false;
        shininess_3 = anisotropy_2;
        main_texture_2 = _S675;
        ambient_material_3 = _S675;
    }
    var specular_to_linear_1 : vec3<f32> = specular_color_texel_1.xyz;
    var sheen_to_linear_1 : vec3<f32> = sheen_color_texel_1.xyz;
    var translucency_to_linear_1 : vec3<f32> = translucency_color_texel_1.xyz;
    if(draw_linear_2)
    {
        var _S703 : vec3<f32> = srgb_to_linear_0(sheen_to_linear_1);
        var _S704 : vec3<f32> = srgb_to_linear_0(translucency_to_linear_1);
        untextured_1 = srgb_to_linear_0(specular_to_linear_1);
        specular_texel_colour_2 = _S703;
        lit_6 = _S704;
    }
    else
    {
        untextured_1 = specular_to_linear_1;
        specular_texel_colour_2 = sheen_to_linear_1;
        lit_6 = translucency_to_linear_1;
    }
    var specular_weight_1 : f32 = mapping_0.specular_0.w * specular_texel_1.w;
    var specular_colour_1 : vec3<f32> = mapping_0.specular_0.xyz * untextured_1;
    var sheen_colour_1 : vec3<f32>;
    if(omitted_0(u32(128)))
    {
        sheen_colour_1 = _S675;
    }
    else
    {
        sheen_colour_1 = mapping_0.sheen_0.xyz * specular_texel_colour_2;
    }
    var sheen_roughness_3 : f32 = mapping_0.sheen_0.w * sheen_roughness_texel_1.w;
    var ior_2 : f32 = mapping_0.glass_0.y;
    var ior_root_1 : f32 = (ior_2 - 1.0f) / (ior_2 + 1.0f);
    if(specular_glossiness_1)
    {
        face_normal_1 = specular_colour_1;
    }
    else
    {
        face_normal_1 = vec3<f32>((ior_root_1 * ior_root_1)) * specular_colour_1;
    }
    var diel_f0_1 : vec3<f32> = min(face_normal_1, _S674) * vec3<f32>(specular_weight_1);
    var f0_5 : vec3<f32> = mix(diel_f0_1, albedo_7, vec3<f32>(metallic_4));
    var f90_3 : f32 = mix(specular_weight_1, 1.0f, metallic_4);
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
    if((iridescence_2 > 0.0f))
    {
        var _S705 : f32 = mapping_0.iridescence_0.w;
        if(((ext_layer_0(u32(1))) >= i32(0)))
        {
            coat_2 = mix(mapping_0.iridescence_0.z, mapping_0.iridescence_0.w, iridescence_thickness_texel_1.y);
        }
        else
        {
            coat_2 = _S705;
        }
        f0_6 = mix(f0_5, clamp(schlick_to_f0_0(eval_iridescence_0(1.0f, mapping_0.iridescence_0.y, _S691, coat_2, f0_5), _S691), _S675, _S674), vec3<f32>(iridescence_2));
    }
    else
    {
        f0_6 = f0_5;
    }
    var _S706 : bool = omitted_0(u32(64));
    if(_S706)
    {
        coat_2 = 0.0f;
    }
    else
    {
        coat_2 = mapping_0.coat_0.x * clearcoat_texel_1.x;
    }
    var _S707 : f32 = mapping_0.coat_0.y * clearcoat_roughness_texel_1.y;
    var _S708 : WetSurface_0 = wet_3;
    var coat_roughness_1 : f32;
    var nc_dot_v_1 : f32;
    if(((wet_3.film_0) > coat_2))
    {
        var _S709 : f32 = max(dot(wet_film_normal_1, v_3), 9.9999997473787516e-05f);
        coat_2 = _S708.film_0;
        coat_roughness_1 = wet_3.film_roughness_0;
        n_coat_1 = wet_film_normal_1;
        nc_dot_v_1 = _S709;
    }
    else
    {
        coat_roughness_1 = _S707;
        nc_dot_v_1 = _S692;
    }
    var retro_1 : f32;
    if(_S706)
    {
        retro_1 = 0.0f;
    }
    else
    {
        retro_1 = mapping_0.coat_0.w * retroreflection_texel_1.x;
    }
    var _S710 : bool = omitted_0(u32(1024));
    var translucency_2 : f32;
    if(_S710)
    {
        translucency_2 = 0.0f;
    }
    else
    {
        translucency_2 = mapping_0.translucency_0.w * translucency_texel_1.w;
    }
    var translucency_tint_1 : vec3<f32> = mapping_0.translucency_0.xyz * lit_6;
    var transmit_1 : vec3<f32>;
    if(((mapping_0.attenuation_0.w) > 0.0f))
    {
        transmit_1 = translucency_tint_1 * mapping_0.attenuation_0.xyz;
    }
    else
    {
        transmit_1 = translucency_tint_1;
    }
    var volume_scatter_1 : bool;
    if(!_S710)
    {
        volume_scatter_1 = ((flags_5 & (u32(256)))) != u32(0);
    }
    else
    {
        volume_scatter_1 = false;
    }
    var multiscatter_4 : vec3<f32> = mapping_0.scatter_0.xyz;
    var multiscatter_5 : vec3<f32>;
    if(((ext_layer_0(u32(16))) >= i32(0)))
    {
        if(draw_linear_2)
        {
            face_normal_1 = srgb_to_linear_0(multiscatter_texel_1.xyz);
        }
        else
        {
            face_normal_1 = multiscatter_texel_1.xyz;
        }
        multiscatter_5 = multiscatter_4 * face_normal_1;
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
        var _S711 : vec3<f32> = _S674 - single_scatter_3;
        if(((mapping_0.attenuation_0.w) > 0.0f))
        {
            back_share_1 = exp(- (- log(clamp(mapping_0.attenuation_0.xyz, vec3<f32>(9.9999997473787516e-05f), _S674)) / vec3<f32>(mapping_0.attenuation_0.w)) * vec3<f32>((mapping_0.glass_0.z * thickness_texel_1.y * mean_scale_0(mat4x4<f32>(instances_0[_S656].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(3)])))));
        }
        else
        {
            back_share_1 = _S674;
        }
        var _S712 : vec3<f32> = back_share_1;
        back_share_1 = _S711;
        single_scatter_2 = single_scatter_3;
        volume_attenuation_1 = _S712;
    }
    else
    {
        back_share_1 = _S674;
        single_scatter_2 = _S675;
        volume_attenuation_1 = _S674;
    }
    var _S713 : vec2<f32> = _S654.clip_0.xy;
    var walk_4 : LightWalk_0 = walk_lights_0(_S713);
    prepare_shadow_lookup_0(_S713);
    var count_6 : u32;
    if(GBUFFER_ONLY_0 != u32(0))
    {
        count_6 = u32(0);
    }
    else
    {
        count_6 = walk_4.count_1;
    }
    var diffuse_sum_3 : vec3<f32> = _S675;
    var scatter_light_3 : vec3<f32> = _S675;
    var sheen_sum_3 : vec3<f32> = _S675;
    var specular_sum_1 : vec3<f32> = _S675;
    k_7 = u32(0);
    var local_light_3 : vec3<f32> = _S675;
    loop
    {
        if((k_7 < count_6))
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
        var light_11 : Light_0 = view_light_0(slot_7.index_14);
        var kind_6 : i32 = i32(light_11.kind_0.x + 0.5f);
        if(kind_6 == i32(0))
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
        var l_2 : vec3<f32>;
        var attenuation_8 : f32 = light_attenuation_0(light_11, _S654.eye_0, &(l_2));
        var _S714 : f32 = max(dot(n_10, l_2), 0.0f);
        if((attenuation_8 <= 0.0f))
        {
            k_7 = k_7 + u32(1);
            continue;
        }
        if(shadows_wanted_0())
        {
            if((_S714 > 0.0f))
            {
                layered_1 = true;
            }
            else
            {
                layered_1 = (translucency_2 > 0.0f);
            }
        }
        else
        {
            layered_1 = false;
        }
        if(layered_1)
        {
            shadow_2 = shadow_factor_0(slot_7.index_14, _S654.eye_0, reflect_n_1, false);
        }
        else
        {
            shadow_2 = 1.0f;
        }
        var radiance_base_1 : vec3<f32> = light_11.color_0.xyz * vec3<f32>(light_11.kind_0.y) * vec3<f32>(attenuation_8) * vec3<f32>(shadow_2) * vec3<f32>(slot_7.share_2);
        if(kind_6 != i32(1))
        {
            local_light_2 = local_light_3 + radiance_base_1 * vec3<f32>(_S714) * vec3<f32>(0.31830987334251404f);
        }
        else
        {
            local_light_2 = local_light_3;
        }
        if((translucency_2 > 0.0f))
        {
            var _S715 : vec3<f32> = vec3<f32>(0.31830987334251404f);
            var _S716 : vec3<f32> = vec3<f32>(max(dot(- n_10, l_2), 0.0f));
            var _S717 : vec3<f32> = vec3<f32>(slot_7.diffuse_share_0);
            var _S718 : vec3<f32> = diffuse_sum_3 + transmit_1 * vec3<f32>(translucency_2) * _S715 * _S716 * radiance_base_1 * back_share_1 * _S717;
            if(_S657)
            {
                diffuse_sum_2 = scatter_light_3 + _S717 * translucency_tint_1 * _S715 * radiance_base_1 * single_scatter_2 * (vec3<f32>(_S714) + _S716 * volume_attenuation_1 * (_S674 - single_scatter_2)) * vec3<f32>(translucency_2) * (_S674 - f_schlick_0(max(dot(normalize(l_2 + v_3), v_3), 0.0f), diel_f0_1, f90_3));
            }
            else
            {
                diffuse_sum_2 = scatter_light_3;
            }
            var _S719 : vec3<f32> = diffuse_sum_2;
            diffuse_sum_2 = _S718;
            scatter_light_2 = _S719;
        }
        else
        {
            diffuse_sum_2 = diffuse_sum_3;
            scatter_light_2 = scatter_light_3;
        }
        if((_S714 <= 0.0f))
        {
            diffuse_sum_3 = diffuse_sum_2;
            scatter_light_3 = scatter_light_2;
            local_light_3 = local_light_2;
            k_7 = k_7 + u32(1);
            continue;
        }
        var h_5 : vec3<f32> = normalize(l_2 + v_3);
        var _S720 : f32 = max(dot(n_10, h_5), 0.0f);
        var _S721 : f32 = max(dot(h_5, v_3), 0.0f);
        if(use_aniso_1)
        {
            var _S722 : f32 = max(_S697 * (1.0f + shininess_3), 9.9999997473787516e-06f);
            var _S723 : f32 = max(_S697 * (1.0f - shininess_3), 9.9999997473787516e-06f);
            var _S724 : f32 = v_ggx_anisotropic_0(_S714, _S691, dot(main_texture_2, v_3), dot(ambient_material_3, v_3), dot(main_texture_2, l_2), dot(ambient_material_3, l_2), _S722, _S723);
            d_10 = d_ggx_anisotropic_0(_S720, dot(main_texture_2, h_5), dot(ambient_material_3, h_5), _S722, _S723);
            vis_1 = _S724;
            at_21 = _S722;
            ab_3 = _S723;
        }
        else
        {
            var _S725 : f32 = v_smith_ggx_correlated_0(_S691, _S714, _S697);
            d_10 = d_ggx_0(_S720, _S697);
            vis_1 = _S725;
            at_21 = 0.0f;
            ab_3 = 0.0f;
        }
        var f_7 : vec3<f32> = f_schlick_0(_S721, f0_6, f90_3);
        var spec_5 : vec3<f32> = vec3<f32>((d_10 * vis_1)) * f_7;
        var _S726 : vec3<f32> = vec3<f32>((1.0f - metallic_4));
        var kd_3 : vec3<f32> = (_S674 - f_7) * _S726;
        if((retro_1 > 0.0f))
        {
            var vr_1 : vec3<f32> = reflect(- v_3, n_10);
            var hr_1 : vec3<f32> = normalize(l_2 + vr_1);
            var dr_1 : f32;
            if(use_aniso_1)
            {
                dr_1 = d_ggx_anisotropic_0(max(dot(n_10, hr_1), 0.0f), dot(main_texture_2, hr_1), dot(ambient_material_3, hr_1), at_21, ab_3);
            }
            else
            {
                dr_1 = d_ggx_0(max(dot(n_10, hr_1), 0.0f), _S697);
            }
            var fr_1 : vec3<f32> = f_schlick_0(max(dot(vr_1, hr_1), 0.0f), f0_6, f90_3);
            var _S727 : vec3<f32> = vec3<f32>(retro_1);
            var _S728 : vec3<f32> = mix(spec_5, vec3<f32>((dr_1 * vis_1)) * fr_1, _S727);
            kd_2 = mix(kd_3, (_S674 - fr_1) * _S726, _S727);
            spec_3 = _S728;
        }
        else
        {
            kd_2 = kd_3;
            spec_3 = spec_5;
        }
        var diffuse_7 : vec3<f32> = kd_2 * albedo_7 * vec3<f32>(0.31830987334251404f) * vec3<f32>((1.0f - translucency_2)) * vec3<f32>(slot_7.diffuse_share_0);
        if((any((sheen_colour_1 != _S675))))
        {
            var sr_2 : f32 = clamp(sheen_roughness_3, 0.0f, 1.0f);
            sheen_sum_2 = sheen_sum_3 + sheen_colour_1 * vec3<f32>(d_charlie_0(sr_2, _S720)) * vec3<f32>(v_sheen_0(_S714, _S691, sr_2)) * radiance_base_1 * vec3<f32>(_S714);
        }
        else
        {
            sheen_sum_2 = sheen_sum_3;
        }
        if((coat_2 > 0.0f))
        {
            var cc_r_1 : f32 = clamp(coat_roughness_1, 0.039999999105930328f, 1.0f);
            var cc_alpha_1 : f32 = cc_r_1 * cc_r_1;
            var _S729 : f32 = max(dot(n_coat_1, l_2), 0.0f);
            var cc_f_1 : f32 = 0.039999999105930328f + 0.95999997854232788f * pow(clamp(1.0f - _S721, 0.0f, 1.0f), 5.0f);
            var _S730 : vec3<f32> = vec3<f32>((1.0f - coat_2 * cc_f_1));
            var _S731 : vec3<f32> = spec_3 * _S730 + vec3<f32>((d_ggx_0(max(dot(n_coat_1, h_5), 0.0f), cc_alpha_1) * v_smith_ggx_correlated_0(nc_dot_v_1, _S729, cc_alpha_1) * cc_f_1 * _S729 * coat_2 / max(_S714, 9.9999997473787516e-05f)));
            diffuse_5 = diffuse_7 * _S730;
            spec_4 = _S731;
        }
        else
        {
            diffuse_5 = diffuse_7;
            spec_4 = spec_3;
        }
        var radiance_1 : vec3<f32> = radiance_base_1 * vec3<f32>(_S714);
        var _S732 : vec3<f32> = specular_sum_1 + spec_4 * radiance_1;
        diffuse_sum_3 = diffuse_sum_2 + diffuse_5 * radiance_1;
        scatter_light_3 = scatter_light_2;
        sheen_sum_3 = sheen_sum_2;
        specular_sum_1 = _S732;
        local_light_3 = local_light_2;
        k_7 = k_7 + u32(1);
    }
    if(use_aniso_1)
    {
        var ani_tangent_1 : vec3<f32> = cross(ambient_material_3, v_3);
        if(((dot(ani_tangent_1, ani_tangent_1)) > 9.99999993922529029e-09f))
        {
            reflect_n_1 = normalize(mix(normalize(cross(ani_tangent_1, ambient_material_3)), n_10, vec3<f32>((1.0f - shininess_3 * (1.0f - roughness_5)))));
        }
        else
        {
            reflect_n_1 = n_10;
        }
    }
    else
    {
        reflect_n_1 = n_10;
    }
    var n_world_1 : vec3<f32> = to_world_0(n_10);
    var _S733 : vec3<f32> = - v_3;
    var _S734 : vec3<f32> = reflect(_S733, reflect_n_1);
    var r_world_1 : vec3<f32> = to_world_0(_S734);
    var _S735 : vec3<f32> = vec3<f32>((1.0f - metallic_4));
    var _S736 : vec3<f32> = env_irradiance_0(n_world_1) * albedo_7 * _S735 * vec3<f32>(occlusion_1);
    var _S737 : bool = (translucency_2 > 0.0f);
    if(_S737)
    {
        local_light_2 = env_irradiance_0(- n_world_1);
    }
    else
    {
        local_light_2 = _S675;
    }
    var fill_2 : f32 = frame_0.ibl_0.z;
    if(((ibl_mode_0()) > 1.5f))
    {
        ab_table_1 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S691, roughness_5)), (0.0f))).xy;
    }
    else
    {
        ab_table_1 = env_brdf_approx_0(_S691, roughness_5);
    }
    if(((ibl_mode_0()) > 0.5f))
    {
        var _S738 : vec3<f32> = vec3<f32>(mix(fill_2, 1.0f, metallic_4));
        var ibl_weight_1 : vec3<f32> = f0_6 * vec3<f32>(ab_table_1.x) + vec3<f32>((f90_3 * ab_table_1.y));
        var reflection_2 : vec3<f32> = env_radiance_0(r_world_1, roughness_5) * _S738 * ibl_weight_1 * vec3<f32>(occlusion_1);
        if((retro_1 > 0.0f))
        {
            diffuse_sum_2 = mix(reflection_2, env_radiance_0(to_world_0(reflect(_S734, reflect_n_1)), roughness_5) * _S738 * ibl_weight_1 * vec3<f32>(occlusion_1), vec3<f32>(retro_1));
        }
        else
        {
            diffuse_sum_2 = reflection_2;
        }
        scatter_light_2 = ibl_weight_1;
    }
    else
    {
        diffuse_sum_2 = _S675;
        scatter_light_2 = _S675;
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
        phong_1 = ((ibl_mode_0()) <= 0.5f);
    }
    else
    {
        phong_1 = false;
    }
    if(phong_1)
    {
        var traced_ab_1 : vec2<f32> = env_brdf_approx_0(_S691, roughness_5);
        scatter_light_2 = f0_6 * vec3<f32>(traced_ab_1.x) + vec3<f32>((f90_3 * traced_ab_1.y));
    }
    if(_S677)
    {
        var baked_ab_1 : vec2<f32> = env_brdf_approx_0(_S691, roughness_5);
        if(((maps_1 & (u32(64)))) != u32(0))
        {
            var _S739 : vec3<f32> = directional_lightmap_1(_S656, light_texture_0, light_sampler_0, uv_for_0(u32(5), _S654.uv_4, _S654.uv1_2), n_world_1) * vec3<f32>(instances_0[_S656].emissive_0.w);
            kd_2 = _S675;
            baked_1 = _S739;
        }
        else
        {
            kd_2 = _S736;
        }
        var _S740 : vec3<f32> = diffuse_sum_2 + baked_1 * (f0_6 * vec3<f32>(baked_ab_1.x) + vec3<f32>((f90_3 * baked_ab_1.y))) * vec3<f32>(occlusion_1);
        var _S741 : vec3<f32> = local_light_2 + baked_1;
        kd_2 = kd_2 + baked_1 * albedo_7 * _S735 * vec3<f32>(occlusion_1);
        diffuse_sum_2 = _S740;
        local_light_2 = _S741;
    }
    else
    {
        kd_2 = _S736;
    }
    var _S742 : f32 = _S667.flags_1.w;
    if((_S742 > 0.5f))
    {
        phong_1 = _S676 == u32(0);
    }
    else
    {
        phong_1 = false;
    }
    if(phong_1)
    {
        var grid_light_1 : vec3<f32> = state_5.grid_ambient_0.xyz + state_5.grid_directional_0.xyz * vec3<f32>(max(dot(n_world_1, state_5.grid_direction_0.xyz), 0.0f));
        var grid_ab_1 : vec2<f32> = env_brdf_approx_0(_S691, roughness_5);
        var _S743 : vec3<f32> = kd_2 + grid_light_1 * albedo_7 * _S735 * vec3<f32>(occlusion_1);
        var _S744 : vec3<f32> = local_light_2 + grid_light_1;
        diffuse_sum_2 = diffuse_sum_2 + grid_light_1 * (f0_6 * vec3<f32>(grid_ab_1.x) + vec3<f32>((f90_3 * grid_ab_1.y))) * vec3<f32>(occlusion_1);
        kd_2 = _S743;
        local_light_2 = _S744;
    }
    if(probe_grid_present_0())
    {
        phong_1 = _S676 == u32(0);
    }
    else
    {
        phong_1 = false;
    }
    var grid_lights_1 : bool;
    if(phong_1)
    {
        grid_lights_1 = (_S742 <= 0.5f);
    }
    else
    {
        grid_lights_1 = false;
    }
    var grid_world_1 : vec3<f32> = (((vec4<f32>(_S654.eye_0, 1.0f)) * (mat4x4<f32>(frame_0.eye_to_world_0.data_0[i32(0)][i32(0)], frame_0.eye_to_world_0.data_0[i32(1)][i32(0)], frame_0.eye_to_world_0.data_0[i32(2)][i32(0)], frame_0.eye_to_world_0.data_0[i32(3)][i32(0)], frame_0.eye_to_world_0.data_0[i32(0)][i32(1)], frame_0.eye_to_world_0.data_0[i32(1)][i32(1)], frame_0.eye_to_world_0.data_0[i32(2)][i32(1)], frame_0.eye_to_world_0.data_0[i32(3)][i32(1)], frame_0.eye_to_world_0.data_0[i32(0)][i32(2)], frame_0.eye_to_world_0.data_0[i32(1)][i32(2)], frame_0.eye_to_world_0.data_0[i32(2)][i32(2)], frame_0.eye_to_world_0.data_0[i32(3)][i32(2)], frame_0.eye_to_world_0.data_0[i32(0)][i32(3)], frame_0.eye_to_world_0.data_0[i32(1)][i32(3)], frame_0.eye_to_world_0.data_0[i32(2)][i32(3)], frame_0.eye_to_world_0.data_0[i32(3)][i32(3)])))).xyz;
    if(grid_lights_1)
    {
        var _S745 : f32 = probe_grid_coverage_0(grid_world_1);
        var share_6 : f32 = _S745 * probe_grid_share_0();
        if((_S745 > 0.0f))
        {
            spec_3 = probe_grid_diffuse_0(grid_world_1, n_world_1);
        }
        else
        {
            spec_3 = _S675;
        }
        if((any(((diffuse_sum_2 > _S675)))))
        {
            diffuse_sum_2 = diffuse_sum_2 * probe_grid_reflection_scale_0(grid_world_1, r_world_1, local_light_3);
        }
        var _S746 : vec3<f32> = mix(kd_2, spec_3 * vec3<f32>(probe_grid_intensity_0()) * albedo_7 * _S735 * vec3<f32>(occlusion_1), vec3<f32>(share_6));
        if(((ibl_mode_0()) <= 0.5f))
        {
            var reflected_ab_1 : vec2<f32> = env_brdf_approx_0(_S691, roughness_5);
            diffuse_sum_2 = diffuse_sum_2 + probe_grid_reflected_0(grid_world_1, r_world_1) * (f0_6 * vec3<f32>(reflected_ab_1.x) + vec3<f32>((f90_3 * reflected_ab_1.y))) * vec3<f32>(occlusion_1);
        }
        kd_2 = _S746;
    }
    var reflection_3 : vec3<f32> = mirror_reflected_0(_S654.eye_0, diffuse_sum_2, (f0_6 * vec3<f32>(ab_table_1.x) + vec3<f32>((f90_3 * ab_table_1.y))) * vec3<f32>(occlusion_1), n_10, roughness_5);
    var ambient_passed_1 : f32 = 1.0f - translucency_2;
    if(_S737)
    {
        var _S747 : vec3<f32> = kd_2 * vec3<f32>(ambient_passed_1) + transmit_1 * vec3<f32>(translucency_2) * _S735 * vec3<f32>(occlusion_1) * local_light_2 * back_share_1;
        if(_S657)
        {
            var scatter_table_1 : vec2<f32> = env_brdf_approx_0(_S691, roughness_5);
            scatter_light_3 = scatter_light_3 + translucency_tint_1 * vec3<f32>(translucency_2) * single_scatter_2 * (env_irradiance_0(n_world_1) + local_light_2 * volume_attenuation_1 * (_S674 - single_scatter_2)) * (_S674 - (diel_f0_1 * vec3<f32>(scatter_table_1.x) + vec3<f32>((f90_3 * scatter_table_1.y))));
        }
        spec_3 = _S747;
    }
    else
    {
        spec_3 = kd_2;
    }
    if(_S657)
    {
        return vec4<f32>(scatter_light_3, - _S654.eye_0.z);
    }
    if((coat_2 > 0.0f))
    {
        var coat_direction_1 : vec3<f32> = to_world_0(reflect(_S733, n_coat_1));
        if(((ibl_mode_0()) > 0.5f))
        {
            var coat_environment_2 : vec3<f32> = env_radiance_0(coat_direction_1, coat_roughness_1);
            if(grid_lights_1)
            {
                sheen_sum_2 = coat_environment_2 * probe_grid_reflection_scale_0(grid_world_1, coat_direction_1, local_light_3);
            }
            else
            {
                sheen_sum_2 = coat_environment_2;
            }
        }
        else
        {
            var coat_environment_3 : vec3<f32> = mix(env_color_0(coat_direction_1), vec3<f32>(0.5f, 0.51999998092651367f, 0.55000001192092896f), vec3<f32>((coat_roughness_1 * 0.80000001192092896f))) * vec3<f32>(frame_0.ibl_0.y) * vec3<f32>(zone_all_0);
            if(grid_lights_1)
            {
                sheen_sum_2 = mix(coat_environment_3, probe_grid_reflected_0(grid_world_1, coat_direction_1), vec3<f32>((probe_grid_coverage_0(grid_world_1) * probe_grid_share_0())));
            }
            else
            {
                sheen_sum_2 = coat_environment_3;
            }
        }
        var coat_f_1 : f32 = 0.039999999105930328f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_1, 0.0f, 1.0f), 5.0f);
        var coat_attenuation_1 : f32 = 1.0f - coat_2 * coat_f_1;
        var _S748 : vec3<f32> = vec3<f32>(coat_attenuation_1);
        var _S749 : vec3<f32> = spec_3 * _S748;
        var _S750 : f32 = ambient_passed_1 * coat_attenuation_1;
        var _S751 : vec3<f32> = reflection_3 * _S748 + sheen_sum_2 * vec3<f32>(coat_f_1) * vec3<f32>(coat_2);
        var _S752 : vec3<f32> = scatter_light_2 * _S748;
        var base_share_1 : f32 = dot(_S752, vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f));
        var coat_share_1 : f32 = coat_f_1 * coat_2;
        if(((ibl_mode_0()) > 0.5f))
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
            var coat_weight_1 : f32 = coat_share_1 / max(coat_share_1 + base_share_1, 9.9999997473787516e-05f);
            var _S753 : f32 = mix(roughness_5, clamp(coat_roughness_1, 0.039999999105930328f, 1.0f), coat_weight_1);
            var _S754 : vec3<f32> = _S752 + vec3<f32>(coat_share_1);
            diffuse_5 = normalize(mix(n_10, n_coat_1, vec3<f32>(coat_weight_1)));
            shadow_2 = _S753;
            scatter_light_2 = _S754;
        }
        else
        {
            diffuse_5 = n_10;
            shadow_2 = roughness_5;
        }
        var _S755 : f32 = shadow_2;
        shadow_2 = _S750;
        d_10 = _S755;
        spec_3 = _S749;
        diffuse_sum_2 = _S751;
    }
    else
    {
        shadow_2 = ambient_passed_1;
        diffuse_5 = n_10;
        d_10 = roughness_5;
        diffuse_sum_2 = reflection_3;
    }
    g_colour_0 = albedo_7 * _S735 * vec3<f32>(occlusion_1) * vec3<f32>(shadow_2);
    g_normal_0 = encode_normal_octahedral_0(diffuse_5);
    if((mirror_slot_0 > u32(0)))
    {
        footprint_3 = 5.0f;
    }
    else
    {
        footprint_3 = 1.0f;
    }
    const _S756 : vec3<f32> = vec3<f32>(0.2125999927520752f, 0.71520000696182251f, 0.072200000286102295f);
    g_surface_0 = vec4<f32>(d_10, metallic_4, footprint_3 / 255.0f, clamp(dot(albedo_7, _S756), 0.0f, 1.0f));
    var front_light_1 : vec3<f32> = kd_2 * vec3<f32>(shadow_2);
    var front_level_1 : f32 = dot(front_light_1, _S756);
    var _S757 : vec3<f32> = spec_3 - front_light_1;
    var _S758 : f32 = max(dot(_S757, _S756), 0.0f);
    if((front_level_1 > 9.99999993922529029e-09f))
    {
        vis_1 = min(_S758 / front_level_1, 2.0f);
    }
    else
    {
        vis_1 = 0.0f;
    }
    if((_S758 > 0.0f))
    {
        sheen_sum_2 = _S757 * vec3<f32>((vis_1 * front_level_1 / _S758));
    }
    else
    {
        sheen_sum_2 = _S675;
    }
    var _S759 : vec3<f32> = vec3<f32>(exposure_1);
    g_diffuse_0 = (front_light_1 + sheen_sum_2) * _S759;
    g_diffuse_share_0 = 1.0f + vis_1;
    g_specular_0 = diffuse_sum_2 * _S759;
    g_irradiance_0 = dot(env_irradiance_0(n_world_1), _S756) * exposure_1;
    g_weight_0 = scatter_light_2;
    var diffuse_term_1 : vec3<f32> = spec_3 + diffuse_sum_3;
    var specular_term_2 : vec3<f32> = diffuse_sum_2 + specular_sum_1;
    var specular_term_3 : vec3<f32>;
    if((any((sheen_colour_1 != _S675))))
    {
        var sr_3 : f32 = clamp(sheen_roughness_3, 0.0f, 1.0f);
        if(((ibl_mode_0()) > 1.5f))
        {
            at_21 = (textureSampleLevel((brdf_table_0), (environment_sampler_0), (vec2<f32>(_S691, sr_3)), (0.0f))).z;
        }
        else
        {
            at_21 = mix(0.039999999105930328f, 0.72000002861022949f, sr_3) * (1.0f - 0.40000000596046448f * _S691);
        }
        var _S760 : vec3<f32> = vec3<f32>((1.0f - max(max(sheen_colour_1.x, sheen_colour_1.y), sheen_colour_1.z) * at_21));
        var _S761 : vec3<f32> = specular_term_2 * _S760 + sheen_sum_3 + sheen_colour_1 * env_radiance_0(to_world_0(reflect(_S733, n_10)), sr_3) * vec3<f32>(at_21) * vec3<f32>(occlusion_1);
        spec_4 = diffuse_term_1 * _S760;
        specular_term_3 = _S761;
    }
    else
    {
        spec_4 = diffuse_term_1;
        specular_term_3 = specular_term_2;
    }
    if(omitted_0(u32(2048)))
    {
        at_21 = 0.0f;
    }
    else
    {
        at_21 = mapping_0.glass_0.x * transmission_texel_1.x;
    }
    if((at_21 > 0.0f))
    {
        var thickness_3 : f32 = mapping_0.glass_0.z * thickness_texel_1.y * mean_scale_0(mat4x4<f32>(instances_0[_S656].model_view_0.data_2[i32(0)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(0)], instances_0[_S656].model_view_0.data_2[i32(0)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(1)], instances_0[_S656].model_view_0.data_2[i32(0)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(2)], instances_0[_S656].model_view_0.data_2[i32(0)][i32(3)], instances_0[_S656].model_view_0.data_2[i32(1)][i32(3)], instances_0[_S656].model_view_0.data_2[i32(2)][i32(3)], instances_0[_S656].model_view_0.data_2[i32(3)][i32(3)]));
        if(((flags_5 & (u32(256)))) == u32(0))
        {
        }
        else
        {
            front_2 = false;
        }
        if(front_2)
        {
            ab_3 = measured_thickness_0(thickness_3, _S654.eye_0);
        }
        else
        {
            ab_3 = thickness_3;
        }
        spec_4 = mix(spec_4, transmitted_light_0(n_10, v_3, _S654.eye_0, albedo_7, roughness_5, f0_6, f90_3, _S691, ab_3), vec3<f32>(at_21));
    }
    var _S762 : vec4<f32> = instances_0[_S656].emissive_0;
    var _S763 : vec3<f32> = instances_0[_S656].emissive_0.xyz * glow_2;
    if(((frame_0.x3d_0.w) > 0.0f))
    {
        front_2 = ((max(_S762.x, max(_S762.y, _S762.z))) >= (frame_0.x3d_0.w));
    }
    else
    {
        front_2 = false;
    }
    var emitted_1 : vec3<f32>;
    if(front_2)
    {
        emitted_1 = _S675;
    }
    else
    {
        emitted_1 = _S763;
    }
    if(baked_light_1)
    {
        front_2 = _S680;
    }
    else
    {
        front_2 = false;
    }
    if(front_2)
    {
        emitted_1 = emitted_1 + albedo_7 * _S654.color_5.xyz;
    }
    var color_48 : vec3<f32> = spec_4 + specular_term_3 + emitted_1;
    if(volume_scatter_1)
    {
        color_46 = color_48 + subsurface_light_0(multiscatter_5, translucency_tint_1 * multiscatter_5 / max(single_scatter_2, vec3<f32>(0.0010000000474974513f)), _S654.eye_0, mapping_0.scatter_0.w) * _S735 * vec3<f32>((1.0f - coat_2 * (0.039999999105930328f + 0.95999997854232788f * pow(clamp(1.0f - nc_dot_v_1, 0.0f, 1.0f), 5.0f)))) * vec3<f32>((1.0f - iridescence_2)) * vec3<f32>((1.0f - mapping_0.glass_0.x * transmission_texel_1.x));
    }
    else
    {
        color_46 = color_48;
    }
    return vec4<f32>(finish_0(color_46 * _S759, true, eye_distance_3, draw_linear_2), alpha_7);
}

@fragment
fn fragment_instanced( _S764 : pixelInput_6, @builtin(front_facing) front_3 : bool, @invariant @builtin(position) clip_21 : vec4<f32>) -> pixelOutput_6
{
    var _S765 : VertexOutput_0 = VertexOutput_0( clip_21, _S764.eye_18, _S764.normal_40, _S764.uv_37, _S764.color_45, _S764.tangent_19, _S764.uv1_19, _S764.instance_23, _S764.uv3_17, _S764.local_9, _S764.fog_depth_17, _S764.surface_5, _S764.previous_3 );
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
    var _S766 : array<f32, i32(4)>;
    _S2(&(_S766));
    zone_share_0 = _S766;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S767 : vec4<f32> = shade_1(_S765, front_3, _S764.instance_23, false);
    var _S768 : pixelOutput_6 = pixelOutput_6( _S767 );
    return _S768;
}

struct pixelOutput_7
{
    @location(0) output_16 : vec4<f32>,
};

struct pixelInput_7
{
    @location(0) eye_19 : vec3<f32>,
    @location(1) normal_41 : vec3<f32>,
    @location(2) uv_38 : vec2<f32>,
    @location(3) color_49 : vec4<f32>,
    @location(4) tangent_20 : vec4<f32>,
    @location(5) uv1_20 : vec2<f32>,
    @interpolate(flat) @location(6) instance_24 : u32,
    @location(7) uv3_18 : vec4<f32>,
    @location(8) local_10 : vec3<f32>,
    @location(9) fog_depth_18 : f32,
    @location(10) surface_6 : vec2<f32>,
    @location(11) previous_4 : vec4<f32>,
};

@fragment
fn fragment_back_face( _S769 : pixelInput_7, @invariant @builtin(position) clip_22 : vec4<f32>) -> pixelOutput_7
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
    var _S770 : array<f32, i32(4)>;
    _S2(&(_S770));
    zone_share_0 = _S770;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S771 : pixelOutput_7 = pixelOutput_7( vec4<f32>(_S769.eye_19, 1.0f) );
    return _S771;
}

struct pixelOutput_8
{
    @location(0) output_17 : vec4<f32>,
};

struct pixelInput_8
{
    @location(0) eye_20 : vec3<f32>,
    @location(1) normal_42 : vec3<f32>,
    @location(2) uv_39 : vec2<f32>,
    @location(3) color_50 : vec4<f32>,
    @location(4) tangent_21 : vec4<f32>,
    @location(5) uv1_21 : vec2<f32>,
    @interpolate(flat) @location(6) instance_25 : u32,
    @location(7) uv3_19 : vec4<f32>,
    @location(8) local_11 : vec3<f32>,
    @location(9) fog_depth_19 : f32,
    @location(10) surface_7 : vec2<f32>,
    @location(11) previous_5 : vec4<f32>,
};

@fragment
fn fragment_scatter( _S772 : pixelInput_8, @builtin(front_facing) front_4 : bool, @invariant @builtin(position) clip_23 : vec4<f32>) -> pixelOutput_8
{
    var _S773 : VertexOutput_0 = VertexOutput_0( clip_23, _S772.eye_20, _S772.normal_42, _S772.uv_39, _S772.color_50, _S772.tangent_21, _S772.uv1_21, _S772.instance_25, _S772.uv3_19, _S772.local_11, _S772.fog_depth_19, _S772.surface_7, _S772.previous_5 );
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
    var _S774 : array<f32, i32(4)>;
    _S2(&(_S774));
    zone_share_0 = _S774;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S775 : vec4<f32> = shade_0(_S773, front_4, true);
    var _S776 : pixelOutput_8 = pixelOutput_8( _S775 );
    return _S776;
}

struct pixelOutput_9
{
    @location(0) output_18 : vec4<f32>,
};

struct pixelInput_9
{
    @location(0) eye_21 : vec3<f32>,
    @location(1) normal_43 : vec3<f32>,
    @location(2) uv_40 : vec2<f32>,
    @location(3) color_51 : vec4<f32>,
    @location(4) tangent_22 : vec4<f32>,
    @location(5) uv1_22 : vec2<f32>,
    @interpolate(flat) @location(6) instance_26 : u32,
    @location(7) uv3_20 : vec4<f32>,
    @location(8) local_12 : vec3<f32>,
    @location(9) fog_depth_20 : f32,
    @location(10) surface_8 : vec2<f32>,
    @location(11) previous_6 : vec4<f32>,
};

@fragment
fn fragment_instanced_scatter( _S777 : pixelInput_9, @builtin(front_facing) front_5 : bool, @invariant @builtin(position) clip_24 : vec4<f32>) -> pixelOutput_9
{
    var _S778 : VertexOutput_0 = VertexOutput_0( clip_24, _S777.eye_21, _S777.normal_43, _S777.uv_40, _S777.color_51, _S777.tangent_22, _S777.uv1_22, _S777.instance_26, _S777.uv3_20, _S777.local_12, _S777.fog_depth_20, _S777.surface_8, _S777.previous_6 );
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
    var _S779 : array<f32, i32(4)>;
    _S2(&(_S779));
    zone_share_0 = _S779;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S780 : vec4<f32> = shade_1(_S778, front_5, _S777.instance_26, true);
    var _S781 : pixelOutput_9 = pixelOutput_9( _S780 );
    return _S781;
}

struct LitGBufferOutput_0
{
    @location(0) colour_0 : vec4<f32>,
    @location(1) g_colour_1 : vec4<f32>,
    @location(2) normal_44 : vec4<f32>,
    @location(3) surface_9 : vec4<f32>,
    @location(4) diffuse_8 : vec4<f32>,
    @location(5) specular_1 : vec4<f32>,
    @location(6) weight_5 : vec4<f32>,
};

fn lit_gbuffer_output_0( shaded_0 : vec4<f32>) -> LitGBufferOutput_0
{
    var result_17 : LitGBufferOutput_0;
    result_17.colour_0 = shaded_0;
    result_17.g_colour_1 = vec4<f32>(g_colour_0, 1.0f);
    result_17.normal_44 = vec4<f32>(g_normal_0, 0.0f, 1.0f);
    result_17.surface_9 = g_surface_0;
    result_17.diffuse_8 = vec4<f32>(g_diffuse_0, g_diffuse_share_0);
    result_17.specular_1 = vec4<f32>(g_specular_0, g_irradiance_0);
    result_17.weight_5 = vec4<f32>(g_weight_0, 1.0f);
    return result_17;
}

struct pixelInput_10
{
    @location(0) eye_22 : vec3<f32>,
    @location(1) normal_45 : vec3<f32>,
    @location(2) uv_41 : vec2<f32>,
    @location(3) color_52 : vec4<f32>,
    @location(4) tangent_23 : vec4<f32>,
    @location(5) uv1_23 : vec2<f32>,
    @interpolate(flat) @location(6) instance_27 : u32,
    @location(7) uv3_21 : vec4<f32>,
    @location(8) local_13 : vec3<f32>,
    @location(9) fog_depth_21 : f32,
    @location(10) surface_10 : vec2<f32>,
    @location(11) previous_7 : vec4<f32>,
};

@fragment
fn fragment_lit_gbuffer( _S782 : pixelInput_10, @builtin(front_facing) front_6 : bool, @invariant @builtin(position) clip_25 : vec4<f32>) -> LitGBufferOutput_0
{
    var _S783 : VertexOutput_0 = VertexOutput_0( clip_25, _S782.eye_22, _S782.normal_45, _S782.uv_41, _S782.color_52, _S782.tangent_23, _S782.uv1_23, _S782.instance_27, _S782.uv3_21, _S782.local_13, _S782.fog_depth_21, _S782.surface_10, _S782.previous_7 );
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
    var _S784 : array<f32, i32(4)>;
    _S2(&(_S784));
    zone_share_0 = _S784;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S785 : vec4<f32> = shade_0(_S783, front_6, false);
    return lit_gbuffer_output_0(_S785);
}

struct pixelInput_11
{
    @location(0) eye_23 : vec3<f32>,
    @location(1) normal_46 : vec3<f32>,
    @location(2) uv_42 : vec2<f32>,
    @location(3) color_53 : vec4<f32>,
    @location(4) tangent_24 : vec4<f32>,
    @location(5) uv1_24 : vec2<f32>,
    @interpolate(flat) @location(6) instance_28 : u32,
    @location(7) uv3_22 : vec4<f32>,
    @location(8) local_14 : vec3<f32>,
    @location(9) fog_depth_22 : f32,
    @location(10) surface_11 : vec2<f32>,
    @location(11) previous_8 : vec4<f32>,
};

@fragment
fn fragment_instanced_lit_gbuffer( _S786 : pixelInput_11, @builtin(front_facing) front_7 : bool, @invariant @builtin(position) clip_26 : vec4<f32>) -> LitGBufferOutput_0
{
    var _S787 : VertexOutput_0 = VertexOutput_0( clip_26, _S786.eye_23, _S786.normal_46, _S786.uv_42, _S786.color_53, _S786.tangent_24, _S786.uv1_24, _S786.instance_28, _S786.uv3_22, _S786.local_14, _S786.fog_depth_22, _S786.surface_11, _S786.previous_8 );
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
    var _S788 : array<f32, i32(4)>;
    _S2(&(_S788));
    zone_share_0 = _S788;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S789 : vec4<f32> = shade_1(_S787, front_7, _S786.instance_28, false);
    return lit_gbuffer_output_0(_S789);
}

struct pixelInput_12
{
    @location(0) eye_24 : vec3<f32>,
    @location(1) normal_47 : vec3<f32>,
    @location(2) uv_43 : vec2<f32>,
    @location(3) color_54 : vec4<f32>,
    @location(4) tangent_25 : vec4<f32>,
    @location(5) uv1_25 : vec2<f32>,
    @interpolate(flat) @location(6) instance_29 : u32,
    @location(7) uv3_23 : vec4<f32>,
    @location(8) local_15 : vec3<f32>,
    @location(9) fog_depth_23 : f32,
    @location(10) surface_12 : vec2<f32>,
    @location(11) previous_9 : vec4<f32>,
};

@fragment
fn fragment_depth_cutout( _S790 : pixelInput_12, @builtin(front_facing) front_8 : bool, @invariant @builtin(position) clip_27 : vec4<f32>)
{
    var _S791 : VertexOutput_0 = VertexOutput_0( clip_27, _S790.eye_24, _S790.normal_47, _S790.uv_43, _S790.color_54, _S790.tangent_25, _S790.uv1_25, _S790.instance_29, _S790.uv3_23, _S790.local_15, _S790.fog_depth_23, _S790.surface_12, _S790.previous_9 );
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
    var _S792 : array<f32, i32(4)>;
    _S2(&(_S792));
    zone_share_0 = _S792;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S793 : vec4<f32> = shade_0(_S791, front_8, false);
    return;
}

struct pixelInput_13
{
    @location(0) eye_25 : vec3<f32>,
    @location(1) normal_48 : vec3<f32>,
    @location(2) uv_44 : vec2<f32>,
    @location(3) color_55 : vec4<f32>,
    @location(4) tangent_26 : vec4<f32>,
    @location(5) uv1_26 : vec2<f32>,
    @interpolate(flat) @location(6) instance_30 : u32,
    @location(7) uv3_24 : vec4<f32>,
    @location(8) local_16 : vec3<f32>,
    @location(9) fog_depth_24 : f32,
    @location(10) surface_13 : vec2<f32>,
    @location(11) previous_10 : vec4<f32>,
};

@fragment
fn fragment_instanced_depth_cutout( _S794 : pixelInput_13, @builtin(front_facing) front_9 : bool, @invariant @builtin(position) clip_28 : vec4<f32>)
{
    var _S795 : VertexOutput_0 = VertexOutput_0( clip_28, _S794.eye_25, _S794.normal_48, _S794.uv_44, _S794.color_55, _S794.tangent_26, _S794.uv1_26, _S794.instance_30, _S794.uv3_24, _S794.local_16, _S794.fog_depth_24, _S794.surface_13, _S794.previous_10 );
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
    var _S796 : array<f32, i32(4)>;
    _S2(&(_S796));
    zone_share_0 = _S796;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S797 : vec4<f32> = shade_1(_S795, front_9, _S794.instance_30, false);
    return;
}

fn seen_normal_code_0( input_6 : VertexOutput_0,  front_face_0 : bool) -> vec2<f32>
{
    var _S798 : vec3<f32> = input_6.normal_5;
    var n_12 : vec3<f32>;
    if(((dot(_S798, _S798)) > 9.999999960041972e-13f))
    {
        n_12 = normalize(input_6.normal_5);
    }
    else
    {
        n_12 = vec3<f32>(0.0f, 0.0f, 1.0f);
    }
    var _S799 : bool;
    if(STREAM_0 != u32(0))
    {
        _S799 = true;
    }
    else
    {
        _S799 = front_face_0;
    }
    if(_S799)
    {
    }
    else
    {
        n_12 = - n_12;
    }
    return encode_normal_octahedral_0(n_12);
}

struct pixelOutput_10
{
    @location(0) output_19 : vec2<f32>,
};

struct pixelInput_14
{
    @location(0) eye_26 : vec3<f32>,
    @location(1) normal_49 : vec3<f32>,
    @location(2) uv_45 : vec2<f32>,
    @location(3) color_56 : vec4<f32>,
    @location(4) tangent_27 : vec4<f32>,
    @location(5) uv1_27 : vec2<f32>,
    @interpolate(flat) @location(6) instance_31 : u32,
    @location(7) uv3_25 : vec4<f32>,
    @location(8) local_17 : vec3<f32>,
    @location(9) fog_depth_25 : f32,
    @location(10) surface_14 : vec2<f32>,
    @location(11) previous_11 : vec4<f32>,
};

@fragment
fn fragment_depth_normal( _S800 : pixelInput_14, @builtin(front_facing) front_10 : bool, @invariant @builtin(position) clip_29 : vec4<f32>) -> pixelOutput_10
{
    var _S801 : VertexOutput_0 = VertexOutput_0( clip_29, _S800.eye_26, _S800.normal_49, _S800.uv_45, _S800.color_56, _S800.tangent_27, _S800.uv1_27, _S800.instance_31, _S800.uv3_25, _S800.local_17, _S800.fog_depth_25, _S800.surface_14, _S800.previous_11 );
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
    var _S802 : array<f32, i32(4)>;
    _S2(&(_S802));
    zone_share_0 = _S802;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S803 : pixelOutput_10 = pixelOutput_10( seen_normal_code_0(_S801, front_10) );
    return _S803;
}

struct pixelOutput_11
{
    @location(0) output_20 : vec2<f32>,
};

struct pixelInput_15
{
    @location(0) eye_27 : vec3<f32>,
    @location(1) normal_50 : vec3<f32>,
    @location(2) uv_46 : vec2<f32>,
    @location(3) color_57 : vec4<f32>,
    @location(4) tangent_28 : vec4<f32>,
    @location(5) uv1_28 : vec2<f32>,
    @interpolate(flat) @location(6) instance_32 : u32,
    @location(7) uv3_26 : vec4<f32>,
    @location(8) local_18 : vec3<f32>,
    @location(9) fog_depth_26 : f32,
    @location(10) surface_15 : vec2<f32>,
    @location(11) previous_12 : vec4<f32>,
};

@fragment
fn fragment_depth_cutout_normal( _S804 : pixelInput_15, @builtin(front_facing) front_11 : bool, @invariant @builtin(position) clip_30 : vec4<f32>) -> pixelOutput_11
{
    var _S805 : VertexOutput_0 = VertexOutput_0( clip_30, _S804.eye_27, _S804.normal_50, _S804.uv_46, _S804.color_57, _S804.tangent_28, _S804.uv1_28, _S804.instance_32, _S804.uv3_26, _S804.local_18, _S804.fog_depth_26, _S804.surface_15, _S804.previous_12 );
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
    var _S806 : array<f32, i32(4)>;
    _S2(&(_S806));
    zone_share_0 = _S806;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S807 : vec4<f32> = shade_0(_S805, front_11, false);
    var _S808 : pixelOutput_11 = pixelOutput_11( seen_normal_code_0(_S805, front_11) );
    return _S808;
}

struct pixelOutput_12
{
    @location(0) output_21 : vec2<f32>,
};

struct pixelInput_16
{
    @location(0) eye_28 : vec3<f32>,
    @location(1) normal_51 : vec3<f32>,
    @location(2) uv_47 : vec2<f32>,
    @location(3) color_58 : vec4<f32>,
    @location(4) tangent_29 : vec4<f32>,
    @location(5) uv1_29 : vec2<f32>,
    @interpolate(flat) @location(6) instance_33 : u32,
    @location(7) uv3_27 : vec4<f32>,
    @location(8) local_19 : vec3<f32>,
    @location(9) fog_depth_27 : f32,
    @location(10) surface_16 : vec2<f32>,
    @location(11) previous_13 : vec4<f32>,
};

@fragment
fn fragment_instanced_depth_cutout_normal( _S809 : pixelInput_16, @builtin(front_facing) front_12 : bool, @invariant @builtin(position) clip_31 : vec4<f32>) -> pixelOutput_12
{
    var _S810 : VertexOutput_0 = VertexOutput_0( clip_31, _S809.eye_28, _S809.normal_51, _S809.uv_47, _S809.color_58, _S809.tangent_29, _S809.uv1_29, _S809.instance_33, _S809.uv3_27, _S809.local_19, _S809.fog_depth_27, _S809.surface_16, _S809.previous_13 );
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
    var _S811 : array<f32, i32(4)>;
    _S2(&(_S811));
    zone_share_0 = _S811;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S812 : vec4<f32> = shade_1(_S810, front_12, _S809.instance_33, false);
    var _S813 : pixelOutput_12 = pixelOutput_12( seen_normal_code_0(_S810, front_12) );
    return _S813;
}

struct GBufferOutput_0
{
    @location(0) colour_1 : vec4<f32>,
    @location(1) normal_52 : vec4<f32>,
    @location(2) surface_17 : vec4<f32>,
    @location(3) diffuse_9 : vec4<f32>,
    @location(4) specular_2 : vec4<f32>,
    @location(5) weight_6 : vec4<f32>,
};

fn gbuffer_output_0() -> GBufferOutput_0
{
    var result_18 : GBufferOutput_0;
    result_18.colour_1 = vec4<f32>(g_colour_0, 1.0f);
    result_18.normal_52 = vec4<f32>(g_normal_0, 0.0f, 1.0f);
    result_18.surface_17 = g_surface_0;
    result_18.diffuse_9 = vec4<f32>(g_diffuse_0, g_diffuse_share_0);
    result_18.specular_2 = vec4<f32>(g_specular_0, g_irradiance_0);
    result_18.weight_6 = vec4<f32>(g_weight_0, 1.0f);
    return result_18;
}

struct pixelInput_17
{
    @location(0) eye_29 : vec3<f32>,
    @location(1) normal_53 : vec3<f32>,
    @location(2) uv_48 : vec2<f32>,
    @location(3) color_59 : vec4<f32>,
    @location(4) tangent_30 : vec4<f32>,
    @location(5) uv1_30 : vec2<f32>,
    @interpolate(flat) @location(6) instance_34 : u32,
    @location(7) uv3_28 : vec4<f32>,
    @location(8) local_20 : vec3<f32>,
    @location(9) fog_depth_28 : f32,
    @location(10) surface_18 : vec2<f32>,
    @location(11) previous_14 : vec4<f32>,
};

@fragment
fn fragment_gbuffer( _S814 : pixelInput_17, @builtin(front_facing) front_13 : bool, @invariant @builtin(position) clip_32 : vec4<f32>) -> GBufferOutput_0
{
    var _S815 : VertexOutput_0 = VertexOutput_0( clip_32, _S814.eye_29, _S814.normal_53, _S814.uv_48, _S814.color_59, _S814.tangent_30, _S814.uv1_30, _S814.instance_34, _S814.uv3_28, _S814.local_20, _S814.fog_depth_28, _S814.surface_18, _S814.previous_14 );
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
    var _S816 : array<f32, i32(4)>;
    _S2(&(_S816));
    zone_share_0 = _S816;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S817 : vec4<f32> = shade_0(_S815, front_13, false);
    return gbuffer_output_0();
}

struct pixelInput_18
{
    @location(0) eye_30 : vec3<f32>,
    @location(1) normal_54 : vec3<f32>,
    @location(2) uv_49 : vec2<f32>,
    @location(3) color_60 : vec4<f32>,
    @location(4) tangent_31 : vec4<f32>,
    @location(5) uv1_31 : vec2<f32>,
    @interpolate(flat) @location(6) instance_35 : u32,
    @location(7) uv3_29 : vec4<f32>,
    @location(8) local_21 : vec3<f32>,
    @location(9) fog_depth_29 : f32,
    @location(10) surface_19 : vec2<f32>,
    @location(11) previous_15 : vec4<f32>,
};

@fragment
fn fragment_instanced_gbuffer( _S818 : pixelInput_18, @builtin(front_facing) front_14 : bool, @invariant @builtin(position) clip_33 : vec4<f32>) -> GBufferOutput_0
{
    var _S819 : VertexOutput_0 = VertexOutput_0( clip_33, _S818.eye_30, _S818.normal_54, _S818.uv_49, _S818.color_60, _S818.tangent_31, _S818.uv1_31, _S818.instance_35, _S818.uv3_29, _S818.local_21, _S818.fog_depth_29, _S818.surface_19, _S818.previous_15 );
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
    var _S820 : array<f32, i32(4)>;
    _S2(&(_S820));
    zone_share_0 = _S820;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S821 : vec4<f32> = shade_1(_S819, front_14, _S818.instance_35, false);
    return gbuffer_output_0();
}

fn motion_shift_0( input_7 : VertexOutput_0) -> vec4<f32>
{
    var now_0 : vec4<f32> = (((vec4<f32>(input_7.eye_0, 1.0f)) * (mat4x4<f32>(motion_table_0[u32(0)].data_2[i32(0)][i32(0)], motion_table_0[u32(0)].data_2[i32(1)][i32(0)], motion_table_0[u32(0)].data_2[i32(2)][i32(0)], motion_table_0[u32(0)].data_2[i32(3)][i32(0)], motion_table_0[u32(0)].data_2[i32(0)][i32(1)], motion_table_0[u32(0)].data_2[i32(1)][i32(1)], motion_table_0[u32(0)].data_2[i32(2)][i32(1)], motion_table_0[u32(0)].data_2[i32(3)][i32(1)], motion_table_0[u32(0)].data_2[i32(0)][i32(2)], motion_table_0[u32(0)].data_2[i32(1)][i32(2)], motion_table_0[u32(0)].data_2[i32(2)][i32(2)], motion_table_0[u32(0)].data_2[i32(3)][i32(2)], motion_table_0[u32(0)].data_2[i32(0)][i32(3)], motion_table_0[u32(0)].data_2[i32(1)][i32(3)], motion_table_0[u32(0)].data_2[i32(2)][i32(3)], motion_table_0[u32(0)].data_2[i32(3)][i32(3)]))));
    var _S822 : f32 = now_0.w;
    var _S823 : bool;
    if((_S822 <= 9.9999997473787516e-05f))
    {
        _S823 = true;
    }
    else
    {
        _S823 = ((input_7.previous_0.w) <= 9.9999997473787516e-05f);
    }
    if(_S823)
    {
        return vec4<f32>(0.0f);
    }
    return vec4<f32>(now_0.xy / vec2<f32>(_S822) - input_7.previous_0.xy / vec2<f32>(input_7.previous_0.w), 0.0f, 1.0f);
}

struct pixelOutput_13
{
    @location(0) output_22 : vec4<f32>,
};

struct pixelInput_19
{
    @location(0) eye_31 : vec3<f32>,
    @location(1) normal_55 : vec3<f32>,
    @location(2) uv_50 : vec2<f32>,
    @location(3) color_61 : vec4<f32>,
    @location(4) tangent_32 : vec4<f32>,
    @location(5) uv1_32 : vec2<f32>,
    @interpolate(flat) @location(6) instance_36 : u32,
    @location(7) uv3_30 : vec4<f32>,
    @location(8) local_22 : vec3<f32>,
    @location(9) fog_depth_30 : f32,
    @location(10) surface_20 : vec2<f32>,
    @location(11) previous_16 : vec4<f32>,
};

@fragment
fn fragment_motion( _S824 : pixelInput_19, @builtin(front_facing) front_15 : bool, @invariant @builtin(position) clip_34 : vec4<f32>) -> pixelOutput_13
{
    var _S825 : VertexOutput_0 = VertexOutput_0( clip_34, _S824.eye_31, _S824.normal_55, _S824.uv_50, _S824.color_61, _S824.tangent_32, _S824.uv1_32, _S824.instance_36, _S824.uv3_30, _S824.local_22, _S824.fog_depth_30, _S824.surface_20, _S824.previous_16 );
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
    var _S826 : array<f32, i32(4)>;
    _S2(&(_S826));
    zone_share_0 = _S826;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S827 : vec4<f32> = shade_0(_S825, front_15, false);
    var _S828 : pixelOutput_13 = pixelOutput_13( motion_shift_0(_S825) );
    return _S828;
}

struct pixelOutput_14
{
    @location(0) output_23 : vec4<f32>,
};

struct pixelInput_20
{
    @location(0) eye_32 : vec3<f32>,
    @location(1) normal_56 : vec3<f32>,
    @location(2) uv_51 : vec2<f32>,
    @location(3) color_62 : vec4<f32>,
    @location(4) tangent_33 : vec4<f32>,
    @location(5) uv1_33 : vec2<f32>,
    @interpolate(flat) @location(6) instance_37 : u32,
    @location(7) uv3_31 : vec4<f32>,
    @location(8) local_23 : vec3<f32>,
    @location(9) fog_depth_31 : f32,
    @location(10) surface_21 : vec2<f32>,
    @location(11) previous_17 : vec4<f32>,
};

@fragment
fn fragment_instanced_motion( _S829 : pixelInput_20, @builtin(front_facing) front_16 : bool, @invariant @builtin(position) clip_35 : vec4<f32>) -> pixelOutput_14
{
    var _S830 : VertexOutput_0 = VertexOutput_0( clip_35, _S829.eye_32, _S829.normal_56, _S829.uv_51, _S829.color_62, _S829.tangent_33, _S829.uv1_33, _S829.instance_37, _S829.uv3_31, _S829.local_23, _S829.fog_depth_31, _S829.surface_21, _S829.previous_17 );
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
    var _S831 : array<f32, i32(4)>;
    _S2(&(_S831));
    zone_share_0 = _S831;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S832 : vec4<f32> = shade_1(_S830, front_16, _S829.instance_37, false);
    var _S833 : pixelOutput_14 = pixelOutput_14( motion_shift_0(_S830) );
    return _S833;
}

struct pixelOutput_15
{
    @location(0) output_24 : vec4<f32>,
};

struct pixelInput_21
{
    @location(0) eye_33 : vec3<f32>,
    @location(1) normal_57 : vec3<f32>,
    @location(2) uv_52 : vec2<f32>,
    @location(3) color_63 : vec4<f32>,
    @location(4) tangent_34 : vec4<f32>,
    @location(5) uv1_34 : vec2<f32>,
    @interpolate(flat) @location(6) instance_38 : u32,
    @location(7) uv3_32 : vec4<f32>,
    @location(8) local_24 : vec3<f32>,
    @location(9) fog_depth_32 : f32,
    @location(10) surface_22 : vec2<f32>,
    @location(11) previous_18 : vec4<f32>,
};

@fragment
fn fragment_motion_shift( _S834 : pixelInput_21, @invariant @builtin(position) clip_36 : vec4<f32>) -> pixelOutput_15
{
    var _S835 : VertexOutput_0 = VertexOutput_0( clip_36, _S834.eye_33, _S834.normal_57, _S834.uv_52, _S834.color_63, _S834.tangent_34, _S834.uv1_34, _S834.instance_38, _S834.uv3_32, _S834.local_24, _S834.fog_depth_32, _S834.surface_22, _S834.previous_18 );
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
    var _S836 : array<f32, i32(4)>;
    _S2(&(_S836));
    zone_share_0 = _S836;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S837 : pixelOutput_15 = pixelOutput_15( motion_shift_0(_S835) );
    return _S837;
}

struct PickOutput_0
{
    @interpolate(flat) @location(0) id_0 : u32,
    @location(1) depth_3 : f32,
};

@fragment
fn fragment_pick_stream(@invariant @builtin(position) clip_37 : vec4<f32>) -> PickOutput_0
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
    var _S838 : array<f32, i32(4)>;
    _S2(&(_S838));
    zone_share_0 = _S838;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var result_19 : PickOutput_0;
    result_19.id_0 = u32(object_0.scope_0.y + 0.5f);
    result_19.depth_3 = clip_37.z;
    return result_19;
}

struct pixelInput_22
{
    @location(0) eye_34 : vec3<f32>,
    @location(1) normal_58 : vec3<f32>,
    @location(2) uv_53 : vec2<f32>,
    @location(3) color_64 : vec4<f32>,
    @location(4) tangent_35 : vec4<f32>,
    @location(5) uv1_35 : vec2<f32>,
    @interpolate(flat) @location(6) instance_39 : u32,
    @location(7) uv3_33 : vec4<f32>,
    @location(8) local_25 : vec3<f32>,
    @location(9) fog_depth_33 : f32,
    @location(10) surface_23 : vec2<f32>,
    @location(11) previous_19 : vec4<f32>,
};

@fragment
fn fragment_pick( _S839 : pixelInput_22, @builtin(front_facing) front_17 : bool, @invariant @builtin(position) clip_38 : vec4<f32>) -> PickOutput_0
{
    var _S840 : VertexOutput_0 = VertexOutput_0( clip_38, _S839.eye_34, _S839.normal_58, _S839.uv_53, _S839.color_64, _S839.tangent_35, _S839.uv1_35, _S839.instance_39, _S839.uv3_33, _S839.local_25, _S839.fog_depth_33, _S839.surface_23, _S839.previous_19 );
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
    var _S841 : array<f32, i32(4)>;
    _S2(&(_S841));
    zone_share_0 = _S841;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S842 : vec4<f32> = shade_0(_S840, front_17, false);
    var result_20 : PickOutput_0;
    result_20.id_0 = _S839.instance_39;
    result_20.depth_3 = clip_38.z;
    return result_20;
}

struct WeightedOutput_0
{
    @location(0) accumulated_0 : vec4<f32>,
    @location(1) weight_7 : vec4<f32>,
};

struct pixelInput_23
{
    @location(0) eye_35 : vec3<f32>,
    @location(1) normal_59 : vec3<f32>,
    @location(2) uv_54 : vec2<f32>,
    @location(3) color_65 : vec4<f32>,
    @location(4) tangent_36 : vec4<f32>,
    @location(5) uv1_36 : vec2<f32>,
    @interpolate(flat) @location(6) instance_40 : u32,
    @location(7) uv3_34 : vec4<f32>,
    @location(8) local_26 : vec3<f32>,
    @location(9) fog_depth_34 : f32,
    @location(10) surface_24 : vec2<f32>,
    @location(11) previous_20 : vec4<f32>,
};

@fragment
fn fragment_weighted( _S843 : pixelInput_23, @builtin(front_facing) front_18 : bool, @invariant @builtin(position) clip_39 : vec4<f32>) -> WeightedOutput_0
{
    var _S844 : VertexOutput_0 = VertexOutput_0( clip_39, _S843.eye_35, _S843.normal_59, _S843.uv_54, _S843.color_65, _S843.tangent_36, _S843.uv1_36, _S843.instance_40, _S843.uv3_34, _S843.local_26, _S843.fog_depth_34, _S843.surface_24, _S843.previous_20 );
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
    var _S845 : array<f32, i32(4)>;
    _S2(&(_S845));
    zone_share_0 = _S845;
    source_turn_0 = 0.0f;
    mapped_lights_0 = u32(0);
    mapped_late_0 = false;
    g_colour_0 = _S4();
    g_normal_0 = _S5();
    g_surface_0 = _S6();
    g_diffuse_0 = _S7();
    g_diffuse_share_0 = 1.0f;
    g_specular_0 = _S8();
    g_irradiance_0 = 0.0f;
    g_weight_0 = _S9();
    var _S846 : vec4<f32> = shade_0(_S844, front_18, false);
    var a_6 : f32 = _S846.w;
    var w_1 : f32 = clamp(pow(min(1.0f, a_6 * 10.0f) + 0.0099999997764825821f, 3.0f) * 1.0e+08f * pow(1.0f - clip_39.z * 0.89999997615814209f, 3.0f), 0.0099999997764825821f, 3000.0f);
    var result_21 : WeightedOutput_0;
    result_21.accumulated_0 = vec4<f32>(_S846.xyz * vec3<f32>(a_6) * vec3<f32>(w_1), a_6);
    result_21.weight_7 = vec4<f32>(a_6 * w_1, 0.0f, 0.0f, 0.0f);
    return result_21;
}

