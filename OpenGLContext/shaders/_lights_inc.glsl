// Shared light + shadow enums, the scene light-uniform block, and the selection
// object-id encode -- included by both lit fragment shaders (pbr.frag and
// vrml97_lighting.frag) so the two stay in lock-step with the Python that fills
// these uniforms (VRML97ShaderProgram.set_light). The including shader must
// #define MAX_LIGHTS before pulling this in.

// Light types (matches lightType[] uploaded per light)
#define LIGHT_OFF 0
#define LIGHT_DIRECTIONAL 1
#define LIGHT_POINT 2
#define LIGHT_SPOT 3

// Shadow kinds (matches shadowKind[] in the shadow subsystem)
#define SHADOW_SPOT 0
#define SHADOW_DIR  1
#define SHADOW_POINT 2

// Scene lights, eye space (render.blocks.LIGHTS, passes.frameblocks). w=0 directional /
// w=1 positional in lightPosition. MAX_LIGHTS is the length of the arrays in the block,
// which the backend checks against the block's layout when it links the program.
layout(std140) uniform LightBlock {
    int   numLights;
    int   lightType[MAX_LIGHTS];
    vec3  lightColor[MAX_LIGHTS];
    vec4  lightPosition[MAX_LIGHTS];
    vec3  lightDirection[MAX_LIGHTS];
    vec3  lightAttenuation[MAX_LIGHTS];   // constant, linear, quadratic
    float lightAttenuationFloor[MAX_LIGHTS]; // the least divisor: 1 for X3D's lights, ~0 for glTF's
    float lightRange[MAX_LIGHTS];         // KHR_lights_punctual range; 0 = unbounded
    float lightRadius[MAX_LIGHTS];        // VRML97/X3D radius: no light past it; 0 = unbounded
    float lightBeamWidth[MAX_LIGHTS];     // spot inner cone (radians)
    float lightCutOffAngle[MAX_LIGHTS];   // spot outer cone (radians)
    float lightIntensity[MAX_LIGHTS];
    float lightAmbientIntensity[MAX_LIGHTS]; // X3D's ambientIntensity; 0 for glTF's and the headlight
    float lightFacing[MAX_LIGHTS];        // 1: a spot lit by the cosine to its direction, a glowing panel
    vec3  sceneAmbient;
    int   lightsOff;   // one bit for each slot (and each projector and environment scope) the draw is outside of
};

// One light as the lit shaders shade it, in eye space: the members of LightBlock.
struct SceneLight {
    int   kind;
    vec3  color;
    vec3  position;
    vec3  direction;
    vec3  attenuation;
    float attenuationFloor;
    float range;
    float radius;
    float beamWidth;
    float cutOffAngle;
    float intensity;
    float ambientIntensity;
    float facing;
};

SceneLight slotLight(int i) {
    return SceneLight(lightType[i], lightColor[i], lightPosition[i].xyz, lightDirection[i],
                      lightAttenuation[i], lightAttenuationFloor[i], lightRange[i],
                      lightRadius[i], lightBeamWidth[i], lightCutOffAngle[i],
                      lightIntensity[i], lightAmbientIntensity[i], lightFacing[i]);
}

// The lights of a fragment, walked one at a time:
//
//     LightWalk walk = walkLights(position);
//     for (int n = 0; n < walk.count; n++) {
//         SceneLight light;
//         int slot;
//         if (!walkLight(walk, n, position, light, slot)) continue;
//
// `slot` is the light's in LightBlock, which a shadow map is found by, or -1.
// A shader compiled with CLUSTERED_LIGHTS walks the lights listed for the
// fragment's cell as well as the slots (_clusters_inc.glsl).
#ifndef CLUSTERED_LIGHTS
#define CLUSTERED_LIGHTS 0
#endif
#if CLUSTERED_LIGHTS
#include "_clusters_inc.glsl"
#else
struct LightWalk {
    int count;
};

LightWalk walkLights(vec3 position) {
    return LightWalk(min(numLights, MAX_LIGHTS));
}

bool walkLight(LightWalk walk, int n, vec3 position, out SceneLight light, out int slot) {
    slot = n;
    if (lightType[n] == LIGHT_OFF || (lightsOff & (1 << n)) != 0) return false;
    light = slotLight(n);
    return true;
}
#endif

// The RGBA8 object-id encode is shared with the unlit/point/line shaders too.
#include "_objectid_inc.glsl"
