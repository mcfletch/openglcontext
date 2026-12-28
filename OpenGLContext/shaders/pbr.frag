#version 330 core
// A program without the water part has no ripple code in its fragment stage; its vertex stage keeps the waves.
#ifndef USE_WATER
#define USE_WATER 1
#endif
#if !USE_WATER
#define PBR_WAVE 0
#endif
#include "_wave_inc.glsl"
// Desktop OpenGL 3.3 core; there is no GLSL-ES / WebGL form.

// Physically-based (metallic/roughness) fragment shader, glTF 2.0 aligned.
// Cook-Torrance BRDF over the shared OpenGLContext light uniforms, with the same
// shadow-mapping subsystem as vertex_color.frag.
//
// This is a single "uber" shader: clearcoat / sheen / transmission are selected
// by uniform-valued branches (coherent across a draw, so cheap on desktop GPUs),
// not per-fragment divergence. Its one real cost is the register/uniform
// footprint every draw pays even when the material uses none of those features.
// On a weak tier (integrated Intel) that hurts occupancy: with every feature compiled
// in, this program is tens of thousands of instructions and spills registers.
// The USE_CLEARCOAT / USE_SHEEN / USE_TRANSMISSION defines below, and the PBR_* and
// TEXTURE_* gates, compile features out. The application names them
// (ContextDefinition.shaderFeatures, see passes/shaderfeatures.py) or leaves the
// choice to the pass: with "auto" this file is compiled once for each combination
// of parts the scene's materials need, and an opaque shape is drawn with the
// program for its own.
// They default ON, so a standalone compile is complete.

#define MAX_LIGHTS 8
// MAX_SHADOW_LIGHTS is injected at compile time (derived from the driver's real
// GL_MAX_TEXTURE_IMAGE_UNITS); a default keeps standalone compiles valid.
#ifndef MAX_SHADOW_LIGHTS
#define MAX_SHADOW_LIGHTS 4
#endif
#define MAX_CASCADES 4

#ifndef USE_CLEARCOAT
#define USE_CLEARCOAT 1
#endif
#ifndef USE_SHEEN
#define USE_SHEEN 1
#endif
// Whether the program has a discard at all: the alpha test of a MASK material and the unfilled polygon of an X3D FillProperties.
// A program of opaque surfaces has none, so its fragments are tested against the depth buffer before they are shaded.
// The extension lobes (iridescence, anisotropy, retroreflection, diffuse transmission and a volume's
// absorption) and X3D's Phong equation are read from the material's block by uniform-valued branches.
// A program compiled without the part has the factors as constants, which leaves the branches out.
#ifndef USE_EXTENSION_LOBES
#define USE_EXTENSION_LOBES 1
#endif
#ifndef USE_PHONG
#define USE_PHONG 1
#endif
// The diffuse light is read from the vertex stage (_vertexlit_inc.glsl) in place of the light loop and the
// environment's lobes; a program holds the part only where it is named, and a shared draw of several views is lit at the pixel.
#ifndef USE_VERTEX_LIT
#define USE_VERTEX_LIT 0
#endif
#ifdef MULTIVIEW_VIEWS
#undef USE_VERTEX_LIT
#define USE_VERTEX_LIT 0
#endif

#ifndef USE_ALPHA_TEST
#define USE_ALPHA_TEST 1
#endif
// A program without the lightmap part reads no baked light: no draw of it has a lightmap.
#ifndef USE_LIGHTMAP
#define USE_LIGHTMAP 1
#endif
#ifndef USE_CUTOUT_DEPTH
#define USE_CUTOUT_DEPTH 0
#endif
#ifndef USE_TRANSMISSION
#define USE_TRANSMISSION 1
#endif

// Sampler-budget gate: extension material textures (transmission / iridescence
// thickness) occupy units 16+, past the GL 3.3 16-unit minimum. pbrpass sets this
// to 1 only on a GPU that reports enough samplers; 0 (default) compiles them out so
// the program still fits 16 units on min-spec hardware / llvmpipe.
#ifndef PBR_EXT_TEXTURES
#define PBR_EXT_TEXTURES 0
#endif

// Reflections of the scene are read from a unit past the joint palette;
// pbrpass sets this to 1 only where the fragment stage has that many. At 0
// every mirror reflects the environment probe alone.
#ifndef PBR_PLANAR_REFLECTION
#define PBR_PLANAR_REFLECTION 0
#endif

// The G-buffer attachments for the screen-space passes (passes/gbuffer.py), written while the frame needs them.
// 1 reads every slot's shadow map before the light walk; 0 reads a light's where the light reaches the fragment.
#ifndef SHADOW_READS_EAGER
#define SHADOW_READS_EAGER 0
#endif
#ifndef PBR_GBUFFER
#define PBR_GBUFFER 0
#endif

// KHR_materials_volume_scatter's buffer (passes/scatter.py) is read from a
// sampler of its own; pbrpass sets this to 1 where the fragment stage has one
// left. At 0 a scattering material is drawn without its subsurface light.
#ifndef PBR_VOLUME_SCATTER
#define PBR_VOLUME_SCATTER 0
#endif

// A zone's own environment probe is a layer of a cube-map array the scene's
// probe shares (GL 4.0 / ARB_texture_cube_map_array, enabled with the shadow
// cube arrays). At 0 a zone scales the scene's environment and has no probe.
#ifndef PBR_ZONE_PROBES
#define PBR_ZONE_PROBES 0
#endif

// Light/shadow enums, the scene light-uniform block, and encodeObjectId().
#include "_lights_inc.glsl"
// PI / INV_PI + piecewise sRGB transfer functions.
#include "_common_inc.glsl"
// Shared Cook-Torrance BRDF (D_GGX, F_Schlick, Smith visibility) and GGX
// importance sampling -- one definition shared with the IBL precomputes so the
// analytic and image-based paths cannot drift apart.
#include "_brdf_inc.glsl"

in vec3 vNormal;
in vec3 vPosition;
#if USE_VERTEX_LIT
in vec3 vLitOnNormal;        // the diffuse light (radiance / pi) arriving on the normal's side
in vec3 vLitOnOther;         // and on the other side
in vec3 vAmbientFront;       // the environment's irradiance from the normal's side
in vec3 vAmbientBack;
#endif
#include "_viewer_inc.glsl"
in vec2 vSurface;        // where on the water this is, in its own plane
in vec3 vSurfX;          // that plane's axes in eye space
in vec3 vSurfZ;
in vec2 vTexCoord;
in vec2 vTexCoord1;      // second UV set (glTF TEXCOORD_1)
in vec3 vTangent;
in float vTangentW;
in vec4 vColor;
in float vFogDepth;      // X3D FogCoordinate depth, where hasFogDepths
uniform bool hasFogDepths;
in float vModelScale;   // world-space object scale for KHR_materials_volume thickness
in vec3 vLocalPosition;  // the point, its normal and the camera in the shape's own space
in vec3 vLocalNormal;
flat in vec3 vLocalEye;
in vec4 vTexCoord3D;     // a 3D texture's coordinates (s, t, r, q)

uniform bool hasVertexColor;        // glTF COLOR_0 present

// Per-material factors that are constant for a whole frame live in a std140
// uniform block, uploaded once per material and switched with a single buffer
// bind per shape instead of ~20 glUniform calls (per-shape uniform churn
// dominated heavy glTF scenes). The block is an ARRAY of materials so an
// instanced draw can give each instance its own factors (colour/metallic/...)
// while sharing one program and one draw call; the per-instance material index
// selects the element. The non-instanced path uses element 0. The std140 layout
// of one element must match pack_material_block in pbrpass.py (224 bytes / 56 words).
struct Material {
    vec3  baseColorFactor;      float metallicFactor;
    vec3  emissiveFactor;       float roughnessFactor;
    vec3  specularColorFactor;  float occlusionStrength;   // KHR_materials_specular color
    vec3  sheenColorFactor;     float normalScale;         // KHR_materials_sheen color
    vec3  attenuationColor;     float clearcoatNormalScale; // KHR_materials_volume color; clearcoatNormalTexture.scale
    float emissiveStrength;     float specularFactor;      // KHR_materials_emissive_strength / _specular
    float clearcoatFactor;      float clearcoatRoughness;  // KHR_materials_clearcoat
    float sheenRoughnessFactor; float ior;                 // KHR_materials_sheen / _ior
    float thicknessFactor;      float attenuationDistance; // KHR_materials_volume
    bool  unlitMode;                                       // KHR_materials_unlit
    int   materialFlags;   // 64: the vertex colours are baked light; 128: X3D's Phong; 256: volume scatter; 512: specular-glossiness; 1024: unlit as given
    float anisotropyStrengthM; // KHR_materials_anisotropy (fill the pre-mat3 pad slots)
    float dispersionM;         // KHR_materials_dispersion
    vec4  phongM;          // X3D Material under phongMode: x ambientIntensity, y shininess
    vec4  retroScatterM;   // x KHR_materials_retroreflection factor; y, z scatter strength,
                           // anisotropy; w the volume's attenuation distance for scatter
    vec4  multiscatterM;   // KHR_materials_volume_scatter: rgb multiscatter colour
    vec4  iridescence;     // KHR_materials_iridescence: factor, ior, thicknessMin, thicknessMax
    vec4  diffuseTransmissionM; // KHR_materials_diffuse_transmission: rgb colour, a factor
    vec4  anisotropyDirM;       // KHR_materials_anisotropy direction: xy = (cos, sin)
};
// These per-material factors MUST live in the UBO (not loose uniforms) so that an
// INSTANCED draw -- which packs one material per instance and selects by index --
// gives each instance its own value. Loose uniforms are set once per draw, so the
// whole batch shared one value (anisotropy/dispersion/diffuse-transmission test
// GRIDS all rendered with a single material's factor). See pack_material_block.

// Sized to fit the guaranteed 16 KB UBO minimum (73 * 224 B = 16352 B); groups
// with more distinct materials are chunked into several draws (pbrpass.py).
#ifndef MAX_INSTANCE_MATERIALS
#define MAX_INSTANCE_MATERIALS 73
#endif

layout(std140) uniform MaterialBlock {
    Material materials[MAX_INSTANCE_MATERIALS];
};

flat in uint vMaterialIndex;   // the record of the material array this draw reads
// The active material is copied ONCE from the UBO into this global at the top of
// main(), so the ~20 factor reads below hit a register copy rather than repeating
// a (dynamically-indexed) UBO fetch per access -- the latter measurably slowed the
// fragment shader for ordinary (non-instanced) rendering.
Material _M;

// The shader body uses the bare factor names; map each to the fetched material.
#define baseColorFactor      _M.baseColorFactor
#define metallicFactor       _M.metallicFactor
#define emissiveFactor       _M.emissiveFactor
#define roughnessFactor      _M.roughnessFactor
#define specularColorFactor  _M.specularColorFactor
#define occlusionStrength    _M.occlusionStrength
#define sheenColorFactor     _M.sheenColorFactor
#define normalScale          _M.normalScale
#define attenuationColor     _M.attenuationColor
#define clearcoatNormalScale _M.clearcoatNormalScale
#define emissiveStrength     _M.emissiveStrength
#define specularFactor       _M.specularFactor
#define clearcoatFactor      _M.clearcoatFactor
#define clearcoatRoughness   _M.clearcoatRoughness
#define sheenRoughnessFactor _M.sheenRoughnessFactor
#define ior                  _M.ior
#define thicknessFactor      _M.thicknessFactor
#define unlitMode            _M.unlitMode
#define materialFlags        _M.materialFlags
// Flag 64: the vertex colours are light worked out when the world was built
// rather than a tint on the surface.
#define bakedLightMode       ((materialFlags & 64) != 0)
// Flag 128: an X3D Material drawn by X3D's Phong equation, its colours the
// Material's own and its ambientIntensity and shininess in phongM
// (pbrpass.phong_factors).
#if USE_PHONG
#define phongMode            ((materialFlags & 128) != 0)
#else
#define phongMode            false
#endif
// Flag 1024: an unlit material whose colours are display values, as an X3D
// document gives them (pbrpass.DISPLAYED_BIT), drawn as given.
#define displayedMode        ((materialFlags & 1024) != 0)
#define phongAmbientIntensity _M.phongM.x
#define phongShininess       _M.phongM.y
// The slot (slotTexture) a Phong draw's specularTexture is read through where
// the specular colour map's own sampler is not compiled in; -1 for none.
uniform int phongSpecularSlot;
#if USE_EXTENSION_LOBES
#define iridescenceFactor    _M.iridescence.x
#define anisotropyStrength   _M.anisotropyStrengthM
#define diffuseTransmissionFactor  _M.diffuseTransmissionM.a
#define retroreflectionFactor      _M.retroScatterM.x
#define attenuationDistance  _M.attenuationDistance
#else
#define iridescenceFactor    0.0
#define anisotropyStrength   0.0
#define diffuseTransmissionFactor  0.0
#define retroreflectionFactor      0.0
#define attenuationDistance  0.0
#endif
#define iridescenceIor       _M.iridescence.y
#define iridescenceThickMin  _M.iridescence.z
#define iridescenceThickMax  _M.iridescence.w
#define dispersion           _M.dispersionM
#define anisotropyDirection  _M.anisotropyDirM.xy
#define diffuseTransmissionColor   _M.diffuseTransmissionM.rgb
#define scatterStrengthFactor      _M.retroScatterM.y
#define scatterAnisotropy          _M.retroScatterM.z
#define multiscatterColorFactor    _M.multiscatterM.rgb
#define scatterDistanceScale       _M.retroScatterM.w
// Flag 256: the material has a VolumeScatterMaterialExtension (pbrpass.VOLUME_SCATTER_BIT).
#define volumeScatterMode    ((materialFlags & 256) != 0)
// Flag 512: a SpecularGlossinessMaterial (pbrpass.SPECULAR_GLOSSINESS_BIT):
// roughnessFactor holds the glossiness and specularColorFactor the reflectance.
#define specGlossMode        ((materialFlags & 512) != 0)

