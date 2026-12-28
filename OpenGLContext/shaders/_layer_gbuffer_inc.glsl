// The G-buffer a layer that draws with a program of its own (terrain, vegetation) leaves for the screen-space
// passes (passes/gbuffer.py), written where LAYER_GBUFFER is defined: the pass compiles the program that way while it
// writes the G-buffer, and draws it with the attachments writable.
//
// `albedo` is the surface's linear colour, `ambient` the ambient light it reflects (`albedo` times what arrives), multiplied by the
// frame's exposure as it enters the colour, `N` the eye-space shading normal. A layer's surface is rough,
// non-metallic and static; it has no specular light of its own to occlude.
#ifndef LAYER_GBUFFER
#define LAYER_GBUFFER 0
#endif
#if LAYER_GBUFFER
#include "_octahedral_inc.glsl"

layout(location = 1) out vec4 gDiffuseColour;     // rgb: the diffuse colour, for bounce light
layout(location = 2) out vec4 gNormal;            // rg: the eye-space shading normal, octahedral
layout(location = 3) out vec4 gSurface;           // r: roughness, g: metallic, b: surface class / 255, a: base colour luminance
layout(location = 4) out vec4 gAmbientDiffuse;    // rgb: the ambient light, before screen-space occlusion
layout(location = 5) out vec4 gAmbientSpecular;
layout(location = 6) out vec4 gSpecularWeight;
layout(location = 7) out vec4 gMotion;

void writeLayerGBuffer(vec3 N, float roughness, vec3 albedo, vec3 ambient) {
    gDiffuseColour = vec4(albedo, 1.0);
    gNormal = vec4(encodeNormalOctahedral(N), 0.0, 1.0);
    gSurface = vec4(roughness, 0.0, 1.0 / 255.0, clamp(dot(albedo, vec3(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
    gAmbientDiffuse = vec4(ambient, 1.0);
    gAmbientSpecular = vec4(0.0, 0.0, 0.0, 1.0);
    gSpecularWeight = vec4(0.0, 0.0, 0.0, 1.0);
    gMotion = vec4(0.0, 0.0, 0.0, 1.0);
}
#else
void writeLayerGBuffer(vec3 N, float roughness, vec3 albedo, vec3 ambient) {
}
#endif
