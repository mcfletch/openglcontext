#version 330 core
in vec2 vUV; in vec3 vEyePos; in vec3 vEyeN; in float vShade;
// The camera each fragment is drawn for, in a shared draw of several views.
#include "_viewer_inc.glsl"
#include "_veg_inc.glsl"
// fogMode, fogDensity, fogColor and x3dFogged().
#include "_x3d_fog_inc.glsl"
uniform sampler2D atlas;
out vec4 fragColor;
#include "_layer_gbuffer_inc.glsl"
// The frame's tone curve and exposure (OpenGLContext.passes.tonemapping)
#include "_tonemap_inc.glsl"
// untoned(): a displayed colour as the HDR composite turns it back into itself
vec3 sRGBToLinear(vec3 c){ return pow(c, vec3(2.2)); }
#include "_untoned_inc.glsl"
void main(){
    vec4 t=texture(atlas,vUV);
    if(t.a<0.33) discard;   // alpha CUTOUT (not blend) -> depth-correct, no foliage bleed
    // dithered LOD cross-fade: the near-mesh dithers OUT with distance while the
    // impostor dithers IN on the complementary pixels (no blended ghosting).
    float lodf=smoothstep(uLodStart,uLodEnd,length(toViewer(vEyePos)));
    float dth=fract(gl_FragCoord.x*0.7548776662+gl_FragCoord.y*0.5698402909+uDitherShift);  // R2 dither, no sin()
    if(lodf>dth) discard;
    vec3 alb=t.rgb;   // sRGB texture: hardware already decoded to linear (no pow)
    vec3 N=normalize(vEyeN); if(!gl_FrontFacing) N=-N;
    float ndl=max(dot(N,-sunDirEye),0.0);
    vec3 amb=mix(groundAmbient,skyAmbient,clamp(dot(N,uUpEye)*0.5+0.5,0.,1.));
    // vShade is how much of the sun this instance stands in: the canopy
    // takes the key light, and leaves the ambient it does not block.
    vec3 col=alb*(amb*mix(0.55,1.0,vShade)+sunColor*ndl*vShade);
    // The aerial haze (mode 1) is mixed in linear light; X3D's Fog (modes 2 and 3) is
    // mixed into the colour as displayed, as pbr.frag does.
    float eyeDistance=length(toViewer(vEyePos));
    if(fogMode==1) col=x3dFogged(col,eyeDistance);
    vec3 shown=pow(toneCurve(col * exposure),vec3(1.0/2.2));
    if(fogMode>1) shown=x3dFogged(shown,eyeDistance);
    if(frameHdr != 0) shown = untoned(shown);
    fragColor=vec4(shown,1.0);
    writeLayerGBuffer(N,0.9,alb,amb*mix(0.55,1.0,vShade)*exposure);
}