// Each material channel's texture coordinates, set per draw from the
// appearance's mapping labels and transforms (scenegraph/texturemapping.py).
// channelCodes holds five bits a channel, six channels a word: bits 0-1 the
// coordinate set, bits 2-4 the transform slot (0 for none). uvTransformRows
// holds four 2x3 transforms, two rows each, applied to (s, t, 1).
#define CH_BASE_COLOR                  0
#define CH_METALLIC_ROUGHNESS          1
#define CH_NORMAL                      2
#define CH_OCCLUSION                   3
#define CH_EMISSIVE                    4
#define CH_LIGHTMAP                    5
#define CH_TRANSMISSION                6
#define CH_IRIDESCENCE_THICKNESS       7
#define CH_CLEARCOAT                   8
#define CH_CLEARCOAT_ROUGHNESS         9
#define CH_THICKNESS                   10
#define CH_ANISOTROPY                  11
#define CH_SPECULAR                    12
#define CH_SPECULAR_COLOR              13
#define CH_SHEEN_COLOR                 14
#define CH_SHEEN_ROUGHNESS             15
#define CH_IRIDESCENCE                 16
#define CH_CLEARCOAT_NORMAL            17
#define CH_DIFFUSE_TRANSMISSION_COLOR  18
#define CH_DIFFUSE_TRANSMISSION        19
#define CH_RETROREFLECTION             20
#define CH_SCATTER_STRENGTH            21
#define CH_MULTISCATTER_COLOR          22
uniform int  channelCodes[4];
uniform vec4 uvTransformRows[8];

vec2 uvFor(int channel) {
    int code = (channelCodes[channel / 6] >> (5 * (channel - 6 * (channel / 6)))) & 31;
    vec2 base = ((code & 3) == 1) ? vTexCoord1 : vTexCoord;
    int slot = code >> 2;
    if (slot > 0) {
        vec3 st = vec3(base, 1.0);
        base = vec2(dot(uvTransformRows[2 * slot - 2].xyz, st),
                    dot(uvTransformRows[2 * slot - 1].xyz, st));
    }
    return base;
}

// --- KHR_materials_iridescence (thin-film interference) ---------------------
// Port of the Khronos reference (glTF-Sample-Viewer): a soap-bubble/oil-slick
// Fresnel whose hue shifts with view angle and film thickness. Replaces the base
// F0 by the iridescence factor.
const mat3 XYZ_TO_REC709 = mat3(
     3.2404542, -0.9692660,  0.0556434,
    -1.5371385,  1.8760108, -0.2040259,
    -0.4985314,  0.0415560,  1.0572252);

// Squared, not pow(x, 2.0): a film or base index below the next layer's makes the ratio negative, which
// pow leaves undefined and a GPU answers with NaN.
float irF0FromIor(float t, float i) { float r = (t - i) / (t + i); return r * r; }
vec3  irF0FromIor(vec3 t, float i)  { vec3 r = (t - vec3(i)) / (t + vec3(i)); return r * r; }
vec3  irIorFromF0(vec3 f) { vec3 s = sqrt(f); return (1.0 + s) / (1.0 - s); }
float irSchlick(float f0, float vh) { return f0 + (1.0 - f0) * pow(1.0 - vh, 5.0); }
vec3  irSchlick(vec3 f0, float vh)  { return f0 + (1.0 - f0) * pow(1.0 - vh, 5.0); }

// Per-channel phase shift is a vec3: XYZ_TO_REC709 mixes all three XYZ channels
// into each output, so the shift must be applied per XYZ channel in ONE call, not
// three scalar calls each keeping a single output channel (which drops the cross
// terms whenever the phase differs across R/G/B -- e.g. a coloured iridescent base).
vec3 irSensitivity(float opd, vec3 shift) {
    float phase = 2.0 * PI * opd * 1.0e-9;
    vec3 val = vec3(5.4856e-13, 4.4201e-13, 5.2481e-13);
    vec3 pos = vec3(1.6810e+06, 1.7953e+06, 2.2084e+06);
    vec3 var = vec3(4.3278e+09, 9.3046e+09, 6.6121e+09);
    vec3 xyz = val * sqrt(2.0 * PI * var) * cos(pos * phase + shift) * exp(-var * phase * phase);
    xyz.x += 9.7470e-14 * sqrt(2.0 * PI * 4.5282e+09) * cos(2.2399e+06 * phase + shift.x) * exp(-4.5282e+09 * phase * phase);
    xyz /= 1.0685e-7;
    return XYZ_TO_REC709 * xyz;
}

// Undo a Schlick Fresnel evaluated at cosTheta, recovering F0 (f90 assumed 1).
// Used so an iridescent reflectance (already angular) can be stored as an F0 the
// BRDF's own Schlick then reproduces, rather than double-applying the angle.
vec3 schlickToF0(vec3 f, float cosTheta) {
    float x = clamp(1.0 - cosTheta, 0.0, 1.0);
    float x5 = clamp(pow(x, 5.0), 0.0, 0.9999);
    return (f - vec3(x5)) / (1.0 - x5);
}

vec3 evalIridescence(float outsideIor, float eta2, float cosTheta1, float thickness, vec3 baseF0) {
    float filmIor = mix(outsideIor, eta2, smoothstep(0.0, 0.03, thickness));
    float sinTheta2Sq = pow(outsideIor / filmIor, 2.0) * (1.0 - cosTheta1 * cosTheta1);
    float cosTheta2Sq = 1.0 - sinTheta2Sq;
    if (cosTheta2Sq < 0.0) return vec3(1.0);
    float cosTheta2 = sqrt(cosTheta2Sq);

    float R0 = irF0FromIor(filmIor, outsideIor);
    float R12 = irSchlick(R0, cosTheta1);
    float T121 = 1.0 - R12;
    float phi12 = filmIor < outsideIor ? PI : 0.0;
    float phi21 = PI - phi12;

    vec3 baseIor = irIorFromF0(clamp(baseF0, 0.0, 0.9999));
    vec3 R1 = irF0FromIor(baseIor, filmIor);
    vec3 R23 = irSchlick(R1, cosTheta2);
    vec3 phi23 = vec3(
        baseIor.x < filmIor ? PI : 0.0,
        baseIor.y < filmIor ? PI : 0.0,
        baseIor.z < filmIor ? PI : 0.0);

    float opd = 2.0 * filmIor * thickness * cosTheta2;
    vec3 phi = vec3(phi21) + phi23;

    vec3 R123 = clamp(vec3(R12) * R23, 1e-5, 0.9999);
    vec3 r123 = sqrt(R123);
    vec3 Rs = (T121 * T121) * R23 / (vec3(1.0) - R123);

    vec3 I = vec3(R12) + Rs;
    vec3 Cm = Rs - vec3(T121);
    for (int m = 1; m <= 2; m++) {
        Cm *= r123;
        vec3 Sm = 2.0 * irSensitivity(float(m) * opd, float(m) * phi);
        I += Cm * Sm;
    }
    return max(I, vec3(0.0));
}

// Frame/pass-dependent, kept as plain uniforms (cheap, and driven by the render
// mode rather than the material): opacity and the transmission gate.
uniform float alphaValue;          // 1 - transparency (blend/transmission adjusts)
uniform int alphaMode;             // 0=OPAQUE 1=MASK 2=BLEND
uniform float alphaCutoff;         // the appearance's, for MASK
// When true (bloom pass), emit LINEAR HDR: the tone map + sRGB encode move to the
// bloom composite, so >1 emissive survives to bloom. Default false = tone-map here.
uniform bool hdrOutput;
// Where above 0, a material whose emissive colour times its strength reaches this in a channel shows no
// glow: a probe grid's capture with lights.emissive on, whose lights (passes/glowlights.py) light the
// surroundings of that shape directly. 0 draws every glow.
uniform float glowCutoff;
// A VRML97 or X3D document (OpenGLContext.passes.tonemapping): a Material and
// an unlit appearance take the exposure and the tone curve, as X_ITE draws
// them, and are lit in sRGB unless colorSpace is linear (DisplayBlock).
#include "_tonemap_inc.glsl"
// The shading (OpenGLContext.passes.shading): flat lights each face with its
// own normal; Gouraud lights a document's Material without its textures and
// multiplies the result by its main texture (19775-1, 17.2.2.7).
uniform bool flatShading;
// The debug views are compiled in while one is asked for (PBR_DEBUG_VIEWS 1): the program of a frame drawn as the scene is has
// no code for them.
#ifndef PBR_DEBUG_VIEWS
#define PBR_DEBUG_VIEWS 1
#endif
#if PBR_DEBUG_VIEWS
uniform int debugView;            // 0 draws the scene; else the index of renderoptions.DEBUG_VIEWS
#else
const int debugView = 0;
#endif
uniform bool gouraudShading;

// KHR_materials_transmission backdrop. The backdrop is the opaque scene captured
// to a mipmapped colour texture; transmissive fragments sample it at the refracted
// screen position (roughness selects the mip -> frosted glass).
uniform float transmissionFactor;
uniform bool  hasTransmissionBackdrop;
uniform sampler2D transmissionTexture; // opaque backdrop (mipmapped)
uniform float transmissionMaxLod;      // highest mip level of the backdrop
// The depth of the transmissive shapes' back faces (passes/transmission.py), read
// through the lightmap's sampler by a glass draw that samples no lightmap.
uniform bool  hasTransmissionDepth;

#if PBR_PLANAR_REFLECTION
// The scene mirrored in this surface's plane: a tile of the reflection atlas,
// drawn in linear HDR with alpha 1 wherever there was something to mirror
// (passes/reflection.py). A fragment finds its texel by projecting its own
// world position through the matrix the tile was drawn with.
uniform bool hasPlanarReflection;
uniform sampler2D planarReflection;
uniform mat4 planarMatrix;       // world to the mirrored camera's clip space, uncropped
uniform vec4 planarTile;         // that camera's NDC to the atlas: xy scale, zw offset
uniform vec4 planarBounds;       // the tile in atlas coordinates, half a texel in
uniform vec3 planarNormal;       // the mirror's plane normal, world space
uniform float planarDistortion;  // widths of the mirror's view per unit of normal tilt
uniform float planarLevels;      // blurred mip levels a rough mirror may read
uniform bool planarReplace;      // show the reflection in place of the shading
uniform float planarReflectance; // the share of the light the mirror reflects
// reflection.ROUGHEST: the roughness that reads the most blurred level.
const float PLANAR_ROUGHEST = 0.6;

// A mirror that is drawn no view of the scene reflects the probe of its surroundings it carries
// (passes/mirrorprobe.py): the surroundings captured from one point of its plane, as a
// latitude-longitude picture of linear radiance without the camera's exposure. The picture is
// bound to the sampler above in place of the atlas, which a mirror with a probe does not read, so
// a probe takes no sampler of its own. A fragment reads it where its reflected ray leaves the box
// about the capture point (mirrorprobe.box_direction), so a stretch of river longer than a street
// shows each bank where it stands and not as if the whole of the stretch were at the point.
uniform bool hasMirrorProbe;
uniform vec3 mirrorProbeCentre;       // world
uniform vec3 mirrorProbeExtent;       // half the box, world; zero reads the picture by direction alone
uniform float mirrorProbeReflectance; // the share of the light the mirror reflects
uniform float mirrorProbeLevels;      // blurred mip levels a rough mirror may read
#endif



// Which of the material's maps this draw samples, a bit each: the map is
// there and its image has loaded. The core bits are the ones uvFor numbers.
uniform int materialTextures;
#define hasBaseColor ((materialTextures & 1) != 0)
#define hasMetallicRoughness ((materialTextures & 2) != 0)
#define hasNormal ((materialTextures & 4) != 0)
#define hasOcclusion ((materialTextures & 8) != 0)
#define hasEmissive ((materialTextures & 16) != 0)
#if USE_LIGHTMAP
#define hasLightmap ((materialTextures & 32) != 0)
#else
#define hasLightmap false
#endif
// Bit 23, after the maps' (pbrpass.LIGHTMAP_DIRECTIONAL_BIT): the lightmap is a directional one.
#define lightmapDirectional ((materialTextures & 8388608) != 0)
#define hasTransmissionMap ((materialTextures & 64) != 0)
#define hasIridescenceThicknessMap ((materialTextures & 128) != 0)
#define hasClearcoatMap ((materialTextures & 256) != 0)
#define hasClearcoatRoughnessMap ((materialTextures & 512) != 0)
#define hasThicknessMap ((materialTextures & 1024) != 0)
#define hasAnisotropyMap ((materialTextures & 2048) != 0)
#define hasSpecularMap ((materialTextures & 4096) != 0)
#define hasSpecularColorMap ((materialTextures & 8192) != 0)
#define hasSheenColorMap ((materialTextures & 16384) != 0)
#define hasSheenRoughnessMap ((materialTextures & 32768) != 0)
#define hasIridescenceMap ((materialTextures & 65536) != 0)
#define hasClearcoatNormalMap ((materialTextures & 131072) != 0)
#define hasDiffuseTransmissionColorMap ((materialTextures & 262144) != 0)
#define hasDiffuseTransmissionMap ((materialTextures & 524288) != 0)
// Maps read through another's sampler (pbrpass.PBR_SHARED_CHANNELS).
#define hasRetroreflectionMap ((materialTextures & 1048576) != 0)
#define hasScatterStrengthMap ((materialTextures & 2097152) != 0)
#define hasMultiscatterColorMap ((materialTextures & 4194304) != 0)

