// The metallic/roughness surface of pbr.frag, for the WebGPU and Vulkan devices (passes/device/devicepass.py).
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
// The module also draws the Background, lines and points, the shadow casters, the ids of picks, the G-buffer and the motion
// pass, in the files it includes.
//
// With LAYERS 0 the module declares no texture layer bindings and a chain reads white, for a device whose stages bind too few
// textures.  With BLOCKERS 0 a soft spot shadow filters over a fixed radius where it would search the shadow map for the
// blockers, for a device that cannot read a depth texture texel by texel.
//
// With RAY_SHADOWS 1, for a device with ray queries, a light's shadow is a ray to it in place of its map (_lit_rays.slang);
// the module of that variant is built for Vulkan alone.
//
// With TABLE 1, for a device that indexes a table of textures (Vulkan), a draw reads its maps from the table
// (_lit_frame.slang), which draws of the static store need to differ in nothing else.
//
// variants: LAYERS=0|1 BLOCKERS=0|1 RAY_SHADOWS=0|1 TABLE=0|1
// spirv only: RAY_SHADOWS=1 TABLE=1
// invariant: position

#include "_lit_frame.slang"
#include "_lit_vertex.slang"
#include "_lit_streams.slang"
#include "_lit_shadows.slang"
#include "_lit_shade.slang"
#include "_lit_motion.slang"

[shader("fragment")]
float4 fragment_main(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return shade(input, front, object, false);
}

[shader("fragment")]
float4 fragment_instanced(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return shade(input, front, instances[input.instance], false);
}

// The eye-space point of a back face of glass, 1 in w, into the back faces the glass measures its thickness against
// (glassdraws.BackFaces); the pipeline culls the front faces.
[shader("fragment")]
float4 fragment_back_face(VertexOutput input) : SV_Target {
    return float4(input.eye, 1.0);
}

[shader("fragment")]
float4 fragment_scatter(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return shade(input, front, object, true);
}

[shader("fragment")]
float4 fragment_instanced_scatter(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return shade(input, front, instances[input.instance], true);
}

// The G-buffer pass's fragment (gbuffertargets.py): the surface `shade` found, in the attachments of passes/gbuffer.py less the motion.
struct GBufferOutput {
    float4 colour : SV_Target0;
    float4 normal : SV_Target1;
    float4 surface : SV_Target2;
    float4 diffuse : SV_Target3;
    float4 specular : SV_Target4;
    float4 weight : SV_Target5;
};

// The colour pass of a frame whose prepass drew depth alone (devicepass.py): the colour of the surface, and the attachments of
// the G-buffer that GBufferOutput holds, which this pass writes as it shades.
struct LitGBufferOutput {
    float4 colour : SV_Target0;
    float4 g_colour : SV_Target1;
    float4 normal : SV_Target2;
    float4 surface : SV_Target3;
    float4 diffuse : SV_Target4;
    float4 specular : SV_Target5;
    float4 weight : SV_Target6;
};

LitGBufferOutput lit_gbuffer_output(float4 shaded) {
    LitGBufferOutput result;
    result.colour = shaded;
    result.g_colour = float4(g_colour, 1.0);
    result.normal = float4(g_normal, 0.0, 1.0);
    result.surface = g_surface;
    result.diffuse = float4(g_diffuse, g_diffuse_share);
    result.specular = float4(g_specular, g_irradiance);
    result.weight = float4(g_weight, 1.0);
    return result;
}

[shader("fragment")]
LitGBufferOutput fragment_lit_gbuffer(VertexOutput input, bool front : SV_IsFrontFace) {
    return lit_gbuffer_output(shade(input, front, object, false));
}

[shader("fragment")]
LitGBufferOutput fragment_instanced_lit_gbuffer(VertexOutput input, bool front : SV_IsFrontFace) {
    return lit_gbuffer_output(shade(input, front, instances[input.instance], false));
}

// The depth prepass's fragment for a draw that discards (a cut-out surface): it shades as a lit draw does, so that it discards where
// a lit one does, and writes no colour.
[shader("fragment")]
void fragment_depth_cutout(VertexOutput input, bool front : SV_IsFrontFace) {
    shade(input, front, object, false);
}

[shader("fragment")]
void fragment_instanced_depth_cutout(VertexOutput input, bool front : SV_IsFrontFace) {
    shade(input, front, instances[input.instance], false);
}

