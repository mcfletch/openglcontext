#version 330 core
#include "_common_inc.glsl"
#include "_lightmap_directional_inc.glsl"

// The light a surface sends back, for a radiance cube drawn from the lightmaps of the bounce before: its
// albedo times the baked irradiance, and what it emits. passes/lightmapgpu.py describes the pass.

#ifdef LAYER_FROM_VERTEX
in vec3 vNormal;
in vec2 vTexCoord0;
in vec2 vTexCoord1;
in vec4 vColor;
#else
in vec3 fNormal;
in vec2 fTexCoord0;
in vec2 fTexCoord1;
in vec4 fColor;
#define vNormal fNormal
#define vTexCoord0 fTexCoord0
#define vTexCoord1 fTexCoord1
#define vColor fColor
#endif

// The maps a draw samples, a bit each; lightmapgpu.py's MAP_* bits are these.
const int BASE_COLOR = 1;
const int METALLIC_ROUGHNESS = 2;
const int OCCLUSION = 4;
const int EMISSIVE = 8;
const int LIGHTMAP = 16;
const int DIRECTIONAL = 32;
const int ALPHA_MASK = 64;
const int VERTEX_TINT = 128;
const int VERTEX_LIGHT = 256;

// The channel numbers uvOf takes.
const int CH_BASE_COLOR = 0;
const int CH_METALLIC_ROUGHNESS = 1;
const int CH_OCCLUSION = 2;
const int CH_EMISSIVE = 3;
const int CH_LIGHTMAP = 4;

uniform sampler2D baseColorTexture;
uniform sampler2D metallicRoughnessTexture;
uniform sampler2D occlusionTexture;
uniform sampler2D emissiveTexture;
uniform sampler2D lightmapTexture;

uniform int drawFlags;
uniform vec4 baseColorFactor;       // linear, with the alpha factor
uniform vec3 emissiveFactor;        // the emissive colour at its strength
uniform float metallicFactor;
uniform float occlusionStrength;
uniform float lightStrength;        // the lightmap's intensity and the material's lightmapStrength
uniform float alphaCutoff;
uniform int uvSets[5];              // the coordinate set each channel reads
uniform vec4 uvRows[10];            // two rows of each channel's transform

out vec4 fragColor;

vec2 uvOf(int channel) {
    vec3 st = vec3(uvSets[channel] == 1 ? vTexCoord1 : vTexCoord0, 1.0);
    return vec2(dot(uvRows[2 * channel].xyz, st), dot(uvRows[2 * channel + 1].xyz, st));
}

void main() {
    vec3 albedo = baseColorFactor.rgb;
    float alpha = baseColorFactor.a;
    if ((drawFlags & BASE_COLOR) != 0) {
        vec4 texel = texture(baseColorTexture, uvOf(CH_BASE_COLOR));
        albedo *= sRGBToLinear(texel.rgb);
        alpha *= texel.a;
    }
    if ((drawFlags & VERTEX_TINT) != 0) {
        albedo *= vColor.rgb;
        alpha *= vColor.a;
    }
    if ((drawFlags & ALPHA_MASK) != 0 && alpha < alphaCutoff) discard;

    float metallic = metallicFactor;
    if ((drawFlags & METALLIC_ROUGHNESS) != 0)
        metallic *= texture(metallicRoughnessTexture, uvOf(CH_METALLIC_ROUGHNESS)).b;
    float occlusion = 1.0;
    if ((drawFlags & OCCLUSION) != 0)
        occlusion = 1.0 + occlusionStrength * (texture(occlusionTexture, uvOf(CH_OCCLUSION)).r - 1.0);
    vec3 emitted = emissiveFactor;
    if ((drawFlags & EMISSIVE) != 0)
        emitted *= sRGBToLinear(texture(emissiveTexture, uvOf(CH_EMISSIVE)).rgb);
    if ((drawFlags & VERTEX_LIGHT) != 0) emitted += albedo * vColor.rgb;

    vec3 irradiance = vec3(0.0);
    if ((drawFlags & LIGHTMAP) != 0) {
        vec3 n = normalize(vNormal);
        if (!gl_FrontFacing) n = -n;
        vec2 uv = uvOf(CH_LIGHTMAP);
        irradiance = (drawFlags & DIRECTIONAL) != 0
            ? lightmapDirectionalIrradiance(lightmapTexture, uv, n)
            : texture(lightmapTexture, uv).rgb;
        irradiance *= lightStrength;
    }
    vec3 reflectance = mix(vec3(0.04), albedo, metallic);
    vec3 radiance = irradiance * occlusion * (albedo * (1.0 - metallic) + reflectance) + emitted;
    fragColor = vec4(radiance, 1.0);
}