#if PBR_EXT_TEXTURES
// KHR extension material textures (only compiled in when the sampler budget fits).
uniform sampler2D transmissionMap; // .r scales transmissionFactor
uniform sampler2D iridescenceThicknessMap; // .g -> thickness min..max
uniform sampler2D thicknessMap; // .g scales volume thickness
uniform sampler2D clearcoatMap; // .r scales clearcoatFactor
uniform sampler2D clearcoatRoughnessMap; // .g scales clearcoatRoughness
uniform sampler2D anisotropyMap; // .rg direction, .b strength
uniform sampler2D specularMap; // .a scales specularFactor
uniform sampler2D specularColorMap; // .rgb tints specularColor (sRGB)
uniform sampler2D sheenColorMap; // .rgb sheen colour (sRGB)
uniform sampler2D sheenRoughnessMap; // .a sheen roughness
uniform sampler2D iridescenceMap; // .r scales iridescence factor
uniform sampler2D clearcoatNormalMap; // tangent-space coat normal
uniform sampler2D diffuseTransmissionColorMap; // .rgb transmitted colour (sRGB)
uniform sampler2D diffuseTransmissionMap; // .a scales transmission factor
#define retroreflectionMap iridescenceMap      // .r scales the retroreflection factor
#define scatterStrengthMap anisotropyMap       // .a scales the scatter strength
#define multiscatterColorMap clearcoatNormalMap  // .rgb tints the multiscatter colour (sRGB)
#endif
uniform mat4  projectionMatrix;        // shared with the vertex stage

// KHR_materials_volume_scatter (passes/scatter.py). Drawing the scatter buffer,
// a fragment writes the light its diffuse transmission takes in and its
// distance in front of the eye; drawing the scene, a scattering fragment adds
// that buffer's light around it, weighted by the Burley diffusion profile.
uniform bool scatterPass;
#if PBR_VOLUME_SCATTER
uniform bool hasScatterBuffer;
uniform sampler2D scatterBuffer;
uniform vec3 scatterSamples[55];   // angle, radius, 1/pdf (scatter.scatter_samples)
uniform float scatterMinRadius;

vec3 scatterViewPosition(vec2 uv, float distance) {
    // The view-space point at texture position uv and distance in front of
    // the eye, through the projection the buffer was drawn with.
    vec2 ndc = uv * 2.0 - 1.0;
    float z = -distance;
    float w = projectionMatrix[2][3] * z + projectionMatrix[3][3];
    return vec3((ndc.x * w - projectionMatrix[2][0] * z - projectionMatrix[3][0]) / projectionMatrix[0][0],
                (ndc.y * w - projectionMatrix[2][1] * z - projectionMatrix[3][1]) / projectionMatrix[1][1],
                z);
}
vec3 burleySetup(vec3 radius) {
    vec3 a = vec3(1.0) - 0.8;
    vec3 s = 1.9 - vec3(1.0) + 3.5 * (a * a);
    return 0.25 * INV_PI * radius / s;
}
vec3 burleyEval(vec3 d, float r) {
    vec3 third = exp(-r / (3.0 * d));
    return (third * third * third + third) / (4.0 * d);
}
vec3 subsurfaceLight(vec3 multiscatter, vec3 diffuseColor) {
    vec3 scatterDistance = scatterDistanceScale * multiscatter;
    float maxColor = max(max(scatterDistance.r, scatterDistance.g), scatterDistance.b);
    vec4 clip = projectionMatrix * vec4(vPosition, 1.0);
    vec2 uv = clip.xy / clip.w * 0.5 + 0.5;
    vec2 texel = 1.0 / vec2(textureSize(scatterBuffer, 0));
    vec4 center = textureLod(scatterBuffer, uv, 0.0);
    if (center.a <= 0.0) return vec3(0.0);
    vec3 here = scatterViewPosition(uv, center.a);
    // The offset is a texel in clip space, half a texel in the buffer, as
    // X_ITE measures it.
    float metresPerPixel = distance(here, scatterViewPosition(uv + vec2(0.5 * texel.x, 0.0), center.a));
    float reach = maxColor / max(metresPerPixel, 1e-8);
    if (reach <= 1.0) return center.rgb * diffuseColor;
    vec3 d = burleySetup(max(vec3(scatterMinRadius), scatterDistance / maxColor) * maxColor);
    vec3 totalWeight = vec3(0.0);
    vec3 total = vec3(0.0);
    for (int i = 0; i < 55; i++) {
        vec3 sample_ = scatterSamples[i];
        float r = sample_.y * reach * texel.x;
        vec2 at = uv + vec2(cos(sample_.x), sin(sample_.x)) * r;
        vec4 found = textureLod(scatterBuffer, at, 0.0);
        if (found.a <= 0.0) continue;
        vec3 weight = burleyEval(d, distance(scatterViewPosition(at, found.a), here)) * sample_.z;
        totalWeight += weight;
        total += weight * found.rgb;
    }
    return total / max(totalWeight, vec3(1e-4)) * diffuseColor;
}
#endif
// The share of light scattered once rather than many times, for a
// multiscatter colour (KHR_materials_volume_scatter).
vec3 multiToSingleScatter(vec3 multiscatter) {
    vec3 s = 4.09712 + 4.20863 * multiscatter
           - sqrt(9.59217 + (41.6808 + 17.7126 * multiscatter) * multiscatter);
    return 1.0 - s * s;
}

// PBR texture maps
uniform sampler2D baseColorTexture;
uniform sampler2D metallicRoughnessTexture;
uniform sampler2D normalTexture;
uniform sampler2D occlusionTexture;
uniform sampler2D emissiveTexture;
// Baked static irradiance (the BSP/Quake lightmap workflow): the map compiler
// solved the static lights offline into a texture on a second UV set. Treated as
// an extra ambient irradiance source, so normal mapping, IBL reflection and
// dynamic lights still apply on top of it.
uniform sampler2D lightmapTexture;
uniform float lightmapStrength;              // exposure of the baked levels

#if USE_TRANSMISSION
// The eye-space point at view position uv (0 to 1) whose window depth is depth,
// through the projection the frame is drawn with (transmission.eye_point_from_depth).
vec3 eyePointAtDepth(vec2 uv, float depth) {
    vec2 ndc = uv * 2.0 - 1.0;
    float zn = depth * 2.0 - 1.0;
    float z = (projectionMatrix[3][2] - zn * projectionMatrix[3][3])
            / (zn * projectionMatrix[2][3] - projectionMatrix[2][2]);
    float w = projectionMatrix[2][3] * z + projectionMatrix[3][3];
    return vec3((ndc.x * w - projectionMatrix[2][0] * z - projectionMatrix[3][0]) / projectionMatrix[0][0],
                (ndc.y * w - projectionMatrix[2][1] * z - projectionMatrix[3][1]) / projectionMatrix[1][1],
                z);
}
// KHR_materials_volume thickness as drawn: the declared thickness, or the distance
// to the nearest back face behind this fragment where that is less
// (transmission.measured_thickness). A pixel where no back face was recorded, a
// recorded face nearer than the fragment and a back-facing fragment keep it.
float measuredThickness(float declared) {
    if (!gl_FrontFacing) return declared;
    vec4 clip = projectionMatrix * vec4(vPosition, 1.0);
    vec2 uv = clip.xy / clip.w * 0.5 + 0.5;
    float depth = textureLod(lightmapTexture, uv, 0.0).r;
    if (depth >= 1.0) return declared;
    vec3 back = eyePointAtDepth(uv, depth);
    if (back.z >= vPosition.z) return declared;
    return min(declared, distance(back, vPosition));
}
#endif
#include "_lightmap_directional_inc.glsl"

// The same baked solution, sampled for an object that has no lightmap because
// it was not there when the world was built -- a character, a pickup, a door.
// The pass looks the object's own position up in a grid of samples and hands
// the result down as these three, so what arrives here is already the light at
// this object: an ambient term from every direction and a directional one from
// lightGridDirection (world space, pointing towards the light).
// See OpenGLContext.scenegraph.lightgrid.
uniform bool hasLightGrid;
uniform vec3 lightGridAmbient;
uniform vec3 lightGridDirectional;
uniform vec3 lightGridDirection;

// Environment / image-based lighting. iblMode: 0=off (flat ambient), 1=analytic
// (procedural env + analytic split-sum BRDF), 2=full (prefiltered probe + LUT).
// The probe cubes are world-oriented, sampled via eyeToWorld (declared below).
// A draw outside a scoped EnvironmentLight's group has its lightsOff bit
// ENVIRONMENT_SCOPE_BIT set (zonepass.ENVIRONMENT_SCOPE_BIT) and is drawn off.
uniform int iblModeSet;
#define ENVIRONMENT_SCOPE_BIT 24
#define iblMode (((lightsOff >> ENVIRONMENT_SCOPE_BIT) & 1) != 0 ? 0 : iblModeSet)
uniform float iblIntensity;
// Scales what the built-in studio environment gives a non-metal: its diffuse
// light and its reflection. A metal reflects the studio at full strength.
// 1.0 where the scene supplies its own environment, which lights at its own
// strength.
uniform float iblFill;
// The turn from a world direction to the direction the scene's environment is
// read in: the inverse of the rotation of the background that supplies it.
// Identity where the environment is a light's, which turns itself; the program
// is given the identity when it is compiled (GLSL ES has no uniform initialisers).
uniform mat4 envTurn;
#if PBR_ZONE_PROBES
// Layer 0 is the scene's environment; a zone with a probe of its own has
// another layer, named by its zoneLight.z. Zone probes are captured in world
// directions and are not turned.
uniform samplerCubeArray irradianceMap;   // diffuse irradiance (full)
uniform samplerCubeArray prefilterMap;    // roughness-mip prefiltered specular (full)
vec3 probeIrradiance(vec3 d, float layer) {
    if (layer < 0.5) d = mat3(envTurn) * d;
    return texture(irradianceMap, vec4(d, layer)).rgb;
}
vec3 probeRadiance(vec3 d, float lod, float layer) {
    if (layer < 0.5) d = mat3(envTurn) * d;
    return textureLod(prefilterMap, vec4(d, layer), lod).rgb;
}
#else
uniform samplerCube irradianceMap;   // diffuse irradiance (full)
uniform samplerCube prefilterMap;    // roughness-mip prefiltered specular (full)
vec3 probeIrradiance(vec3 d, float layer) { return texture(irradianceMap, mat3(envTurn) * d).rgb; }
vec3 probeRadiance(vec3 d, float lod, float layer) {
    return textureLod(prefilterMap, mat3(envTurn) * d, lod).rgb;
}
#endif
uniform sampler2D brdfLUT;           // split-sum (scale, bias) integration (full)
uniform float prefilterMaxLod;       // highest mip level of prefilterMap

// The zones this draw reaches; see _zone_inc.glsl.
#include "_zone_inc.glsl"
// Octahedral coding of a unit vector: the G-buffer's normal and a probe grid's visibility tiles.
#include "_octahedral_inc.glsl"
// A light-probe grid's irradiance, where the program has one; see _probegrid_inc.glsl.
#include "_probegrid_inc.glsl"

uniform mat4 eyeToWorld;

// A 2D texture a draw reads through a sampler its material leaves free
// (pbrpass.draw_slots): 0 the base colour map's, 1 to 3 extension maps',
// 4 the lightmap's, 5 the metallic/roughness map's, 6 the split-sum table's,
// pointed at another unit for a Phong draw, which reads no table, and 7 to 9
// the normal, occlusion and emissive maps'.
vec4 slotTexture(int slot, vec2 uv) {
    if (slot == 0) return texture(baseColorTexture, uv);
#if PBR_EXT_TEXTURES
    if (slot == 1) return texture(transmissionMap, uv);
    if (slot == 2) return texture(iridescenceThicknessMap, uv);
    if (slot == 3) return texture(clearcoatMap, uv);
#endif
    if (slot == 4) return texture(lightmapTexture, uv);
    if (slot == 5) return texture(metallicRoughnessTexture, uv);
    if (slot == 6) return texture(brdfLUT, uv);
    if (slot == 7) return texture(normalTexture, uv);
    if (slot == 8) return texture(occlusionTexture, uv);
    if (slot == 9) return texture(emissiveTexture, uv);
    return vec4(1.0);
}
// A texture layer's 2D texture (_layers_inc.glsl), on the sampler of its slot
vec4 layerTexture2D(int slot, vec2 uv) { return slotTexture(slot, uv); }
#include "_texgen_inc.glsl"
#include "_layers_inc.glsl"

uniform float cameraExposure;     // camera exposure multiplier (default 1.0): the light meter's times the display's