// The vertex normal on the side the surface is seen from, octahedral, as the lit surface's own shadow rays start off it.  The depth
// prepass writes it for a frame with lights the shadow pass traces from it (rt_shadow_mask.slang).
float2 seen_normal_code(VertexOutput input, bool front_face) {
    float3 n = dot(input.normal, input.normal) > 1e-12 ? normalize(input.normal) : float3(0.0, 0.0, 1.0);
    return encode_normal_octahedral(STREAM != 0u || front_face ? n : -n);
}

[shader("fragment")]
float2 fragment_depth_normal(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    return seen_normal_code(input, front);
}

// The same for a draw that discards, which shades as fragment_depth_cutout does.
[shader("fragment")]
float2 fragment_depth_cutout_normal(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    shade(input, front, object, false);
    return seen_normal_code(input, front);
}

[shader("fragment")]
float2 fragment_instanced_depth_cutout_normal(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    shade(input, front, instances[input.instance], false);
    return seen_normal_code(input, front);
}

GBufferOutput gbuffer_output() {
    GBufferOutput result;
    result.colour = float4(g_colour, 1.0);
    result.normal = float4(g_normal, 0.0, 1.0);
    result.surface = g_surface;
    result.diffuse = float4(g_diffuse, g_diffuse_share);
    result.specular = float4(g_specular, g_irradiance);
    result.weight = float4(g_weight, 1.0);
    return result;
}

[shader("fragment")]
GBufferOutput fragment_gbuffer(VertexOutput input, bool front : SV_IsFrontFace) {
    shade(input, front, object, false);
    return gbuffer_output();
}

[shader("fragment")]
GBufferOutput fragment_instanced_gbuffer(VertexOutput input, bool front : SV_IsFrontFace) {
    shade(input, front, instances[input.instance], false);
    return gbuffer_output();
}

// The motion pass shades as a lit draw does, so that it discards where a lit one does.
[shader("fragment")]
float4 fragment_motion(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    shade(input, front, object, false);
    return motion_shift(input);
}

[shader("fragment")]
float4 fragment_instanced_motion(VertexOutput input, bool front : SV_IsFrontFace) : SV_Target {
    shade(input, front, instances[input.instance], false);
    return motion_shift(input);
}

// The motion of a draw none of whose fragments is discarded, which has no need to shade.
[shader("fragment")]
float4 fragment_motion_shift(VertexOutput input) : SV_Target {
    return motion_shift(input);
}

struct PickOutput {
    uint id : SV_Target0;
    float depth : SV_Target1;
};

[shader("fragment")]
PickOutput fragment_pick_stream(float4 clip : SV_Position) {
    PickOutput result;
    result.id = uint(object.scope.y + 0.5);
    result.depth = clip.z;
    return result;
}

[shader("fragment")]
PickOutput fragment_pick(VertexOutput input, bool front : SV_IsFrontFace) {
    shade(input, front, object, false);
    PickOutput result;
    result.id = input.instance;
    result.depth = input.clip.z;
    return result;
}

// A transparent surface drawn into the two targets of order-independent transparency (oit.py): its colour
// times its opacity a and the weight w, with the opacity for the product of (1 - a), and a * w.  The weight is
// _oit_inc.glsl's: nearer and more opaque fragments count for more.
struct WeightedOutput {
    float4 accumulated : SV_Target0;
    float4 weight : SV_Target1;
};

WeightedOutput weigh(float4 shaded, VertexOutput input) {
    float a = shaded.a;
    float w = clamp(pow(min(1.0, a * 10.0) + 0.01, 3.0) * 1e8 * pow(1.0 - input.clip.z * 0.9, 3.0), 1e-2, 3e3);
    WeightedOutput result;
    result.accumulated = float4(shaded.rgb * a * w, a);
    result.weight = float4(a * w, 0.0, 0.0, 0.0);
    return result;
}

[shader("fragment")]
WeightedOutput fragment_weighted(VertexOutput input, bool front : SV_IsFrontFace) {
    return weigh(shade(input, front, object, false), input);
}

// The same for the draws whose material is in their instance's record.
[shader("fragment")]
WeightedOutput fragment_instanced_weighted(VertexOutput input, bool front : SV_IsFrontFace) {
    return weigh(shade(input, front, instances[input.instance], false), input);
}
