#version 330 core
in vec3 vEyePos;
// The camera each fragment is drawn for, in a shared draw of several views.
#include "_viewer_inc.glsl"
#include "_ground_inc.glsl"
in vec3 vWorldPos;
in vec3 vWorldNormal;

uniform sampler2DArray layerColor;   // N detail albedo layers (sRGB)
uniform sampler2DArray layerNormal;  // N detail normal-GL layers
uniform sampler2DArray layerRough;   // N detail roughness layers
uniform sampler2D      controlMap;   // RGBA splat weights over the whole terrain
uniform sampler2D      sunShadow;     // baked sun shadow (1 lit, 0 shadowed)

// fogMode, fogDensity, fogColor and x3dFogged().
#include "_x3d_fog_inc.glsl"

out vec4 fragColor;
#include "_layer_gbuffer_inc.glsl"

vec3 sRGBToLinear(vec3 c){ return pow(c, vec3(2.2)); }
vec3 linearToSRGB(vec3 c){ return pow(c, vec3(1.0/2.2)); }
// The frame's tone curve and exposure (OpenGLContext.passes.tonemapping)
#include "_tonemap_inc.glsl"
// untoned(): a displayed colour as the HDR composite turns it back into itself
#include "_untoned_inc.glsl"

void main(){
    vec4 w = texture(controlMap, (vWorldPos.xz - worldMin)/worldSize);
    float wt[4] = float[4](w.r,w.g,w.b,w.a);
    // Normalise over the *active* layers only: a control map whose unused
    // channels still carry weight would otherwise dilute (darken) the blend.
    float wsum = 0.0;
    for(int k=0;k<4;k++){ if(k<numLayers) wsum += wt[k]; }
    float inv = 1.0/max(wsum,1e-4);
    for(int k=0;k<4;k++){ wt[k] *= inv; }

    vec2 uvD = vWorldPos.xz * detailScale;
    vec2 uvM = vWorldPos.xz * macroScale;

    vec3 albedo = vec3(0.0);
    vec3 nts = vec3(0.0);
    for(int k=0;k<4;k++){
        if(k>=numLayers) break;
        float f = wt[k];
        if(f<=0.001) continue;
        // detail + macro blend hides obvious tiling
        vec3 cD = texture(layerColor, vec3(uvD,float(k))).rgb;
        vec3 cM = texture(layerColor, vec3(uvM,float(k))).rgb;
        albedo += f * sRGBToLinear(mix(cD,cM,0.5));
        vec3 nD = texture(layerNormal, vec3(uvD,float(k))).rgb*2.0-1.0;
        nts += f * nD;
    }

    // top-down tangent frame (T=+X, B=+Z), perturb the world normal by detail normal
    vec3 Nw = normalize(vWorldNormal + (vec3(1,0,0)*nts.x + vec3(0,0,1)*nts.y)*normalStrength);
    vec3 N = normalize(uNormalMatrix * Nw);

    vec3 L = -sunDirEye;
    float NdotL = max(dot(N,L),0.0);
    float sh = texture(sunShadow, (vWorldPos.xz - worldMin)/worldSize).r;   // 1 lit, 0 shadowed
    vec3 direct = albedo * sunColor * NdotL * sh;
    float up = clamp(Nw.y*0.5+0.5, 0.0, 1.0);
    vec3 ambient = albedo * mix(groundAmbient, skyColor, up) * (0.55 + 0.45*sh);
    vec3 color = direct + ambient;

    // The aerial haze (mode 1) is mixed in linear light; X3D's Fog (modes 2 and 3) is
    // mixed into the colour as displayed, as pbr.frag does.
    float eyeDistance = length(toViewer(vEyePos));
    if(fogMode==1) color = x3dFogged(color, eyeDistance);
    vec3 shown = linearToSRGB(toneCurve(color * exposure));
    if(fogMode>1) shown = x3dFogged(shown, eyeDistance);
    if(frameHdr != 0) shown = untoned(shown);
    fragColor = vec4(shown, 1.0);
    writeLayerGBuffer(N, 0.9, albedo, ambient * exposure);
}