// The mirrored scene at this fragment, with alpha 0 where there was nothing
// to mirror or the fragment falls outside the tile. The lookup is pushed by
// how far ``N`` tilts from the mirror's plane -- water's ripple and swell, a
// mirror's normal map -- which is what breaks a reflection up, and read from
// a blurred level for a rough surface.
vec4 planarSample(vec3 N, float rough) {
#if PBR_PLANAR_REFLECTION
    if (!hasPlanarReflection) { return vec4(0.0); }
    vec4 clip = planarMatrix * (eyeToWorld * vec4(vPosition, 1.0));
    if (clip.w <= 0.0) { return vec4(0.0); }
    vec2 uv = (clip.xy / clip.w) * planarTile.xy + planarTile.zw;
    if (any(lessThan(uv, planarBounds.xy)) || any(greaterThan(uv, planarBounds.zw))) {
        return vec4(0.0);
    }
    vec3 level = normalize(transpose(mat3(eyeToWorld)) * planarNormal);
    if (dot(level, N) < 0.0) { level = -level; }
    uv = clamp(uv + (N - level).xy * planarDistortion * 2.0 * planarTile.xy,
               planarBounds.xy, planarBounds.zw);
    float lod = planarLevels * clamp(rough / PLANAR_ROUGHEST, 0.0, 1.0);
    return textureLod(planarReflection, uv, lod);
#else
    return vec4(0.0);
#endif
}

#if PBR_PLANAR_REFLECTION
vec3 mirrorProbeRadiance(vec3 N, float rough) {
    vec3 V = normalize(toViewer(vPosition));
    vec3 P = (eyeToWorld * vec4(vPosition, 1.0)).xyz;
    vec3 R = normalize(mat3(eyeToWorld) * reflect(-V, N));
    vec3 d = R;
    if (all(greaterThan(mirrorProbeExtent, vec3(0.0)))
        && all(lessThanEqual(abs(P - mirrorProbeCentre), mirrorProbeExtent))) {
        // where the ray leaves the box: along each axis the far slab's distance, the nearest of the three
        vec3 safe = vec3(abs(R.x) < 1e-6 ? 1e-6 : R.x, abs(R.y) < 1e-6 ? 1e-6 : R.y, abs(R.z) < 1e-6 ? 1e-6 : R.z);
        vec3 toHigh = (mirrorProbeCentre + mirrorProbeExtent - P) / safe;
        vec3 toLow = (mirrorProbeCentre - mirrorProbeExtent - P) / safe;
        vec3 leaves = max(toHigh, toLow);
        d = P + R * min(min(leaves.x, leaves.y), leaves.z) - mirrorProbeCentre;
    }
    // mirrorprobe.equirect: row 0 is up, column 0 is longitude -pi, longitude atan(z, x)
    vec3 u = normalize(d);
    float ahead = (abs(u.x) < 1e-7 && abs(u.z) < 1e-7) ? 1e-7 : u.x;   // atan is undefined at the poles
    vec2 at = vec2(atan(u.z, ahead) * 0.15915494 + 0.5, acos(clamp(u.y, -1.0, 1.0)) * 0.31830989);
    float lod = mirrorProbeLevels * clamp(rough / PLANAR_ROUGHEST, 0.0, 1.0);
    return textureLod(planarReflection, at, lod).rgb;
}
#endif

// The environment a surface reflects. A mirror reflects the mirrored scene
// where there was something to mirror and ``probe`` -- the sky -- where there
// was not, less what it does not reflect; any other surface, the probe.
vec3 planarReflected(vec3 probe, vec3 N, float rough) {
#if PBR_PLANAR_REFLECTION
    // The probe of the surroundings in place of the sky, for a mirror drawn no live view
    if (hasMirrorProbe) { return mirrorProbeReflectance * mirrorProbeRadiance(N, rough); }
    if (!hasPlanarReflection) { return probe; }
    vec4 mirrored = planarSample(N, rough);
    // The atlas holds colour already multiplied by the camera's exposure,
    // which the term this replaces has yet to be.
    return planarReflectance * mix(probe, mirrored.rgb / max(cameraExposure, 1e-6), mirrored.a);
#else
    return probe;
#endif
}

// The specular light a surface reflects, where ``surroundings`` is what it reflects of the environment,
// a lightmap and the grids, and ``weight`` its split-sum reflectance. A mirror drawn with a probe reflects
// the probe; one with a picture of the scene reflects the picture, and ``surroundings`` where the picture
// has nothing; any other surface, ``surroundings``.
vec3 mirrorReflected(vec3 surroundings, vec3 weight, vec3 N, float rough) {
#if PBR_PLANAR_REFLECTION
    if (hasMirrorProbe) { return mirrorProbeReflectance * mirrorProbeRadiance(N, rough) * weight; }
    if (!hasPlanarReflection) { return surroundings; }
    vec4 mirrored = planarSample(N, rough);
    // The atlas holds colour already multiplied by the camera's exposure, which this term has yet to be.
    return planarReflectance * mix(surroundings, mirrored.rgb / max(cameraExposure, 1e-6) * weight, mirrored.a);
#else
    return surroundings;
#endif
}

// Fog: aerial perspective over terrain (mode 1, fogColor in linear light), or
// a Fog node's curve (modes 2 and 3, fogColor as displayed). fogMode 0 is no
// fog. See OpenGLContext/scenegraph/fog.py for the modes.
#include "_x3d_fog_inc.glsl"

uniform uint objectId;
uniform bool instancingEnabled;   // take the id from the per-instance varying
flat in uint vObjectId;
layout(location = 0) out vec4 fragColor;
layout(location = 1) out vec4 fragObjectId;
#if PBR_GBUFFER
// The surface the pixel shows, for the screen-space passes that follow the lit pass
// (passes/gbuffer.py). The attachments are written for an opaque draw of this program
// and masked for every other draw.
layout(location = 2) out vec4 gNormal;           // rg: the view-space shading normal, octahedral
layout(location = 3) out vec4 gSurface;          // r: roughness, g: metallic, b: surface class / 255, a: base colour luminance
layout(location = 4) out vec4 gAmbientDiffuse;   // rgb: the image-based diffuse light, before screen-space occlusion; a: that over the part from in front
layout(location = 5) out vec4 gAmbientSpecular;  // rgb: the image-based specular light, before screen-space occlusion
layout(location = 6) out vec4 gSpecularWeight;   // rgb: what the specular lobe multiplies incoming radiance by (F0 * A + F90 * B)
layout(location = 7) out vec4 gMotion;           // rg: the point's motion since the frame before, in normalised device coordinates
in vec4 vMotionNow;
in vec4 vMotionBefore;

// Set where the attachments are written; main() clears them for a fragment that took another path. A clear at the top of
// shadeFragment() would hold six vec4 in registers through the whole program.
#include "_screen_constants_inc.glsl"
bool gbufferWritten = false;

vec4 motionOfFragment() {
    if (vMotionBefore.w > 1e-4 && vMotionNow.w > 1e-4) {
        return vec4(vMotionNow.xy / vMotionNow.w - vMotionBefore.xy / vMotionBefore.w, 0.0, 1.0);
    }
    return vec4(0.0);
}

// What gAmbientDiffuse holds of the image-based light `front`, which arrives in front of the surface, and `total`, that and
// the light from behind it.  The light from behind is held to MOST_BEHIND times the light in front, and the alpha says by
// how much the light in front stands for both.
vec4 ambientDiffuseOf(vec3 front, vec3 total) {
    const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
    float frontLevel = dot(front, LUMA);
    float behindLevel = max(dot(total - front, LUMA), 0.0);
    float behindShare = frontLevel > 1e-8 ? min(behindLevel / frontLevel, MOST_BEHIND) : 0.0;
    vec3 behind = behindLevel > 0.0 ? (total - front) * (behindShare * frontLevel / behindLevel) : vec3(0.0);
    return vec4((front + behind) * cameraExposure, 1.0 + behindShare);
}
#endif

// The selection id for this fragment: per-instance when instancing, else the
// per-draw uniform.
uint effectiveObjectId() {
    return instancingEnabled ? vObjectId : objectId;
}

// Shadow-map uniforms, samplers and sampling functions, shared with
// vertex_color.frag (spot/CSM packed into one depth array; point into a cube-array or
// per-slot cubes). Needs the enums (above), the vPosition/vNormal varyings and
// eyeToWorld, all declared before this point.
#include "_shadow_inc.glsl"
// X3D's Phong terms per light, for phongMode
#include "_phong_inc.glsl"
// X3D's texture projectors, switched off per draw by _phong_inc's lightsOff
#include "_projectors_inc.glsl"

// Whether this draw is lit in linear light (colorSpace, _tonemap_inc.glsl):
// set at the top of main(). A draw lit in sRGB uses its texels as they are
// and writes its result unencoded, as X_ITE's SRGB colour space does.
bool drawLinear = true;

// A colour texel as this draw lights with it ("decode this texel").
vec3 toLinear(vec3 c) { return drawLinear ? sRGBToLinear(c) : c; }

#include "_envsky_inc.glsl"

// The environment's diffuse irradiance arriving from direction `d` (world
// space), as the mode and the zones this fragment is in make it. Scaled by
// iblIntensity except where there is no environment and the flat
// sceneAmbient stands in.
vec3 envIrradiance(vec3 d) {
    if (iblMode == 2) {
        vec3 c = probeIrradiance(d, 0.0) * zoneScene * iblFill;
#if PBR_ZONE_PROBES && USE_ZONE_OWN_PROBES
        // The loop ends on the bits that are left, which the compiler cannot count, so it is one copy of the read and not one for each layer.
        for (int bits = zoneOwnBits, i = 0; bits != 0; bits >>= 1, ++i) {
            if ((bits & 1) != 0) c += probeIrradiance(d, zoneLight[i].z) * zoneShare[i];
        }
#endif
        return c * iblIntensity;
    }
    if (iblMode == 1) {
        // The probe's irradiance map holds E/PI (ibl_irradiance.frag), which for
        // a smooth sky is the radiance itself, so the radiance stands in for it
        // directly and the two paths light a surface alike.
        return envColor(d) * iblIntensity * zoneAll * iblFill;
    }
    return sceneAmbient * zoneAll;
}

// The environment's radiance arriving from direction `d`, prefiltered for a
// surface of perceptual roughness `rough`. With the environment off there is
// nothing to reflect, and the flat ambient stands in for the few lobes (sheen)
// that ask regardless.
vec3 envRadiance(vec3 d, float rough) {
    if (iblMode == 2) {
        float lod = rough * prefilterMaxLod;
        vec3 c = probeRadiance(d, lod, 0.0) * zoneScene;
#if PBR_ZONE_PROBES && USE_ZONE_OWN_PROBES
        vec3 here = (eyeToWorld * vec4(vPosition, 1.0)).xyz;
        for (int bits = zoneOwnBits, i = 0; bits != 0; bits >>= 1, ++i) {
            if ((bits & 1) != 0) c += probeRadiance(zoneParallax(i, here, d), lod, zoneLight[i].z) * zoneShare[i];
        }
#endif
        return c * iblIntensity;
    }
    if (iblMode == 1) {
        // Fade the reflection toward the average sky tone for rough surfaces.
        return mix(envColor(d), vec3(0.5, 0.52, 0.55), rough * 0.8)
             * iblIntensity * zoneAll;
    }
    return sceneAmbient * zoneAll;
}

// Karis' analytic environment-BRDF approximation (Siggraph 2014 mobile course):
// the split-sum (scale, bias) without a precomputed LUT. Used by the analytic
// ambient path so its specular has the right energy/roughness response instead
// of bare Fresnel (which omits the geometry/visibility integral).
vec2 envBRDFApprox(float NdotV, float rough) {
    const vec4 c0 = vec4(-1.0, -0.0275, -0.572, 0.022);
    const vec4 c1 = vec4( 1.0,  0.0425,  1.04, -0.04);
    vec4 r = rough * c0 + c1;
    float a004 = min(r.x * r.x, exp2(-9.28 * NdotV)) * r.x + r.y;
    return vec2(-1.04, 1.04) * a004 + r.zw;
}

// The share of the fog colour this fragment takes, by its distance from its
// viewer. The aerial-perspective curve (mode 1) is applied to linear light,
// X3D's two curves (modes 2 and 3) to the colour as it is displayed, where
// X3D's fog equation is written: finished() and the Phong and unlit branches
// apply it at those two points.
float fogShare() {
    // A FogCoordinate's depth is the share of the fog colour itself, in
    // place of the one the distance gives (X_ITE's reading).
    if (hasFogDepths && fogMode > 0 && fogDensity > 0.0)
        return clamp(vFogDepth, 0.0, 1.0);
    return x3dFogShare(length(toViewer(vPosition)));
}

#include "_untoned_inc.glsl"

// A texel of the transmission backdrop as light before cameraExposure, which the
// lit colour is multiplied by: a frame drawn as linear HDR for the bloom composite
// holds the exposed light, a frame drawn for the display holds it through the tone
// curve and encoded, which untoned() takes back out.
vec3 backdropLight(vec3 c) {
    return (hdrOutput ? c : untoned(c)) / max(cameraExposure, 1e-6);
}

// A colour as it is displayed, as it is written out: itself, or its
// untoned() value for bloom.
vec3 shown(vec3 color) {
    return hdrOutput ? untoned(color) : color;
}

// A colour this draw lit, times exposure where `toned`, as it is written out:
// through the tone curve where `toned`, encoded to sRGB where the draw is lit
// in linear light, and fogged. The engine's aerial fog (mode 1) applies to
// the lit colour; X3D's curves (modes 2 and 3) to the colour as it is
// displayed, which for a draw lit in sRGB is the lit colour before the curve,
// as X_ITE applies them. Correct only with GL_FRAMEBUFFER_SRGB disabled,
// which the pass sets.
vec3 finished(vec3 color, bool toned) {
    bool fogFirst = fogMode == 1 || (fogMode > 1 && !drawLinear);
    bool fogLast = fogMode > 1 && drawLinear;
    float fog = (fogFirst || fogLast) ? fogShare() : 0.0;
    if (fogFirst) {
        color = mix(color, fogColor, fog);
    }
    if (hdrOutput && toned && drawLinear == frameLinear() && fogMode <= 1) {
        return color;              // bloom: the composite tone-maps and encodes
    }
    if (toned) {
        color = toneCurve(color);
    }
    color = drawLinear ? linearToSRGB(color) : clamp(color, 0.0, 1.0);
    if (fogLast) {
        color = mix(color, fogColor, fog);
    }
    return shown(color);
}

// Linear HDR colour, times exposure, as it is written out (finished).
vec3 displayed(vec3 color) {
    return finished(color, true);
}

// A colour X3D gives as it is displayed (a Phong or unlit surface), as it is
// written out: in a document, times exposure and through the tone curve as
// X_ITE draws one (documentDisplay); elsewhere as it is.
vec3 displayedX3D(vec3 color) {
    return finished(documentDisplay ? color * cameraExposure : color, documentDisplay);
}

// `N` turned by the material's tangent-space normal map, where it has one
// and the mesh has tangents
vec3 normalMapped(vec3 N) {
    if (!hasNormal || length(vTangent) == 0.0) {
        return N;
    }
    vec3 T = normalize(vTangent - N * dot(N, vTangent));
    vec3 B = cross(N, T) * (vTangentW == 0.0 ? 1.0 : vTangentW);
    vec3 nTex = texture(normalTexture, uvFor(CH_NORMAL)).xyz * 2.0 - 1.0;
    nTex.xy *= normalScale;
    return normalize(mat3(T, B, N) * nTex);
}

// The share of light the occlusion map lets reach the fragment; 1 without one
float occlusionShare() {
    if (!hasOcclusion) {
        return 1.0;
    }
    float o = texture(occlusionTexture, uvFor(CH_OCCLUSION)).r;
    return 1.0 + occlusionStrength * (o - 1.0);
}

#include "_fill_inc.glsl"

// The face's own normal, from the eye-space position's derivatives; set at
// the top of main(), where the control flow is uniform, for a flat-shaded draw.
vec3 faceNormal = vec3(0.0, 0.0, 1.0);

// The surface normal on the side being drawn: the interpolated normal, or
// with flatShading the face's own
vec3 facingNormal() {
    if (flatShading) return faceNormal;
    vec3 N = normalize(vNormal);
    return gl_FrontFacing ? N : -N;
}

#include "_oit_inc.glsl"

// The colour debugView draws in place of the lit one. A term of the lighting sum goes through the
// tone curve with the camera's exposure, as the sum does, so the terms compare with the frame; an input
// is drawn as the number it is (a world normal as its components halved and shifted by a half).
// `unshadowed` is the share of the light facing the surface that its shadows let through, -1 where none faces it.
vec3 debugColor(vec3 lit, vec3 albedo, vec3 Nw, float roughness, float metallic, float ao, float unshadowed,
                vec3 directDiffuse, vec3 directSpecular, vec3 ambientDiffuse, vec3 ambientSpecular) {
    vec3 data;
    if (debugView == 1) return finished(albedo, false);
    else if (debugView == 2) data = Nw * 0.5 + 0.5;
    else if (debugView == 3) data = vec3(roughness);
    else if (debugView == 4) data = vec3(metallic);
    else if (debugView == 5) data = vec3(ao);
    else if (debugView == 6) data = unshadowed < 0.0 ? vec3(0.0, 0.0, 0.4) : vec3(unshadowed);
    else if (debugView == 7) return displayed(directDiffuse * cameraExposure);
    else if (debugView == 8) return displayed(directSpecular * cameraExposure);
    else if (debugView == 9) return displayed(ambientDiffuse * cameraExposure);
    else if (debugView == 10) return displayed(ambientSpecular * cameraExposure);
    else return displayed(lit);
    return finished(toLinear(data), false);
}

void shadeFragment() {
    if (flatShading) faceNormal = normalize(cross(dFdx(vPosition), dFdy(vPosition)));
    vec4 hatched;
    if (x3dHatch(hatched)) {
        fragColor = hatched;
        fragObjectId = encodeObjectId(effectiveObjectId());
        return;
    }
    // Fetch this fragment's material ONCE: the record the vertex stage named, from the
    // per-instance attribute when instancing and from the materialIndex uniform else.
    // All factor reads below use the register copy _M, not repeated UBO fetches.
    _M = materials[vMaterialIndex];
    // A physical material is lit in linear light unless the colour space is
    // sRGB; a document's Material and unlit appearance, whose colours are
    // display values, only where it is linear.
    drawLinear = (phongMode || displayedMode || (unlitMode && documentDisplay))
               ? colorSpace == 2 : frameLinear();

    // --- material inputs (each texture samples its own UV set + transform) ---
    vec4 baseTex = hasBaseColor ? texture(baseColorTexture, uvFor(CH_BASE_COLOR)) : vec4(1.0);
    vec3 albedo = baseColorFactor * (hasBaseColor ? toLinear(baseTex.rgb) : vec3(1.0));
    float alpha = alphaValue * (hasBaseColor ? baseTex.a : 1.0);
    // glTF COLOR_0 multiplies base color (linear) -- unless the material
    // says its vertex colours are baked light, in which case they are added
    // further down as emission and the surface keeps its own colour.
    if (hasVertexColor && !bakedLightMode) {
        albedo *= vColor.rgb;
        alpha *= vColor.a;
    }

    // X3D's MultiTexture, or a cube map or 3D texture, in place of the base
    // map (_layers_inc.glsl): it starts from the diffuse colour as Phong
    // reads it, or as the metallic/roughness model does in linear light.
    vec4 layered;
    float untexturedAlpha = alpha;
    bool hasLayers = textureLayered(
        phongMode ? (hasVertexColor ? vColor.rgb : baseColorFactor) : albedo, alpha,
        phongMode ? specularColorFactor : vec3(1.0), drawLinear, facingNormal(), layered);
    if (hasLayers) {
        albedo = layered.rgb;
        alpha = layered.a;
    }
    // X3D's texture projectors (_projectors_inc.glsl) cast onto the diffuse colour.
    vec3 projected = projectedColor((eyeToWorld * vec4(vPosition, 1.0)).xyz,
                                    mat3(eyeToWorld) * facingNormal());
    if (!phongMode) albedo *= toLinear(projected);

#if USE_ALPHA_TEST
    if (alphaMode == 1 && alpha < alphaCutoff) discard;  // MASK
#endif
#if USE_CUTOUT_DEPTH
    // A depth pass of the alpha-masked surfaces: the colour is masked off, and what survives the test is the depth written.
    fragColor = vec4(0.0);
    fragObjectId = vec4(0.0);
    return;
#endif

    // KHR_materials_unlit: emit base color directly (no lighting)
    if (unlitMode) {
        fragColor = vec4(displayedX3D(albedo), alpha);
        fragObjectId = encodeObjectId(effectiveObjectId());   // unlit is still pickable
        return;
    }

    // X3D's Phong equation (19775-1, 17.2.2.5) on the colour values as given:
    // a Color node replaces the diffuse colour, the normal map turns N and the
    // occlusion map scales the lights' sum, and the result is displayed as it
    // is (displayedX3D), bloom or not. With Phong shading a texture multiplies
    // the diffuse colour; with Gouraud (17.2.2.7) the lit colour, emissive and
    // specular included, is multiplied by the main texture or put through the
    // MultiTexture's stages. A texture projector casts onto the diffuse colour
    // in both.
    if (phongMode) {
        vec3 untextured = hasVertexColor ? vColor.rgb : baseColorFactor;
        vec3 mainTexture = hasBaseColor ? toLinear(baseTex.rgb) : vec3(1.0);
        vec3 diffuse = toLinear(projected) * (gouraudShading ? untextured
                     : (hasLayers ? albedo : untextured * mainTexture));
        vec3 N = normalMapped(facingNormal());
        vec3 V = normalize(toViewer(vPosition));
        float shadows[MAX_LIGHTS];
        resolveShadows(shadows);
        // X3D's ambient light is each light's own (phongLight), not the
        // pass's flat fill
        vec3 emitted = emissiveFactor
                     * (hasEmissive ? toLinear(texture(emissiveTexture, uvFor(CH_EMISSIVE)).rgb) : vec3(1.0));
        // The Material's ambient, shininess and specular maps (17.2.2.4) on
        // the channels a Phong draw has no other use for
        // (AppearanceMaterial.PHONG_CHANNELS): the ambient term times
        // ambientTexture.rgb, the shininess times shininessTexture.a, the
        // specular colour times specularTexture.rgb.
        vec3 ambient = phongAmbientIntensity * diffuse;
        // The Material's ambientTexture shares the lightmap unit; it is a colour
        // map, decoded like the other Phong maps, where the PBR lightmap is linear.
        if (hasLightmap) ambient *= toLinear(texture(lightmapTexture, uvFor(CH_LIGHTMAP)).rgb);
        float shininess = phongShininess;
        if (hasMetallicRoughness)
            shininess *= texture(metallicRoughnessTexture, uvFor(CH_METALLIC_ROUGHNESS)).a;
        vec3 specular = specularColorFactor;
#if PBR_EXT_TEXTURES
        if (hasSpecularColorMap)
            specular *= toLinear(texture(specularColorMap, uvFor(CH_SPECULAR_COLOR)).rgb);
#endif
        if (phongSpecularSlot >= 0)
            specular *= toLinear(slotTexture(phongSpecularSlot, uvFor(CH_SPECULAR_COLOR)).rgb);
        vec3 color = emitted + occlusionShare()
                   * phongLights(N, V, vPosition, diffuse, ambient, specular, shininess,
                                 shadows);
        if (gouraudShading) {
            vec4 staged;
            if (textureLayered(color, untexturedAlpha, specular, drawLinear,
                               facingNormal(), staged)) {
                color = staged.rgb;
                alpha = staged.a;
            } else {
                color *= mainTexture;
            }
        }
        fragColor = vec4(displayedX3D(color), alpha);
        fragObjectId = encodeObjectId(effectiveObjectId());
        return;
    }

#if USE_VERTEX_LIT
    {
        // The vertex-lit class: the base colour map, the alpha test, the occlusion and emissive maps and the fog are read
        // here, and the diffuse light, shadows and the environment's diffuse term come from the vertices. There is no
        // specular lobe, no normal map and no metallic/roughness map.
        float metallic = metallicFactor;
        vec3 emissive = emissiveFactor * emissiveStrength;
        if (hasEmissive) emissive *= toLinear(texture(emissiveTexture, uvFor(CH_EMISSIVE)).rgb);
        float ao = occlusionShare();
        if (hasVertexColor && bakedLightMode) {
            ao *= vColor.a;
            emissive += albedo * vColor.rgb;
        }
        float dielectric = pow((ior - 1.0) / (ior + 1.0), 2.0);
        vec3 body = albedo * ((1.0 - metallic) * (1.0 - dielectric));
        // The light on the side being drawn is the sum for the normal's side where the fragment faces it.
        bool facing = flatShading ? true : gl_FrontFacing;
        vec3 direct = facing ? vLitOnNormal : vLitOnOther;
        vec3 ambient = facing ? vAmbientFront : vAmbientBack;
        vec3 behind = facing ? vLitOnOther : vLitOnNormal;
        vec3 ambientBehind = facing ? vAmbientBack : vAmbientFront;
        float transmitted = diffuseTransmissionFactor;
        vec3 lit = body * direct * (1.0 - transmitted) + diffuseTransmissionColor * transmitted * behind;
        vec3 lightAmbient = (body * ambient * (1.0 - transmitted)
                             + diffuseTransmissionColor * transmitted * (1.0 - metallic) * ambientBehind) * ao;
        if (scatterPass) {
            fragColor = vec4(vec3(0.0), -vPosition.z);
            fragObjectId = encodeObjectId(effectiveObjectId());
            return;
        }
        vec3 colored = (lit + lightAmbient + emissive) * cameraExposure;
        colored = displayed(colored);
        fragColor = vec4(colored, alpha);
        fragObjectId = encodeObjectId(effectiveObjectId());
#if PBR_GBUFFER
        fragObjectId = vec4(albedo * (1.0 - metallic) * ao * (1.0 - transmitted), 1.0);
        gNormal = vec4(encodeNormalOctahedral(facingNormal()), 0.0, 1.0);
        gSurface = vec4(1.0, metallic, 1.0 / 255.0, clamp(dot(albedo, vec3(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
        gAmbientDiffuse = ambientDiffuseOf(body * ambient * (1.0 - transmitted) * ao, lightAmbient);
        gAmbientSpecular = vec4(0.0, 0.0, 0.0, 1.0);
        gSpecularWeight = vec4(0.0, 0.0, 0.0, 1.0);
        gMotion = motionOfFragment();
        gbufferWritten = true;
#endif
        return;
    }
#endif

    float metallic = metallicFactor;
    float roughness = roughnessFactor;
    if (specGlossMode) {
        // glTF's specular/glossiness: no metal, roughness 1 - glossiness, the
        // glossiness scaled by the specular/glossiness map's alpha.
        float glossiness = roughnessFactor;
#if PBR_EXT_TEXTURES
        if (hasSpecularColorMap) glossiness *= texture(specularColorMap, uvFor(CH_SPECULAR_COLOR)).a;
#endif
        roughness = 1.0 - glossiness;
    } else if (hasMetallicRoughness) {
        vec4 mr = texture(metallicRoughnessTexture, uvFor(CH_METALLIC_ROUGHNESS));
        roughness *= mr.g;
        metallic *= mr.b;
    }
    roughness = clamp(roughness, 0.04, 1.0);
    // glTF 2.0 GGX uses alpha = roughness^2 for the NDF/geometry terms; the
    // perceptual roughness itself is kept only for env-map LOD / BRDF-LUT lookup.
    // Feeding perceptual roughness straight into D/G gives the wrong lobe width.
    float alphaR = roughness * roughness;

    float ao = occlusionShare();
    // Where the vertex colours are baked light, their fourth channel is how
    // much of the environment still reaches the surface. A tunnel lining is
    // the case: it is a hole in the ground, no sky arrives in the middle of
    // one, and without this the environment lights the inside of a bore as
    // evenly as it lights the hillside over it.
    if (hasVertexColor && bakedLightMode) ao *= vColor.a;

    vec3 emissive = emissiveFactor * emissiveStrength;   // KHR_materials_emissive_strength
    if (glowCutoff > 0.0 && max(emissive.r, max(emissive.g, emissive.b)) >= glowCutoff) emissive = vec3(0.0);
    if (hasEmissive) emissive *= toLinear(texture(emissiveTexture, uvFor(CH_EMISSIVE)).rgb);
    // Light worked out when the world was built: added rather than
    // multiplied, so it is on the surface whatever the scene is doing, and
    // whatever the scene does do is shading on top of it.
    if (hasVertexColor && bakedLightMode) emissive += albedo * vColor.rgb;

    // Baked irradiance, read as LINEAR light. A lightmap is not a colour
    // texture: it is a radiosity solution written straight to 8 bits, and the
    // engines that produce them modulate in 8 bits with no gamma step. Decoding
    // it as sRGB would crush the midtones -- a mid-grey luxel would arrive at
    // about a tenth of its intended irradiance and the level would look unlit.
    vec3 lightmap = vec3(0.0);
    if (hasLightmap)
        lightmap = texture(lightmapTexture, uvFor(CH_LIGHTMAP)).rgb * lightmapStrength;

    // --- normal (with optional tangent-space normal map) ---
    // Two-sided surfaces: flip the normal on back-facing fragments so they
    // are lit correctly (single-sided back faces are culled, so this is
    // harmless).
    vec3 Ngeom = facingNormal();
    // Water's fine ripple, per fragment. It repeats over a few metres and a
    // sheet is meshed across a whole tile, so at the vertices it is sampled
    // hundreds of metres apart and aliases away to nothing -- which is what
    // leaves a lake looking like a flat plate. Composed here as a tilt of
    // whatever normal the surface already has, along that surface's own
    // axes, so the long swell stays in the geometry and the glitter costs
    // the same at any mesh density.
    vec2 ripple = waveRipple(vSurface, length(fwidth(vSurface)));
    if (ripple.x != 0.0 || ripple.y != 0.0) {
        Ngeom = normalize(Ngeom - ripple.x * vSurfX - ripple.y * vSurfZ);
    }
    vec3 N = normalMapped(Ngeom);
    // KHR_materials_clearcoat normal: the coat is a separate smooth layer, so its
    // lobe must NOT follow the base normal map (a coat over orange-peel would wrongly
    // wobble). Use the geometric normal, perturbed only by clearcoatNormalTexture.
    vec3 Nc = Ngeom;
#if PBR_EXT_TEXTURES
    if (hasClearcoatNormalMap && length(vTangent) > 0.0) {
        vec3 Tc = normalize(vTangent - Ngeom * dot(Ngeom, vTangent));
        vec3 Bc = cross(Ngeom, Tc) * (vTangentW == 0.0 ? 1.0 : vTangentW);
        vec3 cTex = texture(clearcoatNormalMap, uvFor(CH_CLEARCOAT_NORMAL)).xyz * 2.0 - 1.0;
        cTex.xy *= clearcoatNormalScale;
        Nc = normalize(mat3(Tc, Bc, Ngeom) * cTex);
    }
#endif
    // Which zones this fragment is in, and how far: every environment term
    // below reads the shares this leaves.
    zoneShares((eyeToWorld * vec4(vPosition, 1.0)).xyz,
               PBR_ZONE_PROBES != 0 && USE_ZONE_OWN_PROBES != 0 && iblMode == 2);
    vec3 V = normalize(toViewer(vPosition));
    float NdotV = max(dot(N, V), 1e-4);
    float NcdotV = max(dot(Nc, V), 1e-4);   // clearcoat normal · view

#if PBR_PLANAR_REFLECTION
    // A mirror that shows only its reflection: nothing of the material is
    // applied, and where there was nothing to mirror it shows the sky.
    if (hasPlanarReflection && planarReplace) {
        vec3 Rs = normalize(mat3(eyeToWorld) * reflect(-V, N));
        vec3 sky = envRadiance(Rs, 0.0);
        fragColor = vec4(displayed(planarReflected(sky, N, 0.0) * cameraExposure), alpha);
        fragObjectId = encodeObjectId(effectiveObjectId());
        return;
    }
#endif

    // KHR_materials_anisotropy frame: a tangent-plane direction (the material
    // rotation, optionally rotated further per-texel by the anisotropyTexture)
    // splits GGX roughness into tangent/bitangent halves so the specular lobe
    // stretches into a band. Needs a tangent (the anisotropy assets supply one).
    float anisotropy = anisotropyStrength;
    vec3 aniT = vec3(0.0);
    vec3 aniB = vec3(0.0);
    bool useAniso = false;
    if (anisotropyStrength != 0.0 && length(vTangent) > 0.0) {
        vec2 dir = anisotropyDirection;
#if PBR_EXT_TEXTURES
        if (hasAnisotropyMap) {
            vec3 aTex = texture(anisotropyMap, uvFor(CH_ANISOTROPY)).rgb;
            vec2 tdir = aTex.rg * 2.0 - 1.0;                 // texel direction
            dir = vec2(dir.x * tdir.x - dir.y * tdir.y,      // rotate base by texel
                       dir.y * tdir.x + dir.x * tdir.y);
            anisotropy *= aTex.b;
        }
#endif
        vec3 T0 = normalize(vTangent - N * dot(N, vTangent));
        vec3 B0 = cross(N, T0) * (vTangentW == 0.0 ? 1.0 : vTangentW);
        // A direction texture can encode a zero vector (a 0.5,0.5 texel -> (0,0)),
        // and a degenerate tangent leaves T0 zero; either makes normalize() return
        // NaN, which poisons the reflection vector and renders the whole metal BLACK
        // under a probe. Guard both: fall back to isotropic when the frame collapses.
        vec3 aniTraw = dir.x * T0 + dir.y * B0;
        if (dot(aniTraw, aniTraw) > 1e-8 && dot(T0, T0) > 1e-8) {
            aniT = normalize(aniTraw);
            aniB = normalize(cross(N, aniT));
            useAniso = (anisotropy != 0.0) && dot(aniB, aniB) > 1e-8;
        }
    }

    // F0 from index of refraction (KHR_materials_ior) tinted/weighted by
    // KHR_materials_specular, then blended to albedo for metals.
    // Per-texel KHR extension factors (texture * factor); each map reads its
    // own coordinate set and transform.
    float specularWeight = specularFactor;
    vec3 specularColorEff = specularColorFactor;
    vec3 sheenColorEff = sheenColorFactor;
    float sheenRoughEff = sheenRoughnessFactor;
    float iridescenceEff = iridescenceFactor;
    // KHR_materials_retroreflection: the specular lobes evaluated with the
    // view mirrored about the normal, blended in by the factor.
    float retroEff = retroreflectionFactor;
#if PBR_EXT_TEXTURES
    if (hasRetroreflectionMap) retroEff *= texture(retroreflectionMap, uvFor(CH_RETROREFLECTION)).r;
    if (hasSpecularMap)       specularWeight  *= texture(specularMap, uvFor(CH_SPECULAR)).a;
    if (hasSpecularColorMap)  specularColorEff *= toLinear(texture(specularColorMap, uvFor(CH_SPECULAR_COLOR)).rgb);
    if (hasSheenColorMap)     sheenColorEff   *= toLinear(texture(sheenColorMap, uvFor(CH_SHEEN_COLOR)).rgb);
    if (hasSheenRoughnessMap) sheenRoughEff   *= texture(sheenRoughnessMap, uvFor(CH_SHEEN_ROUGHNESS)).a;
    if (hasIridescenceMap)    iridescenceEff  *= texture(iridescenceMap, uvFor(CH_IRIDESCENCE)).r;
#endif

    float iorF0 = pow((ior - 1.0) / (ior + 1.0), 2.0);
    // KHR_materials_specular: specularColorFactor tints the dielectric F0, and the
    // scalar specularFactor weighs both ends of the Fresnel curve, F0 and the
    // grazing f90, so a factor of 0 is a dielectric that reflects nothing.
    vec3 dielF0 = min(specGlossMode ? specularColorEff : iorF0 * specularColorEff, vec3(1.0)) * specularWeight;
    vec3 F0 = mix(dielF0, albedo, metallic);
    float specF90 = mix(specularWeight, 1.0, metallic);   // metals keep f90 = 1
    // KHR_materials_iridescence: thin-film Fresnel (hue shifts with view angle; a
    // curved surface shows the soap-film rainbow). evalIridescence returns a
    // reflectance already evaluated at NdotV, so mixing it straight into F0 makes the
    // BRDF's own Schlick a SECOND angular term (over-bright/desaturated off-normal).
    // Convert it back to an F0 first (Schlick_to_F0), then the per-lobe Schlick at
    // VdotH reproduces it -- the reference's approach. Factor is per-texel via .r.
    if (iridescenceEff > 0.0) {
        float irThickness = iridescenceThickMax;
#if PBR_EXT_TEXTURES
        // a thickness texture (.g) lerps min..max, giving the per-texel gradient
        if (hasIridescenceThicknessMap)
            irThickness = mix(iridescenceThickMin, iridescenceThickMax,
                              texture(iridescenceThicknessMap, uvFor(CH_IRIDESCENCE_THICKNESS)).g);
#endif
        vec3 irFresnel = evalIridescence(1.0, iridescenceIor, NdotV, irThickness, F0);
        // Thin-film destructive interference can push the reflectance BELOW a low
        // dielectric baseline (0.04), and schlickToF0 then returns a negative F0 --
        // which blows up kd = (1 - F) and renders the sphere blazing white (the
        // IridescenceDielectricSpheres bug). Clamp the recovered F0 to a valid range.
        vec3 irF0 = clamp(schlickToF0(irFresnel, NdotV), 0.0, 1.0);
        F0 = mix(F0, irF0, iridescenceEff);
    }

    // KHR_materials_clearcoat: effective factor/roughness, optionally per-texel.
    float ccFactorEff = clearcoatFactor;
    float ccRoughEff = clearcoatRoughness;
#if PBR_EXT_TEXTURES
    if (hasClearcoatMap) ccFactorEff *= texture(clearcoatMap, uvFor(CH_CLEARCOAT)).r;
    if (hasClearcoatRoughnessMap) ccRoughEff *= texture(clearcoatRoughnessMap, uvFor(CH_CLEARCOAT_ROUGHNESS)).g;
#endif

    // KHR_materials_volume Beer-Lambert absorption. Per the spec the volume tints
    // ALL light crossing the medium, so it must weight the diffuse-transmission lobes
    // (below) as well as the specular transmission lobe -- e.g. ScatteringSkull is a
    // full diffuse-transmitter whose teal comes ONLY from the attenuation colour.
    float volumeThickness = thicknessFactor;
#if PBR_EXT_TEXTURES
    if (hasThicknessMap) volumeThickness *= texture(thicknessMap, uvFor(CH_THICKNESS)).g;
#endif
    volumeThickness *= vModelScale;               // local -> world units (model scale)
#if USE_TRANSMISSION
    if (hasTransmissionDepth && hasTransmissionBackdrop) volumeThickness = measuredThickness(volumeThickness);
#endif
    vec3 volumeAttenuation = vec3(1.0);
    if (attenuationDistance > 0.0) {
        vec3 sigma = -log(clamp(attenuationColor, 1e-4, 1.0)) / attenuationDistance;
        volumeAttenuation = exp(-sigma * volumeThickness);
    }
    // The transmitted diffuse tint, reused by the punctual back-lobe and the
    // image-based back-glow. A diffuse transmitter scatters near the surface (path
    // ~ one attenuation length), so its volume tint is a single attenuationColor
    // multiply -- NOT the exponential over the full thickness (which, with a short
    // attenuationDistance, drives the lobe to black). This is what turns the white-
    // transmission ScatteringSkull teal. The specular glass lobe below keeps the
    // exact Beer-Lambert (volumeAttenuation) over its refraction path length.
    // Per-texel diffuse-transmission colour (.rgb, sRGB) + factor (.a) -- the
    // translucent-peel texture. Without the colour texture a full transmitter reads
    // WHITE (its reflected base colour is fully replaced by the transmitted lobe).
    vec3 diffuseTransColor = diffuseTransmissionColor;
    float diffuseTransFactorEff = diffuseTransmissionFactor;
#if PBR_EXT_TEXTURES
    if (hasDiffuseTransmissionColorMap)
        diffuseTransColor *= toLinear(texture(diffuseTransmissionColorMap, uvFor(CH_DIFFUSE_TRANSMISSION_COLOR)).rgb);
    if (hasDiffuseTransmissionMap)
        diffuseTransFactorEff *= texture(diffuseTransmissionMap, uvFor(CH_DIFFUSE_TRANSMISSION)).a;
#endif
    vec3 diffuseTransmit = diffuseTransColor;
    if (attenuationDistance > 0.0) diffuseTransmit *= attenuationColor;

    // KHR_materials_volume_scatter: the light scattered once leaves the back
    // lobes, and the buffer pass takes what scatters many times.
    vec3 multiscatter = multiscatterColorFactor;
#if PBR_EXT_TEXTURES
    if (hasMultiscatterColorMap)
        multiscatter *= toLinear(texture(multiscatterColorMap, uvFor(CH_MULTISCATTER_COLOR)).rgb);
#endif
    vec3 singleScatter = volumeScatterMode ? multiToSingleScatter(multiscatter) : vec3(0.0);
    vec3 backShare = volumeScatterMode ? vec3(1.0) - singleScatter : vec3(1.0);
    vec3 scatterLight = vec3(0.0);

    // --- direct lighting (diffuse and specular kept separate so a transmissive
    //     surface can replace its diffuse term with the refracted backdrop) ---
    vec3 LoDiffuse = vec3(0.0);
    vec3 LoSpecular = vec3(0.0);
    vec3 LoSheen = vec3(0.0);          // KHR_materials_sheen, accumulated separately
    vec3 localLight = vec3(0.0);       // E / pi from the point and spot lights, which a probe grid's captures do not see
    float shadowWeight = 0.0;          // for debugView: the light facing the surface, and the part of it unshadowed
    float shadowSeen = 0.0;
#if SHADOW_READS_EAGER
    // Every slot's shadow map is read before the walk, so the reads are in flight while the lights are summed.
    float lightShadow[MAX_LIGHTS];
    resolveShadows(lightShadow);
#endif
    LightWalk walk = walkLights(vPosition);
    for (int n = 0; n < walk.count; n++) {
        SceneLight light;
        int slot;
        if (!walkLight(walk, n, vPosition, light, slot)) continue;

        vec3 L;
        float atten = attenuationAt(light, vPosition, L);
        float NdotL = max(dot(N, L), 0.0);
        if (atten <= 0.0) continue;
        // A light's shadow map is read only where the light reaches the fragment, and only for a
        // fragment it lights from the front or through a diffuse transmission (shaders/_shadow_inc.glsl).
        float shade = 1.0;
#if SHADOW_READS_EAGER
        if (slot >= 0) shade = lightShadow[slot];
#else
        if (slot >= 0 && (NdotL > 0.0 || diffuseTransFactorEff > 0.0)) shade = shadowOfLight(slot);
#endif
        vec3 radianceBase = light.color * light.intensity * atten * shade;
        if (light.kind != LIGHT_DIRECTIONAL) localLight += radianceBase * NdotL * INV_PI;
        if (debugView == 6) {
            float facing = dot(light.color * light.intensity * atten, vec3(0.2126, 0.7152, 0.0722)) * NdotL;
            shadowWeight += facing;
            shadowSeen += facing * shade;
        }

        // KHR_materials_diffuse_transmission: light entering the far side scatters
        // through and exits toward the camera (thin translucency -- leaves, wax,
        // skin). It is driven by the BACK-facing cosine, so it lights exactly the
        // fragments the reflection lobes below skip; add it before the front-lit
        // guard. Energy leaves the diffuse reflection in proportion (handled below).
        if (diffuseTransFactorEff > 0.0) {
            // Transmitted diffuse is tinted by diffuseTransmissionColor, NOT baseColor
            // (per KHR_materials_diffuse_transmission): light scattering through the
            // sheet takes the transmission colour, so a teal leaf backlit by white env
            // reads white/desaturated as the factor rises, not doubly-teal.
            float NdotLback = max(dot(-N, L), 0.0);
            LoDiffuse += diffuseTransmit * diffuseTransFactorEff
                       * INV_PI * NdotLback * radianceBase * backShare;
            if (scatterPass) {
                // What enters the volume: lit from the front by the single
                // scatter, and from behind through the volume.
                vec3 inside = diffuseTransColor * INV_PI * radianceBase * singleScatter
                            * (max(dot(N, L), 0.0)
                               + NdotLback * volumeAttenuation * (vec3(1.0) - singleScatter));
                scatterLight += inside * diffuseTransFactorEff
                              * (vec3(1.0) - F_Schlick(max(dot(normalize(L + V), V), 0.0),
                                                       dielF0, specF90));
            }
        }
        if (NdotL <= 0.0) continue;      // the reflection lobes need a front-lit face

        vec3 H = normalize(L + V);
        float NdotH = max(dot(N, H), 0.0);
        float VdotH = max(dot(H, V), 0.0);
        // Cook-Torrance: D * Vis * F, where Vis (height-correlated Smith) already
        // folds in the 1/(4 NdotL NdotV) denominator (shaders/_brdf_inc.glsl).
        float D, Vis;
        if (useAniso) {
            float at = max(alphaR * (1.0 + anisotropy), 1e-5);
            float ab = max(alphaR * (1.0 - anisotropy), 1e-5);
            D = D_GGX_anisotropic(NdotH, dot(aniT, H), dot(aniB, H), at, ab);
            Vis = V_GGX_anisotropic(NdotL, NdotV, dot(aniT, V), dot(aniB, V),
                                    dot(aniT, L), dot(aniB, L), at, ab);
        } else {
            D = D_GGX(NdotH, alphaR);
            Vis = V_SmithGGXCorrelated(NdotV, NdotL, alphaR);
        }
        vec3 F = F_Schlick(VdotH, F0, specF90);
        vec3 spec = D * Vis * F;
        vec3 kd = (vec3(1.0) - F) * (1.0 - metallic);
        if (retroEff > 0.0) {
            // NdotV and NdotL are unchanged by the mirroring, so the visibility
            // term is; the half vector and Fresnel are the mirrored view's.
            vec3 Vr = reflect(-V, N);
            vec3 Hr = normalize(L + Vr);
            float Dr;
            if (useAniso) {
                float at = max(alphaR * (1.0 + anisotropy), 1e-5);
                float ab = max(alphaR * (1.0 - anisotropy), 1e-5);
                Dr = D_GGX_anisotropic(max(dot(N, Hr), 0.0), dot(aniT, Hr), dot(aniB, Hr), at, ab);
            } else {
                Dr = D_GGX(max(dot(N, Hr), 0.0), alphaR);
            }
            vec3 Fr = F_Schlick(max(dot(Vr, Hr), 0.0), F0, specF90);
            spec = mix(spec, Dr * Vis * Fr, retroEff);
            kd = mix(kd, (vec3(1.0) - Fr) * (1.0 - metallic), retroEff);
        }
        // Diffuse reflection gives up its energy to the transmitted lobe above.
        vec3 diffuse = kd * albedo * INV_PI * (1.0 - diffuseTransFactorEff);

#if USE_SHEEN
        // KHR_materials_sheen: retroreflective fabric lobe. Full reference BRDF now
        // -- Charlie distribution * Estévez-Kulla V_Sheen (the visibility carries
        // the 1/(4 NdotL NdotV) normalization the old D-only version dropped, which
        // made sheen far too bright). Accumulated separately so the base layer can
        // be energy-scaled by the sheen albedo (below), then added back on top.
        if (sheenColorEff != vec3(0.0)) {
            float sr = clamp(sheenRoughEff, 0.0, 1.0);
            float sheenD = D_Charlie(sr, NdotH);
            float sheenVis = V_Sheen(NdotL, NdotV, sr);
            LoSheen += sheenColorEff * sheenD * sheenVis * radianceBase * NdotL;
        }
#endif
#if USE_CLEARCOAT
        // KHR_materials_clearcoat: a second smooth GGX lobe over the surface, driven
        // by the COAT normal (Nc) -- its microfacet dots differ from the base layer's
        // whenever a base normal map or a clearcoatNormalTexture is present.
        if (ccFactorEff > 0.0) {
            float ccR = clamp(ccRoughEff, 0.04, 1.0);
            float ccAlpha = ccR * ccR;      // glTF GGX alpha = roughness^2
            float NcdotL = max(dot(Nc, L), 0.0);
            float NcdotH = max(dot(Nc, H), 0.0);
            float ccD = D_GGX(NcdotH, ccAlpha);
            float ccVis = V_SmithGGXCorrelated(NcdotV, NcdotL, ccAlpha);
            float ccF = F_Schlick(VdotH, 0.04);
            float ccSpec = ccD * ccVis * ccF * NcdotL;   // coat lobe cosine (own normal)
            float ccAtt = 1.0 - ccFactorEff * ccF;
            diffuse *= ccAtt;
            // spec is scaled by the base radiance (NdotL) below; the coat carries its
            // own cosine, so divide out the base NdotL it will be multiplied by.
            spec = spec * ccAtt + vec3(ccSpec * ccFactorEff / max(NdotL, 1e-4));
        }
#endif

        vec3 radiance = radianceBase * NdotL;
        LoDiffuse += diffuse * radiance;
        LoSpecular += spec * radiance;
    }

    // --- ambient / environment reflection. Metals are almost entirely their
    //     reflected environment, so this term dominates their appearance. The env
    //     probe is world-oriented; sample it with world-space normal/reflection. ---
    mat3 e2w = mat3(eyeToWorld);
    // The env probe cubes (procedural and loaded) are built +Y up in world space,
    // and faceDir matches the hardware cube-sampling convention, so the world-space
    // normal/reflection sample them directly -- no axis flip. (An earlier flipY hack
    // was validated against a reversed-winding test sphere and actually inverted the
    // reflection on real models; sky landed under the metal, ground on top.)
    vec3 Nw = normalize(e2w * N);
    // KHR_materials_anisotropy bends the reflected direction toward the anisotropy
    // bitangent so the environment reflection stretches (the visible swirl on the
    // metal test balls comes mostly from this IBL term, not the punctual lobe).
    vec3 reflectN = N;
    if (useAniso) {
        // When the anisotropy bitangent aligns with the view, cross(aniB, V) is zero
        // and normalize() would return NaN -- poisoning the reflection vector and
        // rendering the metal BLACK at those view angles (the AnisotropyBarnLamp
        // shade seen head-on). Only bend when the cross product is well-defined.
        vec3 anisoTangent = cross(aniB, V);
        if (dot(anisoTangent, anisoTangent) > 1e-8) {
            vec3 anisoNormal = normalize(cross(anisoTangent, aniB));
            float bendFactor = 1.0 - anisotropy * (1.0 - roughness);
            reflectN = normalize(mix(anisoNormal, N, bendFactor));
        }
    }
    vec3 Rw = normalize(e2w * reflect(-V, reflectN));
    vec3 ambDiffuse;
    vec3 ambSpecular;
    vec3 iblSpecularWeight = vec3(0.0);
    // The roughness and normal of the lobe a screen-space reflection is traced for; a clear coat moves both.
    float lobeRoughness = roughness;
    vec3 lobeNormal = N;
    // Irradiance arriving on the BACK hemisphere (-N), for KHR_materials_diffuse_transmission:
    // a thin translucent surface (leaf, lampshade, wax) also scatters the light hitting
    // its far side through to the camera, so it glows with the environment behind it.
    vec3 irrBack = vec3(0.0);
    // iblIntensity scales the analytic path exactly as it scales the probe.
    // Without it the control works on one machine and not another, and stops
    // working mid-session wherever `auto` degrades full -> analytic.
    ambDiffuse = envIrradiance(Nw) * albedo * (1.0 - metallic) * ao;
    // Only a surface that transmits diffuse light reads what arrives behind it.
    if (diffuseTransFactorEff > 0.0) irrBack = envIrradiance(-Nw);
    vec2 ab = iblMode == 2 ? texture(brdfLUT, vec2(NdotV, roughness)).rg
                           : envBRDFApprox(NdotV, roughness);
    // The weight a reflection found on screen takes, whether or not there is an environment to reflect.
    iblSpecularWeight = F0 * ab.x + specF90 * ab.y;
    if (iblMode != 0) {                // a probe (split-sum LUT) or the analytic sky
        vec3 pre = envRadiance(Rw, roughness) * mix(iblFill, 1.0, metallic);
        ambSpecular = pre * iblSpecularWeight * ao;
        if (retroEff > 0.0) {
            // Mirrored, the reflection is the light arriving from the eye's side.
            vec3 Rr = normalize(e2w * reflect(-reflect(-V, reflectN), reflectN));
            vec3 back = envRadiance(Rr, roughness) * mix(iblFill, 1.0, metallic);
            ambSpecular = mix(ambSpecular, back * (F0 * ab.x + specF90 * ab.y) * ao, retroEff);
        }
    } else {                           // off: flat ambient, no reflection
        ambSpecular = vec3(0.0);
    }
    // Baked irradiance joins the environment terms: it is light arriving at the
    // surface, so it multiplies albedo for the diffuse lobe and goes through the
    // same split-sum reflectance for the specular one. Without the specular half a
    // glossy lightmapped surface reads flat -- the baked light would never
    // reflect. The direction of the baked light is not recorded, so the specular
    // uses the ambient (view-dependent, normal-independent) approximation.
    if (hasLightmap) {
        vec2 lmAB = envBRDFApprox(NdotV, roughness);
        if (lightmapDirectional) {
            // The bake holds the light from every source, the environment's included, so
            // it takes the place of the environment's diffuse term.
            lightmap = lightmapDirectionalIrradiance(lightmapTexture, uvFor(CH_LIGHTMAP), Nw) * lightmapStrength;
            ambDiffuse = vec3(0.0);
        }
        ambDiffuse += lightmap * albedo * (1.0 - metallic) * ao;
        ambSpecular += lightmap * (F0 * lmAB.x + specF90 * lmAB.y) * ao;
        irrBack += lightmap;
    }
    // The grid lights what the lightmap does not reach, so a surface that has
    // one is left alone: taking both would light the world's own geometry
    // twice, once per baked record of the same solve. The directional half is
    // shaded by the normal -- that is what it is for, and an object lit by the
    // ambient half alone is a silhouette in one flat colour.
    if (hasLightGrid && !hasLightmap) {
        vec3 gridLight = lightGridAmbient
                       + lightGridDirectional * max(dot(Nw, lightGridDirection), 0.0);
        vec2 lgAB = envBRDFApprox(NdotV, roughness);
        ambDiffuse += gridLight * albedo * (1.0 - metallic) * ao;
        ambSpecular += gridLight * (F0 * lgAB.x + specF90 * lgAB.y) * ao;
        irrBack += gridLight;
    }
    // A probe grid takes over the environment's diffuse light where it covers this fragment and no
    // zone capture does, and scales the probes' reflection by the diffuse light it knows is there. A
    // lightmap or a LightGrid has already lit this surface. With no environment to reflect, the
    // reflection is the grid's light from the reflected direction, as blurred as the probes' cosine lobe.
    // A clear coat's reflection is scaled, or taken from the grid, as the base layer's is.
    bool gridLights = hasProbeGrid && !hasLightmap && !hasLightGrid;
    vec3 gridWorld = (eyeToWorld * vec4(vPosition, 1.0)).xyz;
    if (gridLights) {
        vec3 gridDiffuse = probeGridCoverage(gridWorld) > 0.0 ? probeGridDiffuse(gridWorld, Nw) : vec3(0.0);
        if (any(greaterThan(ambSpecular, vec3(0.0)))) {
            ambSpecular *= probeGridNormalisation(gridWorld, Rw, envIrradiance(Rw), localLight);
        }
        ambDiffuse = probeGridBlendWith(ambDiffuse, gridWorld, gridDiffuse, albedo * (1.0 - metallic) * ao);
        if (iblMode == 0) {
            vec2 pgAB = envBRDFApprox(NdotV, roughness);
            ambSpecular += probeGridReflected(gridWorld, Rw) * (F0 * pgAB.x + specF90 * pgAB.y) * ao;
        }
    }
    // A mirror reflects its picture of the scene in place of the reflection worked out above, whatever
    // the environment is, and that reflection where the picture has nothing; the picture is radiance
    // the scene was drawn with, which no grid's normalisation scales.
    ambSpecular = mirrorReflected(ambSpecular, (F0 * ab.x + specF90 * ab.y) * ao, N, roughness);
#if PBR_GBUFFER
    // The ambient light the irradiance in front of the surface gives, and the share of it that the surface's layers
    // pass: they are what the bounce light replaces and multiplies (_lit_shade.slang).
    vec3 ambientFront = ambDiffuse;
    float ambientPassed = 1.0 - diffuseTransFactorEff;
#endif
    // Diffuse transmission gives up some reflected-diffuse energy to a back-lit lobe
    // fed by the environment behind the surface (the punctual back lobe is added in
    // the light loop above; this is its image-based counterpart).
    if (diffuseTransFactorEff > 0.0) {
        ambDiffuse *= (1.0 - diffuseTransFactorEff);
        ambDiffuse += diffuseTransmit * diffuseTransFactorEff
                    * (1.0 - metallic) * ao * irrBack * backShare;
        if (scatterPass) {
            vec2 sab = envBRDFApprox(NdotV, roughness);
            scatterLight += diffuseTransColor * diffuseTransFactorEff * singleScatter
                          * (envIrradiance(Nw) + irrBack * volumeAttenuation * (vec3(1.0) - singleScatter))
                          * (vec3(1.0) - (dielF0 * sab.x + specF90 * sab.y));
        }
    }
    if (scatterPass) {
        fragColor = vec4(scatterLight, -vPosition.z);
        fragObjectId = encodeObjectId(effectiveObjectId());
        return;
    }
#if USE_CLEARCOAT
    if (ccFactorEff > 0.0) {           // clearcoat reflects the environment too
        // Reflect about the COAT normal (Nc), and use NcdotV for its Fresnel.
        vec3 Rwc = normalize(e2w * reflect(-V, Nc));
        // With the environment off the coat still reflects the analytic sky, or the grid's light where a grid covers it.
        vec3 ccEnv = iblMode != 0
            ? envRadiance(Rwc, ccRoughEff) * (gridLights ? probeGridNormalisation(gridWorld, Rwc, envIrradiance(Rwc), localLight) : vec3(1.0))
            : mix(envColor(Rwc), vec3(0.5, 0.52, 0.55), ccRoughEff * 0.8)
              * iblIntensity * zoneAll;
        if (iblMode == 0 && gridLights) {
            float covered = probeGridCoverage(gridWorld) * probeGridShare();
            ccEnv = mix(ccEnv, probeGridReflected(gridWorld, Rwc), covered);
        }
        float ccFr = F_Schlick(NcdotV, 0.04);
        float ccAtt = 1.0 - ccFactorEff * ccFr;
        ambDiffuse *= ccAtt;
#if PBR_GBUFFER
        ambientPassed *= ccAtt;
#endif
        ambSpecular = ambSpecular * ccAtt + ccEnv * ccFr * ccFactorEff;
        // The reflection is one lobe of the two layers' light: the weight it is traced with is theirs together, and its
        // roughness and normal are theirs by the share each reflects, so that a mirror coat over a rough base is traced as the
        // smooth mirror it is (_lit_shade.slang).
        float baseShare = dot(iblSpecularWeight * ccAtt, vec3(0.2126, 0.7152, 0.0722));
        float coatShare = ccFr * ccFactorEff;
        float coatWeight = coatShare / max(coatShare + baseShare, 1e-4);
        lobeRoughness = mix(roughness, clamp(ccRoughEff, 0.04, 1.0), coatWeight);
        lobeNormal = normalize(mix(N, Nc, coatWeight));
        iblSpecularWeight = iblSpecularWeight * ccAtt + vec3(coatShare);
    }
#endif

    vec3 diffuseTerm = ambDiffuse + LoDiffuse;
    vec3 specularTerm = ambSpecular + LoSpecular;

#if USE_SHEEN
    // KHR_materials_sheen energy: scale the base layer down by the sheen directional
    // albedo (so sheen isn't pure additive gain -> velvet wouldn't wash out), and add
    // an image-based sheen lobe (fabrics get a probe-lit sheen, not only punctual).
    if (sheenColorEff != vec3(0.0)) {
        float sheenRough = clamp(sheenRoughEff, 0.0, 1.0);
        float sheenE;                 // Charlie directional albedo E(NdotV, roughness)
        vec3 sheenRadiance;
        sheenE = iblMode == 2 ? texture(brdfLUT, vec2(NdotV, sheenRough)).b
                              : mix(0.04, 0.72, sheenRough) * (1.0 - 0.4 * NdotV);   // analytic fit
        sheenRadiance = envRadiance(Rw, sheenRough);
        float sheenMax = max(max(sheenColorEff.r, sheenColorEff.g), sheenColorEff.b);
        float sheenScaling = 1.0 - sheenMax * sheenE;
        diffuseTerm *= sheenScaling;
        specularTerm *= sheenScaling;
        specularTerm += LoSheen + sheenColorEff * sheenRadiance * sheenE * ao;
    }
#endif

#if USE_TRANSMISSION
    // KHR_materials_transmission: the diffuse term is replaced by light refracted
    // through the surface from the backdrop, tinted by albedo and (optionally) the
    // volume's Beer-Lambert absorption. Specular reflection stays on top.
    float transmission = transmissionFactor;
#if PBR_EXT_TEXTURES
    // KHR_materials_transmission transmissionTexture (.r) varies transmission per
    // fragment, so a surface can be transmissive in some regions and opaque in others.
    if (hasTransmissionMap) transmission *= texture(transmissionMap, uvFor(CH_TRANSMISSION)).r;
#endif
    if (transmission > 0.0 && hasTransmissionBackdrop) {
        // KHR_materials_volume thickness (world units) drives the refraction offset
        // and Beer-Lambert absorption, both computed once above (volumeThickness /
        // volumeAttenuation) and shared with the diffuse-transmission lobes.
        float thick = volumeThickness;
        // Blur the backdrop by roughness, but scale roughness by IOR the way the
        // reference does (applyIorToRoughness): low-IOR glass refracts weakly and
        // should not over-blur. clamp(ior*2-2,0,1) == 1 at the 1.5 glass default.
        float mip = roughness * clamp(ior * 2.0 - 2.0, 0.0, 1.0) * transmissionMaxLod;
        vec3 bg;
        if (dispersion > 0.0) {
            // KHR_materials_dispersion: IOR varies across the spectrum, so R/G/B
            // refract along slightly different rays and the backdrop splits into a
            // chromatic fringe. Sample each channel at its own refracted exit point.
            float halfSpread = (ior - 1.0) * 0.025 * dispersion;
            vec3 iors = vec3(ior - halfSpread, ior, ior + halfSpread);
            for (int c = 0; c < 3; c++) {
                vec3 refrC = refract(-V, N, 1.0 / max(iors[c], 1.0001));
                vec4 clipC = projectionMatrix * vec4(vPosition + refrC * max(thick, 1e-3), 1.0);
                vec2 uvC = clamp((clipC.xy / clipC.w) * 0.5 + 0.5, 0.0, 1.0);
                bg[c] = backdropLight(textureLod(transmissionTexture, uvC, mip).rgb)[c];
            }
        } else {
            vec3 refr = refract(-V, N, 1.0 / max(ior, 1.0001));
            vec3 exitPos = vPosition + refr * max(thick, 1e-3);
            vec4 clip = projectionMatrix * vec4(exitPos, 1.0);
            vec2 backUV = clamp((clip.xy / clip.w) * 0.5 + 0.5, 0.0, 1.0);
            bg = backdropLight(textureLod(transmissionTexture, backUV, mip).rgb);
        }
        // Energy conservation: transmitted light is what the specular reflection did
        // NOT take, so weight the backdrop by (1 - specular reflectance). Without this
        // the glass keeps a full backdrop AND adds full specular, reading milky/too
        // bright, and silhouettes stay glassy instead of going reflective-opaque.
        vec2 tab = envBRDFApprox(NdotV, roughness);
        vec3 fss = F0 * tab.x + specF90 * tab.y;
        vec3 transmitted = bg * albedo * volumeAttenuation * (vec3(1.0) - fss);
        diffuseTerm = mix(diffuseTerm, transmitted, transmission);
    }
#endif

    vec3 color = diffuseTerm + specularTerm + emissive;
#if PBR_VOLUME_SCATTER
    if (volumeScatterMode && hasScatterBuffer) {
        float scatterTransmission = transmissionFactor;
#if PBR_EXT_TEXTURES
        if (hasTransmissionMap) scatterTransmission *= texture(transmissionMap, uvFor(CH_TRANSMISSION)).r;
#endif
        color += subsurfaceLight(multiscatter, diffuseTransColor * multiscatter / max(singleScatter, vec3(1e-3))) * (1.0 - metallic)
               * (1.0 - ccFactorEff * F_Schlick(NcdotV, 0.04)) * (1.0 - iridescenceEff)
               * (1.0 - scatterTransmission);
    }
#endif

    // Camera exposure. Defaults to 1.0 (no change); scenes lit by absolute-unit
    // KHR_lights_punctual lights (candela/lux, values in the hundreds/thousands)
    // set it from a light-meter reading so they don't clip to white -- the same
    // job a real camera's aperture/ISO does. See gltf_view exposure handling.
    color *= cameraExposure;

    if (debugView != 0) {
        color = debugColor(color, albedo, Nw, roughness, metallic, ao,
                           shadowWeight > 0.0 ? shadowSeen / shadowWeight : -1.0,
                           LoDiffuse, LoSpecular, ambDiffuse, ambSpecular);
    } else {
        color = displayed(color);
    }
    fragColor = vec4(color, alpha);
    fragObjectId = encodeObjectId(effectiveObjectId());
#if PBR_GBUFFER
    // Picking uses the region render while the G-buffer is written, so attachment 1 carries the diffuse colour.
    fragObjectId = vec4(albedo * (1.0 - metallic) * ao * ambientPassed, 1.0);
    gNormal = vec4(encodeNormalOctahedral(lobeNormal), 0.0, 1.0);
#if PBR_PLANAR_REFLECTION
    float surfaceClass = hasPlanarReflection ? 5.0 : 1.0;
#else
    float surfaceClass = 1.0;
#endif
    gSurface = vec4(lobeRoughness, metallic, surfaceClass / 255.0,
                    clamp(dot(albedo, vec3(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
    // The terms are written as they enter the colour, which the camera's exposure has multiplied.
    gAmbientDiffuse = ambientDiffuseOf(ambientFront * ambientPassed, ambDiffuse);
    gAmbientSpecular = vec4(ambSpecular * cameraExposure, 1.0);
    gSpecularWeight = vec4(iblSpecularWeight, 1.0);
    gMotion = motionOfFragment();
    gbufferWritten = true;
#endif
}

void main() {
    shadeFragment();
#if PBR_GBUFFER
    if (!gbufferWritten) {
        gNormal = vec4(0.0);
        gSurface = vec4(0.0);
        gAmbientDiffuse = vec4(0.0);
        gAmbientSpecular = vec4(0.0);
        gSpecularWeight = vec4(0.0);
        gMotion = vec4(0.0);
    }
#endif
    oitAccumulate();
}
